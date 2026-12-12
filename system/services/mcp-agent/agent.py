#!/usr/bin/env python3
"""OrdaX stick MCP agent: relay long-poll plus direct LAN MCP server.

Owner tool, not a product surface: it starts with the Surface session,
reads its pre-provisioned key from /state/ordax/mcp/key (seeded into the
image from the ORDAX_STICK_MCP_KEY build secret, 0600) and never blocks
boot. No key in the image = agent stays off and nothing listens. With a
key it also serves the same MCP JSON-RPC protocol directly on the local
network (fixed port 17641, Bearer auth with the same key) so the owner's
PC can reach the notebook over Wi-Fi without the relay. The owner types
nothing.
"""
from __future__ import annotations

import base64
import hashlib
import hmac
import json
import os
import platform
import re
import shlex
import shutil
import socket
import struct
import signal
import subprocess
import sys
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import urllib.error
import urllib.request
from pathlib import Path

STATE_DIR = Path(os.environ.get("ORDAX_STATE_DIR", "/state/ordax"))
MCP_DIR = STATE_DIR / "mcp"
KEY_FILE = MCP_DIR / "key"
WORKTREE = os.environ.get("ORDAX_WORKTREE", "/workspace/ordax")
RELAY_URL = os.environ.get(
    "ORDAX_MCP_RELAY_URL", "https://ordax-stick-mcp.ordaxsystems.workers.dev"
).rstrip("/")
POLL_TIMEOUT = 35
MAX_OUTPUT = 200_000
LAN_PORT = 17641
LAN_MAX_REQUEST = 16 * 1_048_576  # 16 MiB request body cap on the LAN server
LAN_SOCKET_TIMEOUT = 30  # per recv/send, not per tool execution
LAN_MAX_CONCURRENT = 8
MDNS_NAME = "ordax.local"
MDNS_SERVICE = "_ordax-mcp._tcp.local"
MDNS_ADDR = "224.0.0.251"
MDNS_PORT = 5353


def load_key():
    """Pre-provisioned key only. Absent/short key -> None (agent off)."""
    try:
        # Repair loose modes automatically; never refuse the owner.
        os.chmod(KEY_FILE, 0o600)
        key = KEY_FILE.read_text(encoding="utf-8").strip()
    except OSError:
        return None
    return key if len(key) >= 32 else None


def _clean_env(base=None):
    """Inherited env minus secret-bearing names (hooks/children)."""
    env = dict(os.environ if base is None else base)
    for name in list(env):
        upper = name.upper()
        if any(word in upper for word in
               ("TOKEN", "SECRET", "PASSWORD", "PASSWD", "API_KEY",
                "PRIVATE_KEY", "CREDENTIAL")):
            del env[name]
    return env


def _run(argv, timeout=120, cwd=None, env=None):
    try:
        done = subprocess.run(
            argv, capture_output=True, text=True, timeout=timeout, cwd=cwd,
            env=_clean_env() if env is None else env
        )
        out = (done.stdout or "") + (done.stderr or "")
        return {"exit_code": done.returncode,
                "output": redact_secrets(out[-MAX_OUTPUT:])}
    except subprocess.TimeoutExpired as exc:
        out = ((exc.stdout or b"") + (exc.stderr or b""))
        if isinstance(out, bytes):
            out = out.decode("utf-8", "replace")
        return {"exit_code": 124, "output": out[-MAX_OUTPUT:] + "\n[timeout]"}
    except OSError as exc:
        return {"exit_code": 127, "output": str(exc)}


def tool_system_info(_args):
    info = {
        "hostname": platform.node(),
        "kernel": platform.release(),
        "machine": platform.machine(),
        "python": platform.python_version(),
        "worktree": WORKTREE,
        "uptime_seconds": None,
        "checkout_head": None,
    }
    try:
        info["uptime_seconds"] = float(Path("/proc/uptime").read_text().split()[0])
    except (OSError, ValueError, IndexError):
        pass
    head = _run(["git", "-C", WORKTREE, "rev-parse", "HEAD"], timeout=15)
    if head["exit_code"] == 0:
        info["checkout_head"] = head["output"].strip()
    return info


def tool_terminal_exec(args):
    command = str(args.get("command", "")).strip()
    if not command:
        raise ValueError("command is required")
    timeout = min(int(args.get("timeout_seconds", 120)), 600)
    return _run(["/bin/sh", "-c", command], timeout=timeout)


def tool_list_directory(args):
    path = Path(str(args.get("path", "/")))
    entries = []
    for child in sorted(path.iterdir(), key=lambda p: p.name):
        try:
            st = child.stat()
            entries.append(
                {"name": child.name, "dir": child.is_dir(), "size": st.st_size}
            )
        except OSError:
            entries.append({"name": child.name, "dir": False, "size": None})
    return {"path": str(path), "entries": entries[:1000]}


def tool_read_text_file(args):
    path = Path(str(args["path"]))
    # Same accidental-secret guard as binary transfer: the owner hand can
    # still use terminal_exec deliberately, but a plain file read must
    # not quietly pull the MCP key / GitHub token / PSK into a transcript.
    _refuse_sensitive(path, broad=False)
    offset = max(0, int(args.get("offset", 0)))
    limit = int(args.get("limit", MAX_OUTPUT))
    limit = MAX_OUTPUT if limit <= 0 else min(limit, 4_000_000)
    size = path.stat().st_size
    with path.open("rb") as fh:
        fh.seek(offset)
        data = fh.read(limit)
    return {"path": str(path), "content": data.decode("utf-8", "replace"),
            "offset": offset, "next_offset": offset + len(data),
            "size": size, "eof": offset + len(data) >= size}


def tool_write_text_file(args):
    path = Path(str(args["path"]))
    _refuse_sensitive(path, broad=False)
    path.parent.mkdir(parents=True, exist_ok=True)
    mode = "a" if args.get("append") else "w"
    with path.open(mode, encoding="utf-8") as fh:
        fh.write(str(args.get("content", "")))
    return {"path": str(path), "bytes": path.stat().st_size,
            "appended": bool(args.get("append"))}


# --- background processes: long commands never block the queue ---
_BG = {}
_BG_LOCK = threading.Lock()
_BG_SEQ = [0]


def _bg_snapshot(entry):
    rc = entry["proc"].poll()
    return {"id": entry["id"], "pid": entry["proc"].pid,
            "command": entry["command"], "running": rc is None,
            "exit_code": rc, "started_at": entry["started_at"],
            "log": str(entry["log"])}


def tool_process_start(args):
    command = str(args.get("command", "")).strip()
    if not command:
        raise ValueError("command is required")
    log_dir = MCP_DIR / "processes"
    log_dir.mkdir(parents=True, exist_ok=True, mode=0o700)
    try:
        os.chmod(log_dir, 0o700)
    except OSError:
        pass
    with _BG_LOCK:
        _BG_SEQ[0] += 1
        proc_id = f"p{_BG_SEQ[0]}-{int(time.time())}"
    log_path = log_dir / f"{proc_id}.log"
    # Command output may contain secrets: log is owner-only from birth.
    log_fh = os.fdopen(
        os.open(log_path, os.O_WRONLY | os.O_CREAT | os.O_APPEND, 0o600), "ab")
    try:
        proc = subprocess.Popen(
            ["/bin/sh", "-c", command], stdout=log_fh,
            stderr=subprocess.STDOUT, stdin=subprocess.DEVNULL,
            cwd=args.get("cwd") or None, start_new_session=True)
    finally:
        log_fh.close()
    entry = {"id": proc_id, "proc": proc, "command": command,
             "log": log_path, "started_at": time.time()}
    with _BG_LOCK:
        _BG[proc_id] = entry
    return _bg_snapshot(entry)


def _bg_entry(args):
    proc_id = str(args.get("id", ""))
    with _BG_LOCK:
        entry = _BG.get(proc_id)
    if entry is None:
        raise ValueError(f"unknown process id: {proc_id}")
    return entry


def tool_process_log(args):
    entry = _bg_entry(args)
    offset = max(0, int(args.get("offset", 0)))
    limit = int(args.get("limit", MAX_OUTPUT))
    limit = MAX_OUTPUT if limit <= 0 else min(limit, 4_000_000)
    try:
        size = entry["log"].stat().st_size
        with entry["log"].open("rb") as fh:
            fh.seek(offset)
            data = fh.read(limit)
    except OSError:
        size, data = 0, b""
    snap = _bg_snapshot(entry)
    snap.update({"output": redact_secrets(data.decode("utf-8", "replace")),
                 "offset": offset, "next_offset": offset + len(data),
                 "size": size})
    return snap


def tool_process_kill(args):
    entry = _bg_entry(args)
    proc = entry["proc"]
    if proc.poll() is None:
        sig = signal.SIGKILL if str(args.get("signal", "TERM")).upper() == "KILL" else signal.SIGTERM
        try:
            os.killpg(proc.pid, sig)
        except (ProcessLookupError, PermissionError):
            proc.send_signal(sig)
        try:
            proc.wait(timeout=5)
        except subprocess.TimeoutExpired:
            pass
    return _bg_snapshot(entry)


def tool_process_list(_args):
    result = _run(["ps", "aux"], timeout=15)
    with _BG_LOCK:
        result["background"] = [_bg_snapshot(e) for e in _BG.values()]
    return result


def tool_git_status(_args):
    return _run(["git", "-C", WORKTREE, "status", "--porcelain=v1", "-b"], timeout=30)


# --- commit_and_push: edit on the stick, one call, commit on main ---
# Git with HTTPS lives in the shared-libs Surface runtime. This agent
# already runs inside that chroot (worktree /ordax/workspace/ordax), so
# git is direct there; from the host it goes through the chroot, same
# translation as system/supervisor run_bounded_git. Push is never
# forced: a refused push (non-fast-forward, auth) is reported honestly
# with the local commit preserved. No credential is seeded in the image
# today; if the owner provisions state/ordax/mcp/github-token (0600),
# it is passed via environment config only, never argv or logs.
_RUNTIME_ROOT = Path(os.environ.get(
    "ORDAX_SURFACE_RUNTIME_ROOT", "/run/ordax/runtime/native-surface/rootfs"))
_SENSITIVE_BASENAMES = (".env", "id_rsa", "id_ed25519", "id_ecdsa",
                        "id_dsa", ".netrc", ".authinfo", ".npmrc",
                        ".pypirc", ".dockercfg", "auth.json")
_SENSITIVE_SUBSTRINGS = ("secret", "credential", "token", "password",
                         "passwd", "private_key", "private-key")
_SENSITIVE_SUFFIXES = (".pem", ".key", ".p12", ".pfx", ".jks",
                       ".keystore", ".kdbx")
# A secret is also secret by where it lives: anything under a credential
# directory (.ssh/config, secrets/prod.txt, .aws/...) is excluded even
# when the file name itself looks harmless.
_SENSITIVE_DIRS = (".ssh", ".gnupg", ".aws", ".docker", "secret",
                   "secrets", "credential", "credentials")


def _is_sensitive_path(rel, broad=True):
    parts = [p.lower() for p in Path(rel).parts]
    base = parts[-1] if parts else ""
    if any(part in _SENSITIVE_DIRS for part in parts):
        return True
    if base.startswith(".env") or base in _SENSITIVE_BASENAMES:
        return True
    if any(base.startswith(name + ".") or base.startswith(name + "_")
           for name in _SENSITIVE_BASENAMES):
        return True
    if base.endswith(_SENSITIVE_SUFFIXES):
        return True
    if broad and any(word in base for word in _SENSITIVE_SUBSTRINGS):
        return True
    # The seeded MCP key / provisioned token, by location.
    return parts[-3:] == ["ordax", "mcp", "key"] or \
        parts[-3:] == ["ordax", "mcp", "github-token"]


def _staged_sensitive_paths():
    """Staged paths that must never be committed, rename sources included.

    A rename of .env to notes.txt stages only the innocent-looking
    destination in --name-only; --name-status -z still names the
    sensitive source, so the destination is excluded with it.
    """
    staged = _git(["diff", "--cached", "--name-status", "-z",
                   "--find-renames"], timeout=60)
    fields = [p for p in staged["output"].split("\0") if p]
    files, sensitive, index = [], [], 0
    while index < len(fields):
        status = fields[index]
        index += 1
        if status[:1] in ("R", "C") and index + 1 < len(fields):
            source, dest = fields[index], fields[index + 1]
            index += 2
            files.append(dest)
            if _is_sensitive_path(source) or _is_sensitive_path(dest):
                sensitive.append(dest)
        elif index < len(fields):
            dest = fields[index]
            index += 1
            files.append(dest)
            if _is_sensitive_path(dest):
                sensitive.append(dest)
    return files, sensitive


def _git_env():
    env = {**_clean_env(), "HOME": "/tmp", "GIT_TERMINAL_PROMPT": "0"}
    token_file = MCP_DIR / "github-token"
    try:
        token = token_file.read_text(encoding="utf-8").strip()
    except OSError:
        token = ""
    if token:
        env.update({
            "GIT_CONFIG_COUNT": "1",
            "GIT_CONFIG_KEY_0":
                "http.https://github.com/.extraHeader",
            "GIT_CONFIG_VALUE_0": f"Authorization: Bearer {token}",
        })
    return env


def _git(argv, timeout=120):
    """Run git in the worktree, via the runtime chroot when on host."""
    worktree = WORKTREE
    prefix = []
    if not worktree.startswith("/ordax/") and \
            os.access(_RUNTIME_ROOT / "usr/bin/git", os.X_OK) and \
            (_RUNTIME_ROOT / "ordax/workspace").is_dir():
        # Host /workspace and /state are /ordax/... inside the chroot.
        if worktree.startswith(("/workspace/", "/state/")):
            worktree = "/ordax" + worktree
        argv = ["/ordax" + a if a.startswith(("/workspace/", "/state/"))
                else a for a in argv]
        prefix = ["/bin/busybox", "chroot", str(_RUNTIME_ROOT)]
    git_bin = "/usr/bin/git" if prefix else (
        shutil.which("git") or "/usr/bin/git")
    return _run(prefix + [git_bin, "-c", f"safe.directory={worktree}",
                          "-C", worktree] + argv,
                timeout=timeout, env=_git_env())


def tool_commit_and_push(args):
    message = str(args.get("message", "")).strip()
    if not message:
        raise ValueError("message is required")
    timeout = min(max(int(args.get("timeout_seconds", 300)), 30), 600)
    listed = args.get("paths")
    if listed is not None:
        if not isinstance(listed, list) or not listed:
            raise ValueError("paths must be a non-empty list when given")
        paths = []
        for raw in listed:
            rel = str(raw).strip()
            if not rel or rel.startswith("/") or ".." in Path(rel).parts:
                raise ValueError(f"path must be relative to the checkout: {raw!r}")
            if _is_sensitive_path(rel):
                raise ValueError(f"refusing sensitive path: {rel}")
            paths.append(rel)
        excluded = []
    else:
        status = _git(["status", "--porcelain=v1", "-z",
                       "--untracked-files=all"], timeout=60)
        if status["exit_code"] != 0:
            raise RuntimeError(f"git status failed: {status['output'][-1000:]}")
        paths, excluded = [], []
        entries = status["output"].split("\0")
        index = 0
        while index < len(entries):
            entry = entries[index]
            index += 1
            if len(entry) < 4:
                continue
            code, rel = entry[:2], entry[3:]
            source = None
            if "R" in code or "C" in code:
                # Rename/copy source path follows in -z mode. Renaming
                # .env to notes.txt must not launder the secret into
                # an innocent-looking destination.
                source = entries[index] if index < len(entries) else None
                index += 1
            if _is_sensitive_path(rel) or \
                    (source and _is_sensitive_path(source)):
                excluded.append(rel)
            else:
                paths.append(rel)
    if not paths:
        raise RuntimeError(
            "nothing to commit: no modified files"
            + (f" (sensitive excluded: {', '.join(excluded)})"
               if excluded else ""))
    add = _git(["add", "-A", "--"] + paths, timeout=120)
    if add["exit_code"] != 0:
        raise RuntimeError(f"git add failed: {add['output'][-1000:]}")
    staged_files, sensitive = _staged_sensitive_paths()
    if sensitive:
        # A listed directory (or a file staged before this call) can
        # pull a secret into the index past the per-path checks above.
        # Unstage it and report it excluded, like all-modified mode;
        # raising here would leave the rest staged to leak into the
        # next commit. The secret itself is never committed.
        _git(["reset", "-q", "--"] + sensitive, timeout=60)
        excluded = excluded + [p for p in sensitive if p not in excluded]
        staged_files = [p for p in staged_files if p not in sensitive]
    if not staged_files:
        raise RuntimeError(
            "nothing to commit: listed paths are unchanged"
            + (f" (sensitive excluded: {', '.join(excluded)})"
               if excluded else ""))
    commit = _git(["-c", "user.name=ordax-stick",
                   "-c", "user.email=ordax-stick@ordax.local",
                   "commit", "-m", message], timeout=120)
    if commit["exit_code"] != 0:
        raise RuntimeError(f"git commit failed: {commit['output'][-1000:]}")
    head = _git(["rev-parse", "HEAD"], timeout=30)
    sha = head["output"].strip() if head["exit_code"] == 0 else None
    push = _git(["push", "origin", "HEAD:main"], timeout=timeout)
    result = {"commit": sha, "message": message, "files": staged_files,
              "excluded_sensitive": excluded,
              "pushed": push["exit_code"] == 0,
              "push_output": push["output"][-2000:]}
    if not result["pushed"]:
        result["push_error"] = (
            "push refused (never forced); commit kept locally on the "
            "stick. Fix the cause (auth token at "
            "state/ordax/mcp/github-token, or pull/rebase a "
            "non-fast-forward) and push again.")
    return result


# --- host_exec + binary chunks: host rootfs and byte-exact transfer ---
# The agent runs inside the graphical runtime chroot, where /proc is the
# host proc. PID 1 is the host init, so /proc/1/root is the host rootfs:
# busybox chroot there runs the host shell (host binaries, host paths),
# unlike terminal_exec, which is the runtime chroot shell. The child
# gets a minimal environment: nothing inherited, so no agent secret can
# leak into the host shell or its logs. ORDAX_HOST_ROOT overrides the
# host root for tests only.
HOST_ROOT = Path(os.environ.get("ORDAX_HOST_ROOT", "/proc/1/root"))


def _host_tool_argv(absolute_path, args):
    """Argv for a host-rootfs tool, or None when it exists nowhere.

    The agent runs in the graphical chroot: /sbin/ip (iproute2) and
    /usr/sbin/wpa_cli exist only in the host rootfs, never in the
    runtime. Calling those absolute paths locally silently failed, so
    run them through the host root like host_exec; fall back to a
    same-path local binary only when no distinct host root is visible
    (tests / agent already on the host).
    """
    relative = absolute_path.lstrip("/")
    busybox = shutil.which("busybox") or (
        "/bin/busybox" if os.access("/bin/busybox", os.X_OK) else None)
    try:
        distinct_host = HOST_ROOT.resolve() != Path("/").resolve()
    except OSError:
        distinct_host = False
    if distinct_host and busybox and os.access(HOST_ROOT / relative, os.X_OK):
        return [busybox, "chroot", str(HOST_ROOT), absolute_path, *args]
    if os.access(absolute_path, os.X_OK):
        return [absolute_path, *args]
    found = shutil.which(Path(absolute_path).name)
    return [found, *args] if found else None


MAX_BINARY_CHUNK = 1_048_576  # 1 MiB raw per chunk (~1.33 MiB base64)
# _SENSITIVE_DIRS is defined with _is_sensitive_path above: one list for
# commit_and_push exclusion and binary-transfer refusal alike.


def tool_host_exec(args):
    command = str(args.get("command", "")).strip()
    if not command:
        raise ValueError("command is required")
    timeout = min(max(int(args.get("timeout_seconds", 120)), 1), 600)
    cwd = str(args.get("cwd", "")).strip()
    if cwd:
        if not cwd.startswith("/"):
            raise ValueError("cwd must be an absolute host path")
        command = f"cd {shlex.quote(cwd)} && {command}"
    if not HOST_ROOT.is_dir():
        raise RuntimeError(
            f"host_exec unavailable: host root {HOST_ROOT} not found "
            "(agent not running under the host /proc?)")
    if not os.access(HOST_ROOT / "bin/sh", os.X_OK):
        raise RuntimeError(
            f"host_exec unavailable: no executable /bin/sh in host "
            f"root {HOST_ROOT}")
    busybox = shutil.which("busybox") or (
        "/bin/busybox" if os.access("/bin/busybox", os.X_OK) else None)
    if not busybox:
        raise RuntimeError(
            "host_exec unavailable: busybox not installed in the "
            "graphical runtime (checked PATH and /bin/busybox)")
    env = {"PATH": "/bin:/usr/bin:/sbin:/usr/sbin", "HOME": "/root",
           "TERM": "dumb"}
    result = _run([busybox, "chroot", str(HOST_ROOT),
                   "/bin/sh", "-c", command], timeout=timeout, env=env)
    result["host_root"] = str(HOST_ROOT)
    return result


def _refuse_sensitive(path, broad=True):
    """Refuse secret-bearing paths for binary transfer, symlink-safe.

    Same rules as commit_and_push (_is_sensitive_path) plus credential
    directories and the provisioned key/token files by exact location.
    Checked on the path as given and resolved, so a symlink to a secret
    is refused too. The error names the path only, never file content.
    """
    for candidate in (Path(path), Path(path).resolve()):
        parts = [p.lower() for p in candidate.parts]
        if _is_sensitive_path(str(candidate), broad=broad) or \
                any(part in _SENSITIVE_DIRS for part in parts) or \
                candidate in (KEY_FILE, MCP_DIR / "github-token"):
            raise ValueError(f"refusing sensitive path: {path}")


def tool_read_binary_chunk(args):
    path = Path(str(args["path"]))
    _refuse_sensitive(path)
    offset = int(args.get("offset", 0))
    if offset < 0:
        raise ValueError("offset must be >= 0")
    limit = int(args.get("limit", MAX_BINARY_CHUNK))
    limit = MAX_BINARY_CHUNK if limit <= 0 else min(limit, MAX_BINARY_CHUNK)
    size = path.stat().st_size
    with path.open("rb") as fh:
        fh.seek(offset)
        data = fh.read(limit)
    return {"path": str(path), "offset": offset,
            "next_offset": offset + len(data), "size": size,
            "eof": offset + len(data) >= size, "bytes": len(data),
            "sha256": hashlib.sha256(data).hexdigest(),
            "data_base64": base64.b64encode(data).decode()}


def tool_write_binary_chunk(args):
    path = Path(str(args["path"]))
    _refuse_sensitive(path)
    offset = int(args.get("offset", 0))
    if offset < 0:
        raise ValueError("offset must be >= 0")
    try:
        data = base64.b64decode(str(args["data_base64"]), validate=True)
    except ValueError:
        raise ValueError("data_base64 is not valid base64") from None
    if len(data) > MAX_BINARY_CHUNK:
        raise ValueError(
            f"chunk too large: {len(data)} bytes "
            f"(max {MAX_BINARY_CHUNK} per chunk)")
    digest = hashlib.sha256(data).hexdigest()
    expected = str(args.get("sha256", "")).strip().lower()
    if expected and expected != digest:
        # Nothing written; the error carries hashes only, never data.
        raise ValueError(
            f"sha256 mismatch: expected {expected}, chunk is {digest}; "
            "nothing written")
    path.parent.mkdir(parents=True, exist_ok=True)
    mode = "r+b" if path.exists() else "w+b"
    with path.open(mode) as fh:
        if args.get("truncate"):
            fh.truncate(offset)
        fh.seek(offset)
        fh.write(data)
        fh.flush()
        os.fsync(fh.fileno())
    return {"path": str(path), "offset": offset,
            "next_offset": offset + len(data), "bytes_written": len(data),
            "size": path.stat().st_size, "sha256": digest}


def _session_env():
    """Discover WAYLAND_DISPLAY/XDG_RUNTIME_DIR of the graphical session."""
    env = {}
    for key in ("WAYLAND_DISPLAY", "XDG_RUNTIME_DIR"):
        if os.environ.get(key):
            env[key] = os.environ[key]
    if "WAYLAND_DISPLAY" in env and "XDG_RUNTIME_DIR" in env:
        return env
    # The cage compositor owns the session env; read it from /proc.
    try:
        pids = [d for d in Path("/proc").iterdir() if d.name.isdigit()]
    except OSError:
        pids = []
    for proc_dir in pids:
        try:
            cmdline = (proc_dir / "cmdline").read_bytes()
            if b"cage" not in cmdline and b"ordax-surface" not in cmdline:
                continue
            raw = (proc_dir / "environ").read_bytes()
        except OSError:
            continue
        for item in raw.split(b"\0"):
            if b"=" not in item:
                continue
            key, _, value = item.partition(b"=")
            key = key.decode("utf-8", "replace")
            if key in ("WAYLAND_DISPLAY", "XDG_RUNTIME_DIR") and key not in env:
                env[key] = value.decode("utf-8", "replace")
        if "WAYLAND_DISPLAY" in env and "XDG_RUNTIME_DIR" in env:
            return env
    # Socket scan: session dir first, then /run/user/*.
    candidates = [Path(os.environ.get("ORDAX_SESSION_DIR", "/run/ordax-surface"))]
    try:
        candidates += sorted(Path("/run/user").iterdir())
    except OSError:
        pass
    for runtime_dir in candidates:
        try:
            sockets = sorted(runtime_dir.glob("wayland-*"))
        except OSError:
            continue
        sockets = [s for s in sockets if not s.name.endswith(".lock")]
        if sockets:
            env.setdefault("XDG_RUNTIME_DIR", str(runtime_dir))
            env.setdefault("WAYLAND_DISPLAY", sockets[0].name)
            break
    return env


def tool_screenshot(_args):
    grim = shutil.which("grim") or ("/usr/bin/grim"
                                     if os.access("/usr/bin/grim", os.X_OK) else None)
    if not grim:
        raise RuntimeError(
            "screenshot unavailable: grim not installed in the graphical "
            "runtime (checked PATH and /usr/bin/grim)")
    env = {**os.environ, **_session_env()}
    if "WAYLAND_DISPLAY" not in env:
        raise RuntimeError(
            "screenshot unavailable: no Wayland session found "
            "(no WAYLAND_DISPLAY in cage env, no wayland-* socket in "
            "/run/ordax-surface or /run/user/*)")
    done = subprocess.run([grim, "-"], capture_output=True, timeout=15, env=env)
    if done.returncode == 0 and done.stdout:
        return {"png_base64": base64.b64encode(done.stdout).decode(),
                "bytes": len(done.stdout),
                "wayland_display": env["WAYLAND_DISPLAY"],
                "xdg_runtime_dir": env.get("XDG_RUNTIME_DIR")}
    raise RuntimeError(
        f"screenshot failed: grim exit {done.returncode}: "
        f"{done.stderr.decode('utf-8', 'replace')[:500]}")


def _input_tool(name):
    return shutil.which(name) or (f"/usr/bin/{name}"
                                  if os.access(f"/usr/bin/{name}", os.X_OK) else None)


def _input_env(tool):
    env = {**os.environ, **_session_env()}
    if "WAYLAND_DISPLAY" not in env:
        raise RuntimeError(
            f"{tool} unavailable: no Wayland session found "
            "(no WAYLAND_DISPLAY in cage env, no wayland-* socket in "
            "/run/ordax-surface or /run/user/*)")
    return env


def _run_input(tool, argv, env):
    done = subprocess.run(argv, capture_output=True, timeout=15, env=env)
    if done.returncode != 0:
        raise RuntimeError(
            f"{tool} failed: {argv[0]} exit {done.returncode}: "
            f"{done.stderr.decode('utf-8', 'replace')[:500]}")


def tool_click(args):
    """Click at absolute x,y via wlrctl virtual pointer.

    wlrctl move is relative; a huge negative move clamps the cursor to
    the top-left corner, then a positive move lands on x,y.
    """
    wlrctl = _input_tool("wlrctl")
    if not wlrctl:
        raise RuntimeError(
            "click unavailable: wlrctl not installed in the graphical "
            "runtime (checked PATH and /usr/bin/wlrctl)")
    x, y = int(args["x"]), int(args["y"])
    if x < 0 or y < 0:
        raise ValueError("click x/y must be >= 0")
    button = str(args.get("button", "left")).lower()
    if button not in ("left", "right", "middle"):
        raise ValueError(f"click button must be left/right/middle, got {button!r}")
    env = _input_env("click")
    _run_input("click", [wlrctl, "pointer", "move", "-100000", "-100000"], env)
    _run_input("click", [wlrctl, "pointer", "move", str(x), str(y)], env)
    _run_input("click", [wlrctl, "pointer", "click", button], env)
    return {"clicked": {"x": x, "y": y, "button": button},
            "wayland_display": env["WAYLAND_DISPLAY"]}


_KEY_NAMES = {
    "enter": "Return", "return": "Return", "esc": "Escape",
    "escape": "Escape", "tab": "Tab", "space": "space",
    "backspace": "BackSpace", "delete": "Delete", "del": "Delete",
    "up": "Up", "down": "Down", "left": "Left", "right": "Right",
    "home": "Home", "end": "End", "pageup": "Prior", "pagedown": "Next",
    "ctrl": "Control_L", "control": "Control_L", "alt": "Alt_L",
    "shift": "Shift_L", "super": "Super_L", "win": "Super_L",
}


def tool_key(args):
    """Press one named key (xkb name or friendly alias) via wtype."""
    wtype = _input_tool("wtype")
    if not wtype:
        raise RuntimeError(
            "key unavailable: wtype not installed in the graphical "
            "runtime (checked PATH and /usr/bin/wtype)")
    name = str(args["key"]).strip()
    if not name or any(c.isspace() for c in name):
        raise ValueError(f"key must be one key name, got {name!r}")
    xkb = _KEY_NAMES.get(name.lower(), name)
    env = _input_env("key")
    _run_input("key", [wtype, "-k", xkb], env)
    return {"key": xkb, "wayland_display": env["WAYLAND_DISPLAY"]}


def tool_type_text(args):
    """Type text into the focused client (wtype, else wlrctl keyboard)."""
    # Validate before any session/tool lookup: empty text is a caller
    # error, not "typed 0 chars", and a non-string must never be
    # coerced (None would literally type "None"). Whitespace-only
    # text is real input and is typed as given, never stripped.
    text = args.get("text")
    if not isinstance(text, str) or not text:
        raise ValueError("text is required: a non-empty string to type")
    env = _input_env("type_text")
    wtype = _input_tool("wtype")
    if wtype:
        _run_input("type_text", [wtype, "--", text], env)
        via = "wtype"
    else:
        wlrctl = _input_tool("wlrctl")
        if not wlrctl:
            raise RuntimeError(
                "type_text unavailable: neither wtype nor wlrctl "
                "installed in the graphical runtime")
        _run_input("type_text", [wlrctl, "keyboard", "type", text], env)
        via = "wlrctl"
    return {"typed_chars": len(text), "via": via,
            "wayland_display": env["WAYLAND_DISPLAY"]}


def _surface_pids():
    pids = []
    try:
        proc_dirs = [d for d in Path("/proc").iterdir() if d.name.isdigit()]
    except OSError:
        return pids
    for proc_dir in proc_dirs:
        pid = int(proc_dir.name)
        if pid == os.getpid():
            continue
        try:
            parts = [x.decode("utf-8", "replace")
                     for x in (proc_dir / "cmdline").read_bytes().split(b"\0") if x]
        except OSError:
            continue
        if any(part.endswith("ordax-surface") for part in parts) and \
                not any("mcp-agent" in part or part.endswith("agent.py")
                        for part in parts):
            pids.append(pid)
    return sorted(pids)


def tool_restart_surface(args):
    """Kill the Surface; the supervisor relaunches it. Agent survives
    (own session, pid file recognized by ensure_mcp_agent)."""
    old = _surface_pids()
    if not old:
        raise RuntimeError("restart_surface: no ordax-surface process found")
    for pid in old:
        try:
            os.kill(pid, signal.SIGTERM)
        except OSError:
            pass
    deadline = time.time() + 5
    while time.time() < deadline and any(pid in _surface_pids() for pid in old):
        time.sleep(0.2)
    gone = [pid for pid in old if pid not in _surface_pids()]
    wait_seconds = min(max(int(args.get("wait_seconds", 15)), 0), 120)
    new = []
    deadline = time.time() + wait_seconds
    while time.time() < deadline:
        new = [pid for pid in _surface_pids() if pid not in old]
        if new:
            break
        time.sleep(0.5)
    return {"killed": old, "confirmed_gone": gone, "new_pids": new,
            "relaunched": bool(new)}


UPDATE_RUN_DIR = Path(os.environ.get("ORDAX_UPDATE_RUN_DIR", "/run/ordax-update"))


def tool_update_now(args):
    action = str(args.get("action", "check-main"))
    if action not in ("check-main", "check-release"):
        raise ValueError("action must be check-main or check-release")
    UPDATE_RUN_DIR.mkdir(parents=True, exist_ok=True)
    request = UPDATE_RUN_DIR / "manual-check-request"
    tmp = UPDATE_RUN_DIR / f".manual-check-request.{os.getpid()}"
    tmp.write_text(action + "\n", encoding="utf-8")
    os.replace(tmp, request)
    status = {"requested": action, "request_file": str(request),
              "pending": request.exists()}
    for name, key in (("healthy-sha", "healthy_sha"),
                      ("surface-health-state", "surface_health")):
        try:
            status[key] = (UPDATE_RUN_DIR / name).read_text(
                encoding="utf-8", errors="replace").strip()[:200]
        except OSError:
            status[key] = None
    return status


def tool_network_status(_args):
    ip = primary_ipv4()
    result = {"hostname": platform.node() or "ordax",
              "mdns_name": MDNS_NAME, "lan_port": LAN_PORT,
              "primary_ip": ip,
              "lan_url": f"http://{MDNS_NAME}:{LAN_PORT}/mcp",
              "lan_ip_url": f"http://{ip}:{LAN_PORT}/mcp" if ip else None,
              "addresses": None, "routes": None, "wifi": None}
    for key, args in (("addresses", ["-j", "addr", "show"]),
                      ("routes", ["-j", "route", "show"])):
        argv = _host_tool_argv("/sbin/ip", args)
        if not argv:
            break
        out = _run(argv, timeout=10)
        if out["exit_code"] == 0:
            try:
                result[key] = json.loads(out["output"])
                continue
            except ValueError:
                pass
        plain_argv = _host_tool_argv("/sbin/ip", args[-2:])
        plain = _run(plain_argv, timeout=10) if plain_argv else out
        result[key] = plain["output"][-4000:]
    ctrl = Path("/run/ordax-wpa-supplicant")
    if ctrl.is_dir():
        wifi = {}
        for sock in sorted(ctrl.iterdir()):
            argv = _host_tool_argv(
                "/usr/sbin/wpa_cli",
                ["-p", str(ctrl), "-i", sock.name, "status"])
            if not argv:
                break
            out = _run(argv, timeout=5)
            fields = {}
            for line in out["output"].splitlines():
                key, sep, value = line.partition("=")
                if sep and key in ("ssid", "wpa_state", "ip_address",
                                   "bssid", "freq", "mode"):
                    fields[key] = value  # never psk/passphrase fields
            if fields:
                wifi[sock.name] = fields
        result["wifi"] = wifi or None
    return result


# --- mDNS: ordax.local without avahi (no such package in the rootfs) ---
def primary_ipv4():
    """Current LAN IPv4, or None. No packet is sent (UDP connect only
    picks the route/source address); updates naturally on DHCP change."""
    sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    try:
        sock.connect(("8.8.8.8", 80))
        ip = sock.getsockname()[0]
        return ip if ip and not ip.startswith("127.") else None
    except OSError:
        return None
    finally:
        sock.close()


def _dns_name(name):
    out = b""
    for label in name.rstrip(".").split("."):
        raw = label.encode("utf-8")
        out += bytes([len(raw)]) + raw
    return out + b"\x00"


def _dns_read_name(packet, offset):
    labels, jumped, end = [], False, offset
    for _ in range(64):
        if offset >= len(packet):
            return None, offset
        length = packet[offset]
        if length == 0:
            return ".".join(labels), (end if jumped else offset + 1)
        if length & 0xC0 == 0xC0:
            if offset + 1 >= len(packet):
                return None, offset
            if not jumped:
                end = offset + 2
            offset = ((length & 0x3F) << 8) | packet[offset + 1]
            jumped = True
            continue
        offset += 1
        labels.append(packet[offset:offset + length].decode("utf-8", "replace"))
        offset += length
    return None, offset


def _dns_record(name, rtype, rdata, ttl=120):
    # class IN with cache-flush bit, per RFC 6762 for unique records
    return (_dns_name(name) + struct.pack(">HHI", rtype, 0x8001, ttl)
            + struct.pack(">H", len(rdata)) + rdata)


def _mdns_answers(ip):
    answers = []
    if ip:
        answers.append((MDNS_NAME, 1, _dns_record(
            MDNS_NAME, 1, socket.inet_aton(ip))))
    srv = struct.pack(">HHH", 0, 0, LAN_PORT) + _dns_name(MDNS_NAME)
    answers.append((MDNS_SERVICE, 33, _dns_record(MDNS_SERVICE, 33, srv)))
    txt = b"\x09path=/mcp"
    answers.append((MDNS_SERVICE, 16, _dns_record(MDNS_SERVICE, 16, txt)))
    ptr = _dns_name(MDNS_SERVICE)
    answers.append((MDNS_SERVICE, 12, _dns_record(
        "_services._dns-sd._udp.local", 12, ptr)))
    return answers


def _mdns_packet(query_id, records):
    header = struct.pack(">HHHHHH", query_id, 0x8400, 0, len(records), 0, 0)
    return header + b"".join(records)


def mdns_response_for(packet, ip):
    """Pure: mDNS query bytes -> response bytes or None (not for us)."""
    if len(packet) < 12:
        return None
    query_id, flags, qdcount = struct.unpack(">HHH", packet[:6])
    if flags & 0x8000 or qdcount == 0:  # a response, not a query
        return None
    offset, wanted = 12, []
    for _ in range(qdcount):
        name, offset = _dns_read_name(packet, offset)
        if name is None or offset + 4 > len(packet):
            return None
        qtype, _qclass = struct.unpack(">HH", packet[offset:offset + 4])
        offset += 4
        wanted.append((name.lower(), qtype))
    records = []
    for owner, rtype, record in _mdns_answers(ip):
        for name, qtype in wanted:
            if qtype in (255, rtype) and (
                    name == owner
                    or (rtype == 12
                        and name == "_services._dns-sd._udp.local")):
                records.append(record)
                break
    return _mdns_packet(query_id, records) if records else None


def start_mdns_responder():
    """Announce ordax.local -> current IP; fail-soft like the LAN server.

    No avahi in the rootfs/runtime, so this minimal responder (A/SRV/TXT/
    PTR only) lives in the agent. Re-announces when the IP changes.
    """
    try:
        sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        try:
            sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEPORT, 1)
        except (AttributeError, OSError):
            pass
        sock.bind(("", MDNS_PORT))
        membership = struct.pack("4s4s", socket.inet_aton(MDNS_ADDR),
                                 socket.inet_aton("0.0.0.0"))
        sock.setsockopt(socket.IPPROTO_IP, socket.IP_ADD_MEMBERSHIP,
                        membership)
        sock.settimeout(15)
    except OSError as exc:
        print(f"ordax-mcp-agent: mdns not started: {exc}; "
              f"use the IP shown on the network screen", flush=True)
        return None

    def announce(ip):
        records = [record for _o, _t, record in _mdns_answers(ip)]
        try:
            sock.sendto(_mdns_packet(0, records), (MDNS_ADDR, MDNS_PORT))
        except OSError:
            pass

    def serve():
        last_ip, last_announce = None, 0.0
        while True:
            ip = primary_ipv4()
            now = time.time()
            if ip and (ip != last_ip or now - last_announce > 60):
                announce(ip)
                last_ip, last_announce = ip, now
            try:
                packet, addr = sock.recvfrom(4096)
            except socket.timeout:
                continue
            except OSError:
                return
            response = mdns_response_for(packet, primary_ipv4())
            if response:
                try:
                    sock.sendto(response, (MDNS_ADDR, MDNS_PORT))
                except OSError:
                    pass

    thread = threading.Thread(target=serve, name="ordax-mdns", daemon=True)
    thread.start()
    print(f"ordax-mcp-agent: mdns announcing {MDNS_NAME} "
          f"(port {LAN_PORT})", flush=True)
    return sock



LOG_FILES = {
    "update": UPDATE_RUN_DIR / "update.log",
    "mcp_launcher": MCP_DIR / "launcher.log",
    "network_broker": Path("/run/ordax-surface/network-broker.log"),
    "host": Path("/run/ordax-surface/host.log"),
    "http": Path("/run/ordax-surface/http.log"),
    "time_sync": Path("/run/ordax-surface/time-sync.log"),
}


# --- secret redaction for anything diagnostic that may be shared ---
# Logs are written by many components; a Wi-Fi PSK, bearer token or the
# provisioned MCP key must never ride along in `logs`/`crash_bundle`
# output. Redact by key name, by Authorization/Bearer shape, by URL
# userinfo, and by exact known secret value (the seeded key and the
# optional GitHub token, read only to scrub them out, never returned).
_SECRET_KV = re.compile(
    r"(?i)\"?\b([a-z0-9_-]*(?:psk|passphrase|password|passwd|secret|token|"
    r"api[_-]?key|access[_-]?key|private[_-]?key|authorization|cookie|pin)"
    r"[a-z0-9_-]*)\"?(\s*[:=]\s*|\s+)(\"[^\"]*\"|'[^']*'|[^\s,;}]+)")
_TOKEN_FORMAT = re.compile(
    r"\b(?:ghp_[A-Za-z0-9]{20,}|github_pat_[A-Za-z0-9_]{20,}|"
    r"sk-[A-Za-z0-9_-]{20,}|xox[baprs]-[A-Za-z0-9-]{10,})\b")
_BEARER = re.compile(r"(?i)\bBearer\s+\S+")
_URL_USERINFO = re.compile(r"([a-z][a-z0-9+.-]*://)[^/@\s:]+:[^/@\s]+@")


def _known_secret_values():
    values = []
    for path in (KEY_FILE, MCP_DIR / "github-token"):
        try:
            value = path.read_text(encoding="utf-8").strip()
        except OSError:
            continue
        if len(value) >= 8:
            values.append(value)
    return values


def redact_secrets(text):
    if not text:
        return text
    for value in _known_secret_values():
        text = text.replace(value, "[redacted]")
    text = _TOKEN_FORMAT.sub("[redacted]", text)
    text = _BEARER.sub("Bearer [redacted]", text)
    text = _URL_USERINFO.sub(r"\1[redacted]@", text)
    return _SECRET_KV.sub(lambda m: f"{m.group(1)}{m.group(2)}[redacted]",
                           text)


def _log_tail(path, lines, max_bytes=262_144):
    data = path.read_bytes()[-max_bytes:]
    text = data.decode("utf-8", "replace")
    return redact_secrets("\n".join(text.splitlines()[-lines:]))


def tool_logs(args):
    lines = min(max(int(args.get("lines", 100)), 1), 2000)
    name = args.get("name")
    names = [str(name)] if name else list(LOG_FILES)
    out = {}
    for log_name in names:
        path = LOG_FILES.get(log_name)
        if path is None:
            raise ValueError(f"unknown log: {log_name} "
                             f"(known: {', '.join(LOG_FILES)})")
        try:
            out[log_name] = {"path": str(path),
                             "tail": _log_tail(path, lines)}
        except OSError as exc:
            out[log_name] = {"path": str(path), "tail": None,
                             "error": str(exc)}
    return out


# One-click crash/log bundle: everything needed to diagnose a sick
# stick in a single MCP call, as bounded JSON (no tar/zip: the relay
# already carries JSON text, and the owner can save it as-is). Hard
# caps keep it relay-safe; every text field passes redact_secrets, and
# state files are an allowlist read by name, never a directory dump.
CRASH_BUNDLE_MAX_BYTES = 262_144  # serialized JSON ceiling
CRASH_BUNDLE_LOG_BYTES = 32_768   # per-log read ceiling before lines
_STATE_FILES = (("healthy-sha", "healthy_sha"),
                ("surface-health-state", "surface_health"))


def _boot_timing(now):
    """Uptime/boot epoch from /proc; honest Nones when unavailable."""
    timing = {"generated_at_epoch": round(now, 3),
              "uptime_seconds": None, "boot_epoch": None}
    try:
        timing["uptime_seconds"] = float(
            Path("/proc/uptime").read_text().split()[0])
    except (OSError, ValueError, IndexError):
        pass
    try:
        for line in Path("/proc/stat").read_text().splitlines():
            if line.startswith("btime "):
                timing["boot_epoch"] = int(line.split()[1])
                break
    except (OSError, ValueError, IndexError):
        pass
    if timing["boot_epoch"] is None and timing["uptime_seconds"] is not None:
        timing["boot_epoch"] = round(now - timing["uptime_seconds"], 3)
    return timing


def _small_state():
    state = {}
    for filename, key in _STATE_FILES:
        try:
            value = (UPDATE_RUN_DIR / filename).read_text(
                encoding="utf-8", errors="replace").strip()[:200]
            state[key] = redact_secrets(value) or None
        except OSError:
            state[key] = None
    # Heartbeat: allowlist sourceSha/observedEpoch only. bootId stays
    # on the stick; it correlates boots but is not needed to diagnose.
    heartbeat = None
    try:
        raw = json.loads((UPDATE_RUN_DIR / "surface-heartbeat.json")
                         .read_text(encoding="utf-8")[:4096])
        if isinstance(raw, dict):
            heartbeat = {k: raw[k] for k in
                         ("sourceSha", "observedEpoch") if k in raw}
    except (OSError, ValueError):
        pass
    state["surface_heartbeat"] = heartbeat
    state["surface_pids"] = _surface_pids()
    try:
        load = Path("/proc/loadavg").read_text().split()[:3]
        state["loadavg"] = [float(v) for v in load]
    except (OSError, ValueError):
        state["loadavg"] = None
    memory = {}
    try:
        for line in Path("/proc/meminfo").read_text().splitlines():
            name, _, rest = line.partition(":")
            if name in ("MemTotal", "MemAvailable", "SwapTotal",
                        "SwapFree"):
                memory[name] = int(rest.split()[0]) * 1024
    except (OSError, ValueError, IndexError):
        memory = {}
    state["memory_bytes"] = memory or None
    try:
        usage = shutil.disk_usage("/")
        state["root_disk_bytes"] = {"total": usage.total,
                                    "used": usage.used,
                                    "free": usage.free}
    except OSError:
        state["root_disk_bytes"] = None
    return state


def tool_crash_bundle(args):
    lines = min(max(int(args.get("lines", 200)), 1), 500)
    now = time.time()
    timing = _boot_timing(now)
    boot_epoch = timing["boot_epoch"]
    logs = {}
    paths = dict(LOG_FILES)
    paths["guardian"] = UPDATE_RUN_DIR / "guardian.log"
    for log_name, path in paths.items():
        entry = {"path": str(path), "tail": None}
        try:
            stat = path.stat()
            entry["size_bytes"] = stat.st_size
            entry["modified_age_seconds"] = round(now - stat.st_mtime, 3)
            if boot_epoch is not None:
                entry["modified_seconds_after_boot"] = round(
                    stat.st_mtime - boot_epoch, 3)
            entry["tail"] = _log_tail(path, lines,
                                      CRASH_BUNDLE_LOG_BYTES)
        except OSError as exc:
            entry["error"] = str(exc)
        logs[log_name] = entry
    bundle = {
        "schema": "ordax.crash-bundle/1",
        "boot_timing": timing,
        "system": tool_system_info({}),
        "state": _small_state(),
        "logs": logs,
        "redacted": True,
        "truncated": False,
        "bundle_bytes": 0,
    }
    # Enforce the serialized ceiling by shedding oldest log lines
    # (largest tail first) rather than failing the one-click call.
    while len(json.dumps(bundle).encode("utf-8")) > CRASH_BUNDLE_MAX_BYTES:
        tails = [(len(e["tail"] or ""), name)
                 for name, e in bundle["logs"].items() if e["tail"]]
        if not tails:
            break
        _, name = max(tails)
        kept = bundle["logs"][name]["tail"].splitlines()
        bundle["logs"][name]["tail"] = "\n".join(kept[len(kept) // 2:])
        bundle["truncated"] = True
    bundle["bundle_bytes"] = len(json.dumps(bundle).encode("utf-8"))
    return bundle


TOOLS = {
    "system_info": tool_system_info,
    "terminal_exec": tool_terminal_exec,
    "list_directory": tool_list_directory,
    "read_text_file": tool_read_text_file,
    "write_text_file": tool_write_text_file,
    "process_list": tool_process_list,
    "git_status": tool_git_status,
    "commit_and_push": tool_commit_and_push,
    "screenshot": tool_screenshot,
    "process_start": tool_process_start,
    "process_log": tool_process_log,
    "process_kill": tool_process_kill,
    "restart_surface": tool_restart_surface,
    "update_now": tool_update_now,
    "network_status": tool_network_status,
    "logs": tool_logs,
    "click": tool_click,
    "key": tool_key,
    "type_text": tool_type_text,
    "host_exec": tool_host_exec,
    "read_binary_chunk": tool_read_binary_chunk,
    "write_binary_chunk": tool_write_binary_chunk,
    "crash_bundle": tool_crash_bundle,
}


# MCP tool declarations, mirroring tools/mcp-relay/worker.mjs so a client
# sees the identical tools/list over the relay or directly on the LAN.
TOOL_DEFS = [
    {"name": name, "description": description,
     "inputSchema": {"type": "object", "properties": props,
                     "required": required}}
    for name, description, props, required in [
        ("system_info",
         "Stick system info: hostname, kernel, checkout HEAD, uptime",
         {}, []),
        ("terminal_exec", "Run a shell command on the stick (sh -c)",
         {"command": {"type": "string"},
          "timeout_seconds": {"type": "number"}}, ["command"]),
        ("list_directory", "List a directory on the stick",
         {"path": {"type": "string"}}, []),
        ("read_text_file", "Read a text file (offset/limit in bytes)",
         {"path": {"type": "string"}, "offset": {"type": "number"},
          "limit": {"type": "number"}}, ["path"]),
        ("write_text_file", "Write or append a text file on the stick",
         {"path": {"type": "string"}, "content": {"type": "string"},
          "append": {"type": "boolean"}}, ["path", "content"]),
        ("process_list", "List processes on the stick", {}, []),
        ("git_status", "git status of the OrdaX checkout on the stick",
         {}, []),
        ("commit_and_push",
         "Commit edited files on the stick and push to main (never forced)",
         {"message": {"type": "string"},
          "paths": {"type": "array", "items": {"type": "string"}},
          "timeout_seconds": {"type": "number"}}, ["message"]),
        ("screenshot", "Screenshot PNG base64 via grim in the Wayland session",
         {}, []),
        ("process_start", "Start a background shell command, returns id",
         {"command": {"type": "string"}, "cwd": {"type": "string"}},
         ["command"]),
        ("process_log", "Read background process log from offset",
         {"id": {"type": "string"}, "offset": {"type": "number"},
          "limit": {"type": "number"}}, ["id"]),
        ("process_kill", "Kill a background process (TERM or KILL)",
         {"id": {"type": "string"}, "signal": {"type": "string"}}, ["id"]),
        ("restart_surface", "Restart the Surface (supervisor relaunches it)",
         {"wait_seconds": {"type": "number"}}, []),
        ("update_now", "Ask the supervisor to check for updates now",
         {"action": {"type": "string"}}, []),
        ("network_status", "IP addresses, routes and Wi-Fi state (no secrets)",
         {}, []),
        ("logs", "Tail known logs: update, mcp_launcher, network_broker, host",
         {"name": {"type": "string"}, "lines": {"type": "number"}}, []),
        ("click", "Click at absolute x,y in the Wayland session (wlrctl)",
         {"x": {"type": "number"}, "y": {"type": "number"},
          "button": {"type": "string"}}, ["x", "y"]),
        ("key", "Press one named key in the Wayland session (wtype)",
         {"key": {"type": "string"}}, ["key"]),
        ("type_text", "Type text into the focused Wayland client",
         {"text": {"type": "string"}}, ["text"]),
        ("host_exec",
         "Run a shell command on the host rootfs via chroot /proc/1/root",
         {"command": {"type": "string"},
          "timeout_seconds": {"type": "number"},
          "cwd": {"type": "string"}}, ["command"]),
        ("read_binary_chunk",
         "Read a binary file chunk as base64 with sha256 (max 1 MiB)",
         {"path": {"type": "string"}, "offset": {"type": "number"},
          "limit": {"type": "number"}}, ["path"]),
        ("write_binary_chunk",
         "Write a base64 binary chunk at offset, sha256 verified",
         {"path": {"type": "string"},
          "data_base64": {"type": "string"},
          "offset": {"type": "number"}, "sha256": {"type": "string"},
          "truncate": {"type": "boolean"}}, ["path", "data_base64"]),
        ("crash_bundle",
         "One-click crash bundle: redacted logs, state and boot timing (bounded JSON)",
         {"lines": {"type": "number"}}, []),
    ]
]


def execute(task: dict) -> dict:
    name = task.get("tool", "")
    fn = TOOLS.get(name)
    if fn is None:
        return {"ok": False, "error": f"unknown tool: {name}"}
    try:
        return {"ok": True, "result": fn(task.get("arguments") or {})}
    except Exception as exc:  # tool errors go back, agent stays alive
        return {"ok": False, "error": f"{type(exc).__name__}: {exc}"}


def handle_mcp_rpc(rpc) -> tuple:
    """One MCP JSON-RPC request -> (http_status, payload_or_None).

    Same wire behavior as the relay Worker (tools/mcp-relay/worker.mjs),
    except tools/call executes locally instead of queueing for the agent.
    """
    if not isinstance(rpc, dict) or rpc.get("jsonrpc") != "2.0":
        return 400, {"error": "bad jsonrpc"}
    rpc_id = rpc.get("id")

    def reply(result):
        return 200, {"jsonrpc": "2.0", "id": rpc_id, "result": result}

    method = rpc.get("method")
    if method == "initialize":
        params = rpc.get("params") or {}
        return reply({
            "protocolVersion": params.get("protocolVersion") or "2025-03-26",
            "capabilities": {"tools": {}},
            "serverInfo": {"name": "ordax-stick-mcp", "version": "1.0.0"},
        })
    if method == "notifications/initialized":
        return 202, None
    if method == "ping":
        return reply({})
    if method == "tools/list":
        return reply({"tools": TOOL_DEFS})
    if method == "tools/call":
        params = rpc.get("params") or {}
        name = params.get("name")
        if name not in TOOLS:
            return reply({"content": [{"type": "text",
                                        "text": f"unknown tool: {name}"}],
                          "isError": True})
        outcome = execute({"tool": name,
                           "arguments": params.get("arguments") or {}})
        if outcome["ok"]:
            result = outcome["result"]
            text = result if isinstance(result, str) else json.dumps(
                result, indent=2)
        else:
            text = f"error: {outcome['error']}"
        return reply({"content": [{"type": "text", "text": text}],
                      "isError": not outcome["ok"]})
    return 200, {"jsonrpc": "2.0", "id": rpc_id,
                 "error": {"code": -32601,
                           "message": f"method not found: {method}"}}


class _LanHandler(BaseHTTPRequestHandler):
    # Per-recv/send socket timeout: a stalled client cannot hold a thread,
    # while a long terminal_exec is unaffected (no socket op while it runs).
    timeout = LAN_SOCKET_TIMEOUT
    server_version = "ordax-stick-mcp/1"

    def log_message(self, *_args):  # one own line per request, never headers
        pass

    def _send(self, status, payload=None):
        body = b"" if payload is None else json.dumps(payload).encode()
        try:
            self.send_response(status)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(body)))
            if status == 401:
                self.send_header("WWW-Authenticate", "Bearer")
            self.end_headers()
            if body:
                self.wfile.write(body)
        except OSError:
            pass
        print(f"ordax-mcp-agent: lan {self.client_address[0]} "
              f"{self.command} {self.path} -> {status}", flush=True)

    def _authorized(self) -> bool:
        header = self.headers.get("Authorization", "")
        scheme, _, presented = header.partition(" ")
        if scheme.lower() != "bearer" or not presented.strip():
            return False
        return hmac.compare_digest(presented.strip(), self.server.mcp_key)

    def do_POST(self):
        if not self._authorized():
            return self._send(401, {"error": "unauthorized"})
        if self.path != "/mcp":
            return self._send(404, {"error": "not found"})
        if not self.server.request_slots.acquire(blocking=False):
            return self._send(503, {"error": "busy"})
        try:
            try:
                length = int(self.headers.get("Content-Length", ""))
            except ValueError:
                return self._send(411, {"error": "content-length required"})
            if length < 0 or length > LAN_MAX_REQUEST:
                return self._send(413, {"error": "request too large"})
            try:
                raw = self.rfile.read(length)
            except OSError:
                return  # client went away mid-body; nothing to answer
            try:
                rpc = json.loads(raw) if raw else None
            except ValueError:
                rpc = None
            status, payload = handle_mcp_rpc(rpc)
            self._send(status, payload)
        finally:
            self.server.request_slots.release()

    def _method_not_allowed(self):
        if not self._authorized():
            return self._send(401, {"error": "unauthorized"})
        self._send(405, {"error": "method not allowed"})

    do_GET = _method_not_allowed
    do_PUT = _method_not_allowed
    do_DELETE = _method_not_allowed


def make_lan_server(key: str, host: str = "0.0.0.0",
                    port: int = LAN_PORT) -> ThreadingHTTPServer:
    server = ThreadingHTTPServer((host, port), _LanHandler)
    server.daemon_threads = True
    server.mcp_key = key
    server.request_slots = threading.BoundedSemaphore(LAN_MAX_CONCURRENT)
    return server


def start_lan_server(key: str, host: str = "0.0.0.0",
                     port: int = LAN_PORT):
    """Start the LAN MCP server in a daemon thread, fail-soft.

    A busy port or any bind error must never take down the agent or the
    relay long-poll: log it and return None.
    """
    try:
        server = make_lan_server(key, host, port)
    except OSError as exc:
        print(f"ordax-mcp-agent: lan server not started "
              f"({host}:{port}): {exc}; relay continues", flush=True)
        return None
    thread = threading.Thread(target=server.serve_forever,
                              name="ordax-mcp-lan", daemon=True)
    thread.start()
    print(f"ordax-mcp-agent: lan mcp listening on "
          f"{host}:{server.server_address[1]} (bearer auth required)",
          flush=True)
    return server


def _post(path: str, key: str, payload: dict, timeout: int):
    req = urllib.request.Request(
        RELAY_URL + path,
        data=json.dumps(payload).encode(),
        headers={
            "Authorization": f"Bearer {key}",
            "Content-Type": "application/json",
            "User-Agent": "ordax-stick-mcp-agent/1",
        },
        method="POST",
    )
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        body = resp.read()
        return resp.status, json.loads(body) if body else {}


def poll_once(key: str) -> bool:
    """One long-poll round. Returns True if a task ran."""
    status, data = _post(
        "/agent/poll", key, {"info": tool_system_info({})}, POLL_TIMEOUT
    )
    task = data.get("task") if status == 200 else None
    if not task:
        return False
    result = execute(task)
    _post("/agent/result", key, {"id": task["id"], **result}, 30)
    return True


def main() -> int:
    key = load_key()
    if key is None:
        print("ordax-mcp-agent: no pre-provisioned key; staying off", flush=True)
        return 0
    print(f"ordax-mcp-agent: relay={RELAY_URL} key_fingerprint="
          f"{hashlib.sha256(key.encode()).hexdigest()[:12]}", flush=True)
    start_lan_server(key)  # fail-soft: relay loop runs regardless
    start_mdns_responder()  # fail-soft: ordax.local, no avahi needed
    backoff = 2
    while True:
        try:
            poll_once(key)
            backoff = 2
        except Exception as exc:  # network down, clock wrong, relay down: retry
            print(f"ordax-mcp-agent: poll failed: {exc}; retry in {backoff}s",
                  flush=True)
            time.sleep(backoff)
            backoff = min(backoff * 2, 60)


if __name__ == "__main__":
    sys.exit(main())
