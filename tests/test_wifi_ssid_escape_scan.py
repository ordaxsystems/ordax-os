#!/usr/bin/env python3
"""Regressions: iw-escaped SSIDs, bounded scan retry, rfkill status.

iw prints every non-printable SSID byte (and the backslash itself) as
\\xNN, so an accented SSID arrives as 'Casa Jo\\xc3\\xa3o'. Both the
Surface host parser and the console ordax-network path used that text
as the SSID itself: the PSK was derived for a network that does not
exist, authentication could never succeed, and the owner was told to
check the password.
"""

from __future__ import annotations

import importlib.util
from pathlib import Path
import re
import subprocess
import unittest

ROOT = Path(__file__).resolve().parents[1]
SERVER = ROOT / "system" / "surface" / "runtime" / "native_host_server.py"
NETWORK = ROOT / "bootstrap" / "dev-base" / "ordax-network"

spec = importlib.util.spec_from_file_location("ordax_wifi_ssid_escape_test", SERVER)
native_host = importlib.util.module_from_spec(spec)
assert spec.loader is not None
spec.loader.exec_module(native_host)


class IwSsidEscapeTest(unittest.TestCase):
    def test_accented_ssid_decodes_from_iw_escapes(self) -> None:
        self.assertEqual(native_host.decode_iw_ssid(r"Casa Jo\xc3\xa3o"), "Casa João")

    def test_literal_backslash_ssid_round_trips(self) -> None:
        # iw escapes the backslash itself, so the encoding is unambiguous.
        self.assertEqual(native_host.decode_iw_ssid(r"a\x5cxc3"), r"a\xc3")

    def test_invalid_utf8_ssid_is_rejected_not_guessed(self) -> None:
        self.assertIsNone(native_host.decode_iw_ssid(r"Casa \xff\xfe"))

    def test_scan_and_link_preserve_edge_spaces_and_accents(self) -> None:
        scan = (
            "BSS aa:aa:aa:aa:aa:01(on wlan0)\n"
            "\tsignal: -40.00 dBm\n"
            "\tSSID: Casa Jo\\xc3\\xa3o\n"
            "\tRSN:\n"
            "\t\tAuthentication suites: PSK\n"
            "BSS bb:bb:bb:bb:bb:02(on wlan0)\n"
            "\tsignal: -55.00 dBm\n"
            "\tSSID:  Casa \n"
            "\tRSN:\n"
            "\t\tAuthentication suites: PSK\n"
        )
        networks = native_host.parse_iw_scan(scan, current_ssid=None, saved_ssid=None)
        self.assertEqual([entry["ssid"] for entry in networks], ["Casa João", " Casa "])
        self.assertEqual(
            native_host.parse_iw_link("Connected to aa (on wlan0)\n\tSSID:  Casa \n"),
            " Casa ",
        )


class ConsoleNetworkSsidEscapeTest(unittest.TestCase):
    def test_shell_decoder_reproduces_exact_ssid_bytes(self) -> None:
        text = NETWORK.read_text(encoding="utf-8")
        match = re.search(r"\n(decode_ssid_escaped\(\) \{.*?\n\})\n", text, re.S)
        self.assertIsNotNone(match)
        script = match.group(1) + '\ndecode_ssid_escaped "$1"\n'
        for escaped, expected in (
            (r"Casa Jo\xc3\xa3o", "Casa João".encode()),
            (r"a\x5cxc3", rb"a\xc3"),
            (r"\x20Casa\x20", b" Casa "),
            ("Minha Casa", b"Minha Casa"),
        ):
            result = subprocess.run(
                ["/bin/sh", "-c", script, "sh", escaped],
                check=True,
                capture_output=True,
            )
            self.assertEqual(result.stdout, expected, escaped)

    def test_candidate_conf_uses_hex_ssid_and_decoded_psk_input(self) -> None:
        text = NETWORK.read_text(encoding="utf-8")
        self.assertIn('ssid=$(decode_ssid_escaped "$selected_ssid")', text)
        self.assertIn('ssid_hex=$(ssid_hex_escaped "$selected_ssid")', text)
        self.assertIn('ssid=$ssid_hex', text)
        self.assertNotIn('gsub(/\\t/, " ", ssid)', text)

    def test_scan_is_bounded_and_retried(self) -> None:
        text = NETWORK.read_text(encoding="utf-8")
        self.assertIn(
            '/bin/busybox timeout -k 1 15 iw dev "$wifi" scan > "$SCAN_RAW_FILE"',
            text,
        )
        self.assertIn('while [ "$scan_attempt" -le 3 ]; do', text)
        self.assertIn("varredura Wi-Fi falhou (tentativa $scan_attempt/3)", text)
        self.assertNotIn('iw dev "$wifi" scan 2>/dev/null | awk', text)

    def test_rfkill_verdict_survives_startup_status_and_exits_named(self) -> None:
        text = NETWORK.read_text(encoding="utf-8")
        startup = text.index("write_network_status no-ip startup || true")
        rewrite = text.index("write_network_status rfkill-blocked wifi || true", startup)
        self.assertLess(startup, rewrite)
        self.assertIn("wifi_rfkill_blocked=1", text)
        wifi_gate = text.index('if [ "$wifi_rfkill_blocked" -eq 1 ]; then', rewrite)
        require_tools = text.index("require_wifi_tools || exit 1")
        self.assertLess(wifi_gate, require_tools)


if __name__ == "__main__":
    unittest.main()
