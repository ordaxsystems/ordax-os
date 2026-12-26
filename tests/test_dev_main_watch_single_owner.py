#!/usr/bin/env python3
"""Contracts for the Dev console/main-watch to runtime supervisor ownership handoff."""

from __future__ import annotations

import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import time
import unittest

ROOT = Path(__file__).resolve().parents[1]
MAIN_WATCH = ROOT / "bootstrap/dev-base/ordax-main-watch"
DEV_HELPERS = ROOT / "system/services/base-update/dev-helpers.sh"
# A receipt the host's valid_first_run_state() accepts as completed:
# exact key set, canonical schema, known locale/time zone and a local
# account mode (the same fixture the Supervisor's discovery harness
# uses). Anything weaker must keep the watcher's gate closed.
VALID_FIRST_RUN_RECEIPT = (
    '{"accountMode":"local-only","completed":true,"locale":"pt-BR",'
    '"schema":"ordax.first-run-state/1","timeZone":"America/Sao_Paulo"}'
)


class DevMainWatchSingleOwnerTest(unittest.TestCase):
    def test_scripts_remain_valid_shell(self) -> None:
        for script in (MAIN_WATCH, DEV_HELPERS):
            subprocess.run(["/bin/sh", "-n", str(script)], check=True)

    def test_main_watch_defers_to_live_supervisor_before_pull(self) -> None:
        text = MAIN_WATCH.read_text(encoding="utf-8")
        self.assertIn("SUPERVISOR_HEARTBEAT_FILE=$RUN_DIR/supervisor-heartbeat", text)
        self.assertIn("CURRENT_FILE=$STATE_DIR/current-commit", text)
        self.assertIn("UPDATE_STATE=$RUN_DIR/state.json", text)
        self.assertNotIn("RUNTIME_SURFACE_SHA_FILE=", text)
        self.assertIn("active_supervisor_pid()", text)
        self.assertIn('case "$command_line" in', text)
        self.assertIn('*"/system/supervisor"*', text)
        self.assertIn("handoff_runtime_drift_if_needed()", text)
        self.assertIn('kill -TERM "$pid"', text)
        self.assertIn("PINNED_FILE=$STATE_DIR/pinned-commit", text)
        self.assertIn("BOOT_REJECTED_FILE=$STATE_DIR/boot-rejected-commit", text)
        self.assertIn('ORDAX_AUTOMATIC_ROLLBACK_RECOVERY=1 "$BIN_DIR/ordax-pull"', text)
        self.assertIn("manual rollback pin active; automatic main update blocked", text)
        self.assertIn("LOCK_PID_FILE=$LOCK_DIR/pid", text)
        self.assertIn("watch_lock_owner_alive()", text)
        self.assertIn("stale/invalid watch lock quarantined", text)
        self.assertIn("sleep_interval()", text)
        self.assertIn("terminate_watch()", text)
        loop = text.split("while :; do", 1)[1]
        self.assertLess(
            loop.index("active_supervisor_pid"),
            loop.index('"$BIN_DIR/ordax-pull"'),
        )
        self.assertIn("sincronizacao da main delegada ao owner canonico", loop)

    def test_helper_refresh_hands_running_watcher_to_new_binary(self) -> None:
        text = DEV_HELPERS.read_text(encoding="utf-8")
        self.assertIn("watcher_changed=1", text)
        self.assertIn("schedule_main_watch_refresh()", text)
        self.assertIn('*"/usr/local/bin/ordax-main-watch"*', text)
        self.assertIn('kill -TERM "\\$pid"', text)
        self.assertNotIn('rm -rf "$RUN_DIR/main-watch.lock"', text)
        self.assertIn("replacement watcher validates the recorded PID", text)
        self.assertIn('exec "$SETSID_BIN" /usr/local/bin/ordax-main-watch', text)
        self.assertLess(
            text.index("schedule_main_watch_refresh"),
            text.rindex("ORDAX_DEV_HELPERS_SHA"),
        )

    def _watch_fixture(self, root: Path) -> tuple[dict[str, str], Path, Path, Path, Path]:
        worktree = root / "worktree"
        state = root / "state"
        run_dir = root / "run"
        bin_dir = root / "bin"
        for directory in (worktree, state, run_dir, bin_dir):
            directory.mkdir(parents=True, exist_ok=True)

        # Fake Surface runtime for the first-run gate: the real host
        # validator module, copied from this checkout, behind a fake
        # chroot that prefixes an argv path with the runtime root when
        # the path exists there (the pattern of the Supervisor's
        # test_owner_supervisor_real_git_discovery harness). The
        # watcher's gate runs the module's --verify-first-run-receipt
        # mode through it.
        runtime_root = root / "runtime-rootfs"
        runtime_dir = runtime_root / "srv/ordax-system/surface/runtime"
        runtime_dir.mkdir(parents=True)
        for module in (ROOT / "system/surface/runtime").glob("*.py"):
            shutil.copyfile(module, runtime_dir / module.name)
        python_link = runtime_root / "usr/bin/python3"
        python_link.parent.mkdir(parents=True, exist_ok=True)
        python_link.symlink_to(sys.executable)
        fake_chroot = root / "fake-chroot"
        fake_chroot.write_text(
            "#!/bin/sh\n"
            # The watcher calls "$CHROOT_BIN" chroot <root> <cmd>
            # (BusyBox applet form); drop the applet name first.
            "if [ \"$1\" = chroot ]; then shift; fi\n"
            "root=$1\n"
            "shift\n"
            "count=$#\n"
            "index=0\n"
            "while [ \"$index\" -lt \"$count\" ]; do\n"
            "    arg=$1\n"
            "    shift\n"
            "    if [ -e \"$root$arg\" ]; then arg=$root$arg; fi\n"
            "    set -- \"$@\" \"$arg\"\n"
            "    index=$((index + 1))\n"
            "done\n"
            "exec \"$@\"\n",
            encoding="utf-8",
        )
        fake_chroot.chmod(0o755)

        subprocess.run(["git", "init", "--initial-branch=main", str(worktree)], check=True, capture_output=True)
        subprocess.run(["git", "-C", str(worktree), "config", "user.name", "OrdaX Test"], check=True)
        subprocess.run(["git", "-C", str(worktree), "config", "user.email", "ordax-test@example.invalid"], check=True)
        (worktree / "fixture.txt").write_text("known-good\n", encoding="utf-8")
        subprocess.run(["git", "-C", str(worktree), "add", "fixture.txt"], check=True)
        subprocess.run(["git", "-C", str(worktree), "commit", "-m", "known-good"], check=True, capture_output=True)

        marker = root / "pull-called"
        pull = bin_dir / "ordax-pull"
        pull.write_text(
            '#!/bin/sh\n: > "$ORDAX_TEST_PULL_MARKER"\nexit 99\n',
            encoding="utf-8",
        )
        pull.chmod(0o755)

        env = os.environ.copy()
        env.update(
            {
                "ORDAX_BIN_DIR": str(bin_dir),
                "ORDAX_STATE_DIR": str(state),
                "ORDAX_UPDATE_RUN_DIR": str(run_dir),
                "ORDAX_WORKTREE": str(worktree),
                "ORDAX_UPDATE_INTERVAL_SECONDS": "5",
                "ORDAX_TEST_PULL_MARKER": str(marker),
                "ORDAX_SURFACE_RUNTIME_ROOT": str(runtime_root),
                "ORDAX_CHROOT_BIN": str(fake_chroot),
            }
        )
        return env, state, run_dir, marker, runtime_root

    def _write_first_run_receipt(self, state: Path, runtime_root: Path, content: str) -> Path:
        # The gate only trusts a receipt visible through the runtime
        # root, at the path the chroot mapping produces (a non-/state
        # state dir passes through unchanged), so plant both copies.
        receipt = state / "native-state/first-run.json"
        receipt.parent.mkdir(parents=True, exist_ok=True)
        receipt.write_text(content + "\n", encoding="utf-8")
        planted = Path(str(runtime_root) + str(receipt))
        planted.parent.mkdir(parents=True, exist_ok=True)
        planted.write_text(content + "\n", encoding="utf-8")
        return receipt

    def _wait_for_log(self, log_file: Path, needle: str, process: subprocess.Popen[str]) -> None:
        deadline = time.monotonic() + 3.0
        while time.monotonic() < deadline:
            if log_file.exists() and needle in log_file.read_text(encoding="utf-8"):
                return
            if process.poll() is not None:
                break
            time.sleep(0.05)
        content = log_file.read_text(encoding="utf-8") if log_file.exists() else "<missing>"
        self.fail(f"watch log did not contain {needle!r}; content={content!r}")

    def test_manual_rollback_pin_blocks_background_pull(self) -> None:
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            env, state, run_dir, marker, runtime_root = self._watch_fixture(root)
            head = subprocess.run(
                ["git", "-C", env["ORDAX_WORKTREE"], "rev-parse", "HEAD"],
                check=True,
                capture_output=True,
                text=True,
            ).stdout.strip()
            (state / "pinned-commit").write_text(head + "\n", encoding="ascii")
            self._write_first_run_receipt(state, runtime_root, VALID_FIRST_RUN_RECEIPT)

            process = subprocess.Popen(
                ["/bin/sh", str(MAIN_WATCH)],
                env=env,
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
                text=True,
            )
            try:
                self._wait_for_log(
                    state / "main-watch.log",
                    "manual rollback pin active; automatic main update blocked until explicit ordax-pull",
                    process,
                )
                self.assertFalse(marker.exists())
            finally:
                process.terminate()
                process.wait(timeout=3)

            self.assertFalse((run_dir / "main-watch.lock").exists())

    def _assert_gate_stays_closed(
        self, env: dict[str, str], state: Path, marker: Path
    ) -> None:
        # With the pin armed, the pin-block log line is the first thing
        # the loop would emit past the first-run gate; while the gate is
        # closed the loop only sleeps, so the line must never appear.
        process = subprocess.Popen(
            ["/bin/sh", str(MAIN_WATCH)],
            env=env,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            text=True,
        )
        try:
            self._wait_for_log(state / "main-watch.log", "watch da main iniciado", process)
            deadline = time.monotonic() + 2.5
            while time.monotonic() < deadline:
                content = (state / "main-watch.log").read_text(encoding="utf-8")
                self.assertNotIn("manual rollback pin active", content)
                self.assertIsNone(process.poll(), "watcher exited behind a closed gate")
                time.sleep(0.05)
            self.assertFalse(marker.exists())
        finally:
            process.terminate()
            process.wait(timeout=3)

    def test_weak_first_run_receipt_never_releases_the_watch(self) -> None:
        # The old substring grep released the watch for exactly this
        # receipt; the host's strict validator rejects it (no schema,
        # no locale, no accountMode), so the gate must stay closed even
        # with a working runtime and validator.
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            env, state, run_dir, marker, runtime_root = self._watch_fixture(root)
            head = subprocess.run(
                ["git", "-C", env["ORDAX_WORKTREE"], "rev-parse", "HEAD"],
                check=True,
                capture_output=True,
                text=True,
            ).stdout.strip()
            (state / "pinned-commit").write_text(head + "\n", encoding="ascii")
            self._write_first_run_receipt(state, runtime_root, '{"completed":true}')
            self._assert_gate_stays_closed(env, state, marker)

    def test_unavailable_validator_never_releases_the_watch(self) -> None:
        # A canonical receipt still releases nothing when the runtime
        # (and therefore the host validator) is unavailable: fail-closed,
        # never a fallback to a pattern match.
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            env, state, run_dir, marker, runtime_root = self._watch_fixture(root)
            head = subprocess.run(
                ["git", "-C", env["ORDAX_WORKTREE"], "rev-parse", "HEAD"],
                check=True,
                capture_output=True,
                text=True,
            ).stdout.strip()
            (state / "pinned-commit").write_text(head + "\n", encoding="ascii")
            self._write_first_run_receipt(state, runtime_root, VALID_FIRST_RUN_RECEIPT)
            empty_runtime = root / "empty-runtime"
            empty_runtime.mkdir()
            env["ORDAX_SURFACE_RUNTIME_ROOT"] = str(empty_runtime)
            self._assert_gate_stays_closed(env, state, marker)

    def test_stale_watcher_lock_is_reclaimed_without_deleting_live_lock(self) -> None:
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            env, state, run_dir, _marker, _runtime_root = self._watch_fixture(root)
            lock_dir = run_dir / "main-watch.lock"
            lock_dir.mkdir()
            (lock_dir / "pid").write_text("99999999\n", encoding="ascii")

            process = subprocess.Popen(
                ["/bin/sh", str(MAIN_WATCH)],
                env=env,
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
                text=True,
            )
            try:
                self._wait_for_log(state / "main-watch.log", "stale/invalid watch lock quarantined", process)
            finally:
                process.terminate()
                process.wait(timeout=3)

            self.assertFalse(lock_dir.exists())

    def test_failing_pull_backs_off_and_manual_request_breaks_wait(self) -> None:
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            env, state, run_dir, _marker, runtime_root = self._watch_fixture(root)
            calls = root / "pull-calls"
            pull = Path(env["ORDAX_BIN_DIR"]) / "ordax-pull"
            pull.write_text(
                f'#!/bin/sh\necho x >> "{calls}"\nexit 1\n', encoding="utf-8"
            )
            pull.chmod(0o755)
            self._write_first_run_receipt(state, runtime_root, VALID_FIRST_RUN_RECEIPT)
            process = subprocess.Popen(
                ["/bin/sh", str(MAIN_WATCH)],
                env=env,
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
                text=True,
            )
            try:
                self._wait_for_log(
                    state / "main-watch.log", "checagem da main indisponivel", process
                )
                # Past the 5s interval but inside the 15s first backoff:
                # no second ls-remote hammering while failing.
                time.sleep(6)
                self.assertEqual(len(calls.read_text().splitlines()), 1)
                # Owner pressing "check now" breaks the backoff at once
                # and the request is consumed by this watcher.
                (run_dir / "manual-check-request").write_text(
                    "check-main\n", encoding="utf-8"
                )
                deadline = time.monotonic() + 3.0
                while time.monotonic() < deadline:
                    if len(calls.read_text().splitlines()) >= 2:
                        break
                    time.sleep(0.05)
                self.assertEqual(len(calls.read_text().splitlines()), 2)
                self.assertFalse((run_dir / "manual-check-request").exists())
            finally:
                process.terminate()
                process.wait(timeout=3)


if __name__ == "__main__":
    unittest.main()
