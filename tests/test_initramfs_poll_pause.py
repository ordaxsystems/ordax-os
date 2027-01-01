#!/usr/bin/env python3
"""Regression tests for the initramfs enumeration poll pause.

Field failure (first physical boot, 2026-12-14): the fixed initramfs
BusyBox is built from allnoconfig plus an explicit selector list, and
a build without CONFIG_FEATURE_FANCY_SLEEP parses sleep arguments as
integers only, so the poll loops' bare `sleep 0.2` died with
"sleep: invalid number '0.2'". PID 1 runs under `set -e`, so the
first failing pause exited the shell into the EXIT trap
("initramfs init exited unexpectedly") before the stick -- already
present and correctly labeled -- was ever found. These tests pin the
guarded poll_pause helper statically and prove behaviorally, with an
integer-only sleep stub, that both wait loops now spend their full
enumeration budget and reach their own named outcomes, while the
pristine bare-sleep shape dies on its first pause exactly as shipped.
"""

from __future__ import annotations

from pathlib import Path
import re
import shutil
import subprocess
import tempfile
import unittest


ROOT = Path(__file__).resolve().parents[1]
INIT = (ROOT / "bootstrap/initramfs/root/init").read_text(encoding="utf-8")

SHELL = shutil.which("dash") or shutil.which("sh")

# BusyBox sleep without CONFIG_FEATURE_FANCY_SLEEP: integer-only
# parser; a fractional argument fails with the field-observed message.
INTEGER_ONLY_SLEEP = """\
sleep() {
    case "$1" in
        *.*) printf '%s\\n' "sleep: invalid number '$1'" >&2; return 1 ;;
        *) return 0 ;;
    esac
}
"""


def _function_body(source: str, signature: str) -> str:
    token = f"{signature}() {{\n"
    assert source.count(token) == 1, f"missing or duplicate function: {signature}"
    return token + source.split(token, 1)[1].split("\n}\n", 1)[0] + "\n}\n"


def _run_harness(body: str) -> subprocess.CompletedProcess:
    with tempfile.TemporaryDirectory() as tmp:
        script = Path(tmp) / "harness.sh"
        script.write_text(body, encoding="utf-8")
        return subprocess.run(
            [SHELL, str(script)],
            cwd=tmp,
            capture_output=True,
            text=True,
            timeout=30,
        )


def _resume_harness(pause_line: str, with_helper: bool) -> str:
    helper = _function_body(INIT, "poll_pause") if with_helper else ""
    return f"""#!/bin/sh
set -eu
trap 'echo "TRAP-RESCUE: initramfs init exited unexpectedly"' EXIT
{INTEGER_ONLY_SLEEP}
{helper}
printf '0\\n' > ./asked_count
owner_esp_device() {{
    n=$(cat ./asked_count)
    n=$((n + 1))
    printf '%s\\n' "$n" > ./asked_count
    if test "$n" -ge 3; then
        printf '%s\\n' "/dev/sda1"
    fi
    return 0
}}
esp_device=""
resume_attempts=".................................................."
while test -n "$resume_attempts"; do
    resume_attempts=${{resume_attempts#?}}
    esp_device=$(owner_esp_device)
    case "$esp_device" in
        ?*) break ;;
    esac
    {pause_line}
done
trap - EXIT
echo "SURVIVED: esp_device=$esp_device asked=$(cat ./asked_count)"
"""


def _discovery_harness(pause_line: str, with_helper: bool) -> str:
    helper = _function_body(INIT, "poll_pause") if with_helper else ""
    return f"""#!/bin/sh
set -eu
trap 'echo "TRAP-RESCUE: initramfs init exited unexpectedly"' EXIT
{INTEGER_ONLY_SLEEP}
{helper}
printf '0\\n' > ./disc_count
discover_owner_development_device() {{
    n=$(cat ./disc_count)
    n=$((n + 1))
    printf '%s\\n' "$n" > ./disc_count
    ORDAX_DEVICE_MATCHES=0
}}
rescue() {{ echo "EXPLICIT-RESCUE: $*"; }}
attempts_left=".................................................."
while test -n "$attempts_left"; do
    attempts_left=${{attempts_left#?}}
    discover_owner_development_device
    case "$ORDAX_DEVICE_MATCHES" in
        1) break ;;
        0)
            case "$attempts_left" in
                "") rescue "owner-development USB root not found on exactly one removable ORDAX/ORDAX-ESP device" ;;
                *) {pause_line} ;;
            esac
            ;;
        *) rescue "multiple owner-development USB roots detected" ;;
    esac
done
trap - EXIT
echo "LOOP-ENDED scans=$(cat ./disc_count)"
"""


class PollPauseStaticContractTests(unittest.TestCase):
    def test_poll_pause_is_the_only_fractional_sleep(self) -> None:
        self.assertEqual(
            re.findall(r"sleep [0-9]+\.[0-9]+", INIT),
            ["sleep 0.2"],
            "the fractional sleep may exist only inside poll_pause",
        )
        self.assertIn("    sleep 0.2 2>/dev/null || sleep 1 || true\n", INIT)

    def test_poll_pause_defined_once_before_its_consumers(self) -> None:
        self.assertEqual(INIT.count("poll_pause() {"), 1)
        self.assertLess(
            INIT.index("poll_pause() {"),
            INIT.index("attempt_hibernate_resume() {"),
        )

    def test_both_wait_loops_pause_through_the_helper(self) -> None:
        resume_body = _function_body(INIT, "attempt_hibernate_resume")
        self.assertIn("\n        poll_pause\n", resume_body)
        self.assertNotIn("sleep 0.2", resume_body)
        self.assertIn("*) poll_pause ;;", INIT)
        self.assertNotIn("*) sleep 0.2 ;;", INIT)

    def test_start_never_asks_a_disk_of_another_kind(self) -> None:
        # An old disk inside that no longer answers must not hold the start.
        self.assertNotIn("findfs LABEL=ORDAX-ESP", INIT)
        with tempfile.TemporaryDirectory() as tmp:
            for name, part, removable in (("sda", "1", "0"), ("sdb", "1", "1"), ("sdb", "2", "1")):
                place = Path(tmp, "block", name, f"{name}{part}")
                place.mkdir(parents=True)
                (place / "partition").write_text(part + "\n")
                (place.parent / "removable").write_text(removable + "\n")
                Path(tmp, "class").mkdir(exist_ok=True)
                Path(tmp, "class", place.name).symlink_to(place)
            body = _function_body(INIT, "owner_esp_device").replace("/sys/class/block", f"{tmp}/class")
            for wanted, asked in (("1", "/dev/sdb1"), ("0", "/dev/sda1")):
                result = _run_harness(f"""set -eu
OWNER_ROOT_REMOVABLE={wanted}
blkid() {{ echo "$1" >> ./asked; echo "$1: LABEL=\\"ORDAX-ESP\\" TYPE=\\"vfat\\""; }}
{body}
echo "found=$(owner_esp_device) asked=$(cat ./asked)"
""")
                self.assertEqual(result.stdout.strip(), f"found={asked} asked={asked}", result.stderr)

    def test_init_still_parses(self) -> None:
        init_path = ROOT / "bootstrap/initramfs/root/init"
        subprocess.run([SHELL, "-n", str(init_path)], check=True)


@unittest.skipUnless(SHELL, "a POSIX shell is required for the behavioral proof")
class PollPauseBehaviorTests(unittest.TestCase):
    def test_resume_loop_survives_and_finds_the_device(self) -> None:
        result = _run_harness(_resume_harness("poll_pause", with_helper=True))
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("SURVIVED: esp_device=/dev/sda1 asked=3", result.stdout)
        self.assertNotIn("TRAP-RESCUE", result.stdout)

    def test_resume_loop_pristine_shape_dies_on_first_pause(self) -> None:
        # Control: the shipped bare-sleep shape must reproduce the
        # field failure under the same integer-only sleep, proving
        # the harness can bite.
        result = _run_harness(_resume_harness("sleep 0.2", with_helper=False))
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("TRAP-RESCUE: initramfs init exited unexpectedly", result.stdout)
        self.assertEqual(result.stderr.count("invalid number '0.2'"), 1)

    def test_discovery_loop_spends_full_budget_and_names_failure(self) -> None:
        result = _run_harness(_discovery_harness("poll_pause", with_helper=True))
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("EXPLICIT-RESCUE: owner-development USB root not found", result.stdout)
        self.assertIn("LOOP-ENDED scans=50", result.stdout)
        self.assertNotIn("TRAP-RESCUE", result.stdout)

    def test_discovery_loop_pristine_shape_dies_on_first_pause(self) -> None:
        result = _run_harness(_discovery_harness("sleep 0.2", with_helper=False))
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("TRAP-RESCUE: initramfs init exited unexpectedly", result.stdout)
        self.assertNotIn("EXPLICIT-RESCUE", result.stdout)


if __name__ == "__main__":
    unittest.main()
