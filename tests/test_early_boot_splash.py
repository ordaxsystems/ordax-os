"""Pre-Surface source tests: no video decoder, no boot-blocking graphics dependency.

Rewritten for the current owners (F19 inventory of PR #1590): the Alpine
Base staging is gone, staging now lives in the Buildroot Independent
Base (bootstrap/independent-base), and the kernel ships audio as modules
(CONFIG_SND=m) by a later deliberate decision -- this test pins the
current reality, it does not resurrect the PR's =y fragment or the
deleted alpine_core.py.
"""
from __future__ import annotations

import json
import hashlib
import wave
from pathlib import Path
import shutil
import subprocess
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
SRC = ROOT / "bootstrap/boot-splash"
FRAME_BYTES = 1280 * 720 * 2

class EarlyBootSplashTests(unittest.TestCase):
    def test_uploaded_media_integrity_and_original_audio_pcm(self):
        """Check Git objects are real binary media, not wrong files or LFS pointers."""
        lock = json.loads((SRC / "asset-lock.json").read_text(encoding="utf-8"))
        expected = {"video": ("frames.rgb565.zst", bytes.fromhex("28b52ffd")),
                    "audio": ("boot-audio.wav", b"RIFF")}
        for kind, (name, magic) in expected.items():
            asset = SRC / "media" / name
            self.assertTrue(asset.is_file(), str(asset))
            self.assertFalse(asset.is_symlink(), str(asset))
            dig = hashlib.sha256()
            with asset.open("rb") as stream:
                self.assertEqual(stream.read(4), magic)
                stream.seek(0)
                for block in iter(lambda: stream.read(1024 * 1024), b""):
                    dig.update(block)
            self.assertEqual(dig.hexdigest(), lock[kind]["sha256"])
        with wave.open(str(SRC / "media/boot-audio.wav"), "rb") as wav:
            self.assertEqual(wav.getframerate(), 48000)
            self.assertEqual(wav.getnchannels(), 2)
            self.assertEqual(wav.getsampwidth(), 2)
            self.assertGreater(wav.getnframes(), 48000)

    def test_media_compiler_preserves_original_sound_and_exact_hashes(self):
        text = (SRC / "prepare.py").read_text(encoding="utf-8")
        self.assertIn("bcab385c001833529cd40b9bb8685e5eb33b7fec12b308d4a3a047965f500769", text)
        self.assertIn("'-acodec','pcm_s16le'", text)
        self.assertIn("'-ar','48000'", text)
        self.assertIn("'-ac','2'", text)
        self.assertIn("FRAMES = 1280, 720, 24, 212", text)
        self.assertIn("source SHA-256 mismatch", text)
        self.assertIn("compiled asset mismatch", text)
        self.assertIn("'boot_blocking':False", text)
        self.assertIn("'repeat':False", text)

    def test_lifecycle_requires_real_framebuffer_and_audio_device(self):
        start = (SRC / "ordax-boot-splash").read_text(encoding="utf-8")
        stop = (SRC / "ordax-boot-splash-stop").read_text(encoding="utf-8")
        self.assertIn("[ -c /dev/fb0 ]", start)
        self.assertIn("command -v zstd", start)
        self.assertIn("command -v aplay", start)
        self.assertIn("[ -d /dev/snd ]", start)
        self.assertIn("trap cleanup EXIT", start)
        self.assertIn('AUDIO_PID=$!', start)
        self.assertIn("mkfifo -m 600", start)
        self.assertIn('/bin/busybox timeout -k 1 1', stop)
        self.assertIn('printf stop >"$1"', stop)
        self.assertNotIn("ffplay", start + stop)
        self.assertNotIn("webkit", start.lower() + stop.lower())

    def test_boot_log_markers_distinguish_skip_run_and_renderer_failure(self):
        # Regression #1587: the launcher used to exit 0 in silence when a
        # prerequisite was missing and swallowed the renderer status
        # with `|| true`, so /run/ordax-boot-splash.log could not tell
        # "skipped" from "never launched" in the physical-proof receipt.
        start = (SRC / "ordax-boot-splash").read_text(encoding="utf-8")
        skipped = "ORDAX_BOOT_SPLASH=skipped_missing_prerequisite"
        started = "ORDAX_BOOT_SPLASH=started"
        finished = "ORDAX_BOOT_SPLASH=finished renderer_rc=%s"
        for marker in (skipped, started, finished):
            self.assertEqual(start.count(marker), 1, marker)
        # Each control-root fallback (mkdir, stale symlink, mkfifo)
        # records its own skip instead of exiting in silence.
        self.assertEqual(
            start.count("ORDAX_BOOT_SPLASH=skipped_control_root"), 3)
        # Skip is recorded only after every prerequisite was checked,
        # and before any control FIFO / audio / renderer work starts.
        for prereq in ('[ -x "$PLAYER" ]', '[ -r "$FRAMES" ]',
                       "[ -c /dev/fb0 ]", "command -v zstd"):
            self.assertLess(start.index(prereq), start.index(skipped))
        self.assertLess(start.index(skipped), start.index("mkfifo -m 600"))
        self.assertLess(start.index(skipped), start.index(started))
        # Started precedes the pipeline; finished follows it and prints
        # the captured renderer status, never a masked `|| true`.
        pipeline = [line for line in start.splitlines()
                    if "--control-fifo" in line]
        self.assertEqual(len(pipeline), 1)
        self.assertTrue(pipeline[0].endswith("|| status=$?"), pipeline[0])
        self.assertNotIn("|| true", pipeline[0])
        self.assertLess(start.index(started), start.index(pipeline[0]))
        self.assertLess(start.index("status=0"), start.index(pipeline[0]))
        self.assertLess(start.index(pipeline[0]), start.index(finished))
        self.assertIn("printf '" + finished + "\\n' \"$status\"", start)
        # Markers go to stdout: dev-init redirects it to
        # /run/ordax-boot-splash.log (pinned in
        # test_base_surface_and_kernel_follow_current_owners).
        for line in start.splitlines():
            if "ORDAX_BOOT_SPLASH=" in line and "printf" in line:
                self.assertNotIn(">&2", line)
                self.assertNotIn(">>", line)
        # Fail-soft is unchanged: no wait/loop was added and the
        # launcher still ends in exit 0 whatever the renderer did.
        self.assertNotIn("sleep", start)
        self.assertNotIn("while ", start)
        self.assertTrue(start.rstrip().endswith("exit 0"))
        # The audio marker the receipt already relied on stays.
        self.assertIn("ORDAX_BOOT_AUDIO=started_or_device_pending", start)
        self.assertIn(
            "ORDAX_BOOT_AUDIO=unavailable_no_pcm_device_or_backend", start)

    def test_base_surface_and_kernel_follow_current_owners(self):
        kernel = (ROOT / "bootstrap/kernel/config/ordax.fragment").read_text(encoding="utf-8")
        stage = (ROOT / "bootstrap/independent-base/boot-splash-stage.sh").read_text(encoding="utf-8")
        post_build = (ROOT / "bootstrap/independent-base/post-build.sh").read_text(encoding="utf-8")
        init = (ROOT / "bootstrap/dev-base/ordax-dev-init").read_text(encoding="utf-8")
        native = (ROOT / "system/surface/bin/ordax-surface").read_text(encoding="utf-8")
        branding = json.loads((ROOT / "docs/contracts/branding.json").read_text(encoding="utf-8"))
        fragment = (ROOT / "bootstrap/independent-base/configs/owner-development.fragment").read_text(encoding="utf-8")
        lock = json.loads((SRC / "asset-lock.json").read_text(encoding="utf-8"))
        # Kernel audio is modular by a later owner decision (fail-soft
        # coldplug); the splash must not silently re-promote it to =y.
        self.assertIn("CONFIG_SND=m", kernel)
        self.assertIn("CONFIG_SND_HDA_INTEL=m", kernel)
        self.assertNotIn("CONFIG_SND_HDA_INTEL=y", kernel)
        self.assertIn("CONFIG_FB=y", kernel)
        # Staging lives in the Buildroot Independent Base, fail-closed,
        # and only for the owner-development profile.
        self.assertIn("developer boot media absent", stage)
        self.assertIn("asset-lock.json", stage)
        self.assertIn("sha256", stage)
        self.assertIn("-static -std=c11 -Os -Wall -Wextra -Werror", stage)
        self.assertIn("/usr/local/bin/ordax-fb-splash", stage)
        self.assertIn("BR2_PACKAGE_ZSTD", stage)
        self.assertIn("BR2_PACKAGE_ALSA_UTILS_APLAY", stage)
        self.assertIn("boot-splash-stage.sh", post_build)
        self.assertIn('test "$PROFILE" = "owner-development"', post_build)
        # Separate runtime owners: dev-init launches/stops, Surface stops.
        self.assertIn('/usr/local/bin/ordax-boot-splash >/run/ordax-boot-splash.log', init)
        self.assertIn('/usr/local/bin/ordax-boot-splash-stop || true', init)
        self.assertIn('/usr/local/bin/ordax-boot-splash-stop', native)
        self.assertFalse(branding['early_boot']['graphical_splash_implemented'])
        # The staging fails this profile's build unless the fragment
        # selects the launcher's runtime payload (zstd CLI + aplay).
        self.assertIn("BR2_PACKAGE_ZSTD=y", fragment)
        self.assertIn("BR2_PACKAGE_ALSA_UTILS=y", fragment)
        self.assertIn("BR2_PACKAGE_ALSA_UTILS_APLAY=y", fragment)
        # Branding records the cinematic strictly as a candidate pinned
        # to the same hashes as the asset lock; it is not implemented
        # until the owner's physical boot proof flips the flag above.
        candidate = branding['early_boot']['developer_cinematic_candidate']
        self.assertEqual(candidate['asset_lock'], "bootstrap/boot-splash/asset-lock.json")
        self.assertEqual(candidate['source_video_sha256'], lock['source_video']['sha256'])
        self.assertEqual(candidate['video_sha256'], lock['video']['sha256'])
        self.assertEqual(candidate['audio_sha256'], lock['audio']['sha256'])
        self.assertTrue(candidate['does_not_block_boot'])
        self.assertFalse(candidate['loops'])
        self.assertFalse(candidate['plays_again_in_surface'])
        self.assertEqual(candidate['physical_boot_proof'], "pending")

    def test_proof_flags_stay_pending_until_physical_receipt(self):
        # #1587 acceptance: graphical_splash_implemented / *_proof only
        # flip with the owner's physical-boot receipt, in the same
        # change set that updates this test.
        branding = json.loads(
            (ROOT / "docs/contracts/branding.json").read_text(encoding="utf-8"))
        lock = json.loads((SRC / "asset-lock.json").read_text(encoding="utf-8"))
        candidate = branding["early_boot"]["developer_cinematic_candidate"]
        self.assertFalse(branding["early_boot"]["graphical_splash_implemented"])
        self.assertEqual(candidate["status"], "candidate-not-hardware-proven")
        self.assertEqual(candidate["physical_boot_proof"], "pending")
        self.assertEqual(candidate["audio_hardware_proof"], "pending")
        policy = lock["policy"]
        self.assertEqual(policy["physical_boot_proof"], "pending")
        self.assertEqual(policy["audio_hardware_proof"], "pending")
        self.assertFalse(policy["waits_for_full_animation"])
        self.assertFalse(policy["loops"])
        self.assertFalse(policy["plays_again_in_surface"])
        self.assertFalse(policy["boot_success_requires_splash"])
        self.assertTrue(policy["console_recovery_always_available"])

    @unittest.skipUnless(shutil.which("cc"), "C compiler unavailable")
    def test_compiled_renderer_checks_raw_stream_and_refuses_fake_fb(self):
        with tempfile.TemporaryDirectory() as tmp:
            binary = str(Path(tmp) / "ordax-fb-splash")
            result = subprocess.run(["cc","-O2","-std=c11","-Wall","-Wextra","-Werror",
                                    str(SRC/"fb_splash.c"),"-o",binary],capture_output=True,text=True)
            self.assertEqual(result.returncode, 0, result.stderr)
            valid = subprocess.run([binary,"--verify-stream"],input=b"\x00" * FRAME_BYTES,
                                   capture_output=True,timeout=10)
            self.assertEqual(valid.returncode, 0, valid.stderr.decode(errors="replace"))
            self.assertIn(b"frames=1", valid.stdout)
            truncated = subprocess.run([binary,"--verify-stream"],input=b"\x00" * (FRAME_BYTES-1),
                                       capture_output=True,timeout=10)
            self.assertNotEqual(truncated.returncode, 0)
            missing_fb = subprocess.run([binary,"--framebuffer","/tmp/nonexistent-ordax-fb"],
                                        input=b"",capture_output=True,timeout=10)
            self.assertNotEqual(missing_fb.returncode, 0)

if __name__ == "__main__":
    unittest.main()
