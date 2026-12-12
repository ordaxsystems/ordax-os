"""Every BusyBox applet invoked by shipped scripts must be guaranteed.

Both invocation forms count: the literal ``/bin/busybox <applet>`` and the
canonical ``bb <applet>`` dispatch (ordax-run/ordax-remote/dev-helpers/
supervisor), whose fallback resolves the same applet name from PATH only
on dev/test hosts without BusyBox. Scanning only the literal form would
let a ``bb ip`` slip past the guarantee below.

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
            # Comment-only lines are prose ("a missing /bin/busybox
            # silently disables..."), never an invocation.
            code = "\n".join(
                line for line in text.splitlines()
                if not line.lstrip().startswith("#")
            )
            for applet in re.findall(
                r"(?:/bin/busybox|(?<![\w/-])bb) ([a-z][a-z0-9_-]*)", code
            ):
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

    def test_supervisor_uses_canonical_bb_dispatch(self):
        # ~100 hardcoded /bin/busybox calls collapsed into the one bb()
        # resolution point. The only literal paths left are the bb()
        # definitions themselves and argv contexts a shell function cannot
        # fill: CHROOT_BIN's env-overridable default and the tar argv handed
        # to run_bounded_update_job.
        text = (ROOT / "system" / "supervisor").read_text(encoding="utf-8")
        self.assertIn(
            "bb() {\n"
            "    if [ -x /bin/busybox ]; then\n"
            '        /bin/busybox "$@"\n'
            "    else\n"
            '        command "$@"\n'
            "    fi\n"
            "}",
            text,
        )
        literal = [
            line.strip()
            for line in text.splitlines()
            if "/bin/busybox" in line and not line.strip().startswith("#")
        ]
        self.assertEqual(
            literal,
            [
                "CHROOT_BIN=${ORDAX_CHROOT_BIN:-/bin/busybox}",
                "if [ -x /bin/busybox ]; then",
                "BUSYBOX_BIN=/bin/busybox",
                "if [ -x /bin/busybox ]; then",
                '/bin/busybox "$@"',
                "if [ -x /bin/busybox ]; then BUSYBOX_BIN=/bin/busybox; fi",
                'if ! run_bounded_update_job yes "$STAGE_TIMEOUT" '
                '/bin/busybox tar -xf "$stage_archive" -C "$stage_dir" '
                '>>"$UPDATE_LOG" 2>&1; then',
            ],
        )
        # The migrated calls are still closure-audited via the bb scan.
        invoked = invoked_applets()
        for applet in ("blkid", "flock", "mount", "reboot", "tar", "umount"):
            self.assertIn("system/supervisor", invoked[applet], applet)

    def test_busybox_ip_is_never_invoked(self):
        self.assertNotIn("ip", invoked_applets())
        self.assertNotIn("ip", guaranteed_applets())


if __name__ == "__main__":
    unittest.main()
