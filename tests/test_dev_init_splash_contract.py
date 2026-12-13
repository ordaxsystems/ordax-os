#!/usr/bin/env python3
"""dev-init is the middle link of the clean-splash chain.

Regression: the initramfs drew the localized splash and ordax-run
redrew it, but ordax-dev-init between them had no splash gate at all:
it cleared the screen, printed the development banner and mirrored
every say/say_err diagnostic to tty0 for the whole swap/checkout/
network stretch -- a log dump and a flicker on every quiet boot.
Quiet boot must leave the splash untouched (markers stay on
stdout/stderr/serial); recovery, verbose, maintenance and candidate
failure must speak on the display.
"""

from __future__ import annotations

from pathlib import Path
import re
import subprocess
import tempfile
import unittest


ROOT = Path(__file__).resolve().parents[1]
DEV_INIT = (ROOT / "bootstrap/dev-base/ordax-dev-init").read_text(
    encoding="utf-8")


def _splash_gate_block() -> str:
    match = re.search(
        r"BOOT_SPLASH=0\ncase .*?\n\[ \"\$\{ORDAX_BOOT_VERBOSE.*?\n",
        DEV_INIT, re.S)
    assert match, "BOOT_SPLASH detection block missing"
    return match.group(0)


class DevInitSplashContractTest(unittest.TestCase):
    def test_gate_runs_before_say_and_banner(self) -> None:
        self.assertLess(DEV_INIT.index("BOOT_SPLASH=0"),
                        DEV_INIT.index("say() {"))
        self.assertLess(DEV_INIT.index("BOOT_SPLASH=0"),
                        DEV_INIT.index("OrdaX Development Base"))

    def test_tty0_mirrors_are_verbose_only_serial_kept(self) -> None:
        # Both say and say_err gate the tty0 mirror on splash mode;
        # the serial mirror (prove_boot evidence) is never gated.
        self.assertEqual(
            DEV_INIT.count(
                '[ "$BOOT_SPLASH" != 1 ] && [ -c /dev/tty0 ]'), 2)
        self.assertIn("[ -c /dev/ttyS0 ]", DEV_INIT)

    def test_banner_clear_is_verbose_only_marker_kept(self) -> None:
        banner = DEV_INIT[DEV_INIT.index('if [ "$BOOT_SPLASH" = 1 ]; then'):]
        banner = banner[:banner.index("\nfi\n")]
        # Splash branch: marker text only, no clear, no tty0 say.
        splash_branch = banner.split("else")[0]
        self.assertIn("OrdaX Development Base", splash_branch)
        self.assertNotIn("\\033[2J", splash_branch)
        self.assertNotIn("say 'OrdaX Development Base'", splash_branch)
        # Verbose branch keeps the historic banner exactly.
        verbose_branch = banner.split("else", 1)[1]
        self.assertIn("printf '\\033[2J\\033[H'", verbose_branch)
        self.assertIn("say 'OrdaX Development Base'", verbose_branch)

    def test_maintenance_and_candidate_failure_speak(self) -> None:
        for fn in ("maintenance_shell() {", "candidate_root_failure() {"):
            body = DEV_INIT[DEV_INIT.index(fn):]
            self.assertIn("BOOT_SPLASH=0", body[:400], fn)

    def test_audio_pair_loads_before_splash_launcher(self) -> None:
        # The launcher tests /dev/snd exactly once, at its first
        # frame, and aplay cannot seek into the shared 8.83s A/V
        # timeline: audio drivers loaded at the normal hardware
        # init points (all after the launch) can never join the
        # animation. The pair must load immediately before it.
        body = DEV_INIT[DEV_INIT.index("initialize_audio_hardware() {"):]
        body = body[:body.index("\n}\n")]
        self.assertIn("load_optional_module snd_hda_intel", body)
        self.assertIn("load_optional_module snd_usb_audio", body)
        # The call site is the line directly above the launcher.
        self.assertIn(
            "initialize_audio_hardware\n"
            "/usr/local/bin/ordax-boot-splash >/run/ordax-boot-splash.log",
            DEV_INIT)
        # The pair also stays in the full optional list below
        # (test_games_contract pins that list against the stable
        # init): the later coldplug re-asks modprobe, which is a
        # no-op for already-loaded modules.
        optional = DEV_INIT[
            DEV_INIT.index("initialize_optional_hardware() {"):]
        optional = optional[:optional.index("\n}\n")]
        self.assertIn("for module in snd_hda_intel snd_usb_audio ",
                      optional)
        self.assertIn('load_optional_module "$module"', optional)

    def test_detection_matches_initramfs_and_ordax_run(self) -> None:
        block = _splash_gate_block()
        cases = [
            ("quiet ordax.distribution_profile=owner-development", {}, "1"),
            ("ordax.mode=recovery quiet", {}, "0"),
            ("quiet", {"ORDAX_BOOT_VERBOSE": "1"}, "0"),
            ("console=tty0", {}, "0"),
        ]
        with tempfile.TemporaryDirectory() as tmp:
            cmdline = Path(tmp) / "cmdline"
            for text, extra_env, expected in cases:
                cmdline.write_text(text + "\n", encoding="utf-8")
                script = (
                    f'CMDLINE_FILE={cmdline}\n{block}'
                    'printf %s "$BOOT_SPLASH"\n')
                env = {"PATH": "/usr/bin:/bin", **extra_env}
                result = subprocess.run(
                    ["/bin/sh", "-c", script], env=env,
                    capture_output=True, text=True, timeout=10)
                self.assertEqual(result.returncode, 0, result.stderr)
                self.assertEqual(result.stdout, expected, text)


if __name__ == "__main__":
    unittest.main()
