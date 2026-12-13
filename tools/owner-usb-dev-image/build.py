#!/usr/bin/env python3
"""Assemble a fail-closed internal Owner Development USB image from verified Base bytes."""

from __future__ import annotations

import argparse
import contextlib
import errno
import hashlib
import importlib.util
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tempfile
import uuid

ROOT = Path(__file__).resolve().parents[2]
CONTRACT_PATH = ROOT / "docs/contracts/owner-usb-dev-image.json"
SHA40 = re.compile(r"^[0-9a-f]{40}$")
SHA256 = re.compile(r"^[0-9a-f]{64}$")
SECTOR = 512
ESP_START = 2048
ESP_SECTORS = 524288
ORDAX_START = ESP_START + ESP_SECTORS
EFI_GUID = "c12a7328-f81f-11d2-ba4b-00a0c93ec93b"
LINUX_GUID = "0fc63daf-8483-4772-8e79-3d69d8477de4"
WORKSPACE_REMOTE = "https://github.com/ordaxsystems/ordax-os.git"
SCHEMA = "prototype-ordax.owner-usb-dev-image/1"

def _arch_profile():
    """Per-arch constants from bootstrap/arch/arch_profiles.py (SSOT)."""
    import importlib.util
    spec = importlib.util.spec_from_file_location(
        "ordax_arch_profiles", ROOT / "bootstrap/arch/arch_profiles.py")
    module = importlib.util.module_from_spec(spec)
    assert spec.loader is not None
    spec.loader.exec_module(module)
    # Planned arch refuses named here instead of building/proving
    # x86_64 constants under an arm64 label.
    try:
        return module.require_implemented(what=Path(__file__).name)
    except module.ArchError as exc:
        raise SystemExit(str(exc)) from exc


ARCH = _arch_profile()



class ImageError(RuntimeError):
    pass


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def run(argv: list[str], *, cwd: Path | None = None, capture: bool = False, env: dict | None = None) -> str:
    try:
        result = subprocess.run(
            [str(item) for item in argv],
            cwd=cwd,
            env=env,
            check=True,
            text=True,
            capture_output=capture,
        )
    except (OSError, subprocess.CalledProcessError) as exc:
        detail = exc.stderr.strip() if isinstance(exc, subprocess.CalledProcessError) and exc.stderr else ""
        raise ImageError(f"command failed: {' '.join(map(str, argv))}: {detail}") from exc
    return result.stdout.strip() if capture else ""


def regular_file(path: Path, label: str) -> Path:
    if path.is_symlink() or not path.is_file():
        raise ImageError(f"{label} must be a regular non-symlink file")
    resolved = path.resolve()
    if resolved.stat().st_nlink != 1:
        raise ImageError(f"{label} must not be hard-linked")
    return resolved


def require_root() -> None:
    if os.name != "posix" or not hasattr(os, "geteuid") or os.geteuid() != 0:
        raise ImageError("image build requires Linux root for loop-mounted regular image files")


def load_contract() -> dict:
    try:
        value = json.loads(CONTRACT_PATH.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise ImageError(f"cannot read Owner USB Dev image contract: {exc}") from exc
    if value.get("$schema") != "prototype-ordax.owner-usb-dev-image-source/1":
        raise ImageError("unexpected Owner USB Dev image contract schema")
    expected = {
        # 4 GB decimal: ESP 256 MiB + ORDAX ext4 holding the ~1 GiB Surface
        # EROFS, rootfs slot A (<=320 MiB expanded), a future slot B, the
        # next candidate staging in state (rootfs transport + Surface
        # EROFS again), the seeded checkout and update headroom. The old
        # 2 GB image had no room for the graphical runtime at all.
        "image_size_bytes": 4_000_000_000,
        "surface_runtime_path": "state/ordax/runtime/native-surface/offline/native-surface-runtime.erofs",
        "surface_runtime_pin_path": "state/ordax/runtime/native-surface/offline/owner-surface-runtime.sha256",
        "sector_size_bytes": SECTOR,
        "rootfs_profile": "owner-development",
        "rootfs_slot": "a",
        "source_commit_policy": "exact-main-commit",
        "workspace_remote": WORKSPACE_REMOTE,
        "update_mechanism": "ordax-pull-git-first",
        "physical_boot_authorized": False,
        "physical_write_authorized": False,
        "public_release": False,
        "secure_boot_proven": False,
    }
    if any(value.get(key) != item for key, item in expected.items()):
        raise ImageError("Owner USB Dev image contract changed or authorizes a forbidden action")
    parts = value.get("partition_layout")
    if not isinstance(parts, list) or len(parts) != 2:
        raise ImageError("Owner USB Dev image must have exactly two partitions")
    p1, p2 = parts
    if (
        p1.get("index") != 1 or p1.get("label") != "ORDAX-ESP" or p1.get("filesystem") != "vfat"
        or p1.get("start_sector") != ESP_START or p1.get("size_bytes") != ESP_SECTORS * SECTOR
        or p1.get("type_guid") != EFI_GUID
        or p2.get("index") != 2 or p2.get("label") != "ORDAX" or p2.get("filesystem") != "ext4"
        or p2.get("start_sector") != ORDAX_START or p2.get("size_bytes") != "fill-to-last-usable-sector"
        or p2.get("type_guid") != LINUX_GUID
    ):
        raise ImageError("Owner USB Dev partition layout is not canonical")
    return value


def layout_for(size_bytes: int) -> dict:
    if size_bytes <= 0 or size_bytes % SECTOR:
        raise ImageError("image size must be positive and 512-byte aligned")
    total = size_bytes // SECTOR
    ordax_sectors = total - 34 - ORDAX_START + 1
    if ordax_sectors <= 0:
        raise ImageError("image is too small for the canonical Owner USB Dev layout")
    return {
        "image_size_bytes": size_bytes,
        "total_sectors": total,
        "esp_start_sector": ESP_START,
        "esp_sectors": ESP_SECTORS,
        "ordax_start_sector": ORDAX_START,
        "ordax_sectors": ordax_sectors,
        "ordax_size_bytes": ordax_sectors * SECTOR,
    }


def deterministic_uuid(source_commit: str, purpose: str) -> str:
    if SHA40.fullmatch(source_commit) is None:
        raise ImageError("source commit must be lowercase 40-hex")
    return str(uuid.uuid5(uuid.NAMESPACE_URL, f"ordax-owner-usb-dev:{source_commit}:{purpose}"))


def load_rootfs_consumer():
    path = ROOT / "system/services/base-update/dev_channel.py"
    spec = importlib.util.spec_from_file_location("ordax_owner_usb_dev_rootfs_consumer", path)
    if spec is None or spec.loader is None:
        raise ImageError("canonical rootfs consumer cannot be loaded")
    consumer = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = consumer
    if str(ROOT) not in sys.path:
        sys.path.insert(0, str(ROOT))
    spec.loader.exec_module(consumer)
    return consumer


def validate_rootfs_archive(transport: Path, binding: dict) -> None:
    consumer = load_rootfs_consumer()
    try:
        consumer._validate_rootfs_archive(transport, compressed=True)
        consumer.verify_rootfs_content(transport, {"$schema": consumer.SCHEMA, "rootfs": binding})
    except (consumer.DevBaseChannelError, OSError) as exc:
        raise ImageError(f"canonical Owner rootfs consumer rejected transport: {exc}") from exc


def candidate_inputs(candidate_dir: Path, source_commit: str) -> tuple[dict, dict[str, Path]]:
    if SHA40.fullmatch(source_commit) is None:
        raise ImageError("source commit must be lowercase 40-hex")
    if candidate_dir.is_symlink() or not candidate_dir.is_dir():
        raise ImageError("development Base candidate directory is missing or unsafe")
    candidate_dir = candidate_dir.resolve()
    run([sys.executable, "tools/dev-base-channel/build.py", "verify", "--out-dir", candidate_dir], cwd=ROOT)
    descriptor_path = regular_file(candidate_dir / "dev-base.json", "development Base descriptor")
    descriptor = json.loads(descriptor_path.read_text(encoding="utf-8"))
    if descriptor.get("source_commit") != source_commit:
        raise ImageError("development Base candidate is not bound to requested source commit")
    expected = {"kernel": "vmlinuz", "initramfs": "initrd.gz", "rootfs_transport": "rootfs.tar.gz",
                "surface_runtime": "native-surface-runtime.erofs"}
    paths = {"descriptor": descriptor_path}
    for key, filename in expected.items():
        binding = descriptor.get(key)
        if not isinstance(binding, dict) or binding.get("name") != filename:
            raise ImageError(f"development Base descriptor binding is invalid: {key}")
        if SHA256.fullmatch(str(binding.get("sha256", ""))) is None:
            raise ImageError(f"development Base digest is invalid: {key}")
        path = regular_file(candidate_dir / filename, f"development Base {filename}")
        if path.stat().st_size != binding.get("size") or sha256_file(path) != binding["sha256"]:
            raise ImageError(f"development Base bytes differ from descriptor: {filename}")
        paths[key] = path
    rootfs_binding = descriptor.get("rootfs")
    if not isinstance(rootfs_binding, dict) or SHA256.fullmatch(str(rootfs_binding.get("sha256", ""))) is None:
        raise ImageError("development Base rootfs content binding is invalid")
    validate_rootfs_archive(paths["rootfs_transport"], rootfs_binding)
    return descriptor, paths


@contextlib.contextmanager
def mounted_image(image: Path, mountpoint: Path):
    mountpoint.mkdir(parents=True, exist_ok=True)
    run(["mount", "-o", "loop", image, mountpoint])
    try:
        source = run(["findmnt", "-n", "-o", "SOURCE", "--target", mountpoint], capture=True)
        attached = run(["losetup", "-j", image], capture=True).splitlines()
        devices = {line.split(":", 1)[0] for line in attached if ":" in line}
        if source not in devices:
            raise ImageError("loop mount backing-file identity does not match requested image")
        yield mountpoint
    finally:
        run(["umount", mountpoint])


def copy_sparse(source: Path, destination: Path, offset: int) -> None:
    size = source.stat().st_size
    with source.open("rb") as src, destination.open("r+b") as dst:
        position = 0
        if hasattr(os, "SEEK_DATA") and hasattr(os, "SEEK_HOLE"):
            try:
                while position < size:
                    try:
                        data = os.lseek(src.fileno(), position, os.SEEK_DATA)
                    except OSError as exc:
                        if exc.errno == errno.ENXIO:
                            return
                        raise
                    hole = min(os.lseek(src.fileno(), data, os.SEEK_HOLE), size)
                    src.seek(data)
                    dst.seek(offset + data)
                    remaining = hole - data
                    while remaining:
                        chunk = src.read(min(4 * 1024 * 1024, remaining))
                        if not chunk:
                            raise ImageError("partition image ended during sparse copy")
                        dst.write(chunk)
                        remaining -= len(chunk)
                    position = hole
                return
            except OSError:
                pass
        src.seek(0)
        position = 0
        while position < size:
            chunk = src.read(min(4 * 1024 * 1024, size - position))
            if not chunk:
                raise ImageError("partition image ended during copy")
            if any(chunk):
                dst.seek(offset + position)
                dst.write(chunk)
            position += len(chunk)


def seed_workspace(source_repo: Path, destination: Path, source_commit: str) -> dict:
    if source_repo.is_symlink() or not source_repo.is_dir():
        raise ImageError("source repository checkout is missing or unsafe")
    source_repo = source_repo.resolve()
    if run(["git", "rev-parse", "HEAD"], cwd=source_repo, capture=True) != source_commit:
        raise ImageError("source checkout HEAD differs from Base candidate commit")
    if run(["git", "status", "--porcelain", "--untracked-files=all"], cwd=source_repo, capture=True):
        raise ImageError("source checkout is dirty")
    origin = run(["git", "remote", "get-url", "origin"], cwd=source_repo, capture=True)
    if origin not in {WORKSPACE_REMOTE, WORKSPACE_REMOTE.removesuffix(".git")}:
        raise ImageError("source checkout origin is not the canonical OrdaX OS repository")
    if run(["git", "rev-parse", "--is-shallow-repository"], cwd=source_repo, capture=True) == "true":
        raise ImageError("source checkout is shallow; refusing an incomplete USB Git seed")
    if run(["git", "-C", source_repo, "ls-files", "--error-unmatch", "system/entrypoint"], capture=True) != "system/entrypoint":
        raise ImageError("source checkout does not contain the runtime entrypoint")

    destination.parent.mkdir(parents=True, exist_ok=True)
    run(["git", "clone", "--local", "--no-hardlinks", "--no-checkout", source_repo, destination])
    local_config = run(["git", "-C", destination, "config", "--local", "--list"], capture=True)
    if re.search(r"(?im)^core\.sparsecheckout=true$", local_config):
        run(["git", "-C", destination, "sparse-checkout", "disable"])
    run(["git", "-C", destination, "checkout", "-B", "main", source_commit])
    run(["git", "-C", destination, "remote", "set-url", "origin", WORKSPACE_REMOTE])
    run(["git", "-C", destination, "config", "remote.origin.fetch", "+refs/heads/main:refs/remotes/origin/main"])
    run(["git", "-C", destination, "update-ref", "refs/remotes/origin/main", source_commit])
    run(["git", "-C", destination, "branch", "--set-upstream-to=origin/main", "main"])
    run(["git", "-C", destination, "config", "branch.main.remote", "origin"])
    run(["git", "-C", destination, "config", "branch.main.merge", "refs/heads/main"])
    local_config = run(["git", "-C", destination, "config", "--local", "--list"], capture=True)
    if re.search(r"(?im)^(http\..*extraheader|credential\..*)=", local_config):
        raise ImageError("seeded workspace contains local credential material")
    if run(["git", "-C", destination, "remote", "get-url", "origin"], capture=True) != WORKSPACE_REMOTE:
        raise ImageError("seeded workspace origin is not canonical")
    if run(["git", "-C", destination, "rev-parse", "--abbrev-ref", "HEAD"], capture=True) != "main":
        raise ImageError("seeded workspace is not on main")
    if run(["git", "-C", destination, "rev-parse", "refs/remotes/origin/main"], capture=True) != source_commit:
        raise ImageError("seeded origin/main does not match source commit")
    if run(["git", "-C", destination, "status", "--porcelain", "--untracked-files=all"], capture=True):
        raise ImageError("seeded workspace is not clean")
    return {"commit": source_commit, "origin": WORKSPACE_REMOTE, "branch": "main", "clean": True,
            "sparse_checkout": False, "credential_material": False}


def extract_rootfs(transport: Path, destination: Path, source_commit: str, binding: dict) -> None:
    validate_rootfs_archive(transport, binding)
    destination.mkdir(parents=True, exist_ok=True)
    consumer = load_rootfs_consumer()
    try:
        consumer._extract_compressed_rootfs(transport, destination, {"size": binding["size"], "sha256": binding["sha256"]})
        consumer._verify_materialized_tree(destination)
    except (consumer.DevBaseChannelError, OSError) as exc:
        raise ImageError(f"canonical Owner rootfs materialization failed: {exc}") from exc
    (destination / ".ordax-rootfs-commit").write_text(source_commit + "\n", encoding="ascii")
    required = ("bin/busybox", "bin/sh", "usr/bin/git", "sbin/ordax-dev-init", "usr/local/bin/ordax-pull", "usr/local/bin/ordax-run")
    root = destination.resolve(strict=True)
    for relative in required:
        path = destination / relative
        try:
            resolved = path.resolve(strict=True)
            resolved.relative_to(root)
            metadata = resolved.stat()
        except (OSError, RuntimeError, ValueError) as exc:
            raise ImageError(f"materialized Owner rootfs is missing or escaping executable: {relative}") from exc
        if not resolved.is_file() or not os.access(resolved, os.X_OK):
            raise ImageError(f"materialized Owner rootfs is missing executable: {relative}")


def normalize_tree_mtime(root: Path, epoch: int) -> None:
    for current, directories, files in os.walk(root, topdown=False, followlinks=False):
        base = Path(current)
        for name in files + directories:
            path = base / name
            if not path.is_symlink():
                os.utime(path, (epoch, epoch), follow_symlinks=False)
        os.utime(base, (epoch, epoch), follow_symlinks=False)


def load_secure_boot_layout():
    path = ROOT / "boot/esp/secure_boot.py"
    spec = importlib.util.spec_from_file_location("ordax_esp_secure_boot", path)
    if spec is None or spec.loader is None:
        raise ImageError("Secure Boot layout planner cannot be loaded")
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


def install_loader(esp: Path, bootloader: Path, kernel: Path, initramfs: Path, epoch: int,
                   secure_boot_inputs: dict | None = None,
                   graphics_probe: str = "off") -> dict | None:
    """Install the ESP boot files; return the Secure Boot plan, if any.

    Without ``secure_boot_inputs`` this is byte-for-byte the historical
    unsigned layout. With them, boot/esp/secure_boot.py decides: a
    complete signed shim+MOK chain installs the shim layout, anything
    missing/unsigned degrades to the same unsigned layout with named
    reasons (fail-soft: the image build never fails on Secure Boot and
    never claims it). Firmware variables are never written.

    ``graphics_probe="on"`` appends the QEMU graphics-probe token to
    the dev entry's kernel cmdline (issue #2613): the token arms the
    guest's WebKit crash-attribution instrumentation (exec maps, DRM
    identity evidence) that no consumer enables without it. Proof
    images only -- the default "off" keeps the entry byte-identical,
    so the owner's physical stick never carries the token.
    """
    if graphics_probe not in GRAPHICS_PROBE_STATES:
        raise ImageError(f"unknown graphics probe state: {graphics_probe!r}")
    plan = None
    if secure_boot_inputs is None:
        files = (
            (bootloader, esp / f"EFI/BOOT/{ARCH['efiFallbackName']}"),
            (bootloader, esp / f"EFI/systemd/{ARCH['systemdBootName']}"),
            (kernel, esp / "ordax/vmlinuz"),
            (initramfs, esp / "ordax/initrd.gz"),
        )
        for source, target in files:
            target.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(source, target)
            os.utime(target, (epoch, epoch))
    else:
        module = load_secure_boot_layout()
        plan = module.plan_layout(
            bootloader=bootloader, kernel=kernel, initramfs=initramfs,
            **secure_boot_inputs,
        )
        esp.mkdir(parents=True, exist_ok=True)
        module.install_layout(esp, plan, epoch)
    entries = esp / "loader/entries"
    entries.mkdir(parents=True, exist_ok=True)
    # Clean, fast boot: 1s loader menu, quiet kernel on the physical
    # screen (errors only). Serial stays first for diagnostics and the
    # QEMU proof markers, which are userspace echoes to ttyS0 and are
    # unaffected by kernel loglevel. Recovery stays verbose on purpose:
    # it is the diagnostic path, chosen explicitly.
    (esp / "loader/loader.conf").write_text("default ordax-dev.conf\ntimeout 1\neditor no\nconsole-mode keep\n", encoding="utf-8")
    dev_options = (
        "options console=ttyS0,115200n8 console=tty0 quiet loglevel=3 "
        "ordax.distribution_profile=owner-development ordax.base_slot=a"
    )
    if graphics_probe == "on":
        dev_options += f" {GRAPHICS_PROBE_TOKEN}"
    (entries / "ordax-dev.conf").write_text(
        "title OrdaX Owner Development\nlinux /ordax/vmlinuz\ninitrd /ordax/initrd.gz\n"
        + dev_options + "\n",
        encoding="utf-8",
    )
    (entries / "ordax-dev-recovery.conf").write_text(
        "title OrdaX Owner Development - Recuperacao\nlinux /ordax/vmlinuz\ninitrd /ordax/initrd.gz\n"
        "options console=ttyS0,115200n8 console=tty0 loglevel=7 ordax.mode=recovery ordax.distribution_profile=owner-development\n",
        encoding="utf-8",
    )
    if plan is not None and plan["mode"] == "shim-mok-uki":
        # The signed UKI (kernel+initrd+cmdline in one PE image) is the
        # only entry whose whole chain shim verifies; the plain entries
        # above stay as the Secure-Boot-off fallback.
        (entries / "ordax-dev-uki.conf").write_text(
            "title OrdaX Owner Development (Secure Boot)\n"
            "efi /EFI/Linux/ordax.efi\n",
            encoding="utf-8",
        )
    normalize_tree_mtime(esp, epoch)
    return plan


def verify_partition_table(image: Path, layout: dict) -> dict:
    run(["sgdisk", "--verify", image])
    table = json.loads(run(["sfdisk", "--json", image], capture=True))["partitiontable"]
    parts = table.get("partitions", [])
    if table.get("label") != "gpt" or table.get("sectorsize") != SECTOR or len(parts) != 2:
        raise ImageError("image does not contain canonical two-partition GPT")
    expected = ((parts[0], ESP_START, ESP_SECTORS, "ORDAX-ESP", EFI_GUID),
                (parts[1], ORDAX_START, layout["ordax_sectors"], "ORDAX", LINUX_GUID))
    for part, start, size, name, guid in expected:
        if (part.get("start") != start or part.get("size") != size or part.get("name") != name
                or str(part.get("type", "")).lower().strip("{}") != guid):
            raise ImageError(f"partition contract mismatch: {name}")
    return {"scheme": "GPT", "sector_size_bytes": SECTOR, "partition_count": 2,
            "partitions": [
                {"index": 1, "label": "ORDAX-ESP", "filesystem": "vfat", "start_sector": ESP_START, "size_sectors": ESP_SECTORS},
                {"index": 2, "label": "ORDAX", "filesystem": "ext4", "start_sector": ORDAX_START, "size_sectors": layout["ordax_sectors"]},
            ]}


SURFACE_RUNTIME_RELATIVE = Path(
    "state/ordax/runtime/native-surface/offline/native-surface-runtime.erofs"
)
SURFACE_RUNTIME_PIN_RELATIVE = Path(
    "state/ordax/runtime/native-surface/offline/owner-surface-runtime.sha256"
)


def install_surface_runtime(mountpoint: Path, source: Path, sha256: str) -> Path:
    """Seed the verified graphical EROFS + sha256sum pin into ORDAX state.

    The pin records the absolute on-device path so the initramfs handoff can
    run ``sha256sum -c`` after binding /state, exactly like the dev
    bootstrap pin. Without these bytes the Surface launcher fails closed.
    """
    if SHA256.fullmatch(sha256) is None:
        raise ImageError("Surface runtime digest is invalid")
    destination = mountpoint / SURFACE_RUNTIME_RELATIVE
    destination.parent.mkdir(parents=True, exist_ok=True)
    shutil.copyfile(source, destination)
    if sha256_file(destination) != sha256:
        raise ImageError("seeded Surface runtime differs from candidate binding")
    pin = mountpoint / SURFACE_RUNTIME_PIN_RELATIVE
    pin.write_text(
        f"{sha256}  /{SURFACE_RUNTIME_RELATIVE.as_posix()}\n", encoding="ascii"
    )
    return destination


FIRST_RUN_SEED_STATES = ("completed", "pending")

GRAPHICS_PROBE_STATES = ("off", "on")
GRAPHICS_PROBE_TOKEN = "ordax.owner_qemu_graphics_probe=1"

FIRST_RUN_SEED = {
    "schema": "ordax.first-run-state/1",
    "completed": True,
    "locale": "pt-BR",
    "timeZone": "America/Sao_Paulo",
    "accountMode": "local-only",
}


def seed_first_run_complete(mountpoint: Path) -> Path:
    """Seed a completed first-run receipt so the owner stick boots
    straight to the desktop: zero typing, no PIN, no account. The
    native host reads /var/lib/ordax/first-run.json, bind-mounted from
    state/ordax/native-state on the stick. Account/network/PIN stay
    available later in Settings; no default password is created."""
    destination = mountpoint / "state/ordax/native-state/first-run.json"
    destination.parent.mkdir(parents=True, exist_ok=True)
    destination.write_text(
        json.dumps(FIRST_RUN_SEED, separators=(",", ":"), sort_keys=True) + "\n",
        encoding="utf-8",
    )
    os.chmod(destination.parent, 0o700)
    os.chmod(destination, 0o600)
    return destination


def apply_first_run_seed(mountpoint: Path, state: str) -> str:
    """Apply the build-time first-run variant; return its receipt value.

    ``completed`` (the default) seeds the completed receipt, so the
    owner stick boots straight to the desktop. ``pending`` seeds
    nothing: the stick boots into the Welcome/OOBE flow -- the variant
    the OOBE QEMU proof (prove_oobe.py) exercises. This is the single
    point that decides; any other value is a build error, never a
    silent default.
    """
    if state == "completed":
        seed_first_run_complete(mountpoint)
    elif state != "pending":
        raise ImageError(f"unknown first-run seed state: {state!r}")
    return state


def _write_secret_seed(destination: Path, value: str) -> None:
    """Secret file is 0600 from birth, never follows a planted symlink."""
    destination.parent.mkdir(parents=True, exist_ok=True)
    os.chmod(destination.parent, 0o700)
    fd = os.open(destination, os.O_WRONLY | os.O_CREAT | os.O_EXCL
                 | getattr(os, "O_NOFOLLOW", 0), 0o600)
    with os.fdopen(fd, "w", encoding="ascii") as handle:
        handle.write(value + "\n")


def seed_mcp_key(mountpoint: Path) -> bool:
    """Seed the pre-provisioned stick MCP key from the build environment.

    The key comes from the ORDAX_STICK_MCP_KEY CI secret; it is never
    printed, never written to the receipt, and absent secret simply
    means the image ships with the MCP agent off (fail-soft).
    """
    key = os.environ.get("ORDAX_STICK_MCP_KEY", "").strip()
    if len(key) < 32:
        return False
    destination = mountpoint / "state/ordax/mcp/key"
    _write_secret_seed(destination, key)
    return True


def seed_github_token(mountpoint: Path) -> bool:
    """Seed the pre-provisioned GitHub token from the build environment.

    Same pattern as the stick MCP key: the token comes from the
    ORDAX_STICK_GITHUB_TOKEN CI secret, is never printed, never written
    to the receipt, and an absent secret simply means the image ships
    without it (the MCP commit_and_push tool then fails honestly on
    auth instead of pushing). Zero typing on the notebook.
    """
    token = os.environ.get("ORDAX_STICK_GITHUB_TOKEN", "").strip()
    # A token with embedded whitespace/control characters is a paste
    # accident, not a credential: it would corrupt the Authorization
    # header the agent builds. Refuse to seed it (fail-soft, named in
    # the receipt as not seeded) instead of shipping a broken push.
    if len(token) < 20 or any(ch.isspace() or ord(ch) < 0x20 for ch in token):
        return False
    destination = mountpoint / "state/ordax/mcp/github-token"
    _write_secret_seed(destination, token)
    return True


def build_image(candidate_dir: Path, source_repo: Path, bootloader: Path, source_commit: str, out_dir: Path,
                secure_boot_inputs: dict | None = None, first_run_seed: str = "completed",
                graphics_probe: str = "off") -> dict:
    if first_run_seed not in FIRST_RUN_SEED_STATES:
        raise ImageError(f"unknown first-run seed state: {first_run_seed!r}")
    if graphics_probe not in GRAPHICS_PROBE_STATES:
        raise ImageError(f"unknown graphics probe state: {graphics_probe!r}")
    contract = load_contract()
    require_root()
    descriptor, inputs = candidate_inputs(candidate_dir, source_commit)
    bootloader = regular_file(bootloader, "pinned systemd-boot EFI candidate")
    if bootloader.name != ARCH["systemdBootName"]:
        raise ImageError("bootloader filename is not canonical")
    run([sys.executable, "boot/esp/build.py", "verify", "--out-dir", bootloader.parent], cwd=ROOT)
    if source_repo.is_symlink() or not source_repo.is_dir():
        raise ImageError("source repository checkout is missing or unsafe")
    source_repo = source_repo.resolve()
    if run(["git", "rev-parse", "HEAD"], cwd=source_repo, capture=True) != source_commit:
        raise ImageError("source checkout and Base candidate commits differ")
    if run(["git", "status", "--porcelain", "--untracked-files=all"], cwd=source_repo, capture=True):
        raise ImageError("source checkout is dirty")

    if out_dir.is_symlink():
        raise ImageError("output directory may not be a symlink")
    out_dir = out_dir.resolve()
    if out_dir == Path("/dev") or Path("/dev") in out_dir.parents:
        raise ImageError("USB image output may never target /dev or a block device")
    out_dir.mkdir(parents=True, exist_ok=True)
    image_out = out_dir / "ordax-owner-usb-dev.img"
    receipt_out = out_dir / "ordax-owner-usb-dev.receipt.json"
    sums_out = out_dir / "SHA256SUMS"
    if any(path.exists() or path.is_symlink() for path in (image_out, receipt_out, sums_out)):
        raise ImageError("refusing to overwrite an existing Owner USB Dev image artifact")

    layout = layout_for(contract["image_size_bytes"])
    epoch = int(run(["git", "show", "-s", "--format=%ct", source_commit], cwd=source_repo, capture=True))
    with tempfile.TemporaryDirectory(prefix="ordax-owner-usb-dev-", dir=out_dir) as temporary:
        work = Path(temporary)
        esp_image, ordax_image, disk_image = work / "esp.img", work / "ordax.img", work / "disk.img"
        for path, size in ((esp_image, ESP_SECTORS * SECTOR), (ordax_image, layout["ordax_size_bytes"]), (disk_image, layout["image_size_bytes"])):
            with path.open("xb") as handle:
                handle.truncate(size)
        old_fake_time = os.environ.get("E2FSPROGS_FAKE_TIME")
        os.environ["E2FSPROGS_FAKE_TIME"] = str(epoch)
        try:
            run(["mkfs.vfat", "-F", "32", "-n", "ORDAX-ESP", "-i", source_commit[:8].upper(), "--invariant", esp_image])
            run(["mkfs.ext4", "-F", "-L", "ORDAX", "-U", deterministic_uuid(source_commit, "ordax-ext4"), "-m", "0", ordax_image])
        finally:
            if old_fake_time is None:
                os.environ.pop("E2FSPROGS_FAKE_TIME", None)
            else:
                os.environ["E2FSPROGS_FAKE_TIME"] = old_fake_time

        with mounted_image(ordax_image, work / "mnt-ordax") as mountpoint:
            for directory in ("state", "workspace", "home", "versions", "bootstrap", "bootstrap/recovery"):
                (mountpoint / directory).mkdir(parents=True, exist_ok=True)
            (mountpoint / "state/ordax/base-update/rootfs").mkdir(parents=True, exist_ok=True)
            (mountpoint / "state/network").mkdir(parents=True, exist_ok=True)
            rootfs_version = mountpoint / "versions" / source_commit
            extract_rootfs(inputs["rootfs_transport"], rootfs_version, source_commit, descriptor["rootfs"])
            workspace_info = seed_workspace(source_repo, mountpoint / "workspace/ordax", source_commit)
            for relative in ("bootstrap/entrypoint", "bootstrap/recovery/entrypoint"):
                source = regular_file(source_repo / relative, f"Owner USB bootstrap {relative}")
                destination = mountpoint / relative
                destination.parent.mkdir(parents=True, exist_ok=True)
                shutil.copy2(source, destination)
            (mountpoint / "state/ordax/base-update/rootfs/slot-a").write_text(source_commit + "\n", encoding="ascii")
            # ordax-run refuses to start without the recorded current
            # commit; a fresh stick must boot offline on its seed.
            (mountpoint / "state/ordax/current-commit").write_text(source_commit + "\n", encoding="ascii")
            install_surface_runtime(
                mountpoint,
                inputs["surface_runtime"],
                descriptor["surface_runtime"]["sha256"],
            )
            mcp_key_seeded = seed_mcp_key(mountpoint)
            github_token_seeded = seed_github_token(mountpoint)
            apply_first_run_seed(mountpoint, first_run_seed)
            normalize_tree_mtime(mountpoint / "workspace/ordax", epoch)
            normalize_tree_mtime(rootfs_version, epoch)

        sb_inputs = dict(secure_boot_inputs) if secure_boot_inputs else None
        # The signed kernel replaces the plain one on the ESP; the UKI
        # embeds its own copy. Without signed inputs this is unchanged.
        esp_kernel = (sb_inputs.pop("signed_kernel", None) or inputs["kernel"]) if sb_inputs else inputs["kernel"]
        with mounted_image(esp_image, work / "mnt-esp") as mountpoint:
            sb_plan = install_loader(mountpoint, bootloader, esp_kernel, inputs["initramfs"], epoch,
                                     secure_boot_inputs=sb_inputs,
                                     graphics_probe=graphics_probe)

        esp_info = run(["blkid", "-p", "-o", "export", esp_image], capture=True)
        ordax_info = run(["blkid", "-p", "-o", "export", ordax_image], capture=True)
        if "TYPE=vfat" not in esp_info or "LABEL=ORDAX-ESP" not in esp_info:
            raise ImageError("ESP filesystem image does not have canonical FAT32 label")
        if "TYPE=ext4" not in ordax_info or "LABEL=ORDAX" not in ordax_info:
            raise ImageError("Owner root filesystem image does not have canonical ext4 label")

        run(["sgdisk", "--clear", f"--disk-guid={deterministic_uuid(source_commit, 'disk')}",
             f"--new=1:{ESP_START}:+256M", "--typecode=1:ef00", "--change-name=1:ORDAX-ESP",
             f"--partition-guid=1:{deterministic_uuid(source_commit, 'partition-1')}",
             f"--new=2:{ORDAX_START}:0", "--typecode=2:8300", "--change-name=2:ORDAX",
             f"--partition-guid=2:{deterministic_uuid(source_commit, 'partition-2')}", disk_image])
        copy_sparse(esp_image, disk_image, ESP_START * SECTOR)
        copy_sparse(ordax_image, disk_image, ORDAX_START * SECTOR)
        partition_receipt = verify_partition_table(disk_image, layout)
        image_sha = sha256_file(disk_image)
        receipt = {
            "$schema": SCHEMA,
            "status": "internal-development-candidate",
            "source_commit": source_commit,
            "rootfs_profile": "owner-development",
            "rootfs_slot_a_commit": source_commit,
            "update_mechanism": "ordax-pull-git-first",
            "workspace": workspace_info,
            "candidate_artifacts": {
                name: {"sha256": sha256_file(path), "size": path.stat().st_size}
                for name, path in (("dev-base.json", inputs["descriptor"]), ("vmlinuz", inputs["kernel"]),
                                    ("initrd.gz", inputs["initramfs"]), ("rootfs.tar.gz", inputs["rootfs_transport"]),
                                    ("native-surface-runtime.erofs", inputs["surface_runtime"]),
                                    (ARCH["systemdBootName"], bootloader))
            },
            "partition_table": partition_receipt,
            "image_size_bytes": layout["image_size_bytes"],
            "image_sha256": image_sha,
            "filesystem_labels": ["ORDAX-ESP", "ORDAX"],
            "physical_boot_authorized": False,
            "physical_boot_proven": False,
            "physical_write_authorized": False,
            "public_release": False,
            "secure_boot_proven": False,
            "secure_boot": {
                "mode": sb_plan["mode"] if sb_plan else "unsigned-fallback",
                "reasons": sb_plan["reasons"] if sb_plan else ["shim-mok-inputs-not-provided"],
                "claim_ready": bool(sb_plan and sb_plan["secureBootClaimReady"]),
            },
            "ordax_pull_present": True,
            # Booleans only, never values: an absent CI secret must be
            # visible in the receipt instead of discovered on the
            # notebook when commit_and_push fails on auth.
            "seeded_credentials": {
                "mcp_key": mcp_key_seeded,
                "github_token": github_token_seeded,
            },
            "first_run_seed": first_run_seed,
            "graphics_probe": graphics_probe,
            "first_boot_network_required_for_checkout": False,
        }
        os.replace(disk_image, image_out)
        receipt_out.write_text(json.dumps(receipt, indent=2, sort_keys=True) + "\n", encoding="utf-8")
        sums_out.write_text(f"{sha256_file(image_out)}  {image_out.name}\n{sha256_file(receipt_out)}  {receipt_out.name}\n", encoding="utf-8")
    return verify_image(image_out, receipt_out, source_commit)


def verify_image(image: Path, receipt_path: Path, source_commit: str) -> dict:
    image = regular_file(image, "Owner USB Dev raw image")
    receipt_path = regular_file(receipt_path, "Owner USB Dev image receipt")
    receipt = json.loads(receipt_path.read_text(encoding="utf-8"))
    seeded = receipt.get("seeded_credentials")
    if seeded is not None and (
        not isinstance(seeded, dict)
        or set(seeded) != {"mcp_key", "github_token"}
        or not all(isinstance(value, bool) for value in seeded.values())
    ):
        raise ImageError("Owner USB Dev receipt seeded_credentials must be booleans only")
    # Receipts from before the variant existed are the completed
    # (desktop) variant by definition; a present value must be one of
    # the two named states, so a proof can trust the pairing.
    first_run_seed = receipt.get("first_run_seed", "completed")
    if first_run_seed not in FIRST_RUN_SEED_STATES:
        raise ImageError("Owner USB Dev receipt first_run_seed is invalid")
    # Same rule for the graphics-probe variant: receipts from before
    # it existed are the probe-off variant by definition; a present
    # value must be one of the two named states, so a #2613 matrix
    # cell can trust that the image it booted was the armed one.
    graphics_probe = receipt.get("graphics_probe", "off")
    if graphics_probe not in GRAPHICS_PROBE_STATES:
        raise ImageError("Owner USB Dev receipt graphics_probe is invalid")
    layout = layout_for(load_contract()["image_size_bytes"])
    workspace = receipt.get("workspace", {})
    if (
        receipt.get("$schema") != SCHEMA or receipt.get("status") != "internal-development-candidate"
        or receipt.get("source_commit") != source_commit or receipt.get("rootfs_slot_a_commit") != source_commit
        or receipt.get("rootfs_profile") != "owner-development" or receipt.get("update_mechanism") != "ordax-pull-git-first"
        or receipt.get("image_size_bytes") != layout["image_size_bytes"] or receipt.get("image_sha256") != sha256_file(image)
        or receipt.get("physical_boot_authorized") is not False or receipt.get("physical_boot_proven") is not False
        or receipt.get("physical_write_authorized") is not False or receipt.get("public_release") is not False
        or receipt.get("secure_boot_proven") is not False or receipt.get("ordax_pull_present") is not True
        or workspace.get("commit") != source_commit or workspace.get("origin") != WORKSPACE_REMOTE
        or workspace.get("branch") != "main" or workspace.get("clean") is not True
        or workspace.get("sparse_checkout") is not False or workspace.get("credential_material") is not False
    ):
        raise ImageError("Owner USB Dev image receipt is invalid or authorizes a forbidden action")
    artifacts = receipt.get("candidate_artifacts", {})
    surface_artifact = artifacts.get("native-surface-runtime.erofs", {})
    if (
        SHA256.fullmatch(str(surface_artifact.get("sha256", ""))) is None
        or not isinstance(surface_artifact.get("size"), int)
        or surface_artifact.get("size", 0) <= 0
    ):
        raise ImageError("Owner USB Dev image receipt lacks the Surface runtime binding")
    if image.stat().st_size != layout["image_size_bytes"]:
        raise ImageError("Owner USB Dev image size differs from contract")
    table = verify_partition_table(image, layout)
    if receipt.get("partition_table") != table:
        raise ImageError("receipt partition table differs from raw image")
    sums = image.parent / "SHA256SUMS"
    if not sums.is_file() or sums.is_symlink():
        raise ImageError("Owner USB Dev checksum manifest is missing or unsafe")
    expected = {f"{sha256_file(image)}  {image.name}", f"{sha256_file(receipt_path)}  {receipt_path.name}"}
    if set(sums.read_text(encoding="utf-8").splitlines()) != expected:
        raise ImageError("Owner USB Dev checksum manifest is invalid")
    return {"status": "verified", "source_commit": source_commit, "image_sha256": receipt["image_sha256"],
            "image_size_bytes": receipt["image_size_bytes"], "partition_count": 2,
            "physical_write_authorized": False, "physical_boot_proven": False,
            "seeded_credentials": seeded,
            "first_run_seed": first_run_seed,
            "graphics_probe": graphics_probe,
            "update_mechanism": "ordax-pull-git-first"}


def main() -> int:
    parser = argparse.ArgumentParser()
    sub = parser.add_subparsers(dest="command", required=True)
    sub.add_parser("check")
    build = sub.add_parser("build")
    build.add_argument("--candidate-dir", type=Path, required=True)
    build.add_argument("--source-repo", type=Path, default=ROOT)
    build.add_argument("--bootloader", type=Path, required=True)
    build.add_argument("--source-commit", required=True)
    build.add_argument("--out-dir", type=Path, required=True)
    # Optional signed Secure Boot set produced by boot/esp/sign.py.
    # Absent or incomplete inputs degrade to the unsigned layout with
    # named reasons in the receipt; the build never fails on them.
    build.add_argument("--shim", type=Path)
    build.add_argument("--mok-manager", type=Path)
    build.add_argument("--second-stage", type=Path)
    build.add_argument("--mok-cert", type=Path)
    build.add_argument("--uki", type=Path)
    build.add_argument("--signed-kernel", type=Path)
    build.add_argument("--expected-mok-sha256")
    # First-run variant of the same candidate. The default preserves
    # the owner stick exactly: a completed receipt is seeded and the
    # stick boots straight to the desktop. "pending" seeds no receipt,
    # so the stick boots into the Welcome/OOBE flow -- the variant
    # prove_oobe.py proves in QEMU. The build receipt records the
    # variant as first_run_seed so a proof can trust the pairing.
    build.add_argument("--first-run-seed", choices=FIRST_RUN_SEED_STATES,
                       default="completed")
    # Graphics-probe variant of the same candidate (issue #2613).
    # "on" appends ordax.owner_qemu_graphics_probe=1 to the dev
    # entry's cmdline, arming the guest's WebKit crash-attribution
    # instrumentation (exec maps, DRM identity evidence) for the
    # QEMU graphics matrix. The default keeps the image
    # byte-identical and the token off the owner's physical stick.
    # The build receipt records the variant as graphics_probe so a
    # proof can trust the pairing.
    build.add_argument("--graphics-probe", choices=GRAPHICS_PROBE_STATES,
                       default="off")
    verify = sub.add_parser("verify")
    verify.add_argument("--image", type=Path, required=True)
    verify.add_argument("--receipt", type=Path, required=True)
    verify.add_argument("--source-commit", required=True)
    args = parser.parse_args()
    try:
        if args.command == "check":
            result = load_contract()
        elif args.command == "build":
            sb = None
            if any((args.shim, args.mok_manager, args.second_stage, args.mok_cert, args.uki)):
                sb = {"shim": args.shim, "mok_manager": args.mok_manager,
                      "second_stage": args.second_stage, "mok_cert": args.mok_cert,
                      "uki": args.uki, "signed_kernel": args.signed_kernel,
                      "expected_mok_sha256": args.expected_mok_sha256}
            result = build_image(args.candidate_dir, args.source_repo, args.bootloader, args.source_commit, args.out_dir,
                                 secure_boot_inputs=sb, first_run_seed=args.first_run_seed,
                                 graphics_probe=args.graphics_probe)
        else:
            result = verify_image(args.image, args.receipt, args.source_commit)
        print(json.dumps(result, indent=2, sort_keys=True))
        return 0
    except (ImageError, OSError, json.JSONDecodeError, KeyError, ValueError) as exc:
        print(f"owner-usb-dev-image: ERROR: {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
