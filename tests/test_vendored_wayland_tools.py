"""Vendored grim/wtype/wlrctl/wl-clipboard/wf-recorder external package contract.

Lean profile (2026-12-14): grim/wtype/wlrctl/wl-clipboard are selected
(the MCP screen tools); wf-recorder stays vendored in the external tree
but is NOT selected -- it returns with the full profile layer.
"""
import json
import re
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
EXT = ROOT / "bootstrap/surface-runtime/external"
# package -> (variable, version, license, license file, binaries)
PKGS = {
    "ordax-grim": ("ORDAX_GRIM", "1.5.0", "MIT", "LICENSE", ("grim",)),
    "ordax-wtype": ("ORDAX_WTYPE", "0.4", "MIT", "LICENSE", ("wtype",)),
    "ordax-wlrctl": ("ORDAX_WLRCTL", "0.2.2", "MIT", "LICENSE", ("wlrctl",)),
    # wl-clipboard is absent from pinned Buildroot 2026.08 (verified
    # against the pinned tarball), so it is vendored like the others.
    "ordax-wl-clipboard": (
        "ORDAX_WL_CLIPBOARD", "2.3.0", "GPL-3.0+", "COPYING", ("wl-copy", "wl-paste"),
    ),
    # wf-recorder is absent from pinned Buildroot 2026.08 (verified
    # against the pinned tarball: no package/wf-recorder).
    "ordax-wf-recorder": (
        "ORDAX_WF_RECORDER", "0.6.0", "MIT", "LICENSE", ("wf-recorder",),
    ),
}


class VendoredWaylandTools(unittest.TestCase):
    def test_external_tree_shape(self):
        self.assertIn("name: ORDAX_SURFACE", (EXT / "external.desc").read_text())
        config = (EXT / "Config.in").read_text()
        for pkg in PKGS:
            self.assertIn(f"package/{pkg}/Config.in", config)
        self.assertIn("package/*/*.mk", (EXT / "external.mk").read_text())

    def test_each_package_pinned_hashed_licensed(self):
        for pkg, (var, version, license_, license_file, _bins) in PKGS.items():
            mk = (EXT / "package" / pkg / f"{pkg}.mk").read_text()
            self.assertIn(f"{var}_VERSION = {version}", mk)
            self.assertIn(f"{var}_LICENSE = {license_}", mk)
            self.assertIn(f"{var}_LICENSE_FILES = {license_file}", mk)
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
        for var, _v, _lic, _lic_file, binaries in PKGS.values():
            if var == "ORDAX_WF_RECORDER":
                # Vendored but not selected in the lean profile; its
                # binary is a forbidden path so it cannot creep back.
                self.assertNotIn(f"BR2_PACKAGE_{var}=y", defconfig)
                self.assertNotIn(f'"BR2_PACKAGE_{var}=y"', build)
                for binary in binaries:
                    self.assertNotIn(f"usr/bin/{binary}", source["required_runtime_paths"])
                    self.assertIn(f"usr/bin/{binary}", source["forbidden_runtime_paths"])
                continue
            self.assertIn(f"BR2_PACKAGE_{var}=y", defconfig)
            self.assertIn(f'"BR2_PACKAGE_{var}=y"', build)
            for binary in binaries:
                self.assertIn(f"usr/bin/{binary}", source["required_runtime_paths"])
        # External tree must reach both defconfig and build make calls.
        self.assertEqual(build.count("BR2_EXTERNAL="), 2)
        # No invented upstream Buildroot symbols.
        self.assertNotRegex(defconfig, r"(?m)^BR2_PACKAGE_(GRIM|WLRCTL|WTYPE|WL_CLIPBOARD|WF_RECORDER)=y$")


if __name__ == "__main__":
    unittest.main()
