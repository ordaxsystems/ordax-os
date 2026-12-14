"""Scanner/OCR: Tesseract over owner images, honest language handling."""
import subprocess, sys, tempfile, unittest
from pathlib import Path
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "system/surface/runtime"))
from owner_ocr import ocr_image, ocr_status

PNG = b"\x89PNG\r\n\x1a\n" + b"\x00" * 64

def runner_with(langs, text="Olá mundo\n"):
    calls = []
    def runner(argv, **kw):
        calls.append(argv)
        if "--list-langs" in argv:
            return subprocess.CompletedProcess(
                argv, 0, "List of available languages in /usr/share/tessdata:\n"
                + "\n".join(langs) + "\n", "")
        return subprocess.CompletedProcess(argv, 0, text, "")
    runner.calls = calls
    return runner

class Ocr(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        self.scan = self.root / "scans" / "scan-1.png"
        self.scan.parent.mkdir(parents=True)
        self.scan.write_bytes(PNG)
    def tearDown(self):
        self.tmp.cleanup()

    def test_missing_tesseract_honest(self):
        d = ocr_status(which=lambda _: None)
        self.assertFalse(d["available"]); self.assertEqual(d["reason"], "ocr-missing")
        r = ocr_image(str(self.scan), [self.root], which=lambda _: None)
        self.assertEqual(r["reason"], "ocr-missing")

    def test_portuguese_preferred_when_installed(self):
        runner = runner_with(["eng", "por", "spa"])
        d = ocr_status(runner=runner, which=lambda _: "/usr/bin/tesseract")
        self.assertTrue(d["available"]); self.assertTrue(d["portuguese"])
        r = ocr_image(str(self.scan), [self.root], runner=runner,
                      which=lambda _: "/usr/bin/tesseract")
        self.assertTrue(r["ok"]); self.assertEqual(r["languageUsed"], "por")
        self.assertIsNone(r["warning"]); self.assertIn("Olá", r["text"])
        self.assertIn("-l", runner.calls[-1]); self.assertIn("por", runner.calls[-1])

    def test_no_portuguese_falls_back_named_not_silent(self):
        # Pinned Buildroot ships eng/spa only: default must warn, and an
        # explicit por request must refuse instead of OCRing with eng.
        runner = runner_with(["eng", "spa"])
        d = ocr_status(runner=runner, which=lambda _: "/usr/bin/tesseract")
        self.assertFalse(d["portuguese"]); self.assertIn("português", d["guidance"])
        r = ocr_image(str(self.scan), [self.root], runner=runner,
                      which=lambda _: "/usr/bin/tesseract")
        self.assertTrue(r["ok"]); self.assertEqual(r["languageUsed"], "eng")
        self.assertEqual(r["warning"], "portuguese-missing")
        r = ocr_image(str(self.scan), [self.root], language="por",
                      runner=runner, which=lambda _: "/usr/bin/tesseract")
        self.assertFalse(r["ok"]); self.assertEqual(r["reason"], "ocr-language-missing")
        self.assertEqual(r["missing"], ["por"])

    def test_confinement_and_format(self):
        outside = Path(self.tmp.name).parent / "outside-ocr.png"
        outside.write_bytes(PNG)
        try:
            r = ocr_image(str(outside), [self.root],
                          runner=runner_with(["por"]),
                          which=lambda _: "/usr/bin/tesseract")
            self.assertEqual(r["reason"], "ocr-path-outside-owner-roots")
        finally:
            outside.unlink()
        fake = self.root / "fake.png"; fake.write_bytes(b"not an image")
        r = ocr_image(str(fake), [self.root], runner=runner_with(["por"]),
                      which=lambda _: "/usr/bin/tesseract")
        self.assertEqual(r["reason"], "ocr-image-format-unsupported")
        r = ocr_image(str(self.root / "nope.png"), [self.root],
                      runner=runner_with(["por"]),
                      which=lambda _: "/usr/bin/tesseract")
        self.assertEqual(r["reason"], "ocr-image-not-found")
        r = ocr_image(str(self.scan), [self.root], language="por;rm",
                      runner=runner_with(["por"]),
                      which=lambda _: "/usr/bin/tesseract")
        self.assertEqual(r["reason"], "ocr-language-invalid")

    def test_wiring_defconfig_source_gate_host(self):
        defconfig = (ROOT / "bootstrap/surface-runtime/configs/ordax_surface_defconfig").read_text()
        # Lean profile (2026-12-14): OCR is not in the boot-critical
        # runtime; the full profile reference carries the selection and
        # the vendored package stays wired in the external tree.
        full = (ROOT / "bootstrap/surface-runtime/configs/ordax_surface_full_defconfig.txt").read_text()
        self.assertNotIn("BR2_PACKAGE_TESSERACT_OCR=y\n", defconfig)
        self.assertIn("BR2_PACKAGE_TESSERACT_OCR=y\n", full)
        self.assertIn("BR2_PACKAGE_TESSERACT_OCR_LANG_ENG=y\n", full)
        source = (ROOT / "bootstrap/surface-runtime/source.json").read_text()
        self.assertNotIn('"usr/bin/tesseract"', source)
        build = (ROOT / "bootstrap/surface-runtime/build.py").read_text()
        self.assertNotIn('"BR2_PACKAGE_TESSERACT_OCR=y"', build)
        # Portuguese data is vendored: pinned Buildroot offers no por
        # option, so the external package must stay wired everywhere.
        self.assertIn("BR2_PACKAGE_ORDAX_TESSDATA_POR=y\n", full)
        self.assertNotIn('"usr/share/tessdata/por.traineddata"', source)
        self.assertNotIn('"BR2_PACKAGE_ORDAX_TESSDATA_POR=y"', build)
        pkg = ROOT / "bootstrap/surface-runtime/external/package/ordax-tessdata-por"
        mk = (pkg / "ordax-tessdata-por.mk").read_text()
        self.assertIn("tessdata_fast", mk)
        self.assertIn("$(TARGET_DIR)/usr/share/tessdata/por.traineddata", mk)
        hash_lines = [line.split() for line in
                      (pkg / "ordax-tessdata-por.hash").read_text().splitlines()
                      if line.startswith("sha256")]
        self.assertEqual(len(hash_lines), 1)
        self.assertEqual(hash_lines[0][2], "por.traineddata")
        self.assertRegex(hash_lines[0][1], r"^[0-9a-f]{64}$")
        external = (ROOT / "bootstrap/surface-runtime/external/Config.in").read_text()
        self.assertIn("package/ordax-tessdata-por/Config.in", external)
        host = (ROOT / "system/surface/runtime/native_host_server.py").read_text()
        self.assertIn('OWNER_OCR_PATH = "/__ordax/native/owner-ocr"', host)
        self.assertIn("OWNER_OCR_PATH,", host)  # locked-sensitive + loopback sets

if __name__ == "__main__":
    unittest.main()
