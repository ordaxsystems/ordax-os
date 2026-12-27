"""The Files window stays inside the owner's folders and never deletes."""
import importlib.util
import os
import tempfile
import unittest
from pathlib import Path

SOURCE = Path(__file__).resolve().parents[1] / "system/surface/runtime/owner_files.py"
_spec = importlib.util.spec_from_file_location("owner_files", SOURCE)
owner_files = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(owner_files)


class OwnerFilesShelfTests(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name).resolve()
        (self.root / "browser").mkdir()
        self.shelf = owner_files.Shelf(self.root)
        self.shelf.list()

    def names(self, path=""):
        return [row["name"] for row in self.shelf.list(path)]

    def test_home_shows_only_the_owner_folders(self):
        self.assertEqual(self.names(), ["Documentos", "Downloads", "Imagens"])

    def test_nothing_outside_is_reachable(self):
        (self.root / "Documentos/atalho").symlink_to("/etc")
        self.assertEqual(self.names("Documentos"), [])
        for path in ("..", "Documentos/../browser", "browser", "Documentos/atalho", "../../etc"):
            with self.assertRaises((PermissionError, ValueError)):
                self.shelf.list(path)

    def test_create_rename_and_trash(self):
        self.shelf.new_folder("Documentos", "Contas")
        (self.root / "Documentos/nota.txt").write_text("oi")
        self.assertEqual(self.names("Documentos"), ["Contas", "nota.txt"])
        self.shelf.rename("Documentos/nota.txt", "aviso.txt")
        with self.assertRaises(FileExistsError):
            self.shelf.rename("Documentos/aviso.txt", "Contas")
        self.assertEqual(self.shelf.trash("Documentos/aviso.txt"), "aviso.txt")
        (self.root / "Documentos/aviso.txt").write_text("outro")
        self.assertEqual(self.shelf.trash("Documentos/aviso.txt"), "aviso (2).txt")
        self.assertEqual((self.root / ".Lixeira/aviso.txt").read_text(), "oi")

    def test_main_folders_and_bad_names_are_refused(self):
        for action in (lambda: self.shelf.trash("Documentos"), lambda: self.shelf.rename("Imagens", "x"),
                       lambda: self.shelf.new_folder("", "x")):
            with self.assertRaises(PermissionError):
                action()
        for name in ("", "..", "a/b", ".oculto"):
            with self.assertRaises(ValueError):
                self.shelf.new_folder("Documentos", name)

    def test_times_follow_the_owner_zone(self):
        self.assertEqual(owner_files.local_time(0, "America/Sao_Paulo"), "31/12/1969 21:00")
        self.assertRegex(owner_files.local_time(0, "Lugar/Nenhum"), "1969|1970")

    def test_sizes_read_naturally(self):
        self.assertEqual([owner_files.human_size(n) for n in (12, 1536, 5 * 1024 ** 3)],
                         ["12 B", "1,5 KB", "5,0 GB"])


if __name__ == "__main__":
    unittest.main()
