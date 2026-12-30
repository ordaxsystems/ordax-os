"""Old release slots leave the stick; a stand-in Base is replaced once the right one is out."""
import os, re, shutil, subprocess, tempfile, unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def function(path, name):
    return re.search(rf"^{name}\(\) \{{\n.*?^\}}\n", (ROOT / path).read_text(), re.M | re.S).group(0)


class ReleaseSlots(unittest.TestCase):
    def test_keeps_the_newest_five_and_every_named_slot(self):
        with tempfile.TemporaryDirectory() as temporary:
            state = Path(temporary) / "state"; releases = state / "releases"; versions = Path(temporary) / "versions"
            (state / "base-update").mkdir(parents=True); releases.mkdir(); versions.mkdir()
            shas = [f"{i:040x}" for i in range(1, 13)]
            for age, sha in enumerate(shas):  # shas[0] is the newest
                (releases / sha / "system").mkdir(parents=True)
                os.utime(releases / sha, (1_000_000 - age, 1_000_000 - age))
            (state / "previous-commit").write_text(shas[8] + "\n")
            (state / "dev-base-ready-sha").write_text(shas[9] + "\n" + shas[10] + "\n")
            (versions / shas[11]).mkdir()
            (releases / ".staging-x").mkdir(); (releases / "notes").mkdir()
            elsewhere = Path(temporary) / "elsewhere"; (elsewhere / "file").mkdir(parents=True)
            (releases / ("f" * 40)).symlink_to(elsewhere)
            script = 'bb() { "$@"; }\nlog() { :; }\n' + function("system/supervisor", "prune_release_slots") + "prune_release_slots\n"
            subprocess.run(["sh", "-eu", "-c", script], check=True, env={
                "PATH": os.environ["PATH"], "STATE_DIR": str(state), "RELEASES_DIR": str(releases),
                "VERSIONS_DIR": str(versions), "BOOT_REFRESH_FILE": str(state / "boot-refresh-required")})
            left = {entry.name for entry in releases.iterdir()}
            self.assertEqual(left, {*shas[:5], *shas[8:12], ".staging-x", "notes", "f" * 40})
            self.assertTrue((elsewhere / "file").is_dir())

    def test_runs_only_after_the_new_slot_is_in_place(self):
        body = function("system/supervisor", "stage_candidate_release")
        self.assertGreater(body.index("prune_release_slots"), body.index('bb mv "$stage_dir" "$release_slot"'))


class BaseRecheck(unittest.TestCase):
    def ask(self, relation, published, recent=False):
        with tempfile.TemporaryDirectory() as temporary:
            base = Path(temporary); calls = base / "calls"
            (base / "resolution").write_text('{\n  "relation": "%s"\n}\n' % relation)
            if recent:
                (base / "recheck").write_text("x\n")
            script = (
                'busybox() { if [ "$1" = chroot ]; then echo x >>"$CALLS"; '
                'echo "{\\"requested_source_commit\\": \\"$ASKED\\", \\"source_commit\\": \\"$PUBLISHED\\"}"; else "$@"; fi; }\n'
                'log() { :; }\nis_sha() { [ "${#1}" -eq 40 ]; }\nwrite_state_value() { echo "$2" >"$1"; }\n'
                + function("system/services/base-update/agent.sh", "dev_base_better_published").replace("/bin/busybox", "busybox")
                + 'dev_base_better_published "$ASKED" "$HAVE"\n')
            code = subprocess.run(["sh", "-c", script], env={
                "PATH": os.environ["PATH"], "CALLS": str(calls), "ASKED": "a" * 40, "HAVE": "b" * 40, "PUBLISHED": published,
                "DEV_BASE_RESOLUTION_FILE": str(base / "resolution"), "DEV_BASE_RECHECK_FILE": str(base / "recheck"),
                "RUNTIME_ROOT": "/none", "DEV_BASE_LOG": str(base / "log")}).returncode
            return code == 0, calls.exists()

    def test_only_a_stand_in_base_is_asked_again_and_only_a_new_one_replaces_it(self):
        self.assertEqual(self.ask("latest-published", "c" * 40), (True, True))
        self.assertEqual(self.ask("latest-published", "b" * 40), (False, True))
        self.assertEqual(self.ask("latest-published", "c" * 40, recent=True), (False, False))
        for settled in ("exact", "compatible-ancestor", "newer-published"):
            self.assertEqual(self.ask(settled, "c" * 40), (False, False))

    def test_the_receipt_is_withdrawn_when_the_supervisor_already_dropped_its_request(self):
        for better, kept in (("return 0", False), ("return 1", True)):
            with tempfile.TemporaryDirectory() as temporary:
                ready = Path(temporary) / "ready"
                ready.write_text("b" * 40 + "\n" + "a" * 40 + "\n")
                script = (
                    'busybox() { "$@"; }\nis_sha() { [ "${#1}" -eq 40 ]; }\n'
                    'read_state_value() { [ ! -s "$1" ] || head -n 1 "$1"; }\n'
                    'dev_base_better_published() { [ "$1$2" = "$WANT" ] || exit 9; ' + better + '; }\n'
                    + function("system/services/base-update/agent.sh", "prepare_dev_base_candidate").replace("/bin/busybox", "busybox")
                    + "prepare_dev_base_candidate\n")
                subprocess.run(["sh", "-c", script], check=True, env={
                    "PATH": os.environ["PATH"], "WANT": "a" * 40 + "b" * 40,
                    "DEV_BASE_REQUEST_FILE": str(Path(temporary) / "request"), "DEV_BASE_READY_FILE": str(ready)})
                self.assertEqual(ready.exists(), kept)


if __name__ == "__main__":
    unittest.main()
