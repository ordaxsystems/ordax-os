#!/usr/bin/env python3
"""OrdaX stick MCP agent: relay long-poll plus direct LAN MCP server.

Owner tool, not a product surface: it starts with the Surface session,
reads its pre-provisioned key from /state/ordax/mcp/key (seeded into the
image from the ORDAX_STICK_MCP_KEY build secret, 0600) and never blocks
boot. No key in the image = agent stays off and nothing listens. With a
key it also serves the same MCP JSON-RPC protocol directly on the local
network (fixed port 17641) so the owner's PC can reach the notebook
over Wi-Fi without the relay. The master key never travels on the LAN:
the LAN bearer is a domain-separated HMAC derivative of it, and the
transport is TLS with a persistent self-signed EC certificate generated
on first start (pin its fingerprint/SPKI, published by network_status
and mDNS TXT). If TLS cannot be set up (no openssl binary), the LAN
server still starts as plain HTTP with the derived key only -- the
master key is never accepted or sent on the LAN either way -- and logs
the downgrade loudly. The owner types nothing.
"""
from __future__ import annotations

import base64
try:
    import fcntl
except ImportError:  # pragma: no cover - non-POSIX
    fcntl = None
import hashlib
import hmac
import json
import os
import platform
import re
import secrets
import stat
import shlex
import shutil
import socket
import struct
import signal
import ssl
import subprocess
import sys
import tempfile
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
LAN_MAX_CONNECTIONS = 16  # accepted sockets, incl. unauthenticated
LAN_AUTH_FAIL_LIMIT = 30  # failures per source IP per window -> 429
LAN_AUTH_FAIL_WINDOW = 60.0
LAN_AUTH_FAIL_DELAY = 0.25  # seconds, slows online guessing
LAN_TLS_DIR = MCP_DIR / "lan-tls"
LAN_DERIVATION_LABEL = b"ordax-mcp-lan-v1"
MDNS_NAME = "ordax.local"
MDNS_SERVICE = "_ordax-mcp._tcp.local"
MDNS_ADDR = "224.0.0.251"
MDNS_PORT = 5353
SESSION_DIR = Path(os.environ.get("ORDAX_SESSION_DIR", "/run/ordax-surface"))
SYS_POWER_DIR = Path(os.environ.get("ORDAX_SYS_POWER_DIR", "/sys/power"))
POWER_SUPPLY_DIR = Path(os.environ.get(
    "ORDAX_POWER_SUPPLY_DIR", "/sys/class/power_supply"))
PROC_SWAPS_FILE = Path(os.environ.get("ORDAX_PROC_SWAPS", "/proc/swaps"))
PROC_CMDLINE_FILE = Path(os.environ.get("ORDAX_PROC_CMDLINE", "/proc/cmdline"))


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


def _drain_tail(stream, sink):
    """Read a pipe to EOF keeping only the last MAX_OUTPUT bytes.

    The full stream is counted, never stored: a command printing
    gigabytes (yes, cat of a huge file) must not OOM the agent on the
    stick just because only the tail is ever returned.
    """
    tail = bytearray()
    total = 0
    try:
        while True:
            chunk = stream.read(65_536)
            if not chunk:
                break
            total += len(chunk)
            tail += chunk
            if len(tail) > MAX_OUTPUT:
                del tail[:len(tail) - MAX_OUTPUT]
    except (OSError, ValueError):
        pass
    sink["tail"] = bytes(tail)
    sink["total"] = total


def _kill_group(proc, sig):
    try:
        os.killpg(proc.pid, sig)
    except (ProcessLookupError, PermissionError, OSError):
        try:
            proc.send_signal(sig)
        except (ProcessLookupError, OSError):
            pass


def _run(argv, timeout=120, cwd=None, env=None):
    timeout = max(1, int(timeout))
    try:
        proc = subprocess.Popen(
            argv, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
            stdin=subprocess.DEVNULL, cwd=cwd, start_new_session=True,
            env=_clean_env() if env is None else env)
    except OSError as exc:
        return {"exit_code": 127, "output": str(exc)}
    sinks = [{}, {}]
    readers = [threading.Thread(target=_drain_tail, daemon=True,
                                 args=(stream, sink))
               for stream, sink in zip((proc.stdout, proc.stderr), sinks)]
    for reader in readers:
        reader.start()
    timed_out = False
    try:
        proc.wait(timeout=timeout)
    except subprocess.TimeoutExpired:
        timed_out = True
        # Kill the whole group, not just the shell: children spawned by
        # the command must not survive the timeout as orphans still
        # writing to the stick with nobody watching.
        _kill_group(proc, signal.SIGTERM)
        try:
            proc.wait(timeout=2)
        except subprocess.TimeoutExpired:
            _kill_group(proc, signal.SIGKILL)
            proc.wait()
    # Readers end at EOF; a daemon grandchild holding the pipe must not
    # hold the answer hostage, so joining is deadline-bounded.
    deadline = time.monotonic() + 2
    for reader in readers:
        reader.join(timeout=max(0.0, deadline - time.monotonic()))
    out = b"".join(sink.get("tail", b"") for sink in sinks)
    total = sum(sink.get("total", 0) for sink in sinks)
    text = redact_secrets(out.decode("utf-8", "replace"))[-MAX_OUTPUT:]
    if total > len(out):
        text = f"[output truncated: {total} bytes, tail shown]\n" + text
    if timed_out:
        text += "\n[timeout]"
    return {"exit_code": 124 if timed_out else proc.returncode,
            "output": text,
            "output_bytes": total,
            "output_truncated": total > len(out)}


def _github_token_provisioned():
    try:
        return len((MCP_DIR / "github-token").read_text(
            encoding="utf-8").strip()) >= 20
    except OSError:
        return False


def tool_system_info(_args):
    info = {
        "hostname": platform.node(),
        "kernel": platform.release(),
        "machine": platform.machine(),
        "python": platform.python_version(),
        "worktree": WORKTREE,
        "uptime_seconds": None,
        "checkout_head": None,
        # Presence only: lets a caller know commit_and_push can auth
        # before trying, without exposing the token itself.
        "github_token_provisioned": _github_token_provisioned(),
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


def _fsync_dir(directory):
    try:
        fd = os.open(directory, os.O_RDONLY)
    except OSError:
        return
    try:
        os.fsync(fd)
    except OSError:
        pass
    finally:
        os.close(fd)


def tool_write_text_file(args):
    path = Path(str(args["path"]))
    _refuse_sensitive(path, broad=False)
    path.parent.mkdir(parents=True, exist_ok=True)
    append = bool(args.get("append"))
    data = str(args.get("content", "")).encode("utf-8")
    # Publish atomically, the same staging pattern as _notify_save:
    # opening the target with "w" truncates it before a single byte
    # lands, so an interrupted write (power cut on the stick, ENOSPC,
    # agent killed) destroyed the previous good content and left a
    # partial file behind. Stage the full new content beside the
    # target, fsync it, and os.replace: readers only ever see the old
    # file or the new one, never a half-written one. A symlinked
    # target keeps write-through semantics (the staging lives beside
    # the resolved file, so the link itself is never replaced).
    target = path.resolve() if path.is_symlink() else path
    mode_bits = None
    try:
        mode_bits = stat.S_IMODE(target.stat().st_mode)
    except OSError:
        pass
    if append and mode_bits is not None:
        data = target.read_bytes() + data
    staging = target.parent / (
        f".{target.name}.tmp-{os.getpid()}-{secrets.token_hex(4)}")
    try:
        fd = os.open(staging, os.O_WRONLY | os.O_CREAT | os.O_EXCL,
                     mode_bits if mode_bits is not None else 0o644)
        try:
            if mode_bits is not None:
                os.fchmod(fd, mode_bits)
            view = memoryview(data)
            while view:
                view = view[os.write(fd, view):]
            os.fsync(fd)
        finally:
            os.close(fd)
        os.replace(staging, target)
    except BaseException:
        try:
            staging.unlink()
        except OSError:
            pass
        raise
    _fsync_dir(target.parent)
    return {"path": str(path), "bytes": target.stat().st_size,
            "appended": append}


# --- background processes: long commands never block the queue ---
_BG = {}
_BG_LOCK = threading.Lock()
_BG_SEQ = [0]
_BG_ID_RE = re.compile(r"^p\d+-\d+$")


def _proc_start_ticks(pid):
    """Start-time ticks of a live pid from /proc, or None.

    The pair (pid, start ticks) identifies one process incarnation: a
    pid alone gets reused, the pair does not (within a boot)."""
    try:
        with open(f"/proc/{pid}/stat", "rb") as fh:
            data = fh.read()
        return int(data.rsplit(b")", 1)[1].split()[19])
    except (OSError, ValueError, IndexError):
        return None


class _RecoveredProcess:
    """Pid handle for a background process started by an earlier agent.

    Background processes run in their own session on purpose, so they
    survive an agent restart; the registry on disk (see _save_bg_record)
    is what lets the new agent own them again. Identity is the recorded
    (pid, start ticks) pair: if the pid was reused by an unrelated
    process, this handle reports dead and never signals it."""

    recovered = True

    def __init__(self, pid, start_ticks):
        self.pid = pid
        self._start_ticks = start_ticks

    def _alive(self):
        if self._start_ticks is None:
            return False
        try:
            with open(f"/proc/{self.pid}/stat", "rb") as fh:
                parts = fh.read().rsplit(b")", 1)[1].split()
            if parts[0] == b"Z":
                return False  # zombie: dead, only awaiting reaping
            return int(parts[19]) == self._start_ticks
        except (OSError, ValueError, IndexError):
            return False

    def poll(self):
        return None if self._alive() else 0

    def send_signal(self, sig):
        if self._alive():
            os.kill(self.pid, sig)

    def wait(self, timeout=None):
        deadline = None if timeout is None else time.monotonic() + timeout
        while self._alive():
            if deadline is not None and time.monotonic() >= deadline:
                raise subprocess.TimeoutExpired("recovered-process", timeout)
            time.sleep(0.05)
        return 0


def _bg_processes_dir():
    return MCP_DIR / "processes"


def _save_bg_record(entry):
    """Persist the registry sidecar for one background process.

    Fail-soft: a process that cannot be registered still runs; it just
    cannot be recovered after an agent restart."""
    try:
        record = {"id": entry["id"], "pid": entry["proc"].pid,
                  "command": entry["command"],
                  "started_at": entry["started_at"],
                  "start_ticks": entry.get("start_ticks")}
        path = _bg_processes_dir() / f"{entry['id']}.json"
        tmp = path.with_name(f".{entry['id']}.json.tmp-{os.getpid()}")
        with os.fdopen(os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC,
                               0o600), "w", encoding="utf-8") as fh:
            fh.write(json.dumps(record))
        os.replace(tmp, path)
    except (OSError, ValueError):
        pass


def _recover_bg_entry(proc_id):
    """Rebuild an entry from its registry sidecar, or None."""
    if not _BG_ID_RE.match(proc_id):
        return None
    with _BG_LOCK:
        existing = _BG.get(proc_id)
    if existing is not None:
        return existing
    try:
        record = json.loads(
            (_bg_processes_dir() / f"{proc_id}.json").read_text(
                encoding="utf-8"))
        pid = int(record["pid"])
        started_at = float(record["started_at"])
        command = str(record["command"])
        ticks = record.get("start_ticks")
        ticks = int(ticks) if ticks is not None else None
    except (OSError, ValueError, KeyError, TypeError):
        return None
    entry = {"id": proc_id,
             "proc": _RecoveredProcess(pid, ticks),
             "command": command,
             "log": _bg_processes_dir() / f"{proc_id}.log",
             "started_at": started_at,
             "recovered": True}
    with _BG_LOCK:
        _BG[proc_id] = entry
    return entry


def _bg_snapshot(entry):
    rc = entry["proc"].poll()
    snap = {"id": entry["id"], "pid": entry["proc"].pid,
            "command": entry["command"], "running": rc is None,
            "exit_code": rc, "started_at": entry["started_at"],
            "log": str(entry["log"])}
    if entry.get("recovered"):
        snap["recovered"] = True
        if rc is not None:
            # The real exit code died with the previous agent process;
            # report it as unknown instead of inventing one.
            snap["exit_code"] = None
    return snap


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
        # The sequence restarts with the agent; skip ids whose log or
        # registry sidecar already exists so a restarted agent never
        # appends a new process into a previous process's log.
        while True:
            _BG_SEQ[0] += 1
            proc_id = f"p{_BG_SEQ[0]}-{int(time.time())}"
            if not (log_dir / f"{proc_id}.log").exists() \
                    and not (log_dir / f"{proc_id}.json").exists():
                break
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
             "log": log_path, "started_at": time.time(),
             "start_ticks": _proc_start_ticks(proc.pid)}
    with _BG_LOCK:
        _BG[proc_id] = entry
    _save_bg_record(entry)
    return _bg_snapshot(entry)


def _bg_entry(args):
    proc_id = str(args.get("id", ""))
    with _BG_LOCK:
        entry = _BG.get(proc_id)
    if entry is None:
        entry = _recover_bg_entry(proc_id)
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


def _signal_process_group(proc, sig):
    try:
        os.killpg(proc.pid, sig)
    except (ProcessLookupError, PermissionError):
        try:
            proc.send_signal(sig)
        except (ProcessLookupError, OSError):
            pass


def tool_process_kill(args):
    entry = _bg_entry(args)
    proc = entry["proc"]
    if proc.poll() is None:
        sig = signal.SIGKILL if str(args.get("signal", "TERM")).upper() == "KILL" else signal.SIGTERM
        _signal_process_group(proc, sig)
        try:
            proc.wait(timeout=5)
        except subprocess.TimeoutExpired:
            if sig != signal.SIGKILL:
                # TERM was ignored (trap, blocked syscall, stopped job):
                # a kill call that leaves the process running is a lie,
                # so escalate to SIGKILL on the whole group and confirm.
                _signal_process_group(proc, signal.SIGKILL)
                try:
                    proc.wait(timeout=5)
                except subprocess.TimeoutExpired:
                    pass
    return _bg_snapshot(entry)


def tool_process_list(_args):
    result = _run(["ps", "aux"], timeout=15)
    # Surface processes registered by an earlier agent incarnation too:
    # they are still running (own session) and still owned by the owner.
    try:
        for sidecar in sorted(_bg_processes_dir().glob("p*.json")):
            _recover_bg_entry(sidecar.stem)
    except OSError:
        pass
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
# with the local commit preserved. The image seeds the token from the
# ORDAX_STICK_GITHUB_TOKEN CI secret into state/ordax/mcp/github-token
# (0600) when that secret is provisioned; it is passed via environment
# config only, never argv or logs. system_info reports only whether it
# is provisioned, never the value.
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
    if parts[-3:] == ["ordax", "mcp", "key"] or \
            parts[-3:] == ["ordax", "mcp", "github-token"]:
        return True
    # LAN TLS private key directory (key.pem is already *.pem, but the
    # whole directory is credential material by location).
    return "lan-tls" in parts and "mcp" in parts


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
    # Directory entries created by this call (the file itself and any
    # parent directories mkdir is about to create) are only durable
    # once their containing directories are fsynced: fsyncing the file
    # alone leaves an acknowledged first chunk able to vanish whole on
    # a power cut, because its name was never persisted.
    created_file = not path.exists()
    missing_dirs = []
    cursor = path.parent
    while not cursor.exists():
        missing_dirs.append(cursor)
        if cursor.parent == cursor:
            break
        cursor = cursor.parent
    path.parent.mkdir(parents=True, exist_ok=True)
    mode = "r+b" if path.exists() else "w+b"
    with path.open(mode) as fh:
        if args.get("truncate"):
            fh.truncate(offset)
        fh.seek(offset)
        fh.write(data)
        fh.flush()
        os.fsync(fh.fileno())
    if created_file or missing_dirs:
        # Fsync the parent (persists the file entry), then each created
        # directory and the first pre-existing ancestor above them
        # (persists each created directory's own entry).
        chain = [path.parent, *missing_dirs]
        if missing_dirs:
            chain.append(missing_dirs[-1].parent)
        seen = set()
        for directory in chain:
            if directory not in seen:
                seen.add(directory)
                _fsync_dir(directory)
    return {"path": str(path), "offset": offset,
            "next_offset": offset + len(data), "bytes_written": len(data),
            "size": path.stat().st_size, "sha256": digest}


def _wayland_display_live(env):
    """Whether the display named in env points at a live compositor.

    False only when the display is provably dead: the socket file is
    gone, is not a socket, or refuses the connection — exactly what a
    compositor killed hard leaves behind (its socket file survives it).
    True when a compositor accepts the probe, and also True when
    liveness cannot be decided (no runtime dir to locate the socket,
    probe timed out or errored another way): an undecided probe never
    vetoes a display grim might still reach.
    """
    display = env.get("WAYLAND_DISPLAY")
    if not display:
        return False
    if os.path.isabs(display):
        path = display
    else:
        runtime = env.get("XDG_RUNTIME_DIR")
        if not runtime:
            return True
        path = os.path.join(runtime, display)
    try:
        mode = os.stat(path).st_mode
    except OSError:
        return False
    if not stat.S_ISSOCK(mode):
        return False
    probe = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
    try:
        probe.settimeout(0.5)
        probe.connect(path)
        return True
    except ConnectionRefusedError:
        return False
    except OSError:
        return True
    finally:
        probe.close()


def _session_env():
    """Discover WAYLAND_DISPLAY/XDG_RUNTIME_DIR of the graphical session.

    A display is adopted only when its socket is live (see
    _wayland_display_live). Adopting a stale name — from our own
    inherited env, from a dead compositor still in /proc, or from a
    leftover socket file — makes every graphical tool (screenshot,
    click, key, type_text, clipboard) fail against a dead socket while
    the relaunched compositor already listens under the next name.
    """
    env = {}
    for key in ("WAYLAND_DISPLAY", "XDG_RUNTIME_DIR"):
        if os.environ.get(key):
            env[key] = os.environ[key]
    if "WAYLAND_DISPLAY" in env and "XDG_RUNTIME_DIR" in env:
        if _wayland_display_live(env):
            return env
        env = {}  # Our own session is dead; discover the live one.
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
        found = {}
        for item in raw.split(b"\0"):
            if b"=" not in item:
                continue
            key, _, value = item.partition(b"=")
            key = key.decode("utf-8", "replace")
            if key in ("WAYLAND_DISPLAY", "XDG_RUNTIME_DIR"):
                found.setdefault(key, value.decode("utf-8", "replace"))
        if "WAYLAND_DISPLAY" in found and "XDG_RUNTIME_DIR" in found:
            if _wayland_display_live(found):
                env.update(found)
                return env
            continue  # A dead compositor's env; keep looking.
        for key, value in found.items():
            env.setdefault(key, value)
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
        if not sockets:
            continue
        known = env.get("WAYLAND_DISPLAY")
        if known and _wayland_display_live(
                {"WAYLAND_DISPLAY": known,
                 "XDG_RUNTIME_DIR": str(runtime_dir)}):
            env.setdefault("XDG_RUNTIME_DIR", str(runtime_dir))
            return env
        for sock in sockets:
            if _wayland_display_live(
                    {"WAYLAND_DISPLAY": sock.name,
                     "XDG_RUNTIME_DIR": str(runtime_dir)}):
                env["WAYLAND_DISPLAY"] = sock.name
                env["XDG_RUNTIME_DIR"] = str(runtime_dir)
                return env
        # Only dead sockets in this dir; a later dir may hold the
        # live session, so do not stop at the first dir with files.
    return env


_PNG_SIGNATURE = b"\x89PNG\r\n\x1a\n"
_PNG_IEND = b"\x00\x00\x00\x00IEND\xaeB`\x82"


def _is_complete_png(data):
    """A screenshot is only a screenshot when the bytes are a complete
    PNG: signature at the head and the IEND trailer at the tail. Exit 0
    with non-empty stdout is not proof — a compositor dying mid-capture
    can leave grim reporting success over garbage or truncated bytes,
    and the caller would receive a corrupt 'image' as if it were the
    screen."""
    return (len(data) >= len(_PNG_SIGNATURE) + len(_PNG_IEND)
            and data.startswith(_PNG_SIGNATURE)
            and data.endswith(_PNG_IEND))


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
    try:
        done = subprocess.run([grim, "-"], capture_output=True, timeout=15,
                              env=env)
    except subprocess.TimeoutExpired:
        raise RuntimeError(
            "screenshot failed: grim timed out after 15s") from None
    if done.returncode == 0 and done.stdout:
        if not _is_complete_png(done.stdout):
            raise RuntimeError(
                "screenshot failed: grim returned incomplete or "
                f"non-PNG output ({len(done.stdout)} bytes)")
        # Relay body cap is 17 MiB: a PNG past ~12 MiB base64s beyond
        # it and the result POST dies 413, losing the answer entirely.
        if len(done.stdout) > 12 * 1_048_576:
            raise RuntimeError(
                f"screenshot too large: {len(done.stdout)} bytes PNG "
                f"exceeds the 12 MiB relay-safe cap")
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
    try:
        done = subprocess.run(argv, capture_output=True, timeout=15, env=env)
    except subprocess.TimeoutExpired:
        raise RuntimeError(
            f"{tool} failed: {argv[0]} timed out after 15s") from None
    if done.returncode != 0:
        raise RuntimeError(
            f"{tool} failed: {argv[0]} exit {done.returncode}: "
            f"{done.stderr.decode('utf-8', 'replace')[:500]}")


# The clamp move in tool_click uses this magnitude; a requested
# coordinate beyond it could never be landed on honestly either.
CLICK_COORDINATE_MAX = 100000


def _click_coordinate(args, field):
    """One click coordinate, validated — never silently coerced.

    A click is a physical effect on the owner's screen, so a value
    that is not exactly an integer coordinate must be a named caller
    error, not a click somewhere else: a bare int() turned True into
    1, truncated 120.9 to 120 and leaked raw KeyError/TypeError for
    missing or non-numeric values. Integral floats (640.0, as JSON
    vision callers emit) are exact and accepted; bools, strings,
    non-integral floats, NaN/inf and out-of-range values are not.
    """
    value = args.get(field)
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise ValueError(
            f"click {field} must be an integer between 0 and "
            f"{CLICK_COORDINATE_MAX}, got {value!r}")
    if isinstance(value, float):
        if not value.is_integer():
            raise ValueError(
                f"click {field} must be an integer between 0 and "
                f"{CLICK_COORDINATE_MAX}, got {value!r}")
        value = int(value)
    if not 0 <= value <= CLICK_COORDINATE_MAX:
        raise ValueError(
            f"click {field} must be an integer between 0 and "
            f"{CLICK_COORDINATE_MAX}, got {value!r}")
    return value


def tool_click(args):
    """Click at absolute x,y via wlrctl virtual pointer.

    wlrctl move is relative; a huge negative move clamps the cursor to
    the top-left corner, then a positive move lands on x,y.
    """
    # Validate every argument before any tool/session lookup: a
    # malformed call is a caller error and must be named as one even
    # on a box where wlrctl or the session is missing (same discipline
    # as tool_type_text).
    x = _click_coordinate(args, "x")
    y = _click_coordinate(args, "y")
    button = str(args.get("button", "left")).lower()
    if button not in ("left", "right", "middle"):
        raise ValueError(f"click button must be left/right/middle, got {button!r}")
    wlrctl = _input_tool("wlrctl")
    if not wlrctl:
        raise RuntimeError(
            "click unavailable: wlrctl not installed in the graphical "
            "runtime (checked PATH and /usr/bin/wlrctl)")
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
    tls = lan_tls_status()
    scheme = "https" if tls["enabled"] else "http"
    result = {"hostname": platform.node() or "ordax",
              "mdns_name": MDNS_NAME, "lan_port": LAN_PORT,
              "primary_ip": ip,
              "lan_scheme": scheme,
              "lan_auth": "derived-hmac-sha256-v1",
              "lan_tls_fingerprint_sha256": tls["fingerprint_sha256"],
              "lan_tls_spki_pin_sha256": tls["spki_pin_sha256"],
              "lan_tls_error": tls["error"],
              "lan_url": f"{scheme}://{MDNS_NAME}:{LAN_PORT}/mcp",
              "lan_ip_url": (f"{scheme}://{ip}:{LAN_PORT}/mcp"
                             if ip else None),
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
    identity = _existing_tls_identity()
    strings = [b"path=/mcp",
               b"scheme=" + (b"https" if identity else b"http"),
               b"auth=derived-hmac-sha256-v1"]
    if identity:
        # Discovery hint only: mDNS is unauthenticated, so a client must
        # confirm this fingerprint over a trusted channel (the relay's
        # network_status, or the notebook screen) before pinning it.
        strings.append(b"fp=" + identity["fingerprint_sha256"].encode())
    txt = b"".join(bytes([len(item)]) + item for item in strings)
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
            try:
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
            except Exception:
                # Identity/openssl hiccups must not kill discovery
                # silently; the next round retries.
                time.sleep(1)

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
# Bounded key/value lengths: unbounded [a-z0-9_-]* around the keyword
# is quadratic on a long single-token line (200k chars hung >45s),
# which would wedge logs/crash_bundle/terminal output redaction.
_SECRET_KV = re.compile(
    r"(?i)\"?\b([a-z0-9_-]{0,64}(?:psk|passphrase|password|passwd|secret|token|"
    r"api[_-]?key|access[_-]?key|private[_-]?key|authorization|cookie|pin)"
    r"[a-z0-9_-]{0,64})\"?(\s*[:=]\s*|\s+)"
    r"(\"[^\"]{0,512}\"|'[^']{0,512}'|[^\s,;}]{1,512})")
_TOKEN_FORMAT = re.compile(
    r"\b(?:ghp_[A-Za-z0-9]{20,}|github_pat_[A-Za-z0-9_]{20,}|"
    r"sk-[A-Za-z0-9_-]{20,}|xox[baprs]-[A-Za-z0-9-]{10,})\b")
_BEARER = re.compile(r"(?i)\bBearer\s+\S+")
_URL_USERINFO = re.compile(
    r"([a-z][a-z0-9+.-]{0,31}://)[^/@\s:]{1,128}:[^/@\s]{1,512}@")


def _known_secret_values():
    values = []
    for path in (KEY_FILE, MCP_DIR / "github-token"):
        try:
            value = path.read_text(encoding="utf-8").strip()
        except OSError:
            continue
        if len(value) >= 8:
            values.append(value)
    # The LAN derivative is a full LAN credential: scrub it too.
    if values:
        values.append(derive_lan_key(values[0]))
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


# --- file_watch: snapshot diff, no daemon, no inotify dependency ---
# start records metadata (exists/dir/size/mtime_ns) for up to 500 files;
# poll re-snapshots and reports created/deleted/modified since the last
# poll (or start), optionally waiting for the first change. Metadata
# only: content is never read, sensitive paths are refused as roots and
# skipped inside watched trees.
_WATCHES = {}
_WATCH_LOCK = threading.Lock()
_WATCH_SEQ = [0]
_WATCH_MAX_FILES = 500


def _watch_snapshot(roots, recursive):
    snap, skipped, truncated = {}, 0, False
    for root in roots:
        candidates = [root]
        if recursive and root.is_dir() and not root.is_symlink():
            for dirpath, dirnames, filenames in os.walk(root):
                dirnames[:] = sorted(
                    d for d in dirnames
                    if d.lower() not in _SENSITIVE_DIRS
                    and not (Path(dirpath) / d).is_symlink())
                candidates.append(Path(dirpath))
                candidates.extend(Path(dirpath) / name
                                  for name in sorted(filenames))
        for path in candidates:
            if len(snap) >= _WATCH_MAX_FILES:
                truncated = True
                break
            if path != root and _is_sensitive_path(str(path), broad=False):
                skipped += 1
                continue
            try:
                st = path.lstat()
                snap[str(path)] = {"exists": True,
                                   "dir": stat.S_ISDIR(st.st_mode),
                                   "size": st.st_size,
                                   "mtime_ns": st.st_mtime_ns}
            except OSError:
                snap[str(path)] = {"exists": False, "dir": False,
                                   "size": None, "mtime_ns": None}
        if truncated:
            break
    return snap, skipped, truncated


def _watch_diff(old, new):
    created = sorted(p for p in new
                     if new[p]["exists"]
                     and not old.get(p, {}).get("exists"))
    deleted = sorted(p for p in old
                     if old[p]["exists"]
                     and not new.get(p, {}).get("exists"))
    modified = sorted(
        p for p in new
        if p in old and new[p]["exists"] and old[p]["exists"]
        and (new[p]["size"], new[p]["mtime_ns"], new[p]["dir"])
        != (old[p]["size"], old[p]["mtime_ns"], old[p]["dir"]))
    return created, deleted, modified


def tool_file_watch(args):
    action = str(args.get("action", "start")).lower()
    if action == "list":
        with _WATCH_LOCK:
            return {"watches": [
                {"id": w["id"], "paths": [str(p) for p in w["roots"]],
                 "recursive": w["recursive"], "files": len(w["snap"]),
                 "started_at": w["started_at"]}
                for w in _WATCHES.values()]}
    if action == "start":
        raw = args.get("paths")
        if not isinstance(raw, list) or not raw:
            raise ValueError("paths must be a non-empty list")
        roots = []
        for item in raw[:20]:
            path = Path(str(item))
            _refuse_sensitive(path, broad=False)
            roots.append(path)
        recursive = bool(args.get("recursive", True))
        snap, skipped, truncated = _watch_snapshot(roots, recursive)
        with _WATCH_LOCK:
            _WATCH_SEQ[0] += 1
            watch_id = f"w{_WATCH_SEQ[0]}-{int(time.time())}"
            _WATCHES[watch_id] = {"id": watch_id, "roots": roots,
                                  "recursive": recursive, "snap": snap,
                                  "started_at": time.time()}
        return {"id": watch_id, "paths": [str(p) for p in roots],
                "recursive": recursive, "files": len(snap),
                "skipped_sensitive": skipped, "truncated": truncated}
    watch_id = str(args.get("id", ""))
    with _WATCH_LOCK:
        watch = _WATCHES.get(watch_id)
    if watch is None:
        raise ValueError(f"unknown watch id: {watch_id}")
    if action == "stop":
        with _WATCH_LOCK:
            _WATCHES.pop(watch_id, None)
        return {"id": watch_id, "stopped": True}
    if action != "poll":
        raise ValueError("action must be start, poll, stop or list")
    wait = min(max(float(args.get("wait_seconds", 0)), 0), 55)
    deadline = time.monotonic() + wait
    while True:
        snap, skipped, truncated = _watch_snapshot(
            watch["roots"], watch["recursive"])
        created, deleted, modified = _watch_diff(watch["snap"], snap)
        if created or deleted or modified or time.monotonic() >= deadline:
            break
        time.sleep(0.25)
    with _WATCH_LOCK:
        if watch_id in _WATCHES:
            watch["snap"] = snap
    return {"id": watch_id, "changed": bool(created or deleted or modified),
            "created": created[:200], "deleted": deleted[:200],
            "modified": modified[:200],
            "counts": {"created": len(created), "deleted": len(deleted),
                       "modified": len(modified)},
            "files": len(snap), "skipped_sensitive": skipped,
            "truncated": truncated}


# --- clipboard: wl-copy/wl-paste, text over stdin/stdout, never argv ---
_CLIPBOARD_MAX = 1_048_576


def _kill_clipboard_group(proc):
    """Kill wl-paste and every child that inherited its pipes.

    Killing only the direct process is not enough: a helper the
    compositor spawned keeps stdout/stderr open, so a read() on the
    pipe stays blocked until that helper exits on its own. The get
    runs in its own session, so the whole group can go; the set/clear
    path must never use this (wl-copy's forked child is the selection
    server and has to survive).
    """
    try:
        os.killpg(proc.pid, signal.SIGKILL)
    except (ProcessLookupError, PermissionError, OSError):
        try:
            proc.kill()
        except OSError:
            pass


def _clipboard_bin(action):
    name = "wl-copy" if action in ("set", "clear") else "wl-paste"
    binary = _input_tool(name)
    if not binary:
        raise RuntimeError(
            f"clipboard unavailable: {name} not installed in the "
            "graphical runtime (vendored wl-clipboard)")
    return binary


def tool_clipboard(args):
    action = str(args.get("action", "status")).lower()
    if action not in ("status", "get", "set", "clear"):
        raise ValueError("action must be status, get, set or clear")
    if action == "status":
        env = _session_env()
        return {"available": bool(_input_tool("wl-copy")
                                  and _input_tool("wl-paste")
                                  and env.get("WAYLAND_DISPLAY")),
                "wl_copy": _input_tool("wl-copy"),
                "wl_paste": _input_tool("wl-paste"),
                "wayland_display": env.get("WAYLAND_DISPLAY")}
    binary = _clipboard_bin(action)
    env = {**os.environ, **_input_env("clipboard")}
    if action == "get":
        proc = subprocess.Popen(
            [binary, "--type", "text", "--no-newline"],
            stdout=subprocess.PIPE, stderr=subprocess.PIPE, env=env,
            start_new_session=True)
        timed_out = threading.Event()

        def _expire():
            timed_out.set()
            _kill_clipboard_group(proc)

        timer = threading.Timer(5, _expire)
        timer.start()
        try:
            data = proc.stdout.read(_CLIPBOARD_MAX + 1)
            if timed_out.is_set():
                raise RuntimeError("clipboard get timed out after 5s")
            if len(data) > _CLIPBOARD_MAX:
                _kill_clipboard_group(proc)
                raise RuntimeError(
                    f"clipboard too large: over {_CLIPBOARD_MAX} bytes")
            proc.wait(timeout=5)
            if timed_out.is_set():
                raise RuntimeError("clipboard get timed out after 5s")
            stderr = proc.stderr.read(4096).decode("utf-8", "replace")
        except subprocess.TimeoutExpired:
            _kill_clipboard_group(proc)
            raise RuntimeError("clipboard get timed out after 5s") from None
        finally:
            timer.cancel()
            for stream in (proc.stdout, proc.stderr):
                try:
                    stream.close()
                except OSError:
                    pass
        if proc.returncode != 0:
            if "Nothing is copied" in stderr:
                return {"text": "", "bytes": 0, "empty": True}
            raise RuntimeError(
                f"clipboard get failed: {binary} exit "
                f"{proc.returncode}: {stderr.strip()[:300]}")
        text = data.decode("utf-8", "replace")
        return {"text": text, "bytes": len(data), "chars": len(text),
                "empty": not data}
    if action == "clear":
        argv, payload = [binary, "--clear"], b""
    else:
        text = args.get("text")
        if not isinstance(text, str):
            raise ValueError("text is required: a string to copy")
        payload = text.encode("utf-8")
        if len(payload) > _CLIPBOARD_MAX:
            raise ValueError(
                f"text too large: {len(payload)} bytes "
                f"(max {_CLIPBOARD_MAX})")
        argv = [binary, "--type", "text/plain;charset=utf-8"]
    # wl-copy forks a child that keeps serving the selection and the
    # child inherits our descriptors: a stderr PIPE would keep
    # communicate() blocked until that child exits, and DEVNULL would
    # discard the reason when wl-copy itself fails. A temp file blocks
    # nobody and keeps the failure reason readable once the parent has
    # exited, so a failed set/clear is named like every other tool's.
    with tempfile.TemporaryFile() as err_file:
        proc = subprocess.Popen(argv, stdin=subprocess.PIPE,
                                stdout=subprocess.DEVNULL,
                                stderr=err_file, env=env)
        try:
            proc.communicate(payload, timeout=5)
        except subprocess.TimeoutExpired:
            proc.kill()
            raise RuntimeError(
                f"clipboard {action} timed out after 5s") from None
        if proc.returncode != 0:
            err_file.seek(0)
            detail = err_file.read(4096).decode(
                "utf-8", "replace").strip()
            raise RuntimeError(
                f"clipboard {action} failed: {binary} exit "
                f"{proc.returncode}: {detail[:300]}")
    return {"action": action, "bytes": len(payload),
            "wayland_display": env["WAYLAND_DISPLAY"]}


# --- notify: same store the Surface notification center reads ---
# Mirrors system/surface/runtime/owner_notifications.py (schema, bounds,
# entry shape) because this agent is copied alone into state; a corrupt
# store is a named error, never silently wiped.
_NOTIFY_SCHEMA = "ordax.owner-notifications/1"
_NOTIFY_MAX = 64
_NOTIFY_LEVELS = ("info", "success", "warning", "error")


def _notify_path():
    return STATE_DIR / "notifications.json"


def _notify_load():
    path = _notify_path()
    if path.is_symlink():
        raise RuntimeError("notifications-store-path-invalid: symlinked store")
    try:
        raw = path.read_bytes()
    except FileNotFoundError:
        return []
    except OSError as exc:
        raise RuntimeError(f"notifications-store-unavailable: {exc}") from exc
    if len(raw) > 256 * 1024:
        raise RuntimeError("notifications-store-corrupt: oversized store")
    try:
        record = json.loads(raw.decode("utf-8"))
    except (UnicodeDecodeError, ValueError):
        raise RuntimeError("notifications-store-corrupt: invalid JSON") from None
    if (not isinstance(record, dict)
            or record.get("schema") != _NOTIFY_SCHEMA
            or not isinstance(record.get("entries"), list)
            or len(record["entries"]) > _NOTIFY_MAX
            or not all(isinstance(e, dict) and "id" in e
                       for e in record["entries"])):
        raise RuntimeError("notifications-store-corrupt: bad shape")
    return record["entries"]


def _notify_save(entries):
    path = _notify_path()
    path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
    payload = json.dumps({"schema": _NOTIFY_SCHEMA, "entries": entries},
                         ensure_ascii=False,
                         separators=(",", ":")).encode("utf-8")
    tmp = path.parent / f".notifications.{os.getpid()}.tmp"
    fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    try:
        os.fchmod(fd, 0o600)
        os.write(fd, payload)
        os.fsync(fd)
    finally:
        os.close(fd)
    os.replace(tmp, path)


class _NotifyLock:
    """Same sidecar flock the host store uses, so an MCP post cannot
    race a Surface/host post and lose an entry."""

    def __enter__(self):
        self.fd = None
        if fcntl is None:
            return self
        path = _notify_path()
        path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
        lock = path.parent / f".{path.name}.lock"
        if lock.is_symlink():
            raise RuntimeError(
                "notifications-store-path-invalid: symlinked lock")
        self.fd = os.open(lock, os.O_RDWR | os.O_CREAT, 0o600)
        os.fchmod(self.fd, 0o600)
        fcntl.flock(self.fd, fcntl.LOCK_EX)
        return self

    def __exit__(self, *_exc):
        if self.fd is not None:
            os.close(self.fd)
        return False


def tool_notify(args):
    action = str(args.get("action", "post")).lower()
    if action == "list":
        entries = _notify_load()
        if args.get("unread_only"):
            entries = [e for e in entries if not e.get("read")]
        limit = min(max(int(args.get("limit", _NOTIFY_MAX)), 0), _NOTIFY_MAX)
        return {"entries": entries[:limit],
                "unread": sum(1 for e in entries if not e.get("read"))}
    if action == "clear":
        with _NotifyLock():
            count = len(_notify_load())
            _notify_save([])
        return {"cleared": count}
    if action == "dismiss":
        target = str(args.get("id", ""))
        with _NotifyLock():
            entries = _notify_load()
            kept = [e for e in entries if e.get("id") != target]
            if len(kept) != len(entries):
                _notify_save(kept)
        return {"id": target, "dismissed": len(kept) != len(entries)}
    if action != "post":
        raise ValueError("action must be post, list, dismiss or clear")
    title = args.get("title")
    message = args.get("message", "")
    level = str(args.get("level", "info")).lower()
    source = str(args.get("source_id", "mcp"))
    for value, maximum, name in ((title, 96, "title"),
                                 (message, 360, "message")):
        if (not isinstance(value, str) or not value
                or len(value) > maximum
                or any(ord(c) < 32 or ord(c) == 127 for c in value)):
            raise ValueError(
                f"{name} must be 1-{maximum} chars, no control chars")
    if level not in _NOTIFY_LEVELS:
        raise ValueError(f"level must be one of {_NOTIFY_LEVELS}")
    if not re.fullmatch(r"[a-z][a-z0-9-]{0,63}", source):
        raise ValueError("source_id must match [a-z][a-z0-9-]{0,63}")
    return _notify_post(title, message, level, source)


def _notify_post(title, message, level, source):
    with _NotifyLock():
        return _notify_post_locked(title, message, level, source)


def _notify_post_locked(title, message, level, source):
    entries = _notify_load()
    now_ms = int(time.time() * 1000)
    created = max([now_ms] + [int(e.get("createdAt", 0)) + 1
                              for e in entries])
    entry = {"id": f"notification-{created:x}-{secrets.token_hex(6)}",
             "sourceId": source, "level": level, "title": title,
             "message": message, "destination": None,
             "createdAt": created, "read": False}
    _notify_save([entry, *entries][:_NOTIFY_MAX])
    return {"posted": entry, "store": str(_notify_path())}


# --- power: capability probe + suspend/hibernate, battery included ---
# Mirrors owner_power.py: hibernate only with disk state, a real disk
# mode, usable (non-zram) swap and a resume target; named refusal
# before any write otherwise. Writes block until resume.
def _power_read(path, limit=4096):
    try:
        return Path(path).read_text(encoding="ascii", errors="ignore")[:limit]
    except OSError:
        return ""


def _power_capabilities():
    states = _power_read(SYS_POWER_DIR / "state", 256).split()
    suspend_state = next((t for t in ("mem", "freeze") if t in states), None)
    modes, selected = [], None
    for token in _power_read(SYS_POWER_DIR / "disk", 256).split():
        if token.startswith("[") and token.endswith("]") and len(token) > 2:
            token = token[1:-1]
            selected = token
        modes.append(token)
    disk_mode = next((m for m in ("platform", "shutdown", "suspend")
                      if m in modes), None)
    swaps = []
    for line in _power_read(PROC_SWAPS_FILE, 16384).splitlines()[1:]:
        fields = line.split()
        if len(fields) < 5:
            continue
        try:
            size_kib, used_kib = int(fields[2]), int(fields[3])
        except ValueError:
            continue
        usable = fields[1] in ("partition", "file") and not Path(
            fields[0]).name.startswith("zram")
        swaps.append({"path": fields[0], "type": fields[1],
                      "size_bytes": size_kib * 1024,
                      "used_bytes": max(0, used_kib) * 1024,
                      "hibernate_usable": usable})
    cmdline = _power_read(PROC_CMDLINE_FILE, 8192).split()
    resume = {"present": False, "device": None, "source": None}
    if "noresume" not in cmdline:
        sysfs = _power_read(SYS_POWER_DIR / "resume", 64).strip()
        if sysfs and sysfs != "0:0":
            resume = {"present": True, "device": sysfs, "source": "sysfs"}
        else:
            for token in cmdline:
                if token.startswith("resume=") and len(token) > 7:
                    resume = {"present": True, "device": token[7:],
                              "source": "cmdline"}
                    break
    usable_swap = [s for s in swaps if s["hibernate_usable"]]
    missing = [name for name, present in
               (("swap", bool(usable_swap)), ("resume", resume["present"]))
               if not present]
    if "disk" not in states:
        hib_reason = "hibernate-unsupported"
    elif disk_mode is None:
        hib_reason = "hibernate-disk-mode-unsupported"
    elif missing:
        hib_reason = "hibernate-swap-resume-absent"
    else:
        hib_reason = None
    batteries = []
    try:
        supplies = sorted(POWER_SUPPLY_DIR.iterdir())
    except OSError:
        supplies = []
    for supply in supplies:
        kind = _power_read(supply / "type", 64).strip()
        if kind not in ("Battery", "Mains"):
            continue
        entry = {"name": supply.name, "type": kind,
                 "status": _power_read(supply / "status", 64).strip() or None,
                 "capacity_percent": None, "online": None}
        capacity = _power_read(supply / "capacity", 16).strip()
        if capacity.isdigit():
            entry["capacity_percent"] = int(capacity)
        online = _power_read(supply / "online", 16).strip()
        if online in ("0", "1"):
            entry["online"] = online == "1"
        batteries.append(entry)
    return {
        "states": states,
        "suspend": {"available": suspend_state is not None,
                    "state": suspend_state,
                    "reason": None if suspend_state else
                    "suspend-unsupported"},
        "hibernate": {"available": hib_reason is None,
                      "disk_mode": disk_mode, "disk_modes": modes,
                      "selected_disk_mode": selected, "swap": swaps,
                      "resume": resume, "missing": missing,
                      "reason": hib_reason},
        "supported_actions": [
            name for name, cap in (("suspend", suspend_state is not None),
                                   ("hibernate", hib_reason is None))
            if cap],
        "power_supplies": batteries,
    }


def tool_power(args):
    action = str(args.get("action", "status")).lower()
    if action == "status":
        return _power_capabilities()
    if action not in ("suspend", "hibernate"):
        raise ValueError("action must be status, suspend or hibernate")
    cap = _power_capabilities()
    if action == "suspend":
        if not cap["suspend"]["available"]:
            raise RuntimeError(
                "suspend-unsupported: kernel advertises no mem/freeze state")
        (SYS_POWER_DIR / "state").write_text(
            cap["suspend"]["state"] + "\n", encoding="ascii")
        return {"action": "suspend", "state": cap["suspend"]["state"],
                "resumed": True}
    hib = cap["hibernate"]
    if not hib["available"]:
        raise RuntimeError(
            f"{hib['reason']}: hibernate unavailable"
            + (f" (missing: {', '.join(hib['missing'])})"
               if hib["missing"] else ""))
    (SYS_POWER_DIR / "disk").write_text(hib["disk_mode"] + "\n",
                                        encoding="ascii")
    (SYS_POWER_DIR / "state").write_text("disk\n", encoding="ascii")
    return {"action": "hibernate", "state": "disk",
            "disk_mode": hib["disk_mode"], "resumed": True}


# --- wifi_connect: same broker request the Surface UI makes ---
# SSID/PSK travel hex-encoded in the 0600 request file, never argv or
# logs; the result never carries the password or derived PSK.
def _is_raw_psk(password):
    return (isinstance(password, str) and len(password) == 64
            and all(c in "0123456789abcdefABCDEF" for c in password))


def _wifi_validate(ssid, password):
    if not isinstance(ssid, str) or not ssid \
            or not 1 <= len(ssid.encode("utf-8")) <= 32 \
            or any(ord(c) < 32 for c in ssid):
        raise ValueError("ssid must be 1-32 bytes, no control chars")
    if password == "":
        return
    if _is_raw_psk(password):
        return
    if not isinstance(password, str) \
            or not 8 <= len(password.encode("utf-8")) <= 63 \
            or any(ord(c) < 32 for c in password):
        raise ValueError(
            "password must be empty (open network), 8-63 chars, "
            "or a 64-hex-digit raw PSK")


def tool_wifi_connect(args):
    action = str(args.get("action", "connect")).lower()
    if action not in ("connect", "reconnect", "disconnect", "forget"):
        raise ValueError(
            "action must be connect, reconnect, disconnect or forget")
    timeout = min(max(float(args.get("timeout_seconds", 60)), 5), 110)
    lines = [secrets.token_hex(12), action]
    ssid = args.get("ssid")
    if action == "connect":
        password = args.get("password", "")
        _wifi_validate(ssid, password)
        if _is_raw_psk(password):
            # Raw PSK verbatim; no passphrase exists for SAE line 6.
            psk, passphrase_hex = password.lower(), ""
        elif password:
            psk = hashlib.pbkdf2_hmac(
                "sha1", password.encode("utf-8"), ssid.encode("utf-8"),
                4096, dklen=32).hex()
            passphrase_hex = password.encode("utf-8").hex()
        else:
            psk, passphrase_hex = "", ""
        lines.extend([ssid.encode("utf-8").hex(), psk, "scan_ssid=1",
                      passphrase_hex])
    control = SESSION_DIR / "network-control"
    request = SESSION_DIR / "network-request"
    response = SESSION_DIR / "network-response"
    payload = ("\n".join(lines) + "\n").encode("ascii")
    tmp = SESSION_DIR / f"network-request.tmp.{secrets.token_hex(8)}"
    try:
        fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    except OSError as exc:
        raise RuntimeError(
            f"wifi {action} unavailable: network broker session dir "
            f"{SESSION_DIR} not writable: {exc}") from exc
    try:
        os.fchmod(fd, 0o600)
        os.write(fd, payload)
        os.fsync(fd)
        os.close(fd)
        os.replace(tmp, request)
        try:
            response.unlink()
        except OSError:
            pass
        try:
            descriptor = os.open(
                control,
                os.O_WRONLY | os.O_NONBLOCK | getattr(os, "O_NOFOLLOW", 0))
        except OSError as exc:
            raise RuntimeError(
                "wifi unavailable: network broker not running "
                f"({control}: {exc})") from exc
        try:
            meta = os.fstat(descriptor)
            if not stat.S_ISFIFO(meta.st_mode) \
                    or meta.st_uid != os.geteuid() \
                    or stat.S_IMODE(meta.st_mode) != 0o600:
                raise RuntimeError(
                    "wifi unavailable: network broker boundary "
                    "is not private")
            if os.write(descriptor, b"request\n") != 8:
                raise RuntimeError("wifi: short write to network broker")
        finally:
            os.close(descriptor)
        deadline = time.monotonic() + timeout
        while time.monotonic() < deadline:
            try:
                text = response.read_text(
                    encoding="utf-8", errors="replace")[:512]
            except OSError:
                text = ""
            fields = text.strip().split("\t")
            if len(fields) == 4 and fields[0] == lines[0]:
                _, outcome, iface, detail = fields
                if outcome != "ok":
                    raise RuntimeError(
                        f"wifi {action} failed: {detail or 'connect-failed'}"
                        + (f" (iface {iface})" if iface else ""))
                return {"action": action, "ssid": ssid if action == "connect"
                        else None, "interface": iface or None,
                        "detail": detail, "primary_ip": primary_ipv4(),
                        "mdns_name": MDNS_NAME}
            time.sleep(0.1)
        raise RuntimeError(
            f"wifi {action} timed out after {timeout:g}s waiting for "
            "the network broker (it may still finish; check "
            "network_status)")
    finally:
        for path in (tmp, request):
            try:
                path.unlink()
            except OSError:
                pass


# --- update_status: detailed, allowlisted, redacted ---
_UPDATE_STATE_FIELDS = (
    "sourceSha", "deliveryNumber", "runtimeSurfaceSha", "targetSha",
    "status", "phase", "applyMode", "updateTransport", "attemptId",
    "bootRefreshRequired", "baseUpdatePhase", "baseUpdateSha",
    "checkedAt", "lastAppliedSha", "lastAppliedAt", "stagedReleaseSha",
    "lastApplyDurationSeconds", "lastStageDurationSeconds",
    "rejectedSha", "lastError", "baseResolution")
_REMOTE_CHECK_REASONS = frozenset((
    "dns", "tls", "repository-not-found", "rate-limited", "auth",
    "http-error", "timeout", "connectivity", "transport",
    "runtime-unavailable", "disk-full", "unknown"))


def _read_small(path, limit=512):
    try:
        return Path(path).read_text(
            encoding="utf-8", errors="replace")[:limit].strip() or None
    except OSError:
        return None


def _file_age(path, now):
    try:
        return round(now - Path(path).stat().st_mtime, 1)
    except OSError:
        return None


def tool_update_status(args):
    now = time.time()
    state = None
    try:
        raw = json.loads((UPDATE_RUN_DIR / "state.json").read_text(
            encoding="utf-8")[:65536])
        if isinstance(raw, dict):
            state = {k: raw[k] for k in _UPDATE_STATE_FIELDS if k in raw}
            if isinstance(state.get("lastError"), str):
                state["lastError"] = redact_secrets(state["lastError"])[:300]
    except (OSError, ValueError):
        state = None
    remote_reason = None
    last_error = (state or {}).get("lastError") or ""
    if isinstance(last_error, str) and last_error.startswith("remote-check-"):
        candidate = last_error[len("remote-check-"):]
        if candidate in _REMOTE_CHECK_REASONS:
            remote_reason = candidate
    if remote_reason is None:
        receipt = _read_small(
            STATE_DIR / "native-state" / "remote-check-last.tsv")
        fields = (receipt or "").split("\t")
        if len(fields) >= 2 and fields[0] == "ordax.remote-check-failure/1" \
                and fields[1] in _REMOTE_CHECK_REASONS:
            remote_reason = fields[1]
    history = []
    limit = min(max(int(args.get("history_limit", 5)), 0), 50)
    try:
        lines = (STATE_DIR / "native-state" / "update-history.tsv") \
            .read_text(encoding="utf-8", errors="replace") \
            .splitlines()[-limit:] if limit else []
    except OSError:
        lines = []
    for line in lines:
        fields = line.split("\t")
        if len(fields) == 7:
            history.append({
                "delivery": fields[0], "applied_at": fields[1],
                "sha": fields[2], "apply_mode": fields[3],
                "result": fields[4],
                "apply_seconds": fields[5], "stage_seconds": fields[6]})
    manual = _read_small(UPDATE_RUN_DIR / "manual-check-request", 64)
    checkout_head = None
    head = _run(["git", "-C", WORKTREE, "rev-parse", "HEAD"], timeout=15)
    if head["exit_code"] == 0:
        checkout_head = head["output"].strip()
    return {
        "state": state,
        "state_age_seconds": _file_age(UPDATE_RUN_DIR / "state.json", now),
        "checkout_head": checkout_head,
        "current_commit": _read_small(STATE_DIR / "current-commit", 64),
        "previous_commit": _read_small(STATE_DIR / "previous-commit", 64),
        "pinned_commit": _read_small(STATE_DIR / "pinned-commit", 64),
        "rejected_commit": _read_small(STATE_DIR / "rejected-commit", 64),
        "healthy_sha": _read_small(UPDATE_RUN_DIR / "healthy-sha", 64),
        "surface_health": _read_small(
            UPDATE_RUN_DIR / "surface-health-state", 200),
        "manual_check_pending": manual is not None,
        "manual_check_action": manual,
        "supervisor_heartbeat_age_seconds": _file_age(
            UPDATE_RUN_DIR / "supervisor-heartbeat", now),
        "attempt_started_epoch": _read_small(
            UPDATE_RUN_DIR / "attempt-started-epoch", 64),
        "pull_result": _read_small(UPDATE_RUN_DIR / "pull-result", 200),
        "remote_check_reason": remote_reason,
        "history": history,
        "update_log_age_seconds": _file_age(
            UPDATE_RUN_DIR / "update.log", now),
    }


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
    "file_watch": tool_file_watch,
    "clipboard": tool_clipboard,
    "notify": tool_notify,
    "power": tool_power,
    "wifi_connect": tool_wifi_connect,
    "update_status": tool_update_status,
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
        ("logs", "Tail known logs: update, mcp_launcher, network_broker, host, http, time_sync",
         {"name": {"type": "string",
                   "enum": ["update", "mcp_launcher", "network_broker",
                            "host", "http", "time_sync"]},
          "lines": {"type": "number"}}, []),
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
        ("file_watch",
         "Watch files/dirs for changes: start, poll (optional wait), stop, list",
         {"action": {"type": "string"},
          "paths": {"type": "array", "items": {"type": "string"}},
          "id": {"type": "string"}, "recursive": {"type": "boolean"},
          "wait_seconds": {"type": "number"}}, []),
        ("clipboard",
         "System clipboard text via wl-copy/wl-paste: status, get, set, clear",
         {"action": {"type": "string"}, "text": {"type": "string"}}, []),
        ("notify",
         "Post/list/dismiss/clear Surface notifications (persistent store)",
         {"action": {"type": "string"}, "title": {"type": "string"},
          "message": {"type": "string"}, "level": {"type": "string"},
          "source_id": {"type": "string"}, "id": {"type": "string"},
          "limit": {"type": "number"},
          "unread_only": {"type": "boolean"}}, []),
        ("power",
         "Power status (suspend/hibernate capability, battery) or suspend/hibernate",
         {"action": {"type": "string"}}, []),
        ("wifi_connect",
         "Connect/reconnect/disconnect/forget Wi-Fi via the network broker (password never logged)",
         {"action": {"type": "string"}, "ssid": {"type": "string"},
          "password": {"type": "string"},
          "timeout_seconds": {"type": "number"}}, []),
        ("update_status",
         "Detailed update status: state, SHAs, health, remote-check reason, history",
         {"history_limit": {"type": "number"}}, []),
    ]
]


SUPPORTED_PROTOCOLS = ("2025-03-26", "2024-11-05")

_TOOL_SCHEMAS = {tool["name"]: tool["inputSchema"] for tool in TOOL_DEFS}


def _validate_arguments(name: str, arguments: dict):
    """The advertised schema is the contract, enforced before dispatch.

    Without this the schema was decoration: write_text_file without
    the required content truncated the file and reported ok, a typo'd
    argument name silently fell back to defaults, and wrong types were
    coerced by str()/truthiness inside handlers. LAN and relay both
    land in execute(), so one validator covers both transports.
    Returns an error string, or None when the call is well-formed.
    """
    schema = _TOOL_SCHEMAS[name]
    properties = schema["properties"]
    for required in schema["required"]:
        if required not in arguments:
            if name == "click" and required in ("x", "y"):
                # Same deferral as the type check below: a missing
                # coordinate is named by tool_click's own validation.
                continue
            return (f"invalid arguments for {name}: "
                    f"{required} is required")
    for key, value in arguments.items():
        spec = properties.get(key)
        if spec is None:
            return (f"invalid arguments for {name}: "
                    f"unknown argument {key!r}")
        if name == "click" and key in ("x", "y", "button"):
            # tool_click validates coordinates/button itself, before any
            # tool lookup, with its named caller errors ("click x must be
            # an integer between 0 and 100000..."): the generic number
            # check would pre-empt those with a vaguer message and let
            # NaN/inf/range cases fall to a different contract than the
            # one the click tool advertises and tests pin.
            continue
        kind = spec["type"]
        if kind == "string":
            valid = isinstance(value, str)
        elif kind == "number":
            valid = isinstance(value, (int, float)) \
                and not isinstance(value, bool) \
                and value == value and abs(value) != float("inf")
        elif kind == "boolean":
            valid = isinstance(value, bool)
        elif kind == "array":
            valid = isinstance(value, list) and all(
                isinstance(item, str) for item in value)
        else:
            valid = True
        if not valid:
            return (f"invalid arguments for {name}: {key} must be "
                    f"{kind}, got {type(value).__name__}")
        if "enum" in spec and value not in spec["enum"]:
            return (f"invalid arguments for {name}: {key} must be one "
                    f"of {', '.join(spec['enum'])}")
    return None


def execute(task: dict) -> dict:
    name = task.get("tool", "")
    fn = TOOLS.get(name)
    if fn is None:
        return {"ok": False, "error": f"unknown tool: {name}"}
    arguments = task.get("arguments")
    if arguments is None:
        arguments = {}
    if not isinstance(arguments, dict):
        return {"ok": False, "error":
                f"invalid arguments for {name}: expected an object"}
    invalid = _validate_arguments(name, arguments)
    if invalid:
        return {"ok": False, "error": invalid}
    try:
        return {"ok": True, "result": fn(arguments)}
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
    params = rpc.get("params")
    if params is None:
        params = {}
    if not isinstance(params, dict):
        return 400, {"jsonrpc": "2.0", "id": rpc_id,
                     "error": {"code": -32602,
                               "message": "params must be an object"}}
    if method == "initialize":
        # Negotiate, never echo an unsupported client version (relay
        # parity: tools/mcp-relay/worker.mjs SUPPORTED_PROTOCOLS).
        asked = params.get("protocolVersion")
        return reply({
            "protocolVersion": asked if asked in SUPPORTED_PROTOCOLS
            else SUPPORTED_PROTOCOLS[0],
            "capabilities": {"tools": {}},
            "serverInfo": {"name": "ordax-stick-mcp", "version": "1.0.0"},
        })
    # Notifications carry no id and must never be answered (JSON-RPC).
    if isinstance(method, str) and method.startswith("notifications/") \
            and "id" not in rpc:
        return 202, None
    if method == "ping":
        return reply({})
    if method == "tools/list":
        return reply({"tools": TOOL_DEFS})
    if method == "tools/call":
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


# --- LAN transport security: derived key + TLS with a pinned cert ---
# The master key is the relay credential and must never cross the LAN,
# where a passive sniffer (shared-PSK Wi-Fi, public network, ARP spoof)
# or an mDNS-spoofed fake ordax.local could harvest it and reuse it
# against the relay from anywhere. The LAN bearer is therefore a
# domain-separated HMAC derivative: leaking it grants LAN access only,
# never the relay, and it is computable by the owner's PC from the
# master key it already holds (zero typing on the notebook).
def derive_lan_key(master_key: str) -> str:
    return hmac.new(master_key.encode("utf-8"), LAN_DERIVATION_LABEL,
                    hashlib.sha256).hexdigest()


def _openssl_bin():
    override = os.environ.get("ORDAX_OPENSSL_BIN", "").strip()
    if override:
        return override if os.access(override, os.X_OK) else None
    return shutil.which("openssl") or (
        "/usr/bin/openssl" if os.access("/usr/bin/openssl", os.X_OK)
        else None)


def _pem_der(pem: bytes) -> bytes:
    body = b"".join(line.strip() for line in pem.splitlines()
                    if line.strip() and not line.startswith(b"-----"))
    return base64.b64decode(body)


_TLS_IDENTITY_CACHE = {}
_LAN_BOUND_STATUS = None  # what the bound server actually serves
_ENSURE_TLS_LOCK = threading.Lock()


def _tls_identity(cert_path: Path):
    """Public identity of the LAN cert: fingerprint + SPKI pin.

    Both are safe to publish (network_status, mDNS TXT, logs); pinning
    either on the client is what defeats a spoofed ordax.local.
    """
    try:
        stat = cert_path.stat()
        cache_key = (str(cert_path), stat.st_mtime_ns, stat.st_size)
    except OSError:
        return None
    cached = _TLS_IDENTITY_CACHE.get("value")
    if cached and cached[0] == cache_key:
        return cached[1]
    try:
        der = _pem_der(cert_path.read_bytes())
    except (OSError, ValueError):
        return None
    identity = {"fingerprint_sha256": hashlib.sha256(der).hexdigest(),
                "spki_pin_sha256": None}
    openssl = _openssl_bin()
    if openssl:
        try:
            done = subprocess.run(
                [openssl, "x509", "-in", str(cert_path), "-pubkey",
                 "-noout"],
                capture_output=True, timeout=10, env=_clean_env())
        except (OSError, subprocess.TimeoutExpired):
            done = None
        if done is not None:
            if done.returncode == 0 and done.stdout:
                try:
                    spki = _pem_der(done.stdout)
                    identity["spki_pin_sha256"] = base64.b64encode(
                        hashlib.sha256(spki).digest()).decode()
                except ValueError:
                    pass
    # Never cache an incomplete identity: openssl missing on the first
    # read would pin spki=None until the cert file changes.
    if identity["spki_pin_sha256"] is not None:
        _TLS_IDENTITY_CACHE["value"] = (cache_key, identity)
    return identity


def _existing_tls_identity():
    # Once the LAN server is bound, its captured identity is the only
    # truth: the cert on disk may since have been regenerated, and
    # advertising that fingerprint would send clients to pin a cert
    # the server does not serve.
    if _LAN_BOUND_STATUS is not None:
        if not _LAN_BOUND_STATUS["enabled"]:
            return None
        return {"fingerprint_sha256":
                _LAN_BOUND_STATUS["fingerprint_sha256"],
                "spki_pin_sha256": _LAN_BOUND_STATUS["spki_pin_sha256"]}
    if os.environ.get("ORDAX_MCP_LAN_TLS", "").strip().lower() in \
            ("off", "0", "false", "no"):
        return None
    return _tls_identity(LAN_TLS_DIR / "cert.pem")


def _load_tls_context(cert_path: Path, key_path: Path):
    context = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
    context.minimum_version = ssl.TLSVersion.TLSv1_2
    context.load_cert_chain(cert_path, key_path)
    return context


def _cert_expired(openssl, cert_path: Path) -> bool:
    try:
        done = subprocess.run(
            [openssl, "x509", "-in", str(cert_path), "-checkend", "0",
             "-noout"], capture_output=True, timeout=10, env=_clean_env())
    except (OSError, subprocess.TimeoutExpired):
        # TimeoutExpired is not OSError: uncaught it escaped the
        # fail-soft paths and killed main() before the relay started.
        return True
    return done.returncode != 0


def _ensure_lan_tls_locked():
    """(SSLContext, identity, error): persistent self-signed EC cert.

    Generated once into state/ordax/mcp/lan-tls/ (0700 dir, 0600 key)
    with the openssl binary from the graphical runtime -- no custom
    crypto, no typing. A corrupt/mismatched/expired pair is regenerated
    (the fingerprint changes; clients re-pin from network_status).
    Failure is named, never fatal: the caller falls back to plain HTTP
    with the derived key only.
    """
    if os.environ.get("ORDAX_MCP_LAN_TLS", "").strip().lower() in \
            ("off", "0", "false", "no"):
        return None, None, "disabled-by-env"
    openssl = _openssl_bin()
    if not openssl:
        return None, None, "openssl-binary-missing"
    cert_path = LAN_TLS_DIR / "cert.pem"
    key_path = LAN_TLS_DIR / "key.pem"
    try:
        LAN_TLS_DIR.mkdir(parents=True, exist_ok=True, mode=0o700)
        os.chmod(LAN_TLS_DIR, 0o700)
        if cert_path.exists() and key_path.exists():
            os.chmod(key_path, 0o600)
            if not _cert_expired(openssl, cert_path):
                context = _load_tls_context(cert_path, key_path)
                return context, _tls_identity(cert_path), None
    except (OSError, ssl.SSLError):
        pass  # fall through to regeneration
    suffix = f".tmp{os.getpid()}-{threading.get_ident()}"
    tmp_cert = LAN_TLS_DIR / ("cert.pem" + suffix)
    tmp_key = LAN_TLS_DIR / ("key.pem" + suffix)
    try:
        done = subprocess.run(
            [openssl, "req", "-x509", "-newkey", "ec",
             "-pkeyopt", "ec_paramgen_curve:P-256", "-nodes",
             "-keyout", str(tmp_key), "-out", str(tmp_cert),
             "-days", "3650", "-subj", "/CN=ordax.local",
             "-addext",
             "subjectAltName=DNS:ordax.local,DNS:localhost,IP:127.0.0.1"],
            capture_output=True, timeout=20, env=_clean_env())
        if done.returncode != 0:
            return None, None, "cert-generation-failed"
        os.chmod(tmp_key, 0o600)
        os.chmod(tmp_cert, 0o644)
        context = _load_tls_context(tmp_cert, tmp_key)  # prove pair first
        os.replace(tmp_key, key_path)
        os.replace(tmp_cert, cert_path)
        return context, _tls_identity(cert_path), None
    except (OSError, ssl.SSLError, subprocess.TimeoutExpired):
        return None, None, "cert-generation-failed"
    finally:
        for tmp in (tmp_cert, tmp_key):
            try:
                tmp.unlink()
            except OSError:
                pass


def ensure_lan_tls():
    # Serialized: concurrent regeneration (network_status via relay +
    # LAN) raced on shared tmp names and returned divergent
    # fingerprints for the same cert.
    with _ENSURE_TLS_LOCK:
        return _ensure_lan_tls_locked()


def lan_tls_status():
    """TLS state for network_status. Once bound, reports what the
    server actually serves; before that, ensures the cert so the
    owner can pin the fingerprint over the trusted relay."""
    if _LAN_BOUND_STATUS is not None:
        return dict(_LAN_BOUND_STATUS)
    _context, identity, error = ensure_lan_tls()
    return {"enabled": identity is not None,
            "fingerprint_sha256": (identity or {}).get(
                "fingerprint_sha256"),
            "spki_pin_sha256": (identity or {}).get("spki_pin_sha256"),
            "error": error}



class _LanHandler(BaseHTTPRequestHandler):
    # Per-recv/send socket timeout: a stalled client cannot hold a thread,
    # while a long terminal_exec is unaffected (no socket op while it runs).
    timeout = LAN_SOCKET_TIMEOUT
    server_version = "ordax-stick-mcp/1"
    sys_version = ""  # do not advertise the Python version pre-auth

    def handle_one_request(self):
        # Total deadline for request line + headers: the per-recv
        # timeout alone lets a slowloris hold a connection slot
        # forever at 1 byte per timeout window. The timer is
        # cancelled once headers are parsed, so long tool execution
        # is unaffected.
        self._header_deadline = threading.Timer(
            15, self._drop_connection)
        self._header_deadline.daemon = True
        self._header_deadline.start()
        try:
            super().handle_one_request()
        finally:
            self._header_deadline.cancel()

    def parse_request(self):
        parsed = super().parse_request()
        deadline = getattr(self, "_header_deadline", None)
        if deadline is not None:
            deadline.cancel()
        return parsed

    def _drop_connection(self):
        try:
            self.connection.shutdown(socket.SHUT_RDWR)
        except OSError:
            pass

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
            if body and self.command != "HEAD":
                self.wfile.write(body)
        except OSError:
            pass
        # Path is attacker-controlled: strip control/escape bytes and cap
        # it so a request cannot forge log lines or terminal escapes.
        safe_path = re.sub(r"[^\x21-\x7e]", "?", self.path)[:200]
        print(f"ordax-mcp-agent: lan {self.client_address[0]} "
              f"{self.command} {safe_path} -> {status}", flush=True)

    def _authorized(self) -> bool:
        header = self.headers.get("Authorization", "")
        scheme, _, presented = header.partition(" ")
        if scheme.lower() != "bearer" or not presented.strip():
            return False
        # Bytes compare: compare_digest(str, str) raises TypeError on
        # non-ASCII header bytes, which would crash the handler thread.
        # Only the derived LAN key is accepted, never the master key.
        return hmac.compare_digest(
            presented.strip().encode("utf-8", "replace"),
            self.server.lan_key.encode("utf-8"))

    def _auth_blocked(self) -> bool:
        now = time.monotonic()
        with self.server.auth_lock:
            known = self.server.auth_failures.get(self.client_address[0])
            if not known:
                # Never create an entry just for asking: rotating
                # source IPs (trivial on IPv6) grew the dict forever.
                self.server.auth_failures.pop(self.client_address[0], None)
                return False
            fails = [t for t in known
                     if now - t < LAN_AUTH_FAIL_WINDOW]
            if fails:
                self.server.auth_failures[self.client_address[0]] = fails
            else:
                self.server.auth_failures.pop(self.client_address[0], None)
            return len(fails) >= LAN_AUTH_FAIL_LIMIT

    def _record_auth_failure(self):
        now = time.monotonic()
        with self.server.auth_lock:
            failures = self.server.auth_failures
            if self.client_address[0] not in failures \
                    and len(failures) >= 4096:
                # Bounded memory under address rotation: sweep expired
                # entries, then evict the oldest if still full.
                for ip in [ip for ip, ts in failures.items()
                           if not ts or now - ts[-1]
                           >= LAN_AUTH_FAIL_WINDOW]:
                    failures.pop(ip, None)
                while len(failures) >= 4096:
                    failures.pop(next(iter(failures)), None)
            failures.setdefault(
                self.client_address[0], []).append(now)
        time.sleep(LAN_AUTH_FAIL_DELAY)

    def _gate(self) -> bool:
        """True when the request may proceed; sends 401/429 otherwise."""
        if self._auth_blocked():
            self._send(429, {"error": "too many auth failures"})
            return False
        if not self._authorized():
            self._record_auth_failure()
            self._send(401, {"error": "unauthorized"})
            return False
        with self.server.auth_lock:
            self.server.auth_failures.pop(self.client_address[0], None)
        return True

    def do_POST(self):
        if not self._gate():
            return
        if self.path != "/mcp":
            return self._send(404, {"error": "not found"})
        if not self.server.request_slots.acquire(blocking=False):
            return self._send(503, {"error": "busy"})
        try:
            # Ambiguous framing is refused, never guessed: duplicate
            # Content-Length (even identical), any Transfer-Encoding
            # header (even empty), or a non-canonical length value
            # (int() would accept "4_0", "+40", " 40").
            lengths = self.headers.get_all("Content-Length") or []
            if len(lengths) > 1 or \
                    self.headers.get_all("Transfer-Encoding"):
                return self._send(400, {"error": "bad request framing"})
            if not lengths:
                return self._send(411, {"error": "content-length required"})
            if not re.fullmatch(r"[0-9]+", lengths[0].strip()):
                return self._send(400, {"error": "bad request framing"})
            length = int(lengths[0])
            if length > LAN_MAX_REQUEST:
                return self._send(413, {"error": "request too large"})
            # Total body deadline, same slowloris reasoning as headers.
            body_deadline = threading.Timer(60, self._drop_connection)
            body_deadline.daemon = True
            body_deadline.start()
            try:
                raw = self.rfile.read(length)
            except OSError:
                return  # client went away mid-body; nothing to answer
            finally:
                body_deadline.cancel()
            if len(raw) < length:
                return  # truncated body; nothing trustworthy to answer
            try:
                rpc = json.loads(raw) if raw else None
            except (ValueError, RecursionError):
                rpc = None
            status, payload = handle_mcp_rpc(rpc)
            self._send(status, payload)
        finally:
            self.server.request_slots.release()

    def _method_not_allowed(self):
        if not self._gate():
            return
        self._send(405, {"error": "method not allowed"})

    do_GET = _method_not_allowed
    do_PUT = _method_not_allowed
    do_DELETE = _method_not_allowed
    do_HEAD = _method_not_allowed
    do_OPTIONS = _method_not_allowed
    do_PATCH = _method_not_allowed
    do_TRACE = _method_not_allowed


class _LanServer(ThreadingHTTPServer):
    daemon_threads = True
    request_queue_size = 64  # backlog above the 16 connection slots

    def process_request(self, request, client_address):
        # Bound accepted sockets too, not just executing requests: an
        # unauthenticated flood must not spawn unbounded threads.
        if not self.connection_slots.acquire(blocking=False):
            try:
                request.shutdown(socket.SHUT_RDWR)
            except OSError:
                pass
            request.close()
            return
        super().process_request(request, client_address)

    def process_request_thread(self, request, client_address):
        try:
            context = getattr(self, "tls_context", None)
            if context is not None:
                # Handshake here, in the worker thread with a short
                # timeout -- never in accept(). Wrapping the listening
                # socket made one silent TCP client block every LAN
                # client indefinitely, unauthenticated.
                request.settimeout(10)
                request = context.wrap_socket(request, server_side=True)
                request.settimeout(LAN_SOCKET_TIMEOUT)
            super().process_request_thread(request, client_address)
        except (OSError, ssl.SSLError):
            print(f"ordax-mcp-agent: lan connection from "
                  f"{client_address[0]} dropped", flush=True)
            try:
                request.close()
            except OSError:
                pass
        finally:
            self.connection_slots.release()

    def handle_error(self, request, client_address):
        # TLS handshake failures / vanished clients: one sanitized line,
        # never a traceback an attacker can spam into the log.
        print(f"ordax-mcp-agent: lan connection from "
              f"{client_address[0]} dropped", flush=True)

    def server_close(self):
        twin = getattr(self, "ipv6_server", None)
        if twin is not None:
            self.ipv6_server = None
            twin.shutdown()
            twin.server_close()
        super().server_close()


class _LanServerV6(_LanServer):
    address_family = socket.AF_INET6

    def server_bind(self):
        # V6-only: the IPv4 twin owns 0.0.0.0 on the same port.
        self.socket.setsockopt(socket.IPPROTO_IPV6, socket.IPV6_V6ONLY, 1)
        super().server_bind()


def _bind_lan(master_key, host, port, shared=None, use_tls=True):
    """One bound LAN server (v4 or v6) sharing auth/slots/TLS state."""
    if shared is None:
        context, identity, error = \
            ensure_lan_tls() if use_tls else (None, None, "disabled-by-caller")
        shared = {
            "lan_key": derive_lan_key(master_key),
            "request_slots": threading.BoundedSemaphore(LAN_MAX_CONCURRENT),
            "connection_slots": threading.BoundedSemaphore(
                LAN_MAX_CONNECTIONS),
            "auth_failures": {},
            "auth_lock": threading.Lock(),
            "tls_context": context,
            "tls_identity": identity,
            "tls_error": error,
        }
    cls = _LanServerV6 if ":" in host else _LanServer
    server = cls((host, port), _LanHandler)
    for name, value in shared.items():
        setattr(server, name, value)
    server.ipv6_server = None
    # Listening socket stays plain; process_request_thread wraps each
    # accepted connection (handshake off the accept loop).
    return server, shared


def make_lan_server(key: str, host: str = "0.0.0.0",
                    port: int = LAN_PORT,
                    use_tls: bool = True) -> ThreadingHTTPServer:
    server, _shared = _bind_lan(key, host, port, use_tls=use_tls)
    return server


def start_lan_server(key: str, host: str = "0.0.0.0",
                     port: int = LAN_PORT, use_tls: bool = True):
    """Start the LAN MCP server in a daemon thread, fail-soft.

    A busy port or any bind error must never take down the agent or the
    relay long-poll: log it and return None. The default all-interfaces
    bind also tries an IPv6 twin on the same port (the network panel
    advertises the IPv6 address), sharing auth, slots and TLS state;
    either family alone is enough to serve.
    """
    global _LAN_BOUND_STATUS
    server = None
    shared = None
    try:
        server, shared = _bind_lan(key, host, port, use_tls=use_tls)
    except Exception as exc:  # fail-soft: relay must survive any LAN error
        print(f"ordax-mcp-agent: lan server not started "
              f"({host}:{port}): {exc}; relay continues", flush=True)
        if host != "0.0.0.0":
            return None
    if host == "0.0.0.0":
        v6_port = server.server_address[1] if server else port
        try:
            twin, shared = _bind_lan(key, "::", v6_port, shared=shared,
                                     use_tls=use_tls)
            threading.Thread(target=twin.serve_forever,
                             name="ordax-mcp-lan-v6", daemon=True).start()
            if server is None:
                server = twin
            else:
                server.ipv6_server = twin
            print(f"ordax-mcp-agent: lan mcp listening on "
                  f"[::]:{v6_port} (ipv6)", flush=True)
        except Exception as exc:
            print(f"ordax-mcp-agent: lan ipv6 not started: {exc}",
                  flush=True)
    if server is None:
        _LAN_BOUND_STATUS = {"enabled": False,
                             "fingerprint_sha256": None,
                             "spki_pin_sha256": None,
                             "error": "lan-server-not-started"}
        return None
    identity = shared["tls_identity"] if shared else None
    _LAN_BOUND_STATUS = {
        "enabled": identity is not None,
        "fingerprint_sha256": (identity or {}).get("fingerprint_sha256"),
        "spki_pin_sha256": (identity or {}).get("spki_pin_sha256"),
        "error": None if identity else
        (shared["tls_error"] if shared else "lan-server-not-started"),
    }
    threading.Thread(target=server.serve_forever,
                     name="ordax-mcp-lan", daemon=True).start()
    scheme = "https" if shared["tls_identity"] else "http"
    print(f"ordax-mcp-agent: lan mcp listening on "
          f"{scheme}://{host}:{server.server_address[1]} "
          f"(derived-key bearer auth required)", flush=True)
    if shared["tls_identity"]:
        print("ordax-mcp-agent: lan tls fingerprint sha256="
              + shared["tls_identity"]["fingerprint_sha256"], flush=True)
    else:
        print(f"ordax-mcp-agent: WARNING lan tls unavailable "
              f"({shared['tls_error']}); plain HTTP with derived key "
              f"only, master key never accepted on LAN", flush=True)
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


_PENDING_RESULT = None  # executed result whose delivery is unconfirmed


def poll_once(key: str) -> bool:
    """One long-poll round. Returns True if a task ran.

    Result delivery is retried and piggybacked: the result endpoint
    is idempotent by task id, so reposting is safe, while losing the
    only copy after executing a non-idempotent tool invites the
    client to retry the tool itself. An unconfirmed result rides
    the next poll body until the relay acknowledges it.
    """
    global _PENDING_RESULT
    payload = {"info": tool_system_info({})}
    if _PENDING_RESULT is not None:
        payload["result"] = _PENDING_RESULT
    status, data = _post("/agent/poll", key, payload, POLL_TIMEOUT)
    if status == 200 and data.get("result_ack"):
        _PENDING_RESULT = None
    task = data.get("task") if status == 200 else None
    if not task:
        return False
    result = {"id": task["id"], **execute(task)}
    _PENDING_RESULT = result
    for attempt in range(3):
        try:
            status, data = _post("/agent/result", key, result, 30)
        except Exception:
            status, data = 0, {}
        if status == 200 and data.get("ok"):
            _PENDING_RESULT = None
            break
        if status == 410:
            # Relay no longer waits for this id (timed out / restarted):
            # retrying cannot resurrect the call.
            _PENDING_RESULT = None
            break
        if attempt < 2:
            time.sleep(1 + attempt)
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
