"""Apps from a pinned ordax-apps commit run on the Owner USB, nowhere else."""
import importlib.util
import json
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
_spec = importlib.util.spec_from_file_location("owner_dev_apps", ROOT / "system/surface/runtime/owner_dev_apps.py")
dev_apps = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(dev_apps)


class OwnerDevAppsTests(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.base = Path(temporary.name)
        self.origin = self.base / "origin"
        app = self.origin / "apps/internet"
        (app / "presentation").mkdir(parents=True)
        (app / "src").mkdir()
        (app / "app.json").write_text('{"id": "internet"}')
        (app / "presentation/manifest.json").write_text("{}")
        (app / "src/runtime.mjs").write_text("export {};")
        (app / "src/atalho.mjs").symlink_to("/etc/passwd")
        (self.origin / "apps/other").mkdir()
        (self.origin / "apps/other/app.json").write_text('{"id": "other"}')
        self.git("init", "-q", ".")
        self.git("add", "-A")
        self.git("-c", "user.name=t", "-c", "user.email=t@t", "commit", "-qm", "x")
        self.commit = self.git("rev-parse", "HEAD").strip()
        self.pin = self.base / "pin.json"
        self.write_pin()

    def git(self, *arguments):
        return subprocess.run(["git", "-C", str(self.origin), *arguments], check=True,
                              capture_output=True, text=True).stdout

    def write_pin(self, **changes):
        self.pin.write_text(json.dumps({
            "$schema": dev_apps.SCHEMA, "repository": dev_apps.REPOSITORY,
            "commit": self.commit, "apps": ["internet"], **changes}))

    def create(self):
        def run(command, **options):
            return subprocess.run([str(self.origin) if part == dev_apps.REPOSITORY else part for part in command],
                                  **options)
        return dev_apps.OwnerDevApps(self.pin, self.base / "store", run=run)

    def test_fetches_only_the_pinned_app_and_serves_it(self):
        (self.base / "store/old").mkdir(parents=True)
        apps = self.create()
        self.assertFalse(apps.index()["ready"])
        self.git("rm", "-q", "--cached", "apps/internet/src/atalho.mjs")
        (self.origin / "apps/internet/src/atalho.mjs").unlink()
        self.git("-c", "user.name=t", "-c", "user.email=t@t", "commit", "-qm", "y")
        self.commit = self.git("rev-parse", "HEAD").strip()
        self.write_pin()
        apps = self.create()
        apps.fetch()
        self.assertTrue(apps.ready())
        self.assertEqual([path.name for path in (self.base / "store").iterdir()], [self.commit])
        self.assertFalse((apps.root / "other").exists())
        entry = apps.index()["apps"][0]
        self.assertEqual(entry["component"]["id"], "internet")
        kind, body = apps.file(entry["base"] + "src/runtime.mjs")
        self.assertTrue(kind.startswith("text/javascript"))
        self.assertEqual(body, b"export {};")

    def test_nothing_outside_the_app_is_served(self):
        apps = self.create()
        apps.root.parent.mkdir()
        shutil.copytree(self.origin / "apps", apps.root, symlinks=True)
        prefix = f"{dev_apps.PREFIX}internet/{self.commit}/"
        for path in (prefix + "../other/app.json", prefix + "src/atalho.mjs", prefix + ".git", prefix, prefix + "src",
                     prefix.replace("internet", "other") + "app.json",
                     f"{dev_apps.PREFIX}internet/{'0' * 40}/app.json", prefix + "src//runtime.mjs"):
            self.assertIsNone(apps.file(path), path)

    def test_the_pin_is_strict_and_stable_never_uses_it(self):
        for change in ({"repository": "https://github.com/outro/repo"}, {"commit": "main"}, {"apps": []},
                       {"apps": ["../x"]}):
            self.write_pin(**change)
            with self.assertRaises(ValueError):
                self.create()
        self.assertIsNone(dev_apps.create("stable-mvp", str(ROOT / "system")))
        self.assertIsNotNone(dev_apps.create("owner-development", str(ROOT / "system"), str(self.base / "s")))


if __name__ == "__main__":
    unittest.main()
