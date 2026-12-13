#!/usr/bin/env python3
"""QMP framebuffer capture: strict PPM, content classification, and
anchored series -- with synthetic frames and a fake QMP server.

No QEMU runs here. The regressions are the ones issue #1745 names:
fragmented monitor replies, unavailable monitor, truncated PPM, and
captures before/after the graphics transition (firmware must never
classify as graphical Surface evidence). The screenshot is annex
only: guest_health_inferred is False in every record, and the
serial-owned verdict path in prove_boot is untouched by it.
"""

from __future__ import annotations

import importlib.util
import inspect
import json
from pathlib import Path
import socket
import tempfile
import threading
import time
import unittest


ROOT = Path(__file__).resolve().parents[1]


def _load(name, relative):
    spec = importlib.util.spec_from_file_location(name, ROOT / relative)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


fb = _load("ordax_framebuffer_capture",
           "tools/owner-usb-dev-image/framebuffer_capture.py")
prove_boot = _load("ordax_prove_boot",
                   "tools/owner-usb-dev-image/prove_boot.py")


def make_ppm(width, height, pixel) -> bytes:
    payload = bytearray()
    for y in range(height):
        for x in range(width):
            payload += bytes(pixel(x, y))
    return f"P6\n{width} {height}\n255\n".encode() + bytes(payload)


def graphical_ppm() -> bytes:
    return make_ppm(64, 48, lambda x, y: (
        (x * 4) % 256, (y * 5) % 256, ((x + y) * 3) % 256))


def console_ppm() -> bytes:
    # VGA-text look: black field, sparse white glyph pixels, 2 colors.
    return make_ppm(64, 48, lambda x, y: (
        (255, 255, 255) if x % 8 == 0 and y % 12 < 8 else (0, 0, 0)))


class PpmValidationTests(unittest.TestCase):
    def test_graphical_frame_classifies_graphical(self):
        analysis = fb.analyze_ppm(graphical_ppm())
        self.assertEqual(analysis["classification"], "graphical")
        self.assertEqual((analysis["width"], analysis["height"]), (64, 48))
        self.assertGreater(analysis["distinct_colors_sampled"], 32)
        self.assertEqual(analysis["payload_bytes"], 64 * 48 * 3)

    def test_blank_frames_are_not_graphical(self):
        for value in (0, 255):
            analysis = fb.analyze_ppm(
                make_ppm(32, 32, lambda x, y, v=value: (v, v, v)))
            self.assertEqual(analysis["classification"], "blank")

    def test_console_like_frame_is_not_graphical(self):
        # This is the SeaBIOS shape: text-mode content must never be
        # accepted as a rendered graphical session.
        analysis = fb.analyze_ppm(console_ppm())
        self.assertEqual(analysis["classification"], "console-like")

    def test_truncated_ppm_is_named_failure(self):
        data = b"P6\n100 100\n255\n" + b"\x00" * 100
        with self.assertRaises(fb.FramebufferError) as caught:
            fb.analyze_ppm(data)
        self.assertEqual(caught.exception.code, "ppm-truncated")

    def test_oversized_ppm_is_named_failure(self):
        original = fb.MAX_PPM_BYTES
        fb.MAX_PPM_BYTES = 1024
        try:
            with self.assertRaises(fb.FramebufferError) as caught:
                fb.analyze_ppm(graphical_ppm())
            self.assertEqual(caught.exception.code, "ppm-oversized")
        finally:
            fb.MAX_PPM_BYTES = original

    def test_bad_magic_maxval_and_trailing_bytes(self):
        with self.assertRaises(fb.FramebufferError) as caught:
            fb.analyze_ppm(b"P3\n1 1\n255\n\x00\x00\x00")
        self.assertEqual(caught.exception.code, "ppm-bad-magic")
        with self.assertRaises(fb.FramebufferError) as caught:
            fb.analyze_ppm(b"P6\n1 1\n65535\n" + b"\x00" * 6)
        self.assertEqual(caught.exception.code, "ppm-unsupported-maxval")
        with self.assertRaises(fb.FramebufferError) as caught:
            fb.analyze_ppm(graphical_ppm() + b"\x00")
        self.assertEqual(caught.exception.code,
                         "ppm-payload-size-mismatch")

    def test_header_comment_is_accepted(self):
        data = graphical_ppm().replace(
            b"P6\n", b"P6\n# qemu screendump\n", 1)
        self.assertEqual(fb.analyze_ppm(data)["classification"],
                         "graphical")


class QemuAudioDeviceTests(unittest.TestCase):
    def test_hda_device_rides_the_framebuffer_flag(self):
        # Plumbing proof only: with --framebuffer the guest gains
        # an emulated HDA playback device on a silent backend, so
        # the splash launcher's one-shot /dev/snd gate can pass in
        # QEMU. The devices must ride the same fb gate as the QMP
        # socket; without the flag the command is unchanged.
        source = inspect.getsource(prove_boot._run_qemu_boot)
        fb_block = source[source.index("if fb is not None:"):]
        fb_block = fb_block[:fb_block.index("\n    log = ")]
        self.assertIn('"-qmp"', fb_block)
        self.assertIn('"-audiodev", "none,id=ordaxaudio"', fb_block)
        self.assertIn('"intel-hda,id=ordaxhda"', fb_block)
        self.assertIn('"hda-duplex,bus=ordaxhda.0,audiodev=ordaxaudio"',
                      fb_block)


class _InstantProcess:
    """QEMU stand-in that has already exited: the boot poll sees
    poll() == 0 on its first pass and the run ends as qemu-exited,
    so the captured argv is the whole observation."""

    def poll(self):
        return 0

    def terminate(self):
        pass

    def kill(self):
        pass

    def wait(self, timeout=None):
        return 0


class _StubShutdown:
    """guest_shutdown stand-in: records the ending call, performs
    no QMP and no terminate ladder."""

    def __init__(self):
        self.calls = []

    def finish_boot(self, process, qmp_socket,
                    powerdown_deadline_seconds=60):
        self.calls.append((process, qmp_socket))
        return {"boot_end": "guest-exited-unrequested"}


class QemuGraphicsDeviceTests(unittest.TestCase):
    def _capture_command(self, root, **kwargs):
        captured = []

        def fake_popen(command, **popen_kwargs):
            captured.append(list(command))
            return _InstantProcess()

        original = prove_boot.subprocess.Popen
        prove_boot.subprocess.Popen = fake_popen
        try:
            prove_boot._run_qemu_boot(
                root / "OVMF_CODE.fd", root / "OVMF_VARS.fd",
                root / "disk.img", root / "serial.log",
                root / "stderr.log", "a" * 40, 150, 45,
                gs=_StubShutdown(), **kwargs)
        finally:
            prove_boot.subprocess.Popen = original
        self.assertEqual(len(captured), 1)
        return captured[0]

    def test_graphics_argv_mapping(self):
        # std is the historical default: no argv at all, so the
        # default QEMU command stays byte-identical. The virtio
        # values are exactly the device deltas of the #2613 matrix,
        # and an unknown device is a named ProofError, never a
        # silent fallback to std.
        self.assertEqual(prove_boot.graphics_argv("std"), [])
        self.assertEqual(prove_boot.graphics_argv("virtio-vga"),
                         ["-vga", "virtio"])
        self.assertEqual(prove_boot.graphics_argv("virtio-gpu"),
                         ["-device", "virtio-gpu-pci"])
        with self.assertRaises(prove_boot.ProofError) as caught:
            prove_boot.graphics_argv("qxl")
        self.assertEqual(caught.exception.code,
                         "invalid-graphics-device")

    def test_default_command_presents_no_graphics_device(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            command = self._capture_command(root)
            self.assertNotIn("-vga", command)
            self.assertNotIn("virtio-gpu-pci", command)
            # No annex channel is open in this run, so the base
            # command is the whole command: it still ends at
            # -no-reboot, exactly as before the axis existed.
            self.assertEqual(command[-1], "-no-reboot")
            explicit = self._capture_command(root, graphics="std")
            self.assertEqual(explicit, command)

    def test_virtio_values_append_only_their_device_delta(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            command = self._capture_command(root, graphics="virtio-vga")
            self.assertEqual(command[-2:], ["-vga", "virtio"])
            command = self._capture_command(root, graphics="virtio-gpu")
            self.assertEqual(command[-2:], ["-device", "virtio-gpu-pci"])

    def test_prove_rejects_unknown_graphics_before_any_work(self):
        # Fail-closed at the door: an unknown device is named before
        # image verification or QEMU, never a silent std fallback.
        with self.assertRaises(prove_boot.ProofError) as caught:
            prove_boot.prove(Path("image.img"), Path("receipt.json"),
                             "a" * 40, Path("out.json"), graphics="qxl")
        self.assertEqual(caught.exception.code,
                         "invalid-graphics-device")


class _FakeQmpServer(threading.Thread):
    """One-shot QMP server: fragmented greeting, an interleaved
    async event before the capabilities reply, and a screendump that
    writes a prepared PPM to the requested filename."""

    def __init__(self, socket_path, ppm_bytes, error_on=None):
        super().__init__(daemon=True)
        self.socket_path = socket_path
        self.ppm_bytes = ppm_bytes
        self.error_on = error_on

    def _read_request(self, conn):
        decoder = json.JSONDecoder()
        text = ""
        while True:
            stripped = text.lstrip()
            if stripped:
                try:
                    message, _ = decoder.raw_decode(stripped)
                    return message
                except ValueError:
                    pass
            chunk = conn.recv(4096)
            if not chunk:
                raise ConnectionError("client closed")
            text += chunk.decode("utf-8")

    def run(self):
        server = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
        server.bind(str(self.socket_path))
        server.listen(1)
        conn, _ = server.accept()
        try:
            greeting = json.dumps({"QMP": {
                "major": 8, "minor": 0, "package": "fake-qmp"},
                "capabilities": []}).encode()
            # Fragmented greeting: the HMP-era bug class. The client
            # must reassemble, not choke on a partial object.
            for piece in (greeting[:7], greeting[7:20], greeting[20:]):
                conn.sendall(piece)
                time.sleep(0.02)
            while True:
                request = self._read_request(conn)
                command = request.get("execute")
                if command == "qmp_capabilities":
                    conn.sendall(json.dumps(
                        {"event": "RESET", "timestamp": {}}).encode())
                    conn.sendall(json.dumps({"return": {}}).encode())
                elif command == "screendump":
                    if self.error_on == "screendump":
                        conn.sendall(json.dumps({"error": {
                            "class": "GenericError",
                            "desc": "no console"}}).encode())
                        continue
                    target = Path(request["arguments"]["filename"])
                    target.write_bytes(self.ppm_bytes)
                    conn.sendall(json.dumps({"return": {}}).encode())
                else:
                    conn.sendall(json.dumps({"error": {
                        "class": "CommandNotFound",
                        "desc": command or ""}}).encode())
        finally:
            conn.close()
            server.close()


class QmpCaptureTests(unittest.TestCase):
    def test_fragmented_qmp_and_interleaved_event(self):
        with tempfile.TemporaryDirectory() as temp:
            work = Path(temp)
            sock = work / "qmp.sock"
            _FakeQmpServer(sock, graphical_ppm()).start()
            # Wait for the fake server to bind/listen: connecting before
            # the socket exists is a harness race, not a capture failure.
            for _ in range(100):
                if sock.exists():
                    break
                time.sleep(0.05)
            record = fb.capture_once(sock, work / "framebuffer", 0, 0)
            self.assertEqual(record["status"], "captured")
            self.assertEqual(record["classification"], "graphical")
            self.assertIs(record["guest_health_inferred"], False)
            self.assertTrue(
                (work / "framebuffer" / record["file"].split("/")[1])
                .is_file())

    def test_unavailable_socket_is_named_failure_not_exception(self):
        with tempfile.TemporaryDirectory() as temp:
            work = Path(temp)
            record = fb.capture_once(
                work / "absent.sock", work / "framebuffer", 0, 0)
            self.assertEqual(record["status"], "failed")
            self.assertEqual(record["code"], "qmp-unavailable")
            self.assertIs(record["guest_health_inferred"], False)

    def test_qmp_command_error_is_named_failure(self):
        with tempfile.TemporaryDirectory() as temp:
            work = Path(temp)
            sock = work / "qmp.sock"
            _FakeQmpServer(sock, graphical_ppm(),
                           error_on="screendump").start()
            for _ in range(100):
                if sock.exists():
                    break
                time.sleep(0.05)
            record = fb.capture_once(sock, work / "framebuffer", 0, 0)
            self.assertEqual(record["status"], "failed")
            self.assertEqual(record["code"], "qmp-command-error")


class SummaryAndAnchorTests(unittest.TestCase):
    def test_anchor_markers(self):
        firmware_only = "SeaBIOS (version 1.16)\nBooting from Hard Disk..."
        self.assertIsNone(prove_boot.graphics_anchor_marker(firmware_only))
        self.assertEqual(
            prove_boot.graphics_anchor_marker(
                "ORDAX_SURFACE_RUNTIME_HANDOFF=VERIFIED"),
            "ORDAX_SURFACE_RUNTIME_HANDOFF=VERIFIED")
        self.assertIn(
            "iniciando a Surface local",
            prove_boot.graphics_anchor_marker(
                "OrdaX: iniciando a Surface local sem internet..."))

    def test_summarize_states_are_honest(self):
        no_anchor = fb.summarize(None, None, [])
        self.assertEqual(no_anchor["status"], "no-graphics-anchor")
        self.assertIs(no_anchor["guest_health_inferred"], False)
        self.assertIsNone(no_anchor["series_varied"])

        def graphical(sha):
            return {"status": "captured", "classification": "graphical",
                    "sha256": sha, "guest_health_inferred": False}

        varied = fb.summarize("iniciando a Surface local", 12.5,
                              [graphical("a" * 64), graphical("b" * 64)])
        self.assertEqual(varied["status"], "graphical-frame-captured")
        self.assertIs(varied["series_varied"], True)
        static = fb.summarize("iniciando a Surface local", 12.5,
                              [graphical("a" * 64), graphical("a" * 64)])
        self.assertIs(static["series_varied"], False)

        console_only = fb.summarize(
            "iniciando a Surface local", 12.5,
            [{"status": "captured", "classification": "console-like",
              "sha256": "c" * 64, "guest_health_inferred": False}])
        self.assertEqual(console_only["status"], "no-graphical-frame")
        self.assertEqual(console_only["graphical_captures"], 0)

    def test_prove_framebuffer_defaults_off(self):
        parameter = inspect.signature(prove_boot.prove).parameters[
            "framebuffer"]
        self.assertIs(parameter.default, False)


if __name__ == "__main__":
    unittest.main()
