#!/usr/bin/env python3
"""F2338 (P1 + V1): deferred dirty-checkout probe and splash-gated
handoff markers.

P1 -- the boot gate in ordax-dev-init is identity-only. The full
`git status --porcelain` scan that used to sit inside
local_checkout_bootable gated nothing (a dirty checkout boots
as-is) and cost seconds of USB time on the critical path. The scan
moved to launch_checkout_dirty_probe: a background probe whose
HEAD-tagged verdict ("<sha> 0|1") lands in
$STATE_DIR/boot-checkout-dirty, and ordax-run consumes the verdict
when the env handoff left the answer open, falling back to its own
scan otherwise. These tests pin:

- the gate approves/rejects on identity alone and never invokes
  the scan (a logging git stub counts the calls);
- the probe is really background (launch returns while the scan
  still sleeps) and writes the tagged verdict for dirty and clean
  checkouts, clearing any stale verdict synchronously at launch;
- ordax-run consumes a matching verdict without asking git,
  ignores a foreign/stale verdict, ignores the file outside a
  dev-init handoff (manual run), and falls back to its own scan
  whenever no usable verdict exists.

V1 -- the two handoff markers in the initramfs /init were written
straight to /dev/tty0, outside the splash gate every other tty0
write obeys, so a raw marker line flickered over the splash on the
normal path. The mirrors now sit behind the same condition say()
uses. These tests pin the gate's presence around both mirrors
(stdout and serial mirrors untouched) and execute the extracted
gated block against a pty standing in for tty0: splash mode writes
nothing to the display, verbose mode writes the marker. The block
text is extracted verbatim; only the device path is substituted,
because the test environment cannot bind over /dev/tty0.
"""

from __future__ import annotations

import os
from pathlib import Path
import re
import select
import subprocess
import tempfile
import time
import unittest

ROOT = Path(__file__).resolve().parents[1]
DEV_INIT = ROOT / "bootstrap/dev-base/ordax-dev-init"
RUN = ROOT / "bootstrap/dev-base/ordax-run"
INIT = ROOT / "bootstrap/initramfs/root/init"

FAKE_SHA = "a" * 40
OTHER_SHA = "b" * 40
WARNING = "checkout com edicoes locais; iniciando como esta"

GIT_STUB = """#!/bin/sh
printf '%s\\n' "$*" >>"$GIT_STUB_LOG"
while [ $# -gt 0 ]; do
    case "$1" in
        -C) shift 2 ;;
        rev-parse)
            printf '%s\\n' "$GIT_STUB_SHA"
            exit 0
            ;;
        status)
            case "$GIT_STUB_STATUS" in
                sleep-dirty)
                    sleep 1
                    printf '%s\\n' ' M system/entrypoint'
                    ;;
                dirty)
                    printf '%s\\n' ' M system/entrypoint'
                    ;;
                *)
                    ;;
            esac
            exit 0
            ;;
        *)
            exit 0
            ;;
    esac
done
"""


def shell_function(path: Path, name: str) -> str:
    text = path.read_text(encoding="utf-8")
    start = text.index(f"{name}() {{")
    end = text.index("\n}\n", start) + 3
    return text[start:end]


def run_sh(script: str, env: dict[str, str]) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        ["/bin/sh", "-c", script],
        capture_output=True,
        text=True,
        env=env,
        timeout=30,
    )


class GitStubFixture(unittest.TestCase):
    def setUp(self) -> None:
        self.temp = tempfile.TemporaryDirectory()
        self.root = Path(self.temp.name)
        self.stub_bin = self.root / "stub-bin"
        self.stub_bin.mkdir()
        stub = self.stub_bin / "git"
        stub.write_text(GIT_STUB, encoding="utf-8")
        stub.chmod(0o755)
        self.git_log = self.root / "git-calls.log"
        self.worktree = self.root / "worktree"
        (self.worktree / ".git").mkdir(parents=True)
        entrypoint = self.worktree / "system" / "entrypoint"
        entrypoint.parent.mkdir(parents=True)
        entrypoint.write_text("#!/bin/sh\nexit 0\n", encoding="utf-8")
        entrypoint.chmod(0o755)
        self.state = self.root / "state"
        self.state.mkdir()
        self.verdict = self.state / "boot-checkout-dirty"

    def tearDown(self) -> None:
        self.temp.cleanup()

    def env(self, **extra: str) -> dict[str, str]:
        env = {
            "PATH": f"{self.stub_bin}:/usr/bin:/bin",
            "GIT_STUB_LOG": str(self.git_log),
            "GIT_STUB_SHA": FAKE_SHA,
            "GIT_STUB_STATUS": "dirty",
        }
        env.update(extra)
        return env

    def git_calls(self) -> str:
        return self.git_log.read_text(encoding="utf-8") if self.git_log.exists() else ""

    def wait_for_verdict(self) -> str:
        deadline = time.time() + 10
        while time.time() < deadline:
            if self.verdict.exists():
                return self.verdict.read_text(encoding="utf-8").strip()
            time.sleep(0.05)
        self.fail("deferred probe never wrote its verdict file")


class DevInitGateTest(GitStubFixture):
    HARNESS = """
WORKTREE="{worktree}"
STATE_DIR="{state}"
CHECKOUT_DIRTY_FILE=$STATE_DIR/boot-checkout-dirty
BOOT_HEAD_SHA=""
BOOT_CHECKOUT_DIRTY=""
say() {{ :; }}
say_err() {{ :; }}
{is_commit_sha}
{gate}
{probe}
"""

    def harness(self) -> str:
        return self.HARNESS.format(
            worktree=self.worktree,
            state=self.state,
            is_commit_sha=shell_function(DEV_INIT, "is_commit_sha"),
            gate=shell_function(DEV_INIT, "local_checkout_bootable"),
            probe=shell_function(DEV_INIT, "launch_checkout_dirty_probe"),
        )

    def test_gate_approves_on_identity_and_never_scans(self) -> None:
        script = self.harness() + """
local_checkout_bootable
echo "RC=$?"
echo "SHA=$BOOT_HEAD_SHA"
echo "DIRTY=[$BOOT_CHECKOUT_DIRTY]"
"""
        result = run_sh(script, self.env())
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("RC=0", result.stdout)
        self.assertIn(f"SHA={FAKE_SHA}", result.stdout)
        # The answer stays open: the gate no longer decides dirtiness.
        self.assertIn("DIRTY=[]", result.stdout)
        calls = self.git_calls()
        self.assertIn("rev-parse", calls)
        self.assertNotIn("status --porcelain", calls)

    def test_gate_rejects_missing_entrypoint(self) -> None:
        (self.worktree / "system" / "entrypoint").unlink()
        script = self.harness() + """
local_checkout_bootable || echo "RC=1"
"""
        result = run_sh(script, self.env())
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("RC=1", result.stdout)
        self.assertNotIn("status --porcelain", self.git_calls())

    def test_gate_rejects_invalid_head_sha(self) -> None:
        script = self.harness() + """
local_checkout_bootable || echo "RC=1"
"""
        result = run_sh(script, self.env(GIT_STUB_SHA="not-a-sha"))
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("RC=1", result.stdout)
        self.assertNotIn("status --porcelain", self.git_calls())

    def test_probe_writes_dirty_verdict_tagged_with_head(self) -> None:
        script = self.harness() + """
BOOT_HEAD_SHA={sha}
launch_checkout_dirty_probe
""".format(sha=FAKE_SHA)
        result = run_sh(script, self.env())
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(self.wait_for_verdict(), f"{FAKE_SHA} 1")
        self.assertIn("status --porcelain", self.git_calls())

    def test_probe_writes_clean_verdict(self) -> None:
        script = self.harness() + """
BOOT_HEAD_SHA={sha}
launch_checkout_dirty_probe
""".format(sha=FAKE_SHA)
        result = run_sh(script, self.env(GIT_STUB_STATUS="clean"))
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(self.wait_for_verdict(), f"{FAKE_SHA} 0")

    def test_probe_launch_is_background_and_clears_stale_verdict(self) -> None:
        self.verdict.write_text(f"{OTHER_SHA} 1\n", encoding="utf-8")
        script = self.harness() + """
BOOT_HEAD_SHA={sha}
launch_checkout_dirty_probe
if [ -e "$CHECKOUT_DIRTY_FILE" ]; then
    echo "VERDICT=present"
else
    echo "VERDICT=absent"
fi
""".format(sha=FAKE_SHA)
        result = run_sh(script, self.env(GIT_STUB_STATUS="sleep-dirty"))
        self.assertEqual(result.returncode, 0, result.stderr)
        # The stale verdict was removed synchronously at launch and
        # the sleeping scan has not replaced it yet: the launch did
        # not wait for the scan.
        self.assertIn("VERDICT=absent", result.stdout)
        self.assertEqual(self.wait_for_verdict(), f"{FAKE_SHA} 1")


class OrdaxRunConsumptionTest(GitStubFixture):
    def case_block(self) -> str:
        text = RUN.read_text(encoding="utf-8")
        start = text.index('case "${ORDAX_BOOT_CHECKOUT_DIRTY:-}" in')
        end = text.index("\nesac", start) + len("\nesac")
        return text[start:end]

    def harness(self, source_sha: str = FAKE_SHA) -> str:
        return """
WORKTREE="{worktree}"
STATE_DIR="{state}"
CHECKOUT_DIRTY_FILE=$STATE_DIR/boot-checkout-dirty
GIT_BIN=git
source_sha={source_sha}
{is_sha}
{read_state_value}
{case_block}
""".format(
            worktree=self.worktree,
            state=self.state,
            source_sha=source_sha,
            is_sha=shell_function(RUN, "is_sha"),
            read_state_value=shell_function(RUN, "read_state_value"),
            case_block=self.case_block(),
        )

    def scenario(self, env_extra: dict[str, str], stub_status: str = "dirty"):
        result = run_sh(
            self.harness(), self.env(GIT_STUB_STATUS=stub_status, **env_extra)
        )
        self.assertEqual(result.returncode, 0, result.stderr)
        return result

    def test_env_dirty_verdict_warns_without_asking_git(self) -> None:
        result = self.scenario({"ORDAX_BOOT_CHECKOUT_DIRTY": "1"})
        self.assertIn(WARNING, result.stderr)
        self.assertEqual(self.git_calls(), "")

    def test_env_clean_verdict_skips_scan(self) -> None:
        result = self.scenario({"ORDAX_BOOT_CHECKOUT_DIRTY": "0"})
        self.assertNotIn(WARNING, result.stderr)
        self.assertEqual(self.git_calls(), "")

    def test_probe_dirty_verdict_is_consumed_without_asking_git(self) -> None:
        self.verdict.write_text(f"{FAKE_SHA} 1\n", encoding="utf-8")
        result = self.scenario({"ORDAX_BOOT_HEAD_SHA": FAKE_SHA})
        self.assertIn(WARNING, result.stderr)
        self.assertEqual(self.git_calls(), "")

    def test_probe_clean_verdict_is_consumed_without_asking_git(self) -> None:
        self.verdict.write_text(f"{FAKE_SHA} 0\n", encoding="utf-8")
        result = self.scenario(
            {"ORDAX_BOOT_HEAD_SHA": FAKE_SHA}, stub_status="dirty"
        )
        self.assertNotIn(WARNING, result.stderr)
        self.assertEqual(self.git_calls(), "")

    def test_foreign_verdict_is_ignored_and_scan_decides(self) -> None:
        self.verdict.write_text(f"{OTHER_SHA} 0\n", encoding="utf-8")
        result = self.scenario(
            {"ORDAX_BOOT_HEAD_SHA": FAKE_SHA}, stub_status="dirty"
        )
        self.assertIn(WARNING, result.stderr)
        self.assertIn("status --porcelain", self.git_calls())

    def test_manual_run_ignores_verdict_file_and_scans(self) -> None:
        self.verdict.write_text(f"{FAKE_SHA} 1\n", encoding="utf-8")
        result = self.scenario({}, stub_status="clean")
        self.assertNotIn(WARNING, result.stderr)
        self.assertIn("status --porcelain", self.git_calls())

    def test_missing_verdict_falls_back_to_scan(self) -> None:
        result = self.scenario(
            {"ORDAX_BOOT_HEAD_SHA": FAKE_SHA}, stub_status="dirty"
        )
        self.assertIn(WARNING, result.stderr)
        self.assertIn("status --porcelain", self.git_calls())


class HandoffMarkerSplashGateTest(unittest.TestCase):
    GATE = (
        'if test "${SPLASH_MODE:-0}" != 1 && test -c /dev/tty0 '
        "&& test -w /dev/tty0; then"
    )
    MARKERS = (
        "ORDAX_SURFACE_RUNTIME_HANDOFF=VERIFIED",
        "ORDAX_OWNER_DEV_HANDOFF=READY",
    )

    def setUp(self) -> None:
        self.text = INIT.read_text(encoding="utf-8")
        self.lines = self.text.splitlines()

    def gated_block(self, marker: str) -> str:
        printf_idx = next(
            i
            for i, line in enumerate(self.lines)
            if f'"{marker}"' in line and ">/dev/tty0" in line
        )
        self.assertEqual(self.lines[printf_idx - 1].strip(), self.GATE)
        self.assertEqual(self.lines[printf_idx + 1].strip(), "fi")
        return "\n".join(
            [
                self.lines[printf_idx - 1].strip(),
                self.lines[printf_idx].strip(),
                self.lines[printf_idx + 1].strip(),
            ]
        )

    def test_both_tty0_mirrors_sit_behind_the_say_gate(self) -> None:
        # say() itself is the third user of the same condition.
        self.assertEqual(self.text.count(self.GATE), 3)
        for marker in self.MARKERS:
            self.gated_block(marker)
            # stdout and serial consumers keep their markers.
            self.assertIn(f'echo "{marker}"', self.text)
            self.assertIn(
                f'printf \'%s\\n\' "{marker}" 2>/dev/null >/dev/ttyS0 || true',
                self.text,
            )

    def run_block_on_pty(self, marker: str, splash_mode: str) -> bytes:
        block = self.gated_block(marker)
        with tempfile.TemporaryDirectory() as tmp:
            master, slave = os.openpty()
            try:
                link = Path(tmp) / "tty0"
                os.symlink(os.ttyname(slave), link)
                script = block.replace("/dev/tty0", str(link))
                result = subprocess.run(
                    ["/bin/sh", "-c", f"SPLASH_MODE={splash_mode}\n{script}"],
                    capture_output=True,
                    timeout=30,
                )
                self.assertEqual(result.returncode, 0, result.stderr)
                # Drain the master with the slave still open (a
                # master read after the last slave closes raises
                # EIO on Linux); EIO here is just EOF.
                seen = b""
                quiet_polls = 0
                while quiet_polls < 3:
                    ready, _, _ = select.select([master], [], [], 0.2)
                    if not ready:
                        quiet_polls += 1
                        continue
                    try:
                        chunk = os.read(master, 4096)
                    except OSError:
                        break
                    if not chunk:
                        break
                    seen += chunk
                    quiet_polls = 0
                return seen
            finally:
                os.close(master)
                if slave >= 0:
                    os.close(slave)

    def test_splash_mode_writes_no_marker_to_the_display(self) -> None:
        for marker in self.MARKERS:
            seen = self.run_block_on_pty(marker, "1")
            self.assertNotIn(marker.encode(), seen)

    def test_verbose_mode_writes_the_marker_to_the_display(self) -> None:
        for marker in self.MARKERS:
            seen = self.run_block_on_pty(marker, "0")
            self.assertIn(marker.encode(), seen)


if __name__ == "__main__":
    unittest.main()
