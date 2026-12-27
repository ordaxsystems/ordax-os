"""Typed text becomes a public address or a search, never a local target."""
import ast
import ipaddress
import json
import re
import socket
import unittest
from pathlib import Path
from urllib.parse import quote_plus, urlsplit

RUNTIME = Path(__file__).resolve().parents[1] / "system/surface/runtime"


def load():
    namespace = {"json": json, "ipaddress": ipaddress, "socket": socket, "urlsplit": urlsplit, "quote_plus": quote_plus}
    for name, wanted in (("native_internet_navigation", {
            "MAX_URI_LENGTH", "TOP_LEVEL_NETWORK_SCHEMES", "LOCAL_HOST_SUFFIXES",
            "public_network_uri", "allowed_external_uri"}),
            ("owner_browser", {"HOME_URL", "MAX_ADDRESS_CHARS", "address_to_url"}),
            ("external_web_content", {"PRIVATE_HOST_PATTERNS", "private_network_rules"})):
        tree = ast.parse((RUNTIME / f"{name}.py").read_text(encoding="utf-8"))
        body = [ast.parse("from __future__ import annotations").body[0]] + [
            node for node in tree.body
            if getattr(node, "name", None) in wanted
            or (isinstance(node, ast.Assign) and node.targets[0].id in wanted)]
        exec(compile(ast.Module(body=body, type_ignores=[]), name, "exec"), namespace)
    return namespace


class OwnerBrowserAddressTests(unittest.TestCase):
    def test_addresses_searches_and_refusals(self):
        to_url = load()["address_to_url"]
        self.assertEqual(to_url(" github.com/ordaxsystems "), "https://github.com/ordaxsystems")
        self.assertEqual(to_url("http://example.org"), "http://example.org")
        self.assertEqual(to_url("driver wifi & usb"), "https://duckduckgo.com/?q=driver+wifi+%26+usb")
        for refused in ("", "http://127.0.0.1:8765/", "http://192.168.0.1/", "file:///etc/passwd"):
            self.assertIsNone(to_url(refused), refused)

    def test_pages_cannot_reach_the_system_or_the_lan(self):
        rules = json.loads(load()["private_network_rules"]())
        self.assertEqual({rule["action"]["type"] for rule in rules}, {"block"})
        blocked = lambda url: any(re.match(rule["trigger"]["url-filter"], url) for rule in rules)
        for url in ("http://127.0.0.1:8765/x", "ws://localhost:1/", "http://192.168.100.1/",
                    "http://172.16.0.1/", "http://172.31.9.9/", "https://ordax.local/", "http://[::1]/",
                    "http://localhost./", "http://roteador/", "http://100.100.1.1/"):
            self.assertTrue(blocked(url), url)
        for url in ("https://github.com/", "https://172.15.0.1/", "https://10x.example.org/",
                    "https://example.org/?u=http://127.0.0.1/", "https://localhost.example.org/",
                    "https://100.63.0.1/", "https://100.128.0.1/"):
            self.assertFalse(blocked(url), url)


if __name__ == "__main__":
    unittest.main()
