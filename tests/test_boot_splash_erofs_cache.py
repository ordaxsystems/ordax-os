import os
import subprocess
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
INIT = (ROOT / "bootstrap/initramfs/root/init").read_text(encoding="utf-8")
RUN = ROOT / "bootstrap/dev-base/ordax-run"
RUN_SOURCE = RUN.read_text(encoding="utf-8")
SURFACE = (ROOT / "system/surface/bin/ordax-surface").read_text(encoding="utf-8")


class SplashSourceTests(unittest.TestCase):
    def test_init_splash_only_on_quiet_non_recovery(self):
        self.assertIn("SPLASH_MODE=0", INIT)
        recovery_gate = INIT.index('case "$RECOVERY_MODE" in\n    0)')
        quiet_gate = INIT.index('*" quiet "*) SPLASH_MODE=1 ;;')
        self.assertLess(recovery_gate, quiet_gate)
        # Splash writes only the display, never the serial proof channel.
        splash_body = INIT[INIT.index("splash() {"):INIT.index("rescue() {")]
        self.assertIn("/dev/tty0", splash_body)
        self.assertNotIn("ttyS0", splash_body)
        self.assertIn("OrdaX", splash_body)

    def test_init_splash_stages_are_pt_br(self):
        for stage in (
            "Procurando o sistema no pendrive...",
            "Preparando o sistema...",
            "Verificando o ambiente gráfico...",
            "Abrindo a área de trabalho...",
        ):
            self.assertIn(f'splash "{stage}"', INIT)

    def test_recovery_and_markers_stay_verbose(self):
        self.assertIn('say "ordax-initramfs: $reason; opening read-only recovery"', INIT)
        self.assertIn('echo "ORDAX_OWNER_DEV_HANDOFF=READY"', INIT)
        self.assertIn('echo "ORDAX_SURFACE_RUNTIME_HANDOFF=VERIFIED"', INIT)


class ErofsVerifyCacheSourceTests(unittest.TestCase):
    def test_cache_hit_requires_pin_sha_and_size_mtime(self):
        self.assertIn(".erofs-verify-cache", INIT)
        self.assertIn('test "$pin_sha" = "$cache_sha"', INIT)
        self.assertIn('test "$image_size" = "$cache_size"', INIT)
        self.assertIn('test "$image_mtime" = "$cache_mtime"', INIT)
        # No-stat fallback: mtime order only, doubt is a miss.
        self.assertIn('test ! "$SURFACE_RUNTIME_IMAGE" -nt "$SURFACE_RUNTIME_CACHE"', INIT)

    def test_miss_runs_full_hash_before_mount(self):
        self.assertIn('/bin/busybox sha256sum -c "$SURFACE_RUNTIME_PIN"', INIT)
        verify_pos = INIT.index("cache_hit=0")
        mount_pos = INIT.index("/sbin/ordax-portable-mount mount-surface-runtime")
        self.assertLess(verify_pos, mount_pos)

    def test_cache_written_after_verification(self):
        self.assertIn("printf 'sha256=%s\\nsize=%s\\nmtime=%s\\n'", INIT)
        self.assertIn('mv "$SURFACE_RUNTIME_CACHE.tmp" "$SURFACE_RUNTIME_CACHE"', INIT)

    def test_surface_refreshes_cache_with_stat(self):
        self.assertIn("refresh_erofs_verify_cache()", SURFACE)
        self.assertIn("/bin/busybox stat -c '%s %Y'", SURFACE)
        self.assertIn(".erofs-verify-cache", SURFACE)
        ensure = SURFACE[SURFACE.index("ensure_runtime() {"):]
        self.assertIn("refresh_erofs_verify_cache", ensure[:600])


class OrdaxRunSplashBehaviorTests(unittest.TestCase):
    def _run(self, cmdline: str):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        root = Path(tmp.name)
        worktree = root / "worktree"
        (worktree / "system").mkdir(parents=True)
        entrypoint = worktree / "system/entrypoint"
        entrypoint.write_text("#!/bin/sh\necho runtime-up\n", encoding="utf-8")
        entrypoint.chmod(0o755)
        fake_git = root / "git"
        fake_git.write_text(
            "#!/bin/sh\n"
            "case \"$*\" in\n"
            "  *rev-parse*) echo 0123456789abcdef0123456789abcdef01234567 ;;\n"
            "  *status*) ;;\n"
            "esac\n",
            encoding="utf-8",
        )
        fake_git.chmod(0o755)
        cmdline_file = root / "cmdline"
        cmdline_file.write_text(cmdline + "\n", encoding="utf-8")
        splash_tty = root / "tty0"
        splash_tty.write_text("", encoding="utf-8")
        env = dict(os.environ)
        env.update(
            ORDAX_WORKTREE=str(worktree),
            ORDAX_GIT_BIN=str(fake_git),
            ORDAX_STATE_DIR=str(root / "state"),
            ORDAX_UPDATE_RUN_DIR=str(root / "run"),
            ORDAX_CMDLINE_FILE=str(cmdline_file),
            ORDAX_SPLASH_TTY=str(splash_tty),
        )
        result = subprocess.run(
            ["/bin/sh", str(RUN)], env=env, capture_output=True, text=True, timeout=60
        )
        return result, splash_tty.read_text(encoding="utf-8", errors="replace")

    def test_quiet_boot_shows_splash_without_log_lines(self):
        result, splash = self._run("console=ttyS0,115200n8 console=tty0 quiet loglevel=3")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("OrdaX", splash)
        self.assertIn("Abrindo a área de trabalho...", splash)
        self.assertNotIn("starting Owner/Development runtime", result.stdout)
        self.assertNotIn("live status follows", result.stdout)
        self.assertIn("runtime-up", result.stdout)

    def test_recovery_boot_stays_verbose_without_splash(self):
        result, splash = self._run("console=tty0 loglevel=7 ordax.mode=recovery")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(splash, "")
        self.assertIn("starting Owner/Development runtime", result.stdout)


if __name__ == "__main__":
    unittest.main()
