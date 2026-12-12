import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "system/surface/runtime"))
from owner_media_share import LanShare  # noqa: E402


class InboundFirewallTest(unittest.TestCase):
    def test_ordax_network_installs_default_drop_chain(self):
        text = (ROOT / "bootstrap/dev-base/ordax-network").read_text()
        self.assertIn("apply_inbound_firewall", text)
        # Installed before the hardware-only exit, so --init-hardware
        # already protects the box before any address exists.
        self.assertLess(text.index("apply_inbound_firewall\n"),
                        text.index('[ "$hardware_only" -eq 1 ]'))
        for anchor in (
            "-N ORDAX-IN", "-F ORDAX-IN", "-i lo -j ACCEPT",
            "--ctstate ESTABLISHED,RELATED",
            "--dport 5353", "--dport 17641", "--dport 17642:17661",
            "-A ORDAX-IN -j DROP", "-C INPUT -j ORDAX-IN",
            "ORDAX_FIREWALL:-on", "rp_filter=2", "accept_redirects=0",
        ):
            self.assertIn(anchor, text)
        # Both families: DHCPv4 67->68 and DHCPv6 547->546 replies pass.
        self.assertIn("fw_dhcp_sport=67", text)
        self.assertIn("fw_dhcp_sport=547", text)
        self.assertIn("ipv6-icmp", text)

    def test_lan_share_binds_inside_firewall_range(self):
        with tempfile.TemporaryDirectory() as tmp:
            shares = [LanShare(tmp), LanShare(tmp)]
            try:
                ports = [share.port for share in shares]
                self.assertEqual(len(set(ports)), 2)
                for port in ports:
                    self.assertGreaterEqual(port, 17642)
                    self.assertLessEqual(port, 17661)
            finally:
                for share in shares:
                    share.server.server_close()


if __name__ == "__main__":
    unittest.main()
