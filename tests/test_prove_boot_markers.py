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


if __name__ == "__main__":
    unittest.main()
