import importlib.util
import json
import os
import urllib.error
import urllib.request
import stat
import struct
import tempfile
import time
import unittest
import unittest.mock
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def load(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


class StickMcpAgentTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        os.environ["ORDAX_STATE_DIR"] = self.tmp.name
        self.agent = load("stick_mcp_agent", ROOT / "system/services/mcp-agent/agent.py")

    def tearDown(self):
        self.tmp.cleanup()
        os.environ.pop("ORDAX_STATE_DIR", None)

    def test_no_key_agent_stays_off(self):
        self.assertIsNone(self.agent.load_key())
        self.assertEqual(self.agent.main(), 0)

    def test_preprovisioned_key_loaded(self):
        key_dir = Path(self.tmp.name) / "mcp"
        key_dir.mkdir(parents=True)
        (key_dir / "key").write_text("k" * 40 + "\n")
        self.assertEqual(self.agent.load_key(), "k" * 40)

    def test_tools_execute(self):
        self.assertTrue(self.agent.execute({"tool": "system_info"})["ok"])
        out = self.agent.execute(
            {"tool": "terminal_exec", "arguments": {"command": "echo oi"}})
        self.assertEqual(out["result"]["output"].strip(), "oi")
        self.assertFalse(self.agent.execute({"tool": "nope"})["ok"])

    def test_run_output_is_bounded_tail_not_whole_stream(self):
        out = self.agent._run(
            ["/bin/sh", "-c",
             "head -c 2000000 /dev/zero | tr '\\0' x; echo FIM"],
            timeout=30)
        self.assertEqual(out["exit_code"], 0)
        self.assertTrue(out["output_truncated"])
        self.assertGreater(out["output_bytes"], 2_000_000)
        self.assertLessEqual(len(out["output"]),
                             self.agent.MAX_OUTPUT + 100)
        self.assertTrue(out["output"].rstrip().endswith("FIM"))

    def test_run_timeout_kills_whole_group_and_redacts(self):
        marker = Path(self.tmp.name) / "orphan-survived"
        out = self.agent._run(
            ["/bin/sh", "-c",
             "echo 'token=supersecretvalue'; "
             f"(sleep 2; touch {marker}) & sleep 30"],
            timeout=1)
        self.assertEqual(out["exit_code"], 124)
        self.assertIn("[timeout]", out["output"])
        self.assertNotIn("supersecretvalue", out["output"])
        time.sleep(2.5)
        self.assertFalse(marker.exists(),
                         "timeout orphan kept running after _run returned")

    def test_system_info_reports_github_token_presence_only(self):
        info = self.agent.execute({"tool": "system_info"})["result"]
        self.assertIs(info["github_token_provisioned"], False)
        token_dir = Path(self.tmp.name) / "mcp"
        token_dir.mkdir(parents=True, exist_ok=True)
        (token_dir / "github-token").write_text("t" * 40 + "\n")
        info = self.agent.execute({"tool": "system_info"})["result"]
        self.assertIs(info["github_token_provisioned"], True)
        self.assertNotIn("t" * 40, json.dumps(info))

    def test_builder_seeds_key_0600_or_nothing(self):
        builder = load("owner_usb_builder", ROOT / "tools/owner-usb-dev-image/build.py")
        mount = Path(self.tmp.name) / "mnt"
        mount.mkdir()
        os.environ.pop("ORDAX_STICK_MCP_KEY", None)
        self.assertFalse(builder.seed_mcp_key(mount))
        self.assertFalse((mount / "state/ordax/mcp/key").exists())
        os.environ["ORDAX_STICK_MCP_KEY"] = "s" * 40
        try:
            self.assertTrue(builder.seed_mcp_key(mount))
        finally:
            os.environ.pop("ORDAX_STICK_MCP_KEY", None)
        key = mount / "state/ordax/mcp/key"
        self.assertEqual(key.read_text().strip(), "s" * 40)
        self.assertEqual(stat.S_IMODE(key.stat().st_mode), 0o600)

    def test_autostart_contract_fail_soft(self):
        text = (ROOT / "system/surface/bin/ordax-surface").read_text()
        self.assertIn("ensure_mcp_agent()", text)
        self.assertIn(
            "stick MCP agent bootstrap failed; continuing Surface startup", text)
        self.assertIn('MCP_AGENT_SOURCE=$SYSTEM_ROOT/services/mcp-agent/agent.py', text)
        workflow = (ROOT / ".github/workflows/dev-base-channel.yml").read_text()
        self.assertIn("ORDAX_STICK_MCP_KEY: ${{ secrets.ORDAX_STICK_MCP_KEY }}", workflow)
        self.assertIn("ORDAX_STICK_GITHUB_TOKEN: ${{ secrets.ORDAX_STICK_GITHUB_TOKEN }}", workflow)
        self.assertIn("Report seeded-credential provisioning", workflow)

    def test_background_process_lifecycle(self):
        started = self.agent.execute({"tool": "process_start", "arguments": {
            "command": "echo bg-oi; sleep 30"}})
        self.assertTrue(started["ok"], started)
        proc_id = started["result"]["id"]
        self.assertTrue(started["result"]["running"])
        deadline = time.time() + 5
        log = {}
        while time.time() < deadline:
            log = self.agent.execute({"tool": "process_log", "arguments": {
                "id": proc_id}})["result"]
            if "bg-oi" in log["output"]:
                break
            time.sleep(0.1)
        self.assertIn("bg-oi", log["output"])
        self.assertGreater(log["next_offset"], 0)
        listed = self.agent.execute({"tool": "process_list"})["result"]
        self.assertIn(proc_id, [b["id"] for b in listed["background"]])
        killed = self.agent.execute({"tool": "process_kill", "arguments": {
            "id": proc_id}})["result"]
        self.assertFalse(killed["running"])
        self.assertFalse(self.agent.execute(
            {"tool": "process_log", "arguments": {"id": "nope"}})["ok"])

    def test_background_process_survives_agent_restart(self):
        started = self.agent.execute({"tool": "process_start", "arguments": {
            "command": "echo bg-restart; sleep 30"}})
        self.assertTrue(started["ok"], started)
        proc_id = started["result"]["id"]
        # Registry sidecar is on disk next to the log.
        sidecar = Path(self.tmp.name) / "mcp" / "processes" / f"{proc_id}.json"
        self.assertTrue(sidecar.exists())
        # A fresh module is a restarted agent: empty in-memory registry,
        # same state dir. The process (own session) outlives the agent.
        fresh = load("stick_mcp_agent_fresh",
                     ROOT / "system/services/mcp-agent/agent.py")
        self.assertEqual(fresh._BG, {})
        try:
            deadline = time.time() + 5
            log = {}
            while time.time() < deadline:
                log = fresh.execute({"tool": "process_log", "arguments": {
                    "id": proc_id}})["result"]
                if "bg-restart" in log["output"]:
                    break
                time.sleep(0.1)
            self.assertIn("bg-restart", log["output"])
            self.assertTrue(log["recovered"])
            listed = fresh.execute({"tool": "process_list"})["result"]
            entry = [b for b in listed["background"] if b["id"] == proc_id]
            self.assertEqual(len(entry), 1)
            self.assertTrue(entry[0]["running"])
            killed = fresh.execute({"tool": "process_kill", "arguments": {
                "id": proc_id}})["result"]
            self.assertFalse(killed["running"])
        finally:
            # Reap via the original owner so no sleep leaks from the test.
            self.agent.execute({"tool": "process_kill", "arguments": {
                "id": proc_id}})

    def test_background_process_recovery_dead_and_pid_reuse(self):
        import subprocess as sp
        started = self.agent.execute({"tool": "process_start", "arguments": {
            "command": "echo bg-done"}})
        proc_id = started["result"]["id"]
        deadline = time.time() + 5
        while time.time() < deadline:
            snap = self.agent.execute({"tool": "process_list"})["result"]
            mine = [b for b in snap["background"] if b["id"] == proc_id][0]
            if not mine["running"]:
                break
            time.sleep(0.1)
        self.assertFalse(mine["running"])
        fresh = load("stick_mcp_agent_fresh2",
                     ROOT / "system/services/mcp-agent/agent.py")
        listed = fresh.execute({"tool": "process_list"})["result"]
        entry = [b for b in listed["background"] if b["id"] == proc_id][0]
        self.assertFalse(entry["running"])
        # The real exit code died with the old agent: reported unknown.
        self.assertIsNone(entry["exit_code"])
        log = fresh.execute({"tool": "process_log", "arguments": {
            "id": proc_id}})["result"]
        self.assertIn("bg-done", log["output"])
        # A sidecar naming a live but unrelated pid (pid reuse) with a
        # mismatched start-time identity is dead on arrival and a kill
        # attempt must never signal the unrelated process.
        victim = sp.Popen(["sleep", "30"])
        try:
            fake_id = "p99-1700000000"
            proc_dir = Path(self.tmp.name) / "mcp" / "processes"
            (proc_dir / f"{fake_id}.json").write_text(json.dumps({
                "id": fake_id, "pid": victim.pid, "command": "sleep 30",
                "started_at": 1700000000.0, "start_ticks": 12345}))
            (proc_dir / f"{fake_id}.log").write_text("")
            listed = fresh.execute({"tool": "process_list"})["result"]
            fake = [b for b in listed["background"] if b["id"] == fake_id][0]
            self.assertFalse(fake["running"])
            fresh.execute({"tool": "process_kill", "arguments": {
                "id": fake_id}})
            self.assertIsNone(victim.poll())
        finally:
            victim.kill()
            victim.wait()
        # Ids are registry keys, never paths.
        self.assertFalse(fresh.execute({"tool": "process_log", "arguments": {
            "id": "../key"}})["ok"])


    def test_process_kill_escalates_when_term_ignored(self):
        started = self.agent.execute({"tool": "process_start", "arguments": {
            "command": "trap '' TERM; echo armed; sleep 300"}})
        self.assertTrue(started["ok"], started)
        proc_id = started["result"]["id"]
        # "armed" is echoed only after the trap is installed, so the
        # SIGTERM below really is ignored and only escalation can kill.
        deadline = time.time() + 5
        output = ""
        while time.time() < deadline:
            output = self.agent.execute({"tool": "process_log", "arguments": {
                "id": proc_id}})["result"]["output"]
            if "armed" in output:
                break
            time.sleep(0.1)
        self.assertIn("armed", output)
        killed = self.agent.execute({"tool": "process_kill", "arguments": {
            "id": proc_id}})["result"]
        self.assertFalse(killed["running"])
        self.assertEqual(killed["exit_code"], -9)

    def test_read_offset_limit_and_write_append(self):
        path = str(Path(self.tmp.name) / "f.txt")
        self.agent.execute({"tool": "write_text_file", "arguments": {
            "path": path, "content": "abcdef"}})
        self.agent.execute({"tool": "write_text_file", "arguments": {
            "path": path, "content": "gh", "append": True}})
        out = self.agent.execute({"tool": "read_text_file", "arguments": {
            "path": path, "offset": 2, "limit": 3}})["result"]
        self.assertEqual(out["content"], "cde")
        self.assertEqual(out["next_offset"], 5)
        self.assertEqual(out["size"], 8)
        self.assertFalse(out["eof"])

    def test_write_text_file_interrupted_write_keeps_original(self):
        # An interrupted write (power cut / ENOSPC mid-write) must
        # never destroy the previous good content: the tool stages
        # the new content and only replaces the target once complete.
        path = Path(self.tmp.name) / "config.txt"
        path.write_text("original", encoding="utf-8")
        real_write = os.write
        state = {"failed": False}

        def dying_write(fd, data):
            if not state["failed"]:
                state["failed"] = True
                real_write(fd, bytes(data[:4]))
                raise OSError(28, "No space left on device")
            return real_write(fd, data)

        with unittest.mock.patch.object(os, "write", dying_write):
            with self.assertRaises(OSError):
                self.agent.tool_write_text_file(
                    {"path": str(path), "content": "brand-new-content"})
        self.assertEqual(path.read_text(encoding="utf-8"), "original")
        self.assertEqual([p.name for p in Path(self.tmp.name).iterdir()],
                         ["config.txt"])

    def test_write_text_file_atomic_replace_append_and_mode(self):
        path = Path(self.tmp.name) / "notes.txt"
        out = self.agent.execute({"tool": "write_text_file", "arguments": {
            "path": str(path), "content": "abc"}})["result"]
        self.assertEqual(out["bytes"], 3)
        self.assertFalse(out["appended"])
        os.chmod(path, 0o640)
        out = self.agent.execute({"tool": "write_text_file", "arguments": {
            "path": str(path), "content": "de", "append": True}})["result"]
        self.assertTrue(out["appended"])
        self.assertEqual(out["bytes"], 5)
        self.assertEqual(path.read_text(encoding="utf-8"), "abcde")
        # The replace preserves the permissions the file already had.
        self.assertEqual(stat.S_IMODE(path.stat().st_mode), 0o640)
        self.assertEqual([p.name for p in Path(self.tmp.name).iterdir()],
                         ["notes.txt"])

    def test_write_text_file_through_symlink_keeps_link(self):
        real = Path(self.tmp.name) / "real.txt"
        real.write_text("old", encoding="utf-8")
        link = Path(self.tmp.name) / "link.txt"
        link.symlink_to(real)
        self.agent.execute({"tool": "write_text_file", "arguments": {
            "path": str(link), "content": "new"}})
        self.assertTrue(link.is_symlink())
        self.assertEqual(real.read_text(encoding="utf-8"), "new")

    def test_lan_body_cap_is_16_mib(self):
        self.assertEqual(self.agent.LAN_MAX_REQUEST, 16 * 1_048_576)

    def test_update_now_writes_supervisor_request(self):
        run_dir = Path(self.tmp.name) / "run-update"
        self.agent.UPDATE_RUN_DIR = run_dir
        out = self.agent.execute({"tool": "update_now", "arguments": {}})
        self.assertTrue(out["ok"], out)
        self.assertEqual(
            (run_dir / "manual-check-request").read_text().strip(),
            "check-main")
        self.assertTrue(out["result"]["pending"])
        self.assertFalse(self.agent.execute(
            {"tool": "update_now", "arguments": {"action": "bogus"}})["ok"])

    def test_logs_tail_and_unknown(self):
        log_path = Path(self.tmp.name) / "update.log"
        log_path.write_text("\n".join(f"line{i}" for i in range(10)))
        self.agent.LOG_FILES["update"] = log_path
        out = self.agent.execute({"tool": "logs", "arguments": {
            "name": "update", "lines": 2}})["result"]
        self.assertEqual(out["update"]["tail"], "line8\nline9")
        self.assertFalse(self.agent.execute(
            {"tool": "logs", "arguments": {"name": "nope"}})["ok"])

    def test_crash_bundle_bounded_redacted_with_boot_timing(self):
        run_dir = Path(self.tmp.name) / "run-update"
        run_dir.mkdir()
        self.agent.UPDATE_RUN_DIR = run_dir
        (run_dir / "healthy-sha").write_text("a" * 40 + "\n")
        (run_dir / "surface-heartbeat.json").write_text(json.dumps(
            {"sourceSha": "b" * 40, "bootId": "c" * 32,
             "observedEpoch": 123}))
        (run_dir / "guardian.log").write_text("guardian line\n")
        key_dir = Path(self.tmp.name) / "mcp"
        key_dir.mkdir(parents=True, exist_ok=True)
        (key_dir / "key").write_text("k" * 40)
        log_path = Path(self.tmp.name) / "host.log"
        log_path.write_text("\n".join([
            "boot ok",
            "psk=hunter2psk ssid=Casa",
            "Authorization: Bearer abcdefghij",
            "token: ghp_shouldnotleak",
            "clone https://user:s3cretpass@example.com/repo",
            "key is " + "k" * 40,
            "sha " + "d" * 40 + " kept",
        ]))
        self.agent.LOG_FILES = {"host": log_path}
        out = self.agent.execute({"tool": "crash_bundle",
                                  "arguments": {"lines": 50}})
        self.assertTrue(out["ok"], out)
        bundle = out["result"]
        blob = json.dumps(bundle)
        self.assertEqual(bundle["schema"], "ordax.crash-bundle/1")
        self.assertLessEqual(len(blob.encode()),
                             self.agent.CRASH_BUNDLE_MAX_BYTES + 64)
        for leaked in ("hunter2psk", "abcdefghij", "ghp_shouldnotleak",
                       "s3cretpass", "k" * 40, "c" * 32):
            self.assertNotIn(leaked, blob)
        self.assertIn("[redacted]", blob)
        self.assertIn("d" * 40, blob)  # git SHAs stay useful
        self.assertEqual(bundle["state"]["healthy_sha"], "a" * 40)
        self.assertEqual(
            bundle["state"]["surface_heartbeat"],
            {"sourceSha": "b" * 40, "observedEpoch": 123})
        self.assertIn("guardian line", bundle["logs"]["guardian"]["tail"])
        timing = bundle["boot_timing"]
        self.assertIn("generated_at_epoch", timing)
        self.assertIn("uptime_seconds", timing)
        self.assertIn("modified_seconds_after_boot",
                      bundle["logs"]["host"])
        # logs tool shares the same redaction (root cause, not bundle-only)
        tail = self.agent.execute({"tool": "logs", "arguments": {
            "name": "host", "lines": 50}})["result"]["host"]["tail"]
        self.assertNotIn("hunter2psk", tail)

    def test_crash_bundle_truncates_to_ceiling(self):
        log_path = Path(self.tmp.name) / "big.log"
        log_path.write_text("\n".join(
            f"line{i} " + "x" * 200 for i in range(500)))
        self.agent.LOG_FILES = {f"log{i}": log_path for i in range(12)}
        self.agent.UPDATE_RUN_DIR = Path(self.tmp.name) / "no-run"
        bundle = self.agent.execute({"tool": "crash_bundle",
                                     "arguments": {"lines": 500}})["result"]
        self.assertTrue(bundle["truncated"])
        self.assertLessEqual(
            len(json.dumps(bundle).encode()),
            self.agent.CRASH_BUNDLE_MAX_BYTES + 64)

    def test_network_status_shape_no_secrets(self):
        out = self.agent.execute({"tool": "network_status"})
        self.assertTrue(out["ok"], out)
        self.assertEqual(set(out["result"]), {
            "hostname", "mdns_name", "lan_port", "primary_ip",
            "lan_scheme", "lan_auth", "lan_tls_fingerprint_sha256",
            "lan_tls_spki_pin_sha256", "lan_tls_error",
            "lan_url", "lan_ip_url", "addresses", "routes", "wifi"})
        self.assertEqual(out["result"]["lan_auth"],
                         "derived-hmac-sha256-v1")
        self.assertEqual(out["result"]["mdns_name"], "ordax.local")
        self.assertEqual(out["result"]["lan_port"], 17641)
        self.assertNotIn("psk", str(out["result"]).lower())

    def test_host_tools_run_through_host_root_not_chroot_paths(self):
        # /sbin/ip and /usr/sbin/wpa_cli exist only in the host rootfs;
        # the agent lives in the graphical chroot.
        root = Path(self.tmp.name) / "host-root"
        for relative in ("sbin/ip", "usr/sbin/wpa_cli"):
            tool = root / relative
            tool.parent.mkdir(parents=True, exist_ok=True)
            tool.write_text("#!/bin/sh\n")
            tool.chmod(0o755)
        self.agent.HOST_ROOT = root
        with unittest.mock.patch.object(
                self.agent.shutil, "which",
                lambda name: "/bin/busybox" if name == "busybox" else None):
            self.assertEqual(
                self.agent._host_tool_argv("/sbin/ip", ["addr", "show"]),
                ["/bin/busybox", "chroot", str(root),
                 "/sbin/ip", "addr", "show"])
            self.assertEqual(
                self.agent._host_tool_argv("/usr/sbin/wpa_cli", ["status"]),
                ["/bin/busybox", "chroot", str(root),
                 "/usr/sbin/wpa_cli", "status"])
            self.assertIsNone(
                self.agent._host_tool_argv("/sbin/no-such-tool", []))

    def test_mdns_answers_ordax_local_only(self):
        def query(name, qtype=1):
            return (struct.pack(">HHHHHH", 0x1234, 0, 1, 0, 0, 0)
                    + self.agent._dns_name(name)
                    + struct.pack(">HH", qtype, 1))
        resp = self.agent.mdns_response_for(query("ordax.local"), "192.168.1.50")
        self.assertIsNotNone(resp)
        self.assertIn(bytes([192, 168, 1, 50]), resp)
        self.assertEqual(struct.unpack(">H", resp[6:8])[0], 1)  # one answer
        srv = self.agent.mdns_response_for(
            query("_ordax-mcp._tcp.local", 33), "192.168.1.50")
        self.assertIn(struct.pack(">H", 17641), srv)
        self.assertIsNone(self.agent.mdns_response_for(
            query("other.local"), "192.168.1.50"))
        self.assertIsNone(self.agent.mdns_response_for(b"short", "1.2.3.4"))
        # IP change is just a new answer with the new address.
        resp2 = self.agent.mdns_response_for(query("ordax.local"), "10.0.0.7")
        self.assertIn(bytes([10, 0, 0, 7]), resp2)

    def test_hostname_and_panel_show_direct_access(self):
        network = (ROOT / "bootstrap/dev-base/ordax-network").read_text()
        self.assertIn("ensure_hostname", network)
        self.assertIn("/proc/sys/kernel/hostname", network)
        panel = (ROOT / "system/surface/ui/network-quick-panel.mjs").read_text()
        self.assertIn("ordax.local:17641", panel)
        self.assertIn('dataset.observation = "lan-access"', panel)

    def test_screenshot_honest_error_without_grim(self):
        original = self.agent.shutil.which
        self.agent.shutil.which = lambda _name: None
        try:
            with unittest.mock.patch.object(
                    self.agent.os.path, "exists", return_value=False):
                out = self.agent.execute({"tool": "screenshot"})
        finally:
            self.agent.shutil.which = original
        # On a dev box /usr/bin/grim may exist; either an image or an
        # honest error naming grim/session is acceptable, never a fake.
        if not out["ok"]:
            self.assertTrue("grim" in out["error"]
                            or "Wayland" in out["error"], out)

    def _wayland_dir(self, stale=(), live=()):
        """Runtime dir with stale socket files and live listeners."""
        import socket as _socket
        runtime = Path(self.tmp.name) / "runtime"
        runtime.mkdir(exist_ok=True)
        closers = []
        for name in stale:
            sock = _socket.socket(_socket.AF_UNIX, _socket.SOCK_STREAM)
            sock.bind(str(runtime / name))
            sock.close()  # file stays behind, nobody listens
        for name in live:
            sock = _socket.socket(_socket.AF_UNIX, _socket.SOCK_STREAM)
            sock.bind(str(runtime / name))
            sock.listen(4)
            closers.append(sock)
        self.addCleanup(lambda: [s.close() for s in closers])
        return runtime

    def _session_env(self, extra_env):
        # Isolate the /proc compositor scan: the dev box may run other
        # processes whose cmdline mentions the session; an empty fake
        # /proc makes the socket scan the only discovery source here.
        empty_proc = Path(self.tmp.name) / "empty-proc"
        empty_proc.mkdir(exist_ok=True)
        real_path = Path

        def fake_path(*args):
            if args and str(args[0]) == "/proc":
                return empty_proc
            return real_path(*args)

        with unittest.mock.patch.object(self.agent, "Path", fake_path), \
                unittest.mock.patch.dict(os.environ, extra_env):
            os.environ.pop("WAYLAND_DISPLAY", None)
            os.environ.pop("XDG_RUNTIME_DIR", None)
            os.environ.update(
                {k: v for k, v in extra_env.items() if v is not None})
            return self.agent._session_env()

    def _screenshot_with_run(self, run):
        with unittest.mock.patch.object(self.agent.subprocess, "run", run), \
                unittest.mock.patch.object(
                    self.agent.shutil, "which",
                    lambda _name: "/usr/bin/grim"), \
                unittest.mock.patch.object(
                    self.agent, "_session_env",
                    lambda: {"WAYLAND_DISPLAY": "wayland-0",
                             "XDG_RUNTIME_DIR": "/run/user/1000"}):
            return self.agent.execute({"tool": "screenshot"})

    def test_screenshot_rejects_non_png_and_truncated_output(self):
        class Done:
            def __init__(self, out):
                self.returncode, self.stdout, self.stderr = 0, out, b""
        for payload in (b"this is not a png at all........",
                        b"\x89PNG\r\n\x1a\n" + b"\x00" * 64):
            out = self._screenshot_with_run(
                lambda *a, **k: Done(payload))
            self.assertFalse(out["ok"], out)
            self.assertIn("incomplete or non-PNG", out["error"], out)

    def test_screenshot_accepts_complete_png(self):
        png = (b"\x89PNG\r\n\x1a\n" + b"\x00" * 32
               + b"\x00\x00\x00\x00IEND\xaeB`\x82")

        class Done:
            returncode, stdout, stderr = 0, png, b""
        out = self._screenshot_with_run(lambda *a, **k: Done())
        self.assertTrue(out["ok"], out)
        self.assertEqual(out["result"]["bytes"], len(png))

    def test_screenshot_timeout_is_named_screenshot_failure(self):
        import subprocess as _sp

        def slow(*a, **k):
            raise _sp.TimeoutExpired(cmd="grim", timeout=15)
        out = self._screenshot_with_run(slow)
        self.assertFalse(out["ok"], out)
        self.assertIn("screenshot failed: grim timed out", out["error"], out)
        self.assertNotIn("TimeoutExpired", out["error"], out)


    def test_session_env_skips_stale_socket_for_live_one(self):
        runtime = self._wayland_dir(stale=("wayland-0",), live=("wayland-1",))
        env = self._session_env({"ORDAX_SESSION_DIR": str(runtime)})
        self.assertEqual(env.get("WAYLAND_DISPLAY"), "wayland-1")
        self.assertEqual(env.get("XDG_RUNTIME_DIR"), str(runtime))

    def test_session_env_ignores_dead_inherited_session(self):
        runtime = self._wayland_dir(live=("wayland-1",))
        env = self._session_env({
            "WAYLAND_DISPLAY": "wayland-9",
            "XDG_RUNTIME_DIR": str(runtime),
            "ORDAX_SESSION_DIR": str(runtime)})
        self.assertEqual(env.get("WAYLAND_DISPLAY"), "wayland-1")

    def test_session_env_keeps_live_inherited_session(self):
        runtime = self._wayland_dir(live=("wayland-3",))
        env = self._session_env({
            "WAYLAND_DISPLAY": "wayland-3",
            "XDG_RUNTIME_DIR": str(runtime),
            "ORDAX_SESSION_DIR": str(runtime)})
        self.assertEqual(env.get("WAYLAND_DISPLAY"), "wayland-3")
        self.assertEqual(env.get("XDG_RUNTIME_DIR"), str(runtime))

    def test_screenshot_uses_live_socket_not_stale_one(self):
        runtime = self._wayland_dir(stale=("wayland-0",), live=("wayland-1",))
        seen = {}

        def fake_run(argv, **kw):
            seen["env"] = kw.get("env", {})
            return unittest.mock.Mock(
                returncode=0,
                stdout=(b"\x89PNG\r\n\x1a\n" + b"\x00" * 32
                        + b"\x00\x00\x00\x00IEND\xaeB`\x82"),
                stderr=b"")

        empty_proc = Path(self.tmp.name) / "empty-proc"
        empty_proc.mkdir(exist_ok=True)
        real_path = Path

        def fake_path(*args):
            if args and str(args[0]) == "/proc":
                return empty_proc
            return real_path(*args)

        with unittest.mock.patch.object(self.agent, "Path", fake_path), \
                unittest.mock.patch.dict(
                    os.environ, {"ORDAX_SESSION_DIR": str(runtime)}):
            os.environ.pop("WAYLAND_DISPLAY", None)
            os.environ.pop("XDG_RUNTIME_DIR", None)
            with unittest.mock.patch.object(
                    self.agent.shutil, "which", lambda _name: "/usr/bin/grim"), \
                    unittest.mock.patch.object(
                        self.agent.subprocess, "run", fake_run):
                out = self.agent.execute({"tool": "screenshot"})
        self.assertTrue(out["ok"], out)
        self.assertEqual(seen["env"].get("WAYLAND_DISPLAY"), "wayland-1")
        self.assertEqual(out["result"]["wayland_display"], "wayland-1")

    def _fake_input(self, present):
        calls = []
        def fake_run(argv, **kw):
            calls.append((argv, kw.get("env", {})))
            return unittest.mock.Mock(returncode=0, stdout=b"", stderr=b"")
        patches = [
            unittest.mock.patch.object(
                self.agent.shutil, "which",
                lambda name: f"/usr/bin/{name}" if name in present else None),
            unittest.mock.patch.object(self.agent.subprocess, "run", fake_run),
            unittest.mock.patch.object(
                self.agent, "_session_env",
                lambda: {"WAYLAND_DISPLAY": "wayland-1",
                         "XDG_RUNTIME_DIR": "/run/ordax-surface"}),
        ]
        for patch in patches:
            patch.start()
            self.addCleanup(patch.stop)
        return calls

    def test_click_clamps_to_origin_then_moves_and_clicks(self):
        calls = self._fake_input({"wlrctl"})
        out = self.agent.execute(
            {"tool": "click", "arguments": {"x": 120, "y": 45}})
        self.assertTrue(out["ok"], out)
        self.assertEqual([c[0][1:] for c in calls], [
            ["pointer", "move", "-100000", "-100000"],
            ["pointer", "move", "120", "45"],
            ["pointer", "click", "left"]])
        self.assertEqual(calls[0][1]["WAYLAND_DISPLAY"], "wayland-1")

    def test_click_rejects_non_integer_coordinates_without_clicking(self):
        calls = self._fake_input({"wlrctl"})
        for args in ({"x": True, "y": 45}, {"x": 120.9, "y": 45},
                     {"y": 45}, {"x": "120", "y": 45},
                     {"x": None, "y": 45}, {"x": float("nan"), "y": 1},
                     {"x": float("inf"), "y": 1}, {"x": -1, "y": 1},
                     {"x": 100001, "y": 1}, {"x": [1], "y": 1}):
            out = self.agent.execute({"tool": "click", "arguments": args})
            self.assertFalse(out["ok"], (args, out))
            self.assertIn("click x must be an integer", out["error"], out)
        # Nothing ever reached wlrctl: no coerced click anywhere.
        self.assertEqual(calls, [])
        # Integral floats are exact coordinates and land as asked.
        out = self.agent.execute(
            {"tool": "click", "arguments": {"x": 640.0, "y": 45.0}})
        self.assertTrue(out["ok"], out)
        self.assertEqual([c[0][1:] for c in calls[-3:]], [
            ["pointer", "move", "-100000", "-100000"],
            ["pointer", "move", "640", "45"],
            ["pointer", "click", "left"]])

    def test_click_validates_arguments_before_tool_lookup(self):
        self._fake_input(set())  # no wlrctl at all
        out = self.agent.execute(
            {"tool": "click", "arguments": {"x": "abc", "y": 1}})
        self.assertFalse(out["ok"], out)
        self.assertIn("click x must be an integer", out["error"], out)

    def test_click_input_timeout_is_named_not_timeoutexpired(self):
        def hang(argv, **kw):
            raise self.agent.subprocess.TimeoutExpired(argv, 15)
        self._fake_input({"wlrctl"})
        with unittest.mock.patch.object(self.agent.subprocess, "run", hang):
            out = self.agent.execute(
                {"tool": "click", "arguments": {"x": 1, "y": 2}})
        self.assertFalse(out["ok"], out)
        self.assertIn("click failed:", out["error"], out)
        self.assertIn("timed out after 15s", out["error"], out)
        self.assertNotIn("TimeoutExpired", out["error"], out)

    def test_key_maps_alias_and_type_text_uses_wtype(self):
        calls = self._fake_input({"wtype"})
        out = self.agent.execute({"tool": "key", "arguments": {"key": "enter"}})
        self.assertTrue(out["ok"], out)
        self.assertEqual(calls[-1][0][1:], ["-k", "Return"])
        out = self.agent.execute(
            {"tool": "type_text", "arguments": {"text": "ola"}})
        self.assertTrue(out["ok"], out)
        self.assertEqual(calls[-1][0][1:], ["--", "ola"])
        self.assertEqual(out["result"]["via"], "wtype")

    def test_type_text_empty_or_non_string_is_named_error_never_typed(self):
        calls = self._fake_input({"wtype", "wlrctl"})
        for args in ({"text": ""}, {}, {"text": None}, {"text": 123},
                     {"text": ["ola"]}, {"text": True}):
            out = self.agent.execute(
                {"tool": "type_text", "arguments": args})
            self.assertFalse(out["ok"], out)
            # Schema validator names type/required; the handler names
            # the empty string. Either way: named, never typed.
            self.assertIn("text", out["error"], out)
            self.assertTrue("must be string" in out["error"]
                            or "is required" in out["error"], out)
        # Nothing reached wtype/wlrctl: no empty call, no coerced
        # "None"/"123" typed into the focused client.
        self.assertEqual(calls, [])
        # Whitespace-only text is real input and is typed as given.
        out = self.agent.execute(
            {"tool": "type_text", "arguments": {"text": "  \n"}})
        self.assertTrue(out["ok"], out)
        self.assertEqual(calls[-1][0][1:], ["--", "  \n"])
        self.assertEqual(out["result"]["typed_chars"], 3)

    def test_input_honest_error_without_tools(self):
        self._fake_input(set())
        for tool, args, needle in (
                ("click", {"x": 1, "y": 2}, "wlrctl"),
                ("key", {"key": "Tab"}, "wtype"),
                ("type_text", {"text": "x"}, "wtype")):
            out = self.agent.execute({"tool": tool, "arguments": args})
            self.assertFalse(out["ok"], out)
            self.assertIn(needle, out["error"])

    def test_agent_not_gated_by_profile(self):
        text = (ROOT / "system/surface/bin/ordax-surface").read_text()
        start = text.index("ensure_mcp_agent() {")
        body = text[start:text.index("\n}\n", start)]
        self.assertNotIn("owner-development", body)
        self.assertIn('"$MCP_AGENT_DIR/key"', body)

    def test_mcp_agent_session_supervision_contract(self):
        text = (ROOT / "system/surface/bin/ordax-surface").read_text()
        self.assertIn("supervise_mcp_agent()", text)
        self.assertIn("MCP_AGENT_MAX_RESTARTS=5", text)
        self.assertIn("restart budget exhausted", text)
        # Supervision arms only from ensure_mcp_agent leaving the
        # agent running -- never when the agent stayed off by design.
        ensure_start = text.index("ensure_mcp_agent() {")
        ensure_body = text[ensure_start:text.index("\n}\n", ensure_start)]
        self.assertIn("MCP_AGENT_SUPERVISED=1", ensure_body)
        self.assertIn("launch_mcp_agent", ensure_body)
        # The watchdog rides the existing graphics session loop; it
        # does not add a process or a second supervision mechanism.
        loop = text[text.index('while kill -0 "$GRAPHICS_PID"'):]
        self.assertIn("supervise_mcp_agent || true", loop)
        # Revive-only: the supervision body never installs or
        # refreshes source (no source path, no copy), so a mid-session
        # agent.py change is still applied solely by a Surface
        # restart, exactly as the Supervisor contract states.
        start = text.index("supervise_mcp_agent() {")
        body = text[start:text.index("\n}\n", start)]
        self.assertNotIn("MCP_AGENT_SOURCE", body)
        self.assertNotIn("cp ", body)
        self.assertIn("launch_mcp_agent", body)
        self.assertIn("mcp_agent_running", body)
        supervisor = (ROOT / "system/supervisor").read_text()
        self.assertIn("system/services/mcp-agent/agent.py", supervisor)
        self.assertIn("revives the installed copy", supervisor)


    def _git_repo_with_remote(self):
        import subprocess
        base = Path(self.tmp.name)
        remote = base / "remote.git"
        work = base / "work"
        env = {**os.environ, "GIT_CONFIG_GLOBAL": str(base / "gitconfig"),
               "GIT_CONFIG_SYSTEM": "/dev/null"}
        def git(*argv, cwd=None):
            subprocess.run(["git"] + list(argv), cwd=cwd, env=env,
                           check=True, capture_output=True, text=True)
        git("init", "-q", "--bare", "-b", "main", str(remote))
        git("clone", "-q", str(remote), str(work))
        git("config", "user.name", "seed", cwd=work)
        git("config", "user.email", "seed@ordax.local", cwd=work)
        (work / "seed.txt").write_text("seed\n")
        git("add", "-A", cwd=work)
        git("commit", "-qm", "seed", cwd=work)
        git("push", "-q", "origin", "HEAD:main", cwd=work)
        self.agent.WORKTREE = str(work)
        self.agent.MCP_DIR = base / "mcp-state"  # no token provisioned
        return work, remote, git

    def test_commit_and_push_all_modified_excludes_sensitive(self):
        work, remote, _git = self._git_repo_with_remote()
        (work / "seed.txt").write_text("edited on stick\n")
        (work / "new.txt").write_text("new\n")
        (work / ".env").write_text("SECRET=1\n")
        out = self.agent.execute({"tool": "commit_and_push", "arguments": {
            "message": "fix: from stick"}})
        self.assertTrue(out["ok"], out)
        result = out["result"]
        self.assertTrue(result["pushed"], result)
        self.assertEqual(sorted(result["files"]), ["new.txt", "seed.txt"])
        self.assertEqual(result["excluded_sensitive"], [".env"])
        import subprocess
        log = subprocess.run(
            ["git", "-C", str(remote), "log", "-1",
             "--format=%an <%ae> %s"],
            capture_output=True, text=True, check=True).stdout.strip()
        self.assertEqual(log, "ordax-stick <ordax-stick@ordax.local> "
                              "fix: from stick")
        self.assertTrue((work / ".env").exists())  # left alone, uncommitted

    def test_commit_and_push_listed_paths_and_refusals(self):
        work, _remote, _git = self._git_repo_with_remote()
        (work / "a.txt").write_text("a\n")
        (work / "b.txt").write_text("b\n")
        out = self.agent.execute({"tool": "commit_and_push", "arguments": {
            "message": "only a", "paths": ["a.txt"]}})
        self.assertTrue(out["result"]["pushed"], out)
        self.assertEqual(out["result"]["files"], ["a.txt"])
        for args, needle in (
                ({"message": "x", "paths": [".env"]}, "sensitive"),
                ({"message": "x", "paths": ["../escape"]}, "relative"),
                ({"message": "x", "paths": ["/etc/passwd"]}, "relative"),
                ({"paths": ["b.txt"]}, "message"),
                ({"message": "x", "paths": []}, "non-empty")):
            out = self.agent.execute(
                {"tool": "commit_and_push", "arguments": args})
            self.assertFalse(out["ok"], out)
            self.assertIn(needle, out["error"])

    def test_commit_and_push_non_ff_is_honest_never_forced(self):
        work, remote, git = self._git_repo_with_remote()
        other = Path(self.tmp.name) / "other"
        git("clone", "-q", str(remote), str(other))
        git("config", "user.name", "other", cwd=other)
        git("config", "user.email", "other@ordax.local", cwd=other)
        (other / "seed.txt").write_text("remote moved\n")
        git("commit", "-qam", "remote move", cwd=other)
        git("push", "-q", "origin", "HEAD:main", cwd=other)
        (work / "seed.txt").write_text("stick edit\n")
        out = self.agent.execute({"tool": "commit_and_push", "arguments": {
            "message": "stick change"}})
        self.assertTrue(out["ok"], out)
        result = out["result"]
        self.assertFalse(result["pushed"], result)
        self.assertTrue(result["commit"])
        self.assertIn("never forced", result["push_error"])
        # Remote still has the other commit: nothing was forced over it.
        import subprocess
        subject = subprocess.run(
            ["git", "-C", str(remote), "log", "-1", "--format=%s"],
            capture_output=True, text=True, check=True).stdout.strip()
        self.assertEqual(subject, "remote move")

    def test_commit_and_push_nothing_to_commit(self):
        self._git_repo_with_remote()
        out = self.agent.execute({"tool": "commit_and_push", "arguments": {
            "message": "empty"}})
        self.assertFalse(out["ok"], out)
        self.assertIn("nothing to commit", out["error"])

    def test_commit_and_push_excludes_secrets_by_directory_and_name(self):
        work, remote, _git = self._git_repo_with_remote()
        (work / "seed.txt").write_text("edited\n")
        secrets = [".ssh/config", "secrets/prod.txt",
                   "config/credentials/aws.txt", ".netrc", "auth.json",
                   "keystore.jks", ".aws/config", "id_dsa"]
        for rel in secrets:
            path = work / rel
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text("secret material\n")
        out = self.agent.execute({"tool": "commit_and_push", "arguments": {
            "message": "only the safe file"}})
        self.assertTrue(out["ok"], out)
        result = out["result"]
        self.assertTrue(result["pushed"], result)
        self.assertEqual(result["files"], ["seed.txt"])
        self.assertEqual(sorted(result["excluded_sensitive"]),
                         sorted(secrets))
        import subprocess
        tree = subprocess.run(
            ["git", "-C", str(remote), "ls-tree", "-r", "--name-only",
             "main"], capture_output=True, text=True,
            check=True).stdout.splitlines()
        self.assertEqual(sorted(tree), ["seed.txt"])
        for rel in secrets:  # left alone on disk, never committed
            self.assertTrue((work / rel).exists(), rel)

    def test_commit_and_push_listed_directory_excludes_secret_inside(self):
        work, remote, git = self._git_repo_with_remote()
        (work / "config").mkdir()
        (work / "config/app.txt").write_text("app\n")
        (work / "config/.env").write_text("SECRET=x\n")
        out = self.agent.execute({"tool": "commit_and_push", "arguments": {
            "message": "config without secret", "paths": ["config"]}})
        self.assertTrue(out["ok"], out)
        result = out["result"]
        self.assertTrue(result["pushed"], result)
        self.assertEqual(result["files"], ["config/app.txt"])
        self.assertEqual(result["excluded_sensitive"], ["config/.env"])
        import subprocess
        tree = subprocess.run(
            ["git", "-C", str(remote), "ls-tree", "-r", "--name-only",
             "main"], capture_output=True, text=True,
            check=True).stdout.splitlines()
        self.assertNotIn("config/.env", tree)
        # Nothing is left staged to leak into a later commit.
        status = subprocess.run(
            ["git", "-C", str(work), "diff", "--cached", "--name-only"],
            capture_output=True, text=True, check=True).stdout
        self.assertEqual(status, "")

    def test_commit_and_push_renamed_secret_is_not_laundered(self):
        work, remote, git = self._git_repo_with_remote()
        (work / ".env").write_text("SECRET=x\n")
        git("add", ".env", cwd=work)
        git("commit", "-qm", "seed env", cwd=work)
        git("push", "-q", "origin", "HEAD:main", cwd=work)
        git("mv", ".env", "notes.txt", cwd=work)
        (work / "seed.txt").write_text("edited\n")
        out = self.agent.execute({"tool": "commit_and_push", "arguments": {
            "message": "safe edit only"}})
        self.assertTrue(out["ok"], out)
        result = out["result"]
        self.assertEqual(result["files"], ["seed.txt"])
        self.assertIn("notes.txt", result["excluded_sensitive"])
        import subprocess
        tree = subprocess.run(
            ["git", "-C", str(remote), "ls-tree", "-r", "--name-only",
             "main"], capture_output=True, text=True,
            check=True).stdout.splitlines()
        self.assertNotIn("notes.txt", tree)

    def test_tool_count_is_29_and_defs_match_tools(self):
        self.assertEqual(len(self.agent.TOOLS), 29)
        self.assertEqual([d["name"] for d in self.agent.TOOL_DEFS],
                         list(self.agent.TOOLS))
        for name in ("host_exec", "read_binary_chunk",
                     "write_binary_chunk"):
            self.assertIn(name, self.agent.TOOLS)

    def _fake_host_root(self):
        root = Path(self.tmp.name) / "host-root"
        (root / "bin").mkdir(parents=True)
        sh = root / "bin/sh"
        sh.write_text("#!/bin/sh\n")
        sh.chmod(0o755)
        self.agent.HOST_ROOT = root
        return root

    def test_host_exec_chroots_into_host_root_minimal_env(self):
        root = self._fake_host_root()
        calls = []
        def fake_run(argv, timeout=120, cwd=None, env=None):
            calls.append((argv, timeout, env))
            return {"exit_code": 0, "output": "host-oi\n"}
        with unittest.mock.patch.object(self.agent, "_run", fake_run), \
                unittest.mock.patch.object(
                    self.agent.shutil, "which",
                    lambda name: "/usr/bin/busybox"):
            out = self.agent.execute({"tool": "host_exec", "arguments": {
                "command": "echo host-oi", "cwd": "/var/lib/my dir",
                "timeout_seconds": 30}})
        self.assertTrue(out["ok"], out)
        argv, timeout, env = calls[0]
        self.assertEqual(argv, ["/usr/bin/busybox", "chroot", str(root),
                                "/bin/sh", "-c",
                                "cd '/var/lib/my dir' && echo host-oi"])
        self.assertEqual(timeout, 30)
        # Minimal env: nothing inherited, no secret can leak to the host.
        self.assertEqual(set(env), {"PATH", "HOME", "TERM"})
        self.assertEqual(out["result"]["host_root"], str(root))

    def test_host_exec_honest_errors(self):
        self._fake_host_root()
        with unittest.mock.patch.object(
                self.agent.shutil, "which", lambda name: None), \
                unittest.mock.patch.object(
                    self.agent.os, "access", return_value=False):
            out = self.agent.execute({"tool": "host_exec", "arguments": {
                "command": "true"}})
        # /bin/sh check fires before busybox when access is denied.
        self.assertFalse(out["ok"])
        self.assertIn("host_exec unavailable", out["error"])
        self.agent.HOST_ROOT = Path(self.tmp.name) / "no-such-root"
        out = self.agent.execute({"tool": "host_exec", "arguments": {
            "command": "true"}})
        self.assertFalse(out["ok"])
        self.assertIn("host root", out["error"])
        for args, needle in (({}, "command is required"),
                             ({"command": "true", "cwd": "relative"},
                              "absolute")):
            out = self.agent.execute(
                {"tool": "host_exec", "arguments": args})
            self.assertFalse(out["ok"], out)
            self.assertIn(needle, out["error"])

    def test_binary_chunk_roundtrip_with_sha256(self):
        import base64
        import hashlib
        payload = bytes(range(256)) * 40  # 10240 bytes, not text-safe
        path = str(Path(self.tmp.name) / "blob.bin")
        offset = 0
        while offset < len(payload):
            chunk = payload[offset:offset + 4096]
            out = self.agent.execute({
                "tool": "write_binary_chunk", "arguments": {
                    "path": path, "offset": offset,
                    "data_base64": base64.b64encode(chunk).decode(),
                    "sha256": hashlib.sha256(chunk).hexdigest(),
                    "truncate": offset == 0}})
            self.assertTrue(out["ok"], out)
            self.assertEqual(out["result"]["bytes_written"], len(chunk))
            offset = out["result"]["next_offset"]
        self.assertEqual(Path(path).read_bytes(), payload)
        got, offset = b"", 0
        while True:
            out = self.agent.execute({
                "tool": "read_binary_chunk", "arguments": {
                    "path": path, "offset": offset, "limit": 3000}})
            self.assertTrue(out["ok"], out)
            result = out["result"]
            data = base64.b64decode(result["data_base64"])
            self.assertEqual(hashlib.sha256(data).hexdigest(),
                             result["sha256"])
            self.assertEqual(result["size"], len(payload))
            got += data
            offset = result["next_offset"]
            if result["eof"]:
                break
        self.assertEqual(got, payload)
        # Limit above the cap is clamped to one 1 MiB chunk.
        out = self.agent.execute({"tool": "read_binary_chunk",
                                  "arguments": {"path": path,
                                                "limit": 10 ** 9}})
        self.assertLessEqual(out["result"]["bytes"],
                             self.agent.MAX_BINARY_CHUNK)

    def test_write_binary_chunk_sha_mismatch_writes_nothing(self):
        import base64
        path = Path(self.tmp.name) / "blob.bin"
        out = self.agent.execute({"tool": "write_binary_chunk",
                                  "arguments": {
                                      "path": str(path),
                                      "data_base64": base64.b64encode(
                                          b"data").decode(),
                                      "sha256": "0" * 64}})
        self.assertFalse(out["ok"])
        self.assertIn("sha256 mismatch", out["error"])
        self.assertFalse(path.exists())

    def test_write_binary_chunk_fsyncs_directories_for_new_entries(self):
        import base64
        import hashlib
        import os
        import stat
        from unittest import mock
        records = []
        real_fsync = os.fsync

        def spy(fd):
            records.append(
                "dir" if stat.S_ISDIR(os.fstat(fd).st_mode) else "file")
            return real_fsync(fd)

        base = Path(self.tmp.name)
        target = base / "new" / "nested" / "blob.bin"
        data = b"\x00\x01\x02" * 100
        args = {"path": str(target), "offset": 0, "truncate": True,
                "data_base64": base64.b64encode(data).decode(),
                "sha256": hashlib.sha256(data).hexdigest()}
        with mock.patch.object(os, "fsync", spy):
            out = self.agent.execute(
                {"tool": "write_binary_chunk", "arguments": args})
        self.assertTrue(out["ok"], out)
        self.assertEqual(target.read_bytes(), data)
        # The file data was fsynced AND the directory entries created
        # by the call (blob.bin, nested/, new/) were persisted: at
        # least the parent directory plus the created ancestors.
        self.assertIn("file", records)
        self.assertGreaterEqual(records.count("dir"), 3, records)
        # A later chunk into the now-existing file creates no entry,
        # so no directory fsync is owed.
        records.clear()
        more = b"\x03" * 16
        args = {"path": str(target), "offset": len(data),
                "data_base64": base64.b64encode(more).decode(),
                "sha256": hashlib.sha256(more).hexdigest()}
        with mock.patch.object(os, "fsync", spy):
            out = self.agent.execute(
                {"tool": "write_binary_chunk", "arguments": args})
        self.assertTrue(out["ok"], out)
        self.assertEqual(records, ["file"], records)
        self.assertEqual(target.read_bytes(), data + more)

    def test_binary_chunks_refuse_sensitive_paths(self):
        import base64
        base = Path(self.tmp.name)
        (base / ".env").write_text("SECRET=1\n")
        key_dir = base / "state/ordax/mcp"
        key_dir.mkdir(parents=True)
        (key_dir / "key").write_text("k" * 40)
        link = base / "innocent.bin"
        link.symlink_to(key_dir / "key")
        encoded = base64.b64encode(b"x").decode()
        for target in (str(base / ".env"), str(key_dir / "key"),
                       str(link), str(base / ".ssh/known_hosts"),
                       str(base / "id_rsa"), str(base / "cert.pem")):
            for tool, args in (
                    ("read_binary_chunk", {"path": target}),
                    ("write_binary_chunk",
                     {"path": target, "data_base64": encoded})):
                out = self.agent.execute({"tool": tool, "arguments": args})
                self.assertFalse(out["ok"], (tool, target, out))
                self.assertIn("sensitive", out["error"])
        self.assertEqual((base / ".env").read_text(), "SECRET=1\n")

    def test_binary_chunk_validation(self):
        import base64
        path = str(Path(self.tmp.name) / "blob.bin")
        big = base64.b64encode(
            b"x" * (self.agent.MAX_BINARY_CHUNK + 1)).decode()
        for tool, args, needle in (
                ("write_binary_chunk",
                 {"path": path, "data_base64": "!!!not-base64!!!"},
                 "base64"),
                ("write_binary_chunk",
                 {"path": path, "data_base64": big}, "too large"),
                ("write_binary_chunk",
                 {"path": path, "data_base64": "eA==", "offset": -1},
                 "offset"),
                ("read_binary_chunk",
                 {"path": path, "offset": -1}, "offset")):
            out = self.agent.execute({"tool": tool, "arguments": args})
            self.assertFalse(out["ok"], out)
            self.assertIn(needle, out["error"])

    def _lan_post(self, port, rpc, key=None):
        import ssl as _ssl
        headers = {"Content-Type": "application/json"}
        if key is not None:
            headers["Authorization"] = f"Bearer {key}"
        req = urllib.request.Request(
            f"https://127.0.0.1:{port}/mcp",
            data=json.dumps(rpc).encode(), headers=headers, method="POST")
        ctx = _ssl._create_unverified_context()
        try:
            with urllib.request.urlopen(req, timeout=10,
                                        context=ctx) as resp:
                body = resp.read()
                return resp.status, json.loads(body) if body else None
        except urllib.error.HTTPError as exc:
            body = exc.read()
            return exc.code, json.loads(body) if body else None

    def test_lan_server_requires_bearer_and_serves_tools_list(self):
        key = "k" * 40
        server = self.agent.start_lan_server(key, host="127.0.0.1", port=0)
        self.assertIsNotNone(server)
        try:
            port = server.server_address[1]
            rpc = {"jsonrpc": "2.0", "id": 1, "method": "tools/list"}
            derived = self.agent.derive_lan_key(key)
            self.assertEqual(self._lan_post(port, rpc)[0], 401)
            self.assertEqual(self._lan_post(port, rpc, key="x" * 40)[0], 401)
            # The master key itself is never accepted on the LAN.
            self.assertEqual(self._lan_post(port, rpc, key=key)[0], 401)
            status, payload = self._lan_post(port, rpc, key=derived)
            self.assertEqual(status, 200)
            names = [t["name"] for t in payload["result"]["tools"]]
            self.assertEqual(names, list(self.agent.TOOLS))
            status, payload = self._lan_post(port, {
                "jsonrpc": "2.0", "id": 2, "method": "tools/call",
                "params": {"name": "terminal_exec",
                           "arguments": {"command": "echo lan-oi"}}},
                           key=derived)
            self.assertEqual(status, 200)
            self.assertFalse(payload["result"]["isError"])
            self.assertIn("lan-oi", payload["result"]["content"][0]["text"])
        finally:
            server.shutdown()
            server.server_close()

    def test_lan_server_bind_failure_is_fail_soft(self):
        key = "k" * 40
        first = self.agent.start_lan_server(key, host="127.0.0.1", port=0)
        self.assertIsNotNone(first)
        try:
            busy = first.server_address[1]
            # Same port again: returns None instead of raising, so the
            # relay long-poll in main() keeps running.
            self.assertIsNone(
                self.agent.start_lan_server(key, host="127.0.0.1", port=busy))
        finally:
            first.shutdown()
            first.server_close()


    def test_schema_is_enforced_before_dispatch(self):
        # The advertised schema is the contract: a missing required
        # content used to truncate the file and report ok.
        target = Path(self.tmp.name) / "keep.txt"
        target.write_text("keep me", encoding="utf-8")
        out = self.agent.execute({"tool": "write_text_file", "arguments": {
            "path": str(target)}})
        self.assertFalse(out["ok"])
        self.assertIn("content is required", out["error"])
        self.assertEqual(target.read_text(encoding="utf-8"), "keep me")
        cases = [
            ({"tool": "write_text_file", "arguments": {
                "path": str(target), "content": "x", "append": "false"}},
             "append must be boolean"),
            ({"tool": "terminal_exec", "arguments": {"command": 123}},
             "command must be string"),
            ({"tool": "terminal_exec", "arguments": {
                "command": "true", "timeout_second": 5}},
             "unknown argument"),
            ({"tool": "terminal_exec", "arguments": {
                "command": "true", "timeout_seconds": True}},
             "timeout_seconds must be number"),
            ({"tool": "logs", "arguments": {"name": "bogus"}},
             "name must be one of"),
            ({"tool": "system_info", "arguments": "bogus"},
             "expected an object"),
        ]
        for task, fragment in cases:
            out = self.agent.execute(task)
            self.assertFalse(out["ok"], task)
            self.assertIn(fragment, out["error"], task)
        # Well-formed calls still run, including the newly advertised
        # log names.
        out = self.agent.execute({"tool": "logs",
                                  "arguments": {"name": "http"}})
        self.assertTrue(out["ok"], out)

    def test_rpc_wire_parity_with_relay(self):
        status, payload = self.agent.handle_mcp_rpc({
            "jsonrpc": "2.0", "id": 1, "method": "initialize",
            "params": {"protocolVersion": "1999-01-01"}})
        self.assertEqual(status, 200)
        self.assertEqual(payload["result"]["protocolVersion"],
                         "2025-03-26")
        for method in ("notifications/initialized",
                       "notifications/cancelled"):
            status, payload = self.agent.handle_mcp_rpc({
                "jsonrpc": "2.0", "method": method, "params": {}})
            self.assertEqual((status, payload), (202, None), method)
        status, payload = self.agent.handle_mcp_rpc({
            "jsonrpc": "2.0", "id": 2, "method": "tools/list"})
        self.assertEqual(len(payload["result"]["tools"]), 29)


    def test_poll_once_retries_result_and_piggybacks_pending(self):
        agent = self.agent
        posts = []
        state = {"result_attempts": 0}

        def fake_post(path, key, payload, timeout):
            posts.append((path, payload))
            if path == "/agent/poll":
                if payload.get("result"):
                    return 200, {"task": None, "result_ack": True}
                return 200, {"task": {"id": "t1", "tool": "system_info",
                                      "arguments": {}}}
            state["result_attempts"] += 1
            if state["result_attempts"] < 3:
                raise OSError("relay unreachable")
            return 200, {"ok": True}

        with unittest.mock.patch.object(agent, "_post", fake_post), \
                unittest.mock.patch.object(agent.time, "sleep",
                                           lambda _s: None):
            self.assertTrue(agent.poll_once("k" * 40))
        self.assertEqual(state["result_attempts"], 3,
                         "result POST retried, tool executed once")
        self.assertIsNone(agent._PENDING_RESULT)

        # All result attempts fail: the executed result stays pending
        # and rides the next poll until acked, never re-executing.
        posts.clear()
        state["result_attempts"] = 0

        def failing_post(path, key, payload, timeout):
            posts.append((path, payload))
            if path == "/agent/poll":
                if payload.get("result"):
                    return 200, {"task": None, "result_ack": True}
                return 200, {"task": {"id": "t2", "tool": "system_info",
                                      "arguments": {}}}
            raise OSError("relay unreachable")

        with unittest.mock.patch.object(agent, "_post", failing_post), \
                unittest.mock.patch.object(agent.time, "sleep",
                                           lambda _s: None):
            self.assertTrue(agent.poll_once("k" * 40))
            self.assertIsNotNone(agent._PENDING_RESULT)
            self.assertFalse(agent.poll_once("k" * 40))
        self.assertIsNone(agent._PENDING_RESULT,
                          "piggybacked result acked and cleared")
        poll_payloads = [payload for path, payload in posts
                         if path == "/agent/poll"]
        self.assertEqual(poll_payloads[-1]["result"]["id"], "t2")

    def test_rpc_params_must_be_object(self):
        for params in ([1], "x", 42):
            status, payload = self.agent.handle_mcp_rpc({
                "jsonrpc": "2.0", "id": 1, "method": "tools/call",
                "params": params})
            self.assertEqual(status, 400, params)
            self.assertEqual(payload["error"]["code"], -32602)


if __name__ == "__main__":
    unittest.main()
