"""Contracts for the three owner-stick live failures (2026-12-11).

1. Git without curl has no https transport: remote check died locally.
2. MCP agent exec'd a host python3 that does not exist (chroot only).
3. Removing the Wi-Fi adapter left the UI showing connected, and a
   stale WPA owner blocked every later connect.
"""
import pathlib
import unittest

ROOT = pathlib.Path(__file__).resolve().parents[1]


def read(rel):
    return (ROOT / rel).read_text(encoding="utf-8")


class OwnerLiveFixesContractTest(unittest.TestCase):
    def test_git_https_transport_is_built_and_verified(self):
        # Static owner base cannot build libcurl; HTTPS git lives in the
        # shared-libs Surface runtime (Buildroot has no GIT_CURL symbol:
        # selecting libcurl enables the transport).
        defconfig = read("bootstrap/surface-runtime/configs/ordax_surface_defconfig")
        for symbol in ("BR2_PACKAGE_GIT=y", "BR2_PACKAGE_LIBCURL=y",
                       "BR2_PACKAGE_OPENSSL=y", "BR2_PACKAGE_LIBCURL_OPENSSL=y"):
            self.assertIn(symbol, defconfig.splitlines())
        build = read("bootstrap/surface-runtime/build.py")
        self.assertIn('"BR2_PACKAGE_LIBCURL=y"', build)

    def test_mcp_agent_runs_in_graphical_chroot_after_binds(self):
        surface = read("system/surface/bin/ordax-surface")
        self.assertIn('chroot "$RUNTIME_ROOT"', surface)
        self.assertIn("/ordax/state/ordax/mcp/agent.py", surface)
        self.assertNotIn('/usr/bin/python3 "$MCP_AGENT"', surface)
        self.assertLess(
            surface.index("bind_runtime_mounts ||"),
            surface.index("ensure_mcp_agent ||"),
        )

    def test_absent_adapter_publishes_disconnected_status(self):
        broker = read("system/surface/runtime/network_broker.sh")
        self.assertIn('if [ "$action" = status ]', broker)
        host = read("system/surface/runtime/native_host_server.py")
        self.assertIn('"unavailableReason": "no-wlan-interface"', host)
        panel = read("system/surface/ui/network-quick-panel.mjs")
        # Live while open: the panel polls through the shared visibility
        # poll (immediate refresh on open, 5s cadence while visible, one
        # refresh on return from hidden), never a raw setInterval that
        # keeps reading host ports against a hidden document. Removing
        # the adapter therefore flips the open panel to disconnected
        # within one cadence instead of only on the next open.
        self.assertIn(
            'import { createVisibilityPoll } '
            'from "../../services/surface/visibility-poll.mjs";',
            panel,
        )
        self.assertIn("poll = createVisibilityPoll({", panel)
        self.assertIn("intervalMs: 5000,", panel)
        self.assertIn("task: () => { void refresh(); },", panel)
        self.assertNotIn("pollTimer = setInterval", panel)
        # The poll exists only while the panel is open: created on the
        # open event, destroyed on close and on panel destroy.
        self.assertIn(
            'panel.addEventListener("ordax:quick-panel-open", onOpen);', panel)
        self.assertIn(
            'panel.addEventListener("ordax:quick-panel-close", onClose);', panel)
        self.assertEqual(panel.count("poll?.destroy();"), 2)

    def test_stale_wpa_owner_is_recovered(self):
        broker = read("system/surface/runtime/network_broker.sh")
        self.assertIn('"/sys/class/net/$wifi"', broker)
        self.assertIn('kill -TERM "$owner_pid"', broker)


if __name__ == "__main__":
    unittest.main()
