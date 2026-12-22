#!/usr/bin/env python3
"""Boot/Surface performance: critical-path latency must not be fixed sleeps,
blind module probes, duplicated git interrogations or HTTP/1.0 module fetches.

Measured on the VM before this change (see docs/BOOT-PERFORMANCE.md):
- four optional agents each slept a fixed 1 s in series before graphics;
- ordax-network blindly modprobed 19 Wi-Fi families in series;
- dev-init + ordax-run ran rev-parse 4x and a full status scan 2x;
- the Surface module graph (502 files, ~4 MiB) was fetched over HTTP/1.0,
  one connection per module; HTTP/1.1 keep-alive without TCP_NODELAY was
  ~3x slower (Nagle/delayed ACK), with NODELAY ~2.8x faster than HTTP/1.0.
"""

from __future__ import annotations

import http.client
import importlib
import os
import re
from pathlib import Path
import subprocess
import sys
import tempfile
import threading
import time
import unittest
from functools import partial
from http.server import ThreadingHTTPServer

ROOT = Path(__file__).resolve().parents[1]
RUNTIME = ROOT / "system" / "surface" / "runtime"
if str(RUNTIME) not in sys.path:
    sys.path.insert(0, str(RUNTIME))
host = importlib.import_module("native_host_server")


def shell_function(path: Path, name: str) -> str:
    text = path.read_text()
    start = text.index(f"{name}() {{")
    end = text.index("\n}\n", start) + 3
    return text[start:end]


class AgentWaitTest(unittest.TestCase):
    def test_wait_returns_when_agent_proves_itself_not_after_fixed_second(self):
        fn = shell_function(
            ROOT / "system/surface/bin/ordax-surface", "wait_agent_running"
        ).replace("/bin/busybox sleep", "sleep")
        script = fn + """
attempts_file=$1
check() {
    n=$(cat "$attempts_file" 2>/dev/null || echo 0)
    n=$((n + 1)); printf '%s' "$n" >"$attempts_file"
    [ "$n" -ge 4 ]
}
wait_agent_running check
"""
        with tempfile.TemporaryDirectory() as tmp:
            counter = Path(tmp) / "n"
            started = time.perf_counter()
            result = subprocess.run(
                ["sh", "-c", script, "sh", str(counter)],
                capture_output=True, text=True, timeout=10,
            )
            elapsed = time.perf_counter() - started
        self.assertEqual(result.returncode, 0, result.stderr)
        # 3 polls x 50 ms: far below the old fixed 1 s per agent.
        self.assertLess(elapsed, 0.6)

    def test_no_fixed_sleep_or_unconditional_copy_in_agent_bootstrap(self):
        path = ROOT / "system/surface/bin/ordax-surface"
        text = path.read_text()
        defined = {
            line[:-4]
            for line in text.splitlines()
            if line.endswith("() {") and not line.startswith((" ", "\t"))
        }
        for name in (
            "ensure_base_telemetry_agent",
            "ensure_base_update_agent",
            "ensure_mcp_agent",
            "ensure_rescue_agent",
        ):
            body = shell_function(path, name)
            self.assertNotIn("/bin/busybox sleep 1", body, name)
            if "wait_agent_running" not in body:
                # The bootstrap may delegate the launch to a same-file
                # helper (ensure_mcp_agent -> launch_mcp_agent since the
                # intra-session supervision refactor): the polling
                # confirmation must live in that helper, and the helper
                # must not smuggle the fixed sleep back in. Only a helper
                # whose own body performs the polling wait qualifies --
                # check/teardown helpers the ensure body also calls
                # (mcp_agent_running, terminate_child) do not.
                delegated = [
                    shell_function(path, helper)
                    for helper in sorted(defined)
                    if helper != name and helper in body
                ]
                self.assertTrue(
                    any(
                        "wait_agent_running" in helper_body
                        and "/bin/busybox sleep 1" not in helper_body
                        for helper_body in delegated
                    ),
                    name,
                )
        # Copies only happen when cmp proved the agent changed.
        self.assertIn('if [ "$base_agent_changed" -eq 1 ]; then', text)
        self.assertIn('if [ "$owner_changed" -eq 1 ]; then', text)
        self.assertIn('if [ "$changed" -eq 1 ]; then', text)
        self.assertIn('if [ "$rescue_agent_changed" -eq 1 ]; then', text)

    def test_native_server_wait_polls_at_100ms(self):
        body = shell_function(
            ROOT / "system/surface/bin/ordax-surface", "wait_for_native_server"
        )
        self.assertIn("/bin/busybox sleep 0.1", body)
        self.assertNotIn("/bin/busybox sleep 1", body)


class NetworkColdplugTest(unittest.TestCase):
    def run_load(self, sys_root: Path, create_wireless_on: str) -> list[str]:
        network = ROOT / "bootstrap/dev-base/ordax-network"
        functions = "\n".join(
            shell_function(network, name)
            for name in (
                "bb",
                "wireless_interface_present",
                "load_module_bounded",
                "load_network_modules",
            )
        )
        with tempfile.TemporaryDirectory() as tmp:
            log = Path(tmp) / "modprobe.log"
            # Shell function, not a PATH executable: /tmp may be noexec.
            fake = (
                "modprobe() {\n"
                f'  printf "%s\\n" "$1" >>"{log}"\n'
                f'  if [ "$1" = "{create_wireless_on}" ]; then\n'
                f'    mkdir -p "{sys_root}/class/net/wlan0/wireless"\n'
                "  fi\n"
                "  return 0\n"
                "}\n"
            )
            script = (
                f'NETWORK_SYS_ROOT="{sys_root}"\n'
                + "MODULE_LOAD_TIMEOUT=10\n"
                + "MODPROBE_BIN=modprobe\n"
                + fake + functions
                # In-process bb stand-in: drop the "timeout -k 1 <s>"
                # prefix and run the rest directly, so the modprobe
                # function stub above intercepts the bounded call (a
                # real timeout binary could not see a shell function).
                + "\nbb() {\n  shift\n  shift\n  shift\n  shift\n  \"$@\"\n}\n"
                + "\nload_network_modules\n"
            )
            result = subprocess.run(
                ["sh", "-c", script], capture_output=True, text=True,
                timeout=30,
            )
            self.assertEqual(result.returncode, 0, result.stderr)
            return log.read_text().splitlines() if log.exists() else []

    def make_sys(self, tmp: str) -> Path:
        sys_root = Path(tmp) / "sys"
        (sys_root / "class/net/lo").mkdir(parents=True)
        return sys_root

    def test_modalias_coldplug_probes_only_present_network_devices(self):
        with tempfile.TemporaryDirectory() as tmp:
            sys_root = self.make_sys(tmp)
            wifi = sys_root / "bus/pci/devices/0000:02:00.0"
            wifi.mkdir(parents=True)
            (wifi / "class").write_text("0x028000\n")
            (wifi / "modalias").write_text("pci:v00008086d0000272B\n")
            gpu = sys_root / "bus/pci/devices/0000:00:02.0"
            gpu.mkdir(parents=True)
            (gpu / "class").write_text("0x030000\n")
            (gpu / "modalias").write_text("pci:v00008086d00005916\n")
            bound = sys_root / "bus/pci/devices/0000:03:00.0"
            bound.mkdir(parents=True)
            (bound / "class").write_text("0x020000\n")
            (bound / "modalias").write_text("pci:v00008086d000015B8\n")
            (bound / "driver").mkdir()
            calls = self.run_load(sys_root, "pci:v00008086d0000272B")
        # Exactly one probe: the present, unbound, network-class device.
        # No GPU probe, no bound-device probe, no 19-family blind list.
        self.assertEqual(calls, ["pci:v00008086d0000272B"])

    def test_fallback_blind_list_only_without_modalias_wireless(self):
        with tempfile.TemporaryDirectory() as tmp:
            sys_root = self.make_sys(tmp)
            calls = self.run_load(sys_root, "mt76x2u")
        # Fallback stops as soon as a wireless interface appears.
        self.assertEqual(calls, ["iwlwifi", "rtl8xxxu", "mt76x2u"])


class GitInterrogationTest(unittest.TestCase):
    def test_dev_init_hands_git_answer_to_ordax_run(self):
        dev_init = (ROOT / "bootstrap/dev-base/ordax-dev-init").read_text()
        run = (ROOT / "bootstrap/dev-base/ordax-run").read_text()
        self.assertIn("BOOT_HEAD_SHA=$local_sha", dev_init)
        self.assertIn("ORDAX_BOOT_HEAD_SHA=${BOOT_HEAD_SHA:-}", dev_init)
        self.assertIn("ORDAX_BOOT_CHECKOUT_DIRTY=${BOOT_CHECKOUT_DIRTY:-}", dev_init)
        self.assertIn("source_sha=${ORDAX_BOOT_HEAD_SHA:-}", run)
        # Manual ordax-run still asks git itself.
        self.assertIn('"$GIT_BIN" -C "$WORKTREE" rev-parse HEAD', run)
        self.assertIn('"$GIT_BIN" -C "$WORKTREE" status --porcelain', run)

    def test_dev_init_gate_never_scans_and_probe_is_deferred(self):
        # F2338/P1: the boot gate is identity-only. The full status
        # scan moved to the background probe, whose HEAD-tagged
        # verdict ordax-run consumes before falling back to its
        # own scan; the gate itself must not invoke the scan in
        # any form.
        dev_init_path = ROOT / "bootstrap/dev-base/ordax-dev-init"
        dev_init = dev_init_path.read_text()
        run = (ROOT / "bootstrap/dev-base/ordax-run").read_text()
        gate = shell_function(dev_init_path, "local_checkout_bootable")
        self.assertNotIn("status --porcelain", gate)
        self.assertIn("launch_checkout_dirty_probe() {", dev_init)
        probe = shell_function(dev_init_path, "launch_checkout_dirty_probe")
        self.assertIn("status --porcelain", probe)
        self.assertIn(
            "CHECKOUT_DIRTY_FILE=$STATE_DIR/boot-checkout-dirty", dev_init
        )
        self.assertIn(
            "CHECKOUT_DIRTY_FILE=$STATE_DIR/boot-checkout-dirty", run
        )
        self.assertIn('read_state_value "$CHECKOUT_DIRTY_FILE"', run)

    def test_dev_init_defers_hardware_on_graphical_paths(self):
        # F2343/P2: hardware initialization (network coldplug +
        # optional modules) is not local graphical boot readiness,
        # so the graphical paths launch it deferred and start the
        # Surface without waiting; the recovery tail keeps the
        # blocking call ahead of the pull. The legs keep their
        # order and their timing stamps inside initialize_hardware.
        dev_init_path = ROOT / "bootstrap/dev-base/ordax-dev-init"
        dev_init = dev_init_path.read_text()
        self.assertIn("launch_hardware_init() {", dev_init)
        self.assertIn("await_hardware_ready() {", dev_init)
        self.assertIn(
            "HARDWARE_READY_FILE=$STATE_DIR/boot-hardware-ready", dev_init
        )
        launch = shell_function(dev_init_path, "launch_hardware_init")
        self.assertIn("initialize_hardware", launch)
        self.assertIn('"$HARDWARE_READY_FILE.tmp.$$"', launch)
        # Both graphical call sites launch; neither waits: in the
        # window right before each handoff call, the launch is
        # present and the old synchronous call is gone.
        for mode in ("pinned-graphical", "fast-graphical"):
            site = dev_init.index(f"start_local_surface {mode}")
            window = dev_init[max(0, site - 200):site]
            self.assertIn("launch_hardware_init", window)
            self.assertNotIn("initialize_hardware", window)
        # The recovery tail keeps the old blocking order: hardware,
        # then the pull, and it never launches the deferred job.
        recovery = dev_init[
            dev_init.index("record_boot_handoff recovery-no-checkout"):]
        self.assertLess(
            recovery.index("\ninitialize_hardware\n"),
            recovery.index('"$BIN_DIR/ordax-pull"'),
        )
        self.assertNotIn("launch_hardware_init", recovery)
        # The legs still stamp, in order, inside initialize_hardware.
        hardware = shell_function(dev_init_path, "initialize_hardware")
        self.assertLess(
            hardware.index("initialize_network_hardware"),
            hardware.index("initialize_optional_hardware"),
        )


class HostKeepAliveTest(unittest.TestCase):
    def test_http11_keepalive_with_nodelay_and_post_closes(self):
        handler = host.NativeHostHandler
        self.assertEqual(handler.protocol_version, "HTTP/1.1")
        source = (RUNTIME / "native_host_server.py").read_text()
        # Keep-alive without NODELAY measured ~3x slower; never split them.
        self.assertIn("TCP_NODELAY", source)

        class TrustedHandler(handler):
            def _request_is_trusted(self):  # noqa: D102 - test double
                return True

            def log_message(self, *args):  # noqa: D102 - test double
                pass

        with tempfile.TemporaryDirectory() as tmp:
            Path(tmp, "a.mjs").write_text("export const a = 1;\n")
            Path(tmp, "b.mjs").write_text("export const b = 2;\n")
            server = ThreadingHTTPServer(
                ("127.0.0.1", 0),
                partial(TrustedHandler, directory=tmp),
            )
            server.daemon_threads = True
            thread = threading.Thread(target=server.serve_forever, daemon=True)
            thread.start()
            try:
                conn = http.client.HTTPConnection(
                    "127.0.0.1", server.server_address[1], timeout=5
                )
                conn.request("GET", "/a.mjs")
                first = conn.getresponse()
                self.assertEqual(first.status, 200)
                self.assertEqual(first.version, 11)
                self.assertFalse(first.will_close)
                first.read()
                # Second module on the SAME connection: no reconnect.
                conn.request("GET", "/b.mjs")
                second = conn.getresponse()
                self.assertEqual(second.status, 200)
                second.read()
                # Non-GET closes: unread bodies are never reparsed.
                conn.request("POST", "/a.mjs", body=b"{}",
                             headers={"Content-Type": "application/json"})
                posted = conn.getresponse()
                posted.read()
                self.assertEqual(posted.getheader("Connection"), "close")
                self.assertTrue(posted.will_close)
                conn.close()
            finally:
                server.shutdown()
                server.server_close()


class StaticRevalidationTest(unittest.TestCase):
    """Static Surface files revalidate by ETag instead of no-store.

    Measured on the VM (docs/BOOT-PERFORMANCE.md): the eager graph is
    483 modules / ~3.46 MB plus ~261 KB of blocking CSS; no-store
    re-sent every byte on every boot/reload. no-cache + a strong
    size/mtime_ns ETag answers 304 with no body for an unchanged
    checkout and fresh bytes after any edit, so hot reload is safe.
    """

    def test_etag_304_and_edit_invalidates(self):
        class TrustedHandler(host.NativeHostHandler):
            def _request_is_trusted(self):  # noqa: D102 - test double
                return True

            def log_message(self, *args):  # noqa: D102 - test double
                pass

        with tempfile.TemporaryDirectory() as tmp:
            module = Path(tmp, "a.mjs")
            module.write_text("export const a = 1;\n")
            server = ThreadingHTTPServer(
                ("127.0.0.1", 0),
                partial(TrustedHandler, directory=tmp),
            )
            server.daemon_threads = True
            thread = threading.Thread(target=server.serve_forever, daemon=True)
            thread.start()
            try:
                conn = http.client.HTTPConnection(
                    "127.0.0.1", server.server_address[1], timeout=5
                )
                conn.request("GET", "/a.mjs")
                first = conn.getresponse()
                self.assertEqual(first.status, 200)
                self.assertEqual(first.getheader("Cache-Control"), "no-cache")
                etag = first.getheader("ETag")
                self.assertTrue(etag and etag.startswith('"'), etag)
                self.assertEqual(first.read(), b"export const a = 1;\n")

                # Unchanged: bodyless 304 on the same connection.
                conn.request("GET", "/a.mjs", headers={"If-None-Match": etag})
                second = conn.getresponse()
                self.assertEqual(second.status, 304)
                self.assertEqual(second.getheader("ETag"), etag)
                self.assertEqual(second.read(), b"")

                # Same-size edit: mtime_ns moves the ETag, fresh bytes win.
                module.write_text("export const a = 2;\n")
                conn.request("GET", "/a.mjs", headers={"If-None-Match": etag})
                third = conn.getresponse()
                self.assertEqual(third.status, 200)
                self.assertNotEqual(third.getheader("ETag"), etag)
                self.assertEqual(third.read(), b"export const a = 2;\n")

                # Missing file stays a plain 404 without a validator.
                conn.request("GET", "/missing.mjs")
                missing = conn.getresponse()
                self.assertEqual(missing.status, 404)
                self.assertIsNone(missing.getheader("ETag"))
                missing.read()
                conn.close()
            finally:
                server.shutdown()
                server.server_close()


class BlockingCssBudgetTest(unittest.TestCase):
    """Static byte budget for the CSS that blocks first paint.

    docs/BOOT-PERFORMANCE.md measured the lazy-screen split bringing
    blocking CSS from 357,848 B / 30 sheets to 261,300 B / 19 sheets;
    a static recount on 2026-12-21 found 254,169 B / 18 blocking and
    109,941 B / 13 deferred (preload fetchpriority=low). Nothing
    failed CI if that weight crept back, so this budget guards it:
    growing past it means deferring a screen sheet (the established
    data-ordax-deferred-stylesheet pattern) or consciously raising
    the budget together with a re-measurement in BOOT-PERFORMANCE.md.
    The budget is a regression guard with ~6% headroom over the
    recount, not a product target.
    """

    BLOCKING_BUDGET_BYTES = 270_000
    BLOCKING_BUDGET_SHEETS = 18

    def test_blocking_css_stays_within_budget_and_deferred_stays_low(self):
        index = ROOT / "system/composition/native/index.html"
        html = index.read_text(encoding="utf-8")
        # Inline <style>/@import would escape the byte count entirely.
        self.assertNotIn("<style", html.lower(),
                         "inline <style> escapes the CSS budget: move it "
                         "to a counted sheet or raise the budget with a "
                         "BOOT-PERFORMANCE.md re-measurement")
        self.assertNotIn("@import", html.lower(),
                         "@import escapes the CSS budget")
        blocking: list[tuple[str, int]] = []
        deferred: list[str] = []

        def attr(tag: str, name: str) -> str:
            match = re.search(
                rf"""{name}\s*=\s*(?:"([^"]*)"|'([^']*)'|([^\s>]+))""",
                tag, re.IGNORECASE)
            if match is None:
                return ""
            return next(g for g in match.groups() if g is not None)

        for tag in re.findall(r"<link\b[^>]*>", html, re.IGNORECASE):
            href = attr(tag, "href")
            if ".css" not in href.lower():
                continue
            # Query/fragment must not hide a sheet from the budget.
            sheet_href = re.split(r"[?#]", href, maxsplit=1)[0]
            self.assertTrue(sheet_href.lower().endswith(".css"),
                            f"unclassifiable stylesheet href: {href}")
            sheet = (index.parent / sheet_href).resolve()
            self.assertTrue(sheet.is_file(), f"missing stylesheet: {href}")
            self.assertNotIn(
                "@import", sheet.read_text(encoding="utf-8",
                                            errors="ignore").lower(),
                f"@import in {href} escapes the CSS budget")
            rel = attr(tag, "rel").lower().split()
            if "data-ordax-deferred-stylesheet" in tag:
                # Deferred screens must never compete with first paint.
                self.assertIn("preload", rel, href)
                self.assertEqual(attr(tag, "fetchpriority").lower(),
                                 "low", href)
                deferred.append(sheet_href)
            elif "stylesheet" in rel:
                blocking.append((sheet_href, sheet.stat().st_size))
            else:
                # Any other .css <link> (e.g. preload as=style without
                # the deferred marker) must fail loudly, not slip
                # past both lists.
                self.fail(f"unclassified stylesheet link escapes the "
                          f"CSS budget: {tag}")
        self.assertTrue(deferred, "lazy-screen CSS split disappeared")
        # first-run.css (148,493 B) is onboarding-only and must stay
        # out of the common boot path (lazy-screens.mjs loads it).
        self.assertNotIn(
            "first-run.css", [Path(href).name for href, _ in blocking]
        )
        total = sum(size for _, size in blocking)
        self.assertLessEqual(
            len(blocking),
            self.BLOCKING_BUDGET_SHEETS,
            f"{len(blocking)} blocking sheets over budget "
            f"{self.BLOCKING_BUDGET_SHEETS}: defer a screen sheet or "
            "raise the budget with a BOOT-PERFORMANCE.md re-measurement",
        )
        self.assertLessEqual(
            total,
            self.BLOCKING_BUDGET_BYTES,
            f"blocking CSS is {total} B, over budget "
            f"{self.BLOCKING_BUDGET_BYTES} B: defer a screen sheet or "
            "raise the budget with a BOOT-PERFORMANCE.md re-measurement",
        )


if __name__ == "__main__":
    unittest.main()
