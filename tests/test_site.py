"""The web version, served by a small web server on this computer the way a host would serve it."""
import http.server
import json
import os
import struct
import sys
import threading
import time
from functools import partial
from pathlib import Path

import pytest
from conftest import wait_for
from test_page import NO_DATABASE, NO_STORAGE, new_order, put_first, saved

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from make_site import make


def second_copy(app):
    return app.js("""new Promise(done => { const r = indexedDB.open('sales-tracker'); r.onsuccess = () => {
        const g = r.result.transaction('saves').objectStore('saves').get('newest'); g.onsuccess = () => { r.result.close(); done(g.result); }; }; })""")


def kept_files(app):
    """Both copies of the page and its files on the device: when each file was written, and its size."""
    return app.js("""(async () => { const out = []; for (const name of ['sales-tracker', 'sales-tracker-2']) { const copy = await caches.open(name), files = {};
        for (const r of await copy.keys()) { const a = await copy.match(r); files[r.url.split('/').pop() || 'page'] = [a.headers.get('date'), (await a.blob()).size]; } out.push(files); } return out; })()""")


class Quiet(http.server.SimpleHTTPRequestHandler):
    extensions_map = {".html": "text/html", ".js": "text/javascript", ".png": "image/png", ".json": "application/json"}

    def log_message(self, *_):
        pass


class Host:
    def __init__(self, folder):
        self.folder, self.port = folder, 0
        self.start()

    def start(self):
        self.server = http.server.ThreadingHTTPServer(("127.0.0.1", self.port), partial(Quiet, directory=str(self.folder)))
        self.port = self.server.server_port
        threading.Thread(target=self.server.serve_forever, daemon=True).start()

    def stop(self):
        self.server.shutdown()
        self.server.server_close()


@pytest.fixture
def site(app, tmp_path):
    """The web version, opened once and ready to work without a signal."""
    host = Host(make(tmp_path / "site"))
    address = f"http://127.0.0.1:{host.port}/"
    app.open(at=address)
    app.js("navigator.serviceWorker.ready.then(() => 1)")
    wait_for(lambda: app.js("!!navigator.serviceWorker.controller"), "the page to be kept on the device")
    yield host, address
    host.stop()
    app.js("(async () => { for (const r of await navigator.serviceWorker.getRegistrations()) await r.unregister(); for (const k of await caches.keys()) await caches.delete(k); })()")
    app.errors[:] = [e for e in app.errors if "ERR_CONNECTION_REFUSED" not in e]      # expected while the server is off


def test_opens_and_keeps_orders_without_a_signal(app, site):
    host, address = site
    app.go("orders")
    app.click("#new-order")
    app.fill("#f-dealer", "d1")
    app.fill(".item [name=product]", "p1")
    app.fill(".item [name=bags]", 63)
    app.click("dialog button[name=then][value='']")
    host.stop()
    app.open("orders", keep=True, at=address)
    assert "× 63" in app.text(".orders li")
    app.go("reports")
    app.click("#excel")
    assert app.downloaded(".xlsx").read_bytes().startswith(b"PK")
    host.start()


@pytest.mark.parametrize("lost", [0, 1])
def test_opens_without_a_signal_when_one_copy_of_the_page_is_lost(app, site, lost):
    """A browser that is closed while it writes can lose the file it was writing."""
    host, address = site
    assert app.js(f"caches.open(['sales-tracker', 'sales-tracker-2'][{lost}]).then(copy => copy.delete('./'))")
    host.stop()
    app.open(keep=True, at=address)
    assert app.text("h1") == "Sales tracker" and "page" not in kept_files(app)[lost]
    host.start()
    app.reload()
    wait_for(lambda: "page" in kept_files(app)[lost], "the lost copy to be put back")


def test_kept_files_are_only_written_when_they_changed(app, site):
    """The less is written, the less can be lost."""
    first, second = before = kept_files(app)
    assert set(first) == set(second) == {"page", "manifest.json", "icon-192.png", "icon-512.png"}
    time.sleep(1.1)                                                 # the server gives the time in whole seconds
    app.reload()
    app.js("Promise.all(['./', 'manifest.json', 'icon-192.png', 'icon-512.png'].map(f => fetch(f).then(r => r.blob()))).then(() => 1)")
    assert kept_files(app) == before


@pytest.mark.parametrize("trouble", ["quick copy is gone", "quick copy is older", "database is gone", "storage is blocked", "database is blocked", "database never answers"])
def test_no_order_is_lost_when_the_browser_loses_one_copy(app, site, trouble):
    _, address = site
    app.go("orders")
    new_order(app, bags=76, then="")
    older = app.js("localStorage.getItem('sales-tracker-v1')")
    new_order(app, bags=77, then="")
    wait_for(lambda: second_copy(app) == app.js("localStorage.getItem('sales-tracker-v1')"), "the second copy")
    app.open("orders", keep=True, at=address, before={
        "quick copy is gone": "localStorage.clear();", "quick copy is older": put_first(older), "database is gone": "indexedDB.deleteDatabase('sales-tracker');",
        "storage is blocked": NO_STORAGE, "database is blocked": NO_DATABASE, "database never answers": "IDBFactory.prototype.open = () => ({});"}[trouble])
    assert "× 77" in app.text(".orders li") and "will not keep" not in app.text("main")
    new_order(app, bags=78, then="")
    app.open("orders", keep=True, at=address)
    assert "× 78" in app.text(".orders li") and [o["items"][0]["bags"] for o in saved(app)["orders"][-3:]] == [76, 77, 78]
    wait_for(lambda: second_copy(app) == app.js("localStorage.getItem('sales-tracker-v1')"), "both copies to be the same again")


def test_two_tabs_do_not_overwrite_each_other(app, site):
    _, address = site
    app.go("orders")
    other = app.tab()
    other.size(1280)
    other.open("orders", keep=True, at=address)

    def fill_order(tab, bags):
        tab.send("Page.bringToFront")
        tab.click("#new-order")
        tab.fill("#f-dealer", "d1")
        tab.fill(".item [name=product]", "p1")
        tab.fill(".item [name=bags]", bags)
    fill_order(other, 32)                                           # still open, while the first tab saves an order
    fill_order(app, 31)
    app.click("dialog button[name=then][value='']")
    other.send("Page.bringToFront")
    time.sleep(0.3)
    other.click("dialog button[name=then][value='']")
    read = "JSON.parse(localStorage.getItem('sales-tracker-v1')).db.orders.slice(-2).map(o => [o.no, o.items[0].bags])"
    (first, a), (second, b) = other.js(read)
    assert (a, b) == (31, 32) and second == first + 1
    wait_for(lambda: "× 32" in app.text("#order-list") and "× 31" in app.text("#order-list"), "both orders in the first tab")
    other.send("Page.close")


def test_new_version_is_shown_when_there_is_a_signal(app, site):
    host, address = site
    page = host.folder / "index.html"
    page.write_text(page.read_text("utf-8").replace("<h1>Sales tracker</h1>", "<h1>Sales tracker 2</h1>"), "utf-8")
    os.utime(page, (time.time() + 60,) * 2)       # this small server only notices changes a second or more apart
    app.open(keep=True, at=address)
    assert app.text("h1") == "Sales tracker 2"
    assert [files["page"][1] for files in kept_files(app)] == [page.stat().st_size] * 2, "both copies must be the new version"
    host.stop()
    app.open(keep=True, at=address)
    assert app.text("h1") == "Sales tracker 2", "the new version must be the one kept for later"
    host.start()


def test_can_be_put_on_the_home_screen(app, site):
    host, _ = site
    found = app.send("Page.getAppManifest")
    assert found["errors"] == [] and found["url"].endswith("/manifest.json")
    assert app.send("Page.getInstallabilityErrors")["installabilityErrors"] == []
    for icon in json.loads(found["data"])["icons"]:
        width, height = struct.unpack(">II", (host.folder / icon["src"]).read_bytes()[16:24])
        assert icon["sizes"] == f"{width}x{height}"
