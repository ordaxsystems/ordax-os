import os
import shutil
import struct
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "system/surface/runtime"))
import owner_windows_disk as windows  # noqa: E402

CLUSTER, TABLE, LOG = 4096, 4, 16
MKNTFS = shutil.which("mkntfs") or shutil.which("mkntfs", path="/usr/sbin:/sbin")


def record(attribute):
    """One file record, with the stamps NTFS puts at the end of each sector."""
    data = bytearray(1024)
    data[:4] = b"FILE"
    struct.pack_into("<HH", data, 4, 48, 3)
    struct.pack_into("<H", data, 20, 56)
    data[56:56 + len(attribute)] = attribute
    struct.pack_into("<I", data, 56 + len(attribute), 0xFFFFFFFF)
    data[48:50] = b"\x07\x00"
    for index in (1, 2):
        data[48 + 2 * index:50 + 2 * index] = data[index * 512 - 2:index * 512]
        data[index * 512 - 2:index * 512] = b"\x07\x00"
    return bytes(data)


def page(number, *, major=1, client=0xFFFF, flags=0):
    data = bytearray(4096)
    data[:4] = b"RSTR"
    struct.pack_into("<IIHHH", data, 16, 4096, 4096, 48, 0, major)
    struct.pack_into("<QHHHH", data, 48, number, 1, 0, client, flags)
    return bytes(data)


def volume(*, marks=0, log=b"\xff" * 8192):
    data = bytearray(CLUSTER * 32)
    data[3:11] = b"NTFS    "
    struct.pack_into("<HB", data, 11, 512, 8)
    struct.pack_into("<Q", data, 48, TABLE)
    struct.pack_into("<b", data, 64, -10)
    runs = bytearray(72)
    struct.pack_into("<IIBBH", runs, 0, 0x80, 72, 1, 0, 64)
    struct.pack_into("<H", runs, 32, 64)
    runs[64:68] = bytes((0x11, 2, LOG, 0))
    information = bytearray(40)
    struct.pack_into("<IIBBH", information, 0, 0x70, 40, 0, 0, 24)
    struct.pack_into("<IH", information, 16, 12, 24)
    struct.pack_into("<BBH", information, 32, 3, 1, marks)
    start = TABLE * CLUSTER
    data[start + 2048:start + 3072] = record(bytes(runs))
    data[start + 3072:start + 4096] = record(bytes(information))
    data[LOG * CLUSTER:LOG * CLUSTER + len(log)] = log
    return data


class WindowsDiskTests(unittest.TestCase):
    def whole(self, data):
        with tempfile.TemporaryFile() as handle:
            handle.write(data)
            handle.flush()
            return windows.left_whole(handle.fileno())

    def test_only_a_volume_windows_let_go_of_is_whole(self):
        for state, data in (
                ("", volume()),
                ("", volume(log=page(5) + page(4))),
                ("", volume(log=page(5, client=0, flags=2) + page(4, client=0))),
                ("dirty", volume(log=page(5, client=0) + page(4))),
                ("dirty", volume(log=page(4) + page(5, client=0))),
                ("windows", volume(log=page(5, major=2) + page(4))),
                ("windows", volume(log=page(5, major=2, client=0) + page(6, major=2, client=0))),
                ("dirty", volume(log=b"\0" * 8192)),
                ("dirty", volume(marks=1)),
                ("dirty", volume(marks=0x4000)),
                ("", volume(marks=0x8000))):
            with self.subTest(state=state):
                self.assertEqual(self.whole(data), state)

    def test_any_doubt_is_a_no(self):
        torn = volume()
        torn[TABLE * CLUSTER + 3072 + 510] ^= 1
        nameless = volume()
        nameless[TABLE * CLUSTER + 2048] = 0
        for data in (b"", b"\0" * 9000, volume()[:20000], torn, nameless, os.urandom(40000),
                     b"\0\0\0NTFS    " + os.urandom(40000)):
            self.assertEqual(self.whole(data), "dirty")

    def test_windows_memory_of_the_disk(self):
        with tempfile.TemporaryDirectory() as target:
            self.assertFalse(windows.paused_in(target))
            for head, paused in ((b"HIBR", True), (b"hibr", True), (b"RSTR", True), (b"\0\0\0\0", False), (b"wake", False)):
                Path(target, "hiberfil.sys").write_bytes(head + b"\0" * 5000)
                self.assertEqual(windows.paused_in(target), paused, head)
            Path(target, "hiberfil.sys").write_bytes(b"\0" * 64)
            self.assertTrue(windows.paused_in(target), "a stub means another volume of the same Windows")

    def test_bad_spots_come_from_a_true_report(self):
        report = bytearray(512)
        for index, (number, count) in enumerate(((1, 900), (5, 3), (197, 19), (198, 8), (194, 41))):
            report[2 + 12 * index] = number
            struct.pack_into("<I", report, 7 + 12 * index, count)
        report[511] = -sum(report) % 256
        self.assertEqual(windows.spots_in(bytes(report)), 30)
        report[100] ^= 1
        self.assertIsNone(windows.spots_in(bytes(report)))
        self.assertIsNone(windows.spots_in(b"\0" * 512))
        self.assertIsNone(windows.bad_spots("/dev/null"))

    def test_what_the_kernel_says_about_a_disk(self):
        for text, names in (
                ("3,1,2;I/O error, dev sda, sector 9 op 0x1:(WRITE)", {"sda"}),
                ("3,1,2;critical medium error, dev sdb, sector 9", {"sdb"}),
                ("3,1,2;critical target error, dev sdc, sector 9", {"sdc"}),
                ("3,1,2;ntfs3: sda2: Mark volume as dirty due to NTFS errors", {"sda"}),
                ("3,1,2;ata3.00: exception Emask 0x0 SAct 0x0 SErr 0x0 action 0x6 frozen", {"ata3"}),
                ("3,1,2;ata3.00: failed command: READ DMA EXT", {"ata3"}),
                ("6,1,2;ata3: SATA link up 6.0 Gbps (SStatus 133 SControl 300)", set()),
                ("3,1,2;I/O error, dev loop0, sector 9", set()), ("6,1,2;sd 0:0:0:0: [sda] Attached", set())):
            self.assertEqual(windows.Failures.named(text), names)
        with tempfile.NamedTemporaryFile("w+") as messages:
            failures = windows.Failures(messages.name)
            self.assertEqual(failures.new(), set())
            messages.write("3,1,2;I/O error, dev sda, sector 9\n")
            messages.flush()
            self.assertEqual([failures.new(), failures.new()], [{"sda"}, set()])

    @unittest.skipUnless(MKNTFS, "needs mkntfs")
    def test_a_real_ntfs_volume(self):
        with tempfile.NamedTemporaryFile() as image:
            image.truncate(16 * 1024 * 1024)
            subprocess.run([MKNTFS, "-F", "-Q", "-q", image.name], check=True, capture_output=True)
            self.assertEqual(windows.left_whole(image.fileno()), "")
            reader = windows._Volume(image.fileno())
            place = reader.table + 3 * reader.record
            data = bytearray(os.pread(image.fileno(), reader.record, place))
            information = reader.attribute(3, 0x70)
            at = data.find(information) + struct.unpack_from("<H", information, 20)[0] + 10
            data[at] |= 1
            os.pwrite(image.fileno(), data, place)
            self.assertEqual(windows.left_whole(image.fileno()), "dirty")


if __name__ == "__main__":
    unittest.main()
