import importlib.util, json, os, stat, sys, tempfile, unittest
from pathlib import Path
ROOT = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location(
    "owner_devtools", ROOT / "system/surface/runtime/owner_devtools.py")
devtools = importlib.util.module_from_spec(spec); spec.loader.exec_module(devtools)

class PackagesTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(); base = Path(self.tmp.name)
        self.bin = base / "bin"; self.bin.mkdir()
        self.state = base / "state"; self.state.mkdir()
        self.log = base / "argv.log"
        for name, body in {
            "python3": '#!/bin/sh\necho "python3 $@" >> "$LOG"\n'
                       'case "$*" in *"--version"*) echo "pip 24.0";; '
                       '*"list"*) echo \'[{"name":"requests","version":"2.32.3"}]\';; esac\n',
            "npm": '#!/bin/sh\necho "npm $@" >> "$LOG"\n'
                   'case "$*" in *"list"*) echo \'{"dependencies":{"left-pad":{"version":"1.3.0"}}}\';; esac\n',
        }.items():
            f = self.bin / name; f.write_text(body); f.chmod(0o755)
        env = {"PATH": str(self.bin), "LOG": str(self.log)}
        self.tools = devtools.OwnerDevtools(
            checkout_roots=(base,), state_roots=(self.state,), environ=env,
            local_install_root=None)
    def tearDown(self): self.tmp.cleanup()
    def test_status_list_install_remove(self):
        status = self.tools.dispatch("packages.status", {})
        self.assertEqual([m["available"] for m in status["managers"]], [True, True])
        listed = self.tools.dispatch("packages.list", {"manager": "pip"})
        self.assertEqual(listed["packages"], [{"name": "requests", "version": "2.32.3"}])
        listed = self.tools.dispatch("packages.list", {"manager": "npm"})
        self.assertEqual(listed["packages"][0]["name"], "left-pad")
        self.tools.dispatch("packages.install", {"manager": "pip", "name": "requests==2.32.3"})
        self.tools.dispatch("packages.remove", {"manager": "npm", "name": "@scope/pkg"})
        log = self.log.read_text()
        self.assertIn("install --user", log); self.assertIn("uninstall -g @scope/pkg", log)
    def test_injection_refused(self):
        for bad in ["--index-url=http://x", "a;rm -rf /", "https://x/y.tgz", "../etc", "-r req.txt"]:
            with self.assertRaises(devtools.OwnerDevtoolsError):
                self.tools.dispatch("packages.install", {"manager": "pip", "name": bad})
        with self.assertRaises(devtools.OwnerDevtoolsError):
            self.tools.dispatch("packages.list", {"manager": "apt"})
    def test_unavailable_honest(self):
        tools = devtools.OwnerDevtools(checkout_roots=("/tmp",),
            state_roots=(self.state,), environ={"PATH": ""}, local_install_root=None)
        status = tools.dispatch("packages.status", {})
        self.assertEqual([m["available"] for m in status["managers"]], [False, False])

if __name__ == "__main__": unittest.main()
