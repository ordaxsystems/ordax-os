#!/usr/bin/env python3
"""Link from the Owner Development USB to the owner's Forge account.

The owner pairs this computer once, with a single-use code typed on it (see
system/surface/runtime/owner_remote_access.py). From then on this process
keeps one outbound TLS WebSocket to the Forge relay and answers the machine
tools the owner's AIs call by device name: no port is opened here and no
credential ever ships in the image.

It speaks the Forge device protocol (services/agent in the Forge repository)
with the standard library only, because the stick has neither Node nor npm. It
runs inside the graphical runtime, where Python exists, and acts on the host:
commands through a chroot into PID 1's root, files through the same root.
"""
from __future__ import annotations

import base64
from datetime import datetime, timezone
import hashlib
import importlib
import json
import os
from pathlib import Path
import platform
import re
import secrets
import signal
import socket
import ssl
import struct
import subprocess
import sys
import threading
import time
from urllib.parse import urlsplit
import urllib.request

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "surface/runtime"))
import owner_ask_remote  # noqa: E402
sys.path.insert(0, str(Path(__file__).resolve().parent))
import forge_files  # noqa: E402
import forge_screen  # noqa: E402

STATE = Path(os.environ.get("ORDAX_FORGE_DIR", "/ordax/state/ordax/forge"))
DEVICE_FILE = STATE / "device.json"
FROZEN_FILE = STATE / "frozen"
SCREEN_FILE = STATE / "screen"  # the owner allowed it on this computer
OWNER_TOOLS = (owner_ask_remote.TOOL, "tela.ver", "tela.mexer")
STATUS_FILE = Path(os.environ.get("ORDAX_FORGE_STATUS", "/run/ordax-forge-status.json"))
HOST_ROOT = Path(os.environ.get("ORDAX_FORGE_HOST_ROOT", "/proc/1/root"))
VERSION = "1.0.0-ordax"
STATE_SECONDS = 25  # the relay drops a link that is silent for 60 s
MAX_OUTPUT = 400_000
MAX_READ = 2 * 1024 * 1024
MAX_MESSAGE = 16 * 1024 * 1024
# Credentials of this machine: the shell can reach them, but a file tool must
# not carry them into an AI conversation by accident.
SENSITIVE = re.compile(
    r"^/(?:state|ordax/state|mnt/ordax-device/state)/ordax/(?:mcp/(?:key|github-token|lan-tls)|forge|credentials)(?:/|$)"
    r"|/etc/shadow|/\.ssh/|wpa_supplicant[^/]*\.conf$|/wifi-credentials")


class ToolError(Exception):
    def __init__(self, code: str, message: str) -> None:
        super().__init__(message)
        self.code = code


def now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="milliseconds").replace("+00:00", "Z")


def load_device() -> dict | None:
    try:
        device = json.loads(DEVICE_FILE.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    if not all(isinstance(device.get(name), str) and device[name] for name in ("relayUrl", "key", "name")):
        return None
    return device if device["relayUrl"].startswith("https://") else None


def write_status(status: str, detail: str = "") -> None:
    temporary = STATUS_FILE.with_suffix(f".{os.getpid()}")
    try:
        temporary.write_text(json.dumps({"status": status, "detail": detail, "at": now()}), encoding="utf-8")
        temporary.replace(STATUS_FILE)
    except OSError as exc:
        print(f"ordax-forge-link: status not written: {exc}", flush=True)


# ---------------------------------------------------------------- machine tools

class Machine:
    """The Forge machine tools this computer offers, on the host's own root."""

    def __init__(self, secret: str = "", relay: str = "") -> None:
        self.secret = secret
        self.relay = relay
        self.screen = forge_screen.Screen(lambda: SCREEN_FILE.exists(), stopped=lambda: FROZEN_FILE.exists())
        self.mark = importlib.import_module("owner_remote_access").machine_mark()
        self.lock = threading.Lock()
        self.inflight: set[subprocess.Popen] = set()
        self.services: dict[str, dict] = {}
        self.tools = {
            "system.info": self.system_info, "shell.run": self.shell_run,
            "fs.read": self.fs_read, "fs.write": self.fs_write,
            "fs.list": self.fs_list, "fs.stat": self.fs_stat,
            "process.start": self.process_start, "process.stop": self.process_stop,
            "process.list": self.process_list, "process.logs": self.process_logs,
            "process.list_all": self.process_list_all,
            "git.status": self.git_status, "git.log": self.git_log, "git.diff": self.git_diff,
            "artifact.push": self.artifact_push, "artifact.fetch": self.artifact_fetch,
            owner_ask_remote.TOOL: self.order_from_afar,
            "tela.ver": lambda args: self.on_screen(self.screen.look, args.get("tenho"), args.get("qualidade")),
            "tela.mexer": lambda args: self.on_screen(self.screen.touch, args),
        }

    def run(self, tool: str, args: dict, timeout_ms: int | None = None) -> object:
        handler = self.tools.get(tool)
        if handler is None:
            raise ToolError("invalid_argument", f"{tool} não existe neste computador (OrdaX USB). "
                            "Use machine_shell_run para o equivalente.")
        if FROZEN_FILE.exists():
            raise ToolError("agent_frozen", "O PARAR está ligado neste computador. "
                            "Só a pessoa libera, em Acesso remoto, no próprio OrdaX.")
        if tool in ("shell.run", "artifact.push", "artifact.fetch"):
            return handler(args, timeout_ms)
        return handler(args)

    @staticmethod
    def on_screen(action, *arguments: object) -> dict:
        try:
            return action(*arguments)
        except forge_screen.ScreenRefused as exc:
            raise ToolError("access_off", str(exc)) from None

    @staticmethod
    def order_from_afar(args: dict) -> dict:
        """What the owner asked on another device; the desktop's own rules decide."""
        try:
            return owner_ask_remote.deliver(args)
        except owner_ask_remote.RemoteRefused as exc:
            raise ToolError("invalid_argument", str(exc)) from None

    def clean(self, data: bytes) -> str:
        text = data.decode("utf-8", "replace")
        return text.replace(self.secret, "[segredo]") if self.secret else text

    def spawn(self, command: str, cwd: object = None) -> subprocess.Popen:
        if not isinstance(command, str) or not command.strip():
            raise ToolError("invalid_argument", "command obrigatório.")
        inner = 'cd -- "$1" && eval "$2"' if cwd else 'eval "$2"'
        return subprocess.Popen(
            ["/bin/busybox", "chroot", str(HOST_ROOT), "/bin/sh", "-c", inner, "sh", str(cwd or ""), command],
            stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.PIPE, start_new_session=True,
            env={"PATH": "/usr/local/bin:/usr/bin:/bin:/usr/sbin:/sbin", "HOME": "/root", "TERM": "dumb"})

    @staticmethod
    def kill(process: subprocess.Popen) -> None:
        try:
            os.killpg(process.pid, signal.SIGKILL)
        except (ProcessLookupError, PermissionError):
            pass

    def halt(self) -> int:
        with self.lock:
            running = [*self.inflight, *(entry["process"] for entry in self.services.values())]
        running = [process for process in running if process.poll() is None]
        for process in running:
            self.kill(process)
        return len(running)

    def shell_run(self, args: dict, timeout_ms: int | None = None) -> dict:
        limit = min(int(args.get("timeout_ms") or timeout_ms or 120_000), 600_000) / 1000
        started = time.monotonic()
        process = self.spawn(args.get("command"), args.get("cwd"))
        with self.lock:
            self.inflight.add(process)
        timed_out = False
        try:
            try:
                out, err = process.communicate(timeout=limit)
            except subprocess.TimeoutExpired:
                timed_out = True
                self.kill(process)
                out, err = process.communicate()
        finally:
            with self.lock:
                self.inflight.discard(process)
        code = process.returncode
        return {"code": code if code >= 0 else None, "signal": None if code >= 0 else signal.Signals(-code).name,
                "timedOut": timed_out, "ms": round((time.monotonic() - started) * 1000),
                "stdout": self.clean(out[:MAX_OUTPUT]), "stderr": self.clean(err[:MAX_OUTPUT])}

    @staticmethod
    def host_path(value: object) -> tuple[str, Path]:
        if not isinstance(value, str) or not value.startswith("/") or "\0" in value:
            raise ToolError("invalid_argument", "Use um caminho absoluto deste computador.")
        path = os.path.normpath(value)
        real = "/" + os.path.relpath(os.path.realpath(HOST_ROOT / path.lstrip("/")), HOST_ROOT)
        for candidate in (path, real):
            if SENSITIVE.search(candidate):
                raise ToolError("path_sensitive", "Caminho com credenciais deste computador: recusado.")
        return path, HOST_ROOT / path.lstrip("/")

    def fs_read(self, args: dict) -> dict:
        path, target = self.host_path(args.get("path"))
        if not target.exists():
            raise ToolError("not_found", f"Não existe: {path}")
        if not target.is_file():
            raise ToolError("invalid_argument", "Não é um arquivo comum; para pasta, use fs.list.")
        size = target.stat().st_size
        limit = min(int(args.get("max_bytes") or 512 * 1024), MAX_READ)
        with target.open("rb") as handle:
            data = handle.read(limit)
        binary = b"\0" in data[:8000]
        return {"path": path, "size": size, "truncated": size > limit, "binary": binary,
                "content": None if binary else self.clean(data),
                **({"content_base64": base64.b64encode(data).decode("ascii")} if binary else {})}

    def fs_write(self, args: dict) -> dict:
        path, target = self.host_path(args.get("path"))
        content = str(args.get("content", ""))
        target.parent.mkdir(parents=True, exist_ok=True)
        if args.get("append"):
            with target.open("a", encoding="utf-8") as handle:
                handle.write(content)
        else:
            temporary = target.with_name(f".{target.name}.forge-{secrets.token_hex(4)}")
            try:
                temporary.write_text(content, encoding="utf-8")
                if target.exists():
                    temporary.chmod(target.stat().st_mode & 0o7777)
                temporary.replace(target)
            finally:
                temporary.unlink(missing_ok=True)
        return {"path": path, "size": target.stat().st_size}

    def artifact_push(self, args: dict, timeout_ms: int | None = None) -> dict:
        path, source = self.host_path(args.get("path"))
        try:
            sent = forge_files.push(args.get("url"), self.relay, source, (timeout_ms or 300_000) / 1000, stopped=FROZEN_FILE.exists)
        except forge_files.FileRefused as exc:
            raise ToolError(exc.code, str(exc)) from None
        return {"path": path, **sent}

    def artifact_fetch(self, args: dict, timeout_ms: int | None = None) -> dict:
        asked = args.get("path")
        path, target = self.host_path(asked)

        def place(final: Path) -> str:
            return self.host_path("/" + os.path.relpath(final, HOST_ROOT))[0]

        try:
            got = forge_files.pull(args.get("url"), self.relay, target, (timeout_ms or 300_000) / 1000, name=args.get("name"),
                                   overwrite=args.get("overwrite") is True, into_folder=asked.endswith("/"), allowed=place,
                                   stopped=FROZEN_FILE.exists)
        except forge_files.FileRefused as exc:
            raise ToolError(exc.code, str(exc)) from None
        return {"path": place(got["target"]), "bytes": got["bytes"], "sha256": got["sha256"]}

    def fs_list(self, args: dict) -> dict:
        path, root = self.host_path(args.get("path"))
        if not root.is_dir():
            raise ToolError("not_found", f"Não consegui listar {path}")
        depth = max(0, min(int(args.get("depth") or 0), 3))
        entries: list[dict] = []

        def walk(directory: Path, level: int) -> None:
            for item in sorted(os.scandir(directory), key=lambda entry: entry.name):
                if len(entries) >= 2000:
                    return
                name = os.path.relpath(item.path, root)
                if item.is_dir(follow_symlinks=False):
                    entries.append({"name": name, "type": "dir"})
                    if level < depth and item.name not in (".git", "node_modules"):
                        walk(Path(item.path), level + 1)
                else:
                    entries.append({"name": name, "type": "link" if item.is_symlink() else "file",
                                    "size": item.stat(follow_symlinks=False).st_size})

        walk(root, 0)
        return {"path": path, "entries": entries, "truncated": len(entries) >= 2000}

    def fs_stat(self, args: dict) -> dict:
        path, target = self.host_path(args.get("path"))
        try:
            info = target.stat()
        except OSError:
            return {"path": path, "exists": False}
        return {"path": path, "exists": True, "type": "dir" if target.is_dir() else "file", "size": info.st_size,
                "mtime": datetime.fromtimestamp(info.st_mtime, timezone.utc).isoformat()}

    def process_start(self, args: dict) -> dict:
        name = args.get("name")
        if not isinstance(name, str) or not re.fullmatch(r"[\w.-]{1,64}", name):
            raise ToolError("invalid_argument", 'name: use letras, números, ".", "_" ou "-".')
        current = self.services.get(name)
        if current and current["process"].poll() is None:
            raise ToolError("conflict", f'Processo "{name}" já está rodando.')
        process = self.spawn(args.get("command"), args.get("cwd"))
        entry = {"process": process, "command": args["command"], "cwd": args.get("cwd"),
                 "startedAt": now(), "lines": []}
        self.services[name] = entry

        def collect(stream: object) -> None:
            for line in iter(stream.readline, b""):
                entry["lines"].append(self.clean(line).rstrip("\n"))
                del entry["lines"][:-500]
            process.wait()

        for stream in (process.stdout, process.stderr):
            threading.Thread(target=collect, args=(stream,), daemon=True).start()
        return {"name": name, "pid": process.pid}

    def service(self, args: dict) -> dict:
        entry = self.services.get(args.get("name"))
        if entry is None:
            raise ToolError("not_found", f'Processo "{args.get("name")}" não foi iniciado pelo agente.')
        return entry

    def process_stop(self, args: dict) -> dict:
        self.kill(self.service(args)["process"])
        return {"name": args["name"], "stopping": True}

    def process_list(self, _args: dict) -> list:
        return [{"name": name, "pid": entry["process"].pid, "command": entry["command"], "cwd": entry["cwd"],
                 "startedAt": entry["startedAt"], "running": entry["process"].poll() is None,
                 "exitCode": entry["process"].poll()} for name, entry in self.services.items()]

    def process_logs(self, args: dict) -> dict:
        entry = self.service(args)
        count = max(1, min(int(args.get("lines") or 100), 500))
        return {"name": args["name"], "running": entry["process"].poll() is None, "lines": entry["lines"][-count:]}

    def process_list_all(self, args: dict) -> dict:
        query = str(args.get("query") or "").lower()
        limit = max(1, min(int(args.get("limit") or 200), 1000))
        found, total = [], 0
        for entry in Path("/proc").iterdir():
            if not entry.name.isdigit():
                continue
            try:
                command = (entry / "cmdline").read_bytes().replace(b"\0", b" ").decode("utf-8", "replace").strip()
                fields = dict(line.split(":", 1) for line in (entry / "status").read_text().splitlines() if ":" in line)
            except (OSError, ValueError):
                continue
            total += 1
            name = fields.get("Name", "").strip()
            if query in f"{name} {command}".lower():
                found.append({"pid": int(entry.name), "ppid": int(fields.get("PPid", "0")), "name": name,
                              "command": command[:300], "mem_mb": round(int((fields.get("VmRSS", "0").split() or ["0"])[0]) / 1024, 1)})
        found.sort(key=lambda item: item["pid"])
        return {"total": total, "matched": len(found), "processes": found[:limit], "truncated": len(found) > limit}

    def git(self, args: dict, *arguments: str) -> dict:
        repo = args.get("repo") or "/workspace/ordax"
        self.host_path(repo)
        quoted = " ".join("'" + part.replace("'", "'\\''") + "'" for part in ("git", "-C", repo, *arguments))
        result = self.shell_run({"command": quoted}, 60_000)
        if result["code"] != 0:
            raise ToolError("exec_failed", f"git {arguments[0]} falhou: {result['stderr'].strip()[:2000]}")
        return result

    def git_status(self, args: dict) -> dict:
        result = self.git(args, "status", "--porcelain=v2", "--branch")
        fields = dict(line[2:].split(" ", 1) for line in result["stdout"].splitlines() if line.startswith("# branch."))
        changed = [line for line in result["stdout"].splitlines() if not line.startswith("#")]
        return {"branch": fields.get("branch.head"), "commit": fields.get("branch.oid"),
                "changed": len(changed), "raw": result["stdout"]}

    def git_log(self, args: dict) -> list:
        count = max(1, min(int(args.get("limit") or 20), 200))
        out = self.git(args, "log", f"-n{count}", "--pretty=format:%H%x09%an%x09%aI%x09%s")["stdout"]
        return [dict(zip(("hash", "author", "date", "subject"), line.split("\t", 3))) for line in out.splitlines()]

    def git_diff(self, args: dict) -> dict:
        extra = (["--staged"] if args.get("staged") else []) + (["--", str(args["path"])] if args.get("path") else [])
        return self.git(args, "diff", *extra)

    def system_info(self, _args: dict) -> dict:
        memory = dict(line.split(":", 1) for line in Path("/proc/meminfo").read_text().splitlines())
        kilobytes = lambda name: int(memory[name].split()[0])
        return {"hostname": socket.gethostname(), "platform": "linux", "system": "OrdaX Owner Development USB",
                "arch": platform.machine(), "release": platform.release(), "cpus": os.cpu_count(),
                "memTotalMb": kilobytes("MemTotal") // 1024, "memFreeMb": kilobytes("MemAvailable") // 1024,
                "uptimeS": round(float(Path("/proc/uptime").read_text().split()[0])),
                "agentVersion": VERSION, "agentPid": os.getpid(), "worktree": "/workspace/ordax",
                "note": "Os comandos rodam no sistema hospedeiro, com /bin/sh do BusyBox."}

    def state(self) -> dict:
        frozen = FROZEN_FILE.exists()
        return {"version": VERSION, "frozen": frozen,
                "access": {"requested": "always", "effective": "refusing" if frozen else "running",
                           "allowed": not frozen, "reason": "PARAR ligado" if frozen else None, "code": None,
                           "roots": ["/"], "rootsConfigured": True, "approval": "always",
                           "approvalWaitMs": 120_000, "approvalsPending": 0},
                "permissions": {"general": True, "destructive": False, "git": True, "publish": False},
                "pedido": 1,  # takes the owner's orders from other devices (owner_ask_remote.py)
                "tela": 1 if SCREEN_FILE.exists() else 0,  # 0: it can, but the owner has not allowed it here
                "info": {"hostname": socket.gethostname(), "platform": "linux", "marca": self.mark}}


# -------------------------------------------------------------------- transport

class Refused(Exception):
    """The relay rejected this computer's key."""


class WebSocket:
    """Client side of RFC 6455, text messages only."""

    def __init__(self, url: str, bearer: str, context: ssl.SSLContext | None = None) -> None:
        target = urlsplit(url)
        host, port = target.hostname, target.port or 443
        raw = socket.create_connection((host, port), timeout=15)
        try:
            self.sock = (context or ssl.create_default_context()).wrap_socket(raw, server_hostname=host)
        except BaseException:
            raw.close()
            raise
        self.lock = threading.Lock()
        nonce = base64.b64encode(secrets.token_bytes(16)).decode("ascii")
        self.sock.sendall((
            f"GET {target.path} HTTP/1.1\r\nHost: {target.netloc}\r\nUpgrade: websocket\r\n"
            f"Connection: Upgrade\r\nSec-WebSocket-Key: {nonce}\r\nSec-WebSocket-Version: 13\r\n"
            f"User-Agent: ordax-forge-link/{VERSION}\r\nAuthorization: Bearer {bearer}\r\n\r\n").encode("ascii"))
        self.stream = self.sock.makefile("rb")
        status = self.stream.readline(4096).split(b" ", 2)
        headers = {}
        while (line := self.stream.readline(8192)) not in (b"\r\n", b"\n", b""):
            name, _, value = line.decode("latin-1").partition(":")
            headers[name.strip().lower()] = value.strip()
        code = status[1].decode("ascii", "replace") if len(status) > 1 else "?"
        if code != "101":
            self.close()
            if code in ("401", "403"):
                raise Refused(f"HTTP {code}")
            raise ConnectionError(f"HTTP {code}")
        accept = base64.b64encode(hashlib.sha1(
            (nonce + "258EAFA5-E914-47DA-95CA-C5AB0DC85B11").encode("ascii")).digest()).decode("ascii")
        if headers.get("sec-websocket-accept") != accept:
            self.close()
            raise ConnectionError("resposta de WebSocket inválida")
        # The relay pings at least once a minute through its alarm; our own
        # state message makes any dead path fail well before this.
        self.sock.settimeout(150)

    def send_frame(self, opcode: int, payload: bytes) -> None:
        mask = secrets.token_bytes(4)
        size = len(payload)
        if size < 126:
            head = struct.pack("!BB", 0x80 | opcode, 0x80 | size)
        elif size < 65536:
            head = struct.pack("!BBH", 0x80 | opcode, 0x80 | 126, size)
        else:
            head = struct.pack("!BBQ", 0x80 | opcode, 0x80 | 127, size)
        key = (mask * (size // 4 + 1))[:size]
        masked = (int.from_bytes(payload, "big") ^ int.from_bytes(key, "big")).to_bytes(size, "big") if size else b""
        with self.lock:
            self.sock.sendall(head + mask + masked)

    def send(self, message: dict) -> None:
        self.send_frame(1, json.dumps(message, ensure_ascii=False).encode("utf-8"))

    def exact(self, size: int) -> bytes:
        data = self.stream.read(size)
        if len(data) != size:
            raise ConnectionError("conexão encerrada")
        return data

    def receive(self) -> tuple[str, int]:
        """Return (text, 0), or ("", close code)."""
        message = b""
        while True:
            first, second = self.exact(2)
            opcode, size = first & 0x0F, second & 0x7F
            if size == 126:
                size = struct.unpack("!H", self.exact(2))[0]
            elif size == 127:
                size = struct.unpack("!Q", self.exact(8))[0]
            if second & 0x80 or size + len(message) > MAX_MESSAGE:
                raise ConnectionError("quadro de WebSocket inválido")
            payload = self.exact(size)
            if opcode == 8:
                return "", struct.unpack("!H", payload[:2])[0] if size >= 2 else 1005
            if opcode == 9:
                self.send_frame(10, payload)
            elif opcode in (0, 1, 2):
                message += payload
                if first & 0x80:
                    return message.decode("utf-8", "replace"), 0

    def close(self) -> None:
        try:
            self.sock.close()
        except OSError:
            pass


def serve(device: dict, machine: Machine, context: ssl.SSLContext | None = None) -> int:
    """One connection's life. Returns the close code."""
    link = WebSocket(device["relayUrl"].rstrip("/") + "/v1/agent", device["key"], context)
    done = threading.Event()

    def heartbeat() -> None:
        while not done.wait(STATE_SECONDS):
            current = load_device()
            try:
                if current is None or current["key"] != device["key"]:
                    link.send_frame(8, struct.pack("!H", 1000))
                    link.close()
                    return
                link.send({"type": "state", "state": machine.state()})
            except OSError:
                return

    def answer(call: dict) -> None:
        reply = {"type": "result", "id": call.get("id")}
        try:
            arguments = call.get("args") or {}
            if call.get("tool") in OWNER_TOOLS and (call.get("caller") or {}).get("role") != "owner":
                raise ToolError("forbidden", "Só a pessoa dona da conta pede isto, nunca uma IA.")
            result = machine.run(call.get("tool"), arguments, call.get("timeoutMs"))
            reply.update(ok=True, result=result)
        except ToolError as exc:
            reply.update(ok=False, error={"code": exc.code, "message": str(exc)})
        except Exception as exc:  # one bad call must never end the link
            reply.update(ok=False, error={"code": "exec_failed", "message": f"{type(exc).__name__}: {exc}"})
        print(f"ordax-forge-link: {call.get('tool')} ok={reply['ok']}", flush=True)
        try:
            link.send(reply)
        except OSError:
            pass

    try:
        link.send({"type": "state", "state": machine.state()})
        write_status("connected")
        threading.Thread(target=heartbeat, daemon=True).start()
        while True:
            text, code = link.receive()
            if code:
                return code
            try:
                message = json.loads(text)
            except ValueError:
                continue
            kind = message.get("type") if isinstance(message, dict) else None
            if kind == "call":
                threading.Thread(target=answer, args=(message,), daemon=True).start()
            elif kind == "ping":
                link.send({"type": "pong"})
            elif kind == "control" and message.get("action") == "freeze":
                # Remote control may only stop; releasing is a local act.
                FROZEN_FILE.touch(mode=0o600)
                machine.halt()
                link.send({"type": "state", "state": machine.state()})
    finally:
        done.set()
        link.close()


def another_copy_here(proc: Path = Path("/proc")) -> bool:
    """A second link of this same machine, as during a desktop restart."""
    for item in proc.glob("[0-9]*/cmdline"):
        try:
            words = item.read_bytes().split(b"\0")
        except OSError:
            continue
        if int(item.parent.name) != os.getpid() and any(word.endswith(b"/forge_link.py") for word in words[:3]):
            return True
    return False


def split_identity(device: dict, opener=urllib.request.urlopen) -> str:
    """Give this computer its own name and key; returns the new name.

    One stick started on two computers is one key twice, and each copy drops
    the other. The one that was dropped asks for an identity of its own. The
    old key keeps working for the other copy, and stays here if this fails.
    """
    pairing = importlib.import_module("owner_remote_access")
    request = urllib.request.Request(
        device["relayUrl"].rstrip("/") + "/v1/devices/separar", method="POST",
        data=json.dumps({"name": pairing.device_name()}).encode("utf-8"),
        headers={"Content-Type": "application/json", "Authorization": f"Bearer {device['key']}",
                 "User-Agent": f"ordax-forge-link/{VERSION}"})
    with opener(request, timeout=20) as response:
        answer = json.load(response)
    fresh = {"relayUrl": device["relayUrl"], "name": answer["device"]["name"],
             "id": answer["device"]["id"], "key": answer["key"]["secret"]}
    if not all(isinstance(value, str) and value for value in fresh.values()):
        raise ValueError("resposta incompleta")
    if load_device() == device:  # the owner may have paired or unpaired meanwhile
        pairing.store(fresh, STATE)
    return fresh["name"]


def main() -> int:
    backoff = 2
    born = time.monotonic()
    while True:
        device = load_device()
        if device is None:
            write_status("not-paired")
            return 0
        started = time.monotonic()
        machine = Machine(device["key"], device["relayUrl"])
        wait = None
        try:
            code = serve(device, machine)
            detail = f"conexão encerrada ({code})"
            if code == 4000:
                # Another copy of this same computer took over: do not fight.
                wait = 600
                detail = "outra cópia deste computador assumiu a conexão"
                if not another_copy_here():
                    try:
                        detail = f"este computador agora se chama {split_identity(device)}"
                        wait = 2
                    except (OSError, ValueError, KeyError, TypeError) as exc:
                        print(f"ordax-forge-link: sem nome próprio ainda ({type(exc).__name__})", flush=True)
        except Refused:
            wait = 600
            detail = "o Forge recusou este computador; conecte de novo com um código"
        except (OSError, ValueError) as exc:
            detail = str(exc) or type(exc).__name__
        machine.halt()
        write_status("disconnected", detail)
        print(f"ordax-forge-link: {detail}", flush=True)
        # Nobody waits a minute to be reachable because the network was late:
        # the long steps are for a Forge that is down, not for a fresh boot.
        ceiling = 8 if time.monotonic() - born < 600 else 60
        backoff = 2 if time.monotonic() - started > 60 else min(backoff * 2, ceiling)
        deadline = time.monotonic() + (wait or backoff)
        # A new pairing must not sit out the long wait of the old key.
        while time.monotonic() < deadline and load_device() == device:
            time.sleep(2)


if __name__ == "__main__":
    sys.exit(main())
