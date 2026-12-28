"""Behaviour of the fixes measured on the LOG-A143 stick (26/12)."""
import importlib.util
import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
AGENT = ROOT / "system/services/base-update/agent.sh"
NETWORK = ROOT / "bootstrap/dev-base/ordax-network"
CHANNEL = ROOT / "system/services/base-update/dev_channel.py"
SHA = "a" * 40


def shell_function(path, name):
    text = path.read_text()
    start = text.index(f"\n{name}() {{") + 1
    return text[start:text.index("\n}\n", start) + 3]


def sh(script):
    return subprocess.run(["/bin/sh", "-euc", script], capture_output=True, text=True, timeout=20)


class SeedSubpathTests(unittest.TestCase):
    def resolve(self, value):
        body = shell_function(AGENT, "is_sha") + shell_function(AGENT, "seed_root_subpath")
        return sh(f'{body}\nseed_root_subpath "{value}"').stdout

    def test_stick_layout_resolves_to_the_filesystem_root(self):
        self.assertEqual(self.resolve(f"/versions/{SHA}"), "/")

    def test_nested_and_plain_roots_are_unchanged(self):
        self.assertEqual(self.resolve(f"/ordax/versions/{SHA}"), "/ordax")
        self.assertEqual(self.resolve("/"), "/")
        self.assertEqual(self.resolve("/versions/nao-e-sha"), "/versions/nao-e-sha")


class SavedOnlyNetworkTests(unittest.TestCase):
    def test_unattended_mode_leaves_before_any_network_is_chosen(self):
        text = NETWORK.read_text()
        guard = text.index('if [ "$saved_only" -eq 1 ] &&\n')
        self.assertIn("autoconnect-paused", text[guard:guard + 200])
        rejected = text.index('[ "$saved_only" -eq 0 ] || exit 1')
        chooser = text.index("Melhor rede sera usada em 2s")
        self.assertLess(guard, rejected)
        self.assertLess(rejected, chooser)

    def test_soldered_radio_is_not_a_plugged_in_one(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            for port, kind in (("1-7", "hardwired"), ("1-2", "hotplug")):
                (root / f"usb/{port}/port").mkdir(parents=True)
                (root / f"usb/{port}/port/connect_type").write_text(kind + "\n")
            for name, path in (("wlan0", "1-7/1-7:1.0"), ("wlan1", "1-2/1-2.1/1-2.1:1.0")):
                (root / f"devices/usb1/{path}").mkdir(parents=True)
                (root / f"net/{name}").mkdir(parents=True)
                (root / f"net/{name}/device").symlink_to(root / f"devices/usb1/{path}")
            body = shell_function(NETWORK, "wifi_is_plugged_in") \
                .replace("/sys/class/net", f"{root}/net").replace("/sys/bus/usb/devices", f"{root}/usb")
            self.assertNotEqual(sh(f"{body}\nwifi_is_plugged_in wlan0").returncode, 0)
            self.assertEqual(sh(f"{body}\nwifi_is_plugged_in wlan1").returncode, 0)


class IdleWriteTests(unittest.TestCase):
    def test_an_unchanged_status_is_not_written_again(self):
        spec = importlib.util.spec_from_file_location(
            "orchestrator_idle", ROOT / "system/services/base-update/orchestrator.py")
        owner = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(owner)
        with tempfile.TemporaryDirectory() as directory:
            state = Path(directory)
            target = state / owner.STATUS_RELATIVE
            owner._atomic_status(state, {"status": "idle"})
            first = target.stat().st_ino, target.stat().st_mtime_ns
            owner._atomic_status(state, {"status": "idle"})
            self.assertEqual((target.stat().st_ino, target.stat().st_mtime_ns), first)
            owner._atomic_status(state, {"status": "blocked"})
            self.assertIn(b"blocked", target.read_bytes())


class QuietTelemetryTests(unittest.TestCase):
    def test_a_repeated_verdict_is_not_written_again(self):
        agent = ROOT / "system/services/telemetry/base-agent.sh"
        body = (shell_function(agent, "read_first_line") + shell_function(agent, "write_result")) \
            .replace("/bin/busybox ", "")
        with tempfile.TemporaryDirectory() as directory:
            target = Path(directory) / "last-result"
            script = f'LAST_RESULT_FILE="{target}"\n{body}\n'
            self.assertEqual(sh(script + "write_result ok").returncode, 0)
            inode = target.stat().st_ino
            self.assertEqual(sh(script + "write_result ok").returncode, 0)
            self.assertEqual(target.stat().st_ino, inode)
            sh(script + "write_result offline")
            self.assertEqual(target.read_text(), "offline\n")


class DesktopFirstTests(unittest.TestCase):
    def test_base_update_waits_for_the_desktop_but_never_forever(self):
        text = AGENT.read_text()
        start = text.index("SURFACE_HEARTBEAT_FILE=")
        block = text[start:text.index("\ndone\n", start) + 6].replace("/bin/busybox sleep 2", "sleep 0.1")
        self.assertLess(start, text.index("while :; do", start))
        result = sh('ORDAX_SURFACE_HEARTBEAT_FILE=/nao/existe ORDAX_BASE_DESKTOP_WAIT_SECONDS=6\n'
                    + block + 'echo "fim $desktop_wait"')
        self.assertEqual(result.stdout.strip(), "fim 0")


class CpuScalingTests(unittest.TestCase):
    def test_only_the_idle_governor_is_replaced(self):
        init = ROOT / "bootstrap/dev-base/ordax-dev-init"
        text = init.read_text()
        self.assertLess(text.index("\nenable_cpu_scaling\n"), text.index("boot_timing_mark rootfs_selected"))
        with tempfile.TemporaryDirectory() as directory:
            files = {}
            for cpu, value in (("cpu0", "userspace"), ("cpu1", "performance")):
                files[cpu] = Path(directory) / cpu / "cpufreq/scaling_governor"
                files[cpu].parent.mkdir(parents=True)
                files[cpu].write_text(value + "\n")
            result = sh(f'ORDAX_CPU_ROOT="{directory}"\n' + shell_function(init, "enable_cpu_scaling")
                        + "enable_cpu_scaling\nORDAX_CPU_ROOT=/nao/existe\nenable_cpu_scaling")
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertEqual(files["cpu0"].read_text(), "schedutil\n")
            self.assertEqual(files["cpu1"].read_text(), "performance\n")


class FreeSpaceTests(unittest.TestCase):
    def test_a_download_that_would_fill_the_stick_is_refused(self):
        spec = importlib.util.spec_from_file_location("dev_channel_space", CHANNEL)
        channel = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(channel)
        manifest = {"$schema": channel.LEGACY_SCHEMA, "rootfs": {"size": 300 << 20}, "kernel": {"size": 10 << 20}}
        for free, refused in ((400 << 20, True), (500 << 20, False)):
            with mock.patch.object(channel.shutil, "disk_usage", return_value=mock.Mock(free=free)):
                if refused:
                    with self.assertRaises(channel.DevBaseChannelError):
                        channel._require_free_space(Path("/"), manifest, ["kernel", "rootfs"])
                else:
                    channel._require_free_space(Path("/"), manifest, ["kernel", "rootfs"])


class SurfaceCacheStaysOffTheStick(unittest.TestCase):
    def test_no_stick_cache_and_a_bounded_one_in_ram(self):
        launcher = (ROOT / "system/surface/bin/ordax-surface").read_text()
        host = (ROOT / "system/surface/runtime/ordax_browser_host.py").read_text()
        self.assertNotIn("--surface-cache-root", launcher + host)
        self.assertIn('rm -rf "$PERSISTENT_USER_HOME/.cache/surface"', launcher)
        self.assertIn('surface_profile_cache = os.path.join(self.cache_root, "surface")', host)
        self.assertIn('"--cache-root", default="/run/', host)
        created = host.index("self.surface_context = WebKit2.WebContext")
        model = host.index("set_cache_model(WebKit2.CacheModel.DOCUMENT_BROWSER)")
        self.assertTrue(created < model < host.index("WebView.new_with_context(self.surface_context)"))


if __name__ == "__main__":
    unittest.main()
