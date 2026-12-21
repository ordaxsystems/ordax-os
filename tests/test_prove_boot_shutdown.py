#!/usr/bin/env python3
"""Unit tests for the ACPI shutdown + ext4-clean proof (guest_shutdown).

No QEMU and no root: the QMP side runs against a fake QMP server on
a Unix socket (the F33 pattern), the process side against a stub
process, and the ext4 side against canned tool output plus, when
e2fsprogs is available, real mke2fs images -- including one with
the needs_recovery journal flag set, which is the dirty-shutdown
signature this proof exists to catch.
"""

from __future__ import annotations

import importlib.util
import json
from pathlib import Path
import shutil
import socket
import subprocess
import sys
import tempfile
import threading
import time
import unittest

ROOT = Path(__file__).resolve().parents[1]


def _load(name: str, relative: str):
    spec = importlib.util.spec_from_file_location(
        name, ROOT / relative)
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    assert spec.loader is not None
    spec.loader.exec_module(module)
    return module


gs = _load("ordax_guest_shutdown",
           "tools/owner-usb-dev-image/guest_shutdown.py")


class _FakeQmpServer(threading.Thread):
    """Minimal QMP server: greeting, capabilities, one named command.

    Records every command received so tests can prove the client
    sent system_powerdown -- and nothing else (never "quit").
    """

    def __init__(self, socket_path, error_on=None):
        super().__init__(daemon=True)
        self.socket_path = socket_path
        self.error_on = error_on
        self.commands: list[str] = []

    def _read_request(self, conn):
        decoder = json.JSONDecoder()
        text = ""
        while True:
            stripped = text.lstrip()
            if stripped:
                try:
                    message, _ = decoder.raw_decode(stripped)
                    return message
                except ValueError:
                    pass
            chunk = conn.recv(4096)
            if not chunk:
                raise ConnectionError("client closed")
            text += chunk.decode("utf-8")

    def run(self):
        server = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
        server.bind(str(self.socket_path))
        server.listen(1)
        conn, _ = server.accept()
        try:
            greeting = json.dumps({"QMP": {
                "version": {"qemu": "8.0", "package": "fake-qmp"},
                "capabilities": []}}).encode()
            # Fragmented greeting, the HMP-era bug class: the client
            # must reassemble, not choke on a partial object.
            for piece in (greeting[:7], greeting[7:20], greeting[20:]):
                conn.sendall(piece)
                time.sleep(0.01)
            while True:
                request = self._read_request(conn)
                command = request.get("execute")
                self.commands.append(command)
                if command == self.error_on:
                    conn.sendall(json.dumps({"error": {
                        "class": "GenericError",
                        "desc": "no powerdown for you"}}).encode())
                else:
                    conn.sendall(json.dumps({"return": {}}).encode())
        except (ConnectionError, OSError):
            pass
        finally:
            conn.close()
            server.close()


def _start_server(socket_path, error_on=None):
    server = _FakeQmpServer(socket_path, error_on=error_on)
    server.start()
    for _ in range(100):
        if socket_path.exists():
            break
        time.sleep(0.01)
    return server


class _FakeProcess:
    """QEMU process stub with a scripted exit behaviour."""

    def __init__(self, behaviour: str):
        # behaviour: "already" | "after-powerdown" | "on-terminate"
        # | "on-kill" | "never"
        self.behaviour = behaviour
        self.returncode = 0 if behaviour == "already" else None
        self.terminate_calls = 0
        self.kill_calls = 0
        self._polls_since_powerdown = 0

    def note_powerdown_sent(self):
        self._powerdown_seen = True

    def poll(self):
        if self.returncode is not None:
            return self.returncode
        if self.behaviour == "after-powerdown" \
                and getattr(self, "_powerdown_seen", False):
            self._polls_since_powerdown += 1
            if self._polls_since_powerdown >= 2:
                self.returncode = 0
        return self.returncode

    def terminate(self):
        self.terminate_calls += 1
        if self.behaviour == "on-terminate":
            self.returncode = -15

    def kill(self):
        self.kill_calls += 1
        if self.behaviour == "on-kill":
            self.returncode = -9


_FAST = dict(powerdown_deadline_seconds=2.0,
             terminate_grace_seconds=0.5,
             kill_grace_seconds=0.5,
             poll_interval_seconds=0.01)


class QmpPowerdownTests(unittest.TestCase):
    def test_powerdown_is_the_only_command_sent(self):
        with tempfile.TemporaryDirectory() as temp:
            sock = Path(temp) / "qmp.sock"
            server = _start_server(sock)
            gs.qmp_powerdown(sock)
            self.assertEqual(
                server.commands, ["qmp_capabilities", "system_powerdown"])

    def test_qmp_error_reply_is_named(self):
        with tempfile.TemporaryDirectory() as temp:
            sock = Path(temp) / "qmp.sock"
            _start_server(sock, error_on="system_powerdown")
            with self.assertRaises(gs.ShutdownError) as caught:
                gs.qmp_powerdown(sock)
            self.assertEqual(caught.exception.code, "qmp-command-error")

    def test_missing_socket_is_named(self):
        with tempfile.TemporaryDirectory() as temp:
            with self.assertRaises(gs.ShutdownError) as caught:
                gs.qmp_powerdown(Path(temp) / "absent.sock")
            self.assertEqual(caught.exception.code, "qmp-unavailable")


class FinishBootTests(unittest.TestCase):
    def test_guest_powering_off_after_powerdown_is_acpi_clean(self):
        with tempfile.TemporaryDirectory() as temp:
            sock = Path(temp) / "qmp.sock"
            server = _start_server(sock)
            process = _FakeProcess("after-powerdown")
            original = gs.qmp_powerdown

            def powerdown_and_note(path):
                original(path)
                process.note_powerdown_sent()

            gs.qmp_powerdown = powerdown_and_note
            try:
                record = gs.finish_boot(process, sock, **_FAST)
            finally:
                gs.qmp_powerdown = original
            self.assertEqual(record["boot_end"], gs.BOOT_END_ACPI_CLEAN)
            self.assertTrue(record["powerdown_sent"])
            self.assertTrue(record["guest_exited_after_powerdown"])
            self.assertIsNotNone(record["shutdown_wait_seconds"])
            self.assertEqual(process.terminate_calls, 0)
            self.assertEqual(process.kill_calls, 0)
            self.assertIn("system_powerdown", server.commands)

    def test_guest_ignoring_button_degrades_to_harness_terminate(self):
        with tempfile.TemporaryDirectory() as temp:
            sock = Path(temp) / "qmp.sock"
            _start_server(sock)
            process = _FakeProcess("on-terminate")
            record = gs.finish_boot(
                process, sock,
                **{**_FAST, "powerdown_deadline_seconds": 0.2})
            self.assertEqual(
                record["boot_end"], gs.BOOT_END_HARNESS_TERMINATE)
            self.assertTrue(record["powerdown_sent"])
            self.assertFalse(record["guest_exited_after_powerdown"])
            self.assertEqual(process.terminate_calls, 1)
            self.assertEqual(process.kill_calls, 0)

    def test_unkillable_until_kill_is_timeout_kill(self):
        process = _FakeProcess("on-kill")
        record = gs.finish_boot(process, None, **_FAST)
        self.assertEqual(record["boot_end"], gs.BOOT_END_TIMEOUT_KILL)
        self.assertFalse(record["powerdown_requested"])
        self.assertEqual(process.terminate_calls, 1)
        self.assertEqual(process.kill_calls, 1)

    def test_already_exited_is_never_called_acpi(self):
        process = _FakeProcess("already")
        record = gs.finish_boot(process, Path("/nonexistent.sock"),
                                **_FAST)
        self.assertEqual(record["boot_end"], gs.BOOT_END_GUEST_EXITED)
        self.assertFalse(record["powerdown_requested"])
        self.assertFalse(record["powerdown_sent"])
        self.assertEqual(process.terminate_calls, 0)

    def test_qmp_failure_falls_back_to_terminate_with_code_recorded(self):
        process = _FakeProcess("on-terminate")
        record = gs.finish_boot(
            process, Path("/nonexistent/qmp.sock"), **_FAST)
        self.assertEqual(
            record["boot_end"], gs.BOOT_END_HARNESS_TERMINATE)
        self.assertEqual(record["powerdown_error_code"], "qmp-unavailable")
        self.assertFalse(record["powerdown_sent"])


CLEAN_HEADER = """\
Filesystem volume name:   ordax-state
Last mounted on:          /state
Filesystem state:         clean
Filesystem features:      has_journal ext_attr resize_inode dir_index filetype extent 64bit flex_bg sparse_super large_file huge_file dir_nlink extra_isize metadata_csum
"""

DIRTY_JOURNAL_HEADER = """\
Filesystem volume name:   ordax-state
Last mounted on:          /state
Filesystem state:         clean
Filesystem features:      has_journal ext_attr needs_recovery extent 64bit flex_bg sparse_super large_file huge_file dir_nlink extra_isize metadata_csum
"""

NOT_CLEAN_HEADER = CLEAN_HEADER.replace("state:         clean",
                                        "state:         not clean")


class _Result:
    def __init__(self, returncode, stdout="", stderr=""):
        self.returncode = returncode
        self.stdout = stdout
        self.stderr = stderr


def _fake_runner(header, e2fsck_code=0, e2fsck_out="ok"):
    def runner(command, **kwargs):
        if command[0] == "dumpe2fs":
            return _Result(0, stdout=header)
        return _Result(e2fsck_code, stdout=e2fsck_out)
    return runner


@unittest.skipUnless(shutil.which("dumpe2fs") and shutil.which("e2fsck"),
                     "e2fsprogs required for the which() gate")
class Ext4VerdictTests(unittest.TestCase):
    def test_clean_signals_combine_to_clean(self):
        record = gs.inspect_ext4_clean(
            Path("/unused"), runner=_fake_runner(CLEAN_HEADER))
        self.assertEqual(record["state"], gs.EXT4_CLEAN)
        self.assertEqual(record["code"], "ext4-clean")
        self.assertFalse(record["needs_recovery"])

    def test_needs_recovery_is_dirty_even_when_e2fsck_passes(self):
        # The measured e2fsprogs behaviour this proof is built on:
        # e2fsck -fn exits 0 on a needs_recovery filesystem (it only
        # warns about skipping journal recovery). The journal flag,
        # not the exit code, must carry the verdict.
        record = gs.inspect_ext4_clean(
            Path("/unused"),
            runner=_fake_runner(
                DIRTY_JOURNAL_HEADER, e2fsck_code=0,
                e2fsck_out="Warning: skipping journal recovery because "
                           "doing a read-only filesystem check."))
        self.assertEqual(record["state"], gs.EXT4_DIRTY)
        self.assertEqual(record["code"], "journal-needs-recovery")
        self.assertTrue(record["journal_recovery_skipped"])

    def test_superblock_not_clean_is_dirty(self):
        record = gs.inspect_ext4_clean(
            Path("/unused"), runner=_fake_runner(NOT_CLEAN_HEADER))
        self.assertEqual(record["state"], gs.EXT4_DIRTY)
        self.assertEqual(record["code"], "superblock-state-not-clean")

    def test_e2fsck_errors_are_dirty(self):
        record = gs.inspect_ext4_clean(
            Path("/unused"),
            runner=_fake_runner(CLEAN_HEADER, e2fsck_code=4,
                                e2fsck_out="fs: ********** WARNING"))
        self.assertEqual(record["state"], gs.EXT4_DIRTY)
        self.assertEqual(record["code"], "e2fsck-reported-errors")
        self.assertEqual(record["e2fsck_exit_code"], 4)

    def test_tool_failure_is_unavailable_never_clean(self):
        def runner(command, **kwargs):
            raise FileNotFoundError(command[0])
        record = gs.inspect_ext4_clean(Path("/unused"), runner=runner)
        self.assertEqual(record["state"], gs.EXT4_CHECK_UNAVAILABLE)


@unittest.skipUnless(
    shutil.which("mke2fs") and shutil.which("dumpe2fs")
    and shutil.which("e2fsck") and shutil.which("debugfs"),
    "e2fsprogs required for real-image tests")
class Ext4RealImageTests(unittest.TestCase):
    def _make_image(self, directory: Path) -> Path:
        image = Path(directory) / "state.ext4"
        with image.open("wb") as handle:
            handle.truncate(32 * 1024 * 1024)
        subprocess.run(["mke2fs", "-t", "ext4", "-q", str(image)],
                       check=True, capture_output=True)
        return image

    def test_fresh_image_is_clean(self):
        with tempfile.TemporaryDirectory() as temp:
            record = gs.inspect_ext4_clean(self._make_image(Path(temp)))
            self.assertEqual(record["state"], gs.EXT4_CLEAN)
            self.assertEqual(record["e2fsck_exit_code"], 0)

    def test_image_with_journal_flag_set_is_dirty(self):
        with tempfile.TemporaryDirectory() as temp:
            image = self._make_image(Path(temp))
            subprocess.run(
                ["debugfs", "-w", "-R", "feature needs_recovery",
                 str(image)], check=True, capture_output=True)
            record = gs.inspect_ext4_clean(image)
            self.assertTrue(record["needs_recovery"])
            self.assertEqual(record["state"], gs.EXT4_DIRTY)


class ExtractPartitionTests(unittest.TestCase):
    def test_extract_copies_partition_bytes(self):
        with tempfile.TemporaryDirectory() as temp:
            work = Path(temp)
            payload = bytes(range(256)) * 64
            offset = 1024 * 1024
            disk = work / "disk.img"
            with disk.open("wb") as handle:
                handle.truncate(offset + len(payload))
            with disk.open("r+b") as handle:
                handle.seek(offset)
                handle.write(payload)
            dest = gs.extract_partition_image(disk, offset,
                                              work / "part.img")
            self.assertEqual(dest.read_bytes(), payload)

    def test_unknown_offset_is_named_failure(self):
        with tempfile.TemporaryDirectory() as temp:
            with self.assertRaises(gs.ShutdownError) as caught:
                gs.extract_partition_image(
                    Path(temp) / "disk.img", 0, Path(temp) / "part.img")
            self.assertEqual(caught.exception.code,
                             "partition-offset-unknown")


class ShutdownBlockTests(unittest.TestCase):
    def test_clean_requires_both_halves(self):
        finish = {"boot_end": gs.BOOT_END_ACPI_CLEAN}
        clean_ext4 = {"state": gs.EXT4_CLEAN}
        dirty_ext4 = {"state": gs.EXT4_DIRTY}
        self.assertTrue(
            gs.shutdown_block(finish, clean_ext4)["clean_shutdown_proven"])
        self.assertFalse(
            gs.shutdown_block(finish, dirty_ext4)["clean_shutdown_proven"])
        terminated = {"boot_end": gs.BOOT_END_HARNESS_TERMINATE}
        self.assertFalse(gs.shutdown_block(
            terminated, clean_ext4)["clean_shutdown_proven"])


class RepeatedBootExtractionTests(unittest.TestCase):
    """Regression (F3439): prove() runs every boot against the SAME
    work directory, and both partition extractions write to a fixed
    name inside it with exclusive creation. The second boot must
    re-extract and judge the disk as it then is -- never collide
    with the first boot's leftover extraction. Run #1644: boot 1
    judged ext4-clean, boot 2 came back partition-extract-failed
    with the guest timing evidence likewise unavailable, although
    the guest had powered down cleanly."""

    def _make_disk(self, directory: Path) -> tuple[Path, int]:
        offset = 1024 * 1024
        partition = Path(directory) / "part.ext4"
        with partition.open("wb") as handle:
            handle.truncate(32 * 1024 * 1024)
        subprocess.run(["mke2fs", "-t", "ext4", "-q", str(partition)],
                       check=True, capture_output=True)
        disk = Path(directory) / "disk.img"
        with disk.open("wb") as handle:
            handle.truncate(offset)
            handle.seek(offset)
            handle.write(partition.read_bytes())
        return disk, offset

    def test_second_inspection_of_same_work_dir_judges_clean(self):
        with tempfile.TemporaryDirectory() as temp:
            work = Path(temp)
            disk, offset = self._make_disk(work)
            first = gs.inspect_disk_ext4_clean(disk, work, offset)
            second = gs.inspect_disk_ext4_clean(disk, work, offset)
            self.assertEqual(first["code"], "ext4-clean")
            self.assertEqual(second["code"], "ext4-clean")
            self.assertEqual(second["state"], gs.EXT4_CLEAN)
            self.assertEqual(second["e2fsck_exit_code"], 0)

    def test_extract_twice_to_same_dest(self):
        with tempfile.TemporaryDirectory() as temp:
            work = Path(temp)
            payload = bytes(range(256)) * 64
            offset = 1024 * 1024
            disk = work / "disk.img"
            with disk.open("wb") as handle:
                handle.truncate(offset + len(payload))
            with disk.open("r+b") as handle:
                handle.seek(offset)
                handle.write(payload)
            dest = work / "part.img"
            gs.extract_partition_image(disk, offset, dest)
            again = gs.extract_partition_image(disk, offset, dest)
            self.assertEqual(again.read_bytes(), payload)

    def test_sparse_copy_partition_twice(self):
        prove_boot = _load(
            "ordax_prove_boot",
            "tools/owner-usb-dev-image/prove_boot.py")
        with tempfile.TemporaryDirectory() as temp:
            work = Path(temp)
            disk, offset = self._make_disk(work)
            partition = work / "ordax-partition.img"
            self.assertTrue(
                prove_boot._sparse_copy_partition(disk, partition, offset))
            self.assertTrue(
                prove_boot._sparse_copy_partition(disk, partition, offset))


if __name__ == "__main__":
    unittest.main()
