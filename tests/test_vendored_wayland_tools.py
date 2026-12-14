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

    def test_conf_opts_exist_in_pinned_upstream(self):
        # Regression pin for the lean Surface build failure of
        # 2026-12-14 (ISR run 49209855200): ordax-grim passed
        # -Dzsh-completions=false, an option grim 1.5.0 does not define,
        # and meson aborted the whole build at configure time with
        # 'Unknown option: "zsh-completions"'. Every -D<name> a vendored
        # .mk passes must exist in the pinned upstream's meson options.
        # The sets below were read from the meson_options.txt of the
        # exact pinned tarballs (sha256 in each package's .hash) on
        # 2026-12-14; refresh them when a pinned version changes.
        upstream_options = {
            # grim 1.5.0: jpeg, man-pages, fish-completions,
            # bash-completions. No zsh option or payload exists.
            "ordax-grim": {"jpeg", "man-pages", "fish-completions", "bash-completions"},
            # wtype 0.4: the .mk passes no CONF_OPTS.
            "ordax-wtype": set(),
            # wlrctl 0.2.2: zsh-completions, man-pages.
            "ordax-wlrctl": {"zsh-completions", "man-pages"},
            # wl-clipboard 2.3.0: protocols, zshcompletiondir,
            # fishcompletiondir.
            "ordax-wl-clipboard": {"protocols", "zshcompletiondir", "fishcompletiondir"},
            # wf-recorder 0.6.0: default_* / fallback_* strings plus
            # the pulse and pipewire feature options.
            "ordax-wf-recorder": {
                "default_codec", "default_pixel_format", "default_audio_codec",
                "default_audio_sample_rate", "default_container_format",
                "fallback_audio_sample_fmt", "pulse", "pipewire",
                "default_audio_backend",
            },
        }
        for pkg, allowed in upstream_options.items():
            mk = (EXT / "package" / pkg / f"{pkg}.mk").read_text()
            joined = mk.replace("\\\n", " ")
            passed = set()
            for match in re.finditer(r"_CONF_OPTS\s*=\s*(.*)", joined):
                passed |= set(re.findall(r"-D([A-Za-z0-9_.-]+)=", match.group(1)))
            self.assertLessEqual(
                passed, allowed,
                f"{pkg} passes meson options its pinned upstream does not define: "
                f"{sorted(passed - allowed)}",
            )

    def test_no_vendored_completions_installed_by_default(self):
        # Companion pin to test_conf_opts_exist_in_pinned_upstream: the
        # vendored tools carry no shell-completions payload in the
        # runtime image (the intent declared in the grim and
        # wl-clipboard .mk files). Every completions option a pinned
        # upstream defines must be explicitly disabled in the package's
        # CONF_OPTS -- an option left at its upstream default is a
        # silent opt-in. wlrctl 0.2.2 was the case: its zsh-completions
        # boolean defaults to true and the .mk did not pass it, so
        # usr/share/zsh/site-functions/_wlrctl shipped in the image.
        # The maps below were read from the meson_options.txt of the
        # exact pinned tarballs (sha256 in each package's .hash) on
        # 2026-12-14; refresh them when a pinned version changes.
        completions_off = {
            # grim 1.5.0: fish-completions / bash-completions are
            # booleans (default false upstream; pinned off anyway).
            "ordax-grim": {"fish-completions": "false", "bash-completions": "false"},
            # wtype 0.4: no meson_options.txt and no completions
            # payload in its meson.build -- nothing to disable.
            "ordax-wtype": {},
            # wlrctl 0.2.2: zsh-completions is the only completions
            # option (no bash/fish options exist) and it defaults to
            # TRUE, so it must be pinned off explicitly.
            "ordax-wlrctl": {"zsh-completions": "false"},
            # wl-clipboard 2.3.0: zshcompletiondir / fishcompletiondir
            # are strings; upstream documents "no" as the disable value.
            "ordax-wl-clipboard": {"zshcompletiondir": "no", "fishcompletiondir": "no"},
            # wf-recorder 0.6.0 defines no completions option: its
            # meson.build installs completions/wf-recorder.fish
            # unconditionally, so no CONF_OPTS flag can pin it off.
            # The package is not selected in the lean profile, so
            # nothing of it reaches the image; selecting it later
            # would need an upstream patch, not a flag.
            "ordax-wf-recorder": {},
        }
        for pkg, off in completions_off.items():
            mk = (EXT / "package" / pkg / f"{pkg}.mk").read_text()
            joined = mk.replace("\\\n", " ")
            passed = {}
            for match in re.finditer(r"_CONF_OPTS\s*=\s*(.*)", joined):
                passed.update(re.findall(r"-D([A-Za-z0-9_.-]+)=([^\s\\]+)", match.group(1)))
            for opt, off_value in off.items():
                self.assertEqual(
                    passed.get(opt), off_value,
                    f"{pkg} must pass -D{opt}={off_value} so no shell "
                    f"completions payload is installed by default",
                )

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
