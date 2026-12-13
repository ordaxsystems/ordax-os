#!/usr/bin/env python3
"""Regress the guided-recovery QEMU proof harness (issue #2005).

The harness itself (bootstrap/initramfs/prove_guided_recovery_qemu.py)
boots the real fixed initramfs in QEMU; that run belongs to CI. These
tests pin everything that can be pinned without QEMU: the named
corruption is byte-exact and host-verifiable against real e2fsprogs
tools, the GPT assembly round-trips, the serial verdicts are exact
(including the anti-false-positive cases), and the failure receipt
follows the bounded F40 pattern.
"""

from __future__ import annotations

import argparse
import importlib.util
import json
from pathlib import Path
import re
import shutil
import socket
import struct
import tempfile
import threading
import unittest
import uuid

ROOT = Path(__file__).resolve().parents[1]
SCRIPT = ROOT / "bootstrap/initramfs/prove_guided_recovery_qemu.py"


def load_harness():
    spec = importlib.util.spec_from_file_location(
        "ordax_prove_guided_recovery_qemu", SCRIPT)
    module = importlib.util.module_from_spec(spec)
    assert spec.loader is not None
    spec.loader.exec_module(module)
    return module


proof = load_harness()
COMMIT = "9f2b13924605b135f1d4c8a88f0381e771455c22"

# A serial log in which every required event happened, in order,
# using the verbatim strings of init's rescue() and the embedded
# guided-recovery flow's gr_fail output.
PASS_LOG = "\n".join([
    "[    3.210000] EXT4-fs (sda2): mounted filesystem failed",
    "[    3.210500] EXT4-fs (sda2): group descriptor checksum for group 0 failed",
    "ordax-initramfs: recuperacao local (sem reparo automatico do sistema de "
    "arquivos): ORDAX USB identified, but ext4 read-only probe failed; "
    "offline filesystem repair required",
    "OrdaX recuperacao guiada: FALHA no estado detectado: "
    "ORDAX_GR_BACKUP_DIR nao definido",
    "OrdaX recuperacao guiada: nada foi escrito no dispositivo danificado "
    "nem ativado.",
    "ordax-initramfs: recuperacao guiada encerrou sem concluir; "
    "shell de manutencao.",
    "",
])


class SerialVerdictTests(unittest.TestCase):
    def test_complete_evidence_passes_every_check(self) -> None:
        checks = proof.evaluate_serial(PASS_LOG)
        self.assertTrue(all(checks.values()), checks)

    def test_device_not_found_rescue_is_not_the_scenario(self) -> None:
        # Anti-false-positive: a rescue reached because discovery
        # found no disk must NOT satisfy the probe-failure check.
        log = PASS_LOG.replace(
            "ORDAX USB identified, but ext4 read-only probe failed; "
            "offline filesystem repair required",
            "owner-development USB root not found on exactly one "
            "removable ORDAX/ORDAX-ESP device")
        checks = proof.evaluate_serial(log)
        self.assertFalse(checks["rescue_reached_for_failed_ext4_probe"])

    def test_missing_kernel_corruption_line_fails(self) -> None:
        log = "\n".join(
            line for line in PASS_LOG.splitlines()
            if "EXT4-fs" not in line)
        checks = proof.evaluate_serial(log)
        self.assertFalse(checks["guest_named_metadata_corruption"])
        self.assertTrue(checks["rescue_reached_for_failed_ext4_probe"])

    def test_flow_that_reached_readback_is_not_failed_closed(self) -> None:
        log = PASS_LOG + (
            "OrdaX recuperacao guiada: estado readback-ok. "
            "Release verificada.\n")
        checks = proof.evaluate_serial(log)
        self.assertFalse(checks["guided_flow_claimed_no_completion"])

    def test_wrong_missing_input_is_not_the_named_failure(self) -> None:
        log = PASS_LOG.replace(
            "ORDAX_GR_BACKUP_DIR nao definido",
            "ORDAX_GR_BUNDLE_DIR nao definido")
        checks = proof.evaluate_serial(log)
        self.assertTrue(checks["embedded_guided_flow_executed"])
        self.assertFalse(checks["guided_flow_failed_closed_at_detectado"])

    def test_empty_log_fails_everything(self) -> None:
        checks = proof.evaluate_serial("")
        self.assertFalse(any(
            value for name, value in checks.items()
            if name != "guided_flow_claimed_no_completion"))


class QemuCommandTests(unittest.TestCase):
    def test_command_boots_fixed_initramfs_with_guided_token(self) -> None:
        with tempfile.TemporaryDirectory() as temp:
            work = Path(temp)
            command = proof.build_qemu_command(
                work / "kernel", work / "initramfs.cpio.gz",
                work / "disk.img", work / "serial.log")
            joined = " ".join(command)
            self.assertIn("ordax.distribution_profile=owner-development",
                          joined)
            self.assertIn("ordax.recovery=guided", joined)
            self.assertIn("rdinit=/init", joined)
            # The recovery-mode token would take the enter_recovery()
            # path instead of the rescue() path under proof.
            self.assertNotIn("ordax.mode=recovery", joined)
            self.assertIn("usb-storage,drive=ordaxusb", joined)
            self.assertIn("removable=on", joined)
            self.assertIn("-net", command)
            self.assertEqual(
                command[command.index("-net") + 1], "none")


class GptAssemblyTests(unittest.TestCase):
    def test_two_partition_gpt_round_trips(self) -> None:
        with tempfile.TemporaryDirectory() as temp:
            work = Path(temp)
            esp = work / "esp.img"
            ordax = work / "ordax.img"
            # Sparse sources with a signature block: the assembly is
            # exercised at full size without writing 128 MiB of data.
            for path, signature in ((esp, b"E"), (ordax, b"O")):
                with path.open("wb") as handle:
                    handle.truncate(
                        proof.ESP_BYTES if path is esp
                        else proof.ORDAX_BYTES)
                    handle.seek(0)
                    handle.write(signature * 4096)
            disk = work / "disk.img"
            layout = proof.assemble_gpt_disk(disk, esp, ordax, COMMIT)

            blob = disk.read_bytes()
            self.assertEqual(blob[510:512], b"\x55\xaa")
            self.assertEqual(blob[450], 0xEE)
            header = blob[512:512 + 92]
            self.assertEqual(header[0:8], b"EFI PART")
            entries = blob[1024:1024 + 2 * 128]
            esp_type = uuid.UUID(proof.ESP_TYPE_GUID).bytes_le
            linux_type = uuid.UUID(proof.LINUX_FS_TYPE_GUID).bytes_le
            self.assertEqual(entries[0:16], esp_type)
            self.assertEqual(entries[128:144], linux_type)
            esp_start = struct.unpack_from("<Q", entries, 32)[0]
            ordax_start = struct.unpack_from("<Q", entries, 128 + 32)[0]
            self.assertEqual(esp_start, layout["esp"]["start_lba"])
            self.assertEqual(ordax_start, layout["ordax"]["start_lba"])
            # Partition regions carry the source images byte for byte.
            esp_off = layout["esp"]["offset_bytes"]
            ordax_off = layout["ordax"]["offset_bytes"]
            self.assertEqual(
                blob[esp_off:esp_off + 4096], b"E" * 4096)
            self.assertEqual(
                blob[ordax_off:ordax_off + 4096], b"O" * 4096)
            self.assertEqual(
                proof.sha256_region(disk, ordax_off, proof.ORDAX_BYTES),
                proof.sha256_region(ordax, 0, proof.ORDAX_BYTES))


@unittest.skipUnless(
    all(shutil.which(tool) for tool in ("mke2fs", "blkid", "dumpe2fs",
                                        "debugfs")),
    "e2fsprogs tools unavailable")
class NamedCorruptionTests(unittest.TestCase):
    def test_gdesc0_checksum_flip_is_named_and_host_verifiable(self) -> None:
        with tempfile.TemporaryDirectory() as temp:
            image = Path(temp) / "ordax.img"
            proof.build_ordax_partition_image(image, 32 * 1024 * 1024)
            clean = proof.capture(["blkid", "-p", "-o", "export",
                                   str(image)])
            self.assertIn("LABEL=ORDAX", clean)
            self.assertIn("TYPE=ext4", clean)

            descriptor = proof.apply_named_corruption(
                image, "gdesc0-checksum-flip")
            self.assertEqual(descriptor["name"], "gdesc0-checksum-flip")
            self.assertEqual(
                descriptor["offset_bytes_in_partition"],
                proof.EXT4_BLOCK_SIZE + proof.GDESC_CHECKSUM_OFFSET)
            original = int(descriptor["original_value"], 16)
            corrupted = int(descriptor["corrupted_value"], 16)
            self.assertEqual(corrupted, original ^ 0xFFFF)

            evidence = proof.verify_named_corruption(image, descriptor)
            self.assertEqual(evidence["blkid_label"], "ORDAX")
            self.assertEqual(evidence["blkid_type"], "ext4")
            self.assertNotEqual(
                evidence["dumpe2fs_group0_stored_checksum"],
                evidence["dumpe2fs_group0_expected_checksum"])
            self.assertEqual(
                evidence["dumpe2fs_group0_stored_checksum"],
                descriptor["corrupted_value"])

    def test_unknown_corruption_name_is_refused(self) -> None:
        with tempfile.TemporaryDirectory() as temp:
            image = Path(temp) / "ordax.img"
            proof.build_ordax_partition_image(image, 32 * 1024 * 1024)
            with self.assertRaises(proof.ProofError):
                proof.apply_named_corruption(image, "random-bytes")

    def test_verification_refuses_an_uncorrupted_image(self) -> None:
        with tempfile.TemporaryDirectory() as temp:
            image = Path(temp) / "ordax.img"
            proof.build_ordax_partition_image(image, 32 * 1024 * 1024)
            descriptor = {
                "name": "gdesc0-checksum-flip",
                "corrupted_value": "0x0000",
            }
            with self.assertRaises(proof.ProofError):
                proof.verify_named_corruption(image, descriptor)


class FailureDiagnosticsTests(unittest.TestCase):
    def test_failure_receipt_is_bounded_and_preserves_serial(self) -> None:
        with tempfile.TemporaryDirectory() as temp:
            work = Path(temp) / "work"
            work.mkdir()
            out = Path(temp) / "receipts" / "proof.json"
            serial = work / "serial.log"
            serial.write_text(
                "\n".join(f"line {i}" for i in range(400)) + "\n",
                encoding="utf-8")
            (work / "serial.log.stderr").write_text(
                "qemu stderr\n", encoding="utf-8")
            proof.preserve_failure_diagnostics(
                work, out, phase="boot",
                exc=proof.ProofError("synthetic failure"),
                source_commit=COMMIT,
                checks={"rescue_reached_for_failed_ext4_probe": False})
            receipt = json.loads(out.read_text(encoding="utf-8"))
            self.assertEqual(receipt["$schema"], proof.FAILURE_SCHEMA)
            self.assertEqual(receipt["status"], "fail")
            self.assertEqual(receipt["phase"], "boot")
            tail = receipt["serial_logs"]["serial.log"].splitlines()
            self.assertEqual(len(tail), proof.SERIAL_TAIL_LINES)
            self.assertEqual(tail[-1], "line 399")
            self.assertTrue((out.parent / "serial.log").is_file())
            self.assertTrue((out.parent / "serial.log.stderr").is_file())
            self.assertIn("serial.log", receipt["preserved_files"])


# ---------------------------------------------------------------------------
# Slices (3) and (4): field kit, serial driver, power loss.
# ---------------------------------------------------------------------------

def _audit_text(*states: str) -> str:
    return "".join(
        f"2026-01-01T00:00:0{i}Z state={state} detail=x\n"
        for i, state in enumerate(states))


OPERATOR_LOG = "\n".join([
    PASS_LOG,
    "sh: can't access tty; job control turned off",
    "OrdaX recuperacao guiada: estado detectado (dispositivo "
    "/dev/sda2 identificado).",
    "OrdaX recuperacao guiada: estado diagnosticado (somente leitura).",
    "OrdaX recuperacao guiada: estado backup-verificado (sha256 "
    "aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa).",
    "OrdaX recuperacao guiada: CONSENTIMENTO NECESSARIO",
    "OrdaX recuperacao guiada: estado consentido (registrado em "
    "auditoria).",
    "OrdaX recuperacao guiada: estado materializado em "
    "/backup/materialized.",
    "OrdaX recuperacao guiada: estado readback-ok. Release "
    "verificada em /backup/materialized/releases/" + COMMIT + " "
    "(sem ativacao).",
    "",
])


class BlkidParsingTests(unittest.TestCase):
    def test_labels_map_to_devices(self) -> None:
        output = "\n".join([
            '/dev/sda1: LABEL="ORDAX-ESP" TYPE="vfat"',
            '/dev/sda2: LABEL="ORDAX" TYPE="ext4"',
            '/dev/sdb1: LABEL="ORDAX-KIT" TYPE="vfat"',
            '/dev/sdb2: LABEL="ORDAX-BACKUP" TYPE="ext4"',
            "/dev/sdc1: TYPE=\"ext4\"",
            "garbage line",
        ])
        devices = proof.parse_blkid_labels(output)
        self.assertEqual(devices["ORDAX-KIT"], "/dev/sdb1")
        self.assertEqual(devices["ORDAX-BACKUP"], "/dev/sdb2")
        self.assertEqual(devices["ORDAX"], "/dev/sda2")
        self.assertNotIn("ext4", devices)


class FieldKitSerialEvaluationTests(unittest.TestCase):
    def test_operator_run_to_readback_passes(self) -> None:
        checks = proof.evaluate_field_kit_serial(OPERATOR_LOG)
        self.assertTrue(all(checks.values()), checks)

    def test_states_out_of_order_fail(self) -> None:
        log = OPERATOR_LOG.replace(
            "estado consentido (registrado em auditoria).",
            "estado materializado em /backup/materialized.")
        checks = proof.evaluate_field_kit_serial(log)
        self.assertFalse(checks["operator_flow_states_in_order"])
        self.assertFalse(checks["operator_flow_reached_readback"])

    def test_failure_after_anchor_fails(self) -> None:
        log = OPERATOR_LOG + (
            "OrdaX recuperacao guiada: FALHA no estado readback-ok: "
            "envelope materializado diverge\n")
        checks = proof.evaluate_field_kit_serial(log)
        self.assertFalse(checks["operator_flow_claimed_no_failure"])
        self.assertFalse(checks["operator_flow_reached_readback"])

    def test_missing_readback_fails(self) -> None:
        log = "\n".join(
            line for line in OPERATOR_LOG.splitlines()
            if "readback-ok" not in line)
        checks = proof.evaluate_field_kit_serial(log)
        self.assertFalse(checks["operator_flow_reached_readback"])


class KitGptAssemblyTests(unittest.TestCase):
    def test_kit_gpt_round_trips(self) -> None:
        with tempfile.TemporaryDirectory() as temp:
            work = Path(temp)
            kit = work / "kit.img"
            backup = work / "backup.img"
            for path, signature, size in (
                (kit, b"K", proof.KIT_BYTES),
                (backup, b"B", proof.BACKUP_BYTES),
            ):
                with path.open("wb") as handle:
                    handle.truncate(size)
                    handle.seek(0)
                    handle.write(signature * 4096)
            disk = work / "kit-disk.img"
            layout = proof.assemble_kit_disk(disk, kit, backup, COMMIT)
            blob = disk.read_bytes()
            self.assertEqual(blob[510:512], b"\x55\xaa")
            entries = blob[1024:1024 + 2 * 128]
            self.assertEqual(
                entries[0:16],
                uuid.UUID(proof.ESP_TYPE_GUID).bytes_le)
            self.assertEqual(
                entries[128:144],
                uuid.UUID(proof.LINUX_FS_TYPE_GUID).bytes_le)
            kit_off = layout["kit"]["offset_bytes"]
            backup_off = layout["backup"]["offset_bytes"]
            self.assertEqual(blob[kit_off:kit_off + 4096], b"K" * 4096)
            self.assertEqual(
                blob[backup_off:backup_off + 4096], b"B" * 4096)
            self.assertGreater(
                layout["backup"]["start_lba"],
                layout["kit"]["start_lba"])


def _kit_args(work: Path, **overrides) -> argparse.Namespace:
    bundle = work / "bundle"
    bundle.mkdir(exist_ok=True)
    (bundle / "release-envelope.json").write_text(
        "{}\n", encoding="utf-8")
    (bundle / "release-manifest.json").write_text(
        "{}\n", encoding="utf-8")
    agent = work / "ordax-release-agent"
    agent.write_bytes(b"\x7fELF fake agent bytes for shape checks")
    trust = work / "release-ed25519.json"
    trust.write_text("{}\n", encoding="utf-8")
    diagnose = work / "ordax-diagnose"
    diagnose.write_text("#!/bin/sh\n", encoding="utf-8")
    values = dict(
        kit_bundle_dir=str(bundle), kit_agent=str(agent),
        kit_trust=str(trust), kit_diagnose=str(diagnose),
        kit_expected_commit=COMMIT)
    values.update(overrides)
    return argparse.Namespace(**values)


class KitInputValidationTests(unittest.TestCase):
    def test_missing_inputs_fail_closed_naming_the_blocker(self) -> None:
        args = argparse.Namespace(
            kit_bundle_dir=None, kit_agent=None, kit_trust=None,
            kit_diagnose=None, kit_expected_commit=None)
        with self.assertRaises(proof.ProofError) as caught:
            proof.require_kit_inputs(args)
        self.assertIn("never fabricates a bundle", str(caught.exception))
        self.assertIn("--kit-agent", str(caught.exception))

    def test_bundle_without_manifest_is_refused(self) -> None:
        with tempfile.TemporaryDirectory() as temp:
            work = Path(temp)
            args = _kit_args(work)
            Path(args.kit_bundle_dir, "release-manifest.json").unlink()
            with self.assertRaises(proof.ProofError):
                proof.require_kit_inputs(args)

    def test_bad_expected_commit_is_refused(self) -> None:
        with tempfile.TemporaryDirectory() as temp:
            args = _kit_args(Path(temp), kit_expected_commit="XYZ")
            with self.assertRaises(proof.ProofError):
                proof.require_kit_inputs(args)

    def test_complete_inputs_yield_a_hashed_descriptor(self) -> None:
        with tempfile.TemporaryDirectory() as temp:
            work = Path(temp)
            args = _kit_args(work)
            descriptor = proof.require_kit_inputs(args)
            self.assertEqual(descriptor["expected_commit"], COMMIT)
            self.assertEqual(
                descriptor["agent_bytes"],
                Path(args.kit_agent).stat().st_size)
            self.assertEqual(
                descriptor["bundle_envelope_sha256"],
                proof.sha256_file(
                    Path(args.kit_bundle_dir) / "release-envelope.json"))


class FakeGuest(threading.Thread):
    """A scripted guest behind a unix-socket serial console: tty
    echo, evaluated sentinel replies, a blkid table and the guided
    flow's state lines with a real consent read. It stands in for
    QEMU so the driver and the operator procedure are pinned
    without an emulator."""

    def __init__(
        self, socket_path: Path, *, stall_after: str | None = None,
        kit: bool = True,
    ) -> None:
        super().__init__(daemon=True)
        self.socket_path = socket_path
        self.stall_after = stall_after
        self.kit = kit
        self.consent_line: str | None = None
        self.lines: list[str] = []
        self._awaiting_consent = False

    def _send(self, conn: socket.socket, text: str) -> None:
        conn.sendall(text.encode("utf-8") + b"\n")

    def _flow(self, conn: socket.socket) -> None:
        states = [
            ("detectado",
             "OrdaX recuperacao guiada: estado detectado "
             "(dispositivo /dev/sda2 identificado)."),
            ("diagnosticado",
             "OrdaX recuperacao guiada: estado diagnosticado "
             "(somente leitura)."),
            ("backup-verificado",
             "OrdaX recuperacao guiada: estado backup-verificado "
             "(sha256 aaaa)."),
        ]
        for name, line in states:
            self._send(conn, line)
            if self.stall_after == name:
                return
        self._send(
            conn, "OrdaX recuperacao guiada: CONSENTIMENTO NECESSARIO")
        if self.stall_after == "consent":
            return
        self._awaiting_consent = True

    def _after_consent(self, conn: socket.socket) -> None:
        for line in (
            "OrdaX recuperacao guiada: estado consentido "
            "(registrado em auditoria).",
            "OrdaX recuperacao guiada: estado materializado em "
            "/backup/materialized.",
            "OrdaX recuperacao guiada: estado readback-ok. Release "
            "verificada (sem ativacao).",
        ):
            self._send(conn, line)

    def run(self) -> None:
        server = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
        server.bind(str(self.socket_path))
        server.listen(1)
        conn, _ = server.accept()
        reader = conn.makefile("r", encoding="utf-8", newline="\n")
        try:
            for raw in reader:
                line = raw.rstrip("\n")
                self.lines.append(line)
                self._send(conn, line)  # tty echo
                if self._awaiting_consent:
                    self.consent_line = line
                    self._awaiting_consent = False
                    self._after_consent(conn)
                    continue
                stripped = line.strip()
                sentinel = re.search(
                    r"ORDAX_CMD_(\d+)_\$\(\(6\*7\)\)", line)
                if "ORDAX_DRIVER_SYNC_$((6*7))" in line:
                    self._send(conn, "ORDAX_DRIVER_SYNC_42")
                elif sentinel is not None:
                    self._send(
                        conn, f"ORDAX_CMD_{sentinel.group(1)}_42")
                elif "ORDAX_OK_$((6*7))" in line:
                    self._send(conn, "ORDAX_OK_42")
                elif stripped == "blkid":
                    if self.kit:
                        for entry in (
                            '/dev/sda1: LABEL="ORDAX-ESP" TYPE="vfat"',
                            '/dev/sda2: LABEL="ORDAX" TYPE="ext4"',
                            '/dev/sdb1: LABEL="ORDAX-KIT" TYPE="vfat"',
                            '/dev/sdb2: LABEL="ORDAX-BACKUP" '
                            'TYPE="ext4"',
                        ):
                            self._send(conn, entry)
                elif stripped.startswith("printf 'ORDAX_GR_DEVICE_IS="):
                    self._send(conn, "ORDAX_GR_DEVICE_IS=/dev/sda2")
                elif stripped == "/sbin/ordax-guided-recovery":
                    self._flow(conn)
                if stripped == "poweroff -f":
                    break
        except (OSError, ValueError):
            pass
        finally:
            conn.close()
            server.close()


class SerialDriverTests(unittest.TestCase):
    def _session(self, work: Path, **guest_kwargs):
        guest = FakeGuest(work / "serial.sock", **guest_kwargs)
        guest.start()
        console = proof.SerialConsole(
            work / "serial.sock", connect_timeout=10.0)
        console.connect()
        self.addCleanup(console.close)
        return guest, console, proof.FieldKitSession(console, COMMIT)

    def test_procedure_to_readback_with_real_consent(self) -> None:
        with tempfile.TemporaryDirectory() as temp:
            guest, console, session = self._session(Path(temp))
            session.wait_maintenance_shell(10.0)
            devices = session.identify_kit(10.0)
            self.assertEqual(
                devices, {"kit": "/dev/sdb1", "backup": "/dev/sdb2"})
            self.assertEqual(
                session.verify_damaged_device(10.0), "/dev/sda2")
            session.mount_kit(devices, 10.0)
            session.export_flow_env(10.0)
            self.assertEqual(session.run_flow(10.0), "readback-ok")
            self.assertEqual(guest.consent_line, f"RESTAURAR {COMMIT}")
            session.poweroff(10.0)

    def test_kit_not_found_by_label_is_named(self) -> None:
        with tempfile.TemporaryDirectory() as temp:
            _, _, session = self._session(Path(temp), kit=False)
            session.wait_maintenance_shell(10.0)
            with self.assertRaises(proof.ProofError):
                session.identify_kit(10.0)

    def test_k1_kill_fires_at_diagnosticado(self) -> None:
        with tempfile.TemporaryDirectory() as temp:
            _, _, session = self._session(
                Path(temp), stall_after="diagnosticado")
            killed: list[bool] = []
            outcome = session.run_flow(
                10.0,
                kill_trigger=proof.KILL_POINTS["K1"]["trigger_marker"],
                kill=lambda: killed.append(True))
            self.assertEqual(outcome, "killed")
            self.assertEqual(killed, [True])

    def test_k2_kill_fires_before_consent_is_sent(self) -> None:
        with tempfile.TemporaryDirectory() as temp:
            guest, _, session = self._session(Path(temp))
            killed: list[bool] = []
            outcome = session.run_flow(
                10.0,
                kill_trigger=proof.KILL_POINTS["K2"]["trigger_marker"],
                kill=lambda: killed.append(True))
            self.assertEqual(outcome, "killed")
            self.assertEqual(killed, [True])
            self.assertIsNone(guest.consent_line)

    def test_k3_kill_fires_at_consentido(self) -> None:
        with tempfile.TemporaryDirectory() as temp:
            guest, _, session = self._session(Path(temp))
            killed: list[bool] = []
            outcome = session.run_flow(
                10.0,
                kill_trigger=proof.KILL_POINTS["K3"]["trigger_marker"],
                kill=lambda: killed.append(True))
            self.assertEqual(outcome, "killed")
            self.assertEqual(guest.consent_line, f"RESTAURAR {COMMIT}")


class PowerLossExpectationTests(unittest.TestCase):
    def test_k1_partial_image_without_sidecar_counts_as_no_backup(
            self) -> None:
        snapshot = {
            "files": ["ordax-root-backup.img"],
            "audit_text": _audit_text("detectado", "diagnosticado"),
        }
        checks = proof.evaluate_power_loss_expectations("K1", snapshot)
        self.assertTrue(all(checks.values()), checks)

    def test_k1_verified_backup_means_the_kill_came_too_late(
            self) -> None:
        snapshot = {
            "files": [
                "ordax-root-backup.img",
                "ordax-root-backup.img.sha256",
            ],
            "audit_text": _audit_text(
                "detectado", "diagnosticado", "backup-verificado"),
        }
        checks = proof.evaluate_power_loss_expectations("K1", snapshot)
        self.assertFalse(checks["backup_not_counted_as_verified"])

    def test_k2_complete_backup_no_consent_no_materialization(
            self) -> None:
        snapshot = {
            "files": [
                "ordax-root-backup.img",
                "ordax-root-backup.img.sha256",
                "guided-recovery-audit.log",
            ],
            "audit_text": _audit_text(
                "detectado", "diagnosticado", "backup-verificado"),
        }
        checks = proof.evaluate_power_loss_expectations("K2", snapshot)
        self.assertTrue(all(checks.values()), checks)

    def test_k2_materialization_present_fails(self) -> None:
        snapshot = {
            "files": [
                "ordax-root-backup.img",
                "ordax-root-backup.img.sha256",
                "materialized/releases/x/release-envelope.json",
            ],
            "audit_text": _audit_text(
                "detectado", "diagnosticado", "backup-verificado"),
        }
        checks = proof.evaluate_power_loss_expectations("K2", snapshot)
        self.assertFalse(checks["no_materialization"])

    def test_k3_consent_recorded_no_readback_claimed(self) -> None:
        snapshot = {
            "files": [
                "ordax-root-backup.img",
                "ordax-root-backup.img.sha256",
                "materialized/releases/x/release-envelope.json",
            ],
            "audit_text": _audit_text(
                "detectado", "diagnosticado", "backup-verificado",
                "consentido"),
        }
        checks = proof.evaluate_power_loss_expectations("K3", snapshot)
        self.assertTrue(all(checks.values()), checks)

    def test_k3_readback_claim_fails(self) -> None:
        snapshot = {
            "files": ["ordax-root-backup.img"],
            "audit_text": _audit_text(
                "detectado", "diagnosticado", "backup-verificado",
                "consentido", "materializado", "readback-ok"),
        }
        checks = proof.evaluate_power_loss_expectations("K3", snapshot)
        self.assertFalse(checks["no_readback_claimed"])

    def test_unknown_point_is_refused(self) -> None:
        with self.assertRaises(proof.ProofError):
            proof.evaluate_power_loss_expectations(
                "K9", {"files": [], "audit_text": ""})


class FieldKitQemuCommandTests(unittest.TestCase):
    def test_command_has_two_disks_and_bidirectional_serial(self) -> None:
        with tempfile.TemporaryDirectory() as temp:
            work = Path(temp)
            command = proof.build_field_kit_qemu_command(
                work / "kernel", work / "initramfs.cpio.gz",
                work / "disk.img", work / "kit.img",
                work / "serial.sock")
            joined = " ".join(command)
            self.assertIn("drive=ordaxusb", joined)
            self.assertIn("drive=ordaxkit", joined)
            self.assertEqual(joined.count("removable=on"), 2)
            serial = command[command.index("-serial") + 1]
            self.assertTrue(serial.startswith("unix:"))
            self.assertIn("server,nowait", serial)
            self.assertNotIn("file:", serial)
            self.assertIn("ordax.recovery=guided", joined)


@unittest.skipUnless(
    all(shutil.which(tool) for tool in ("mke2fs", "debugfs")),
    "e2fsprogs tools unavailable")
class BackupSnapshotTests(unittest.TestCase):
    def _write(self, image: Path, local: Path, dest: str) -> None:
        proof.run(["debugfs", "-w", "-R", f"write {local} {dest}",
                   str(image)])

    def test_snapshot_and_final_assertions(self) -> None:
        with tempfile.TemporaryDirectory() as temp:
            work = Path(temp)
            backup = work / "backup.img"
            proof.build_backup_partition_image(backup, 32 * 1024 * 1024)
            image_content = b"damaged partition bytes" * 1024
            image_local = work / "ordax-root-backup.img"
            image_local.write_bytes(image_content)
            import hashlib
            digest = hashlib.sha256(image_content).hexdigest()
            sidecar_local = work / "sidecar"
            sidecar_local.write_text(
                f"{digest}  /backup/ordax-root-backup.img\n",
                encoding="utf-8")
            audit_local = work / "audit"
            audit_local.write_text(
                _audit_text(*proof.FLOW_STATE_ORDER), encoding="utf-8")
            envelope_local = work / "envelope"
            envelope_local.write_text(
                '{"schema": "test"}\n', encoding="utf-8")
            envelope_hash = proof.sha256_file(envelope_local)
            self._write(backup, image_local, "/ordax-root-backup.img")
            self._write(
                backup, sidecar_local, "/ordax-root-backup.img.sha256")
            self._write(backup, audit_local, "/guided-recovery-audit.log")
            for directory in (
                "/materialized", "/materialized/releases",
                f"/materialized/releases/{COMMIT}",
            ):
                proof.run(["debugfs", "-w", "-R", f"mkdir {directory}",
                           str(backup)])
            self._write(
                backup, envelope_local,
                f"/materialized/releases/{COMMIT}/release-envelope.json")

            kit = work / "kit.img"
            with kit.open("wb") as handle:
                handle.truncate(proof.KIT_BYTES)
            disk = work / "kit-disk.img"
            layout = proof.assemble_kit_disk(disk, kit, backup, COMMIT)
            snapshot = proof.snapshot_backup_partition(
                disk, layout, work / "snapshot")
            self.assertIn("ordax-root-backup.img", snapshot["files"])
            self.assertEqual(snapshot["backup_image_sha256"], digest)
            self.assertEqual(
                snapshot["backup_sidecar_sha256"], digest)
            snapshot["bundle_envelope_sha256"] = envelope_hash
            snapshot["materialized_envelope_sha256"] = \
                snapshot["materialized_envelope_sha256"].get(COMMIT)
            checks = proof.evaluate_backup_snapshot(snapshot)
            self.assertTrue(all(checks.values()), checks)
            # The same snapshot, judged as a K2 kill survivor, must
            # fail: it carries consent and materialization.
            killed = proof.evaluate_power_loss_expectations(
                "K2", snapshot)
            self.assertFalse(killed["no_consent_recorded"])
            self.assertFalse(killed["no_materialization"])


class FieldKitCliTests(unittest.TestCase):
    def _kernel_initramfs(self, work: Path) -> tuple[Path, Path]:
        kernel = work / "kernel"
        kernel.write_bytes(b"kernel")
        initramfs = work / "initramfs.cpio.gz"
        initramfs.write_bytes(b"initramfs")
        return kernel, initramfs

    def test_field_kit_without_inputs_is_refused_by_main(self) -> None:
        with tempfile.TemporaryDirectory() as temp:
            work = Path(temp)
            kernel, initramfs = self._kernel_initramfs(work)
            rc = proof.main([
                "--kernel", str(kernel), "--initramfs", str(initramfs),
                "--source-commit", COMMIT,
                "--out", str(work / "out.json"),
                "--scenario", "field-kit",
            ])
            self.assertEqual(rc, 1)

    def test_power_loss_without_kill_point_is_refused(self) -> None:
        with tempfile.TemporaryDirectory() as temp:
            work = Path(temp)
            kernel, initramfs = self._kernel_initramfs(work)
            args = _kit_args(work)
            rc = proof.main([
                "--kernel", str(kernel), "--initramfs", str(initramfs),
                "--source-commit", COMMIT,
                "--out", str(work / "out.json"),
                "--scenario", "field-kit-power-loss",
                "--kit-bundle-dir", args.kit_bundle_dir,
                "--kit-agent", args.kit_agent,
                "--kit-trust", args.kit_trust,
                "--kit-diagnose", args.kit_diagnose,
                "--kit-expected-commit", args.kit_expected_commit,
            ])
            self.assertEqual(rc, 1)


if __name__ == "__main__":
    unittest.main()
