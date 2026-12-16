#!/usr/bin/env python3
"""Allocate the next anti-downgrade release sequence for a sequenced release.

This is operator step 0 of the native signing ceremony, run BEFORE the
release-manifest builder: it burns the next release_sequence into the
operator-private ledger and prints it. It is NOT a signer, publisher or
release activator: it never signs and never publishes. The number is burned
before use and is never handed back; an aborted ceremony leaves a gap,
which the contract allows (it requires never-reuse, not never-skip).

The next number is max(local ledger high water, highest sequence attested
by a verified published envelope) + 1, so a lost or stale ledger can never
reissue a number that already shipped.
"""
from __future__ import annotations

import argparse
import json
import os
from pathlib import Path
import re
import stat
import subprocess
import sys
import tempfile

REPO = "ordaxsystems/ordax-os"
REPORT_SCHEMA = "prototype-ordax.release-sequence-allocation/1"
LEDGER_SCHEMA = "prototype-ordax.release-sequence-ledger/1"
ENVELOPE_ASSET_NAME = "release-envelope.json"
MAX_RELEASE_SEQUENCE = (1 << 63) - 1
COMMAND_TIMEOUT_SECONDS = 120
VERIFY_TIMEOUT_SECONDS = 30


class AllocationError(ValueError):
    pass


def command(args: list[str], *, timeout: int = COMMAND_TIMEOUT_SECONDS) -> str:
    try:
        completed = subprocess.run(
            args, capture_output=True, text=True, encoding="utf-8",
            check=True, timeout=timeout,
        )
    except (OSError, subprocess.CalledProcessError, subprocess.TimeoutExpired) as exc:
        # Do not dump auth headers, tokens, shell environment or subprocess output.
        raise AllocationError(f"required command failed: {args[0]}") from exc
    return completed.stdout.strip()


def command_bytes(args: list[str], *, timeout: int = COMMAND_TIMEOUT_SECONDS) -> bytes:
    try:
        completed = subprocess.run(
            args, capture_output=True, check=True, timeout=timeout,
        )
    except (OSError, subprocess.CalledProcessError, subprocess.TimeoutExpired) as exc:
        raise AllocationError(f"required command failed: {args[0]}") from exc
    return completed.stdout


def strict_json_object(data: bytes, label: str) -> dict:
    def parse(pairs):
        out = {}
        for key, value in pairs:
            if key in out:
                raise AllocationError(f"duplicate JSON key in {label}: {key}")
            out[key] = value
        return out

    try:
        parsed = json.loads(data.decode("utf-8"), object_pairs_hook=parse)
    except (UnicodeError, json.JSONDecodeError) as exc:
        raise AllocationError(f"invalid JSON in {label}") from exc
    if not isinstance(parsed, dict):
        raise AllocationError(f"expected JSON object in {label}")
    return parsed


def load_trust_key_id(trust: Path) -> str:
    try:
        mode = trust.lstat().st_mode
    except OSError as exc:
        raise AllocationError("release trust anchor is unavailable") from exc
    if trust.is_symlink() or not stat.S_ISREG(mode):
        raise AllocationError("release trust anchor is not a regular file")
    anchor = strict_json_object(trust.read_bytes(), "release trust anchor")
    key_id = anchor.get("key_id")
    if not isinstance(key_id, str) or not key_id:
        raise AllocationError("release trust anchor has no key_id")
    return key_id


def require_agent(agent: Path) -> None:
    try:
        mode = agent.lstat().st_mode
    except OSError as exc:
        raise AllocationError("release verification agent is unavailable") from exc
    if agent.is_symlink() or not stat.S_ISREG(mode):
        raise AllocationError("release verification agent is not a regular file")


def require_plain_directory(path: Path, label: str) -> None:
    try:
        mode = path.lstat().st_mode
    except OSError as exc:
        raise AllocationError(f"{label} is unavailable") from exc
    if path.is_symlink() or not stat.S_ISDIR(mode):
        raise AllocationError(f"{label} is not a plain directory")


def read_ledger_high_water(ledger: Path, key_id: str) -> int:
    """Return the ledger high water; a missing ledger is first use (zero)."""
    require_plain_directory(ledger.parent, "release sequence ledger directory")
    try:
        mode = ledger.lstat().st_mode
    except FileNotFoundError:
        return 0
    except OSError as exc:
        raise AllocationError("release sequence ledger is unavailable") from exc
    if ledger.is_symlink() or not stat.S_ISREG(mode):
        raise AllocationError("release sequence ledger is not a regular file")
    data = strict_json_object(ledger.read_bytes(), "release sequence ledger")
    if set(data) != {"$schema", "key_id", "last_allocated", "last_source_commit"}:
        raise AllocationError("release sequence ledger has unexpected fields")
    if data["$schema"] != LEDGER_SCHEMA:
        raise AllocationError("release sequence ledger schema is not recognized")
    if data["key_id"] != key_id:
        raise AllocationError(
            "release sequence ledger belongs to another signing key"
        )
    last = data["last_allocated"]
    if (
        isinstance(last, bool)
        or not isinstance(last, int)
        or last < 0
        or last > MAX_RELEASE_SEQUENCE
    ):
        raise AllocationError("release sequence ledger high water is invalid")
    commit = data["last_source_commit"]
    if not isinstance(commit, str) or re.fullmatch(r"[0-9a-f]{40}", commit) is None:
        raise AllocationError("release sequence ledger source commit is invalid")
    return last


def fsync_directory(path: Path) -> None:
    if os.name != "posix":
        return
    fd = os.open(path, os.O_RDONLY)
    try:
        os.fsync(fd)
    finally:
        os.close(fd)


def write_ledger(ledger: Path, key_id: str, last_allocated: int, source_commit: str) -> None:
    payload = {
        "$schema": LEDGER_SCHEMA,
        "key_id": key_id,
        "last_allocated": last_allocated,
        "last_source_commit": source_commit,
    }
    data = (json.dumps(payload, indent=2) + "\n").encode("utf-8")
    fd, temp_name = tempfile.mkstemp(prefix=ledger.name + ".", dir=ledger.parent)
    try:
        with os.fdopen(fd, "wb") as stream:
            stream.write(data)
            stream.flush()
            os.fsync(stream.fileno())
        os.replace(temp_name, ledger)
    except BaseException:
        try:
            os.unlink(temp_name)
        except OSError:
            pass
        raise
    fsync_directory(ledger.parent)


def acquire_lock(ledger: Path) -> Path:
    lock = ledger.parent / (ledger.stem + ".lock")
    try:
        fd = os.open(lock, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    except FileExistsError as exc:
        raise AllocationError(
            "release sequence ledger lock is present; another allocation may "
            "be in progress or a lock was left behind - inspect it before "
            "removing it manually"
        ) from exc
    except OSError as exc:
        raise AllocationError(
            "release sequence ledger lock could not be created"
        ) from exc
    os.close(fd)
    return lock


def release_lock(lock: Path) -> None:
    try:
        lock.unlink()
    except OSError:
        pass


def enumerate_releases(repo: str) -> list[dict]:
    """Enumerate every release of the repo, drafts included, or refuse."""
    releases: list[dict] = []
    for page in range(1, 21):
        raw = command([
            "gh", "api", f"repos/{repo}/releases?per_page=100&page={page}",
        ])
        try:
            page_data = json.loads(raw)
        except json.JSONDecodeError as exc:
            raise AllocationError(
                "cannot parse canonical releases inventory"
            ) from exc
        if not isinstance(page_data, list) or len(page_data) > 100:
            raise AllocationError("invalid canonical releases inventory")
        for entry in page_data:
            if not isinstance(entry, dict):
                raise AllocationError("invalid release inventory entry")
        releases.extend(page_data)
        if len(page_data) < 100:
            return releases
    raise AllocationError("canonical releases inventory exceeds review limit")


def envelope_asset_id(release: dict) -> int | None:
    assets = release.get("assets")
    if not isinstance(assets, list):
        raise AllocationError("published release asset inventory is invalid")
    found: int | None = None
    for asset in assets:
        if not isinstance(asset, dict):
            raise AllocationError("published release asset inventory is invalid")
        if asset.get("name") != ENVELOPE_ASSET_NAME:
            continue
        asset_id = asset.get("id")
        if type(asset_id) is not int or asset_id <= 0:
            raise AllocationError(
                "release envelope asset has no valid immutable ID"
            )
        if found is not None:
            raise AllocationError(
                "published release has ambiguous envelope assets"
            )
        found = asset_id
    return found


def verify_envelope_sequence(agent: Path, envelope_path: Path, trust: Path) -> int | None:
    raw = command(
        [
            str(agent), "verify-envelope",
            "--envelope", str(envelope_path),
            "--trust", str(trust),
        ],
        timeout=VERIFY_TIMEOUT_SECONDS,
    )
    result = strict_json_object(
        raw.encode("utf-8"), "release verification result"
    )
    if set(result) != {"status", "source_commit", "artifact_count", "release_sequence"}:
        raise AllocationError("release verification result has unexpected fields")
    if result["status"] != "verified":
        raise AllocationError("release agent did not verify a published envelope")
    sequence = result["release_sequence"]
    if sequence is not None and (
        isinstance(sequence, bool)
        or not isinstance(sequence, int)
        or sequence < 1
        or sequence > MAX_RELEASE_SEQUENCE
    ):
        raise AllocationError("release verification result sequence is invalid")
    return sequence


def published_max_sequence(repo: str, agent: Path, trust: Path) -> int:
    sequences: list[int] = []
    with tempfile.TemporaryDirectory() as temporary:
        scratch = Path(temporary)
        for index, release in enumerate(enumerate_releases(repo)):
            asset_id = envelope_asset_id(release)
            if asset_id is None:
                continue
            envelope_path = scratch / f"release-envelope-{index}.json"
            envelope_path.write_bytes(command_bytes([
                "gh", "api",
                f"repos/{repo}/releases/assets/{asset_id}",
                "-H", "Accept: application/octet-stream",
            ]))
            sequence = verify_envelope_sequence(agent, envelope_path, trust)
            if sequence is not None:
                sequences.append(sequence)
    return max(sequences, default=0)


def allocate(*, ledger: Path, source_commit: str, agent: Path, trust: Path,
             repo: str) -> dict:
    if re.fullmatch(r"[0-9a-f]{40}", source_commit) is None:
        raise AllocationError("invalid exact source commit")
    require_agent(agent)
    key_id = load_trust_key_id(trust)
    lock = acquire_lock(ledger)
    try:
        high_water = read_ledger_high_water(ledger, key_id)
        published = published_max_sequence(repo, agent, trust)
        candidate = max(high_water, published) + 1
        if candidate > MAX_RELEASE_SEQUENCE:
            raise AllocationError("release sequence space is exhausted")
        # Burn before use: the ledger rewrite is the last write and happens
        # before the number is printed; nothing after this point may fail
        # in a way that hands the number back.
        write_ledger(ledger, key_id, candidate, source_commit)
        return {
            "schema": REPORT_SCHEMA,
            "status": "allocated",
            "release_sequence": candidate,
            "source_commit": source_commit,
            "ledger_high_water_before": high_water,
            "published_max": published,
            "signing_performed": False,
            "publication_performed": False,
        }
    finally:
        release_lock(lock)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--ledger", type=Path, required=True)
    parser.add_argument("--source-commit", required=True)
    parser.add_argument("--release-agent", type=Path, required=True)
    parser.add_argument("--trust", type=Path, required=True)
    parser.add_argument("--repo", default=REPO)
    args = parser.parse_args()
    try:
        result = allocate(
            ledger=args.ledger, source_commit=args.source_commit,
            agent=args.release_agent, trust=args.trust, repo=args.repo,
        )
    except (AllocationError, OSError) as exc:
        print(json.dumps({
            "schema": REPORT_SCHEMA, "status": "blocked", "error": str(exc),
        }), file=sys.stderr)
        return 2
    print(json.dumps(result, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
