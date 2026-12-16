"""Anti-drift guard: boot-time runtime mirrors must follow source.json.

The payload the verified Surface EROFS must contain has exactly one
source of truth: bootstrap/surface-runtime/source.json
(required_runtime_paths). Two boot-time mirrors re-state parts of it as
hard gates: required_exec[]/required_files[] in the portable-v2 mount
helper (bootstrap/initramfs/portable_mount.c) and
runtime_base_is_ready()/runtime_is_ready() in the graphical launcher
(system/surface/bin/ordax-surface). When the 2026-12-14 lean profile
removed Xwayland from source.json, the mirrors did not move with it and
both gates rejected the verified lean runtime. This contract pins the
mirrors to the source of truth: every path a mirror demands must be
promised by source.json, and every path a mirror demands as executable
must sit in the executable subset (bin/sbin directories) of the
promised paths. A future profile change must move the mirrors in the
same changeset as source.json, or this test fails.
"""
import json
import re
from pathlib import Path
import unittest

ROOT = Path(__file__).resolve().parents[1]
SOURCE_JSON = ROOT / "bootstrap/surface-runtime/source.json"
PORTABLE_MOUNT_C = ROOT / "bootstrap/initramfs/portable_mount.c"
LAUNCHER = ROOT / "system/surface/bin/ordax-surface"

EXECUTABLE_PREFIXES = ("bin/", "sbin/", "usr/bin/", "usr/sbin/")


def _c_string_array(text, name):
    match = re.search(
        r"static const char \*" + name + r"\[\] = \{(.*?)\};", text, re.DOTALL
    )
    if match is None:
        raise AssertionError(f"{name}[] not found in portable_mount.c")
    return re.findall(r'"([^"]+)"', match.group(1))


def _shell_function_body(text, name):
    match = re.search(
        r"^" + name + r"\(\) \{\n(.*?)^\}", text, re.DOTALL | re.MULTILINE
    )
    if match is None:
        raise AssertionError(f"{name}() not found in ordax-surface")
    return match.group(1)


class SurfaceRuntimeMirrorContractTests(unittest.TestCase):
    def setUp(self):
        contract = json.loads(SOURCE_JSON.read_text(encoding="utf-8"))
        self.required = set(contract["required_runtime_paths"])
        self.executables = {
            path
            for path in self.required
            if path.startswith(EXECUTABLE_PREFIXES)
        }
        self.mount_c = PORTABLE_MOUNT_C.read_text(encoding="utf-8")
        self.launcher = LAUNCHER.read_text(encoding="utf-8")

    def test_mount_helper_exec_mirror_follows_source(self):
        entries = _c_string_array(self.mount_c, "required_exec")
        self.assertTrue(entries, "required_exec[] parsed empty")
        for path in entries:
            self.assertIn(
                path,
                self.executables,
                "portable_mount.c required_exec[] demands an executable "
                "source.json does not promise: " + path,
            )

    def test_mount_helper_file_mirror_follows_source(self):
        entries = _c_string_array(self.mount_c, "required_files")
        self.assertTrue(entries, "required_files[] parsed empty")
        for path in entries:
            self.assertIn(
                path,
                self.required,
                "portable_mount.c required_files[] demands a file "
                "source.json does not promise: " + path,
            )

    def test_launcher_readiness_mirror_follows_source(self):
        body = _shell_function_body(
            self.launcher, "runtime_base_is_ready"
        ) + _shell_function_body(self.launcher, "runtime_is_ready")
        checks = re.findall(r'\[ -([xf]) "\$RUNTIME_ROOT/([^"]+)" \]', body)
        self.assertTrue(checks, "no $RUNTIME_ROOT checks parsed")
        checked = {path for _flag, path in checks}
        # Anchors: the composed hard gate must keep demanding the core
        # payload; if parsing breaks, fail here instead of passing empty.
        self.assertIn("usr/bin/cage", checked)
        self.assertIn("sbin/udevd", checked)
        for flag, path in checks:
            self.assertIn(
                path,
                self.required,
                "ordax-surface readiness gate demands a path source.json "
                "does not promise: " + path,
            )
            if flag == "x":
                self.assertIn(
                    path,
                    self.executables,
                    "ordax-surface readiness gate demands as executable a "
                    "path outside the executable subset of source.json: "
                    + path,
                )

    def test_every_launcher_readiness_helper_follows_source(self):
        # Generalizes the composed-gate test above: ANY *_is_ready()
        # helper in the launcher is a statement about the payload,
        # including helpers not wired into the hard gate today. The
        # 2026-12-14 lean profile left runtime_media_is_ready() and
        # runtime_audio_is_ready() behind as dead helpers demanding
        # payload source.json does not promise (GStreamer plugins,
        # pactl, dbus-run-session); they were removed in their own
        # changeset (F440). This test keeps the whole class closed: a
        # future readiness helper that demands an unpromised path
        # fails here even before anyone wires it into a gate.
        names = re.findall(
            r"^(\w+_is_ready)\(\) \{", self.launcher, re.MULTILINE
        )
        self.assertTrue(names, "no *_is_ready() helpers parsed")
        # Anchors: the composed hard gate must exist, or this test
        # would pass over a launcher that lost its readiness checks.
        self.assertIn("runtime_base_is_ready", names)
        self.assertIn("runtime_is_ready", names)
        for name in names:
            body = _shell_function_body(self.launcher, name)
            checks = re.findall(
                r'\[ -([xf]) "\$RUNTIME_ROOT/([^"]+)" \]', body
            )
            for flag, path in checks:
                if "$" in path:
                    # Templated path (e.g. libgst$plugin.so): the
                    # demanded directory must still hold at least one
                    # promised path, or the helper demands a payload
                    # family the profile does not ship at all.
                    directory = path.split("$", 1)[0].rsplit("/", 1)[0] + "/"
                    self.assertTrue(
                        any(
                            promised.startswith(directory)
                            for promised in self.required
                        ),
                        name + "() demands a path family source.json "
                        "does not promise: " + path,
                    )
                    continue
                self.assertIn(
                    path,
                    self.required,
                    name + "() demands a path source.json does not "
                    "promise: " + path,
                )
                if flag == "x":
                    self.assertIn(
                        path,
                        self.executables,
                        name + "() demands as executable a path outside "
                        "the executable subset of source.json: " + path,
                    )


if __name__ == "__main__":
    unittest.main()
