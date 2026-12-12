import contextlib
import hashlib
import importlib.util
import inspect
import io
import json
import os
from pathlib import Path
import stat
import tarfile
import tempfile
import unittest
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
RUNTIME = ROOT / "system" / "surface" / "runtime"
spec = importlib.util.spec_from_file_location(
    "owner_state_backup", RUNTIME / "owner_state_backup.py"
)
backup = importlib.util.module_from_spec(spec)
spec.loader.exec_module(backup)

SECRET = "owner-key-secret-0123456789"
WIFI_SECRET = "wifi-password-secret"


def write(path: Path, data: bytes, mode: int = 0o644) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(data)
    os.chmod(path, mode)
    return path


def read_member(archive: Path, name: str) -> bytes:
    with tarfile.open(archive, "r:gz") as tar:
        return tar.extractfile(name).read()


def manifest_of(archive: Path) -> dict:
    return json.loads(read_member(archive, "manifest.json"))


def rebuild(archive: Path, out: Path, transform) -> Path:
    """Copy an archive applying transform(name, data, info) -> (name, data, type, link)."""
    with tarfile.open(archive, "r:gz") as src, tarfile.open(out, "w:gz") as dst:
        for member in src.getmembers():
            data = src.extractfile(member).read() if member.isfile() else None
            outcome = transform(member.name, data, member)
            if outcome is None:
                continue
            name, data, kind, link = outcome
            info = tarfile.TarInfo(name)
            info.mode = member.mode
            info.mtime = member.mtime
            if kind == "dir":
                info.type = tarfile.DIRTYPE
                dst.addfile(info)
            elif kind == "symlink":
                info.type = tarfile.SYMTYPE
                info.linkname = link
                dst.addfile(info)
            else:
                info.size = len(data)
                dst.addfile(info, io.BytesIO(data))
    return out


class OwnerStateBackupTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.base = Path(self.tmp.name)
        self.state = self.base / "state"
        write(self.state / "ordax" / "mcp" / "key", SECRET.encode(), 0o600)
        write(
            self.state / "network" / "wifi.json",
            json.dumps({"ssid": "Casa", "password": WIFI_SECRET}).encode(),
            0o600,
        )
        write(self.state / "preferences.json", b'{"theme":"dark"}')
        write(self.state / "bin" / "tool.sh", b"#!/bin/sh\n", 0o755)
        (self.state / "empty-dir").mkdir(parents=True)

    def tearDown(self):
        self.tmp.cleanup()

    def export(self, dest=None, **kwargs):
        dest = dest or (self.base / "backup.tar.gz")
        result = backup.export_owner_state(self.state, dest, **kwargs)
        self.assertTrue(result["ok"], result)
        return dest, result

    # -- export -----------------------------------------------------------

    def test_roundtrip_includes_key_and_wifi_but_manifest_has_no_secret(self):
        archive, result = self.export()
        self.assertTrue(result["complete"])
        self.assertEqual(stat.S_IMODE(archive.stat().st_mode), 0o600)
        manifest = manifest_of(archive)
        self.assertEqual(manifest["schema"], backup.SCHEMA)
        manifest_text = json.dumps(manifest)
        self.assertNotIn(SECRET, manifest_text)
        self.assertNotIn(WIFI_SECRET, manifest_text)
        by_path = {item["path"]: item for item in manifest["files"]}
        self.assertEqual(
            by_path["ordax/mcp/key"]["sha256"],
            hashlib.sha256(SECRET.encode()).hexdigest(),
        )
        self.assertEqual(read_member(archive, "state/ordax/mcp/key"), SECRET.encode())

        dest = self.base / "restored"
        restored = backup.restore_owner_state(archive, dest)
        self.assertTrue(restored["ok"], restored)
        self.assertEqual((dest / "ordax/mcp/key").read_bytes(), SECRET.encode())
        self.assertEqual(stat.S_IMODE((dest / "ordax/mcp/key").stat().st_mode), 0o600)
        self.assertEqual(stat.S_IMODE((dest / "bin/tool.sh").stat().st_mode), 0o700)
        self.assertTrue((dest / "empty-dir").is_dir())
        self.assertIn(WIFI_SECRET, (dest / "network/wifi.json").read_text())

    def test_excludes_caches_tmp_partial_and_large_quarantine_only(self):
        write(self.state / "cache" / "big.bin", b"x" * 100)
        write(self.state / "app" / ".cache" / "x", b"x")
        write(self.state / "tmp" / "scratch", b"x")
        write(self.state / "download.part", b"x")
        write(self.state / "state.lock", b"x")
        write(self.state / "quarantine" / "small.bin", b"keep me")
        write(self.state / "quarentena" / "huge.bin", b"y" * 2048)
        archive, result = self.export(max_quarantine_file_bytes=1024)
        paths = set(result["files"])
        self.assertIn("quarantine/small.bin", paths)
        for gone in ("cache/big.bin", "app/.cache/x", "tmp/scratch",
                     "download.part", "state.lock", "quarentena/huge.bin"):
            self.assertNotIn(gone, paths)
        reasons = {item["path"]: item["reason"] for item in result["excluded"]}
        self.assertEqual(reasons["quarentena/huge.bin"], "quarantine_large")

        archive2, result2 = self.export(self.base / "full.tar.gz", include_caches=True)
        self.assertIn("cache/big.bin", result2["files"])
        self.assertIn("quarentena/huge.bin", result2["files"])

    def test_symlink_inside_root_included_outside_skipped(self):
        outside = write(self.base / "outside.txt", b"outside")
        os.symlink(self.state / "preferences.json", self.state / "prefs-link.json")
        os.symlink(outside, self.state / "escape-link.txt")
        os.symlink(self.state / "ordax", self.state / "dir-link")
        archive, result = self.export()
        self.assertIn("prefs-link.json", result["files"])
        self.assertNotIn("escape-link.txt", result["files"])
        dest = self.base / "restored"
        self.assertTrue(backup.restore_owner_state(archive, dest)["ok"])
        self.assertFalse((dest / "prefs-link.json").is_symlink())
        self.assertEqual((dest / "prefs-link.json").read_bytes(), b'{"theme":"dark"}')
        self.assertFalse((dest / "escape-link.txt").exists())

    def test_destination_inside_state_root_excludes_itself(self):
        archive = self.state / "backup.tar.gz"
        result = backup.export_owner_state(self.state, archive)
        self.assertTrue(result["ok"], result)
        self.assertNotIn("backup.tar.gz", result["files"])
        self.assertTrue(backup.inspect_owner_state_backup(archive)["ok"])

    def test_overwrite_refused_then_allowed_and_missing_root_named_pt_en(self):
        archive, _ = self.export()
        again = backup.export_owner_state(self.state, archive)
        self.assertFalse(again["ok"])
        self.assertEqual(again["errors"][0]["code"], "destination_exists")
        self.assertTrue(backup.export_owner_state(self.state, archive, overwrite=True)["ok"])

        missing = backup.export_owner_state(self.base / "nope", self.base / "x.tar.gz")
        self.assertEqual(missing["errors"][0]["code"], "state_root_not_found")
        self.assertIn("não encontrada", missing["errors"][0]["message"])
        missing_en = backup.export_owner_state(
            self.base / "nope", self.base / "x.tar.gz", lang="en"
        )
        self.assertIn("not found", missing_en["errors"][0]["message"])
        self.assertTrue(missing_en["errors"][0]["messagePt"])

    def test_source_changed_during_export_aborts_without_archive(self):
        archive = self.base / "backup.tar.gz"
        real = backup._sha256_file

        def lying_hash(path):
            digest, size = real(path)
            if Path(path).name == "preferences.json":
                return "0" * 64, size
            return digest, size

        with mock.patch.object(backup, "_sha256_file", lying_hash):
            result = backup.export_owner_state(self.state, archive)
        self.assertFalse(result["ok"])
        self.assertEqual(result["errors"][0]["code"], "source_changed")
        self.assertFalse(archive.exists())
        self.assertEqual(list(self.base.glob(".backup.tar.gz.tmp-*")), [])

    def test_no_passphrase_parameter_by_design(self):
        for func in (backup.export_owner_state, backup.restore_owner_state):
            params = inspect.signature(func).parameters
            self.assertNotIn("passphrase", params)
            self.assertNotIn("password", params)
        self.assertIn("0600", backup.__doc__)

    def test_empty_state_exports_and_restores(self):
        empty = self.base / "empty"
        empty.mkdir()
        archive = self.base / "empty.tar.gz"
        result = backup.export_owner_state(empty, archive)
        self.assertTrue(result["ok"], result)
        self.assertEqual(result["warnings"][0]["code"], "empty_state")
        dest = self.base / "empty-restored"
        restored = backup.restore_owner_state(archive, dest)
        self.assertTrue(restored["ok"], restored)
        self.assertEqual(restored["restoredFiles"], 0)

    # -- inspect / validation --------------------------------------------

    def test_inspect_reports_without_contents_and_missing_archive(self):
        archive, _ = self.export()
        info = backup.inspect_owner_state_backup(archive)
        self.assertTrue(info["ok"], info)
        self.assertEqual(info["manifest"]["fileCount"], len(info["files"]))
        self.assertNotIn(SECRET, json.dumps(info))
        missing = backup.inspect_owner_state_backup(self.base / "nope.tar.gz")
        self.assertEqual(missing["errors"][0]["code"], "archive_not_found")
        garbage = write(self.base / "garbage.tar.gz", b"not a tarball")
        bad = backup.inspect_owner_state_backup(garbage)
        self.assertEqual(bad["errors"][0]["code"], "archive_invalid")

    def test_tampered_file_hash_mismatch_dest_untouched(self):
        archive, _ = self.export()
        tampered = rebuild(
            archive, self.base / "tampered.tar.gz",
            lambda name, data, m: (
                name,
                b'{"theme":"blue"}' if name == "state/preferences.json" else data,
                "dir" if m.isdir() else "file",
                None,
            ),
        )
        dest = self.base / "dest"
        write(dest / "preferences.json", b"original")
        result = backup.restore_owner_state(tampered, dest)
        self.assertFalse(result["ok"])
        self.assertEqual(result["errors"][0]["code"], "hash_mismatch")
        self.assertEqual((dest / "preferences.json").read_bytes(), b"original")
        self.assertFalse((dest / "ordax").exists())

    def test_path_traversal_member_refused(self):
        archive, _ = self.export()

        def add_evil(name, data, member):
            return name, data, "dir" if member.isdir() else "file", None

        evil = self.base / "evil.tar.gz"
        with tarfile.open(archive, "r:gz") as src, tarfile.open(evil, "w:gz") as dst:
            for member in src.getmembers():
                data = src.extractfile(member).read() if member.isfile() else None
                info = tarfile.TarInfo(member.name)
                info.mode, info.mtime = member.mode, member.mtime
                if member.isdir():
                    info.type = tarfile.DIRTYPE
                    dst.addfile(info)
                else:
                    info.size = len(data)
                    dst.addfile(info, io.BytesIO(data))
            info = tarfile.TarInfo("../evil.txt")
            info.size = 4
            dst.addfile(info, io.BytesIO(b"evil"))
        dest = self.base / "dest"
        result = backup.restore_owner_state(evil, dest)
        self.assertFalse(result["ok"])
        self.assertEqual(result["errors"][0]["code"], "unsafe_path")
        self.assertFalse((self.base / "evil.txt").exists())
        self.assertFalse(dest.exists())

    def test_manifest_listing_traversal_path_refused(self):
        archive, _ = self.export()
        manifest = manifest_of(archive)
        manifest["files"].append(
            {"path": "../evil.txt", "size": 4, "sha256": "0" * 64, "mode": 0o644, "mtime": 0}
        )
        forged = rebuild(
            archive, self.base / "forged.tar.gz",
            lambda name, data, m: (
                name,
                json.dumps(manifest).encode() if name == "manifest.json" else data,
                "dir" if m.isdir() else "file",
                None,
            ),
        )
        result = backup.restore_owner_state(forged, self.base / "dest")
        self.assertFalse(result["ok"])
        self.assertEqual(result["errors"][0]["code"], "unsafe_path")

    def test_symlink_extra_and_duplicate_members_refused(self):
        archive, _ = self.export()
        linked = rebuild(
            archive, self.base / "linked.tar.gz",
            lambda name, data, m: (
                (name, None, "symlink", "/etc/passwd")
                if name == "state/preferences.json"
                else (name, data, "dir" if m.isdir() else "file", None)
            ),
        )
        result = backup.restore_owner_state(linked, self.base / "d1")
        self.assertEqual(result["errors"][0]["code"], "symlink_member")

        extra = self.base / "extra.tar.gz"
        with tarfile.open(archive, "r:gz") as src, tarfile.open(extra, "w:gz") as dst:
            for member in src.getmembers():
                data = src.extractfile(member).read() if member.isfile() else None
                info = tarfile.TarInfo(member.name)
                if member.isdir():
                    info.type = tarfile.DIRTYPE
                    dst.addfile(info)
                else:
                    info.size = len(data)
                    dst.addfile(info, io.BytesIO(data))
            info = tarfile.TarInfo("state/sneaky.txt")
            info.size = 1
            dst.addfile(info, io.BytesIO(b"x"))
        result = backup.restore_owner_state(extra, self.base / "d2")
        self.assertEqual(result["errors"][0]["code"], "extra_member")

        dup = self.base / "dup.tar.gz"
        with tarfile.open(archive, "r:gz") as src, tarfile.open(dup, "w:gz") as dst:
            for member in src.getmembers():
                data = src.extractfile(member).read() if member.isfile() else None
                for _ in range(2 if member.name == "state/preferences.json" else 1):
                    info = tarfile.TarInfo(member.name)
                    if member.isdir():
                        info.type = tarfile.DIRTYPE
                        dst.addfile(info)
                    else:
                        info.size = len(data)
                        dst.addfile(info, io.BytesIO(data))
        result = backup.restore_owner_state(dup, self.base / "d3")
        self.assertEqual(result["errors"][0]["code"], "duplicate_member")

    def test_missing_manifest_and_limits(self):
        plain = self.base / "plain.tar.gz"
        with tarfile.open(plain, "w:gz") as tar:
            info = tarfile.TarInfo("state/x.txt")
            info.size = 1
            tar.addfile(info, io.BytesIO(b"x"))
        result = backup.restore_owner_state(plain, self.base / "dest")
        self.assertEqual(result["errors"][0]["code"], "manifest_missing")

        archive, _ = self.export()
        limited = backup.restore_owner_state(archive, self.base / "d", max_total_bytes=4)
        self.assertEqual(limited["errors"][0]["code"], "limit_exceeded")
        self.assertFalse((self.base / "d").exists())

    def test_file_ancestor_of_another_path_refused_before_touching_dest(self):
        # Crafted manifest: file "a" plus file "a/b" (and a dir under a
        # file).  Per-path checks all pass, but no filesystem can hold
        # both; inspect must refuse and restore must not create the dest.
        for dirs, paths in (([], ["a", "a/b"]), (["a/b"], ["a"])):
            files = [
                {
                    "path": path,
                    "size": 1,
                    "sha256": hashlib.sha256(b"x").hexdigest(),
                    "mode": 0o600,
                    "mtime": 1,
                }
                for path in paths
            ]
            manifest = {
                "schema": backup.SCHEMA,
                "createdAt": "2026-01-01T00:00:00+00:00",
                "sourceRootName": "state",
                "fileCount": len(files),
                "totalBytes": len(files),
                "complete": True,
                "dirs": dirs,
                "files": files,
                "excluded": [],
            }
            archive = self.base / "crafted.tar.gz"
            with tarfile.open(archive, "w:gz") as tar:
                blob = json.dumps(manifest).encode()
                info = tarfile.TarInfo("manifest.json")
                info.size = len(blob)
                tar.addfile(info, io.BytesIO(blob))
                for rel_dir in dirs:
                    info = tarfile.TarInfo(f"state/{rel_dir}/")
                    info.type = tarfile.DIRTYPE
                    tar.addfile(info)
                for path in paths:
                    info = tarfile.TarInfo(f"state/{path}")
                    info.size = 1
                    tar.addfile(info, io.BytesIO(b"x"))
            inspected = backup.inspect_owner_state_backup(archive)
            self.assertFalse(inspected["ok"], inspected)
            self.assertEqual(inspected["errors"][0]["code"], "manifest_invalid")
            dest = self.base / "crafted-dest"
            result = backup.restore_owner_state(archive, dest)
            self.assertFalse(result["ok"], result)
            self.assertFalse(dest.exists())

    # -- restore semantics -------------------------------------------------

    def test_restore_keeps_prior_files_in_rollback_and_unrelated_files(self):
        archive, _ = self.export()
        dest = self.base / "dest"
        write(dest / "preferences.json", b"previous")
        write(dest / "unrelated.txt", b"mine")
        result = backup.restore_owner_state(archive, dest)
        self.assertTrue(result["ok"], result)
        self.assertEqual((dest / "preferences.json").read_bytes(), b'{"theme":"dark"}')
        self.assertEqual((dest / "unrelated.txt").read_bytes(), b"mine")
        rollback = Path(result["rollbackDir"])
        self.assertEqual((rollback / "preferences.json").read_bytes(), b"previous")
        self.assertEqual(stat.S_IMODE(rollback.stat().st_mode), 0o700)
        # Rollback dir is excluded from a later export of the same root.
        again = backup.export_owner_state(dest, self.base / "again.tar.gz")
        self.assertTrue(again["ok"], again)
        self.assertFalse(any("rollback" in p for p in again["files"]))

    def test_restore_mid_commit_failure_rolls_back(self):
        archive, _ = self.export()
        dest = self.base / "dest"
        write(dest / "preferences.json", b"previous-prefs")
        write(dest / "ordax" / "mcp" / "key", b"previous-key", 0o600)
        real_replace = os.replace
        staged_commits = {"count": 0}

        def flaky_replace(src, dst):
            if Path(src).name.startswith(".ordax-restore-"):
                staged_commits["count"] += 1
                if staged_commits["count"] == 3:
                    raise OSError("simulated commit failure")
            return real_replace(src, dst)

        with mock.patch.object(backup.os, "replace", flaky_replace):
            result = backup.restore_owner_state(archive, dest)
        self.assertFalse(result["ok"], result)
        self.assertTrue(result["rolledBack"], result)
        self.assertEqual(result["errors"][0]["code"], "restore_failed_rolled_back")
        self.assertEqual((dest / "preferences.json").read_bytes(), b"previous-prefs")
        self.assertEqual((dest / "ordax/mcp/key").read_bytes(), b"previous-key")
        # Files that did not exist before are gone again; no staged litter.
        self.assertFalse((dest / "network/wifi.json").exists())
        self.assertEqual(list(dest.rglob(".ordax-restore-*")), [])

    def test_dest_symlink_component_and_dir_conflict_refused(self):
        archive, _ = self.export()
        dest = self.base / "dest"
        elsewhere = self.base / "elsewhere"
        elsewhere.mkdir()
        dest.mkdir()
        os.symlink(elsewhere, dest / "network")
        result = backup.restore_owner_state(archive, dest)
        self.assertFalse(result["ok"])
        self.assertEqual(result["errors"][0]["code"], "dest_symlink")
        self.assertEqual(list(elsewhere.iterdir()), [])

        dest2 = self.base / "dest2"
        (dest2 / "preferences.json").mkdir(parents=True)
        result2 = backup.restore_owner_state(archive, dest2)
        self.assertEqual(result2["errors"][0]["code"], "dest_conflict")

    def test_dest_final_symlink_replaced_not_followed(self):
        archive, _ = self.export()
        dest = self.base / "dest"
        victim = write(self.base / "victim.txt", b"victim")
        dest.mkdir()
        os.symlink(victim, dest / "preferences.json")
        result = backup.restore_owner_state(archive, dest)
        self.assertTrue(result["ok"], result)
        self.assertEqual(victim.read_bytes(), b"victim")
        self.assertFalse((dest / "preferences.json").is_symlink())
        self.assertEqual((dest / "preferences.json").read_bytes(), b'{"theme":"dark"}')

    def test_setuid_mode_in_archive_is_masked(self):
        archive, _ = self.export()
        manifest = manifest_of(archive)
        for item in manifest["files"]:
            if item["path"] == "preferences.json":
                item["mode"] = 0o4755
        forged = rebuild(
            archive, self.base / "setuid.tar.gz",
            lambda name, data, m: (
                name,
                json.dumps(manifest).encode() if name == "manifest.json" else data,
                "dir" if m.isdir() else "file",
                None,
            ),
        )
        dest = self.base / "dest"
        self.assertTrue(backup.restore_owner_state(forged, dest)["ok"])
        self.assertEqual(stat.S_IMODE((dest / "preferences.json").stat().st_mode), 0o700)

    def test_large_file_and_non_utf8_name_fail_soft(self):
        payload = bytes(range(256)) * 12000  # ~3 MB, several chunks
        write(self.state / "big.bin", payload)
        fd = os.open(os.fsencode(self.state) + b"/bad-\xff-name", os.O_CREAT | os.O_WRONLY)
        os.write(fd, b"x")
        os.close(fd)
        archive, result = self.export()
        self.assertFalse(result["complete"])
        self.assertIn("non_utf8_name", {item["reason"] for item in result["excluded"]})
        dest = self.base / "restored"
        self.assertTrue(backup.restore_owner_state(archive, dest)["ok"])
        self.assertEqual((dest / "big.bin").read_bytes(), payload)

    def test_suggested_name_unique_within_same_second_and_prune_keeps_newest(self):
        from datetime import datetime, timezone
        moment = datetime(2026, 12, 12, 12, 0, 0, 123456, tzinfo=timezone.utc)
        self.assertEqual(
            backup.suggested_backup_name(moment),
            "ordax-owner-state-20261212-120000-123456.tar.gz",
        )
        folder = self.base / "backups"; folder.mkdir()
        for index in range(7):
            child = write(folder / f"ordax-owner-state-20261212-12000{index}-000000.tar.gz", b"x")
            os.utime(child, (1000 + index, 1000 + index))
        write(folder / "keep-me.txt", b"x")
        pruned = backup.prune_owner_backups(folder, keep=5)
        self.assertEqual(len(pruned), 2)
        self.assertEqual(len(list(folder.glob("ordax-owner-state-*.tar.gz"))), 5)
        self.assertTrue((folder / "keep-me.txt").exists())

    def test_in_root_symlink_dir_marks_backup_incomplete(self):
        os.symlink(self.state / "ordax", self.state / "dir-link")
        _archive, result = self.export()
        self.assertFalse(result["complete"])
        self.assertTrue(any(w["path"] == "dir-link" for w in result["warnings"]))

    def test_restore_prunes_older_rollback_dirs_keeping_newest_two(self):
        archive, _result = self.export()
        dest = self.base / "dest"
        write(dest / "preferences.json", b"previous")
        for index in range(3):
            stale = dest / f".ordax-backup-rollback-2026010{index}-000000-aaaa"
            stale.mkdir(parents=True); write(stale / "old.txt", b"old")
            os.utime(stale, (1000 + index, 1000 + index))
        result = backup.restore_owner_state(archive, dest)
        self.assertTrue(result["ok"], result)
        remaining = sorted(p.name for p in dest.iterdir() if "rollback" in p.name)
        self.assertEqual(len(remaining), 2)
        self.assertIn(Path(result["rollbackDir"]).name, remaining)

    def test_cli_export_inspect_restore(self):
        archive = self.base / "cli.tar.gz"
        dest = self.base / "cli-restored"
        with contextlib.redirect_stdout(io.StringIO()):
            self.assertEqual(backup._main(["export", str(self.state), str(archive)]), 0)
            self.assertEqual(backup._main(["inspect", str(archive)]), 0)
            self.assertEqual(backup._main(["restore", str(archive), str(dest)]), 0)
            self.assertEqual(backup._main(["inspect", str(self.base / "nope.tar.gz")]), 1)
        self.assertEqual((dest / "ordax/mcp/key").read_bytes(), SECRET.encode())

    def test_interrupted_commit_recovers_on_next_restore(self):
        archive, _ = self.export()
        dest = self.base / "dest"
        dest.mkdir()
        write(dest / "preferences.json", b"old-prefs")
        real_replace = os.replace
        calls = [0]
        def power_loss(src, dst):
            calls[0] += 1
            if calls[0] == 3:
                raise KeyboardInterrupt
            return real_replace(src, dst)
        backup.os.replace = power_loss
        try:
            with self.assertRaises(KeyboardInterrupt):
                backup.restore_owner_state(archive, dest)
        finally:
            backup.os.replace = real_replace
        # Mixed state on disk, but the journal survived.
        journals = list(dest.glob(".ordax-backup-rollback-*/restore-journal.json"))
        self.assertEqual(len(journals), 1)
        self.assertEqual(json.loads(journals[0].read_text())["state"], "committing")
        result = backup.restore_owner_state(archive, dest)
        self.assertTrue(result["ok"], result)
        self.assertEqual(len(result["recoveredInterrupted"]), 1)
        self.assertEqual((dest / "preferences.json").read_bytes(), b'{"theme":"dark"}')
        self.assertEqual(list(dest.glob(".ordax-restore-*.tmp")), [])
        self.assertEqual(
            json.loads(journals[0].read_text())["state"], "recovered"
        )

    def test_recovery_covers_between_renames_and_new_file(self):
        dest = self.base / "dest"
        rollback = dest / ".ordax-backup-rollback-manual"
        write(rollback / "a.txt", b"old-a")          # dest missing: between renames
        write(dest / "b.txt", b"new-b")              # no prior: committed new file
        write(dest / "c.txt", b"old-c")              # never touched
        write(dest / ".ordax-restore-deadbeef.tmp", b"staged")
        (rollback / "restore-journal.json").write_text(json.dumps({
            "schema": "ordax.owner-state-restore-journal/1",
            "state": "committing",
            "entries": [
                {"path": "a.txt", "hadPrior": True},
                {"path": "b.txt", "hadPrior": False},
                {"path": "c.txt", "hadPrior": True},
            ],
        }))
        result = backup.recover_interrupted_restore(dest)
        self.assertTrue(result["ok"], result)
        self.assertEqual((dest / "a.txt").read_bytes(), b"old-a")
        self.assertFalse((dest / "b.txt").exists())
        self.assertEqual((dest / "c.txt").read_bytes(), b"old-c")
        self.assertFalse((dest / ".ordax-restore-deadbeef.tmp").exists())
        again = backup.recover_interrupted_restore(dest)
        self.assertEqual(again, {"ok": True, "recovered": [], "errors": []})

    def test_unhonourable_journal_refuses_new_restore(self):
        archive, _ = self.export()
        dest = self.base / "dest"
        rollback = dest / ".ordax-backup-rollback-broken"
        rollback.mkdir(parents=True)
        (rollback / "restore-journal.json").write_text("{not json")
        result = backup.restore_owner_state(archive, dest)
        self.assertFalse(result["ok"])
        self.assertEqual(result["errors"][0]["code"], "rollback_failed")
        self.assertFalse((dest / "preferences.json").exists())


class ExportVerificationTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name) / "state"
        write(self.root / "ordax" / "note.txt", b"hello")
        self.dest = Path(self.tmp.name) / "backups" / "b.tar.gz"

    def test_export_is_verified_before_publish(self):
        result = backup.export_owner_state(self.root, self.dest)
        self.assertTrue(result["ok"], result)
        self.assertTrue(result["verified"])
        self.assertTrue(backup.inspect_owner_state_backup(self.dest)["ok"])

    def test_failed_verification_discards_and_keeps_previous(self):
        first = backup.export_owner_state(self.root, self.dest)
        self.assertTrue(first["ok"], first)
        before = self.dest.read_bytes()
        write(self.root / "ordax" / "note.txt", b"changed")
        with mock.patch.object(
            backup, "_validate_archive",
            return_value=(None, [{"code": "hash_mismatch"}]),
        ):
            result = backup.export_owner_state(self.root, self.dest, overwrite=True)
        self.assertFalse(result["ok"])
        self.assertEqual(result["errors"][0]["code"], "archive_verification_failed")
        self.assertEqual(self.dest.read_bytes(), before)
        self.assertEqual(list(self.dest.parent.glob(".*.tmp-*")), [])

    def test_disk_full_is_named_insufficient_space(self):
        import errno as errno_mod
        with mock.patch.object(
            backup.os, "fsync",
            side_effect=OSError(errno_mod.ENOSPC, "No space left on device"),
        ):
            result = backup.export_owner_state(self.root, self.dest)
        self.assertFalse(result["ok"])
        self.assertEqual(result["errors"][0]["code"], "insufficient_space")
        self.assertFalse(self.dest.exists())


if __name__ == "__main__":
    unittest.main()
