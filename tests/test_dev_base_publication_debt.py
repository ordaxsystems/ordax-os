import importlib.util
import unittest
from pathlib import Path
from types import SimpleNamespace

ROOT = Path(__file__).resolve().parents[1]
SPEC = importlib.util.spec_from_file_location(
    "dev_base_publication_debt", ROOT / "tools/ci/dev_base_publication_debt.py")
debt = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(debt)
HEAD, BASE = "a" * 40, "b" * 40


def resolver(relation):
    return SimpleNamespace(resolve_published_source_detailed=lambda head, worktree: {
        "relation": relation, "source_commit": BASE})


class DevBasePublicationDebtTests(unittest.TestCase):
    def test_a_commit_served_by_a_compatible_base_owes_nothing(self):
        for relation in ("exact", "compatible-ancestor"):
            self.assertFalse(debt.owed(HEAD, resolver=resolver(relation))[0], relation)

    def test_an_older_incompatible_base_is_a_debt(self):
        # What devices fall back to when a kernel change was never published.
        self.assertEqual(debt.owed(HEAD, resolver=resolver("latest-published")),
                         (True, "latest-published:" + BASE))

    def test_missing_evidence_publishes(self):
        def fail(head, worktree):
            raise RuntimeError("network")
        broken = SimpleNamespace(resolve_published_source_detailed=fail)
        self.assertEqual(debt.owed(HEAD, resolver=broken), (True, "unverifiable:RuntimeError"))

    def test_uses_the_resolver_the_devices_run(self):
        self.assertTrue(callable(debt.load_resolver().resolve_published_source_detailed))


if __name__ == "__main__":
    unittest.main()
