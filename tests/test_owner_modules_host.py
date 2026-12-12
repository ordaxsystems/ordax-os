#!/usr/bin/env python3
"""Host wiring for owner_power/disk/network_extras/local_accounts/notifications.

Loopback endpoints only (POST dispatch already refuses non-127.0.0.1 and
the GET paths joined the loopback set): power capabilities + hibernate
action, owner-disk usage/clean, custom DNS + WireGuard import/status,
local accounts CRUD/switch and the notifications store. Also pins the
kernel WireGuard fragment and resolver_sync respecting the custom-DNS
marker. No real /sys/power, /etc/resolv.conf or state disk is touched:
every path is injected into a temp tree.
"""
from __future__ import annotations

import base64
import importlib
import json
from pathlib import Path
import stat
import subprocess
import sys
import tempfile
import threading
import time
import unittest
from functools import partial
from urllib.error import HTTPError
from urllib.request import Request, urlopen

ROOT = Path(__file__).resolve().parents[1]
RUNTIME = ROOT / "system" / "surface" / "runtime"
if str(RUNTIME) not in sys.path:
    sys.path.insert(0, str(RUNTIME))
host = importlib.import_module("native_host_server")

PRIVATE_KEY = base64.b64encode(bytes(range(32))).decode()
PUBLIC_KEY = base64.b64encode(bytes(range(32, 64))).decode()
WG_CONFIG = f"""[Interface]
PrivateKey = {PRIVATE_KEY}
Address = 10.8.0.2/32

[Peer]
PublicKey = {PUBLIC_KEY}
AllowedIPs = 0.0.0.0/0
Endpoint = vpn.example.com:51820
"""
SWAPS_HEADER = "Filename\t\t\t\tType\t\tSize\t\tUsed\t\tPriority\n"


class OwnerModulesHostTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.root = Path(self.temp.name)
        for name in ("user", "run", "slots"):
            (self.root / name).mkdir()
        self.state = self.root / "state"
        (self.state / "ordax").mkdir(parents=True)
        self.resolv = self.root / "resolv.conf"
        self.resolv.write_text(
            "nameserver 192.168.0.1\nsearch casa.lan\n", encoding="utf-8")
        handler = partial(host.NativeHostHandler, directory=str(self.root))
        self.server = host.NativeHostServer(
            ("127.0.0.1", 0), handler,
            user_root=str(self.root / "user"),
            power_request_path=str(self.root / "power"),
            network_session_dir=str(self.root / "run"),
            product_mode="usb", distribution_profile="owner-development",
            component_slot_root=str(self.root / "slots"),
            account_gateway_origin="",
        )
        self.server.owner_state_roots = (str(self.state),)
        self.server.owner_resolv_conf = str(self.resolv)
        self.thread = threading.Thread(
            target=self.server.serve_forever,
            kwargs={"poll_interval": 0.01}, daemon=True)
        self.thread.start()
        self.origin = f"http://127.0.0.1:{self.server.server_address[1]}"

    def tearDown(self):
        self.server.shutdown()
        self.thread.join(timeout=2)
        self.server.server_close()
        self.temp.cleanup()

    def get(self, path):
        try:
            with urlopen(f"{self.origin}{path}", timeout=5) as r:
                return r.status, json.loads(r.read())
        except HTTPError as exc:
            return exc.code, json.loads(exc.read() or b"{}")

    def post(self, path, value, headers=None):
        req = Request(
            f"{self.origin}{path}", data=json.dumps(value).encode(),
            method="POST",
            headers={"Content-Type": "application/json", **(headers or {})})
        try:
            with urlopen(req, timeout=10) as r:
                return r.status, json.loads(r.read())
        except HTTPError as exc:
            body = exc.read()
            return exc.code, json.loads(body) if body else {}

    def power_fixture(self, *, swaps, resume="8:2"):
        paths = {}
        values = {
            "state": "freeze mem disk",
            "disk": "[platform] shutdown reboot suspend",
            "resume": resume,
            "swaps": swaps,
            "cmdline": "quiet",
        }
        for name, value in values.items():
            path = self.root / f"power-{name}"
            path.write_text(value + "\n", encoding="utf-8")
            paths[f"{name}_path"] = str(path)
        self.server.owner_power_paths = paths
        return paths

    def test_power_capabilities_and_hibernate_action(self):
        # No usable swap (zram only) + no resume: honest named refusal.
        self.power_fixture(
            swaps=SWAPS_HEADER + "/dev/zram0\tpartition\t4194300\t0\t100\n",
            resume="0:0")
        status, body = self.get("/__ordax/native/power-capabilities")
        self.assertEqual(status, 200)
        self.assertEqual(body["schema"], "ordax.owner-power/1")
        self.assertFalse(body["hibernate"]["available"])
        self.assertEqual(body["hibernate"]["reason"],
                         "hibernate-swap-resume-absent")
        self.assertNotIn("hibernate", body["supportedActions"])
        # Hibernate POST keeps the power-token boundary of suspend.
        status, _ = self.post("/__ordax/native/power",
                              {"action": "hibernate"})
        self.assertEqual(status, 403)
        token = {"X-OrdaX-Power-Token": self.server.power_token}
        status, body = self.post("/__ordax/native/power",
                                 {"action": "hibernate"}, token)
        self.assertEqual(status, 409)
        self.assertEqual(body["reason"], "hibernate-swap-resume-absent")
        self.assertEqual(sorted(body["missing"]), ["resume", "swap"])
        # Nothing was written to the (fixture) power files.
        self.assertEqual(
            Path(self.server.owner_power_paths["state_path"])
            .read_text(encoding="utf-8").strip(), "freeze mem disk")

        # Full capability: advertised in session, action accepted and
        # the thread writes disk mode then the disk state.
        paths = self.power_fixture(
            swaps=SWAPS_HEADER + "/dev/sda2\tpartition\t8388604\t0\t-2\n")
        status, body = self.get("/__ordax/native/power-capabilities")
        self.assertTrue(body["hibernate"]["available"])
        status, session = self.get("/__ordax/native/session")
        self.assertEqual(status, 200)
        self.assertIn("hibernate", session["supportedActions"])
        status, body = self.post("/__ordax/native/power",
                                 {"action": "hibernate"}, token)
        self.assertEqual((status, body), (202, {"accepted": True,
                                                "action": "hibernate"}))
        deadline = time.time() + 5
        while time.time() < deadline:
            if Path(paths["state_path"]).read_text(
                    encoding="utf-8").strip() == "disk":
                break
            time.sleep(0.02)
        self.assertEqual(Path(paths["disk_path"]).read_text(
            encoding="utf-8").strip(), "platform")
        self.assertEqual(Path(paths["state_path"]).read_text(
            encoding="utf-8").strip(), "disk")

    def test_owner_disk_usage_and_clean(self):
        cache = self.state / "cache"
        cache.mkdir()
        (cache / "junk.bin").write_bytes(b"x" * 2048)
        keep = self.state / "ordax" / "dados.txt"
        keep.write_text("dono", encoding="utf-8")
        status, body = self.get("/__ordax/native/owner-disk")
        self.assertEqual(status, 200)
        self.assertEqual(body["schema"], "ordax.owner-disk/1")
        self.assertTrue(body["ok"])
        self.assertIn("cache", {area["path"] for area in body["areas"]})

        status, body = self.post("/__ordax/native/owner-disk",
                                 {"action": "clean", "dryRun": True})
        self.assertEqual(status, 200)
        self.assertTrue(body["dryRun"])
        self.assertGreaterEqual(body["bytesWouldFree"], 2048)
        self.assertTrue((cache / "junk.bin").exists())

        status, body = self.post("/__ordax/native/owner-disk",
                                 {"action": "clean"})
        self.assertEqual(status, 200)
        self.assertFalse((cache / "junk.bin").exists())
        self.assertTrue(keep.exists())
        self.assertFalse(body["ownerDataTouched"])

        status, body = self.post("/__ordax/native/owner-disk",
                                 {"action": "apagar-tudo"})
        self.assertEqual((status, body["reason"]),
                         (400, "owner-disk-action-invalid"))
        status, body = self.post(
            "/__ordax/native/owner-disk",
            {"action": "clean", "only": ["../../etc"]})
        self.assertEqual(status, 422)
        self.assertEqual(body["reason"], "unknown-cache-dir")

    def test_dns_set_restore_and_wireguard_import_status(self):
        status, body = self.get("/__ordax/native/owner-dns")
        self.assertEqual(status, 200)
        self.assertFalse(body["custom"])
        self.assertEqual(body["nameservers"], ["192.168.0.1"])

        status, body = self.post("/__ordax/native/owner-dns",
                                 {"action": "set", "servers": ["1.1.1.1"]})
        self.assertEqual(status, 200)
        self.assertTrue(body["ok"])
        text = self.resolv.read_text(encoding="utf-8")
        self.assertIn("nameserver 1.1.1.1", text)
        self.assertIn("search casa.lan", text)  # preserved lines survive
        status, body = self.get("/__ordax/native/owner-dns")
        self.assertTrue(body["custom"])
        self.assertTrue(body["backupAvailable"])

        status, body = self.post(
            "/__ordax/native/owner-dns",
            {"action": "set", "servers": ["nao-e-ip"]})
        self.assertEqual(status, 422)
        self.assertFalse(body["ok"])

        status, body = self.post("/__ordax/native/owner-dns",
                                 {"action": "restore"})
        self.assertEqual(status, 200)
        self.assertIn("nameserver 192.168.0.1",
                      self.resolv.read_text(encoding="utf-8"))

        status, body = self.get("/__ordax/native/owner-wireguard")
        self.assertEqual(status, 200)
        self.assertEqual(body["schema"], "ordax.owner-network-extras/1")
        self.assertEqual(body["configs"], [])
        self.assertIn("connected", body)

        status, body = self.post(
            "/__ordax/native/owner-wireguard",
            {"action": "import", "name": "casa", "configText": WG_CONFIG})
        self.assertEqual(status, 200, body)
        self.assertTrue(body["ok"])
        self.assertNotIn(PRIVATE_KEY, json.dumps(body))
        stored = self.state / "ordax" / "wireguard" / "casa.conf"
        self.assertTrue(stored.exists())
        self.assertEqual(stat.S_IMODE(stored.stat().st_mode), 0o600)

        status, body = self.get("/__ordax/native/owner-wireguard")
        self.assertEqual([c["name"] for c in body["configs"]], ["casa"])
        self.assertTrue(body["configs"][0]["valid"])
        self.assertEqual(body["configs"][0]["summary"]["peerCount"], 1)
        self.assertNotIn(PRIVATE_KEY, json.dumps(body))

        # Duplicate without overwrite and script hooks are refused.
        status, body = self.post(
            "/__ordax/native/owner-wireguard",
            {"action": "import", "name": "casa", "configText": WG_CONFIG})
        self.assertEqual(status, 422)
        self.assertEqual(body["errors"][0]["code"], "wg_config_exists")
        status, body = self.post(
            "/__ordax/native/owner-wireguard",
            {"action": "validate",
             "configText": WG_CONFIG + "PostUp = rm -rf /\n"})
        self.assertEqual(status, 422)
        self.assertFalse(body["ok"])

    def test_local_accounts_crud_and_switch(self):
        path = "/__ordax/native/owner-local-accounts"
        status, body = self.get(path)
        self.assertEqual((status, body["accounts"]), (200, []))

        status, body = self.post(path, {"action": "create",
                                        "displayName": "Dono",
                                        "pin": "1234"})
        self.assertEqual(status, 200, body)
        self.assertEqual(body["account"]["role"], "principal")
        self.assertEqual(body["activeAccountId"], body["account"]["id"])
        self.assertNotIn("pin", json.dumps(body["account"]))

        # Second account needs the principal PIN.
        status, body = self.post(path, {"action": "create",
                                        "displayName": "Filha",
                                        "pin": "5678"})
        self.assertEqual((status, body["reason"]),
                         (403, "principal_pin_required"))
        status, body = self.post(path, {"action": "create",
                                        "displayName": "Filha",
                                        "pin": "5678",
                                        "principalPin": "1234"})
        self.assertEqual(status, 200, body)
        member_id = body["account"]["id"]

        status, body = self.post(path, {"action": "switch",
                                        "accountId": member_id,
                                        "pin": "0000"})
        self.assertEqual((status, body["reason"]), (401, "invalid_pin"))
        status, body = self.post(path, {"action": "switch",
                                        "accountId": member_id,
                                        "pin": "5678"})
        self.assertEqual(status, 200)
        self.assertEqual(body["activeAccountId"], member_id)

        status, body = self.get(path)
        self.assertEqual(len(body["accounts"]), 2)
        principal_id = next(a["id"] for a in body["accounts"]
                            if a["role"] == "principal")
        status, body = self.post(path, {"action": "remove",
                                        "accountId": principal_id,
                                        "pin": "1234"})
        self.assertEqual((status, body["reason"]),
                         (403, "principal_protected"))
        status, body = self.post(path, {"action": "remove",
                                        "accountId": member_id,
                                        "pin": "1234"})
        self.assertEqual(status, 200)
        self.assertEqual(body["activeAccountId"], principal_id)
        self.assertEqual(len(body["accounts"]), 1)

    def test_notifications_post_list_dismiss_clear(self):
        path = "/__ordax/native/owner-notifications"
        status, body = self.get(path)
        self.assertEqual(status, 200)
        self.assertEqual(body["schema"], "ordax.owner-notifications/1")
        self.assertEqual((body["entries"], body["unreadCount"]), ([], 0))

        status, body = self.post(path, {"action": "post",
                                        "title": "Backup concluído",
                                        "message": "Cópia do estado pronta.",
                                        "level": "success"})
        self.assertEqual(status, 200, body)
        entry_id = body["entry"]["id"]
        self.assertEqual(body["snapshot"]["unreadCount"], 1)

        status, body = self.get(path)
        self.assertEqual([e["id"] for e in body["entries"]], [entry_id])

        status, body = self.post(path, {"action": "mark-read",
                                        "id": entry_id})
        self.assertEqual((status, body["changed"]), (200, True))
        self.assertEqual(body["snapshot"]["unreadCount"], 0)

        status, body = self.post(path, {"action": "post", "title": "",
                                        "message": "sem título"})
        self.assertEqual(status, 400)
        self.assertEqual(body["reason"], "notification-title-invalid")

        status, body = self.post(path, {"action": "dismiss",
                                        "id": entry_id})
        self.assertEqual((status, body["dismissed"]), (200, True))
        status, body = self.post(path, {"action": "clear"})
        self.assertEqual((status, body["removed"]), (200, 0))
        status, body = self.post(path, {"action": "nada"})
        self.assertEqual((status, body["reason"]),
                         (400, "owner-notifications-action-invalid"))


class KernelAndResolverSyncTests(unittest.TestCase):
    def test_wireguard_built_into_kernel_fragment(self):
        fragment = (ROOT / "bootstrap/kernel/config/ordax.fragment") \
            .read_text(encoding="utf-8")
        self.assertIn("\nCONFIG_WIREGUARD=y\n", fragment)

    def test_resolver_sync_respects_custom_dns_marker(self):
        sync = RUNTIME / "resolver_sync.sh"
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            etc = root / "runtime" / "etc"
            etc.mkdir(parents=True)
            guest = etc / "resolv.conf"
            custom = ("# Managed by OrdaX owner DNS (custom). "
                      "Restore DHCP to undo.\nnameserver 1.1.1.1\n")
            guest.write_text(custom, encoding="utf-8")
            host_resolv = root / "host-resolv.conf"
            host_resolv.write_text("nameserver 192.168.0.1\n",
                                   encoding="utf-8")
            log = root / "sync.log"
            result = subprocess.run(
                ["sh", str(sync), str(root / "runtime"), str(log),
                 str(host_resolv)], text=True, capture_output=True)
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertEqual(guest.read_text(encoding="utf-8"), custom)
            self.assertIn("custom DNS present",
                          log.read_text(encoding="utf-8"))
            # Marker gone (DHCP restored): sync applies again.
            guest.write_text("nameserver 9.9.9.9\n", encoding="utf-8")
            result = subprocess.run(
                ["sh", str(sync), str(root / "runtime"), str(log),
                 str(host_resolv)], text=True, capture_output=True)
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertEqual(guest.read_text(encoding="utf-8"),
                             "nameserver 192.168.0.1\n")


if __name__ == "__main__":
    unittest.main()
