"""Wired boot must wait for autonegotiation, not read carrier once.

A plugged gigabit cable reports carrier=0 for 1-3s after link-up.
Both boot owners (bootstrap bring-up and ordax-network) gated DHCP on
that first read and skipped a live cable.
"""

from __future__ import annotations

import subprocess
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
OWNERS = (
    ROOT / "bootstrap/network/bring-up",
    ROOT / "bootstrap/dev-base/ordax-network",
)


def extract_wait(text: str) -> str:
    start = text.index("LINK_WAIT_BUDGET=")
    end = text.index("\n}\n", start) + 3
    return text[start:end]


class EthernetLinkNegotiationTest(unittest.TestCase):
    def test_both_boot_owners_wait_for_carrier_before_dhcp(self) -> None:
        for owner in OWNERS:
            text = owner.read_text(encoding="utf-8")
            self.assertIn("wait_for_carrier()", text, owner)
            self.assertIn("LINK_WAIT_BUDGET=4", text, owner)
            wait_call = text.index('wait_for_carrier "$')
            dhcp = text.index("udhcpc", wait_call) if "bring-up" in str(owner) else text.index('try_dhcp "$iface"', wait_call)
            self.assertLess(wait_call, dhcp, owner)

    def test_carrier_arriving_during_negotiation_is_accepted(self) -> None:
        for owner in OWNERS:
            snippet = extract_wait(owner.read_text(encoding="utf-8"))
            with tempfile.TemporaryDirectory() as tmp:
                net = Path(tmp)
                (net / "carrier").write_text("0\n")
                script = (
                    f"{snippet}\n"
                    f'(sleep 2; printf "1\\n" > "{net}/carrier") &\n'
                    f'wait_for_carrier "{net}" && echo LINK-UP\n'
                )
                result = subprocess.run(
                    ["sh", "-c", script], capture_output=True, text=True, timeout=15
                )
                self.assertIn("LINK-UP", result.stdout, (owner, result.stderr))

    def test_unplugged_cable_fails_bounded_and_budget_is_shared(self) -> None:
        snippet = extract_wait(OWNERS[0].read_text(encoding="utf-8"))
        with tempfile.TemporaryDirectory() as tmp:
            net = Path(tmp)
            (net / "carrier").write_text("0\n")
            script = (
                f"{snippet}\n"
                f'wait_for_carrier "{net}" || echo FIRST-FAILED\n'
                f'echo "budget=$LINK_WAIT_BUDGET"\n'
            )
            result = subprocess.run(
                ["sh", "-c", script], capture_output=True, text=True, timeout=15
            )
            self.assertIn("FIRST-FAILED", result.stdout)
            self.assertIn("budget=0", result.stdout)


if __name__ == "__main__":
    unittest.main()
