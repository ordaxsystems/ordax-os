"""The cheap runtime build must stay pinned and in step with the canonical profile."""
import json
from pathlib import Path
import re
import unittest

ROOT = Path(__file__).resolve().parents[1]
RUNTIME = ROOT / "bootstrap/surface-runtime"
DELTA = RUNTIME / "delta"


class SurfaceRuntimeDeltaTests(unittest.TestCase):
    def test_every_input_is_pinned(self):
        lock = json.loads((DELTA / "sources.json").read_text())
        self.assertRegex(lock["base_sha256"], r"\A[0-9a-f]{64}\Z")
        for item in lock["sources"]:
            if "git" in item:
                self.assertRegex(item["commit"], r"\A[0-9a-f]{40}\Z", item["name"])
            else:
                self.assertRegex(item["sha256"], r"\A[0-9a-f]{64}\Z", item["name"])
        for deb in lock["ubuntu_noble_headers"]:
            self.assertRegex(deb["sha256"], r"\A[0-9a-f]{64}\Z", deb["package"])
        names = [item["name"] for item in lock["sources"]]
        script = (DELTA / "build.sh").read_text()
        for name in set(re.findall(r"\bsrc ([a-z0-9-]+)", script)) - {"buildroot"}:
            self.assertIn(name, names)

    def test_delta_and_canonical_profile_ship_the_same_items(self):
        assemble = (DELTA / "assemble.py").read_text()
        required = json.loads((RUNTIME / "source.json").read_text())["required_runtime_paths"]
        for plugin in ("va", "video4linux2", "videorate", "jpeg", "ogg", "vorbis", "id3demux"):
            self.assertIn(f"libgst{plugin}.so", assemble)
            self.assertIn(f"usr/lib/gstreamer-1.0/libgst{plugin}.so", required)
        for path in ("usr/sbin/cupsd", "usr/libexec/bluetooth/bluetoothd",
                     "usr/share/fonts/ordax/Twemoji.Mozilla.ttf"):
            self.assertIn(path, required)

    def test_nothing_announces_or_browses_the_network(self):
        script = (DELTA / "build.sh").read_text()
        self.assertIn("--with-dnssd=no", script)
        self.assertIn("usr/sbin/cups-browsed", (DELTA / "assemble.py").read_text())


if __name__ == "__main__":
    unittest.main()
