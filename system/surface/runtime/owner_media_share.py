"""Owner media, screen capture, LAN sharing and local-app update checks.

Sem barreiras: no account/entitlement gate. Every capability fails honestly
with a named reason when the device/tool is absent instead of pretending.
The LAN share is read-only, token-in-path, and never follows symlinks out
of the shared directory.
"""
from __future__ import annotations

import hashlib
import hmac
import html
import http.server
import os
import re
import secrets
import shutil
import subprocess
import threading
import time
import urllib.parse
import urllib.request
from pathlib import Path

MAX_UPDATE_BYTES = 256 * 1024 * 1024


class OwnerMediaError(ValueError):
    def __init__(self, reason: str, status: int = 503):
        super().__init__(reason)
        self.reason = reason
        self.status = status


def media_inventory(dev_root="/dev") -> dict:
    root = Path(dev_root)
    cameras, microphones, speakers = [], [], []
    if root.is_dir():
        for entry in sorted(root.iterdir(), key=lambda p: p.name):
            if re.fullmatch(r"video\d+", entry.name):
                cameras.append({"id": entry.name, "path": str(entry)})
            elif re.fullmatch(r"pcmC\d+D\d+c", entry.name):
                microphones.append({"id": entry.name, "path": str(root / "snd" / entry.name)})
            elif re.fullmatch(r"pcmC\d+D\d+p", entry.name):
                speakers.append({"id": entry.name, "path": str(root / "snd" / entry.name)})
        snd = root / "snd"
        if snd.is_dir():
            for entry in sorted(snd.iterdir(), key=lambda p: p.name):
                if re.fullmatch(r"pcmC\d+D\d+c", entry.name):
                    microphones.append({"id": entry.name, "path": str(entry)})
                elif re.fullmatch(r"pcmC\d+D\d+p", entry.name):
                    speakers.append({"id": entry.name, "path": str(entry)})
    return {
        "schema": "ordax.owner-media/1",
        "cameras": cameras,
        "microphones": microphones,
        "speakers": speakers,
        "cameraAvailable": bool(cameras),
        "microphoneAvailable": bool(microphones),
    }


def _tool(name, which=shutil.which):
    found = which(name)
    if found:
        return found
    candidate = f"/usr/bin/{name}"
    return candidate if os.access(candidate, os.X_OK) else None


def capture_screenshot(dest_dir, *, filename="screenshot.png", runner=subprocess.run,
                       which=shutil.which, env=None) -> dict:
    grim = _tool("grim", which)
    if not grim:
        raise OwnerMediaError("screenshot-unavailable-grim-not-installed")
    if Path(filename).name != filename or not filename.endswith(".png"):
        raise OwnerMediaError("screenshot-filename-invalid", 400)
    dest = Path(dest_dir)
    dest.mkdir(parents=True, exist_ok=True)
    target = dest / filename
    done = runner([grim, str(target)], capture_output=True, timeout=15,
                  env=env if env is not None else os.environ.copy())
    if done.returncode != 0 or not target.is_file() or target.stat().st_size == 0:
        target.unlink(missing_ok=True)
        raise OwnerMediaError(f"screenshot-failed-grim-exit-{done.returncode}")
    os.chmod(target, 0o600)
    return {"schema": "ordax.owner-screenshot/1", "state": "captured",
            "path": str(target), "bytes": target.stat().st_size}


class ScreenRecorder:
    """wf-recorder wrapper; honest unavailable when the tool is absent."""

    def __init__(self, dest_dir, *, which=shutil.which, popen=subprocess.Popen):
        self.dest_dir = Path(dest_dir)
        self.which = which
        self.popen = popen
        self.process = None
        self.target = None

    def start(self, filename="recording.mp4") -> dict:
        if self.process is not None:
            raise OwnerMediaError("screen-recording-already-running", 409)
        tool = _tool("wf-recorder", self.which)
        if not tool:
            raise OwnerMediaError("screen-recording-unavailable-wf-recorder-not-installed")
        if Path(filename).name != filename:
            raise OwnerMediaError("screen-recording-filename-invalid", 400)
        self.dest_dir.mkdir(parents=True, exist_ok=True)
        self.target = self.dest_dir / filename
        self.process = self.popen([tool, "-f", str(self.target)],
                                  stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        return {"schema": "ordax.owner-screen-recording/1", "state": "recording",
                "path": str(self.target)}

    def stop(self) -> dict:
        if self.process is None:
            raise OwnerMediaError("screen-recording-not-running", 409)
        self.process.terminate()
        try:
            self.process.wait(timeout=10)
        except subprocess.TimeoutExpired:
            self.process.kill()
            self.process.wait(timeout=5)
        self.process, target = None, self.target
        self.target = None
        size = target.stat().st_size if target and target.is_file() else 0
        if size == 0:
            raise OwnerMediaError("screen-recording-empty-output")
        os.chmod(target, 0o600)
        return {"schema": "ordax.owner-screen-recording/1", "state": "stopped",
                "path": str(target), "bytes": size}


class LanShare:
    """Read-only HTTP share of one directory on the local network."""

    def __init__(self, directory, *, host="0.0.0.0", port=0, token=None,
                 ttl_seconds=3600):
        self.directory = Path(directory).resolve()
        if not self.directory.is_dir():
            raise OwnerMediaError("lan-share-directory-not-found", 404)
        # Fresh token per share instance; bounded lifetime so a captured
        # URL does not read the directory forever. Owner just re-shares.
        self.token = token or secrets.token_urlsafe(24)
        self.expires_at = time.time() + ttl_seconds if ttl_seconds else None
        share = self

        class Handler(http.server.BaseHTTPRequestHandler):
            timeout = 30

            def log_message(self, *_args):
                pass

            def do_GET(self):
                if share.expires_at is not None and time.time() > share.expires_at:
                    return self._send(410, b"share expired")
                parsed = urllib.parse.urlparse(self.path)
                parts = parsed.path.split("/", 2)
                presented = parts[1] if len(parts) > 1 else ""
                if not hmac.compare_digest(presented, share.token):
                    return self._send(404, b"not found")
                rel = urllib.parse.unquote(parts[2] if len(parts) > 2 else "")
                target = (share.directory / rel).resolve()
                if target != share.directory and share.directory not in target.parents:
                    return self._send(403, b"forbidden")
                if target.is_dir():
                    items = "".join(
                        f'<li><a href="{html.escape(urllib.parse.quote(p.name))}'
                        f'{" /" if False else "/" if p.is_dir() else ""}">'
                        f'{html.escape(p.name)}</a></li>'
                        for p in sorted(target.iterdir(), key=lambda p: p.name)
                        if not p.is_symlink())
                    body = f"<h1>OrdaX — arquivos</h1><ul>{items}</ul>".encode()
                    return self._send(200, body, "text/html; charset=utf-8")
                if not target.is_file() or target.is_symlink():
                    return self._send(404, b"not found")
                # Stream: a large file must not OOM the host.
                size = target.stat().st_size
                self.send_response(200)
                self.send_header("Content-Type", "application/octet-stream")
                self.send_header("Content-Length", str(size))
                self.send_header("X-Content-Type-Options", "nosniff")
                self.send_header(
                    "Content-Disposition",
                    "attachment; filename*=UTF-8''"
                    + urllib.parse.quote(target.name, safe=""))
                self.end_headers()
                with target.open("rb") as handle:
                    shutil.copyfileobj(handle, self.wfile, length=262144)
                return None

            def _send(self, status, body, ctype="text/plain", extra=None):
                self.send_response(status)
                self.send_header("Content-Type", ctype)
                self.send_header("Content-Length", str(len(body)))
                for key, value in (extra or {}).items():
                    self.send_header(key, value)
                self.end_headers()
                self.wfile.write(body)

        self.server = http.server.ThreadingHTTPServer((host, port), Handler)
        self.thread = None

    @property
    def port(self):
        return self.server.server_address[1]

    def url(self, lan_host="ordax.local"):
        return f"http://{lan_host}:{self.port}/{self.token}/"

    def start(self) -> dict:
        if self.thread is None:
            self.thread = threading.Thread(target=self.server.serve_forever, daemon=True)
            self.thread.start()
        return {"schema": "ordax.owner-lan-share/1", "state": "sharing",
                "directory": str(self.directory), "port": self.port,
                "url": self.url(), "readOnly": True,
                "expiresAt": self.expires_at}

    def stop(self) -> dict:
        self.server.shutdown()
        self.server.server_close()
        self.thread = None
        return {"schema": "ordax.owner-lan-share/1", "state": "stopped"}


def check_app_updates(apps, *, opener=None, max_bytes=MAX_UPDATE_BYTES) -> dict:
    """Compare each local app's source archive hash with the installed one."""
    open_url = opener or (lambda url: urllib.request.urlopen(url, timeout=30))
    results = []
    for app in apps or []:
        entry = {"appId": app.get("appId"), "source": app.get("source"),
                 "updateAvailable": None, "state": "unknown"}
        source, installed = app.get("source"), app.get("archiveSha256")
        if not isinstance(source, str) or not source.startswith(("http://", "https://")):
            entry["state"] = "no-remote-source"
        elif not installed:
            entry["state"] = "installed-hash-unknown"
        else:
            try:
                digest, total = hashlib.sha256(), 0
                with open_url(source) as response:
                    while True:
                        chunk = response.read(1024 * 1024)
                        if not chunk:
                            break
                        total += len(chunk)
                        if total > max_bytes:
                            raise OwnerMediaError("app-update-archive-too-large", 413)
                        digest.update(chunk)
                entry["remoteSha256"] = digest.hexdigest()
                entry["updateAvailable"] = digest.hexdigest() != installed
                entry["state"] = "update-available" if entry["updateAvailable"] else "up-to-date"
            except Exception as error:  # honest per-app failure, never fatal
                entry["state"] = "check-failed"
                entry["reason"] = getattr(error, "reason", type(error).__name__)
        results.append(entry)
    return {"schema": "ordax.owner-app-updates/1", "apps": results,
            "updatesAvailable": sum(1 for r in results if r["updateAvailable"])}
