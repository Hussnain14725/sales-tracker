"""Opens sales-tracker.html in a hidden Chrome window and drives it with real clicks and typing."""
import copy
import json
import os
import shutil
import subprocess
import time
import urllib.request
from pathlib import Path

import pytest
import websocket

PAGE = Path(__file__).resolve().parents[1] / "sales-tracker.html"


def chrome_path():
    places = [os.environ.get(v, "") for v in ("PROGRAMFILES", "PROGRAMFILES(X86)", "LOCALAPPDATA")]
    for place in places:
        for name in ("Google/Chrome/Application/chrome.exe", "Microsoft/Edge/Application/msedge.exe"):
            if place and (Path(place) / name).exists():
                return str(Path(place) / name)
    return shutil.which("google-chrome") or shutil.which("chromium") or pytest.skip("Chrome or Edge is needed")


def wait_for(check, what, seconds=20):
    end = time.time() + seconds
    while time.time() < end:
        try:
            result = check()
        except OSError:         # Chrome may still be writing the file
            result = None
        if result:
            return result
        time.sleep(0.03)
    raise AssertionError(f"Timed out waiting for {what}")


class Browser:
    def __init__(self, folder):
        self.downloads = folder / "downloads"
        self.downloads.mkdir()
        profile = folder / "profile"
        self.process = subprocess.Popen(
            [chrome_path(), "--headless=new", "--remote-debugging-port=0", f"--user-data-dir={profile}",
             "--no-first-run", "--no-default-browser-check", "--disable-gpu", "--disable-extensions", "--disable-component-update", "--disable-background-networking",
             "--host-resolver-rules=MAP * ~NOTFOUND, EXCLUDE 127.0.0.1",        # no internet: the page has to work without it
             "about:blank"],
            stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        self.sent, self.errors, self.scripts = 0, [], []
        try:
            port_file = profile / "DevToolsActivePort"
            port = wait_for(lambda: port_file.read_text().split("\n")[0], "Chrome to start")
            page = wait_for(lambda: self.first_page(port), "a Chrome tab")
            self.socket = websocket.create_connection(page["webSocketDebuggerUrl"], suppress_origin=True, timeout=30)
        except BaseException:
            self.process.kill()
            raise
        for domain in ("Page", "Runtime", "Log"):
            self.send(f"{domain}.enable")
        self.send("Browser.setDownloadBehavior", behavior="allow", downloadPath=str(self.downloads))

    def tab(self):
        """A second tab in the same browser, driven the same way."""
        other, port = copy.copy(self), self.socket.sock.getpeername()[1]
        target = self.send("Target.createTarget", url="about:blank")["targetId"]
        other.socket, other.scripts = websocket.create_connection(f"ws://127.0.0.1:{port}/devtools/page/{target}", suppress_origin=True, timeout=30), []
        for domain in ("Page", "Runtime", "Log"):
            other.send(f"{domain}.enable")
        return other

    @staticmethod
    def first_page(port):
        with urllib.request.urlopen(f"http://127.0.0.1:{port}/json", timeout=5) as reply:
            return next((t for t in json.load(reply) if t["type"] == "page"), None)

    def send(self, method, **params):
        self.sent += 1
        self.socket.send(json.dumps({"id": self.sent, "method": method, "params": params}))
        while True:
            message = json.loads(self.socket.recv())
            if message.get("method") == "Runtime.exceptionThrown":
                self.errors.append(message["params"]["exceptionDetails"].get("exception", {}).get("description", "error"))
            elif message.get("method") == "Log.entryAdded" and message["params"]["entry"]["level"] == "error":
                self.errors.append(f"{message['params']['entry']['text']} {message['params']['entry'].get('url', '')}")
            if message.get("id") == self.sent:
                assert "error" not in message, message
                return message["result"]

    def js(self, code):
        reply = self.send("Runtime.evaluate", expression=code, awaitPromise=True, returnByValue=True)
        assert "exceptionDetails" not in reply, reply["exceptionDetails"]["exception"].get("description")
        return reply["result"].get("value")

    def open(self, page="", today=None, before="", keep=False, at=PAGE.as_uri()):
        """Load the page. `today` pins the clock, `before` runs first, `keep` leaves saved data in place, `at` is another address for it."""
        for script in self.scripts:
            self.send("Page.removeScriptToEvaluateOnNewDocument", identifier=script)
        clock = f"""{{ const Real = Date, at = new Real({json.dumps(today)} + 'T10:00:00').getTime();
            Date = class extends Real {{ constructor(...a) {{ a.length ? super(...a) : super(at); }} static now() {{ return at; }} }}; }}""" if today else ""
        self.send("Page.navigate", url="about:blank")
        if not keep:
            self.send("Storage.clearDataForOrigin", origin="file://" if at.startswith("file:") else at.rstrip("/"), storageTypes="local_storage,indexeddb")
        self.scripts = [self.send("Page.addScriptToEvaluateOnNewDocument", source=s)["identifier"] for s in (clock, before) if s]
        self.send("Page.navigate", url=at + (f"#{page}" if page else ""))
        self.at = at
        self.loaded()

    def loaded(self):
        wait_for(lambda: self.js(f"!window.old && document.readyState === 'complete' && location.href.startsWith({json.dumps(self.at)}) && !!document.querySelector('#view')?.childElementCount"), "the page to load")

    def reload(self):
        self.js("window.old = true")
        self.send("Page.reload")
        self.loaded()

    def size(self, width, height=900, dark=False):
        self.send("Emulation.setDeviceMetricsOverride", width=width, height=height, deviceScaleFactor=1, mobile=width < 600)
        self.send("Emulation.setEmulatedMedia", features=[{"name": "prefers-color-scheme", "value": "dark" if dark else "light"}])

    def middle(self, selector):
        """Where the middle of the element is, once a form has stopped moving. Fails if something else is covering it."""
        spot = self.js(f"""(async () => {{ await Promise.all([...document.querySelectorAll('dialog')].flatMap(d => d.getAnimations()).map(a => a.finished));
            const e = document.querySelector({json.dumps(selector)}); if (!e) return 'missing';
            if (e.disabled) return 'disabled'; e.scrollIntoView({{ block: 'center' }}); const r = e.getBoundingClientRect(), x = r.x + r.width / 2, y = r.y + r.height / 2;
            const top = document.elementFromPoint(x, y); return e.contains(top) ? [x, y] : 'covered by ' + top?.outerHTML.slice(0, 80); }})()""")
        assert isinstance(spot, list), f"{selector} is {spot}"
        return spot

    def click(self, selector):
        x, y = self.middle(selector)
        for kind in ("mousePressed", "mouseReleased"):
            self.send("Input.dispatchMouseEvent", type=kind, x=x, y=y, button="left", clickCount=1)

    def point(self, selector):
        """Move the mouse there without clicking."""
        x, y = self.middle(selector)
        self.send("Input.dispatchMouseEvent", type="mouseMoved", x=x, y=y)

    def go(self, page):
        self.click(f"nav a[href='#{page}']")
        self.arrived(page)

    def arrived(self, page):
        wait_for(lambda: self.js(f"document.querySelector('nav [aria-current]').hash === '#{page}'"), f"the {page} page")

    def fill(self, selector, value):
        kind = self.js(f"(document.querySelector({json.dumps(selector)}) ?? {{}}).type")
        assert kind, f"{selector} is missing"
        if kind in ("date", "select-one", "radio"):
            self.js(f"""{{ const e = document.querySelector({json.dumps(selector)}); e.value = {json.dumps(value)};
                e.dispatchEvent(new Event('input', {{ bubbles: true }})); e.dispatchEvent(new Event('change', {{ bubbles: true }})); }}""")
        else:
            self.js(f"{{ const e = document.querySelector({json.dumps(selector)}); e.focus(); e.select(); }}")
            self.send("Input.insertText", text=str(value)) if str(value) else self.press("Delete", 46)
            self.js("document.activeElement.dispatchEvent(new Event('change', { bubbles: true }))")

    def press(self, key, code):
        text = {"text": "\r" if key == "Enter" else key} if len(key) == 1 or key == "Enter" else {}
        self.send("Input.dispatchKeyEvent", type="keyDown", key=key, windowsVirtualKeyCode=code, **text)
        self.send("Input.dispatchKeyEvent", type="keyUp", key=key, windowsVirtualKeyCode=code)

    def text(self, selector):
        return self.js(f"document.querySelector({json.dumps(selector)})?.innerText")

    def downloaded(self, ending):
        """The saved file, once it can be read: Chrome or the virus scanner may keep it closed for a moment."""
        return wait_for(lambda: next((f for f in self.downloads.iterdir() if f.name.endswith(ending) and f.read_bytes()), None), f"a {ending} file")

    def close(self):
        try:
            self.send("Browser.close")
        except Exception:
            pass
        try:
            self.process.wait(3)
        except subprocess.TimeoutExpired:
            self.process.kill()         # its profile is thrown away, so nothing is lost


@pytest.fixture(scope="session")
def chrome(tmp_path_factory):
    browser = Browser(tmp_path_factory.mktemp("chrome"))
    yield browser
    browser.close()


@pytest.fixture(scope="module")
def one_page(chrome):
    """One open page for a file of tests that only ask it questions and never change it."""
    chrome.errors.clear()
    chrome.size(1280)
    chrome.open("orders")
    yield chrome
    chrome.js("0")
    assert not chrome.errors, chrome.errors


@pytest.fixture
def app(chrome):
    """The page freshly opened at the orders, with sample data. Any script error fails the test."""
    chrome.errors.clear()
    for ending in ("*.xlsx", "*.json"):
        for old in chrome.downloads.glob(ending):
            old.unlink()
    chrome.size(1280)
    chrome.open("orders")
    yield chrome
    chrome.js("0")
    assert not chrome.errors, chrome.errors
