import errno
import os
import shutil
import stat
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

RUNTIME = Path(__file__).resolve().parents[1] / "system/surface/runtime"
sys.path.insert(0, str(RUNTIME))
import native_host_server as host  # noqa: E402
import owner_external_disks as disks  # noqa: E402

FAT32 = b"\0" * 82 + b"FAT32   "
EXT4 = b"\0" * 1080 + b"\x53\xef"
NTFS = b"\0\0\0NTFS    "


class Machine:
    """A pretend /sys: every disk has one bus, its partitions and their first bytes."""

    def __init__(self, root: Path) -> None:
        self.root, self.count, self.mounts, self.labels = root, 0, [], {}
        self.home = root / "home"
        for name in ("home", "dev", "sys/block", "sys/dev/block"):
            (root / name).mkdir(parents=True)
        number = self.home.stat().st_dev
        self.home_device = f"{os.major(number)}:{os.minor(number)}"

    def disk(self, name, parts, *, bus="usb1/1-1/host0", port="removable", home=False):
        place = self.root / "sys/devices" / bus / name
        place.mkdir(parents=True)
        if "usb" in bus:
            usb = self.root / "sys/devices" / "/".join(bus.split("/")[:2])
            (usb / "idVendor").write_text("0951\n")
            (usb / "removable").write_text(port + "\n")
        (place / "device").mkdir()
        (place / "device/model").write_text("DataTraveler\n")
        self.count += 1
        (place / "diskseq").write_text(f"{self.count}\n")
        (self.root / "sys/block" / name).symlink_to(place)
        for index, head in enumerate(parts):
            node = place if len(parts) == 1 and index == 0 and head[:1] == b"W" else place / f"{name}{index + 1}"
            node.mkdir(exist_ok=True)
            if node != place:
                (node / "partition").write_text(f"{index + 1}\n")
            device = self.home_device if home and index == 0 else f"{200 + self.count}:{index + 1}"
            (node / "dev").write_text(device + "\n")
            (node / "size").write_text("409600\n")
            (self.root / "dev" / node.name).write_bytes(head.removeprefix(b"W"))
            (self.root / "sys/dev/block" / device).symlink_to(node)
        return place

    def ask(self, kernel="nodev\ttmpfs\n\tvfat\n\tntfs3\n"):
        (self.root / "filesystems").write_text(kernel)
        (self.root / "mountinfo").write_text("".join(
            f"1 1 {device} / {point} rw - x x rw\n" for device, point in self.mounts))

        def blkid(command, **_options):
            label = self.labels.get(Path(command[1]).name)
            text = f'{command[1]}: LABEL="{label}" UUID="1"\n' if label else ""
            return subprocess.CompletedProcess(command, 0, text.encode())
        return disks.ExternalDisks(str(self.home), sys_root=str(self.root / "sys"), dev_root=str(self.root / "dev"),
                                   mounts=str(self.root / "mountinfo"),
                                   formats=str(self.root / "filesystems"), run=blkid)


class ExternalDisksTests(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.machine = Machine(Path(directory.name))
        self.root = mock.patch.object(disks, "MOUNT_ROOT", f"{directory.name}/open")
        self.root.start()
        self.addCleanup(self.root.stop)

    def names(self):
        return [row["id"].split("-")[0] for row in self.machine.ask().read()["disks"]]

    def test_only_outside_usb_disks_that_the_system_does_not_use(self):
        machine = self.machine
        machine.disk("sda", [FAT32, EXT4, FAT32], home=True)
        machine.disk("sdb", [FAT32], bus="ata1/host1")
        machine.disk("sdc", [FAT32], bus="usb1/1-2/host2", port="fixed")
        machine.disk("mmcblk0", [FAT32], bus="usb1/1-3/host3")
        machine.disk("sdd", [FAT32, EXT4], bus="usb1/1-4/host4")
        machine.disk("sde", [FAT32], bus="usb1/1-5/host5", port="unknown")
        machine.mounts = [("0:21", "/proc")]
        self.assertEqual(self.names(), ["sdd1", "sdd2", "sde1"])

    def test_a_disk_with_any_part_in_use_is_left_alone(self):
        self.machine.disk("sda", [EXT4], home=True)
        self.machine.disk("sdb", [FAT32, EXT4], bus="usb1/1-2/host2")
        self.assertEqual(self.names(), ["sdb1", "sdb2"])
        self.machine.mounts = [("202:2", "/workspace")]
        self.assertEqual(self.names(), [])

    def test_no_disk_is_offered_when_the_system_disk_is_unknown(self):
        self.machine.disk("sdb", [FAT32])
        with self.assertRaises(OSError):
            self.machine.ask().read()

    def test_a_mapped_system_disk_protects_what_is_below_it(self):
        self.machine.disk("sdb", [EXT4], bus="usb1/1-2/host2")
        mapped = self.machine.root / "sys/devices/virtual/dm-0"
        (mapped / "slaves").mkdir(parents=True)
        (mapped / "slaves/sdb1").symlink_to(self.machine.root / "sys/block/sdb/sdb1")
        (self.machine.root / "sys/dev/block" / self.machine.home_device).symlink_to(mapped)
        self.assertEqual(self.names(), [])

    def test_formats_and_names_are_plain(self):
        machine = self.machine
        machine.disk("sda", [EXT4], home=True)
        machine.disk("sdb", [NTFS, b"nada"], bus="usb1/1-2/host2")
        machine.disk("sdc", [b"W" + FAT32], bus="usb1/1-3/host3")
        machine.disk("sdd", [b"nada", b"nada"], bus="usb1/1-4/host4")
        machine.labels = {"sdc": "../../etc\x1b[31m\u202e  Fotos\\"}
        rows = machine.ask(kernel="\tvfat\n").read()["disks"]
        self.assertEqual([(row["name"], row["state"]) for row in rows], [
            ("DataTraveler", "ntfs"), ("etc [31m Fotos", "ready"), ("DataTraveler", "unknown")])
        self.assertEqual(disks.clean_name("\u202e/.. \n"), "")

    def test_only_a_listed_identifier_opens_and_nothing_is_a_path(self):
        self.machine.disk("sda", [EXT4], home=True)
        self.machine.disk("sdb", [NTFS], bus="usb1/1-2/host2")
        self.machine.disk("sdc", [FAT32], bus="usb1/1-3/host3")
        owner = self.machine.ask(kernel="\tvfat\n")
        with mock.patch.object(disks, "mount") as mount:
            for bad in ("/dev/sdc1", "sdc1", "sdc1-99", "sda1-1", "../sdc1-3", "", None, 3, [], {}):
                with self.assertRaisesRegex(disks.ExternalDiskError, "gone"):
                    owner.open(bad)
            with self.assertRaisesRegex(disks.ExternalDiskError, "format"):
                owner.open("sdb1-2")
            # The node is a plain file here, not the disk that was listed.
            with self.assertRaisesRegex(disks.ExternalDiskError, "gone"):
                owner.open("sdc1-3")
            mount.assert_not_called()

    def test_mounting_never_allows_programs_devices_or_privileges(self):
        with mock.patch.object(disks, "_call") as call:
            disks.mount("/dev/sdb1", "/run/x", "vfat", True)
        flags = call.call_args.args[4].value
        for flag in (disks.MS_NOSUID, disks.MS_NODEV, disks.MS_NOEXEC, disks.MS_RDONLY):
            self.assertTrue(flags & flag)

    def test_the_windows_disk_of_this_computer_is_offered_only_to_read(self):
        machine = self.machine
        machine.disk("sdb", [EXT4], home=True)
        inside = machine.disk("sda", [FAT32, NTFS, NTFS, EXT4], bus="ata1/host1")
        (inside / "sda2/size").write_text(str(900 * 1024 ** 3 // 512))
        rows = machine.ask().read()["disks"]
        self.assertEqual([(row["id"], row["state"], row["readOnly"], row["windows"]) for row in rows],
                         [("sda2-2", "ready", True, True)])

    def test_windows_is_locked_against_writes_before_it_opens(self):
        self.machine.disk("sdb", [EXT4], home=True)
        inside = self.machine.disk("sda", [NTFS], bus="ata1/host1")
        (inside / "sda1/size").write_text(str(900 * 1024 ** 3 // 512))
        owner, order = self.machine.ask(), []
        number = mock.Mock(st_mode=stat.S_IFBLK, st_rdev=os.makedev(202, 1))
        real = os.fstat
        with mock.patch.object(disks.os, "fstat", lambda held: number if held > 2 and stat.S_ISREG(real(held).st_mode)
                               else real(held)), \
                mock.patch.object(disks, "lock_writes", lambda _held: order.append("lock")), \
                mock.patch.object(disks, "mount", lambda *what: order.append(what[2:])):
            self.assertEqual(owner.open("sda1-2"), "Disco do Windows")
        self.assertEqual(order, ["lock", ("ntfs", True)])
        with mock.patch.object(disks, "_call") as call:
            disks.mount("/dev/sda1", "/run/x", "ntfs", True)
        self.assertEqual(call.call_args.args[3], b"ntfs3")

    def test_writing_to_windows_is_a_second_decision_and_any_doubt_stays_read_only(self):
        self.machine.disk("sdb", [EXT4], home=True)
        inside = self.machine.disk("sda", [NTFS], bus="ata1/host1")
        (inside / "sda1/size").write_text(str(900 * 1024 ** 3 // 512))
        target = Path(disks.MOUNT_ROOT, "Disco do Windows")
        target.mkdir(parents=True)
        self.machine.mounts = [("202:1", str(target).replace(" ", "\\040"))]
        real = self.machine.ask

        def ask(options="ro,nosuid"):
            owner = real()
            path = self.machine.root / "mountinfo"
            path.write_text(path.read_text().replace(" rw - x x rw", f" {options} - x x rw"))
            return owner
        order, refuse = [], []

        def mount(_node, _target, _kind, read_only, extra=""):
            order.append(("ro" if read_only else "rw", extra))
            if refuse and not read_only:
                raise OSError(errno.EINVAL, "dirty")
        with mock.patch.object(disks, "mount", mount), \
                mock.patch.object(disks, "unmount", lambda _target, *_: order.append("off")), \
                mock.patch.object(disks, "lock_writes", lambda _held, locked=True: order.append(locked)):
            (target / "hiberfil.sys").write_bytes(b"HIBR" + b"\0" * 60)
            with self.assertRaisesRegex(disks.ExternalDiskError, "windows"):
                ask().write("sda1-2", False)
            self.assertEqual(order, [])
            self.assertEqual(ask().write("sda1-2", True), "Disco do Windows")
            self.assertEqual(order, ["off", False, ("rw", ",windows_names,force")])
            (target / "hiberfil.sys").write_bytes(b"\0" * 64)
            order.clear(), refuse.append(True)
            with self.assertRaisesRegex(disks.ExternalDiskError, "windows"):
                ask().write("sda1-2", False)
            self.assertEqual(order, ["off", False, ("rw", ",windows_names"), True, ("ro", "")])
            order.clear()
            owner = ask("rw,nosuid")
            self.assertFalse(owner.read()["disks"][0]["readOnly"])
            self.assertEqual(owner.write("sda1-2", False), "Disco do Windows")
            self.assertEqual(order, [])

    def test_the_disk_inside_opens_by_itself_and_the_answer_about_windows_is_kept(self):
        self.machine.disk("sdb", [EXT4], home=True)
        inside = self.machine.disk("sda", [NTFS + b"\0" * 61 + b"serial-1"], bus="ata1/host1")
        (inside / "sda1/size").write_text(str(900 * 1024 ** 3 // 512))
        self.machine.disk("sdc", [NTFS], bus="usb1/1-3/host3")
        answers = self.machine.root / "answers.json"
        did = []
        with mock.patch.object(disks.ExternalDisks, "open", lambda _self, key: did.append(("open", key))), \
                mock.patch.object(disks.ExternalDisks, "write", lambda _self, key, anyway: did.append(("write", anyway))):
            for _ in range(2):
                owner = self.machine.ask()
                owner.answers = answers
                owner.open_windows()
                owner._remember({"node": "sda1"})
        self.assertEqual(did, [("open", "sda1-2"), ("write", False), ("open", "sda1-2"), ("write", True)])

    def test_a_disk_in_use_stays_open(self):
        self.machine.disk("sda", [EXT4], home=True)
        self.machine.disk("sdb", [FAT32], bus="usb1/1-2/host2")
        name = "Disco USB Fotos 1"
        Path(disks.MOUNT_ROOT, name).mkdir(parents=True)
        self.machine.mounts = [("202:1", f"/run/rootfs{disks.MOUNT_ROOT}/{name}".replace(" ", "\\040"))]
        owner = self.machine.ask()
        self.assertEqual(owner.read()["disks"][0]["folder"], name)
        order = []
        with mock.patch.object(disks, "_call", lambda what, *_: order.append(what)), \
                mock.patch.object(disks, "unmount", side_effect=OSError(errno.EBUSY, "busy")):
            with self.assertRaisesRegex(disks.ExternalDiskError, "busy"):
                owner.remove("sdb1-2")
        self.assertEqual(order, ["syncfs"])
        self.assertTrue(Path(disks.MOUNT_ROOT, name).is_dir())
        with mock.patch.object(disks, "_call"), mock.patch.object(disks, "unmount"):
            owner.remove("sdb1-2")
        self.assertFalse(Path(disks.MOUNT_ROOT, name).exists())

    def test_files_reach_an_open_disk_only_through_its_folder(self):
        home, name = self.machine.home, "Disco USB Fotos"
        outside = Path(disks.MOUNT_ROOT, name)
        outside.mkdir(parents=True)
        (outside / "a.txt").write_text("oi")
        (outside / "atalho").symlink_to("/")
        with self.assertRaises(FileNotFoundError):
            host.list_user_directory(str(home), f"/{name}")
        with mock.patch.object(disks.os.path, "ismount", lambda path: path == str(outside)):
            self.assertEqual([row["name"] for row in host.list_user_directory(str(home), f"/{name}")["entries"]], ["a.txt"])
            host.copy_user_file(str(home), f"/{name}", "a.txt", "/", "b.txt")
            host.copy_user_file(str(home), "/", "b.txt", f"/{name}", "c.txt")
            self.assertNotIn(name, str(host.list_user_directory(str(home), "/")))
            with self.assertRaises(OSError):
                host.list_user_directory(str(home), f"/{name}/atalho")
        self.assertEqual((outside / "c.txt").read_text(), "oi")

    @unittest.skipUnless(os.geteuid() == 0 and shutil.which("mkfs.ext4") and Path("/dev/loop-control").exists(),
                         "needs root, mkfs.ext4 and loop devices")
    def test_a_real_volume_is_mounted_without_programs(self):
        image, target = self.machine.root / "disk.img", self.machine.root / "real"
        target.mkdir()
        with open(image, "wb") as handle:
            handle.truncate(16 * 1024 * 1024)
        subprocess.run(["mkfs.ext4", "-q", str(image)], check=True)
        found = subprocess.run(["losetup", "--find", "--show", str(image)], capture_output=True, text=True)
        if found.returncode:
            self.skipTest("loop devices are not allowed here")
        loop = found.stdout.strip()
        self.addCleanup(subprocess.run, ["losetup", "-d", loop], check=False)
        try:
            disks.mount(loop, str(target), "ext4", False)
        except PermissionError:
            self.skipTest("mounting is not allowed here")
        try:
            shutil.copy("/bin/true", target / "programa")
            with self.assertRaises(PermissionError):
                subprocess.run([str(target / "programa")], check=False)
            with open(target / "programa", "rb"), self.assertRaises(OSError) as busy:
                disks.unmount(str(target))
            self.assertEqual(busy.exception.errno, errno.EBUSY)
        finally:
            disks.unmount(str(target))
        self.assertEqual(list(target.iterdir()), [])


if __name__ == "__main__":
    unittest.main()
