#!/usr/bin/env python3
"""Wiring: bluetooth/captive/display-layout host endpoints + UI mounts."""
import importlib, json, sys, tempfile, threading, unittest
from functools import partial
from pathlib import Path
from urllib.error import HTTPError
from urllib.request import Request, urlopen

ROOT = Path(__file__).resolve().parents[1]
RUNTIME = ROOT / "system/surface/runtime"
sys.path.insert(0, str(RUNTIME))
host = importlib.import_module("native_host_server")

class FakeBluetooth:
    def read(self): return {"schema":"ordax.bluetooth-devices/1","available":True,"reason":None,"powered":True,"devices":[]}
    def scan(self, seconds=8): return {**self.read(), "scanned": seconds}
    def act(self, action, address): return {**self.read(), "lastAction":{"action":action,"address":address,"ok":True}}

class WiringTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(); self.root = Path(self.temp.name)
        for n in ("user","run","slots"): (self.root/n).mkdir()
        handler = partial(host.NativeHostHandler, directory=str(self.root))
        self.server = host.NativeHostServer(("127.0.0.1",0), handler,
            user_root=str(self.root/"user"), power_request_path=str(self.root/"power"),
            network_session_dir=str(self.root/"run"), product_mode="usb",
            distribution_profile="owner-development",
            component_slot_root=str(self.root/"slots"), account_gateway_origin="")
        self.server.bluetooth_provider = FakeBluetooth()
        self.server.captive_portal_probe = lambda: {"schema":"ordax.captive-portal/1","state":"captive","reason":"redirect","portalUrl":"http://login.local/"}
        self.thread = threading.Thread(target=self.server.serve_forever, kwargs={"poll_interval":0.01}, daemon=True)
        self.thread.start(); self.origin = f"http://127.0.0.1:{self.server.server_address[1]}"
    def tearDown(self):
        self.server.shutdown(); self.thread.join(timeout=2); self.server.server_close(); self.temp.cleanup()
    def get(self, path):
        with urlopen(f"{self.origin}{path}", timeout=5) as r: return r.status, json.loads(r.read())
    def post(self, path, value, headers=None):
        req = Request(f"{self.origin}{path}", data=json.dumps(value).encode(), method="POST",
                      headers={"Content-Type":"application/json", **(headers or {})})
        try:
            with urlopen(req, timeout=5) as r: return r.status, json.loads(r.read() or b"{}")
        except HTTPError as exc:
            body = exc.read(); return exc.code, json.loads(body) if body else {}
    def test_bluetooth_and_captive_endpoints(self):
        self.assertEqual(self.get("/__ordax/native/bluetooth")[1]["available"], True)
        self.assertEqual(self.post("/__ordax/native/bluetooth", {"action":"scan"})[1]["scanned"], 8)
        status, body = self.post("/__ordax/native/bluetooth", {"action":"pair","address":"AA:BB:CC:DD:EE:FF"})
        self.assertEqual((status, body["lastAction"]["ok"]), (200, True))
        self.assertEqual(self.post("/__ordax/native/bluetooth", {"action":"explode"})[0], 400)
        self.assertEqual(self.get("/__ordax/native/captive-portal")[1]["state"], "captive")
    def test_display_layout_action(self):
        calls = []
        class FakeDisplay:
            def layout(self, mode): calls.append(mode); return {"schema":"ordax.display-outputs/1","available":True,"reason":None,"outputs":[],"preview":None,"layout":mode}
        self.server.display_outputs_provider = FakeDisplay()
        headers = {"X-OrdaX-Display-Token": self.server.display_outputs_token}
        status, body = self.post("/__ordax/native/display-outputs", {"action":"layout","mode":"mirror"}, headers)
        self.assertEqual((status, body["layout"], calls), (200, "mirror", ["mirror"]))
        self.assertEqual(self.post("/__ordax/native/display-outputs", {"action":"layout","mode":"diagonal"}, headers)[0], 400)
    def test_ui_wiring_present(self):
        settings = (ROOT/"system/surface/ui/settings-overview-controls.mjs").read_text()
        main = (ROOT/"system/composition/native/main.mjs").read_text()
        owner = (ROOT/"system/composition/native/owner-direct.mjs").read_text()
        index = (ROOT/"system/composition/native/index.html").read_text()
        for needle in ("mountAccessibilityControls", "mountBluetoothControls", "captivePortalBanner", "dataset.displayLayout", "ownerPorts"):
            self.assertIn(needle, settings)
        for needle in ("attachTouchpadGestures", "createAnnouncer", "applyAccessibilitySettings", "ownerSystemPorts,"):
            self.assertIn(needle, main)
        self.assertIn("/__ordax/native/bluetooth", owner)
        self.assertIn("/__ordax/native/captive-portal", owner)
        self.assertIn("accessibility.css", index)

if __name__ == "__main__": unittest.main()
