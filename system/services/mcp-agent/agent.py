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
LAN_MAX_REQUEST = 1_048_576  # 1 MiB request body cap on the LAN server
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
    data = path.read_bytes()[:MAX_OUTPUT]
    return {"path": str(path), "content": data.decode("utf-8", "replace")}


def tool_write_text_file(args):
    path = Path(str(args["path"]))
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(str(args.get("content", "")), encoding="utf-8")
    return {"path": str(path), "bytes": path.stat().st_size}


def tool_process_list(_args):
    return _run(["ps", "aux"], timeout=15)


def tool_git_status(_args):
    return _run(["git", "-C", WORKTREE, "status", "--porcelain=v1", "-b"], timeout=30)


def tool_screenshot(_args):
    # grim lives in the graphical runtime chroot, not the host rootfs; try
    # it and report honestly instead of faking an image.
    for argv in (["grim", "-"], ["/usr/bin/grim", "-"]):
        try:
            done = subprocess.run(argv, capture_output=True, timeout=15)
        except OSError:
            continue
        if done.returncode == 0 and done.stdout:
            return {
                "png_base64": base64.b64encode(done.stdout).decode(),
                "bytes": len(done.stdout),
            }
    raise RuntimeError("screenshot unavailable: grim not present on host rootfs")


TOOLS = {
    "system_info": tool_system_info,
    "terminal_exec": tool_terminal_exec,
    "list_directory": tool_list_directory,
    "read_text_file": tool_read_text_file,
    "write_text_file": tool_write_text_file,
    "process_list": tool_process_list,
    "git_status": tool_git_status,
    "screenshot": tool_screenshot,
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
        ("read_text_file", "Read a text file on the stick",
         {"path": {"type": "string"}}, ["path"]),
        ("write_text_file", "Write a text file on the stick",
         {"path": {"type": "string"}, "content": {"type": "string"}},
         ["path", "content"]),
        ("process_list", "List processes on the stick", {}, []),
        ("git_status", "git status of the OrdaX checkout on the stick",
         {}, []),
        ("screenshot", "Screenshot PNG base64 if grim exists on the host",
         {}, []),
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
