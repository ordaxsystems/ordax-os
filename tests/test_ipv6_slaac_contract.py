"""IPv6 SLAAC is additive/fail-soft and never gates IPv4."""
import hashlib, json
from pathlib import Path
import unittest
ROOT = Path(__file__).resolve().parents[1]

class Ipv6SlaacContractTest(unittest.TestCase):
    def test_bring_up_enables_slaac_fail_soft(self):
        t = (ROOT/"bootstrap/network/bring-up").read_text()
        self.assertIn("enable_ipv6_slaac", t)
        self.assertIn("/proc/sys/net/ipv6/conf/$1", t)
        self.assertIn("accept_ra", t)
        self.assertIn('[ -d "$_v6_conf" ] || return 0', t)
        # IPv4 DHCP still gates success, after SLAAC enable.
        self.assertLess(t.index('enable_ipv6_slaac "$iface"'), t.index("udhcpc -n -q"))
        self.assertNotIn("udhcpc6 -", t)  # no DHCPv6 client is started
        # disable_ipv6 first (re-enable reinitializes addrconf) and
        # accept_ra=2 so forwarding cannot silence router advertisements.
        self.assertLess(t.index('>"$_v6_conf/disable_ipv6"'),
                        t.index('>"$_v6_conf/accept_ra"'))
        self.assertIn("printf '2\\n' >\"$_v6_conf/accept_ra\"", t)
        # SLAAC is enabled before link-up so the router solicitation fires.
        self.assertLess(t.index('enable_ipv6_slaac "$iface"'),
                        t.index('"$NETBOX" ifconfig "$iface" up'))

    def test_broker_ipv6_helpers_and_enable(self):
        t = (ROOT/"system/surface/runtime/network_broker.sh").read_text()
        for needle in ("have_ipv6()", "have_any_ipv6()", "enable_ipv6_slaac()",
                       "-6 -o addr show", 'enable_ipv6_slaac "$_dhcp_iface"'):
            self.assertIn(needle, t)
        # IPv4 path unchanged: lease success still keyed on have_ipv4.
        self.assertIn('have_ipv4 "$_dhcp_iface" || {', t)

    def test_bring_up_hash_contract_matches(self):
        src = json.loads((ROOT/"bootstrap/network/source.json").read_text())
        actual = hashlib.sha256((ROOT/"bootstrap/network/bring-up").read_bytes()).hexdigest()
        self.assertEqual(src["runtime"]["bring_up_sha256"], actual)
        self.assertEqual(src["busybox"]["required_applets"], ["ifconfig","route","udhcpc"])

if __name__ == "__main__":
    unittest.main()
