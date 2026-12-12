"""New stick MCP tools: file_watch, clipboard, notify, power,
wifi_connect, update_status. All offline with fakes/tmp dirs; the Wi-Fi
password and derived PSK must never appear in results or request logs
beyond the 0600 broker request file itself."""
import hashlib
import importlib.util
import json
import os
import stat
import tempfile
import threading
import time
import unittest
import unittest.mock
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def load_agent(state_dir):
    os.environ["ORDAX_STATE_DIR"] = str(state_dir)
    spec = importlib.util.spec_from_file_location(
        "stick_mcp_agent_new", ROOT / "system/services/mcp-agent/agent.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


class NewToolsTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        self.agent = load_agent(self.root / "state")
        self.agent.STATE_DIR = self.root / "state"
        (self.root / "state").mkdir(parents=True, exist_ok=True)

    def tearDown(self):
        self.tmp.cleanup()
        os.environ.pop("ORDAX_STATE_DIR", None)

    def call(self, tool, **args):
        out = self.agent.execute({"tool": tool, "arguments": args})
        self.assertTrue(out["ok"], out)
        return out["result"]

    def test_file_watch_start_poll_stop(self):
        watched = self.root / "tree"
        watched.mkdir()
        (watched / "a.txt").write_text("one")
        (watched / ".env").write_text("SECRET=1")
        started = self.call("file_watch", action="start",
                            paths=[str(watched)])
        self.assertGreaterEqual(started["skipped_sensitive"], 1)
        (watched / "b.txt").write_text("two")
        (watched / "a.txt").write_text("one-longer")
        polled = self.call("file_watch", action="poll", id=started["id"])
        self.assertTrue(polled["changed"])
        self.assertIn(str(watched / "b.txt"), polled["created"])
        self.assertIn(str(watched / "a.txt"), polled["modified"])
        again = self.call("file_watch", action="poll", id=started["id"])
        self.assertFalse(again["changed"])
        (watched / "b.txt").unlink()
        deleted = self.call("file_watch", action="poll", id=started["id"],
                            wait_seconds=2)
        self.assertIn(str(watched / "b.txt"), deleted["deleted"])
        self.assertTrue(self.call("file_watch", action="stop",
                                  id=started["id"])["stopped"])
        self.assertFalse(self.agent.execute(
            {"tool": "file_watch",
             "arguments": {"action": "poll", "id": started["id"]}})["ok"])
        # Sensitive root refused outright.
        self.assertFalse(self.agent.execute(
            {"tool": "file_watch", "arguments": {
                "action": "start",
                "paths": [str(watched / ".env")]}})["ok"])

    def test_clipboard_set_get_clear_via_fake_wl(self):
        store = self.root / "clip.txt"
        fake_dir = self.root / "bin"
        fake_dir.mkdir()
        (fake_dir / "wl-copy").write_text(
            "#!/bin/sh\nif [ \"$1\" = \"--clear\" ]; then : > "
            f"{store}; else cat > {store}; fi\n")
        (fake_dir / "wl-paste").write_text(
            f"#!/bin/sh\ncat {store}\n")
        for name in ("wl-copy", "wl-paste"):
            (fake_dir / name).chmod(0o755)
        env = {"WAYLAND_DISPLAY": "wayland-1",
               "XDG_RUNTIME_DIR": str(self.root)}
        with unittest.mock.patch.object(
                self.agent, "_input_tool",
                lambda name: str(fake_dir / name)), \
                unittest.mock.patch.object(
                    self.agent, "_session_env", lambda: dict(env)):
            status = self.call("clipboard", action="status")
            self.assertTrue(status["available"])
            self.call("clipboard", action="set", text="olá stick")
            got = self.call("clipboard", action="get")
            self.assertEqual(got["text"], "olá stick")
            self.call("clipboard", action="clear")
            self.assertEqual(self.call("clipboard", action="get")["text"],
                             "")
            self.assertFalse(self.agent.execute(
                {"tool": "clipboard",
                 "arguments": {"action": "set", "text": 3}})["ok"])
        # Honest unavailable without the binaries.
        with unittest.mock.patch.object(self.agent, "_input_tool",
                                        lambda name: None):
            out = self.agent.execute(
                {"tool": "clipboard", "arguments": {"action": "get"}})
            self.assertFalse(out["ok"])
            self.assertIn("clipboard unavailable", out["error"])

    def test_clipboard_set_failure_names_wl_copy_reason(self):
        fake_dir = self.root / "bin-fail"
        fake_dir.mkdir()
        (fake_dir / "wl-copy").write_text(
            "#!/bin/sh\necho 'wl-copy: failed to connect to wayland "
            "display' >&2\nexit 1\n")
        (fake_dir / "wl-paste").write_text("#!/bin/sh\nexit 1\n")
        for name in ("wl-copy", "wl-paste"):
            (fake_dir / name).chmod(0o755)
        env = {"WAYLAND_DISPLAY": "wayland-1",
               "XDG_RUNTIME_DIR": str(self.root)}
        with unittest.mock.patch.object(
                self.agent, "_input_tool",
                lambda name: str(fake_dir / name)), \
                unittest.mock.patch.object(
                    self.agent, "_session_env", lambda: dict(env)):
            for action in ("set", "clear"):
                args = {"action": action}
                if action == "set":
                    args["text"] = "hello"
                out = self.agent.execute(
                    {"tool": "clipboard", "arguments": args})
                self.assertFalse(out["ok"])
                self.assertIn("clipboard " + action + " failed",
                              out["error"])
                self.assertIn("failed to connect to wayland display",
                              out["error"])

    def test_clipboard_set_serving_child_does_not_block(self):
        # wl-copy forks a child that keeps serving the selection and
        # inherits stderr; capturing stderr in a pipe would block the
        # set until that child exits. The set must return as soon as
        # the parent exits, with the child still alive.
        fake_dir = self.root / "bin-fork"
        fake_dir.mkdir()
        (fake_dir / "wl-copy").write_text(
            "#!/bin/sh\ncat > /dev/null\n(sleep 20) &\nexit 0\n")
        (fake_dir / "wl-paste").write_text("#!/bin/sh\nexit 0\n")
        for name in ("wl-copy", "wl-paste"):
            (fake_dir / name).chmod(0o755)
        env = {"WAYLAND_DISPLAY": "wayland-1",
               "XDG_RUNTIME_DIR": str(self.root)}
        with unittest.mock.patch.object(
                self.agent, "_input_tool",
                lambda name: str(fake_dir / name)), \
                unittest.mock.patch.object(
                    self.agent, "_session_env", lambda: dict(env)):
            started = time.monotonic()
            out = self.agent.execute(
                {"tool": "clipboard",
                 "arguments": {"action": "set", "text": "hello"}})
            elapsed = time.monotonic() - started
        self.assertTrue(out["ok"], out)
        self.assertLess(elapsed, 10)


    def test_clipboard_get_hanging_wl_paste_times_out_named(self):
        fake_dir = self.root / "bin-hang"
        fake_dir.mkdir()
        # wl-paste prints a partial payload, then a child process
        # keeps the stdout pipe open for 30s. Killing only the shell
        # leaves that child holding the pipe, so a plain proc.kill()
        # leaves the read blocked for the child's whole lifetime and
        # the failure surfaces as a bare "exit -9".
        (fake_dir / "wl-paste").write_text(
            "#!/bin/sh\nprintf 'partial-text'\nsleep 30\n")
        (fake_dir / "wl-copy").write_text("#!/bin/sh\ncat > /dev/null\n")
        for name in ("wl-copy", "wl-paste"):
            (fake_dir / name).chmod(0o755)
        env = {"WAYLAND_DISPLAY": "wayland-1",
               "XDG_RUNTIME_DIR": str(self.root)}
        with unittest.mock.patch.object(
                self.agent, "_input_tool",
                lambda name: str(fake_dir / name)), \
                unittest.mock.patch.object(
                    self.agent, "_session_env", lambda: dict(env)):
            started = time.monotonic()
            out = self.agent.execute(
                {"tool": "clipboard", "arguments": {"action": "get"}})
            elapsed = time.monotonic() - started
        self.assertFalse(out["ok"])
        self.assertIn("clipboard get timed out after 5s", out["error"])
        self.assertLess(elapsed, 15)

    def test_notify_post_list_dismiss_store_compat(self):
        posted = self.call("notify", action="post", title="Backup",
                           message="concluído", level="success")
        entry = posted["posted"]
        self.assertEqual(entry["sourceId"], "mcp")
        self.assertFalse(entry["read"])
        store = self.root / "state" / "notifications.json"
        record = json.loads(store.read_text())
        self.assertEqual(record["schema"], "ordax.owner-notifications/1")
        self.assertEqual(stat.S_IMODE(store.stat().st_mode), 0o600)
        listed = self.call("notify", action="list", unread_only=True)
        self.assertEqual(listed["unread"], 1)
        self.assertTrue(self.call("notify", action="dismiss",
                                  id=entry["id"])["dismissed"])
        self.assertEqual(self.call("notify", action="list")["entries"], [])
        self.assertFalse(self.agent.execute(
            {"tool": "notify", "arguments": {
                "action": "post", "title": "x" * 97,
                "message": "y"}})["ok"])
        # Corrupt store is named, never wiped.
        store.write_text("{nope")
        out = self.agent.execute({"tool": "notify",
                                  "arguments": {"action": "list"}})
        self.assertFalse(out["ok"])
        self.assertIn("notifications-store-corrupt", out["error"])
        self.assertEqual(store.read_text(), "{nope")

    def _fake_power(self, *, hibernate_ok=True):
        power = self.root / "sys-power"
        power.mkdir(exist_ok=True)
        (power / "state").write_text("freeze mem disk\n")
        (power / "disk").write_text("[platform] shutdown test_resume\n")
        (power / "resume").write_text("8:2\n" if hibernate_ok else "0:0\n")
        swaps = self.root / "swaps"
        swaps.write_text(
            "Filename Type Size Used Priority\n"
            "/state/swapfile file 2097152 0 -2\n"
            "/dev/zram0 partition 1048576 0 100\n")
        cmdline = self.root / "cmdline"
        cmdline.write_text("quiet\n")
        supply = self.root / "power_supply" / "BAT0"
        supply.mkdir(parents=True)
        (supply / "type").write_text("Battery\n")
        (supply / "status").write_text("Discharging\n")
        (supply / "capacity").write_text("73\n")
        self.agent.SYS_POWER_DIR = power
        self.agent.PROC_SWAPS_FILE = swaps
        self.agent.PROC_CMDLINE_FILE = cmdline
        self.agent.POWER_SUPPLY_DIR = self.root / "power_supply"
        return power

    def test_power_status_and_hibernate_write(self):
        power = self._fake_power()
        status = self.call("power", action="status")
        self.assertEqual(status["supported_actions"],
                         ["suspend", "hibernate"])
        self.assertEqual(status["power_supplies"][0]["capacity_percent"],
                         73)
        self.assertTrue(status["hibernate"]["swap"][0]
                        ["hibernate_usable"])
        self.assertFalse(status["hibernate"]["swap"][1]
                         ["hibernate_usable"])
        done = self.call("power", action="hibernate")
        self.assertTrue(done["resumed"])
        self.assertEqual((power / "state").read_text().strip(), "disk")
        self.assertEqual((power / "disk").read_text().strip(), "platform")

    def test_power_hibernate_refused_without_resume(self):
        power = self._fake_power(hibernate_ok=False)
        status = self.call("power", action="status")
        self.assertEqual(status["hibernate"]["reason"],
                         "hibernate-swap-resume-absent")
        out = self.agent.execute({"tool": "power",
                                  "arguments": {"action": "hibernate"}})
        self.assertFalse(out["ok"])
        self.assertIn("hibernate-swap-resume-absent", out["error"])
        # Nothing was written.
        self.assertEqual((power / "state").read_text().strip(),
                         "freeze mem disk")

    def test_wifi_connect_broker_protocol_no_secret_leak(self):
        session = self.root / "session"
        session.mkdir()
        control = session / "network-control"
        os.mkfifo(control, 0o600)
        os.chmod(control, 0o600)
        self.agent.SESSION_DIR = session
        captured = {}

        def broker():
            with open(control, "rb") as fifo:
                fifo.read()
            request = (session / "network-request").read_text()
            captured["request"] = request
            captured["mode"] = stat.S_IMODE(
                (session / "network-request").stat().st_mode)
            request_id = request.splitlines()[0]
            (session / "network-response").write_text(
                f"{request_id}\tok\twlan0\tconnected\n")

        thread = threading.Thread(target=broker, daemon=True)
        thread.start()
        result = self.call("wifi_connect", ssid="Casa",
                           password="senha-secreta-123",
                           timeout_seconds=10)
        thread.join(timeout=5)
        self.assertEqual(result["interface"], "wlan0")
        self.assertEqual(result["detail"], "connected")
        self.assertNotIn("senha-secreta-123", json.dumps(result))
        lines = captured["request"].splitlines()
        self.assertEqual(lines[1], "connect")
        self.assertEqual(bytes.fromhex(lines[2]).decode(), "Casa")
        expected_psk = hashlib.pbkdf2_hmac(
            "sha1", b"senha-secreta-123", b"Casa", 4096, dklen=32).hex()
        self.assertEqual(lines[3], expected_psk)
        self.assertNotIn("senha-secreta-123", captured["request"])
        self.assertEqual(captured["mode"], 0o600)
        # Request file cleaned up (it carried the PSK).
        self.assertFalse((session / "network-request").exists())
        # Validation: short password and bad ssid refused before broker.
        self.assertFalse(self.agent.execute(
            {"tool": "wifi_connect", "arguments": {
                "ssid": "Casa", "password": "curta"}})["ok"])

    def test_wifi_connect_broker_down_is_named(self):
        self.agent.SESSION_DIR = self.root / "no-session"
        out = self.agent.execute(
            {"tool": "wifi_connect",
             "arguments": {"ssid": "Casa", "password": "senha-longa-1",
                           "timeout_seconds": 5}})
        self.assertFalse(out["ok"])
        self.assertIn("wifi", out["error"])
        self.assertNotIn("senha-longa-1", out["error"])

    def test_update_status_detailed_redacted(self):
        run_dir = self.root / "run-update"
        run_dir.mkdir()
        self.agent.UPDATE_RUN_DIR = run_dir
        (run_dir / "state.json").write_text(json.dumps({
            "sourceSha": "a" * 40, "targetSha": "b" * 40,
            "status": "error", "phase": "checking",
            "lastError": "remote-check-dns",
            "checkedAt": "2026-12-12T00:00:00Z",
            "secretField": "must-not-cross"}))
        (run_dir / "healthy-sha").write_text("a" * 40 + "\n")
        (run_dir / "manual-check-request").write_text("check-main\n")
        state = self.root / "state"
        (state / "current-commit").write_text("a" * 40 + "\n")
        native = state / "native-state"
        native.mkdir(parents=True)
        (native / "update-history.tsv").write_text(
            f"221\t2026-12-12T01:00:00Z\t{'a' * 40}\thot\tapplied\t3\t1\n")
        result = self.call("update_status")
        self.assertEqual(result["state"]["status"], "error")
        self.assertNotIn("secretField", result["state"])
        self.assertEqual(result["remote_check_reason"], "dns")
        self.assertTrue(result["manual_check_pending"])
        self.assertEqual(result["current_commit"], "a" * 40)
        self.assertEqual(result["history"][0]["result"], "applied")
        self.assertIsNotNone(result["state_age_seconds"])


if __name__ == "__main__":
    unittest.main()
