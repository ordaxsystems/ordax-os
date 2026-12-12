#!/usr/bin/env python3
"""Repository-owned OrdaX kernel build entrypoint.

This script deliberately has no dependency on Codex or the developer workstation.
`check` validates the source/config contract without network or compilation.
`build` downloads the pinned kernel.org archive, verifies it, builds in an isolated
workspace, packages modules deterministically, and emits provenance + SHA-256.

Build-environment reproducibility and physical-artifact authorization are separate
gates. A pinned/repeated environment may be verified while physical use remains
fail-closed until the independent bootstrap, trust and provisioning gates pass.
"""

from __future__ import annotations

import argparse
import importlib.util
import base64
import hashlib
import json
import os
from pathlib import Path, PurePosixPath
import platform
import re
import shutil
import subprocess
import sys
import tarfile
import tempfile
import time
import urllib.error
import urllib.request

# Initramfs imports this builder by absolute spec; never depend on sys.path/cwd.
def _load_upstream_signature_verifier():
    filename = Path(__file__).resolve().with_name("verify_upstream_signature.py")
    spec = importlib.util.spec_from_file_location(
        "ordax_kernel_upstream_signature_verifier", filename
    )
    if spec is None or spec.loader is None:
        raise RuntimeError("cannot resolve kernel upstream signature verifier")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


UPSTREAM_SIGNATURE = _load_upstream_signature_verifier()

ROOT = Path(__file__).resolve().parents[2]


def _arch_profile(name=None, allow_planned=False):
    """Per-arch constants from bootstrap/arch/arch_profiles.py (SSOT)."""
    spec = importlib.util.spec_from_file_location(
        "ordax_arch_profiles", ROOT / "bootstrap/arch/arch_profiles.py")
    module = importlib.util.module_from_spec(spec)
    assert spec.loader is not None
    spec.loader.exec_module(module)
    try:
        return module.require_buildable(
            name, what=Path(__file__).name, allow_planned=allow_planned)
    except module.ArchError as exc:
        raise BuildError(str(exc)) from exc
KERNEL_DIR = ROOT / "bootstrap" / "kernel"
SOURCE_CONTRACT = KERNEL_DIR / "source.json"
_SHA256 = re.compile(r"^[0-9a-f]{64}$")
_SYMBOL_ASSIGNMENT = re.compile(r"^(CONFIG_[A-Za-z0-9_]+)=(.*)$")
_SYMBOL_UNSET = re.compile(r"^# (CONFIG_[A-Za-z0-9_]+) is not set$")
# Values Kconfig itself writes back verbatim into .config, so the
# resolved-config verification can compare lines exactly. `=n` is not
# one of them: Kconfig rewrites it as `# CONFIG_X is not set`.
_FRAGMENT_VALUE = re.compile(r'^(?:y|m|-?[0-9]+|0x[0-9a-fA-F]+|"(?:[^"\\]|\\.)*")$')
_SAFE_RELEASE = re.compile(r"^[A-Za-z0-9._+-]+$")
REQUIRED_MODULE_BASENAMES = {
    "iwlwifi.ko",
    "iwlmvm.ko",
    "rtl8xxxu.ko",
    "mt76.ko",
    "ath9k_htc.ko",
}
REQUIRED_PROGRAMS = (
    "make",
    "bc",
    "perl",
    "bison",
    "flex",
    "openssl",
    "depmod",
    "xz",
    "pkg-config",
)
FIXED_ENV = {
    "SOURCE_DATE_EPOCH": "0",
    "KBUILD_BUILD_TIMESTAMP": "1970-01-01 00:00:00 UTC",
    "KBUILD_BUILD_USER": "ordax",
    "KBUILD_BUILD_HOST": "build",
    "KBUILD_BUILD_VERSION": "1",
    "TZ": "UTC",
    "LC_ALL": "C",
    "LANG": "C",
}


class BuildError(RuntimeError):
    pass


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


# --- Kernel seed cache -------------------------------------------------------
# The seed (downloaded tarball/auth inputs + ccache) lives OUTSIDE the work
# and out trees, which build() deletes wholesale; a seed inside either tree
# would be wiped before reuse, and a work/out tree inside the seed would be
# captured by the cache save. Reuse is digest-gated by a manifest written
# after a successful build: anything the manifest cannot vouch for is
# discarded, never trusted. ccache entries are content-addressed, so a
# digest-verified ccache survives a kernel pin change; downloads do not.
SEED_MANIFEST_NAME = "seed-manifest.json"
SEED_SCHEMA = "prototype-ordax.kernel-seed/1"


def _seed_tree_files(root: Path) -> dict[str, Path] | None:
    """Regular files under root by relative POSIX path; None if unsafe."""
    files: dict[str, Path] = {}
    if not root.exists():
        return files
    if root.is_symlink() or not root.is_dir():
        return None
    for path in sorted(root.rglob("*")):
        if path.is_symlink():
            return None
        if path.is_dir():
            continue
        if not path.is_file():
            return None
        files[path.relative_to(root).as_posix()] = path
    return files


def _seed_tree_sha256(root: Path) -> str | None:
    files = _seed_tree_files(root)
    if files is None:
        return None
    digest = hashlib.sha256()
    for relative, path in files.items():
        digest.update(relative.encode("utf-8"))
        digest.update(b"\0")
        digest.update(sha256_file(path).encode("ascii"))
        digest.update(b"\n")
    return digest.hexdigest()


def _clear_seed_tree(root: Path) -> None:
    if root.is_symlink() or (root.exists() and not root.is_dir()):
        root.unlink()
    root.mkdir(parents=True, exist_ok=True)
    for child in root.iterdir():
        if child.is_dir() and not child.is_symlink():
            shutil.rmtree(child)
        else:
            child.unlink()


def validate_seed_location(seed_dir: Path, work_dir: Path, out_dir: Path) -> Path:
    """Seed must not overlap the deleted work/out trees in either direction."""
    seed = seed_dir.resolve()
    for label, tree in (("work", work_dir), ("out", out_dir)):
        resolved = tree.resolve()
        if seed == resolved or resolved in seed.parents or seed in resolved.parents:
            raise BuildError(
                f"kernel seed dir must live outside the deleted {label} tree: {seed}"
            )
    return seed


def write_seed_manifest(seed_dir: Path, contract: dict) -> dict:
    """Record digests of the seed as built; the next run reuses only these."""
    seed = seed_dir.resolve()
    dl_files = _seed_tree_files(seed / "dl")
    ccache_digest = _seed_tree_sha256(seed / "ccache")
    if dl_files is None or ccache_digest is None:
        raise BuildError("kernel seed contains a linked or special file; not manifesting it")
    manifest = {
        "$schema": SEED_SCHEMA,
        "kernel_version": contract["version"],
        "archive_sha256": contract["archive_sha256"],
        "dl": {relative: sha256_file(path) for relative, path in dl_files.items()},
        "ccache_tree_sha256": ccache_digest,
    }
    seed.mkdir(parents=True, exist_ok=True)
    temporary = seed / (SEED_MANIFEST_NAME + ".part")
    temporary.write_text(
        json.dumps(manifest, indent=2, sort_keys=True) + "\n", encoding="utf-8"
    )
    temporary.replace(seed / SEED_MANIFEST_NAME)
    return manifest


def prepare_seed(seed_dir: Path, contract: dict) -> dict:
    """Verify a restored seed against its manifest; discard what it can't vouch for."""
    seed = seed_dir.resolve()
    (seed / "dl").mkdir(parents=True, exist_ok=True)
    (seed / "ccache").mkdir(parents=True, exist_ok=True)
    info = {
        "manifest_verified": False,
        "dl_reused": False,
        "ccache_reused": False,
        "discarded": [],
    }
    manifest_path = seed / SEED_MANIFEST_NAME
    try:
        manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        manifest = None
    if (
        not isinstance(manifest, dict)
        or manifest.get("$schema") != SEED_SCHEMA
        or not isinstance(manifest.get("dl"), dict)
        or not isinstance(manifest.get("ccache_tree_sha256"), str)
        or not _SHA256.fullmatch(manifest["ccache_tree_sha256"])
        or any(
            not isinstance(name, str) or not isinstance(digest, str)
            or not _SHA256.fullmatch(digest)
            for name, digest in manifest["dl"].items()
        )
    ):
        # No trustworthy manifest: nothing in the seed can be vouched for.
        _clear_seed_tree(seed / "dl")
        _clear_seed_tree(seed / "ccache")
        manifest_path.unlink(missing_ok=True)
        info["discarded"].append("manifest-missing-or-invalid")
        return info

    pin_matches = (
        manifest.get("kernel_version") == contract["version"]
        and manifest.get("archive_sha256") == contract["archive_sha256"]
    )
    info["manifest_verified"] = pin_matches

    if not pin_matches:
        _clear_seed_tree(seed / "dl")
        info["discarded"].append("dl-pin-mismatch")
    else:
        dl_files = _seed_tree_files(seed / "dl")
        actual = (
            {relative: sha256_file(path) for relative, path in dl_files.items()}
            if dl_files is not None
            else None
        )
        if actual != manifest["dl"]:
            _clear_seed_tree(seed / "dl")
            info["discarded"].append("dl-digest-mismatch")
        elif actual:
            info["dl_reused"] = True

    ccache_files = _seed_tree_files(seed / "ccache")
    if ccache_files is None or _seed_tree_sha256(seed / "ccache") != manifest["ccache_tree_sha256"]:
        _clear_seed_tree(seed / "ccache")
        info["discarded"].append("ccache-digest-mismatch")
    elif ccache_files:
        info["ccache_reused"] = True
    return info


def load_contract() -> dict:
    try:
        value = json.loads(SOURCE_CONTRACT.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise BuildError(f"cannot read kernel source contract: {exc}") from exc
    if value.get("$schema") != "prototype-ordax.kernel-source/1":
        raise BuildError("unexpected kernel source contract schema")
    version = value.get("version")
    digest = value.get("archive_sha256")
    if not isinstance(version, str) or not _SAFE_RELEASE.fullmatch(version):
        raise BuildError("invalid kernel version")
    if not isinstance(digest, str) or not _SHA256.fullmatch(digest):
        raise BuildError("invalid kernel archive SHA-256")
    if not isinstance(value.get("upstream_signature"), dict):
        raise BuildError("kernel source requires a signed upstream OpenPGP policy")
    try:
        UPSTREAM_SIGNATURE.validate_source_contract(value)
    except UPSTREAM_SIGNATURE.VerificationError as exc:
        raise BuildError(f"invalid signed kernel source policy: {exc}") from exc
    return value


def fragment_path(contract: dict, profile: dict | None = None) -> Path:
    # The contract names the x86_64 instance; other arches render
    # their fragment from the profile (arm64 fragment resolved
    # against the pinned kernel by arm64_resolved.py).
    relative = (profile or {}).get("kernelFragment") or contract.get(
        "configuration", {}).get("fragment")
    if not isinstance(relative, str):
        raise BuildError("kernel fragment path is missing")
    path = (ROOT / relative).resolve()
    if ROOT.resolve() not in path.parents or not path.is_file():
        raise BuildError(f"kernel fragment is missing or unsafe: {relative}")
    return path


def parse_fragment(path: Path) -> dict[str, str]:
    """Parse a kernel fragment strictly.

    Every non-comment line must be an assignment or an explicit unset.
    A malformed line (typo, trailing comment, lowercase symbol, invalid
    value) used to be skipped silently: the symbol never entered the
    requested set, so resolved-config verification passed while the
    shipped kernel quietly lacked the selector. Duplicates likewise
    resolved last-wins with no signal. Both now fail by name and line.
    """
    assignments: dict[str, str] = {}
    seen_at: dict[str, int] = {}
    for number, raw in enumerate(
        path.read_text(encoding="utf-8").splitlines(), start=1
    ):
        line = raw.strip()
        if not line:
            continue
        match = _SYMBOL_ASSIGNMENT.fullmatch(line)
        unset = None if match else _SYMBOL_UNSET.fullmatch(line)
        if not match and not unset:
            if line.startswith("#") and not re.match(
                r"#(?:CONFIG_[A-Za-z0-9_]+\s*=| CONFIG_[A-Za-z0-9_]+ is (?:un)?set\b)",
                line,
            ):
                continue
            raise BuildError(
                f"kernel fragment {path}:{number}: malformed line {line!r}; "
                "expected CONFIG_X=y|m|<number>|\"<string>\" or "
                "'# CONFIG_X is not set'"
            )
        symbol = (match or unset).group(1)
        if match and not _FRAGMENT_VALUE.fullmatch(match.group(2)):
            hint = (
                "; use '# " + symbol + " is not set' instead of =n"
                if match.group(2) == "n"
                else ""
            )
            raise BuildError(
                f"kernel fragment {path}:{number}: invalid value in "
                f"{line!r}{hint}"
            )
        if symbol in assignments:
            raise BuildError(
                f"kernel fragment {path}:{number}: duplicate {symbol} "
                f"(first set at line {seen_at[symbol]})"
            )
        assignments[symbol] = line
        seen_at[symbol] = number
    if not assignments:
        raise BuildError("kernel fragment contains no Kconfig assignments")
    return assignments



def resolve_config_overlay(path: Path | None, baseline: Path) -> Path | None:
    """An isolated, additive candidate; never an alternate production fragment."""
    if path is None:
        return None
    if SOURCE_CONTRACT.resolve() != (KERNEL_DIR / "source.json").resolve():
        raise BuildError("staged config overlay requires canonical signed kernel source")
    if path.is_symlink() or not path.is_file():
        raise BuildError("kernel config overlay is missing, linked or not a file")
    resolved = path.resolve()
    if resolved.parent != (KERNEL_DIR / "config" / "overlays").resolve():
        raise BuildError("kernel config overlay must live under config/overlays/")
    if overlap := sorted(parse_fragment(resolved).keys() & parse_fragment(baseline).keys()):
        raise BuildError(f"candidate overlay attempts to override canonical selectors: {overlap}")
    return resolved

def check_contract(config_overlay: Path | None = None,
                   profile: dict | None = None) -> dict:
    contract = load_contract()
    fragment = fragment_path(contract, profile)
    overlay = resolve_config_overlay(config_overlay, fragment)
    text = fragment.read_text(encoding="utf-8")
    forbidden = (
        "ORDAX-PLATFORM",
        "ORDAX-HOME",
        "MISSION-",
        "Milestone",
        "Forge",
        "CONFIG_MT76=m",
    )
    found = [item for item in forbidden if item in text]
    if found:
        raise BuildError(f"legacy/invalid kernel fragment content: {found}")
    assignments = parse_fragment(fragment)
    if overlay is not None:
        assignments.update(parse_fragment(overlay))
    for required in (
        "CONFIG_EFI_STUB",
        "CONFIG_POWER_SUPPLY",
        "CONFIG_ACPI_AC",
        "CONFIG_ACPI_BUTTON",
        "CONFIG_ACPI_BATTERY",
        "CONFIG_MAGIC_SYSRQ",
        "CONFIG_EXT4_FS",
        "CONFIG_VFAT_FS",
        "CONFIG_BLK_DEV_DM",
        "CONFIG_DM_CRYPT",
        "CONFIG_CRYPTO_AES",
        "CONFIG_CRYPTO_XTS",
        "CONFIG_BTRFS_FS",
        "CONFIG_BTRFS_FS_POSIX_ACL",
        "CONFIG_IWLWIFI",
        "CONFIG_WLAN_VENDOR_MEDIATEK",
        "CONFIG_MT76x2U",
        "CONFIG_BLK_DEV_INITRD",
    ):
        if required not in assignments:
            raise BuildError(f"required kernel selector missing from fragment: {required}")
    result = {
        "arch": (profile or {}).get("arch", "x86_64"),
        "version": contract["version"],
        "archive_sha256": contract["archive_sha256"],
        "fragment": str(fragment.relative_to(ROOT)),
        "fragment_sha256": sha256_file(fragment),
        "overlay_fragment": str(overlay.relative_to(ROOT)) if overlay else None,
        "overlay_fragment_sha256": sha256_file(overlay) if overlay else None,
        "candidate_config_only": overlay is not None,
        "assignment_count": len(assignments),
        # The pinned-environment proof is x86_64-only; a planned-arch
        # candidate never inherits it.
        "pinned_environment_resolved": bool(contract["build"]["pinned_environment_resolved"]) and overlay is None and (profile or {}).get("arch", "x86_64") == "x86_64",
        "physical_artifact_authorized": bool(contract["build"]["physical_artifact_authorized"]) and overlay is None and (profile or {}).get("arch", "x86_64") == "x86_64",
    }
    return result


def resolve_program(name: str) -> str:
    path = shutil.which(name)
    if not path:
        raise BuildError(f"required build program not found: {name}")
    return path


def compiler_identity(profile: dict | None = None) -> tuple[str, str]:
    profile = profile or _arch_profile()
    compiler = resolve_program(profile["kernelCompiler"])
    version = subprocess.run(
        [compiler, "-dumpfullversion"], check=True, capture_output=True, text=True
    ).stdout.strip()
    if not version:
        version = subprocess.run(
            [compiler, "-dumpversion"], check=True, capture_output=True, text=True
        ).stdout.strip()
    if version.split(".", 1)[0] != "13":
        raise BuildError(f"kernel build requires GCC 13, got {version!r}")
    target = subprocess.run(
        [compiler, "-dumpmachine"], check=True, capture_output=True, text=True
    ).stdout.strip()
    if not target.startswith(profile["kernelCompilerTargetPrefix"]):
        raise BuildError(
            f"kernel compiler target must be "
            f"{profile['kernelCompilerTargetPrefix']}*, got {target!r}")
    return compiler, version


def build_environment(
    compiler: str, temp_root: Path, seed_ccache_dir: Path | None = None,
    profile: dict | None = None,
) -> dict[str, str]:
    profile = profile or _arch_profile()
    env = dict(os.environ)
    env.update(FIXED_ENV)
    # ccache only with an explicit seed: without one the compiler invocation
    # (and therefore the pinned-environment bytes) stays exactly as before.
    ccache = shutil.which("ccache") if seed_ccache_dir is not None else None
    cc = f"{ccache} {compiler}" if ccache else compiler
    env.update(
        {
            "ARCH": profile["kernelArch"],
            "CROSS_COMPILE": profile["crossCompilePrefix"],
            "CC": cc,
            # Host tools always native, even when cross-compiling.
            "HOSTCC": resolve_program(profile["hostCompiler"]),
            "HOME": str(temp_root / "home"),
            "TMPDIR": str(temp_root / "tmp"),
        }
    )
    if seed_ccache_dir is not None:
        seed_ccache_dir.mkdir(parents=True, exist_ok=True)
        env["CCACHE_DIR"] = str(seed_ccache_dir)
        env["CCACHE_BASEDIR"] = str(ROOT)
        # The seed is saved to actions/cache under a per-run key; ccache's
        # 5 GiB default would let one kernel seed evict every sibling
        # cache from the 10 GiB repository quota. Cap during the build:
        # trimming afterwards would invalidate the seed manifest digest
        # written over the ccache tree. An explicit caller budget wins.
        env["CCACHE_MAXSIZE"] = env.get("CCACHE_MAXSIZE") or "1024M"
    Path(env["HOME"]).mkdir(parents=True, exist_ok=True)
    Path(env["TMPDIR"]).mkdir(parents=True, exist_ok=True)
    return env


def run(argv: list[str], *, cwd: Path, env: dict[str, str]) -> None:
    print("+", " ".join(argv), flush=True)
    try:
        subprocess.run(argv, cwd=cwd, env=env, check=True)
    except (OSError, subprocess.CalledProcessError) as exc:
        raise BuildError(f"command failed: {' '.join(argv)}") from exc


def download_archive(contract: dict, cache_dir: Path) -> Path:
    cache_dir.mkdir(parents=True, exist_ok=True)
    destination = cache_dir / f"linux-{contract['version']}.tar.xz"
    expected = contract["archive_sha256"]
    if destination.is_file() and sha256_file(destination) == expected:
        return destination
    destination.unlink(missing_ok=True)
    temp = destination.with_suffix(destination.suffix + ".part")
    temp.unlink(missing_ok=True)
    print(f"Downloading {contract['archive_url']}", flush=True)
    try:
        with urllib.request.urlopen(contract["archive_url"], timeout=120) as response, temp.open("wb") as out:
            shutil.copyfileobj(response, out, length=1024 * 1024)
    except Exception as exc:  # urllib surfaces multiple network exception types
        temp.unlink(missing_ok=True)
        raise BuildError(f"kernel source download failed: {exc}") from exc
    actual = sha256_file(temp)
    if actual != expected:
        temp.unlink(missing_ok=True)
        raise BuildError(f"kernel source digest mismatch: expected={expected} actual={actual}")
    temp.replace(destination)
    return destination


def download_authentication_input(url: str, destination: Path, *, max_bytes: int) -> bytes:
    """Cache only bounded upstream bytes; OpenPGP still authenticates each build.

    A transient kernel.org 429/5xx must not force a complete kernel rebuild.
    Never fall back to an unpinned URL, unsigned input or stale receipt.
    """
    if max_bytes < 1 or max_bytes > 2 * 1024 * 1024:
        raise BuildError("kernel authentication input limit is invalid")
    if destination.is_symlink():
        raise BuildError("kernel authentication cache path is unsafe")
    if destination.exists():
        if not destination.is_file() or not 0 < destination.stat().st_size <= max_bytes:
            raise BuildError("kernel authentication cache entry is invalid")
        return destination.read_bytes()

    temporary = destination.with_name(destination.name + ".part")
    if temporary.is_symlink():
        raise BuildError("kernel authentication temporary path is unsafe")
    temporary.unlink(missing_ok=True)

    for attempt in range(3):
        try:
            with urllib.request.urlopen(url, timeout=120) as response:
                value = response.read(max_bytes + 1)
        except urllib.error.HTTPError as exc:
            if exc.code in {429, 500, 502, 503, 504} and attempt < 2:
                time.sleep(2 ** attempt)
                continue
            raise BuildError(f"kernel upstream authentication input download failed: {exc}") from exc
        except (urllib.error.URLError, TimeoutError, OSError) as exc:
            if attempt < 2:
                time.sleep(2 ** attempt)
                continue
            raise BuildError(f"kernel upstream authentication input download failed: {exc}") from exc
        if not value or len(value) > max_bytes:
            raise BuildError("kernel upstream authentication input is missing or oversized")
        try:
            with temporary.open("xb") as stream:
                stream.write(value)
                stream.flush()
                os.fsync(stream.fileno())
            temporary.replace(destination)
            return value
        finally:
            temporary.unlink(missing_ok=True)
    raise BuildError("kernel authentication input exhausted bounded download attempts")

def authenticate_upstream_archive(contract: dict, archive: Path, cache_dir: Path) -> dict:
    """Require upstream OpenPGP authentication before extracting any kernel source."""
    if not isinstance(contract.get("upstream_signature"), dict):
        raise BuildError("kernel source requires a signed upstream OpenPGP policy")
    try:
        UPSTREAM_SIGNATURE.validate_source_contract(contract)
    except UPSTREAM_SIGNATURE.VerificationError as exc:
        raise BuildError(f"invalid signed kernel source policy: {exc}") from exc

    version = contract["version"]
    sig = cache_dir / f"linux-{version}.tar.sign"
    key = cache_dir / "kernel-maintainer-public-key.asc"
    download_authentication_input(contract["signature_url"], sig, max_bytes=128 * 1024)
    # A new pinned OpenPGP key URL must not inherit a previous cached key.
    trusted_key_url = contract["upstream_signature"]["trusted_public_key_url"]
    pinned_key_identity = hashlib.sha256(trusted_key_url.encode("utf-8")).hexdigest()[:20]
    encoded = download_authentication_input(
        trusted_key_url,
        cache_dir / f"kernel-maintainer-public-key-{pinned_key_identity}.asc.base64",
        max_bytes=2 * 1024 * 1024,
    )
    try:
        armored = base64.b64decode(encoded.strip(), validate=True)
    except (ValueError, base64.binascii.Error) as exc:
        raise BuildError("kernel public key mirror response is not valid base64") from exc
    if not armored or len(armored) > 1024 * 1024:
        raise BuildError("kernel signer public key is empty or oversized")
    key.write_bytes(armored)
    try:
        receipt = UPSTREAM_SIGNATURE.verify(SOURCE_CONTRACT, archive, sig, key)
    except UPSTREAM_SIGNATURE.VerificationError as exc:
        raise BuildError(f"kernel upstream OpenPGP authentication failed: {exc}") from exc
    if receipt.get("status") != "verified":
        raise BuildError("kernel upstream source has no successful signature receipt")
    return receipt


def safe_member(member: tarfile.TarInfo, expected_top: str) -> None:
    path = PurePosixPath(member.name)
    if path.is_absolute() or not path.parts or path.parts[0] != expected_top or ".." in path.parts:
        raise BuildError(f"unsafe kernel archive member: {member.name}")
    if member.isdev() or member.isfifo():
        raise BuildError(f"unsafe special kernel archive member: {member.name}")
    if member.issym() and PurePosixPath(member.linkname).is_absolute():
        raise BuildError(f"absolute symlink in kernel archive: {member.name}")


def extract_archive(archive: Path, destination: Path, version: str) -> Path:
    if destination.exists():
        shutil.rmtree(destination)
    destination.mkdir(parents=True)
    expected_top = f"linux-{version}"
    try:
        with tarfile.open(archive, "r:xz") as handle:
            for member in handle.getmembers():
                safe_member(member, expected_top)
            handle.extractall(destination, filter="data")
    except (tarfile.TarError, OSError) as exc:
        raise BuildError(f"cannot extract kernel source: {exc}") from exc
    source = destination / expected_top
    if not source.is_dir():
        raise BuildError("kernel archive did not produce expected source directory")
    return source


def symbol_for_line(line: str) -> str | None:
    match = _SYMBOL_ASSIGNMENT.fullmatch(line.strip())
    if match:
        return match.group(1)
    match = _SYMBOL_UNSET.fullmatch(line.strip())
    if match:
        return match.group(1)
    return None


def merge_fragment(config: Path, fragment: Path) -> dict[str, str]:
    requested = parse_fragment(fragment)
    lines = config.read_text(encoding="utf-8").splitlines()
    emitted: set[str] = set()
    merged: list[str] = []
    for line in lines:
        symbol = symbol_for_line(line)
        if symbol in requested:
            if symbol not in emitted:
                merged.append(requested[symbol])
                emitted.add(symbol)
            continue
        merged.append(line)
    for symbol, line in requested.items():
        if symbol not in emitted:
            merged.append(line)
    config.write_text("\n".join(merged) + "\n", encoding="utf-8")
    return requested


def verify_resolved_config(config: Path, requested: dict[str, str]) -> None:
    resolved: dict[str, str] = {}
    for line in config.read_text(encoding="utf-8").splitlines():
        symbol = symbol_for_line(line)
        if symbol:
            resolved[symbol] = line.strip()
    mismatches = {
        symbol: {"requested": line, "resolved": resolved.get(symbol)}
        for symbol, line in requested.items()
        if resolved.get(symbol) != line
    }
    if mismatches:
        preview = json.dumps(dict(list(mismatches.items())[:20]), indent=2, sort_keys=True)
        raise BuildError(f"Kconfig rejected requested OrdaX selectors:\n{preview}")


def package_modules(stage: Path, destination: Path, expected_release: str) -> set[str]:
    root = stage / "lib" / "modules"
    if not root.is_dir():
        raise BuildError("modules_install did not create lib/modules")
    release_dirs = [path for path in root.iterdir() if path.is_dir()]
    if len(release_dirs) != 1:
        raise BuildError(f"expected one kernel release directory, found {len(release_dirs)}")
    release_root = release_dirs[0]
    if release_root.name != expected_release:
        raise BuildError(
            f"kernel/module ABI mismatch: expected={expected_release} "
            f"actual={release_root.name}"
        )
    module_basenames: set[str] = set()
    with tarfile.open(destination, "w", format=tarfile.USTAR_FORMAT) as archive:
        for path in sorted(stage.rglob("*"), key=lambda p: p.as_posix()):
            if path.parent == release_root and path.name in {"build", "source"}:
                continue
            relative = path.relative_to(stage)
            if path.is_file() and path.name.endswith(".ko"):
                module_basenames.add(path.name)
            info = archive.gettarinfo(str(path), arcname=relative.as_posix())
            info.uid = 0
            info.gid = 0
            info.uname = ""
            info.gname = ""
            info.mtime = 0
            if info.isfile():
                with path.open("rb") as handle:
                    archive.addfile(info, handle)
            else:
                archive.addfile(info)
    missing = sorted(REQUIRED_MODULE_BASENAMES - module_basenames)
    if missing:
        raise BuildError(f"required Wi-Fi modules missing from build: {missing}")
    return module_basenames


def repository_head_without_git(root: Path) -> str:
    dotgit = root / ".git"
    if dotgit.is_symlink():
        raise BuildError("repository .git boundary must not be a symlink")

    gitdir = dotgit
    if dotgit.is_file():
        raw = dotgit.read_text(encoding="utf-8").strip()
        prefix = "gitdir: "
        if not raw.startswith(prefix):
            raise BuildError("repository .git file is malformed")
        candidate = Path(raw[len(prefix):])
        if not candidate.is_absolute():
            candidate = (root / candidate).resolve()
        gitdir = candidate

    head_path = gitdir / "HEAD"
    if head_path.is_symlink() or not head_path.is_file():
        raise BuildError("repository Git HEAD is missing or unsafe")
    head = head_path.read_text(encoding="utf-8").strip().lower()
    if re.fullmatch(r"[0-9a-f]{40}", head):
        return head

    prefix = "ref: "
    if not head.startswith(prefix):
        raise BuildError("repository Git HEAD is not a commit or ref")
    ref = head[len(prefix):]
    if not re.fullmatch(r"refs/[A-Za-z0-9._/-]+", ref) or ".." in ref.split("/"):
        raise BuildError("repository Git HEAD ref is unsafe")
    ref_path = gitdir / ref
    if ref_path.is_symlink() or not ref_path.is_file():
        raise BuildError("repository Git HEAD ref is unavailable without git")
    value = ref_path.read_text(encoding="utf-8").strip().lower()
    if re.fullmatch(r"[0-9a-f]{40}", value) is None:
        raise BuildError("repository Git HEAD ref is not an exact commit")
    return value


def repository_source_commit() -> str:
    expected = os.environ.get("ORDAX_SOURCE_COMMIT", "").strip().lower()
    if expected and re.fullmatch(r"[0-9a-f]{40}", expected) is None:
        raise BuildError("ORDAX_SOURCE_COMMIT must be an exact 40-hex commit")

    git = shutil.which("git")
    if git:
        try:
            actual = subprocess.run(
                [git, "rev-parse", "HEAD"],
                cwd=ROOT,
                check=True,
                capture_output=True,
                text=True,
            ).stdout.strip().lower()
        except Exception as exc:
            raise BuildError("cannot resolve checked-out OrdaX source commit") from exc
    else:
        actual = repository_head_without_git(ROOT)

    if re.fullmatch(r"[0-9a-f]{40}", actual) is None:
        raise BuildError("checked-out OrdaX source commit is invalid")

    if expected:
        if actual != expected:
            raise BuildError(
                "checked-out OrdaX source commit does not match ORDAX_SOURCE_COMMIT"
            )
        return expected

    if os.environ.get("GITHUB_ACTIONS", "").lower() == "true":
        raise BuildError(
            "CI kernel build requires explicit ORDAX_SOURCE_COMMIT; "
            "reserved GITHUB_SHA is not provenance authority"
        )
    return actual


def command_version(argv: list[str]) -> str:
    try:
        output = subprocess.run(argv, check=True, capture_output=True, text=True).stdout.strip()
    except Exception:
        return "unknown"
    return output.splitlines()[0] if output else "unknown"


def build(
    work_dir: Path,
    out_dir: Path,
    jobs: int,
    config_overlay: Path | None = None,
    seed_dir: Path | None = None,
    profile: dict | None = None,
) -> dict:
    profile = profile or _arch_profile()
    contract = load_contract()
    fragment = fragment_path(contract, profile)
    preflight = check_contract(config_overlay, profile)
    overlay = ROOT / preflight["overlay_fragment"] if preflight["overlay_fragment"] else None
    if platform.system() != "Linux" or platform.machine() not in {"x86_64", "amd64"}:
        raise BuildError("kernel candidate build currently requires an x86_64 Linux CI execution environment (cross-compiles other arches)")
    for program in REQUIRED_PROGRAMS:
        resolve_program(program)
    compiler, gcc_version = compiler_identity(profile)

    work_dir = work_dir.resolve()
    out_dir = out_dir.resolve()
    # Validate + verify the seed before deleting anything: it must survive
    # the work/out wipe below, and unverified bytes are discarded up front.
    seed = validate_seed_location(seed_dir, work_dir, out_dir) if seed_dir else None
    seed_info = prepare_seed(seed, contract) if seed is not None else None
    if work_dir.exists():
        shutil.rmtree(work_dir)
    if out_dir.exists():
        shutil.rmtree(out_dir)
    work_dir.mkdir(parents=True)
    out_dir.mkdir(parents=True)

    cache_dir = seed / "dl" if seed is not None else work_dir / "cache"
    archive = download_archive(contract, cache_dir)
    signature_receipt = authenticate_upstream_archive(contract, archive, cache_dir)
    source = extract_archive(archive, work_dir / "source", contract["version"])
    build_dir = work_dir / "build"
    module_stage = work_dir / "module-stage"
    temp_root = work_dir / "tmp-env"
    env = build_environment(
        compiler, temp_root, seed / "ccache" if seed is not None else None,
        profile,
    )
    # Command-line make vars: Makefile assignments (CC=, HOSTCC=)
    # override the environment, so env alone would silently build
    # with the default compiler instead of the pinned/cross one.
    make_vars = [
        f"ARCH={profile['kernelArch']}",
        f"CROSS_COMPILE={profile['crossCompilePrefix']}",
        f"CC={env['CC']}",
        f"HOSTCC={env['HOSTCC']}",
    ]

    run(["make", "-C", str(source), f"O={build_dir}", *make_vars, "defconfig"], cwd=ROOT, env=env)
    requested = merge_fragment(build_dir / ".config", fragment)
    if overlay is not None:
        requested.update(merge_fragment(build_dir / ".config", overlay))
    run(["make", "-C", str(source), f"O={build_dir}", *make_vars, "olddefconfig"], cwd=ROOT, env=env)
    verify_resolved_config(build_dir / ".config", requested)
    observed_kernelrelease = subprocess.run(
        ["make", "-s", "-C", str(source), f"O={build_dir}", *make_vars, "kernelrelease"],
        cwd=ROOT,
        env=env,
        check=True,
        capture_output=True,
        text=True,
    ).stdout.strip()
    if observed_kernelrelease != contract["version"]:
        raise BuildError(
            f"kernelrelease differs from pinned ABI: "
            f"expected={contract['version']} actual={observed_kernelrelease}"
        )

    run(
        ["make", "-C", str(source), f"O={build_dir}", *make_vars, f"-j{max(1, jobs)}", profile["kernelImage"], "modules"],
        cwd=ROOT,
        env=env,
    )
    run(
        [
            "make",
            "-C",
            str(source),
            f"O={build_dir}",
            *make_vars,
            f"INSTALL_MOD_PATH={module_stage}",
            "modules_install",
        ],
        cwd=ROOT,
        env=env,
    )

    bzimage = build_dir / profile["kernelImagePath"]
    if not bzimage.is_file() or bzimage.stat().st_size < 512 * 1024:
        raise BuildError(f"kernel {profile['kernelImage']} is missing or implausibly small")
    vmlinuz = out_dir / f"vmlinuz-{contract['version']}"
    shutil.copy2(bzimage, vmlinuz)
    modules_tar = out_dir / f"kernel-modules-{contract['version']}.tar"
    modules = package_modules(module_stage, modules_tar, contract['version'])
    final_config = out_dir / f"kernel-{contract['version']}.config"
    shutil.copy2(build_dir / ".config", final_config)

    # An opt-in Kconfig overlay has not passed the pinned-environment repeat proof.
    # Do not inherit production reproducibility evidence for different bytes.
    environment_pinned = bool(contract["build"]["pinned_environment_resolved"]) and overlay is None and profile["arch"] == "x86_64"
    physical_authorized = bool(contract["build"]["physical_artifact_authorized"]) and overlay is None and profile["arch"] == "x86_64"
    provenance = {
        "$schema": "prototype-ordax.kernel-provenance/1",
        "status": "candidate-config-overlay-unpromotable" if overlay is not None else (
            "verified-build-environment" if environment_pinned
            else "candidate-unpinned-build-environment"
        ),
        "promotable_to_physical": environment_pinned and physical_authorized,
        "physical_artifact_authorized": physical_authorized,
        "source_commit": repository_source_commit(),
        "arch": profile["arch"],
        "arch_status": profile["status"],
        "kernel_version": contract["version"],
        "upstream_archive_url": contract["archive_url"],
        "upstream_archive_sha256": sha256_file(archive),
        "upstream_authentication": signature_receipt,
        "source_contract_sha256": sha256_file(SOURCE_CONTRACT),
        "fragment_sha256": sha256_file(fragment),
        "config_overlay": {
            "path": str(overlay.relative_to(ROOT)),
            "sha256": sha256_file(overlay),
            "promotable_to_physical": False,
        } if overlay is not None else None,
        "resolved_config_sha256": sha256_file(final_config),
        "build_environment": {
            "system": platform.system(),
            "machine": platform.machine(),
            "python": platform.python_version(),
            "gcc": gcc_version,
            "gcc_target": subprocess.run(
                [compiler, "-dumpmachine"], check=True, capture_output=True, text=True
            ).stdout.strip(),
            "make": command_version([resolve_program("make"), "--version"]),
            "fixed_environment": FIXED_ENV,
            "immutable_environment_pinned": environment_pinned,
        },
        "artifacts": {
            vmlinuz.name: sha256_file(vmlinuz),
            modules_tar.name: sha256_file(modules_tar),
            final_config.name: sha256_file(final_config),
        },
        "required_module_basenames": sorted(REQUIRED_MODULE_BASENAMES),
        "observed_module_basenames": sorted(modules),
        "seed_cache": seed_info,
    }
    if seed is not None:
        # Manifest last, after a successful build: it vouches for exactly
        # the dl/ccache bytes the cache save will capture.
        write_seed_manifest(seed, contract)
    provenance_path = out_dir / "kernel-provenance.json"
    provenance_path.write_text(json.dumps(provenance, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    sums = out_dir / "SHA256SUMS"
    artifact_paths = [vmlinuz, modules_tar, final_config, provenance_path]
    sums.write_text(
        "".join(f"{sha256_file(path)}  {path.name}\n" for path in artifact_paths),
        encoding="utf-8",
    )
    return provenance


def main() -> int:
    global SOURCE_CONTRACT
    parser = argparse.ArgumentParser()
    sub = parser.add_subparsers(dest="command", required=True)
    check_parser = sub.add_parser("check", help="validate source/config contract only")
    check_parser.add_argument(
        "--source-contract", type=Path, default=SOURCE_CONTRACT,
        help="canonical pin or explicitly reviewed staged kernel source contract",
    )
    check_parser.add_argument("--config-overlay", type=Path, help="candidate-only Kconfig delta")
    for sub_parser in (check_parser,):
        sub_parser.add_argument("--arch", default=None, help="arquitetura (padrão $ORDAX_ARCH ou x86_64)")
        sub_parser.add_argument("--allow-planned-arch", action="store_true",
                                help="build de prova dispatch de arch planned (sem claim de suporte)")
    build_parser = sub.add_parser("build", help="build kernel candidate and provenance")
    build_parser.add_argument("--config-overlay", type=Path, help="candidate-only Kconfig delta")
    build_parser.add_argument("--work-dir", type=Path, default=ROOT / "out" / "kernel-work")
    build_parser.add_argument("--out-dir", type=Path, default=ROOT / "out" / "kernel")
    build_parser.add_argument("--jobs", type=int, default=max(1, os.cpu_count() or 1))
    build_parser.add_argument(
        "--seed-dir", type=Path,
        help="digest-verified download/ccache seed outside the deleted work/out trees",
    )
    build_parser.add_argument("--arch", default=None, help="arquitetura (padrão $ORDAX_ARCH ou x86_64)")
    build_parser.add_argument("--allow-planned-arch", action="store_true",
                              help="build de prova dispatch de arch planned (sem claim de suporte)")
    build_parser.add_argument(
        "--source-contract", type=Path, default=SOURCE_CONTRACT,
        help="canonical pin or explicitly reviewed staged kernel source contract",
    )
    args = parser.parse_args()
    try:
        selected = args.source_contract
        if selected.is_symlink() or not selected.is_file():
            raise BuildError("kernel source contract is missing or unsafe")
        selected = selected.resolve()
        canonical = (KERNEL_DIR / "source.json").resolve()
        candidates = (KERNEL_DIR / "candidates").resolve()
        if selected != canonical and candidates not in selected.parents:
            raise BuildError("kernel source contract must be canonical or a reviewed staging candidate")
        SOURCE_CONTRACT = selected
        profile = _arch_profile(args.arch, args.allow_planned_arch)
        if args.command == "check":
            print(json.dumps(check_contract(args.config_overlay, profile), indent=2, sort_keys=True))
        else:
            print(json.dumps(build(args.work_dir, args.out_dir, args.jobs, args.config_overlay, args.seed_dir, profile), indent=2, sort_keys=True))
        return 0
    except (BuildError, subprocess.CalledProcessError, OSError) as exc:
        print(f"kernel-build: ERROR: {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
