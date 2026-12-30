from __future__ import annotations

import hashlib
import io
import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest import mock
import urllib.error

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "system/services/mcp-agent"))
import forge_files  # noqa: E402

RELAY = "https://relay.test"


class Answer(io.BytesIO):
    def __init__(self, data: bytes, headers: dict | None = None) -> None:
        super().__init__(data)
        self.headers = headers or {}


class ForgeFilesTests(unittest.TestCase):
    def setUp(self) -> None:
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.folder = Path(folder.name)
        self.file = self.folder / "video.mp4"

    def test_only_the_owners_own_forge_is_an_address(self):
        good = f"{RELAY}/v1/enviar/ct_1-a"
        self.assertEqual(forge_files.relay_address(good, RELAY, "enviar"), good)
        for bad in ("https://outro.test/v1/enviar/a", f"{RELAY}/v1/baixar/a", f"{good}?x=1", f"{good}/..", "http://relay.test/v1/enviar/a",
                    "https://eu@relay.test/v1/enviar/a", "file:///etc/passwd", None):
            with self.assertRaises(forge_files.FileRefused, msg=bad):
                forge_files.relay_address(bad, RELAY, "enviar")

    def test_a_large_file_goes_in_parts_skips_what_arrived_and_survives_a_cut(self):
        data = bytes(range(250))
        self.file.write_bytes(data)
        seen, cut = [], [True]

        def fetch(request, timeout):
            rest = request.full_url.removeprefix(f"{RELAY}/v1/enviar/a")
            if rest == "/partes/e/3" and cut.pop() if cut else False:
                raise ConnectionResetError()
            seen.append((request.get_method(), rest, request.data))
            return Answer(json.dumps({"envio": "e", "partes": 3, "parte_bytes": 100, "recebidas": [1]} if rest == "/partes" else {"id": "art"}).encode())

        with mock.patch.object(forge_files, "ONE_PIECE", 10):
            sent = forge_files.push(f"{RELAY}/v1/enviar/a", RELAY, self.file, 60, fetch=fetch, sleep=lambda _s: None)
        self.assertEqual([item[:2] for item in seen], [("POST", "/partes"), ("PUT", "/partes/e/2"), ("PUT", "/partes/e/3"), ("POST", "/partes/e/fim")])
        self.assertEqual([seen[1][2], seen[2][2]], [data[100:200], data[200:]])
        self.assertEqual(sent, {"bytes": 250, "sha256": hashlib.sha256(data).hexdigest(), "artifact": {"id": "art"}})

    def test_a_refusal_and_the_stop_button_end_it(self):
        self.file.write_bytes(b"x")

        def refuse(request, timeout):
            raise urllib.error.HTTPError(request.full_url, 410, "", {}, io.BytesIO(b"venceu"))

        with self.assertRaisesRegex(forge_files.FileRefused, "410.*venceu"):
            forge_files.push(f"{RELAY}/v1/enviar/a", RELAY, self.file, 60, fetch=refuse)
        with self.assertRaisesRegex(forge_files.FileRefused, "PARAR"):
            forge_files.push(f"{RELAY}/v1/enviar/a", RELAY, self.file, 60, stopped=lambda: True, fetch=refuse)

    def pull(self, target: Path, answer: Answer, **options):
        return forge_files.pull(f"{RELAY}/v1/baixar/a", RELAY, target, 60, fetch=lambda _request, timeout: answer, **options)

    def test_a_download_is_whole_or_nothing_and_never_leaves_the_folder(self):
        named = {"Content-Disposition": 'attachment; filename="../../fora.mp4"', "Content-Length": "3"}
        got = self.pull(self.folder, Answer(b"abc", named))
        self.assertEqual((got["target"], got["target"].read_bytes()), (self.folder / ".._.._fora.mp4", b"abc"))
        self.file.write_bytes(b"antigo")
        with self.assertRaisesRegex(forge_files.FileRefused, "Já existe"):
            self.pull(self.file, Answer(b"abc"))
        with self.assertRaisesRegex(forge_files.FileRefused, "inteiro"):
            self.pull(self.file, Answer(b"ab", {"Content-Length": "3"}), overwrite=True)
        self.assertEqual(self.file.read_bytes(), b"antigo")
        self.pull(self.file, Answer(b"novo"), overwrite=True)
        self.assertEqual(self.file.read_bytes(), b"novo")

        def refuse(_path):
            raise PermissionError("não")
        with self.assertRaises(forge_files.FileRefused):
            self.pull(self.folder / "x", Answer(b"abc"), allowed=refuse)
        self.assertEqual(sorted(item.name for item in self.folder.iterdir()), [".._.._fora.mp4", "video.mp4"])


if __name__ == "__main__":
    unittest.main()
