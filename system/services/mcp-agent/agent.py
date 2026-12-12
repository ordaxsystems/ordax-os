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
import shutil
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


def load_key():
    """Pre-provisioned key only. Absent/short key -> None (agent off)."""
    try:
        key = KEY_FILE.read_text(encoding="utf-8").strip()
    except OSError:
        return None
    return key if len(key) >= 32 else None


def _run(argv, timeout=120, cwd=None):
    try:
        done = subprocess.run(
            argv, capture_output=True, text=True, timeout=timeout, cwd=cwd
        )
        out = (done.stdout or "") + (done.stderr or "")
        return {"exit_code": done.returncode, "output": out[-MAX_OUTPUT:]}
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
    log_dir.mkdir(parents=True, exist_ok=True)
    with _BG_LOCK:
        _BG_SEQ[0] += 1
        proc_id = f"p{_BG_SEQ[0]}-{int(time.time())}"
    log_path = log_dir / f"{proc_id}.log"
    log_fh = log_path.open("ab")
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
    snap.update({"output": data.decode("utf-8", "replace"),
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
    ip_bin = "/sbin/ip" if os.access("/sbin/ip", os.X_OK) else shutil.which("ip")
    result = {"addresses": None, "routes": None, "wifi": None}
    if ip_bin:
        for key, argv in (("addresses", [ip_bin, "-j", "addr", "show"]),
                          ("routes", [ip_bin, "-j", "route", "show"])):
            out = _run(argv, timeout=10)
            if out["exit_code"] == 0:
                try:
                    result[key] = json.loads(out["output"])
                    continue
                except ValueError:
                    pass
            plain = _run(argv[:-2] + argv[-2:], timeout=10)
            result[key] = plain["output"][-4000:]
    wpa_cli = shutil.which("wpa_cli") or (
        "/usr/sbin/wpa_cli" if os.access("/usr/sbin/wpa_cli", os.X_OK) else None)
    ctrl = Path("/run/ordax-wpa-supplicant")
    if wpa_cli and ctrl.is_dir():
        wifi = {}
        for sock in sorted(ctrl.iterdir()):
            out = _run([wpa_cli, "-p", str(ctrl), "-i", sock.name, "status"],
                       timeout=5)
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


LOG_FILES = {
    "update": UPDATE_RUN_DIR / "update.log",
    "mcp_launcher": MCP_DIR / "launcher.log",
    "network_broker": Path("/run/ordax-surface/network-broker.log"),
    "host": Path("/run/ordax-surface/host.log"),
    "http": Path("/run/ordax-surface/http.log"),
    "time_sync": Path("/run/ordax-surface/time-sync.log"),
}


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
            data = path.read_bytes()[-262_144:]
            text = data.decode("utf-8", "replace")
            out[log_name] = {"path": str(path),
                             "tail": "\n".join(text.splitlines()[-lines:])}
        except OSError as exc:
            out[log_name] = {"path": str(path), "tail": None,
                             "error": str(exc)}
    return out


TOOLS = {
    "system_info": tool_system_info,
    "terminal_exec": tool_terminal_exec,
    "list_directory": tool_list_directory,
    "read_text_file": tool_read_text_file,
    "write_text_file": tool_write_text_file,
    "process_list": tool_process_list,
    "git_status": tool_git_status,
    "screenshot": tool_screenshot,
    "process_start": tool_process_start,
    "process_log": tool_process_log,
    "process_kill": tool_process_kill,
    "restart_surface": tool_restart_surface,
    "update_now": tool_update_now,
    "network_status": tool_network_status,
    "logs": tool_logs,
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
