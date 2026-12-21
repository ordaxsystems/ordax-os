"""Five named update/boot defects, each with a behavioral regression.

1. Manual check during poll backoff (heartbeat starvation).
2. Rollback preserves untracked work in place.
3. Truncated pull journal (no-newline record, witness preservation).
4. Pull lock with a reused pid / owner mid-publish.
5. Recovery entered at runtime stays verbose despite a quiet splash boot.
"""
import os
from pathlib import Path
import shlex
import subprocess
import tempfile
import threading
import time
import unittest

ROOT = Path(__file__).resolve().parents[1]
SUPERVISOR = ROOT / "system" / "supervisor"
PULL = ROOT / "bootstrap" / "dev-base" / "ordax-pull"
RUN = ROOT / "bootstrap" / "dev-base" / "ordax-run"
INIT = ROOT / "bootstrap" / "initramfs" / "root" / "init"
RECOVERY = ROOT / "bootstrap" / "recovery" / "entrypoint"


def extract(text, name):
    return name + "() {" + text.split(name + "() {", 1)[1].split("\n}\n", 1)[0] + "\n}\n"


def run_sh(script, env=None):
    return subprocess.run(["sh", "-ec", script], capture_output=True, text=True,
                          env={**os.environ, **(env or {})})


class ManualCheckBackoffTests(unittest.TestCase):
    def wait(self, interval, action, request_exists):
        text = SUPERVISOR.read_text(encoding="utf-8")
        fn = extract(text, "wait_poll_interval").replace("bb sleep 1", ":")
        with tempfile.TemporaryDirectory() as tmp:
            request = Path(tmp) / "manual-check-request"
            if request_exists:
                request.write_text("check-main\n")
            script = (
                "beats=0\n"
                "supervisor_heartbeat() { beats=$((beats + 1)); }\n"
                f"MANUAL_CHECK_ACTION={shlex.quote(action)}\n"
                f"MANUAL_CHECK_REQUEST={shlex.quote(str(request))}\n"
                + fn
                + f"wait_poll_interval {interval}\n"
                + 'printf "waited=%s beats=%s\\n" "$poll_waited" "$beats"\n'
            )
            result = run_sh(script)
            self.assertEqual(result.returncode, 0, result.stderr)
            return result.stdout.strip()

    def test_manual_request_breaks_full_backoff_immediately(self):
        self.assertEqual(self.wait(300, "check-main", True), "waited=0 beats=0")

    def test_backoff_wait_keeps_guardian_heartbeat_fresh(self):
        # 300s backoff vs 60-120s guardian stale budget: beats every 15s.
        self.assertEqual(self.wait(300, "check-main", False), "waited=300 beats=20")
        self.assertEqual(self.wait(32, "", False), "waited=32 beats=2")

    def test_poll_loop_uses_sliced_wait(self):
        text = SUPERVISOR.read_text(encoding="utf-8")
        loop = text.split("record_owner_poll_boot_stage poll-loop-entered", 1)[1]
        self.assertIn('wait_poll_interval "$(remote_poll_interval_seconds)"', loop)
        self.assertNotIn('sleep "$poll_interval"', loop)


class RollbackUntrackedTests(unittest.TestCase):
    def setUp(self):
        self.text = PULL.read_text(encoding="utf-8")
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        self.repo = self.root / "repo"
        self.repo.mkdir()
        self.git("init", "-b", "main")
        self.git("config", "user.email", "fixture@example.invalid")
        self.git("config", "user.name", "Fixture")
        (self.repo / "a.txt").write_text("old a\n")
        (self.repo / "f.txt").write_text("old f\n")
        self.git("add", ".")
        self.git("commit", "-m", "old")
        self.old = self.git("rev-parse", "HEAD")
        (self.repo / "a.txt").write_text("new a\n")
        self.git("rm", "-q", "f.txt")
        self.git("commit", "-qam", "new")
        self.new = self.git("rev-parse", "HEAD")

    def tearDown(self):
        self.tmp.cleanup()

    def git(self, *args):
        return subprocess.run(["git", "-C", str(self.repo), *args], check=True,
                              capture_output=True, text=True).stdout.strip()

    def quarantine(self, target):
        fns = "".join(extract(self.text, n) for n in (
            "record_dirty_checkout", "quarantine_dirty_checkout", "checkout_is_clean"))
        script = ("run_bounded_git() { git \"$@\"; }\n"
                  f"WORKTREE={shlex.quote(str(self.repo))}\n"
                  f"DIRTY_CHECKOUT_DIR={shlex.quote(str(self.root / 'dirty'))}\n"
                  + fns + f"quarantine_dirty_checkout {target}\n")
        result = run_sh(script)
        self.assertEqual(result.returncode, 0, result.stderr)
        return result

    def test_rollback_keeps_non_colliding_untracked_in_place(self):
        (self.repo / "notes.txt").write_text("keep me\n")
        (self.repo / "f.txt").write_text("my untracked f\n")  # collides with old tree
        (self.repo / "a.txt").write_text("tracked edit\n")
        self.quarantine(self.old)
        self.assertEqual((self.repo / "notes.txt").read_text(), "keep me\n")
        self.assertFalse((self.repo / "f.txt").exists())
        copies = list((self.root / "dirty").glob("quarantine-*/untracked/f.txt"))
        self.assertEqual(len(copies), 1)
        self.assertEqual(copies[0].read_text(), "my untracked f\n")
        self.assertEqual((self.repo / "a.txt").read_text(), "new a\n")
        # The in-place rollback itself now succeeds with notes untouched.
        self.git("reset", "--keep", self.old)
        self.assertEqual((self.repo / "notes.txt").read_text(), "keep me\n")
        self.assertEqual((self.repo / "f.txt").read_text(), "old f\n")
        self.assertEqual(self.git("rev-parse", "HEAD"), self.old)

    def test_only_non_colliding_untracked_is_left_alone(self):
        (self.repo / "notes.txt").write_text("keep me\n")
        self.quarantine(self.old)
        self.assertEqual((self.repo / "notes.txt").read_text(), "keep me\n")
        self.assertEqual(list((self.root / "dirty").glob("quarantine-*")), [])


class TruncatedJournalTests(unittest.TestCase):
    def setUp(self):
        self.text = PULL.read_text(encoding="utf-8")
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        self.journal = self.root / "pull-transaction.tsv"

    def tearDown(self):
        self.tmp.cleanup()

    def read_journal(self, content):
        self.journal.write_text(content)
        fns = "".join(extract(self.text, n) for n in (
            "is_sha", "transaction_reason_valid", "transaction_record_valid",
            "read_pull_transaction"))
        script = (f"TRANSACTION_FILE={shlex.quote(str(self.journal))}\n" + fns
                  + 'if read_pull_transaction; then printf "ok %s %s %s\\n" '
                    '"$TX_PHASE" "$TX_EXPECTED" "$TX_REASON"; else echo invalid; fi\n')
        result = run_sh(script)
        self.assertEqual(result.returncode, 0, result.stderr)
        return result.stdout.strip()

    def test_complete_record_without_final_newline_is_accepted(self):
        expected, old = "a" * 40, "b" * 40
        self.assertEqual(
            self.read_journal(f"123|prepared|{expected}|{old}|update"),
            f"ok prepared {expected} update")
        self.assertEqual(
            self.read_journal(f"123|committed|{expected}|{old}|update\n"),
            f"ok committed {expected} update")

    def test_truncated_record_is_rejected(self):
        expected, old = "a" * 40, "b" * 40
        self.assertEqual(self.read_journal(f"123|prepared|{expected[:20]}"), "invalid")
        self.assertEqual(
            self.read_journal(f"123|prepared|{expected}|{old}|upd"), "invalid")
        self.assertEqual(self.read_journal(""), "invalid")
        self.assertEqual(self.read_journal("123|prep"), "invalid")

    def test_journal_write_is_sealed(self):
        write = extract(self.text, "write_pull_transaction")
        self.assertIn("atomic_seal_state", write)

    def _checkout(self, path, sha, origin):
        subprocess.run(["git", "clone", "-q", str(self.repo), str(path)],
                       check=True, capture_output=True)
        for args in (("config", "user.email", "fixture@example.invalid"),
                     ("config", "user.name", "Fixture"),
                     ("remote", "set-url", "origin", origin),
                     ("checkout", "-q", "-B", "main", sha)):
            subprocess.run(["git", "-C", str(path), *args], check=True,
                           capture_output=True)

    def test_invalid_journal_preserves_staging_witness(self):
        self.repo = self.root / "repo"
        self.repo.mkdir()
        def git(*args):
            return subprocess.run(["git", "-C", str(self.repo), *args], check=True,
                                  capture_output=True, text=True).stdout.strip()
        git("init", "-b", "main")
        git("config", "user.email", "fixture@example.invalid")
        git("config", "user.name", "Fixture")
        (self.repo / "system").mkdir()
        entry = self.repo / "system" / "entrypoint"
        entry.write_text("#!/bin/sh\n")
        entry.chmod(0o755)
        git("add", ".")
        git("commit", "-m", "old")
        old = git("rev-parse", "HEAD")
        (self.repo / "x.txt").write_text("new\n")
        git("add", ".")
        git("commit", "-m", "new")
        new = git("rev-parse", "HEAD")
        origin = "https://example.invalid/ordax-os.git"
        git("remote", "add", "origin", origin)

        for quarantined, preserved in ((1, True), (0, False)):
            staging = self.root / ".ordax-staging.4242"
            self._checkout(staging, old, origin)
            fns = "".join(extract(self.text, n) for n in (
                "is_sha", "checkout_metadata_valid", "checkout_is_clean",
                "cleanup_transaction_artifacts"))
            script = (
                f"WORKTREE={shlex.quote(str(self.repo))}\n"
                f"STAGING_PREFIX={shlex.quote(str(self.root / '.ordax-staging'))}\n"
                f"RETIRED_PREFIX={shlex.quote(str(self.root / '.ordax-retired'))}\n"
                f"INTERRUPTED_PREFIX={shlex.quote(str(self.root / '.ordax-interrupted'))}\n"
                f"REPO_URL={shlex.quote(origin)}\nBRANCH=main\n"
                f"PULL_JOURNAL_QUARANTINED={quarantined}\n" + fns
                + "cleanup_transaction_artifacts\n")
            result = run_sh(script)
            self.assertEqual(result.returncode, 0, result.stderr)
            witness = self.root / ".ordax-interrupted.4242"
            if preserved:
                self.assertFalse(staging.exists())
                self.assertTrue((witness / "system" / "entrypoint").exists())
                subprocess.run(["rm", "-rf", str(witness)], check=True)
            else:
                self.assertFalse(staging.exists())
                self.assertFalse(witness.exists())
            self.assertEqual(git("rev-parse", "HEAD"), new)


class LockReusedPidTests(unittest.TestCase):
    def setUp(self):
        self.text = PULL.read_text(encoding="utf-8")
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        self.run_dir = self.root / "run"
        self.run_dir.mkdir()
        (self.root / "uptime").write_text("1000.00 900.00\n")
        (self.root / "bootid").write_text("aaaaaaaa-bbbb-cccc-dddd-eeeeeeeeeeee\n")
        self.env = {
            "ORDAX_PROC_UPTIME": str(self.root / "uptime"),
            "ORDAX_BOOT_ID_FILE": str(self.root / "bootid"),
            "ORDAX_PULL_LOCK_INIT_GRACE_SECONDS": "0",
        }
        self.children = []

    def tearDown(self):
        for child in self.children:
            child.terminate()
            child.wait(timeout=5)
        self.tmp.cleanup()

    def prelude(self):
        fns = "".join(extract(self.text, n) for n in (
            "is_pid", "lock_monotonic", "lock_boot_id", "proc_starttime",
            "write_lock_owner", "lock_owner_alive", "acquire_pull_lock",
            "release_pull_lock"))
        return (f"RUN_DIR={shlex.quote(str(self.run_dir))}\n"
                f"PULL_LOCK_DIR={shlex.quote(str(self.run_dir / 'pull.lock'))}\n"
                f"PULL_LOCK_PID_FILE={shlex.quote(str(self.run_dir / 'pull.lock' / 'pid'))}\n"
                "LOCK_HELD=0\nLOCK_OWNER_RECORD=\n" + fns)

    def spawn(self, argv):
        child = subprocess.Popen(argv, stdout=subprocess.DEVNULL,
                                 stderr=subprocess.DEVNULL)
        self.children.append(child)
        return child

    def starttime(self, pid):
        stat = Path(f"/proc/{pid}/stat").read_text()
        return stat.rsplit(") ", 1)[1].split()[19]

    def write_record(self, pid, start):
        lock = self.run_dir / "pull.lock"
        lock.mkdir(exist_ok=True)
        (lock / "pid").write_text(
            f"{pid} {start} aaaaaaaa-bbbb-cccc-dddd-eeeeeeeeeeee 999999\n")

    def test_reused_pid_with_wrong_starttime_is_reclaimed(self):
        sleeper = self.spawn(["sleep", "30"])
        self.write_record(sleeper.pid, "1")  # dead owner's starttime, pid reused
        result = run_sh(self.prelude() + "acquire_pull_lock && echo acquired\n",
                        self.env)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("acquired", result.stdout)
        self.assertTrue(list(self.run_dir.glob("pull.lock.quarantine.*")))

    def test_live_owner_identity_is_refused(self):
        owner = self.spawn(["bash", "-c", "exec -a ordax-pull sleep 30"])
        time.sleep(0.2)
        self.write_record(owner.pid, self.starttime(owner.pid))
        result = run_sh(self.prelude() + "acquire_pull_lock && echo acquired\n",
                        self.env)
        self.assertNotEqual(result.returncode, 0)
        self.assertNotIn("acquired", result.stdout)
        self.assertIn(str(owner.pid),
                      (self.run_dir / "pull.lock" / "pid").read_text())

    def test_owner_mid_publish_is_not_stolen(self):
        owner = self.spawn(["bash", "-c", "exec -a ordax-pull sleep 30"])
        time.sleep(0.2)
        (self.run_dir / "pull.lock").mkdir()  # won mkdir, identity not yet out
        def publish():
            time.sleep(0.3)
            self.write_record(owner.pid, self.starttime(owner.pid))
        threading.Thread(target=publish).start()
        env = {**self.env, "ORDAX_PULL_LOCK_INIT_GRACE_SECONDS": "3"}
        result = run_sh(self.prelude() + "acquire_pull_lock && echo acquired\n", env)
        self.assertNotEqual(result.returncode, 0)
        self.assertNotIn("acquired", result.stdout)
        self.assertEqual(list(self.run_dir.glob("pull.lock.quarantine.*")), [])

    def test_release_never_deletes_another_owners_lock(self):
        script = (self.prelude() + "acquire_pull_lock\n"
                  "printf '999999 1 x 999999\\n' >\"$PULL_LOCK_PID_FILE\"\n"
                  "release_pull_lock\n"
                  "[ -d \"$PULL_LOCK_DIR\" ] && echo preserved\n")
        result = run_sh(script, self.env)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("preserved", result.stdout)




class LockOwnerIdentityStepTests(unittest.TestCase):
    """Package B (F3433): a failed identity publish names its step.

    write_lock_owner publishes the owner record in three steps --
    read our own starttime, printf the temporary record, mv it into
    place -- and acquire_pull_lock used to fuse all three failures
    into a single "update lock owner identity unavailable". Mirroring
    the supervisor heartbeat instrumentation (F2330), the failing step
    now names itself (starttime|printf|mv) so the next physical boot
    decides the sub-step from the console line alone. No condition,
    order or policy changes: only the emitted line and the step
    variable behind it.
    """

    def setUp(self):
        self.text = PULL.read_text(encoding="utf-8")
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        self.run_dir = self.root / "run"
        self.run_dir.mkdir()
        (self.root / "uptime").write_text("1000.00 900.00\n")
        (self.root / "bootid").write_text(
            "aaaaaaaa-bbbb-cccc-dddd-eeeeeeeeeeee\n")
        self.env = {
            "ORDAX_PROC_UPTIME": str(self.root / "uptime"),
            "ORDAX_BOOT_ID_FILE": str(self.root / "bootid"),
            "ORDAX_PULL_LOCK_INIT_GRACE_SECONDS": "0",
        }

    def tearDown(self):
        self.tmp.cleanup()

    def prelude(self):
        fns = "".join(extract(self.text, n) for n in (
            "is_pid", "lock_monotonic", "lock_boot_id", "proc_starttime",
            "write_lock_owner", "lock_owner_alive", "acquire_pull_lock",
            "release_pull_lock"))
        return (f"RUN_DIR={shlex.quote(str(self.run_dir))}\n"
                f"PULL_LOCK_DIR={shlex.quote(str(self.run_dir / 'pull.lock'))}\n"
                f"PULL_LOCK_PID_FILE={shlex.quote(str(self.run_dir / 'pull.lock' / 'pid'))}\n"
                "LOCK_HELD=0\nLOCK_OWNER_RECORD=\n" + fns)

    def probe_step(self, rig):
        result = run_sh(
            self.prelude() + rig
            + 'write_lock_owner || echo "failed step=$lock_owner_step"\n',
            self.env)
        self.assertEqual(result.returncode, 0, result.stderr)
        return result.stdout.strip()

    def test_starttime_step_is_named(self):
        # The /proc read of our own starttime fails: nothing published.
        step = self.probe_step("proc_starttime() { return 1; }\n")
        self.assertEqual(step, "failed step=starttime")

    def test_printf_step_is_named(self):
        # The lock directory does not exist, so the temporary record
        # cannot be created inside it.
        missing = shlex.quote(str(self.run_dir / "missing" / "pull.lock"))
        step = self.probe_step(
            f"PULL_LOCK_DIR={missing}\nPULL_LOCK_PID_FILE=$PULL_LOCK_DIR/pid\n")
        self.assertEqual(step, "failed step=printf")

    def test_mv_step_is_named(self):
        # The temporary record is written, but the pid file's parent
        # directory does not exist, so the rename cannot land.
        (self.run_dir / "pull.lock").mkdir()
        step = self.probe_step(
            "PULL_LOCK_PID_FILE=$PULL_LOCK_DIR/missing/pid\n")
        self.assertEqual(step, "failed step=mv")

    def test_acquire_message_names_the_step(self):
        result = run_sh(
            self.prelude() + "proc_starttime() { return 1; }\n"
            "acquire_pull_lock\n", self.env)
        self.assertNotEqual(result.returncode, 0)
        self.assertIn(
            "ordax-git: update lock owner identity unavailable"
            " at step starttime", result.stderr)
        # The failed winner still removes its own lock directory.
        self.assertFalse((self.run_dir / "pull.lock").exists())

    def test_source_contract_names_steps_in_order(self):
        body = extract(self.text, "write_lock_owner")
        for token in ("lock_owner_step=starttime",
                      "lock_owner_step=printf",
                      "lock_owner_step=mv"):
            self.assertIn(token, body)
        self.assertLess(body.index("lock_owner_step=starttime"),
                        body.index("lock_start=$(proc_starttime $$)"))
        self.assertLess(body.index("lock_owner_step=printf"),
                        body.index("printf '%s %s %s %s"))
        self.assertLess(body.index("printf '%s %s %s %s"),
                        body.index("lock_owner_step=mv"))
        self.assertLess(body.index("lock_owner_step=mv"),
                        body.index('mv -f "$lock_owner_tmp"'))
        named = ('echo "ordax-git: update lock owner identity'
                 ' unavailable at step $lock_owner_step" >&2')
        self.assertEqual(self.text.count(named), 2)
        self.assertNotIn('update lock owner identity unavailable"', self.text)
class SplashRecoveryVerboseTests(unittest.TestCase):
    def run_ordax_run(self, cmdline, extra_env=None):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        root = Path(tmp.name)
        worktree = root / "worktree"
        (worktree / "system").mkdir(parents=True)
        entrypoint = worktree / "system/entrypoint"
        entrypoint.write_text("#!/bin/sh\necho runtime-up\n")
        entrypoint.chmod(0o755)
        fake_git = root / "git"
        fake_git.write_text(
            "#!/bin/sh\ncase \"$*\" in\n"
            "  *rev-parse*) echo 0123456789abcdef0123456789abcdef01234567 ;;\n"
            "  *status*) ;;\nesac\n")
        fake_git.chmod(0o755)
        cmdline_file = root / "cmdline"
        cmdline_file.write_text(cmdline + "\n")
        splash_tty = root / "tty0"
        splash_tty.write_text("")
        env = dict(os.environ)
        env.update(ORDAX_WORKTREE=str(worktree), ORDAX_GIT_BIN=str(fake_git),
                   ORDAX_STATE_DIR=str(root / "state"),
                   ORDAX_UPDATE_RUN_DIR=str(root / "run"),
                   ORDAX_CMDLINE_FILE=str(cmdline_file),
                   ORDAX_SPLASH_TTY=str(splash_tty), **(extra_env or {}))
        result = subprocess.run(["/bin/sh", str(RUN)], env=env,
                                capture_output=True, text=True, timeout=60)
        return result, splash_tty.read_text(errors="replace")

    def test_runtime_recovery_verbose_despite_quiet(self):
        result, splash = self.run_ordax_run(
            "console=tty0 quiet loglevel=3", {"ORDAX_BOOT_VERBOSE": "1"})
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(splash, "")
        self.assertIn("starting Owner/Development runtime", result.stdout)

    def test_cmdline_recovery_with_quiet_stays_verbose(self):
        result, splash = self.run_ordax_run(
            "console=tty0 quiet loglevel=3 ordax.mode=recovery")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(splash, "")
        self.assertIn("starting Owner/Development runtime", result.stdout)

    def test_recovery_owners_export_verbose_contract(self):
        init = INIT.read_text(encoding="utf-8")
        for fn in ("rescue", "enter_recovery"):
            body = extract(init, fn)
            self.assertIn("SPLASH_MODE=0", body, fn)
            self.assertIn("ORDAX_BOOT_VERBOSE=1", body, fn)
        self.assertIn("ORDAX_BOOT_VERBOSE=1", RECOVERY.read_text(encoding="utf-8"))


if __name__ == "__main__":
    unittest.main()
