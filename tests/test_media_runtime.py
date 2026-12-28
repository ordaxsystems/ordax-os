import importlib.util
from pathlib import Path
import subprocess
import tempfile
import unittest
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]


def module(name, path):
    spec = importlib.util.spec_from_file_location(name, ROOT / path)
    result = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(result)
    return result


BUILDER_PATH = ROOT / "bootstrap/surface-runtime/build.py"
PROBE = module("media_runtime_probe_test", "system/surface/runtime/media_runtime_probe.py")


class MediaRuntimeTests(unittest.TestCase):
    def test_media_has_one_buildroot_owner_without_apk_or_proot(self):
        source=__import__("json").loads((ROOT/"bootstrap/surface-runtime/source.json").read_text())
        profile=(ROOT/"bootstrap/surface-runtime/configs/ordax_surface_defconfig").read_text()
        # The audio session owner is PipeWire + WirePlumber. Browser video
        # (2026-12-27) adds GStreamer through WebKit and daily use
        # (2026-12-28) Bluetooth audio with SBC; no PulseAudio daemon.
        required={
            "BR2_PACKAGE_PIPEWIRE=y",
            "BR2_PACKAGE_WIREPLUMBER=y",
            "BR2_PACKAGE_WEBKITGTK_MULTIMEDIA=y",
            "BR2_PACKAGE_BLUEZ5_UTILS=y",
            "BR2_PACKAGE_SBC=y",
        }
        self.assertTrue(required.issubset(set(profile.splitlines())))
        for dropped in ("BR2_PACKAGE_PULSEAUDIO_DAEMON=y","BR2_PACKAGE_LIBLC3=y"):
            self.assertNotIn(dropped,set(profile.splitlines()))
        # One sink route: pulsesink into the pipewire-pulse socket.
        self.assertIn("usr/lib/gstreamer-1.0/libgstpulseaudio.so",source["required_runtime_paths"])
        self.assertNotIn("usr/lib/gstreamer-1.0/libgstpipewire.so",source["required_runtime_paths"])
        self.assertIn("usr/lib/spa-0.2/bluez5/libspa-bluez5.so",source["required_runtime_paths"])
        builder=BUILDER_PATH.read_text()
        self.assertNotIn('"BR2_PACKAGE_LIBLC3=y"',builder)
        # audio-session.sh hard-requires pipewire-pulse; without this gate an
        # image could ship without it and silently fall back to no routing.
        self.assertIn("usr/bin/pipewire-pulse",source["required_runtime_paths"])
        self.assertFalse(source["package_manager_in_runtime_allowed"])
        self.assertNotIn("apk add",BUILDER_PATH.read_text())
        launcher=(ROOT/"system/surface/bin/ordax-surface").read_text()
        self.assertNotIn("/sbin/apk",launcher)

    def test_pipewire_runtime_does_not_replace_wayland_runtime_directory(self):
        launcher = (ROOT / "system/surface/bin/ordax-surface").read_text()
        session = (ROOT / "system/surface/runtime/audio-session.sh").read_text()
        self.assertIn('export XDG_RUNTIME_DIR="$SESSION_DIR"', launcher)
        self.assertIn('XDG_RUNTIME_DIR=${XDG_RUNTIME_DIR:-/run/ordax-surface}', session)
        self.assertIn('export PIPEWIRE_RUNTIME_DIR=$audio_session_dir', session)
        self.assertNotIn('XDG_RUNTIME_DIR=$audio_session_dir', session)
        # Readiness must poll the socket PipeWire actually creates:
        # PIPEWIRE_RUNTIME_DIR/pipewire-0. Polling the Wayland runtime dir
        # timed out every boot and silently disabled session audio.
        self.assertIn('[ -S "$PIPEWIRE_RUNTIME_DIR/pipewire-0" ]', session)
        self.assertNotIn('[ -S "$XDG_RUNTIME_DIR/pipewire-0" ]', session)
        self.assertIn('rm -f "$PIPEWIRE_RUNTIME_DIR/pipewire-0"', session)

    def test_probe_tests_container_decoding_and_never_opens_capture_or_speakers(self):
        with mock.patch.object(PROBE.subprocess, "run", return_value=mock.Mock(returncode=0)) as run:
            result = PROBE.probe()
        self.assertTrue(result["passed"])
        self.assertFalse(result["physicalPlaybackProven"])
        self.assertFalse(result["captureActivated"])
        self.assertTrue({"pulsesink", "pipewiresink", "pipewiresrc"}.issubset(PROBE.REQUIRED_ELEMENTS))
        self.assertEqual(len(result["checks"]), len(PROBE.REQUIRED_ELEMENTS) + 2 * len(PROBE.FIXTURES))
        for call in run.call_args_list:
            args = call.args[0]
            self.assertIn(args[0], {"gst-inspect-1.0", "gst-launch-1.0"})
            if args[0] == "gst-launch-1.0":
                self.assertTrue("filesink" in args or "fakesink" in args)
                self.assertFalse({"alsasrc", "pulsesrc", "v4l2src", "autoaudiosink", "alsasink"}.intersection(args))
            self.assertEqual(call.kwargs["timeout"], 20)
            self.assertNotIn("shell", call.kwargs)

    def test_probe_reports_missing_tools_failed_decoders_and_timeouts(self):
        for failure in (OSError("missing"), subprocess.TimeoutExpired("gst-launch-1.0", 20)):
            with mock.patch.object(PROBE.subprocess, "run", side_effect=failure):
                self.assertFalse(PROBE.probe()["passed"])
        with mock.patch.object(PROBE.subprocess, "run", return_value=mock.Mock(returncode=1)):
            self.assertFalse(PROBE.probe()["passed"])


class AudioSessionSupervisionTests(unittest.TestCase):
    def test_a_video_never_inherits_the_volume_of_the_last_one(self):
        script = (ROOT / "system/surface/runtime/audio-session.sh").read_text(encoding="utf-8")
        self.assertIn("node.stream.restore-props = false", script)
        self.assertLess(script.index("50-ordax-streams.conf"), script.index("\nstart_wireplumber\n"))

    def test_readiness_falls_back_to_the_socket_without_a_timeout_applet(self):
        # The runtime BusyBox ships no timeout: pactl alone must not decide.
        script = (ROOT / "system/surface/runtime/audio-session.sh").read_text(encoding="utf-8")
        self.assertIn("[ -x /usr/bin/pactl ] && /bin/busybox timeout 1 /bin/busybox true", script)
        self.assertIn('[ -S "$PULSE_RUNTIME_PATH/native" ]', script)

    def test_daemons_restart_bounded_and_state_persists(self):
        session = (ROOT / "system/surface/runtime/audio-session.sh").read_text()
        # Persistent WirePlumber/PipeWire state in the bound user home, not
        # HOME=/root inside the read-only runtime chroot.
        self.assertIn("audio_state_home=/var/lib/ordax-user/audio-state", session)
        self.assertIn("XDG_STATE_HOME=$audio_state_home/state", session)
        self.assertIn("XDG_CONFIG_HOME=$audio_state_home/config", session)
        # One launch path shared by initial start and restart.
        for helper in ("start_pipewire", "start_wireplumber", "start_pulse"):
            self.assertIn(f"{helper}() {{", session)
        # Bounded in-session restart for every daemon; PipeWire restart
        # brings its dependents back on the same exported sockets.
        self.assertIn("audio_restart_limit=5", session)
        for name in ("pipewire", "wireplumber", "pulse"):
            self.assertIn(f"{name}_restarts=$(({name}_restarts + 1))", session)
        self.assertIn("restart limit reached", session)
        # Supervision watches the Surface too and preserves its exit status.
        self.assertIn('while kill -0 "$surface_pid"', session)
        self.assertIn('wait "$surface_pid" || session_status=$?', session)


class ProcessorWithoutAvxTests(unittest.TestCase):
    def options(self, flags):
        launcher = (ROOT / "system/surface/bin/ordax-surface").read_text(encoding="utf-8")
        start = launcher.index("if ! /bin/busybox grep -qw avx")
        snippet = launcher[start:launcher.index("\nfi\n", start) + 4].replace("/bin/busybox ", "")
        with tempfile.TemporaryDirectory() as directory:
            cpuinfo = Path(directory, "cpuinfo")
            cpuinfo.write_text(f"model name\t: x\nflags\t\t: {flags}\n", encoding="utf-8")
            return subprocess.run(["sh", "-eu", "-c", f"ORDAX_CPUINFO={cpuinfo}\n{snippet}env"], env={"PATH": "/usr/bin:/bin"},
                                  capture_output=True, text=True, check=True).stdout

    def test_webassembly_avoids_avx_only_where_the_processor_lacks_it(self):
        for name in ("JSC_useWasmIPIntLoopOSR=0", "JSC_useOMGJIT=0"):
            self.assertIn(name, self.options("fpu sse4_2 popcnt aes"))
            self.assertNotIn(name, self.options("fpu sse4_2 avx avx2"))
