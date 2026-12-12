"""Workflows install Ubuntu-archive packages only.

Run 48950016573 died before building anything: `apt-get update` failed
on the runner's third-party Microsoft repository (403 Forbidden), even
though every package the workflows install comes from the Ubuntu
archive. Retrying cannot fix a forbidden third-party repo, so every
host `sudo apt-get update` in a workflow must first drop the
runner's third-party apt sources, keeping only `ubuntu.sources`.
The non-sudo `apt-get update --error-on=any` calls inside the
digest-pinned snapshot containers are out of scope: those images
already replace every source with the pinned Ubuntu snapshot.
"""

import pathlib
import unittest

ROOT = pathlib.Path(__file__).resolve().parents[1]
PRUNE = (
    "sudo find /etc/apt/sources.list.d -maxdepth 1 -type f "
    "! -name 'ubuntu.sources' -delete"
)


class WorkflowAptUbuntuOnlyTest(unittest.TestCase):
    def test_every_apt_update_prunes_third_party_sources_first(self):
        workflows = sorted((ROOT / ".github" / "workflows").glob("*.yml"))
        self.assertTrue(workflows)
        checked = 0
        for workflow in workflows:
            lines = workflow.read_text(encoding="utf-8").splitlines()
            for index, line in enumerate(lines):
                if "sudo apt-get update" not in line or line.lstrip().startswith("#"):
                    continue
                checked += 1
                window = "\n".join(lines[max(0, index - 3) : index])
                self.assertIn(
                    PRUNE,
                    window,
                    f"{workflow.name}:{index + 1} runs apt-get update "
                    "without pruning third-party runner apt sources first",
                )
        self.assertGreater(checked, 0)


if __name__ == "__main__":
    unittest.main()
