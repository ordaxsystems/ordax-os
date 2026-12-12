#!/usr/bin/env python3
"""Regression gates for the Owner rootfs command/capability closure."""
from __future__ import annotations

import importlib.util
import os
from pathlib import Path
import shutil
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
MODULE = ROOT / "tools/ci/owner_rootfs_capabilities.py"
SPEC = importlib.util.spec_from_file_location("owner_rootfs_capabilities", MODULE)
assert SPEC is not None and SPEC.loader is not None
capabilities = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(capabilities)


class OwnerRootfsCapabilitiesTest(unittest.TestCase):
    def test_inventory_is_closed_and_covers_owner_critical_commands(self) -> None:
        inventory = capabilities.owner_inventory(ROOT)
        self.assertEqual(inventory["missing_sources"], [])
        self.assertEqual(inventory["unknown_commands"], [])
        # USB-DATA discovery uses one real BusyBox applet; no basename binary.
        self.assertIn("blkid", inventory["busybox_applets"])
        self.assertIn("blkid", inventory["explicit_busybox_applets"])
        self.assertNotIn("basename", inventory["commands"])
        self.assertIn("system/services/device-agent/native-product-lifecycle.sh", inventory["sources"])
        self.assertIn("system/services/device-agent/owner-dev-native-product.sh", inventory["sources"])
        self.assertNotIn("native_product_reconcile", inventory["commands"])
        self.assertNotIn("native_product_stop", inventory["commands"])
        self.assertIn("mktemp", inventory["busybox_applets"])
        owner_fragment = ROOT / "bootstrap/independent-base/configs/owner-development.busybox.fragment"
        self.assertIn("CONFIG_PRINTF=y", owner_fragment.read_text(encoding="utf-8").splitlines())
        # Base init resolves bin/sh via busybox readlink; the fragment must
        # enable it or slot validation rejects a valid rootfs (run 48360056349).
        self.assertIn("readlink", inventory["busybox_applets"])
        self.assertIn("readlink", inventory["explicit_busybox_applets"])
        self.assertIn("CONFIG_READLINK=y", owner_fragment.read_text(encoding="utf-8").splitlines())
        # ordax-network calls rfkill unblock; the applet must be declared
        # in the inventory and enabled in the Owner fragment.
        self.assertIn("rfkill", inventory["busybox_applets"])
        self.assertIn("CONFIG_RFKILL=y", owner_fragment.read_text(encoding="utf-8").splitlines())
        # ordax-owner-usb-git is installed by post-build (not the refresh
        # manifest); it must be inventoried or its base64 call is invisible.
        self.assertIn("bootstrap/dev-base/ordax-owner-usb-git", inventory["sources"])
        self.assertIn("base64", inventory["busybox_applets"])
        self.assertIn("CONFIG_BASE64=y", owner_fragment.read_text(encoding="utf-8").splitlines())
        self.assertIn("rmdir", inventory["busybox_applets"])
        self.assertIn("ordax-portable-mount", inventory["fixed_initramfs_commands"])
        self.assertEqual(
            capabilities.fixed_initramfs_commands(ROOT),
            {"ordax-portable-mount"},
        )
        commands = set(inventory["commands"])
        self.assertTrue({
            "git", "ip", "iw", "wpa_supplicant", "wpa_cli", "wpa_passphrase",
            "udhcpc", "ntpd", "timeout", "stty", "setsid", "df",
            "tr", "wc", "mount", "switch_root", "sync", "reboot",
        }.issubset(commands))

    def test_sourced_native_lifecycle_functions_are_derived_not_allowlisted(self) -> None:
        source = ROOT / "system/services/device-agent/native-product-lifecycle.sh"
        supervisor = ROOT / "system/supervisor"
        functions = capabilities._supervisor_sourced_functions(ROOT)
        self.assertIn("native_product_reconcile", functions)
        self.assertIn("native_product_stop", functions)
        self.assertIn("owner_dev_native_stage_on_mounted_data", functions)
        self.assertIn("owner_dev_native_verified_plan", functions)
        self.assertNotIn("native_product_reconcile", capabilities.extract_commands(
            supervisor, sourced_functions=functions,
        ))
        # Scanning without the verified import still surfaces the unresolved
        # shell command; a missing library cannot invent an executable.
        self.assertIn("native_product_reconcile", capabilities.extract_commands(supervisor))
        self.assertTrue(capabilities.extract_commands(
            source, sourced_functions=functions,
        ).issubset(set(capabilities.owner_inventory(ROOT)["commands"])))

    def test_private_musl_loader_is_not_a_rootfs_binary_or_global_exception(self) -> None:
        inventory = capabilities.owner_inventory(ROOT)
        self.assertEqual(inventory["verified_private_component_executables"], [
            "ld-musl-x86_64.so.1",
        ])
        self.assertNotIn("ld-musl-x86_64.so.1", inventory["unknown_commands"])
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            adapter = root / capabilities.OWNER_NATIVE_PRODUCT_ADAPTER
            pin = root / "system/services/device-agent/owner-dev-native-product.txt"
            adapter.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(ROOT / capabilities.OWNER_NATIVE_PRODUCT_ADAPTER, adapter)
            shutil.copyfile(ROOT / "system/services/device-agent/owner-dev-native-product.txt", pin)
            self.assertEqual(capabilities.verified_private_native_executables(root), {
                "ld-musl-x86_64.so.1",
            })
            pin.write_text(pin.read_text().replace(
                "loader_sha256=", "loader_sha256=INVALID-",
            ))
            self.assertEqual(capabilities.verified_private_native_executables(root), set())

    def test_explicit_busybox_calls_are_separately_proven(self) -> None:
        inventory = capabilities.owner_inventory(ROOT)
        explicit = set(inventory["explicit_busybox_applets"])
        # No shipped script calls /bin/busybox test (the [ builtin covers
        # it), so "test" is not an explicit applet; build.py still
        # guarantees the applet itself in the Owner closure.
        self.assertTrue({
            "ntpd", "timeout", "setsid", "mount", "switch_root",
            "reboot", "sync", "stat", "flock",
        }.issubset(explicit))

    def test_parser_does_not_treat_case_labels_or_options_as_commands(self) -> None:
        source = """#!/bin/sh
helper() { /bin/busybox true; }
case "$1" in
    usb|native-disk)
        /bin/busybox ntpd -q -n -p pool.ntp.org
        ;;
    reload)
        helper
        ;;
esac
for tool in iw wpa_cli; do
    command -v "$tool" >/dev/null 2>&1 || exit 1
done
/bin/busybox setsid --help >/dev/null 2>&1
"""
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "fixture.sh"
            path.write_text(source, encoding="utf-8")
            commands = capabilities.extract_commands(path)
        self.assertTrue({"ntpd", "setsid", "true", "iw", "wpa_cli"}.issubset(commands))
        self.assertFalse({"usb", "native-disk", "reload", "--help", "helper"} & commands)

    def test_parser_multiline_quoted_case_pattern_keeps_quote_parity(self) -> None:
        # ordax-pull's newline-anchored membership test: the closing quote
        # of the pattern sits at the start of the label line. Stripping it
        # as part of the label flipped quote parity for the whole file and
        # the lexer died with "No closing quotation".
        source = """#!/bin/sh
case "$colliding" in *"
$needle
"*) continue ;; esac
/bin/busybox ntpd -q -n -p pool.ntp.org
printf '%s\\n' done
/bin/busybox flock /tmp/lock true
"""
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "fixture.sh"
            path.write_text(source, encoding="utf-8")
            commands = capabilities.extract_commands(path)
        self.assertTrue({"ntpd", "flock", "true"}.issubset(commands))
        self.assertFalse({"needle", "colliding", "continue"} & commands)

    def test_current_minimal_buildroot_is_not_mislabeled_owner_ready(self) -> None:
        result = capabilities.check_buildroot(
            ROOT / "bootstrap/independent-base/configs/ordax_minimal_defconfig",
            ROOT / "bootstrap/independent-base/configs/portable-handoff.busybox.fragment",
            ROOT,
        )
        self.assertEqual(result["status"], "missing-capabilities")
        missing_packages = set(result["missing_buildroot_program_symbols"])
        self.assertTrue({
            "BR2_PACKAGE_GIT",
            "BR2_PACKAGE_IW",
            "BR2_PACKAGE_WPA_SUPPLICANT",
            "BR2_PACKAGE_WPA_SUPPLICANT_CLI",
        }.issubset(missing_packages))
        missing_applets = set(result["missing_busybox_symbols"])
        self.assertTrue({
            "CONFIG_STTY",
            "CONFIG_UDHCPC", "CONFIG_SETSID",
        }.issubset(missing_applets))
        # ntpd/wget are shared-profile guarantees now (Surface/telemetry
        # run on stable too), so the minimal fragment already carries them.
        self.assertNotIn("CONFIG_NTPD", missing_applets)
        self.assertNotIn("CONFIG_WGET", missing_applets)


    def test_owner_profile_buildroot_closure_is_explicitly_pinned(self) -> None:
        # Owner = defconfig + wifi + owner fragments; every invoked
        # applet/program must be pinned, not an upstream default.
        result = capabilities.check_owner_buildroot(ROOT)
        self.assertEqual(result["status"], "pass", result)
        self.assertEqual(result["missing_busybox_symbols"], [])
        self.assertEqual(result["missing_buildroot_program_symbols"], [])
        # Built-target verification in build.py must require at least
        # every inventoried applet (base64/rfkill/rmdir regressed once).
        import re as _re
        builder = (ROOT / "bootstrap/independent-base/build.py").read_text(encoding="utf-8")
        section = builder.split("required_applets = {", 1)[1].split(
            "missing = required_applets - applets", 1)[0]
        required = set(_re.findall(r'"([a-z0-9_-]+)"', section))
        self.assertTrue(set(result["busybox_applets"]).issubset(required),
                        set(result["busybox_applets"]) - required)
        # Fragment lines and the builder's exact symbol list stay in sync.
        fragment_lines = {
            line.strip() for line in
            (ROOT / "bootstrap/independent-base/configs/owner-development.busybox.fragment")
            .read_text(encoding="utf-8").splitlines()
            if line.strip().startswith("CONFIG_")}
        declared = set(_re.findall(r'"(CONFIG_[A-Z0-9_]+=y)"',
                                   builder.split("OWNER_BUSYBOX_SYMBOLS = (", 1)[1]
                                   .split(")\nSUPPORTED_PROFILES", 1)[0]))
        self.assertEqual(fragment_lines, declared)

    def test_helpers_are_manifest_owned_and_owner_sources_include_remote(self) -> None:
        inventory = capabilities.owner_inventory(ROOT)
        helpers = inventory["runtime_helpers"]
        targets = {entry["target"] for entry in helpers}
        self.assertIn("usr/local/bin/ordax-main-watch", targets)
        self.assertIn("usr/local/bin/ordax-remote", targets)
        self.assertIn("ordax/bootstrap/recovery/entrypoint", targets)
        self.assertIn(
            "bootstrap/base-update/owner-development/ordax-remote",
            inventory["sources"],
        )
        self.assertIn("sha256sum", inventory["explicit_busybox_applets"])
        self.assertEqual(len(helpers), len(targets))
        manifest_sources = {entry["source"] for entry in helpers}
        non_helpers = set(capabilities.OWNER_NON_HELPER_SHELL_SOURCES)
        self.assertFalse(manifest_sources & non_helpers)
        self.assertEqual(set(inventory["sources"]), manifest_sources | non_helpers)

    @unittest.skipIf(os.name == "nt", "POSIX symlink semantics are validated on Linux CI")
    def test_manifest_rejects_duplicate_targets_and_traversal(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            manifest = root / capabilities.DEV_HELPER_MANIFEST
            manifest.parent.mkdir(parents=True)
            source = root / "bootstrap/dev-base/ordax-run"
            source.parent.mkdir(parents=True)
            source.write_text("#!/bin/sh\nexit 0\n", encoding="utf-8")
            good = "bootstrap/dev-base/ordax-run\tusr/local/bin/ordax-run\n"
            manifest.write_text(good, encoding="utf-8")
            self.assertEqual(
                capabilities.owner_runtime_helpers(root),
                (("bootstrap/dev-base/ordax-run", "usr/local/bin/ordax-run"),),
            )
            manifest.write_text(good + good, encoding="utf-8")
            with self.assertRaisesRegex(ValueError, "conflicting"):
                capabilities.owner_runtime_helpers(root)
            manifest.write_text(
                "bootstrap/dev-base/../ordax-run\tusr/local/bin/ordax-run\n",
                encoding="utf-8",
            )
            with self.assertRaisesRegex(ValueError, "unsafe"):
                capabilities.owner_runtime_helpers(root)
            manifest.write_text(good, encoding="utf-8")
            source.unlink()
            source.symlink_to(root / "outside")
            with self.assertRaisesRegex(ValueError, "unsafe"):
                capabilities.owner_runtime_helpers(root)

    def test_preflight_test_registry_contains_only_real_modules(self) -> None:
        import ast
        preflight = ROOT / "tools/ci/preflight_owner_dev.py"
        tree = ast.parse(preflight.read_text(encoding="utf-8"))
        registered = [
            ast.literal_eval(node.value)
            for node in tree.body
            if isinstance(node, ast.Assign)
            and any(isinstance(target, ast.Name) and target.id == "TESTS" for target in node.targets)
        ]
        self.assertEqual(len(registered), 1)
        for relative in registered[0]:
            with self.subTest(module=relative):
                self.assertTrue((ROOT / relative).is_file(), relative)
        self.assertNotIn("tests/test_stable_base_contract.py", registered[0])
        self.assertNotIn("tests/test_dev_offline_diagnostics.py", registered[0])

    def test_owner_preflight_consumes_canonical_inventory_and_no_alpine(self) -> None:
        preflight = (ROOT / "tools/ci/preflight_owner_dev.py").read_text(encoding="utf-8")
        self.assertIn('paths = owner_inventory(ROOT)["sources"]', preflight)
        self.assertNotIn("OWNER_PATHS = (", preflight)
        stable = (ROOT / "bootstrap/stable-base/source.json").read_text(encoding="utf-8")
        self.assertIn('"entrypoint": "bootstrap/independent-base/build.py"', stable)
        self.assertFalse((ROOT / "bootstrap/base/alpine_core.py").exists())

    @unittest.skipIf(os.name == "nt", "POSIX executable mode bits are validated on Linux CI")
    def test_owner_dev_stage_enforces_exact_manifest_and_helper_bytes(self) -> None:
        entries = capabilities.owner_runtime_helpers(ROOT)
        with tempfile.TemporaryDirectory() as td:
            stage = Path(td)
            base = stage / "ORDAX/dev-base"
            checkout = base / "workspace/ordax"
            manifest = checkout / capabilities.DEV_HELPER_MANIFEST
            manifest.parent.mkdir(parents=True)
            shutil.copy2(ROOT / capabilities.DEV_HELPER_MANIFEST, manifest)
            for source, target in entries:
                origin = ROOT / source
                staged_source = checkout / source
                installed = base / target
                staged_source.parent.mkdir(parents=True, exist_ok=True)
                installed.parent.mkdir(parents=True, exist_ok=True)
                shutil.copy2(origin, staged_source)
                shutil.copy2(origin, installed)
                installed.chmod(0o755)
            proof = capabilities.verify_owner_stage(stage, ROOT)
            self.assertEqual(proof["status"], "pass")
            self.assertEqual(proof["verified_helper_count"], len(entries))
            self.assertFalse(proof["physical_write_authorized"])

            target = base / entries[0][1]
            target.write_bytes(b"modified")
            with self.assertRaisesRegex(ValueError, "bytes differ"):
                capabilities.verify_owner_stage(stage, ROOT)
            shutil.copy2(ROOT / entries[0][0], target)
            target.chmod(0o644)
            with self.assertRaisesRegex(ValueError, "not executable"):
                capabilities.verify_owner_stage(stage, ROOT)
            target.chmod(0o755)
            target.unlink()
            target.symlink_to(ROOT / entries[0][0])
            with self.assertRaisesRegex(ValueError, "symlink"):
                capabilities.verify_owner_stage(stage, ROOT)
            target.unlink()
            shutil.copy2(ROOT / entries[0][0], target)
            manifest.write_text("# tampered\n", encoding="utf-8")
            with self.assertRaisesRegex(ValueError, "manifest"):
                capabilities.verify_owner_stage(stage, ROOT)
