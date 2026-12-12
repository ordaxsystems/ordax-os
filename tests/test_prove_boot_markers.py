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
])


class ProveBootMarkerTests(unittest.TestCase):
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


if __name__ == "__main__":
    unittest.main()
