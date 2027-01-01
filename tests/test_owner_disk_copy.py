import errno
import os
import sys
import tempfile
import time
import unittest
from pathlib import Path
from unittest import mock

RUNTIME = Path(__file__).resolve().parents[1] / "system/surface/runtime"
sys.path.insert(0, str(RUNTIME))
import owner_disk_copy  # noqa: E402
import owner_external_disks as disks  # noqa: E402

DISK = "Disco USB Fotos"


class DiskCopyTests(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.home, self.disk = Path(directory.name, "home"), Path(directory.name, "disk")
        for folder in ("Downloads", "Imagens/férias/dia 1"):
            (self.home / folder).mkdir(parents=True)
        self.disk.mkdir()
        (self.home / "Imagens/férias/dia 1/a.jpg").write_bytes(b"a" * 3_000_000)
        (self.home / "Imagens/férias/b.txt").write_text("b")
        for patch in (mock.patch.object(disks, "folder", lambda name: str(self.disk) if name == DISK else None),
                      mock.patch.object(owner_disk_copy, "KEEP_FREE", 0)):
            patch.start()
            self.addCleanup(patch.stop)
        self.copy = owner_disk_copy.DiskCopy(str(self.home))

    def run_copy(self, path, to=None, move=False):
        to = to or ("/Downloads" if (path or "").startswith(f"/{DISK}/") else f"/{DISK}")
        self.copy.paste(path, to, move) if path else self.copy.save_mine(DISK)
        end = time.monotonic() + 20
        while self.copy.state["state"] == "running" and time.monotonic() < end:
            time.sleep(0.01)
        return self.copy.state

    def test_a_backup_takes_files_and_notes_and_leaves_the_browser(self):
        for name in ("browser", ".oculta", "audio-state"):
            (self.home / name).mkdir()
            (self.home / name / "cookies").write_text("segredo")
        with tempfile.TemporaryDirectory() as notes:
            self.copy.notes_root = notes
            for title in ("Lista: casa/rua?", "Lista: casa/rua?"):
                owner_disk_copy.owner_ask_notes.Notes(notes).create(title, "pão")
            self.assertEqual(self.run_copy(None)["state"], "done")
            self.assertEqual(self.run_copy(None)["state"], "done")
        first, second = sorted(os.listdir(self.disk), key=len)
        self.assertRegex(first, r"^Cópia do OrdaX \d{4}-\d\d-\d\d$")
        self.assertEqual(second, f"{first} (2)")
        self.assertEqual(sorted(os.listdir(self.disk / first)), ["Downloads", "Imagens", "Notas"])
        self.assertEqual((self.disk / first / "Imagens/férias/b.txt").read_text(), "b")
        self.assertEqual(sorted(os.listdir(self.disk / first / "Notas")), ["Lista casa rua (2).txt", "Lista casa rua.txt"])
        self.assertEqual((self.disk / first / "Notas/Lista casa rua.txt").read_text(), "pão")

    def test_a_folder_goes_and_comes_back_whole_and_replaces_nothing(self):
        os.symlink("/etc", self.home / "Imagens/férias/atalho")
        os.mkfifo(self.home / "Imagens/férias/cano")
        state = self.run_copy("/Imagens/férias")
        self.assertEqual((state["state"], state["skipped"], state["bytes"]), ("done", 2, 3_000_001))
        self.assertEqual((self.disk / "férias/dia 1/a.jpg").read_bytes(), b"a" * 3_000_000)
        self.assertEqual(sorted(os.listdir(self.disk / "férias")), ["b.txt", "dia 1"])
        (self.disk / "férias/b.txt").write_text("minha")
        self.assertEqual(self.run_copy("/Imagens/férias")["state"], "done")
        self.assertEqual((self.disk / "férias/b.txt").read_text(), "minha")
        self.assertEqual((self.disk / "férias (2)/b.txt").read_text(), "b")
        self.assertEqual(self.run_copy(f"/{DISK}/férias/b.txt")["to"], "/Downloads")
        self.assertEqual((self.home / "Downloads/b.txt").read_text(), "minha")

    def test_a_full_destination_leaves_no_half_file(self):
        with mock.patch.object(owner_disk_copy.os, "fsync", side_effect=OSError(errno.ENOSPC, "full")):
            self.assertEqual(self.run_copy("/Imagens/férias/b.txt")["state"], "full")
        self.assertEqual(os.listdir(self.disk), [])

    def test_a_rescue_leaves_behind_what_does_not_read_and_goes_on_from_there(self):
        users = self.disk / "Users"
        (users / "podre").mkdir(parents=True)
        for index in range(40):
            (users / f"{index:02}.txt").write_text(f"velho {index}")
            os.utime(users / f"{index:02}.txt", (1_600_000_000, 1_600_000_000))
        bad = {f"{index:02}.txt" for index in range(5, 35)}
        opened, read, real_open, real_list = [], [], os.open, os.listdir

        def open_(name, flags, *more, **where):
            if not flags & os.O_WRONLY and not flags & os.O_DIRECTORY and str(name).endswith(".txt"):
                opened.append(name)
                if name in bad:
                    raise OSError(errno.EIO, "bad spot")
            return real_open(name, flags, *more, **where)

        def list_(place):
            if isinstance(place, int) and os.readlink(f"/proc/self/fd/{place}").endswith("disk/Users/podre"):
                raise OSError(errno.EIO, "bad spot")
            return real_list(place)

        def rescue():
            opened.clear()
            self.copy.rescue(f"/{DISK}/Users", "/Downloads")
            end = time.monotonic() + 20
            while self.copy.state["state"] == "running" and time.monotonic() < end:
                time.sleep(0.01)
            return self.copy.state
        there = self.home / "Downloads/Users"
        with mock.patch.object(owner_disk_copy.os, "open", open_), mock.patch.object(owner_disk_copy.os, "listdir", list_):
            self.assertEqual(rescue()["state"], "failed", "a disk that stops reading is left to rest")
            self.assertEqual(len(real_list(there)), 5)
            state = rescue()
            self.assertEqual((state["state"], state["skipped"]), ("done", 31))
            self.assertEqual(opened, [f"{index:02}.txt" for index in range(30, 40)], "nothing is read twice")
            self.assertEqual(rescue()["bytes"], 0)
        self.assertEqual((there / "39.txt").read_text(), "velho 39")
        self.assertEqual((there / "39.txt").stat().st_mtime, 1_600_000_000)
        notes = sorted(real_list(self.home / "Downloads"))
        self.assertEqual(notes[:3], ["Não copiados (2).txt", "Não copiados (3).txt", "Não copiados.txt"])
        text = (self.home / "Downloads/Não copiados (2).txt").read_text()
        self.assertIn("Users/05.txt\n", text)
        self.assertIn("Users/podre\n", text)
        self.assertEqual(len(real_list(users)), 41, "the disk itself is never changed")

    def test_moving_a_folder_erases_the_original_only_when_all_of_it_arrived(self):
        self.assertEqual(self.run_copy("/Imagens/férias", "/Downloads", True)["state"], "done")
        self.assertFalse((self.home / "Imagens/férias").exists())
        self.assertEqual((self.home / "Downloads/férias/b.txt").read_text(), "b")

        import native_host_server
        real = native_host_server._renameat2_noreplace_between

        def other_disk(source, name, place, new_name):
            if source != place:
                raise OSError(errno.EXDEV, "other disk")
            return real(source, name, place, new_name)
        with mock.patch.object(native_host_server, "_renameat2_noreplace_between", other_disk):
            os.symlink("/etc", self.home / "Downloads/férias/atalho")
            self.assertEqual(self.run_copy("/Downloads/férias", move=True)["state"], "kept")
            self.assertTrue((self.home / "Downloads/férias/dia 1/a.jpg").exists())
            os.unlink(self.home / "Downloads/férias/atalho")
            self.assertEqual(self.run_copy("/Downloads/férias", move=True)["state"], "done")
        self.assertFalse((self.home / "Downloads/férias").exists())
        self.assertEqual((self.disk / "férias (2)/dia 1/a.jpg").stat().st_size, 3_000_000)
        with self.assertRaises(ValueError):
            self.copy.paste("/Imagens", "/Imagens/dentro", True)

    def test_a_worn_spot_costs_one_file_and_a_dead_disk_ends_the_copy(self):
        source = self.home / "Imagens/férias"
        for index in range(40):
            (source / f"f{index:02}").write_bytes(b"x")
        real, bad = os.read, {"names": {"b.txt", "f03"}}

        def read(descriptor, size):
            if Path(os.readlink(f"/proc/self/fd/{descriptor}")).name in bad["names"]:
                raise OSError(errno.EIO, "worn")
            return real(descriptor, size)
        with mock.patch.object(owner_disk_copy.os, "read", read):
            state = self.run_copy("/Imagens/férias")
            self.assertEqual((state["state"], state["skipped"]), ("done", 2))
            self.assertTrue((self.disk / "férias/f39").exists())
            bad["names"] = {f"f{index:02}" for index in range(40)}
            self.assertEqual(self.run_copy("/Imagens/férias")["state"], "failed")

    def test_the_system_keeps_room_to_breathe(self):
        (self.disk / "filme.mkv").write_bytes(b"x")
        with mock.patch.object(owner_disk_copy, "KEEP_FREE", 1 << 60):
            self.assertEqual(self.run_copy(f"/{DISK}/filme.mkv")["state"], "full")
            self.assertEqual(self.run_copy("/Imagens/férias/b.txt")["state"], "done")
        self.assertEqual(os.listdir(self.home / "Downloads"), [])

    def test_one_copy_at_a_time_and_it_can_be_stopped(self):
        real, copy = os.read, self.copy

        def slow(descriptor, size):
            with self.assertRaisesRegex(disks.ExternalDiskError, "copying"):
                copy.paste("/Imagens/férias/b.txt", f"/{DISK}", False)
            copy.stop.set()
            return real(descriptor, size)
        with mock.patch.object(owner_disk_copy.os, "read", slow):
            self.assertEqual(self.run_copy("/Imagens/férias/dia 1/a.jpg")["state"], "stopped")
        self.assertEqual(os.listdir(self.disk), [])

    def test_paths_never_leave_the_owners_space(self):
        for bad in ("/", "/../etc", "Imagens", "", None, 3):
            with self.assertRaises(ValueError):
                self.copy.paste(bad, f"/{DISK}", False)
            if bad != "/":
                with self.assertRaises(ValueError):
                    self.copy.paste("/Imagens", bad, False)
        (self.home / "fora").symlink_to("/etc")
        with self.assertRaises(OSError):
            self.copy.paste("/fora/passwd", f"/{DISK}", False)


if __name__ == "__main__":
    unittest.main()
