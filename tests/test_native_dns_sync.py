"""Prove post-DHCP DNS sync without network, secrets or physical disks."""
from pathlib import Path
import subprocess
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
SYNC = ROOT / "system/surface/runtime/resolver_sync.sh"


class NativeDnsSyncTests(unittest.TestCase):
    def run_sync(self, runtime, log, source, success):
        command = subprocess.run(
            ["sh", str(SYNC), str(runtime), str(log), str(source)],
            text=True, capture_output=True,
        )
        self.assertEqual(command.returncode == 0, success, command.stderr)
        return command

    def test_dhcp_dns_is_applied_after_surface_already_started(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            runtime = root / "runtime"
            etc = runtime / "etc"
            etc.mkdir(parents=True)
            guest = etc / "resolv.conf"
            guest.write_text("nameserver 127.0.0.53\n", encoding="utf-8")
            host = root / "host-resolv.conf"
            log = root / "sync.log"
            host.write_text("nameserver 10.0.2.3\n", encoding="utf-8")
            self.run_sync(runtime, log, host, True)
            self.assertEqual(guest.read_text(encoding="utf-8"), "nameserver 10.0.2.3\n")
            host.write_text("nameserver 192.168.1.1\n", encoding="utf-8")
            self.run_sync(runtime, log, host, True)
            self.assertEqual(guest.read_text(encoding="utf-8"), "nameserver 192.168.1.1\n")
            self.assertEqual(guest.stat().st_mode & 0o777, 0o644)

    def test_stub_only_bad_or_missing_dns_never_overwrites_last_known_good(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            runtime = root / "runtime"
            etc = runtime / "etc"
            etc.mkdir(parents=True)
            guest = etc / "resolv.conf"
            guest.write_text("nameserver 10.0.2.3\n", encoding="utf-8")
            host = root / "host-resolv.conf"
            log = root / "sync.log"
            for content in ("nameserver 127.0.0.53\n", "nameserver ::1\n",
                            "search example.invalid\n", "", "x" * 16385):
                with self.subTest(source=content[:32]):
                    host.write_text(content, encoding="utf-8")
                    self.run_sync(runtime, log, host, False)
                    self.assertEqual(guest.read_text(encoding="utf-8"), "nameserver 10.0.2.3\n")
            host.unlink()
            self.run_sync(runtime, log, host, False)
            self.assertEqual(guest.read_text(encoding="utf-8"), "nameserver 10.0.2.3\n")
            self.assertFalse(list(etc.glob(".resolv.conf.ordax.*")))

    def test_stub_nameserver_is_filtered_when_a_real_server_follows(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            etc = root / "runtime/etc"
            etc.mkdir(parents=True)
            guest = etc / "resolv.conf"
            guest.write_text("nameserver 10.0.2.3\n", encoding="utf-8")
            host = root / "host"
            host.write_text(
                "nameserver 127.0.0.53\noptions edns0 trust-ad\n"
                "nameserver 192.168.1.1\nsearch lan\n",
                encoding="utf-8")
            self.run_sync(root / "runtime", root / "log", host, True)
            self.assertEqual(
                guest.read_text(encoding="utf-8"),
                "options edns0 trust-ad\nnameserver 192.168.1.1\nsearch lan\n")

    def test_non_ip_nameserver_tokens_never_replace_last_known_good(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            etc = root / "runtime/etc"
            etc.mkdir(parents=True)
            guest = etc / "resolv.conf"
            guest.write_text("nameserver 10.0.2.3\n", encoding="utf-8")
            host = root / "host"
            for content in ("nameserver deadbeef\n",
                            "nameserver 999.999.999.999\n",
                            "nameserver ::1\n",
                            "nameserver 0:0:0:0:0:0:0:1\n",
                            "nameserver 0.0.0.0\n",
                            "nameserver ::\n",
                            "nameserver fe80::1%eth0\n"):
                with self.subTest(source=content.strip()):
                    host.write_text(content, encoding="utf-8")
                    self.run_sync(root / "runtime", root / "log", host, False)
                    self.assertEqual(guest.read_text(encoding="utf-8"),
                                     "nameserver 10.0.2.3\n")

    def test_loopback_and_invalid_lines_drop_but_valid_servers_survive(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            etc = root / "runtime/etc"
            etc.mkdir(parents=True)
            guest = etc / "resolv.conf"
            guest.write_text("nameserver 10.0.2.3\n", encoding="utf-8")
            host = root / "host"
            host.write_text(
                "nameserver 127.5.6.7\nnameserver 1::2::3\n"
                "nameserver ::ffff:192.168.0.1\nnameserver 9.9.9.9\n",
                encoding="utf-8")
            self.run_sync(root / "runtime", root / "log", host, True)
            self.assertEqual(
                guest.read_text(encoding="utf-8"),
                "nameserver ::ffff:192.168.0.1\nnameserver 9.9.9.9\n")

    def test_ipv6_dns_remains_supported(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            etc = root / "runtime/etc"
            etc.mkdir(parents=True)
            host = root / "host"
            host.write_text("nameserver 2606:4700:4700::1111\n", encoding="utf-8")
            self.run_sync(root / "runtime", root / "log", host, True)
            self.assertEqual((etc / "resolv.conf").read_text(encoding="utf-8"),
                             "nameserver 2606:4700:4700::1111\n")


if __name__ == "__main__":
    unittest.main()
