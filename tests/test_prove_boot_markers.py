#!/usr/bin/env python3
"""Structured QEMU proof markers: classified, never fake-green.

The guest proof runs with -net none. Required boot markers come from
serial; advisory subsystem markers (network/clock/git/MCP) may only
pass on direct guest evidence, classify named offline outcomes, or
report not_observed with the missing channel named.
"""

from __future__ import annotations

import importlib.util
from pathlib import Path
import shutil
import subprocess
import tempfile
import unittest


ROOT = Path(__file__).resolve().parents[1]
SHA = "a" * 40


def _load():
    spec = importlib.util.spec_from_file_location(
        "ordax_prove_boot", ROOT / "tools/owner-usb-dev-image/prove_boot.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


prove_boot = _load()

BOOT_LOG = "\n".join([
    "ORDAX_OWNER_DEV_HANDOFF=READY",
    "ORDAX_SURFACE_RUNTIME_HANDOFF=VERIFIED",
    "OrdaX Development Base",
    f"Base versionada conhecida como boa: {SHA} (slot a).",
    f"Checkout local verificado: {SHA}",
    "OrdaX: iniciando a Surface local sem internet...",
    f"ORDAX_SURFACE_HEALTH=READY sha={SHA}",
])


# The guest serial lines of the real #1640 full-mode proof, verbatim
# (evidence: owner-usb-dev-qemu-serial.log in the run diagnostics; the
# firmware/BDS prefix is ANSI menu noise none of the checks read).
# The checkout is verified and present; the dev-init banner is
# absent -- in splash mode it went to tty0 only (defect 16), so the
# pull-path check was the proof's only red marker on a healthy boot.
SHA_1640 = "30f2f3d67289bcfccdb14daeced2e6b9a8cd1448"
SERIAL_1640 = "\n".join([
    "ORDAX_SURFACE_RUNTIME_HANDOFF=VERIFIED",
    "ORDAX_OWNER_DEV_HANDOFF=READY",
    f"Base versionada conhecida como boa: {SHA_1640} (slot a).",
    f"Checkout local verificado: {SHA_1640}",
    "OrdaX: iniciando a Surface local sem internet...",
    "[  160.595992] reboot: Power down",
    # Added after the fact: the required health receipt.
    f"ORDAX_SURFACE_HEALTH=READY sha={SHA_1640}",
])


class ProveBootAcceleratorTests(unittest.TestCase):
    def test_kvm_only_when_the_host_really_offers_it(self):
        with tempfile.NamedTemporaryFile() as node:
            self.assertEqual(prove_boot.accel_argv(Path(node.name)),
                             ["-accel", "kvm", "-cpu", "host"])
        self.assertEqual(prove_boot.accel_argv(Path(node.name)),
                         ["-accel", "tcg,thread=multi"])


class ProveBootMarkerTests(unittest.TestCase):
    def test_launched_but_never_painted_surface_is_not_a_boot(self):
        # The browser host aborted and restarted forever behind the
        # splash, and the serial log still satisfied every marker.
        log = BOOT_LOG.replace("ORDAX_SURFACE_HEALTH=READY", "")
        checks = prove_boot.required_checks(log, SHA)
        self.assertFalse(checks.pop("surface_health_ready"))
        self.assertTrue(all(checks.values()))
        self.assertTrue(prove_boot.surface_fatal_failure_present(
            "ordax-surface: Surface falhou: exited with status 134"))

    def test_webkit_segfault_sequence_fails_surface_not_failed(self):
        # The #2613 sequence: page loads, then the WebKit process dies.
        # Positive markers alone must not turn this into a pass.
        log = BOOT_LOG + "\n".join([
            "",
            "surface-page-load-finished",
            "WebKitWebProces[1102]: segfault at 80 error 4",
            "surface-web-process-terminated",
            "surface-boot-probe-unavailable",
        ])
        self.assertTrue(prove_boot.surface_fatal_failure_present(log))
        markers = prove_boot.evaluate_markers(log, SHA, {})
        self.assertEqual(markers["surface_not_failed_in_window"]["status"],
                         "fail")

    def test_each_fatal_token_fails_and_clean_log_passes(self):
        for token in prove_boot.SURFACE_FATAL_TOKENS:
            self.assertTrue(
                prove_boot.surface_fatal_failure_present(BOOT_LOG + token),
                token)
        self.assertFalse(prove_boot.surface_fatal_failure_present(BOOT_LOG))

    def _boot_record_for(self, log):
        return {"checks": prove_boot.required_checks(log, SHA),
                "markers": prove_boot.evaluate_markers(log, SHA, {})}

    def test_two_green_boots_combine_to_pass(self):
        boots = [self._boot_record_for(BOOT_LOG),
                 self._boot_record_for(BOOT_LOG)]
        checks = prove_boot.combine_boot_checks(boots)
        self.assertTrue(all(checks.values()))
        markers = prove_boot.combine_boot_markers(boots)
        required = [m for m in markers.values() if m["required"]]
        self.assertTrue(required)
        self.assertTrue(all(m["status"] == "pass" for m in required))

    def test_second_boot_with_fatal_token_fails_combination(self):
        # The second boot is where a persisted-state crash surfaces:
        # a #2613 token there must veto the first boot's green, never
        # be averaged away by it.
        crashed = BOOT_LOG + "\nsurface-web-process-terminated"
        boots = [self._boot_record_for(BOOT_LOG),
                 self._boot_record_for(crashed)]
        checks = prove_boot.combine_boot_checks(boots)
        self.assertFalse(checks["surface_not_failed_in_window"])
        markers = prove_boot.combine_boot_markers(boots)
        self.assertEqual(markers["surface_not_failed_in_window"]["status"],
                         "fail")
        # Unrelated required markers still combine independently.
        self.assertEqual(markers["source_commit_exact"]["status"], "pass")

    def test_first_boot_failure_is_not_upgraded_by_second(self):
        boots = [self._boot_record_for("nothing booted"),
                 self._boot_record_for(BOOT_LOG)]
        checks = prove_boot.combine_boot_checks(boots)
        self.assertFalse(all(checks.values()))
        markers = prove_boot.combine_boot_markers(boots)
        self.assertEqual(markers["owner_dev_initramfs_handoff"]["status"],
                         "fail")

    def test_not_attempted_boot_record_is_explicit_and_neutral(self):
        # prove() appends this record when the first boot fails: it
        # must stay visible in the receipt without inventing markers,
        # and the attempted boot's failure must survive combination.
        boots = [self._boot_record_for("nothing booted"),
                 {"boot": 2, "status": "not-attempted",
                  "code": "previous-boot-unproven"}]
        markers = prove_boot.combine_boot_markers(boots)
        self.assertEqual(markers["owner_dev_initramfs_handoff"]["status"],
                         "fail")
        checks = prove_boot.combine_boot_checks(boots)
        self.assertFalse(all(checks.values()))

    def test_gate_accepts_two_boot_pass_and_rejects_second_boot_failure(self):
        import json as _json
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            image, proof = root / "img", root / "proof.json"
            image.write_bytes(b"image")
            green = [self._boot_record_for(BOOT_LOG),
                     self._boot_record_for(BOOT_LOG)]
            receipt = {
                "status": "pass", "qemu_usb_uefi_boot_proven": True,
                "source_commit": SHA,
                "markers": prove_boot.combine_boot_markers(green),
                "boots": [{"boot": 1, "status": "pass"},
                          {"boot": 2, "status": "pass"}],
                "second_boot_proven": True,
            }
            proof.write_text(_json.dumps(receipt))
            self.assertEqual(prove_boot.gate(image, proof), 0)
            crashed = [self._boot_record_for(BOOT_LOG),
                       self._boot_record_for(BOOT_LOG + "\nsegfault")]
            receipt["markers"] = prove_boot.combine_boot_markers(crashed)
            receipt["boots"][1]["status"] = "fail"
            receipt["second_boot_proven"] = False
            proof.write_text(_json.dumps(receipt))
            self.assertEqual(prove_boot.gate(image, proof), 1)

    def test_second_boot_is_default_and_single_boot_opts_out(self):
        import inspect
        signature = inspect.signature(prove_boot.prove)
        self.assertIs(signature.parameters["second_boot"].default, True)
        self.assertIs(signature.parameters["framebuffer"].default, False)
        source = Path(prove_boot.__file__).read_text(encoding="utf-8")
        self.assertIn("--single-boot", source)
        self.assertIn("second_boot=not args.single_boot", source)
        self.assertIn("owner-usb-dev-qemu-serial-boot2.log", source)

    def test_boot_records_carry_their_own_framebuffer_annex(self):
        # With --framebuffer, each boot's record carries ITS OWN
        # capture annex (the F33 machinery, now per boot); without
        # the flag a record has no annex key at all, so single-boot
        # receipts keep the exact F33 shape.
        fb_spec = importlib.util.spec_from_file_location(
            "ordax_framebuffer_capture",
            ROOT / "tools/owner-usb-dev-image/framebuffer_capture.py")
        fb = importlib.util.module_from_spec(fb_spec)
        fb_spec.loader.exec_module(fb)
        markers = prove_boot.evaluate_markers(BOOT_LOG, SHA, {})
        timing = {"host": {}, "guest": {}, "guest_boot_last": {}}
        annex_boot1 = fb.summarize(
            "ORDAX_SURFACE_RUNTIME_HANDOFF=VERIFIED", 42.5, [])
        annex_boot2 = fb.summarize(None, None, [])
        self.assertEqual(annex_boot1["status"],
                         "anchor-observed-no-captures")
        self.assertEqual(annex_boot2["status"], "no-graphics-anchor")
        checks = prove_boot.required_checks(BOOT_LOG, SHA)
        record1 = prove_boot._boot_record(
            1, {"checks": checks, "outcome": "required-ready",
                "framebuffer": annex_boot1},
            markers, timing,
            Path("owner-usb-dev-qemu-serial.log"),
            Path("owner-usb-dev-qemu-stderr.log"))
        record2 = prove_boot._boot_record(
            2, {"checks": checks, "outcome": "required-ready",
                "framebuffer": annex_boot2},
            markers, timing,
            Path("owner-usb-dev-qemu-serial-boot2.log"),
            Path("owner-usb-dev-qemu-stderr-boot2.log"))
        self.assertEqual(record1["framebuffer"], annex_boot1)
        self.assertEqual(record2["framebuffer"], annex_boot2)
        self.assertFalse(record1["framebuffer"]["guest_health_inferred"])
        self.assertFalse(record2["framebuffer"]["guest_health_inferred"])
        self.assertEqual(record2["serial_log"],
                         "owner-usb-dev-qemu-serial-boot2.log")
        record_plain = prove_boot._boot_record(
            1, {"checks": checks, "outcome": "required-ready",
                "framebuffer": None},
            markers, timing,
            Path("owner-usb-dev-qemu-serial.log"),
            Path("owner-usb-dev-qemu-stderr.log"))
        self.assertNotIn("framebuffer", record_plain)

    def test_required_markers_pass_and_advisory_never_fakes_green(self):
        markers = prove_boot.evaluate_markers(BOOT_LOG, SHA, {})
        for name, marker in markers.items():
            if marker["required"]:
                self.assertEqual(marker["status"], "pass", name)
        # No guest evidence: subsystems are named, not passed.
        self.assertEqual(markers["network_hardware_init"]["status"], "pass")
        self.assertEqual(markers["network_broker_responds"]["status"],
                         "not_observed")
        self.assertEqual(markers["network_broker_responds"]["code"],
                         "broker-evidence-not-persisted")
        self.assertEqual(markers["clock_ntp_step"]["code"],
                         "clock-evidence-not-persisted")
        self.assertEqual(markers["git_local"]["status"], "pass")
        self.assertEqual(markers["git_remote_ls_remote"]["status"],
                         "not_observed")
        self.assertEqual(markers["mcp_agent_running"]["status"], "not_observed")
        self.assertEqual(markers["mcp_tools_list_local"]["status"],
                         "not_observed")

    def test_webkit_segfault_resolution_is_same_pid_same_boot_and_fail_closed(self):
        # Ported from the retired Creator proof (PR #2620): exact kernel
        # crash line, never infer a module from address alone.
        crash = (
            "[   80.932340] WebKitWebProces[1102]: segfault at 80 "
            "ip 00007fb3823cfb4e sp 00007fff3f494820 error 4"
        )
        good = (
            "ORDAX_OWNER_WEBKIT_EXEC_MAP=pid:1102;"
            "range:00007fb3823cf000-00007fb3823d1000;"
            "offset:00005000;module:libwebkit2gtk-4.1.so.0.21.8"
        )
        wrong_pid = good.replace("pid:1102", "pid:2202")
        expected = {
            "status": "module-attributed",
            "module": "libwebkit2gtk-4.1.so.0.21.8",
            "elf_file_offset": "0x5b4e",
            "pid": "1102",
        }
        self.assertEqual(prove_boot.webkit_crash_attribution(good + "\n" + crash), expected)
        # The advisory marker carries the same bounded attribution and
        # never upgrades the boot: with the F7 fatal-token expansion the
        # required surface check fails on the segfault token itself.
        markers = prove_boot.evaluate_markers(
            BOOT_LOG + "\n" + good + "\n" + crash, SHA, {})
        marker = markers["webkit_crash_attribution"]
        self.assertEqual(marker["status"], "classified")
        self.assertEqual(marker["code"], "webkit-crash-module-attributed")
        self.assertFalse(marker["required"])
        self.assertEqual(marker["module"], expected["module"])
        self.assertEqual(marker["elf_file_offset"], expected["elf_file_offset"])
        self.assertEqual(marker["pid"], expected["pid"])
        self.assertEqual(markers["surface_not_failed_in_window"]["status"], "fail")
        self.assertEqual(
            prove_boot.webkit_crash_attribution(good),
            {"status": "not-observed"},
        )
        self.assertEqual(
            prove_boot.evaluate_markers(BOOT_LOG, SHA, {})
            ["webkit_crash_attribution"]["status"],
            "not_observed")
        for no_match in (
            crash,
            wrong_pid + "\n" + crash,
            good.replace("00007fb3823d1000", "00007fb3823cfb4e") + "\n" + crash,
            good.replace("libwebkit2gtk-4.1.so.0.21.8",
                         "../../home/private-token") + "\n" + crash,
        ):
            self.assertEqual(
                prove_boot.webkit_crash_attribution(no_match),
                {"status": "unattributed", "reason": "matching-map-missing"},
            )
        ambiguous = (
            good + "\n" + good.replace("libwebkit2gtk-4.1.so.0.21.8",
                                       "libJavaScriptCoreGTK-4.1.so.0") + "\n" + crash
        )
        self.assertEqual(
            prove_boot.webkit_crash_attribution(ambiguous),
            {"status": "unattributed", "reason": "ambiguous-map"},
        )
        self.assertEqual(
            prove_boot.webkit_crash_attribution(good + "\n" + crash + "\n" + crash),
            {"status": "unattributed", "reason": "multiple-crashes"},
        )
        self.assertNotIn("/home/", repr(expected))
        self.assertNotIn("token", repr(expected))

    def test_real_1640_log_fails_pull_check_only_on_banner(self):
        checks = prove_boot.required_checks(SERIAL_1640, SHA_1640)
        # What the guest actually emitted passes on its own terms.
        self.assertTrue(checks["local_checkout_main_clean"])
        self.assertTrue(checks["source_commit_exact"])
        # The pull-path check fails, and its only missing input is
        # the banner line the splash branch never mirrored to serial.
        self.assertFalse(checks["ordax_pull_update_path_present"])
        with_banner = SERIAL_1640 + "\nOrdaX Development Base"
        checks = prove_boot.required_checks(with_banner, SHA_1640)
        self.assertTrue(checks["ordax_pull_update_path_present"])

    def test_missing_required_marker_fails_by_name(self):
        markers = prove_boot.evaluate_markers("nothing booted", SHA, {})
        failed = [n for n, m in markers.items()
                  if m["required"] and m["status"] == "fail"]
        self.assertIn("owner_dev_initramfs_handoff", failed)
        self.assertEqual(markers["git_local"]["status"], "not_observed")

    def test_offline_ls_remote_and_mcp_are_classified(self):
        evidence = {
            "remote_check_receipt":
                "ordax.remote-check-failure/1\tconnectivity\t128\t3\t2026-12-12T00:00:00Z\n",
            "supervisor_boot_witness": '{"stage": "git-remote-failed"}',
            "mcp_launcher_log": (
                "ordax-surface: stick MCP agent is running\n"
                "ordax-mcp-agent: lan mcp listening on 0.0.0.0:17641 "
                "(bearer <redacted> required)\n"),
        }
        markers = prove_boot.evaluate_markers(BOOT_LOG, SHA, evidence)
        self.assertEqual(markers["git_remote_ls_remote"],
                         {"status": "classified",
                          "code": "remote-check-connectivity",
                          "required": False})
        self.assertEqual(markers["mcp_agent_running"]["status"], "pass")
        # Listening is not a tools/list call; never pass without one.
        self.assertEqual(markers["mcp_tools_list_local"]["status"], "classified")

    def test_untrusted_receipt_reason_collapses_to_unknown(self):
        evidence = {"remote_check_receipt":
                    "ordax.remote-check-failure/1\t../../etc/passwd\t1\t1\tx\n"}
        markers = prove_boot.evaluate_markers(BOOT_LOG, SHA, evidence)
        self.assertEqual(markers["git_remote_ls_remote"]["code"],
                         "remote-check-unknown")

    def test_wifi_failure_and_clock_lines_classify(self):
        log = BOOT_LOG + "\nOrdaX: Wi-Fi hardware init failed; local Surface can still start."
        markers = prove_boot.evaluate_markers(log, SHA, {})
        self.assertEqual(markers["network_hardware_init"]["status"], "classified")
        log += "\nordax-surface: clock step failed; retrying after network recovery"
        markers = prove_boot.evaluate_markers(log, SHA, {})
        self.assertEqual(markers["clock_ntp_step"]["code"],
                         "ntp-step-failed-retrying")

    def test_link_and_time_sync_summaries_classify(self):
        evidence = {
            "link_state_summary": (
                "schema=ordax.link-state-summary/1\n"
                "state=no-wifi-interface\nauth_failures=0\n"
                "wpa_state=\nrfkill=clear\n"),
            "time_sync_summary": (
                "schema=ordax.time-sync-summary/1\n"
                "state=waiting-network\n"),
        }
        markers = prove_boot.evaluate_markers(BOOT_LOG, SHA, evidence)
        # Broker published state under -net none: pass for responding,
        # with the offline token named, never a connectivity claim.
        self.assertEqual(markers["network_broker_responds"],
                         {"status": "pass",
                          "code": "broker-link-state-no-wifi-interface",
                          "required": False})
        self.assertEqual(markers["clock_ntp_step"],
                         {"status": "classified",
                          "code": "ntp-waiting-network",
                          "required": False})
        evidence["time_sync_summary"] = (
            "schema=ordax.time-sync-summary/1\nstate=stepped\n")
        markers = prove_boot.evaluate_markers(BOOT_LOG, SHA, evidence)
        self.assertEqual(markers["clock_ntp_step"]["status"], "pass")
        self.assertEqual(
            prove_boot.GUEST_EVIDENCE_FILES["link_state_summary"],
            "/state/network/link-state-summary")
        self.assertEqual(
            prove_boot.GUEST_EVIDENCE_FILES["time_sync_summary"],
            "/state/ordax/native-state/time-sync-summary")

    def test_untrusted_summary_tokens_collapse_to_invalid(self):
        evidence = {
            "link_state_summary":
                "schema=ordax.link-state-summary/1\nstate=../../etc/passwd\n",
            "time_sync_summary": "schema=other/9\nstate=stepped\n",
        }
        markers = prove_boot.evaluate_markers(BOOT_LOG, SHA, evidence)
        self.assertEqual(markers["network_broker_responds"]["code"],
                         "broker-link-state-summary-invalid")
        self.assertEqual(markers["clock_ntp_step"]["code"],
                         "time-sync-summary-invalid")
        self.assertNotIn("passwd", str(markers))

    def test_mcp_key_absent_is_classified_not_pass(self):
        evidence = {"mcp_launcher_log":
                    "ordax-surface: stick MCP key absent; agent stays off\n"}
        markers = prove_boot.evaluate_markers(BOOT_LOG, SHA, evidence)
        self.assertEqual(markers["mcp_agent_running"]["code"],
                         "mcp-key-absent-agent-off")

    @unittest.skipUnless(shutil.which("debugfs") and shutil.which("mkfs.ext4"),
                         "debugfs/mkfs.ext4 unavailable")
    def test_guest_evidence_inspection_reads_logs_not_secrets(self):
        with tempfile.TemporaryDirectory() as temp:
            work = Path(temp)
            partition = work / "part.img"
            with partition.open("xb") as handle:
                handle.truncate(64 * 1024 * 1024)
            subprocess.run(["mkfs.ext4", "-q", "-F", str(partition)], check=True)
            log_file = work / "launcher.log"
            log_file.write_text("ordax-surface: stick MCP agent is running\n")
            link_file = work / "link-state-summary"
            link_file.write_text(
                "schema=ordax.link-state-summary/1\nstate=disconnected\n")
            sync_file = work / "time-sync-summary"
            sync_file.write_text(
                "schema=ordax.time-sync-summary/1\nstate=waiting-network\n")
            for command in (
                "mkdir /state", "mkdir /state/ordax", "mkdir /state/ordax/mcp",
                "mkdir /state/network", "mkdir /state/ordax/native-state",
                f"write {log_file} /state/ordax/mcp/launcher.log",
                f"write {link_file} /state/network/link-state-summary",
                f"write {sync_file} /state/ordax/native-state/time-sync-summary",
            ):
                subprocess.run(["debugfs", "-w", "-R", command, str(partition)],
                               check=True, capture_output=True)
            offset = 1024 * 1024
            disk = work / "disk.img"
            with disk.open("xb") as handle:
                handle.truncate(offset + partition.stat().st_size)
            with partition.open("rb") as src, disk.open("r+b") as dst:
                dst.seek(offset)
                shutil.copyfileobj(src, dst)
            evidence = prove_boot.inspect_guest_evidence(disk, work, offset)
            self.assertIn("stick MCP agent is running",
                          evidence["mcp_launcher_log"])
            self.assertIn("state=disconnected",
                          evidence["link_state_summary"])
            self.assertIn("state=waiting-network",
                          evidence["time_sync_summary"])
            self.assertIsNone(evidence["remote_check_receipt"])
            self.assertFalse(evidence["saved_wifi_config_present"])
            # Evidence map never carries secret-bearing paths.
            self.assertNotIn("key", " ".join(evidence))

class ProveBootCrashCoreTests(unittest.TestCase):
    """Crash cores (issue #2613): bounded rescue from the disposable
    disk, named in the receipt; absent cores change nothing."""

    def _disk_with_crash_files(self, work: Path,
                               files: dict[str, bytes]) -> tuple[Path, int]:
        partition = work / "part.img"
        with partition.open("xb") as handle:
            handle.truncate(64 * 1024 * 1024)
        subprocess.run(["mkfs.ext4", "-q", "-F", str(partition)], check=True)
        commands = ["mkdir /state", "mkdir /state/ordax",
                    "mkdir /state/ordax/crash"]
        for name, data in files.items():
            host_file = work / f"host-{name}"
            host_file.write_bytes(data)
            commands.append(
                f"write {host_file} /state/ordax/crash/{name}")
        for command in commands:
            subprocess.run(["debugfs", "-w", "-R", command, str(partition)],
                           check=True, capture_output=True)
        offset = 1024 * 1024
        disk = work / "disk.img"
        with disk.open("xb") as handle:
            handle.truncate(offset + partition.stat().st_size)
        with partition.open("rb") as src, disk.open("r+b") as dst:
            dst.seek(offset)
            shutil.copyfileobj(src, dst)
        return disk, offset

    @unittest.skipUnless(shutil.which("debugfs") and shutil.which("mkfs.ext4"),
                         "debugfs/mkfs.ext4 unavailable")
    def test_core_extracted_and_named_with_hash(self):
        import hashlib as _hashlib
        payload = b"CORE-DATA-" + bytes(range(256)) * 4
        with tempfile.TemporaryDirectory() as temp:
            work = Path(temp)
            disk, offset = self._disk_with_crash_files(work, {
                "core-4242": payload,
                # Decoys: guest-controlled names outside the exact
                # core-<pid> shape must never be extracted.
                "core-abc": b"decoy",
                "notes.txt": b"decoy",
            })
            dest = work / "out" / "crash-cores"
            block = prove_boot.extract_guest_crash_cores(
                disk, work, offset, dest)
            self.assertIsNotNone(block)
            self.assertEqual(block["directory"], "/state/ordax/crash")
            self.assertEqual(len(block["cores"]), 1)
            core = block["cores"][0]
            self.assertEqual(core["file"], "crash-cores/core-4242")
            self.assertEqual(core["guest_path"],
                             "/state/ordax/crash/core-4242")
            self.assertEqual(core["guest_size_bytes"], len(payload))
            self.assertEqual(core["size_bytes"], len(payload))
            self.assertFalse(core["truncated"])
            self.assertEqual(core["sha256"],
                             _hashlib.sha256(payload).hexdigest())
            self.assertEqual((dest / "core-4242").read_bytes(), payload)

    @unittest.skipUnless(shutil.which("debugfs") and shutil.which("mkfs.ext4"),
                         "debugfs/mkfs.ext4 unavailable")
    def test_no_core_returns_none_and_creates_nothing(self):
        with tempfile.TemporaryDirectory() as temp:
            work = Path(temp)
            disk, offset = self._disk_with_crash_files(work, {})
            dest = work / "out" / "crash-cores"
            self.assertIsNone(prove_boot.extract_guest_crash_cores(
                disk, work, offset, dest))
            self.assertFalse(dest.exists())

    @unittest.skipUnless(shutil.which("debugfs") and shutil.which("mkfs.ext4"),
                         "debugfs/mkfs.ext4 unavailable")
    def test_oversized_core_is_truncated_and_named(self):
        import hashlib as _hashlib
        payload = bytes(range(256)) * 16
        original = prove_boot.MAX_CORE_BYTES
        prove_boot.MAX_CORE_BYTES = 1024
        self.addCleanup(setattr, prove_boot, "MAX_CORE_BYTES", original)
        with tempfile.TemporaryDirectory() as temp:
            work = Path(temp)
            disk, offset = self._disk_with_crash_files(
                work, {"core-7": payload})
            dest = work / "out" / "crash-cores"
            block = prove_boot.extract_guest_crash_cores(
                disk, work, offset, dest)
            self.assertIsNotNone(block)
            core = block["cores"][0]
            self.assertEqual(core["guest_size_bytes"], len(payload))
            self.assertEqual(core["size_bytes"], 1024)
            self.assertTrue(core["truncated"])
            self.assertEqual(core["sha256"],
                             _hashlib.sha256(payload[:1024]).hexdigest())
            self.assertEqual((dest / "core-7").read_bytes(), payload[:1024])

    def test_failure_receipt_names_cores_from_boot_record(self):
        import json as _json
        cores = {"directory": "/state/ordax/crash", "cores": [{
            "file": "crash-cores/core-4242",
            "guest_path": "/state/ordax/crash/core-4242",
            "guest_size_bytes": 10, "size_bytes": 10,
            "sha256": "0" * 64, "truncated": False}]}
        record = {"boot": 1, "status": "fail", "crash_cores": cores}
        original = prove_boot.prove

        def fake_prove(*args, **kwargs):
            raise prove_boot.ProofError(
                "boom", code="required-markers-missing", boots=[record])

        prove_boot.prove = fake_prove
        self.addCleanup(setattr, prove_boot, "prove", original)
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            out = root / "proof.json"
            rc = prove_boot.main([
                "--image", str(root / "x.img"),
                "--receipt", str(root / "x.json"),
                "--source-commit", SHA, "--out", str(out)])
            self.assertEqual(rc, 1)
            failed = _json.loads(out.read_text())
            self.assertEqual(failed["boots"][0]["crash_cores"], cores)


class ProveBootTimingAndGateTests(unittest.TestCase):
    TIMING = (
        "ordax.boot-timing/1\n"
        "initramfs_start\t1.20\nusb_discovered\t3.45\n"
        "root_mounted\t4.00\nsurface_runtime_ready\t9.5\n"
        "initramfs_handoff\t9.75\ndev_init_start\t9.80\n"
        "rootfs_selected\t10.10\ncheckout_verified\t11.00\n"
        "network_hardware_init\t11.40\nsurface_handoff\t11.50\n"
        f"complete\tfast-graphical\t{SHA}\t1792515039\n")

    def test_surface_launch_and_survival_are_required(self):
        markers = prove_boot.evaluate_markers(BOOT_LOG, SHA, {})
        self.assertEqual(markers["surface_launch_started"]["status"], "pass")
        self.assertTrue(markers["surface_launch_started"]["required"])
        self.assertEqual(markers["surface_not_failed_in_window"]["status"],
                         "pass")
        for suffix in ("\nOrdaX: Surface falhou; checkout preservado.",
                       "\nOrdaX: sessao grafica encerrada; manutencao disponivel."):
            markers = prove_boot.evaluate_markers(BOOT_LOG + suffix, SHA, {})
            self.assertEqual(
                markers["surface_not_failed_in_window"]["status"], "fail")
        markers = prove_boot.evaluate_markers(
            BOOT_LOG.replace("iniciando a Surface local", "aguardando"),
            SHA, {})
        self.assertEqual(markers["surface_launch_started"]["status"], "fail")

    def test_guest_boot_timing_parsed_bounded_and_honest(self):
        timing = prove_boot.parse_boot_timing(self.TIMING)
        self.assertEqual(timing["state"], "complete")
        self.assertEqual(timing["mode"], "fast-graphical")
        self.assertEqual(timing["stages_ms"]["initramfs_start"], 1200)
        self.assertEqual(timing["stages_ms"]["surface_handoff"], 11500)
        self.assertEqual(timing["elapsed_to_last_stage_ms"], 11500)
        incomplete = prove_boot.parse_boot_timing(
            "ordax.boot-timing/1\ninitramfs_start\t1.00\nroot_mounted\t2.00\n")
        self.assertEqual(incomplete["state"], "incomplete")
        self.assertNotIn("mode", incomplete)
        self.assertEqual(prove_boot.parse_boot_timing(None)["state"],
                         "unavailable")
        for bad in (
                "ordax.boot-timing/1\nsecret_stage\t1.00\n",
                "ordax.boot-timing/1\nroot_mounted\t2.00\nusb_discovered\t1.00\n",
                "ordax.boot-timing/1\nroot_mounted\t999999.00\n",
                "other/9\nroot_mounted\t2.00\n",
                "ordax.boot-timing/1\n" + "root_mounted\t2.00\n" * 40,
                f"ordax.boot-timing/1\ncomplete\tevil\t{SHA}\t1\n"):
            parsed = prove_boot.parse_boot_timing(bad)
            self.assertEqual(parsed["state"], "invalid", bad)
            self.assertNotIn("secret", str(parsed))
        last = prove_boot.parse_boot_last(f"fast-graphical\t{SHA}\t1792515039\n")
        self.assertEqual(last["state"], "recorded")
        self.assertEqual(prove_boot.parse_boot_last("evil\tSECRET\t1\n"),
                         {"state": "invalid"})

    def test_gate_fails_only_when_image_present_and_unproven(self):
        import json as _json
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            image, proof, summary = (root / "img", root / "proof.json",
                                     root / "summary.md")
            # Dispatch without an assembled image: named skip, no failure.
            self.assertEqual(prove_boot.gate(image, proof, summary), 0)
            image.write_bytes(b"image")
            # Image present, proof missing: fail.
            self.assertEqual(prove_boot.gate(image, proof, summary), 1)
            markers = prove_boot.evaluate_markers(BOOT_LOG, SHA, {})
            good = {"status": "pass", "qemu_usb_uefi_boot_proven": True,
                    "source_commit": SHA, "markers": markers,
                    "boot_timing": {
                        "host": {"required_ready_seconds": 42.5,
                                 "outcome": "required-ready"},
                        "guest": prove_boot.parse_boot_timing(self.TIMING)}}
            proof.write_text(_json.dumps(good))
            self.assertEqual(prove_boot.gate(image, proof, summary), 0)
            text = summary.read_text()
            self.assertIn("42.5s", text)
            self.assertIn("surface_handoff=11500ms", text)
            self.assertIn("surface_launch_started", text)
            # Fake-green shapes all fail: status pass without proof flag,
            # and proof flag with a failed required marker.
            for mutated in (
                    {**good, "qemu_usb_uefi_boot_proven": False},
                    {**good, "status": "fail"},
                    {**good, "markers": {
                        **markers,
                        "surface_launch_started": {
                            "status": "fail", "code": "marker-missing",
                            "required": True}}}):
                proof.write_text(_json.dumps(mutated))
                self.assertEqual(prove_boot.gate(image, proof, summary), 1)

    def test_failure_receipt_is_always_structured(self):
        import json as _json
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            out = root / "proof.json"
            rc = prove_boot.main([
                "--image", str(root / "missing.img"),
                "--receipt", str(root / "missing.json"),
                "--source-commit", SHA, "--out", str(out)])
            self.assertEqual(rc, 1)
            failed = _json.loads(out.read_text())
            self.assertEqual(failed["status"], "fail")
            self.assertEqual(failed["code"], "image-verification-failed")
            self.assertFalse(failed["qemu_usb_uefi_boot_proven"])
            required = [m for m in failed["markers"].values() if m["required"]]
            self.assertTrue(required)
            self.assertTrue(all(m["status"] == "fail" for m in required))
            self.assertTrue(all(
                m["code"] == "image-verification-failed" for m in required))
            self.assertEqual(failed["boot_timing"]["host"]["outcome"],
                             "not-started")
            self.assertFalse(any(failed["checks"].values()))

    def test_workflow_gate_runs_after_upload_and_publishes(self):
        workflow = (ROOT / ".github/workflows/dev-base-channel.yml").read_text(
            encoding="utf-8")
        self.assertNotIn("(advisory)", workflow)
        proof_at = workflow.index("Prove disposable USB UEFI boot")
        upload_at = workflow.index("Upload Owner USB Dev image")
        gate_at = workflow.index("Gate on QEMU boot proof and publish result")
        self.assertLess(proof_at, upload_at)
        self.assertLess(upload_at, gate_at)
        self.assertIn("prove_boot.py gate", workflow)
        self.assertIn("GITHUB_STEP_SUMMARY", workflow)
        self.assertIn("steps.owner-image.outputs.present == 'true'", workflow)


class ProveBootAcpiShutdownWiringTests(unittest.TestCase):
    """The F55 wiring: the gate must require the ACPI/ext4 proof.

    guest_shutdown.py's machinery has its own suite
    (test_prove_boot_shutdown); these five tests pin the WIRING in
    prove_boot.py -- the required marker's effect on gate(), the
    defaults and the named opt-out, the failure receipt's shutdown
    block, and the per-boot placement of the ext4 check.
    """

    def _receipt_with_shutdown_marker(self, marker, shutdown=None):
        markers = prove_boot.evaluate_markers(BOOT_LOG, SHA, {})
        markers["acpi_shutdown_ext4_clean"] = marker
        receipt = {"status": "pass",
                   "qemu_usb_uefi_boot_proven": True,
                   "source_commit": SHA, "markers": markers}
        if shutdown is not None:
            receipt["shutdown"] = shutdown
        return receipt

    def test_gate_rejects_receipt_with_terminate_boot_end(self):
        import json as _json
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            image, proof = root / "img", root / "proof.json"
            image.write_bytes(b"image")
            receipt = self._receipt_with_shutdown_marker(
                {"status": "fail", "code": "boot-end-harness-terminate",
                 "required": True},
                shutdown={"attempted": True,
                          "boot_end": "harness-terminate",
                          "clean_shutdown_proven": False,
                          "ext4": {"state": "clean"}})
            proof.write_text(_json.dumps(receipt))
            self.assertEqual(prove_boot.gate(image, proof), 1)

    def test_gate_accepts_acpi_clean_receipt(self):
        import json as _json
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            image, proof = root / "img", root / "proof.json"
            image.write_bytes(b"image")
            receipt = self._receipt_with_shutdown_marker(
                {"status": "pass", "code": "acpi-shutdown-ext4-clean",
                 "required": True},
                shutdown={"attempted": True, "boot_end": "acpi-clean",
                          "clean_shutdown_proven": True,
                          "ext4": {"state": "clean"}})
            proof.write_text(_json.dumps(receipt))
            self.assertEqual(prove_boot.gate(image, proof), 0)

    def test_acpi_shutdown_is_default_and_opt_out_exists(self):
        import inspect
        signature = inspect.signature(prove_boot.prove)
        self.assertIs(signature.parameters["acpi_shutdown"].default, True)
        self.assertEqual(
            signature.parameters["powerdown_deadline_seconds"].default, 60)
        source = Path(prove_boot.__file__).read_text(encoding="utf-8")
        self.assertIn("--no-acpi-shutdown", source)
        self.assertIn("acpi_shutdown=not args.no_acpi_shutdown", source)

    def test_failure_receipt_carries_shutdown_block(self):
        import json as _json
        block = {"attempted": True, "method": "qmp-system-powerdown",
                 "boot_end": "harness-terminate",
                 "clean_shutdown_proven": False,
                 "ext4": {"state": "clean", "code": "ext4-clean"}}
        original = prove_boot.prove

        def fake_prove(*args, **kwargs):
            raise prove_boot.ProofError(
                "boom", code="shutdown-not-clean", shutdown=block)

        prove_boot.prove = fake_prove
        self.addCleanup(setattr, prove_boot, "prove", original)
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            out = root / "proof.json"
            rc = prove_boot.main([
                "--image", str(root / "x.img"),
                "--receipt", str(root / "x.json"),
                "--source-commit", SHA, "--out", str(out)])
            self.assertEqual(rc, 1)
            failed = _json.loads(out.read_text())
            self.assertEqual(failed["code"], "shutdown-not-clean")
            self.assertEqual(failed["shutdown"], block)

    def test_ext4_check_runs_per_boot(self):
        # Source pinning, in the F31 style: the ext4 verdict must be
        # taken inside the boot loop (each boot judged on the disk
        # as THAT boot left it), not once after the loop -- a later
        # boot's journal replay would launder an earlier boot's
        # dirty ending.
        import inspect
        source = inspect.getsource(prove_boot.prove)
        loop_at = source.index("for index in range")
        inspect_at = source.index("inspect_disk_ext4_clean")
        combine_at = source.index(
            "markers = combine_boot_markers(boot_records)")
        self.assertLess(loop_at, inspect_at)
        self.assertLess(inspect_at, combine_at)


if __name__ == "__main__":
    unittest.main()
