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
        fragment = read("bootstrap/independent-base/configs/owner-development.fragment")
        self.assertIn("BR2_PACKAGE_GIT_CURL=y", fragment)
        build = read("bootstrap/independent-base/build.py")
        self.assertIn('"BR2_PACKAGE_GIT_CURL=y"', build)
        self.assertIn("git-remote-https", build)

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
        self.assertIn("pollTimer = setInterval", panel)

    def test_stale_wpa_owner_is_recovered(self):
        broker = read("system/surface/runtime/network_broker.sh")
        self.assertIn('"/sys/class/net/$wifi"', broker)
        self.assertIn('kill -TERM "$owner_pid"', broker)


if __name__ == "__main__":
    unittest.main()
