#!/usr/bin/env python3
"""Owner disk: usage by state area, bounded cache-only cleanup + receipt."""
import os, sys, tempfile, time, unittest
from pathlib import Path
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "system/surface/runtime"))
from owner_disk import KNOWN_CACHE_DIRS, clean_caches, disk_usage

def put(root, rel, data=b"x", mtime=None):
    p = root / rel; p.parent.mkdir(parents=True, exist_ok=True); p.write_bytes(data)
    if mtime is not None:
        os.utime(p, (mtime, mtime))
    return p

def fixture(t):
    r = Path(t) / "state"
    put(r, "home/documentos/contrato.pdf", b"o" * 100)       # owner data
    put(r, "home/cache/foto.jpg", b"o" * 50)                 # named cache, still owner data
    put(r, "ordax/captures/foto.png", b"c" * 40)             # owner data
    put(r, "ordax/backups/backup.tar.gz", b"b" * 60)         # owner data
    put(r, "ordax/runtime/bin/app", b"s" * 70)               # system
    put(r, "ordax/cache/a.bin", b"a" * 30)
    put(r, "ordax/cache/sub/b.bin", b"b" * 20)
    put(r, "ordax/tmp/c.tmp", b"c" * 10)
    put(r, "ordax/runtime/__pycache__/mod.pyc", b"p" * 15)   # nested system cache
    put(r, ".cache/d.bin", b"d" * 5)
    return r

class Usage(unittest.TestCase):
    def test_areas_kinds_and_totals(self):
        with tempfile.TemporaryDirectory() as t:
            r = fixture(t)
            d = disk_usage(r)
            self.assertTrue(d["ok"]); self.assertEqual(d["schema"], "ordax.owner-disk/1")
            areas = {a["name"]: a for a in d["areas"]}
            self.assertEqual(areas["home"]["kind"], "owner-data")
            self.assertEqual(areas["home"]["bytes"], 150)
            self.assertFalse(areas["home"]["cleanable"])
            self.assertEqual(areas["ordax/captures"]["kind"], "owner-data")
            self.assertEqual(areas["ordax/runtime"]["kind"], "system")
            self.assertEqual(areas["ordax/cache"]["kind"], "cache")
            self.assertTrue(areas["ordax/cache"]["cleanable"])
            self.assertEqual(areas["ordax/cache"]["bytes"], 50)
            # total counts top level only (ordax/* breakout must not double)
            self.assertEqual(d["totalBytes"], 150 + 5 + (40 + 60 + 70 + 15 + 50 + 10))
            self.assertEqual(d["cache"]["cleanableBytes"], 50 + 10 + 15 + 5)
            self.assertIn("ordax/runtime/__pycache__", d["cache"]["dirs"])
            self.assertGreater(d["filesystem"]["totalBytes"], 0)
            self.assertFalse(d["truncated"])

    def test_hardlinks_count_once_and_cleanable_is_honest(self):
        with tempfile.TemporaryDirectory() as t:
            r = Path(t) / "state"
            shared = put(r, "home/a.bin", b"x" * 1000)
            os.link(shared, r / "home/b.bin")
            (r / "cache").mkdir(parents=True)
            os.link(shared, r / "cache/c.bin")  # link outside cache keeps it
            only_cache = put(r, "cache/d.bin", b"y" * 500)
            os.link(only_cache, r / "cache/e.bin")  # all links in cache
            d = disk_usage(r)
            self.assertEqual(d["totalBytes"], 1500)  # each inode once
            areas = {a["name"]: a for a in d["areas"]}
            self.assertEqual(areas["home"]["bytes"], 1000)
            self.assertEqual(d["cache"]["bytes"], 1500)
            self.assertEqual(d["cache"]["cleanableBytes"], 500)
            receipt = clean_caches(r)
            self.assertTrue(receipt["ok"])
            self.assertEqual(receipt["bytesFreed"], 500)
            self.assertTrue(shared.exists())
            self.assertFalse(only_cache.exists())
    def test_missing_root_and_bounded_scan_fail_soft(self):
        self.assertEqual(disk_usage("/nonexistent-ordax")["reason"],
                         "state-root-unavailable")
        self.assertEqual(disk_usage("/")["reason"], "state-root-unavailable")
        with tempfile.TemporaryDirectory() as t:
            d = disk_usage(fixture(t), max_entries=2)
            self.assertTrue(d["ok"]); self.assertTrue(d["truncated"])
    def test_symlinks_never_followed(self):
        with tempfile.TemporaryDirectory() as t:
            r = fixture(t); outside = put(Path(t), "fora/segredo.txt", b"s" * 999)
            (r / "ordax/cache/link").symlink_to(outside)
            (r / "atalho").symlink_to(Path(t) / "fora")
            d = disk_usage(r)
            areas = {a["name"]: a for a in d["areas"]}
            self.assertEqual(areas["atalho"]["bytes"], 0)
            self.assertEqual(areas["ordax/cache"]["bytes"], 50)  # target not counted

class Clean(unittest.TestCase):
    def test_receipt_and_owner_data_untouched(self):
        with tempfile.TemporaryDirectory() as t:
            r = fixture(t)
            receipt = clean_caches(r)
            self.assertTrue(receipt["ok"]); self.assertFalse(receipt["ownerDataTouched"])
            self.assertEqual(receipt["bytesFreed"], 80)
            self.assertEqual(receipt["bytesWouldFree"], 80)
            self.assertEqual(receipt["filesRemoved"], 5)
            self.assertGreaterEqual(receipt["dirsRemoved"], 1)  # ordax/cache/sub
            per = {c["path"]: c for c in receipt["perCache"]}
            self.assertEqual(per["ordax/cache"]["bytesFreed"], 50)
            for kept in ("home/documentos/contrato.pdf", "home/cache/foto.jpg",
                         "ordax/captures/foto.png", "ordax/backups/backup.tar.gz",
                         "ordax/runtime/bin/app"):
                self.assertTrue((r / kept).exists(), kept)
            for gone in ("ordax/cache/a.bin", "ordax/tmp/c.tmp",
                         "ordax/runtime/__pycache__/mod.pyc", ".cache/d.bin"):
                self.assertFalse((r / gone).exists(), gone)
            self.assertTrue((r / "ordax/cache").is_dir())  # cache dir itself stays
            again = clean_caches(r)  # idempotent
            self.assertEqual((again["bytesFreed"], again["filesRemoved"]), (0, 0))
    def test_dry_run_deletes_nothing(self):
        with tempfile.TemporaryDirectory() as t:
            r = fixture(t)
            receipt = clean_caches(r, dry_run=True)
            self.assertTrue(receipt["dryRun"])
            self.assertEqual(receipt["bytesFreed"], 0)
            self.assertEqual(receipt["bytesWouldFree"], 80)
            self.assertTrue((r / "ordax/cache/a.bin").exists())
    def test_bounded_by_bytes_and_files_oldest_first(self):
        with tempfile.TemporaryDirectory() as t:
            r = Path(t) / "state"; now = time.time()
            put(r, "ordax/cache/velho.bin", b"v" * 40, mtime=now - 300)
            put(r, "ordax/cache/meio.bin", b"m" * 40, mtime=now - 200)
            put(r, "ordax/cache/novo.bin", b"n" * 40, mtime=now - 100)
            receipt = clean_caches(r, max_bytes=50)
            self.assertTrue(receipt["bounded"])
            self.assertLessEqual(receipt["bytesFreed"], 50)
            self.assertFalse((r / "ordax/cache/velho.bin").exists())  # oldest first
            self.assertTrue((r / "ordax/cache/novo.bin").exists())
            receipt = clean_caches(r, max_files=1)
            self.assertEqual(receipt["filesRemoved"], 1)
            self.assertFalse((r / "ordax/cache/meio.bin").exists())
            self.assertTrue((r / "ordax/cache/novo.bin").exists())
    def test_min_age_and_only_allowlist(self):
        with tempfile.TemporaryDirectory() as t:
            r = fixture(t)
            receipt = clean_caches(r, min_age_seconds=3600)
            self.assertEqual(receipt["filesRemoved"], 0)
            self.assertGreater(receipt["skipped"], 0)
            receipt = clean_caches(r, only=["ordax/tmp"])
            self.assertEqual(receipt["bytesFreed"], 10)
            self.assertTrue((r / "ordax/cache/a.bin").exists())
            for bad in (["home"], ["../fora"], ["ordax/captures"], "ordax/tmp"):
                receipt = clean_caches(r, only=bad)
                self.assertFalse(receipt["ok"], bad)
                self.assertIn(receipt["reason"], ("unknown-cache-dir", "only-invalid"))
            self.assertTrue((r / "home/cache/foto.jpg").exists())
    def test_symlinked_cache_dir_and_link_entries(self):
        with tempfile.TemporaryDirectory() as t:
            r = fixture(t)
            segredo = put(Path(t), "fora/segredo.txt", b"s" * 999)
            (r / "ordax/cache/link").symlink_to(segredo)
            (r / "tmp").symlink_to(Path(t) / "fora")  # allowlisted name, but a link
            receipt = clean_caches(r)
            self.assertTrue(receipt["ok"])
            self.assertTrue(segredo.exists())  # target never touched
            self.assertFalse((r / "ordax/cache/link").exists())  # link itself gone
            self.assertTrue((r / "tmp").is_symlink())  # skipped, not followed/removed
            self.assertIn({"path": "tmp", "reason": "symlink-cache-dir-skipped"},
                          receipt["errors"])
            self.assertEqual(receipt["bytesFreed"], 80)  # link frees 0
    def test_invalid_arguments_fail_soft(self):
        with tempfile.TemporaryDirectory() as t:
            r = fixture(t)
            self.assertEqual(clean_caches("/nonexistent-ordax")["reason"],
                             "state-root-unavailable")
            self.assertEqual(clean_caches(r, max_bytes=0)["reason"], "max-bytes-invalid")
            self.assertEqual(clean_caches(r, max_files=-1)["reason"], "max-files-invalid")
            self.assertEqual(clean_caches(r, min_age_seconds=-5)["reason"], "min-age-invalid")
            self.assertTrue((r / "ordax/cache/a.bin").exists())
    def test_allowlist_has_no_owner_paths(self):
        for rel in KNOWN_CACHE_DIRS:
            self.assertNotIn(rel.split("/")[0],
                             ("home", "documents", "downloads", "workspace"))
            self.assertNotIn("..", rel)

class ProgressAndTotals(unittest.TestCase):
    def test_many_areas_aggregate_without_losing_total_or_biggest(self):
        with tempfile.TemporaryDirectory() as t:
            r = Path(t) / "state"
            for i in range(300):
                put(r, f"a{i:03d}/f", b"x" * 100)
            put(r, "zzzz-big/f", b"x" * 100_000)  # biggest, alphabetically last
            d = disk_usage(r)
            self.assertTrue(d["ok"]); self.assertFalse(d["truncated"])
            self.assertEqual(d["totalBytes"], 300 * 100 + 100_000)
            areas = {a["name"]: a for a in d["areas"]}
            self.assertEqual(areas["zzzz-big"]["bytes"], 100_000)
            agg = areas["other-areas"]
            self.assertGreater(agg["aggregatedAreas"], 0)
            self.assertEqual(sum(a["bytes"] for a in d["areas"]), d["totalBytes"])
            self.assertLessEqual(len(d["areas"]), 256)
    def test_single_file_larger_than_budget_is_deletable(self):
        with tempfile.TemporaryDirectory() as t:
            r = Path(t) / "state"; now = time.time()
            put(r, "cache/huge.bin", b"h" * 6000, mtime=now - 300)
            put(r, "cache/small.bin", b"s" * 10, mtime=now - 100)
            receipt = clean_caches(r, max_bytes=5000)
            self.assertFalse((r / "cache/huge.bin").exists())  # progress, not stuck
            self.assertEqual(receipt["bytesFreed"], 6000)
            self.assertTrue(receipt["bounded"])
            self.assertTrue((r / "cache/small.bin").exists())  # rest stays bounded
            receipt = clean_caches(r, max_bytes=5000)
            self.assertEqual(receipt["bytesFreed"], 10)
    def test_dry_run_receipt_field_the_ui_reads(self):
        with tempfile.TemporaryDirectory() as t:
            r = fixture(t)
            receipt = clean_caches(r, dry_run=True)
            self.assertEqual(receipt["bytesWouldFree"], 80)
            ui = (ROOT / "system/surface/ui/owner-system-controls.mjs").read_text()
            self.assertIn("r?.bytesWouldFree", ui)
            self.assertNotIn("r?.cleanableBytes ?? r?.bytes", ui)

if __name__ == "__main__":
    unittest.main()
