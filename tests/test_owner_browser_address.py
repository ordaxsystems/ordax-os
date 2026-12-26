"""Typed text becomes a public address or a search, never a local target."""
import ast
import ipaddress
import socket
import unittest
from pathlib import Path
from urllib.parse import quote_plus, urlsplit

RUNTIME = Path(__file__).resolve().parents[1] / "system/surface/runtime"


def load():
    namespace = {"ipaddress": ipaddress, "socket": socket, "urlsplit": urlsplit, "quote_plus": quote_plus}
    for name, wanted in (("native_internet_navigation", {
            "MAX_URI_LENGTH", "TOP_LEVEL_NETWORK_SCHEMES", "LOCAL_HOST_SUFFIXES",
            "public_network_uri", "allowed_external_uri"}),
            ("owner_browser", {"HOME_URL", "MAX_ADDRESS_CHARS", "address_to_url"})):
        tree = ast.parse((RUNTIME / f"{name}.py").read_text(encoding="utf-8"))
        body = [ast.parse("from __future__ import annotations").body[0]] + [
            node for node in tree.body
            if getattr(node, "name", None) in wanted
            or (isinstance(node, ast.Assign) and node.targets[0].id in wanted)]
        exec(compile(ast.Module(body=body, type_ignores=[]), name, "exec"), namespace)
    return namespace["address_to_url"]


class OwnerBrowserAddressTests(unittest.TestCase):
    def test_addresses_searches_and_refusals(self):
        to_url = load()
        self.assertEqual(to_url(" github.com/ordaxsystems "), "https://github.com/ordaxsystems")
        self.assertEqual(to_url("http://example.org"), "http://example.org")
        self.assertEqual(to_url("driver wifi & usb"), "https://duckduckgo.com/?q=driver+wifi+%26+usb")
        for refused in ("", "http://127.0.0.1:8765/", "http://192.168.0.1/", "file:///etc/passwd"):
            self.assertIsNone(to_url(refused), refused)


if __name__ == "__main__":
    unittest.main()
