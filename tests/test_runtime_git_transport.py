"""Remote git https transport lives in the shared-libs Surface runtime.

The static owner base cannot build libcurl, so supervisor and ordax-pull
run bounded git inside the runtime chroot when it is mounted, translating
host /workspace and /state paths to /ordax/... and falling back to the
host git otherwise.
"""
from pathlib import Path
import re
import shlex
import subprocess
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
GIT_SET = (
    "BR2_PACKAGE_GIT=y",
    "BR2_PACKAGE_LIBCURL=y",
    "BR2_PACKAGE_OPENSSL=y",
    "BR2_PACKAGE_LIBCURL_OPENSSL=y",
)


def extract(path: Path, names: tuple[str, ...]) -> str:
    text = path.read_text(encoding="utf-8")
    chunks = []
    for name in names:
        match = re.search(rf"^{name}\(\) \{{\n.*?^\}}\n", text, re.M | re.S)
        assert match, f"{name} not found in {path}"
        chunks.append(match.group(0))
    return "\n".join(chunks)


class RuntimeGitTransport(unittest.TestCase):
    def test_defconfig_carries_git_https_set_and_owner_base_does_not(self):
        defconfig = (ROOT / "bootstrap/surface-runtime/configs/ordax_surface_defconfig").read_text()
        builder = (ROOT / "bootstrap/surface-runtime/build.py").read_text()
        for marker in GIT_SET:
            self.assertIn(marker, defconfig.splitlines())
            self.assertIn(f'"{marker}"', builder)
        owner = (ROOT / "bootstrap/independent-base/configs/owner-development.fragment").read_text()
        self.assertNotIn("BR2_PACKAGE_GIT_CURL=y", owner.splitlines())
        self.assertNotIn("BR2_PACKAGE_LIBCURL=y", owner.splitlines())

    def _run_wrapper(self, source: Path, stub: str, call: str, runtime: Path, record: Path):
        fake_chroot = record.parent / "fake-chroot"
        fake_chroot.write_text(
            '#!/bin/sh\nprintf "%s\\n" "$@" > ' + shlex.quote(str(record)) + "\n",
            encoding="utf-8",
        )
        fake_chroot.chmod(0o755)
        script = "\n".join([
            "set -eu",
            "GIT_BIN=/usr/bin/git",
            "GIT_LOW_SPEED_TIME=15",
            "GIT_TIMEOUT_SECONDS=45",
            f"SURFACE_RUNTIME_ROOT={shlex.quote(str(runtime))}",
            f"CHROOT_BIN={shlex.quote(str(fake_chroot))}",
            stub,
            extract(source, ("runtime_git_available", "run_bounded_git")),
            call,
        ])
        subprocess.run(["/bin/sh", "-c", script], check=True, timeout=10)
        return record.read_text(encoding="utf-8").splitlines()

    def test_supervisor_translates_paths_into_chroot(self):
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            runtime = base / "rootfs"
            (runtime / "usr/bin").mkdir(parents=True)
            (runtime / "usr/bin/git").write_text("#!/bin/sh\n")
            (runtime / "usr/bin/git").chmod(0o755)
            (runtime / "ordax/workspace").mkdir(parents=True)
            record = base / "argv"
            stub = (
                "run_bounded_update_job() { shift 2; \"$@\"; }\n"
                "env() { shift 2; \"$@\"; }"
            )
            argv = self._run_wrapper(
                ROOT / "system/supervisor", stub,
                "run_bounded_git 20 -C /workspace/ordax ls-remote --heads origin refs/heads/main",
                runtime, record,
            )
            self.assertEqual(argv[0], "chroot")
            self.assertEqual(argv[1], str(runtime))
            self.assertIn("/usr/bin/git", argv)
            self.assertIn("safe.directory=/ordax/workspace/ordax", argv)
            self.assertIn("/ordax/workspace/ordax", argv)
            self.assertNotIn("/workspace/ordax", argv)
            self.assertIn("ls-remote", argv)

    def test_ordax_pull_translates_clone_destination(self):
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            runtime = base / "rootfs"
            (runtime / "usr/bin").mkdir(parents=True)
            (runtime / "usr/bin/git").write_text("#!/bin/sh\n")
            (runtime / "usr/bin/git").chmod(0o755)
            (runtime / "ordax/workspace").mkdir(parents=True)
            record = base / "argv"
            stub = (
                "timeout() { shift 3; \"$@\"; }\n"
                "env() { shift 2; \"$@\"; }"
            )
            argv = self._run_wrapper(
                ROOT / "bootstrap/dev-base/ordax-pull", stub,
                "run_bounded_git clone https://example.invalid/repo.git /workspace/.ordax-staging-x",
                runtime, record,
            )
            self.assertIn("/ordax/workspace/.ordax-staging-x", argv)
            self.assertIn("https://example.invalid/repo.git", argv)

    def test_fallback_to_host_git_without_runtime(self):
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            record = base / "argv"
            host_git = base / "host-git"
            host_git.write_text(
                '#!/bin/sh\nprintf "%s\\n" "$@" > ' + shlex.quote(str(record)) + "\n"
            )
            host_git.chmod(0o755)
            script = "\n".join([
                "set -eu",
                f"GIT_BIN={shlex.quote(str(host_git))}",
                "GIT_LOW_SPEED_TIME=15",
                f"SURFACE_RUNTIME_ROOT={shlex.quote(str(base / 'absent'))}",
                "CHROOT_BIN=/bin/busybox",
                "run_bounded_update_job() { shift 2; \"$@\"; }",
                extract(ROOT / "system/supervisor",
                        ("runtime_git_available", "run_bounded_git")),
                "run_bounded_git 20 -C /workspace/ordax rev-parse HEAD",
            ])
            subprocess.run(["/bin/sh", "-c", script], check=True, timeout=10)
            argv = record.read_text(encoding="utf-8").splitlines()
            self.assertIn("/workspace/ordax", argv)
            self.assertNotIn("chroot", argv)

    def test_transport_error_classified_not_unknown(self):
        with tempfile.TemporaryDirectory() as tmp:
            error = Path(tmp) / "err"
            error.write_text(
                "fatal: Unable to find remote helper for 'https'\n", encoding="utf-8")
            # classify_fetch_error names the real cause: with the shared
            # runtime git mounted it is a transport failure; without it,
            # the missing runtime is the cause (runtime-unavailable).
            runtime = Path(tmp) / "runtime"
            (runtime / "usr/bin").mkdir(parents=True)
            (runtime / "usr/bin/git").write_text("#!/bin/sh\n", encoding="utf-8")
            (runtime / "usr/bin/git").chmod(0o755)
            (runtime / "ordax/workspace").mkdir(parents=True)
            functions = extract(
                ROOT / "system/supervisor",
                ("runtime_git_available", "classify_fetch_error"),
            ).replace("/bin/busybox grep", "grep")
            for root, expected in (
                (runtime, "transport"),
                (Path(tmp) / "absent", "runtime-unavailable"),
            ):
                script = "\n".join([
                    "set -eu",
                    "unset ORDAX_GIT_BIN",
                    f"SURFACE_RUNTIME_ROOT={shlex.quote(str(root))}",
                    functions,
                    f"kind=$(classify_fetch_error {shlex.quote(str(error))} 128)",
                    f'[ "$kind" = {expected} ]',
                ])
                subprocess.run(["/bin/sh", "-c", script], check=True, timeout=10)


if __name__ == "__main__":
    unittest.main()
