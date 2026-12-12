"""Vendored grim/wtype/wlrctl Buildroot external package contract."""
import json
import re
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
EXT = ROOT / "bootstrap/surface-runtime/external"
PKGS = {
    "ordax-grim": ("ORDAX_GRIM", "1.5.0", "grim"),
    "ordax-wtype": ("ORDAX_WTYPE", "0.4", "wtype"),
    "ordax-wlrctl": ("ORDAX_WLRCTL", "0.2.2", "wlrctl"),
}


class VendoredWaylandTools(unittest.TestCase):
    def test_external_tree_shape(self):
        self.assertIn("name: ORDAX_SURFACE", (EXT / "external.desc").read_text())
        config = (EXT / "Config.in").read_text()
        for pkg in PKGS:
            self.assertIn(f"package/{pkg}/Config.in", config)
        self.assertIn("package/*/*.mk", (EXT / "external.mk").read_text())

    def test_each_package_pinned_hashed_licensed(self):
        for pkg, (var, version, _bin) in PKGS.items():
            mk = (EXT / "package" / pkg / f"{pkg}.mk").read_text()
            self.assertIn(f"{var}_VERSION = {version}", mk)
            self.assertIn(f"{var}_LICENSE = MIT", mk)
            self.assertIn(f"{var}_LICENSE_FILES = LICENSE", mk)
            self.assertIn("$(eval $(meson-package))", mk)
            self.assertRegex(mk, rf"{var}_SITE = https://")
            hashfile = (EXT / "package" / pkg / f"{pkg}.hash").read_text()
            self.assertRegex(hashfile, r"(?m)^sha256  [0-9a-f]{64}  \S+$")
            cfg = (EXT / "package" / pkg / "Config.in").read_text()
            self.assertIn(f"config BR2_PACKAGE_{var}", cfg)

    def test_defconfig_required_and_paths_agree(self):
        defconfig = (ROOT / "bootstrap/surface-runtime/configs/ordax_surface_defconfig").read_text()
        build = (ROOT / "bootstrap/surface-runtime/build.py").read_text()
        source = json.loads((ROOT / "bootstrap/surface-runtime/source.json").read_text())
        for var, _v, binary in PKGS.values():
            self.assertIn(f"BR2_PACKAGE_{var}=y", defconfig)
            self.assertIn(f'"BR2_PACKAGE_{var}=y"', build)
            self.assertIn(f"usr/bin/{binary}", source["required_runtime_paths"])
        # External tree must reach both defconfig and build make calls.
        self.assertEqual(build.count("BR2_EXTERNAL="), 2)
        # No invented upstream Buildroot symbols.
        self.assertNotRegex(defconfig, r"(?m)^BR2_PACKAGE_(GRIM|WLRCTL|WTYPE)=y$")


if __name__ == "__main__":
    unittest.main()
