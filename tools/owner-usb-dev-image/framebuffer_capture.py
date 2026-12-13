#!/usr/bin/env python3
"""Optional QMP framebuffer capture for the Owner USB Dev boot proof.

Pixel evidence annex for prove_boot.py (issue #1745, design by F27):

* Transport is QMP only -- a Unix socket with the structured JSON
  handshake. The old HMP text monitor is never used: its prompt/echo/
  banner framing was the source of the original
  ``monitor_command_reply_oversized`` failure, and it exists in no
  current runner.
* Captures are anchored to the guest's graphics-transition serial
  marker (Surface runtime handoff / Surface launch), never to a clock
  offset from boot: a framebuffer taken before the transition is
  firmware (SeaBIOS) or black by construction, so the series only
  starts once the transition marker has been seen on serial.
* Every capture is validated as strict binary PPM (P6): exact header,
  maxval 255, payload exactly ``width*height*3`` bytes, bounded total
  size. Truncated/oversized/malformed frames are named failures,
  never partial screenshots.
* Content is classified, not trusted: blank frames and console-like
  frames (very few distinct colors -- VGA text such as SeaBIOS) are
  rejected as graphical evidence; only a frame with real color
  diversity classifies as ``graphical``.
* ``guest_health_inferred`` is ALWAYS False. A screenshot is
  observability annexed to the receipt; it never feeds markers,
  health or the verdict. A beautiful desktop does not absolve a
  WebKit that crashed five seconds later, and a missing screenshot
  never fails a boot the serial log proved. Whether the captured
  series changed between the first and last graphical frame is
  recorded as the observation ``series_varied`` -- a static Welcome
  is legitimately static, so variation is reported, not required.
"""

from __future__ import annotations

import codecs
import hashlib
import json
from pathlib import Path
import socket


# Post-anchor capture offsets (seconds after the graphics-transition
# serial marker, NOT after QEMU launch). Bounded by the caller's
# advisory window: offsets past the window are simply not taken and
# the summary says how many were scheduled vs taken.
CAPTURE_OFFSETS_SECONDS = (0, 5, 15)

MAX_PPM_BYTES = 64 * 1024 * 1024
MAX_DIMENSION = 8192
QMP_TIMEOUT_SECONDS = 5.0
# A frame whose sampled channel spread is this small is one flat
# color (possibly with sensor/dither noise): no content at all.
BLANK_MAX_CHANNEL_SPREAD = 8
# VGA text (SeaBIOS, boot menus, consoles) renders in a handful of
# colors. A real graphical Surface/Welcome has orders of magnitude
# more; anything at or below this count is console-like, not pixel
# proof of a rendered graphical session.
CONSOLE_MAX_DISTINCT_COLORS = 32
_SAMPLE_PIXELS = 200_000


class FramebufferError(RuntimeError):
    def __init__(self, message: str, code: str):
        super().__init__(message)
        self.code = code


class _QmpConnection:
    """Minimal QMP client: greeting, capabilities, one-shot commands.

    QMP messages are JSON objects on a byte stream; a reply may arrive
    fragmented across reads or coalesced with the next message, and
    asynchronous events may be interleaved. Messages are parsed with a
    raw JSON decoder over an incrementally decoded buffer -- never by
    line splitting or prompt matching (the HMP failure mode).
    """

    def __init__(self, socket_path: Path, timeout: float):
        self._decoder = json.JSONDecoder()
        self._utf8 = codecs.getincrementaldecoder("utf-8")()
        self._text = ""
        self._sock = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
        self._sock.settimeout(timeout)
        try:
            self._sock.connect(str(socket_path))
        except OSError as exc:
            self._sock.close()
            raise FramebufferError(
                f"QMP socket unavailable: {exc}", code="qmp-unavailable"
            ) from exc

    def close(self) -> None:
        self._sock.close()

    def _read_message(self) -> dict:
        while True:
            text = self._text.lstrip()
            if text:
                try:
                    message, end = self._decoder.raw_decode(text)
                except ValueError:
                    pass  # incomplete object: read more bytes
                else:
                    self._text = text[end:]
                    if isinstance(message, dict):
                        return message
                    continue
            try:
                chunk = self._sock.recv(65536)
            except socket.timeout as exc:
                raise FramebufferError(
                    "QMP reply timed out", code="qmp-timeout") from exc
            except OSError as exc:
                raise FramebufferError(
                    f"QMP read failed: {exc}", code="qmp-unavailable"
                ) from exc
            if not chunk:
                raise FramebufferError(
                    "QMP connection closed by QEMU", code="qmp-unavailable")
            try:
                self._text += self._utf8.decode(chunk)
            except UnicodeDecodeError as exc:
                raise FramebufferError(
                    "QMP reply is not UTF-8", code="qmp-protocol-error"
                ) from exc

    def execute(self, command: str, arguments: dict | None = None):
        request: dict = {"execute": command}
        if arguments:
            request["arguments"] = arguments
        try:
            self._sock.sendall(
                (json.dumps(request) + "\r\n").encode("utf-8"))
        except OSError as exc:
            raise FramebufferError(
                f"QMP send failed: {exc}", code="qmp-unavailable") from exc
        while True:
            message = self._read_message()
            if "return" in message:
                return message["return"]
            if "error" in message:
                error = message["error"]
                detail = error.get("desc", "") if isinstance(error, dict) \
                    else ""
                raise FramebufferError(
                    f"QMP {command} rejected: {detail[:200]}",
                    code="qmp-command-error")
            # Asynchronous event (RESET, SHUTDOWN, ...): not a reply.


def qmp_screendump(socket_path: Path, dest_path: Path,
                   timeout: float = QMP_TIMEOUT_SECONDS) -> None:
    """One screendump over a fresh QMP connection.

    A fresh connection per capture keeps the caller's polling loop
    free of a held socket; QMP accepts one control connection at a
    time and the previous capture has already closed its own.
    """
    connection = _QmpConnection(socket_path, timeout)
    try:
        greeting = connection._read_message()
        if "QMP" not in greeting:
            raise FramebufferError(
                "QMP greeting missing on control socket",
                code="qmp-protocol-error")
        connection.execute("qmp_capabilities")
        connection.execute("screendump", {"filename": str(dest_path)})
    finally:
        connection.close()


def parse_ppm(data: bytes) -> tuple[int, int, bytes]:
    """Strict binary PPM (P6): header, maxval 255, exact payload.

    Returns (width, height, payload). Any deviation is a named
    FramebufferError -- a truncated or oversized frame is a failed
    capture, never a partial screenshot.
    """
    if len(data) > MAX_PPM_BYTES:
        raise FramebufferError(
            f"PPM of {len(data)} bytes exceeds the "
            f"{MAX_PPM_BYTES}-byte cap", code="ppm-oversized")
    tokens: list[bytes] = []
    pos = 0
    while len(tokens) < 4:
        while pos < len(data) and data[pos:pos + 1].isspace():
            pos += 1
        if pos < len(data) and data[pos:pos + 1] == b"#":
            newline = data.find(b"\n", pos)
            if newline == -1:
                raise FramebufferError(
                    "PPM header comment is unterminated",
                    code="ppm-bad-header")
            pos = newline + 1
            continue
        start = pos
        while pos < len(data) and not data[pos:pos + 1].isspace():
            pos += 1
        if start == pos:
            raise FramebufferError(
                "PPM header ended before 4 fields", code="ppm-truncated")
        tokens.append(data[start:pos])
    # Exactly one whitespace byte separates maxval from the payload
    # (a CRLF pair counts as the single separator).
    if pos >= len(data):
        raise FramebufferError(
            "PPM has a header but no payload", code="ppm-truncated")
    pos += 1
    if data[pos - 1:pos] == b"\r" and data[pos:pos + 1] == b"\n":
        pos += 1
    magic, width_raw, height_raw, maxval_raw = tokens
    if magic != b"P6":
        raise FramebufferError(
            f"PPM magic is {magic!r}, not P6", code="ppm-bad-magic")
    try:
        width = int(width_raw)
        height = int(height_raw)
        maxval = int(maxval_raw)
    except ValueError as exc:
        raise FramebufferError(
            "PPM dimensions/maxval are not decimal integers",
            code="ppm-bad-header") from exc
    if not (1 <= width <= MAX_DIMENSION and 1 <= height <= MAX_DIMENSION):
        raise FramebufferError(
            f"PPM dimensions {width}x{height} are out of bounds",
            code="ppm-bad-header")
    if maxval != 255:
        raise FramebufferError(
            f"PPM maxval is {maxval}, not 255 (multi-byte samples "
            "are not a QEMU screendump)", code="ppm-unsupported-maxval")
    payload = data[pos:]
    expected = width * height * 3
    if len(payload) < expected:
        raise FramebufferError(
            f"PPM payload is {len(payload)} bytes, expected {expected}",
            code="ppm-truncated")
    if len(payload) > expected:
        raise FramebufferError(
            f"PPM payload is {len(payload)} bytes, expected exactly "
            f"{expected}", code="ppm-payload-size-mismatch")
    return width, height, payload


def analyze_ppm(data: bytes,
                expected_dimensions: tuple[int, int] | None = None) -> dict:
    """Validate + content-classify one screendump frame.

    Classification is by sampled content: ``blank`` (one flat color),
    ``console-like`` (few colors -- VGA text such as SeaBIOS), or
    ``graphical`` (real color diversity). Only ``graphical`` is pixel
    evidence of a rendered graphical session.
    """
    width, height, payload = parse_ppm(data)
    total = width * height
    stride = max(1, total // _SAMPLE_PIXELS)
    colors: set[bytes] = set()
    mins = [255, 255, 255]
    maxs = [0, 0, 0]
    sampled = 0
    for index in range(0, total, stride):
        pixel = payload[index * 3:index * 3 + 3]
        colors.add(pixel)
        sampled += 1
        for channel in range(3):
            value = pixel[channel]
            if value < mins[channel]:
                mins[channel] = value
            if value > maxs[channel]:
                maxs[channel] = value
    spread = max(maxs[channel] - mins[channel] for channel in range(3))
    distinct = len(colors)
    if spread <= BLANK_MAX_CHANNEL_SPREAD:
        classification = "blank"
    elif distinct <= CONSOLE_MAX_DISTINCT_COLORS:
        classification = "console-like"
    else:
        classification = "graphical"
    analysis = {
        "width": width,
        "height": height,
        "payload_bytes": len(payload),
        "sha256": hashlib.sha256(payload).hexdigest(),
        "sampled_pixels": sampled,
        "distinct_colors_sampled": distinct,
        "channel_spread": spread,
        "classification": classification,
    }
    if expected_dimensions is not None:
        analysis["dimensions_match_expected"] = (
            (width, height) == tuple(expected_dimensions))
    return analysis


def analyze_ppm_file(path: Path,
                     expected_dimensions: tuple[int, int] | None = None
                     ) -> dict:
    try:
        with path.open("rb") as handle:
            data = handle.read(MAX_PPM_BYTES + 1)
    except OSError as exc:
        raise FramebufferError(
            f"screendump file unreadable: {exc}",
            code="capture-io-error") from exc
    return analyze_ppm(data, expected_dimensions)


def capture_once(socket_path: Path, dest_dir: Path, index: int,
                 offset_seconds: int,
                 expected_dimensions: tuple[int, int] | None = None) -> dict:
    """Take and classify one anchored capture; never raises.

    A failed capture is a named record in the receipt annex, not an
    exception: pixel evidence is advisory and must never break the
    serial proof that owns the verdict.
    """
    name = f"capture-{index:02d}-plus-{offset_seconds}s.ppm"
    record = {
        "index": index,
        "offset_seconds": offset_seconds,
        "file": f"framebuffer/{name}",
        "guest_health_inferred": False,
    }
    try:
        dest_dir.mkdir(parents=True, exist_ok=True)
        qmp_screendump(socket_path, dest_dir / name)
        analysis = analyze_ppm_file(dest_dir / name, expected_dimensions)
    except FramebufferError as exc:
        record.update({"status": "failed", "code": exc.code})
        return record
    except OSError:
        record.update({"status": "failed", "code": "capture-io-error"})
        return record
    record.update({"status": "captured", **analysis})
    return record


def summarize(anchor_marker: str | None,
              anchor_seconds: float | None,
              captures: list[dict]) -> dict:
    """Receipt annex for one boot's capture series.

    Honest states only: no anchor observed on serial means no capture
    was even attempted (a pre-transition frame would be firmware);
    captures taken but none graphical means the pixel channel saw no
    rendered graphical session. Neither state claims health either
    way -- ``guest_health_inferred`` is False by construction.
    """
    graphical = [c for c in captures
                 if c.get("classification") == "graphical"]
    series_varied = None
    if len(graphical) >= 2:
        series_varied = graphical[0]["sha256"] != graphical[-1]["sha256"]
    if anchor_marker is None:
        status = "no-graphics-anchor"
    elif graphical:
        status = "graphical-frame-captured"
    elif captures:
        status = "no-graphical-frame"
    else:
        status = "anchor-observed-no-captures"
    return {
        "status": status,
        "guest_health_inferred": False,
        "anchor_marker": anchor_marker,
        "anchor_seconds_from_qemu_launch": anchor_seconds,
        "captures_scheduled": len(CAPTURE_OFFSETS_SECONDS),
        "captures_taken": len(captures),
        "graphical_captures": len(graphical),
        "series_varied": series_varied,
        "captures": captures,
    }
