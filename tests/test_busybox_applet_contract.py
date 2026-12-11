"""Every /bin/busybox applet invoked by shipped scripts must be guaranteed.

Regression: the Surface time-sync gate called `/bin/busybox ip`, but the
BusyBox ip applet is forbidden in this rootfs (iproute2 owns /sbin/ip), so
the gate never passed, NTP never ran, and a broken RTC kept the clock in
2015 -- breaking TLS for updates and the stick MCP agent.
"""

import re
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
BUILD = ROOT / "bootstrap" / "independent-base" / "build.py"


def guaranteed_applets() -> set[str]:
    text = BUILD.read_text(encoding="utf-8")
    section = text.split("required_applets = {", 1)[1].split(
        'missing = required_applets - applets', 1
    )[0]
    return set(re.findall(r'"([a-z0-9_-]+)"', section))


def invoked_applets() -> dict[str, list[str]]:
    found: dict[str, list[str]] = {}
    for base in ("system", "bootstrap"):
        for path in (ROOT / base).rglob("*"):
            if not path.is_file() or "__pycache__" in path.parts:
                continue
            try:
                text = path.read_text(encoding="utf-8", errors="strict")
            except (UnicodeDecodeError, OSError):
                continue
            for applet in re.findall(r"/bin/busybox ([a-z][a-z0-9_-]*)", text):
                if applet in {"unavailable", "is"}:  # prose, not invocation
                    continue
                found.setdefault(applet, []).append(
                    str(path.relative_to(ROOT))
                )
    return found


class BusyboxAppletContractTests(unittest.TestCase):
    def test_invoked_applets_are_guaranteed_by_the_build(self):
        guaranteed = guaranteed_applets()
        missing = {
            applet: sorted(set(paths))
            for applet, paths in invoked_applets().items()
            if applet not in guaranteed
        }
        self.assertEqual(missing, {})

    def test_busybox_ip_is_never_invoked(self):
        self.assertNotIn("ip", invoked_applets())
        self.assertNotIn("ip", guaranteed_applets())


if __name__ == "__main__":
    unittest.main()
