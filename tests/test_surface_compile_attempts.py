"""A cold Surface must converge across jobs, and a kernel change must not need one."""
import importlib.util
import os
import re
import shutil
import stat
import subprocess
import tempfile
import unittest
from pathlib import Path

try:
    import yaml
except ImportError:  # the contract jobs run on a bare interpreter
    yaml = None

ROOT = Path(__file__).resolve().parents[1]
WORKFLOWS = ROOT / ".github/workflows"
ATTEMPT = (WORKFLOWS / "surface-compile-attempt.yml").read_text(encoding="utf-8")
DEV_BASE = (WORKFLOWS / "dev-base-channel.yml").read_text(encoding="utf-8")
PRODUCER = (WORKFLOWS / "independent-surface-runtime.yml").read_text(encoding="utf-8")
SPEC = importlib.util.spec_from_file_location(
    "surface_component_cache", ROOT / "tools/ci/independent_surface_component_cache.py")
cache = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(cache)


def step(text, name):
    return text.split(f"      - name: {name}\n", 1)[1].split("\n      - name:", 1)[0]


def job(text, name):
    body = text.split(f"\n  {name}:\n", 1)[1]
    return re.split(r"\n  [a-z][a-z0-9-]*:\n", body, maxsplit=1)[0]


class SurfaceFingerprintInputsTests(unittest.TestCase):
    def fingerprint_after(self, relative, change):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            for owner in ("bootstrap/surface-runtime", "bootstrap/kernel"):
                shutil.copytree(ROOT / owner, root / owner)
            (root / "bootstrap/independent-base").mkdir()
            shutil.copy(ROOT / cache.BUILDROOT_CONTRACT, root / cache.BUILDROOT_CONTRACT)
            before = cache.fingerprint(root, build_environment="Linux/X64/ubuntu24")
            path = root / relative
            path.write_text(change(path.read_text(encoding="utf-8")), encoding="utf-8")
            return before, cache.fingerprint(root, build_environment="Linux/X64/ubuntu24")

    def test_kernel_configuration_is_not_a_surface_input(self):
        before, after = self.fingerprint_after(
            "bootstrap/kernel/config/ordax.fragment", lambda text: text + "\nCONFIG_NTFS3_FS=m\n")
        self.assertEqual(before, after)

    def test_kernel_version_is_a_surface_input(self):
        version = cache.semantic_build_sources(ROOT)["kernel_headers_version"]
        before, after = self.fingerprint_after(
            "bootstrap/kernel/source.json", lambda text: text.replace(f'"{version}"', '"6.6.999"'))
        self.assertNotEqual(before, after)


class SurfaceAttemptTests(unittest.TestCase):
    def test_every_producer_compiles_at_the_same_absolute_path(self):
        path = ("ORDAX_SURFACE_TRANSIENT_WORK_DIR: "
                "${{ runner.temp }}/ordax-independent-surface-build")
        for text in (ATTEMPT, PRODUCER):
            self.assertEqual(text.count("bootstrap/surface-runtime/build.py build"), 1)
            self.assertIn(path, text)
        self.assertNotIn("bootstrap/surface-runtime/build.py build", DEV_BASE)

    def test_unfinished_builds_save_progress_and_finished_ones_save_once(self):
        for text, name, done in (
            (ATTEMPT, "Save Surface compiler cache",
             "steps.surface-build.outputs.state == 'complete'"),
            (PRODUCER, "Save exact Surface compiler cache",
             "steps.surface-build.outcome == 'success'"),
        ):
            save = step(text, name)
            self.assertIn("always()", save)
            self.assertIn("steps.surface-build.outcome != 'skipped'", save)
            self.assertIn(f"!({done} &&", save)
            self.assertIn("cache-matched-key, '-complete')", save)
            self.assertIn(f"{done} && '-complete' || ''", save)
            # The defconfig is materialized by then; the key must not move.
            self.assertNotIn("hashFiles(", save)

    def test_chain_stops_on_success_or_real_failure_and_base_follows(self):
        for text in (DEV_BASE, PRODUCER):
            self.assertIn("if: needs.surface-1.outputs.ready == 'false'", job(text, "surface-2"))
        third = job(DEV_BASE, "surface-3")
        self.assertIn("if: needs.surface-2.outputs.ready == 'false'", third)
        self.assertIn("last: true", third)
        publish = job(DEV_BASE, "publish")
        self.assertIn("needs: [verify, surface-1, surface-2, surface-3]", publish)
        # Skipped attempts would otherwise skip every job after them.
        self.assertIn("!cancelled() && needs.verify.result == 'success'", publish)
        self.assertIn("!cancelled()", job(DEV_BASE, "owner-usb-dev-image"))
        self.assertIn("Require the verified Surface prepared by the attempts", publish)

    def test_restored_bytes_are_exact_and_fresh_ones_bound_to_the_commit(self):
        lookup = step(ATTEMPT, "Look up verified Independent Surface EROFS component")
        self.assertNotIn("restore-keys", lookup)
        record = step(ATTEMPT, "Record and verify fresh Surface against this exact commit")
        self.assertIn("--cache-hit false", record)
        self.assertLess(ATTEMPT.index("Record and verify fresh Surface"),
                        ATTEMPT.index("Save verified Independent Surface EROFS component"))

    @unittest.skipUnless(yaml and os.name == "posix", "requires PyYAML and a POSIX shell")
    def test_only_the_time_budget_is_resumable(self):
        steps = yaml.safe_load(ATTEMPT)["jobs"]["compile"]["steps"]
        script = next(s["run"] for s in steps if s.get("id") == "surface-build")
        timeout = "ERROR: timeout --signal=TERM --kill-after=60s 330m make -j4 failed (124):"
        for message, code, expected_rc, state in (
            ("", 0, 0, "state=complete"),
            (timeout, 1, 0, "state=incomplete"),
            (timeout.replace("124", "2"), 1, 1, ""),
        ):
            with self.subTest(message=message), tempfile.TemporaryDirectory() as temp:
                root = Path(temp)
                fake = root / "bin"
                fake.mkdir()
                for name, body in (
                    ("ccache", "exit 0"), ("git", "exit 0"),
                    ("python3", f'case "$*" in *"build.py build"*) echo "{message}" >&2; exit {code};; esac'),
                ):
                    (fake / name).write_text(f"#!/bin/sh\n{body}\n", encoding="utf-8")
                    (fake / name).chmod(stat.S_IRWXU)
                output = root / "output"
                output.touch()
                done = subprocess.run(
                    ["bash", "-c", script], capture_output=True, text=True, timeout=30,
                    env={**os.environ, "PATH": f"{fake}:{os.environ['PATH']}",
                         "RUNNER_TEMP": str(root), "GITHUB_OUTPUT": str(output),
                         "ORDAX_SYMBOL_SIDECAR": "false"})
                self.assertEqual(done.returncode, expected_rc, done.stderr)
                self.assertEqual(output.read_text(encoding="utf-8").strip(), state)


if __name__ == "__main__":
    unittest.main()
