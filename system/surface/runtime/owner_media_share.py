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
import stat as _stat
import subprocess
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

from http_byte_range import (
    RangeNotSatisfiableError,
    if_range_matches,
    parse_byte_range,
    strong_etag,
)

# Media served inline with its real type so a phone/browser player can
# stream and seek it; everything else stays an attachment download.
_LAN_MEDIA_TYPES = {
    ".aac": "audio/aac", ".flac": "audio/flac", ".m4a": "audio/mp4",
    ".mp3": "audio/mpeg", ".oga": "audio/ogg", ".ogg": "audio/ogg",
    ".wav": "audio/wav", ".m4v": "video/mp4", ".mp4": "video/mp4",
    ".ogv": "video/ogg", ".webm": "video/webm",
}

# Same ceiling as owner_local_apps.MAX_DOWNLOAD_BYTES: an app the owner
# could install must be checkable. HEAD/ETag below means the full body is
# only downloaded when the server cannot prove (un)changed cheaply.
MAX_UPDATE_BYTES = 2 * 1024 * 1024 * 1024
MAX_UPDATE_WORKERS = 4
UPDATE_TIMEOUT_SECONDS = 10


def _stat_is_file(mode) -> bool:
    return _stat.S_ISREG(mode)



class OwnerMediaError(ValueError):
    def __init__(self, reason: str, status: int = 503):
        super().__init__(reason)
        self.reason = reason
        self.status = status


def media_inventory(dev_root="/dev", sys_video_root="/sys/class/video4linux") -> dict:
    """Inventory capture/playback nodes without double-counting hardware.

    ALSA PCM nodes live only under ``/dev/snd`` (scanning ``/dev`` too
    invented duplicate microphones/speakers with wrong paths). A UVC
    camera commonly exposes a second V4L2 metadata node (video1) for the
    same physical device; sysfs ``index``/``device`` identify it, so only
    the lowest-index node per physical device is listed as a camera.
    """
    root = Path(dev_root)
    sys_video = Path(sys_video_root)
    cameras, microphones, speakers = [], [], []
    if root.is_dir():
        by_device: dict[str, dict] = {}
        for entry in sorted(root.iterdir(), key=lambda p: p.name):
            if not re.fullmatch(r"video\d+", entry.name):
                continue
            node = {"id": entry.name, "path": str(entry)}
            device_key = entry.name
            index = 0
            sys_node = sys_video / entry.name
            try:
                name = (sys_node / "name").read_text(encoding="utf-8").strip()
                if name:
                    node["name"] = name[:160]
                index = int((sys_node / "index").read_text(encoding="utf-8").strip())
                device_key = str((sys_node / "device").resolve())
            except (OSError, ValueError):
                pass
            current = by_device.get(device_key)
            if current is None or index < current[0]:
                by_device[device_key] = (index, node)
        cameras = [node for _index, node in sorted(
            by_device.values(), key=lambda item: int(item[1]["id"][5:]))]
        snd = root / "snd"
        if snd.is_dir():
            seen: set[str] = set()
            for entry in sorted(snd.iterdir(), key=lambda p: p.name):
                if entry.name in seen:
                    continue
                if re.fullmatch(r"pcmC\d+D\d+c", entry.name):
                    seen.add(entry.name)
                    microphones.append({"id": entry.name, "path": str(entry)})
                elif re.fullmatch(r"pcmC\d+D\d+p", entry.name):
                    seen.add(entry.name)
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
    # grim writes to a staging sibling; the target is replaced only once a
    # complete capture exists. A failed or timed-out grim must neither
    # leave a partial PNG behind nor delete the owner's previous capture,
    # and a timeout is a named failure like every other media error (the
    # host handler maps OwnerMediaError, not subprocess.TimeoutExpired).
    staging = dest / f".{filename}.tmp-{os.getpid()}-{secrets.token_hex(4)}"
    try:
        try:
            done = runner([grim, str(staging)], capture_output=True, timeout=15,
                          env=env if env is not None else os.environ.copy())
        except subprocess.TimeoutExpired:
            raise OwnerMediaError("screenshot-failed-grim-timeout")
        if done.returncode != 0 or not staging.is_file() or staging.stat().st_size == 0:
            raise OwnerMediaError(f"screenshot-failed-grim-exit-{done.returncode}")
        os.chmod(staging, 0o600)
        os.replace(staging, target)
    finally:
        staging.unlink(missing_ok=True)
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
        self.ttl_seconds = ttl_seconds
        self.expires_at = time.time() + ttl_seconds if ttl_seconds else None
        share = self

        class Handler(http.server.BaseHTTPRequestHandler):
            timeout = 30

            def log_message(self, *_args):
                pass

            def do_HEAD(self):
                return self._handle(head_only=True)

            def do_GET(self):
                return self._handle(head_only=False)

            def _handle(self, head_only):
                parsed = urllib.parse.urlparse(self.path)
                parts = parsed.path.split("/", 2)
                presented = parts[1] if len(parts) > 1 else ""
                # Token first: expiry must not be an oracle for callers
                # who never held the token.
                if not hmac.compare_digest(presented, share.token):
                    return self._send(404, b"not found", head_only=head_only)
                if share.expires_at is not None and time.time() > share.expires_at:
                    return self._send(410, b"share expired", head_only=head_only)
                rel = urllib.parse.unquote(parts[2] if len(parts) > 2 else "")
                # Never let an absolute rel discard the shared root.
                target = (share.directory / rel.lstrip("/")).resolve()
                if target != share.directory and share.directory not in target.parents:
                    return self._send(403, b"forbidden", head_only=head_only)
                if target.is_dir():
                    items = "".join(
                        f'<li><a href="{html.escape(urllib.parse.quote(p.name))}'
                        f'{"/" if p.is_dir() else ""}">'
                        f'{html.escape(p.name)}</a></li>'
                        for p in sorted(target.iterdir(), key=lambda p: p.name)
                        if not p.is_symlink())
                    body = f"<h1>OrdaX — arquivos</h1><ul>{items}</ul>".encode()
                    return self._send(200, body, "text/html; charset=utf-8",
                                      head_only=head_only)
                # Open by fd without following a final symlink, then
                # re-check confinement on the opened fd: swapping the
                # path between resolve() and open() cannot escape.
                try:
                    fd = os.open(target, os.O_RDONLY | getattr(os, "O_NOFOLLOW", 0))
                except OSError:
                    return self._send(404, b"not found", head_only=head_only)
                with os.fdopen(fd, "rb") as handle:
                    info = os.fstat(handle.fileno())
                    if not _stat_is_file(info.st_mode):
                        return self._send(404, b"not found", head_only=head_only)
                    try:
                        opened = Path(os.readlink(f"/proc/self/fd/{handle.fileno()}"))
                    except OSError:
                        opened = target
                    if share.directory not in opened.parents:
                        return self._send(403, b"forbidden", head_only=head_only)
                    # Stream only the requested range: a large file must
                    # not OOM the host, and a player seeking in it must
                    # get 206 instead of re-downloading from byte zero.
                    size = info.st_size
                    etag = strong_etag(info)
                    byte_range = None
                    if if_range_matches(self.headers.get("If-Range"), etag):
                        try:
                            byte_range = parse_byte_range(
                                self.headers.get("Range"), size)
                        except RangeNotSatisfiableError:
                            return self._send(
                                416, b"range not satisfiable",
                                head_only=head_only,
                                extra={"Content-Range": f"bytes */{size}",
                                       "Accept-Ranges": "bytes",
                                       "ETag": etag})
                    start, end = byte_range if byte_range else (0, size - 1)
                    length = max(0, end - start + 1) if size else 0
                    mime = _LAN_MEDIA_TYPES.get(target.suffix.lower())
                    self.send_response(206 if byte_range else 200)
                    self.send_header(
                        "Content-Type", mime or "application/octet-stream")
                    self.send_header("Content-Length", str(length))
                    self.send_header("Accept-Ranges", "bytes")
                    self.send_header("ETag", etag)
                    self.send_header("Cache-Control", "no-store")
                    if byte_range:
                        self.send_header(
                            "Content-Range", f"bytes {start}-{end}/{size}")
                    self.send_header("X-Content-Type-Options", "nosniff")
                    if not mime:
                        self.send_header(
                            "Content-Disposition",
                            "attachment; filename*=UTF-8''"
                            + urllib.parse.quote(target.name, safe=""))
                    self.end_headers()
                    if head_only or not length:
                        return None
                    handle.seek(start)
                    remaining = length
                    try:
                        while remaining > 0:
                            chunk = handle.read(min(262144, remaining))
                            if not chunk:
                                break
                            self.wfile.write(chunk)
                            remaining -= len(chunk)
                    except (BrokenPipeError, ConnectionResetError):
                        pass
                return None

            def _send(self, status, body, ctype="text/plain", extra=None,
                      head_only=False):
                self.send_response(status)
                self.send_header("Content-Type", ctype)
                self.send_header("Content-Length", str(len(body)))
                self.send_header("Cache-Control", "no-store")
                for key, value in (extra or {}).items():
                    self.send_header(key, value)
                self.end_headers()
                if not head_only:
                    self.wfile.write(body)

        # Fixed LAN-share port range: the host inbound firewall
        # (ordax-network ORDAX-IN) only opens 17642-17661 inbound, so an
        # ephemeral port would be unreachable from the LAN. An explicit
        # port still wins (tests, owner override).
        if port:
            self.server = http.server.ThreadingHTTPServer((host, port), Handler)
        else:
            self.server = None
            for candidate in range(17642, 17662):
                try:
                    self.server = http.server.ThreadingHTTPServer(
                        (host, candidate), Handler)
                    break
                except OSError:
                    continue
            if self.server is None:
                raise OwnerMediaError("lan-share-port-range-exhausted", 503)
        self.thread = None

    @property
    def port(self):
        return self.server.server_address[1]

    def url(self, lan_host="ordax.local"):
        return f"http://{lan_host}:{self.port}/{self.token}/"

    def start(self) -> dict:
        # Re-sharing after expiry must hand out a live URL, not the dead
        # one: rotate the token and restart the lifetime window.
        if self.expires_at is not None and time.time() > self.expires_at:
            self.token = secrets.token_urlsafe(24)
            self.expires_at = time.time() + self.ttl_seconds
        if self.thread is None:
            self.thread = threading.Thread(target=self.server.serve_forever, daemon=True)
            self.thread.start()
        return {"schema": "ordax.owner-lan-share/1", "state": "sharing",
                "directory": str(self.directory), "port": self.port,
                "url": self.url(), "readOnly": True,
                "expiresAt": self.expires_at}

    def stop(self) -> dict:
        # shutdown() deadlocks when serve_forever never ran.
        if self.thread is not None:
            self.server.shutdown()
            self.thread = None
        self.server.server_close()
        return {"schema": "ordax.owner-lan-share/1", "state": "stopped"}


def _header(response, name):
    headers = getattr(response, "headers", None)
    if headers is None:
        return None
    try:
        return headers.get(name)
    except Exception:
        return None


def _strong_etag(value):
    return isinstance(value, str) and value.startswith('"') and value.endswith('"') \
        and len(value) > 2


def _check_one_source(source, installed, archive_bytes, archive_etag,
                      open_request, max_bytes):
    """Return (state, remote_sha256_or_None, reason_or_None).

    Cheap proof first: a HEAD whose strong ETag matches the install
    receipt, a 304 to If-None-Match, or a Content-Length different from
    the installed archive size settles the answer without downloading
    the archive. Only an inconclusive HEAD falls back to hashing the
    body. Offline, each source fails once within the timeout instead of
    downloading (or timing out on) every app sequentially.
    """
    headers = {"Accept-Encoding": "identity",
               "User-Agent": "OrdaX-Owner-App-Updates/1"}
    if _strong_etag(archive_etag):
        headers["If-None-Match"] = archive_etag
    try:
        with open_request(urllib.request.Request(
                source, method="HEAD", headers=headers)) as response:
            status = getattr(response, "status", 200)
            if status == 304:
                return "up-to-date", installed, None
            if status == 200:
                etag = _header(response, "ETag")
                if _strong_etag(archive_etag) and _strong_etag(etag):
                    return ("up-to-date" if etag == archive_etag
                            else "update-available"), None, None
                length = _header(response, "Content-Length")
                try:
                    length = int(length) if length is not None else None
                except (TypeError, ValueError):
                    length = None
                if length is not None and isinstance(archive_bytes, int) \
                        and length != archive_bytes:
                    return "update-available", None, None
            elif status not in (405, 501):
                raise OwnerMediaError(
                    f"app-update-http-{status}", 502)
    except urllib.error.HTTPError as error:
        if error.code == 304:
            return "up-to-date", installed, None
        if error.code not in (405, 501):
            raise OwnerMediaError(f"app-update-http-{error.code}", 502) from error
    digest, total = hashlib.sha256(), 0
    with open_request(urllib.request.Request(
            source, method="GET", headers=headers)) as response:
        status = getattr(response, "status", 200)
        if status == 304:
            return "up-to-date", installed, None
        if status != 200:
            raise OwnerMediaError(f"app-update-http-{status}", 502)
        while True:
            chunk = response.read(1024 * 1024)
            if not chunk:
                break
            total += len(chunk)
            if total > max_bytes:
                raise OwnerMediaError("app-update-archive-too-large", 413)
            digest.update(chunk)
    remote = digest.hexdigest()
    return ("up-to-date" if remote == installed else "update-available"), remote, None


def check_app_updates(apps, *, opener=None, max_bytes=MAX_UPDATE_BYTES,
                      timeout_seconds=UPDATE_TIMEOUT_SECONDS) -> dict:
    """Compare each local app's source archive with the installed one.

    Sources shared by several apps are checked once; distinct sources
    run in parallel (bounded), so an offline stick answers in about one
    timeout, not one timeout per app. A source that was a signed URL at
    install time (query stripped from the receipt for safety) failing
    with 401/403 is named as such instead of a generic check failure.
    """
    if opener is None:
        def open_request(req):
            return urllib.request.urlopen(req, timeout=timeout_seconds)
    else:
        # Injectable opener: callable(request_or_url) -> response. Legacy
        # test openers ignore the argument and return a body stream.
        open_request = opener
    entries = []
    pending = {}
    for app in apps or []:
        if not isinstance(app, dict):
            continue
        entry = {"appId": app.get("appId"), "source": app.get("source"),
                 "updateAvailable": None, "state": "unknown"}
        source, installed = app.get("source"), app.get("archiveSha256")
        if not isinstance(source, str) or not source.startswith(
                ("http://", "https://")):
            entry["state"] = "no-remote-source"
        elif not installed:
            entry["state"] = "installed-hash-unknown"
        else:
            key = (source, installed, app.get("archiveBytes"),
                   app.get("archiveEtag"))
            pending.setdefault(key, []).append((entry, app))
        entries.append(entry)
    if pending:
        from concurrent.futures import ThreadPoolExecutor
        def run(key):
            source, installed, archive_bytes, archive_etag = key
            try:
                return key, _check_one_source(
                    source, installed, archive_bytes, archive_etag,
                    open_request, max_bytes), None
            except Exception as error:  # honest per-source failure
                return key, None, error
        with ThreadPoolExecutor(
                max_workers=min(MAX_UPDATE_WORKERS, len(pending))) as pool:
            for key, result, error in pool.map(run, list(pending)):
                for entry, app in pending[key]:
                    if error is None:
                        state, remote, _reason = result
                        entry["state"] = state
                        entry["updateAvailable"] = state == "update-available"
                        if remote:
                            entry["remoteSha256"] = remote
                    else:
                        reason = getattr(error, "reason",
                                         type(error).__name__)
                        entry["reason"] = reason
                        if app.get("sourceHadQuery") and reason in (
                                "app-update-http-401", "app-update-http-403"):
                            entry["state"] = "source-signed-url-not-reusable"
                        else:
                            entry["state"] = "check-failed"
    return {"schema": "ordax.owner-app-updates/1", "apps": entries,
            "updatesAvailable": sum(
                1 for r in entries if r["updateAvailable"])}
