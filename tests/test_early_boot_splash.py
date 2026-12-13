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
