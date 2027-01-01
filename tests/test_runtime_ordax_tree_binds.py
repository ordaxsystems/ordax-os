"""/ordax/state and /ordax/workspace must exist inside the runtime chroot.

After the versioned-rootfs pivot the host /ordax is the slot's own directory
(bootstrap only). A plain /ordax bind then left the Supervisor in
first-run-pending forever: no Git discovery, no update, no error.
"""
from pathlib import Path
import os
import subprocess
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
SURFACE = (ROOT / "system/surface/bin/ordax-surface").read_text(encoding="utf-8")
PULL = (ROOT / "bootstrap/dev-base/ordax-pull").read_text(encoding="utf-8")

# A bind is a symlink here; busybox applets run as the host tools.
TOOL = """#!/bin/sh
case "$1" in
  mount) shift; echo "mount $*" >>"$LOG"; for last; do :; done
         src=$3; rmdir "$last" 2>/dev/null; ln -s "$src" "$last" ;;
  umount) echo "umount $2" >>"$LOG"; rm "$2" && mkdir "$2" ;;
  *) exec "$@" ;;
esac
"""


def function(source, name):
    marker = f"\n{name}() {{\n"
    assert source.count(marker) == 1, name
    return marker + source.split(marker, 1)[1].split("\n}\n", 1)[0] + "\n}\n"


class RuntimeOrdaxTreeTests(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name)
        self.runtime = self.root / "runtime"
        (self.runtime / "ordax").mkdir(parents=True)
        (self.root / "ordax/bootstrap").mkdir(parents=True)
        for name in ("state", "workspace"):
            (self.root / name).mkdir()
            (self.root / name / "proof").write_text(name, encoding="utf-8")
        self.tool = self.root / "tool"
        self.tool.write_text(TOOL, encoding="utf-8")
        self.tool.chmod(0o755)
        self.log = self.root / "log"
        self.log.touch()

    def run_shell(self, body, **env):
        return subprocess.run(
            ["/bin/sh", "-eu", "-c", body], text=True, capture_output=True, check=True,
            env={**os.environ, "LOG": str(self.log), "HOST_LOG": "/dev/null",
                 "RUNTIME_ROOT": str(self.runtime), **env}).stdout

    def surface(self, action, profile="owner-development"):
        body = "ORDAX_TREE_PIVOTED=0\n" + "".join(
            function(SURFACE, name) for name in
            ("bind_runtime_ordax_tree", "release_runtime_ordax_tree"))
        body = body.replace("/bin/busybox", str(self.tool))
        for path in ("/ordax/bootstrap /state /workspace", "/ordax/state ]", "/ordax/workspace ]",
                     "! -d /state ]", "! -d /workspace ]", "bind /ordax "):
            self.assertIn(path, body)
        body = (body.replace("/ordax/bootstrap /state /workspace",
                             "$H/ordax/bootstrap $H/state $H/workspace")
                .replace("-d /ordax/", "-d $H/ordax/").replace("! -d /", "! -d $H/")
                .replace("bind /ordax ", "bind $H/ordax "))
        return self.run_shell(body + action, H=str(self.root), DISTRIBUTION_PROFILE=profile)

    def test_pivoted_boot_exposes_state_and_workspace_and_releases_them(self):
        output = self.surface(
            "bind_runtime_ordax_tree\ncat $RUNTIME_ROOT/ordax/state/proof "
            "$RUNTIME_ROOT/ordax/workspace/proof\nrelease_runtime_ordax_tree\n")
        self.assertEqual(output, "stateworkspace")
        self.assertEqual(list((self.runtime / "ordax").iterdir()), [])
        # Mount points never dirty the slot's own /ordax.
        self.assertEqual([p.name for p in (self.root / "ordax").iterdir()], ["bootstrap"])

    def test_what_a_busy_surface_left_mounted_is_not_covered_by_another(self):
        self.surface("bind_runtime_ordax_tree\nbind_runtime_ordax_tree\n")
        self.assertEqual(len(self.log.read_text().splitlines()), 3)

    def test_unpivoted_and_stable_keep_the_single_bind(self):
        self.surface("bind_runtime_ordax_tree\n", profile="stable-mvp")
        self.assertEqual(len(self.log.read_text().splitlines()), 1)

    def test_standalone_pull_binds_the_pivoted_tree_and_releases_it(self):
        git = self.runtime / "usr/bin/git"
        git.parent.mkdir(parents=True)
        git.write_text("#!/bin/sh\n", encoding="utf-8")
        git.chmod(0o755)
        body = 'bb() { command "$@"; }\nRUNTIME_WORKSPACE_BIND_CREATED=0\n' + "".join(
            function(PULL, name) for name in
            ("runtime_git_available", "runtime_mount", "runtime_umount",
             "ensure_runtime_workspace_bind", "release_runtime_workspace_bind"))
        output = self.run_shell(
            body + "runtime_git_available && exit 9\nensure_runtime_workspace_bind\n"
            "runtime_git_available\ncat $SURFACE_RUNTIME_ROOT/ordax/workspace/proof\n"
            "release_runtime_workspace_bind\nif runtime_git_available; then exit 9; fi\n",
            SURFACE_RUNTIME_ROOT=str(self.runtime), RUNTIME_MOUNT_BIN=str(self.tool),
            RUNTIME_ORDAX_DIR=str(self.root / "ordax"),
            RUNTIME_STATE_DIR=str(self.root / "state"),
            RUNTIME_WORKSPACE_DIR=str(self.root / "workspace"))
        self.assertEqual(output, "workspace")
        self.assertEqual(list((self.runtime / "ordax").iterdir()), [])


if __name__ == "__main__":
    unittest.main()
