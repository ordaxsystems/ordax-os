#!/usr/bin/env python3
"""OrdaX stick MCP agent: outbound long-poll to the relay, no inbound port.

Owner tool, not a product surface: it starts with the Surface session,
reads its pre-provisioned key from /state/ordax/mcp/key (seeded into the
image from the ORDAX_STICK_MCP_KEY build secret, 0600) and never blocks
boot. No key in the image = agent stays off. The owner types nothing.
"""
from __future__ import annotations

import base64
import hashlib
import json
import os
import platform
import subprocess
import sys
import time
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


def execute(task: dict) -> dict:
    name = task.get("tool", "")
    fn = TOOLS.get(name)
    if fn is None:
        return {"ok": False, "error": f"unknown tool: {name}"}
    try:
        return {"ok": True, "result": fn(task.get("arguments") or {})}
    except Exception as exc:  # tool errors go back, agent stays alive
        return {"ok": False, "error": f"{type(exc).__name__}: {exc}"}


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
