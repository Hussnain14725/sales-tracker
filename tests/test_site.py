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

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from make_site import make


class Quiet(http.server.SimpleHTTPRequestHandler):
    extensions_map = {".html": "text/html", ".js": "text/javascript", ".png": "image/png", ".webmanifest": "application/manifest+json"}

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


def test_new_version_is_shown_when_there_is_a_signal(app, site):
    host, address = site
    page = host.folder / "index.html"
    page.write_text(page.read_text("utf-8").replace("<h1>Sales tracker</h1>", "<h1>Sales tracker 2</h1>"), "utf-8")
    os.utime(page, (time.time() + 60,) * 2)       # this small server only notices changes a second or more apart
    app.open(keep=True, at=address)
    assert app.text("h1") == "Sales tracker 2"
    host.stop()
    app.open(keep=True, at=address)
    assert app.text("h1") == "Sales tracker 2", "the new version must be the one kept for later"
    host.start()


def test_can_be_put_on_the_home_screen(app, site):
    host, _ = site
    found = app.send("Page.getAppManifest")
    assert found["errors"] == [] and found["url"].endswith("/app.webmanifest")
    assert app.send("Page.getInstallabilityErrors")["installabilityErrors"] == []
    for icon in json.loads(found["data"])["icons"]:
        width, height = struct.unpack(">II", (host.folder / icon["src"]).read_bytes()[16:24])
        assert icon["sizes"] == f"{width}x{height}"
