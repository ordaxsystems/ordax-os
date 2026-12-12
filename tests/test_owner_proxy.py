import os
import stat
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "system/surface/runtime"))
import owner_proxy as proxy  # noqa: E402


class OwnerProxyTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)

    def tearDown(self):
        self.tmp.cleanup()

    def test_set_status_env_and_clear(self):
        result = proxy.set_proxy(self.root, {
            "scheme": "http", "host": "proxy.escola.local", "port": 3128,
            "username": "aluno", "password": "segredo",
            "noProxy": ["localhost", ".interno.local", "10.0.0.0/8"]})
        self.assertTrue(result["ok"], result)
        self.assertTrue(result["proxy"]["hasPassword"])
        self.assertNotIn("segredo", str(result))
        env = proxy.proxy_env(self.root)
        self.assertEqual(env["http_proxy"],
                         "http://aluno:segredo@proxy.escola.local:3128")
        self.assertIn(".interno.local", env["no_proxy"])
        cfg = self.root / "ordax/proxy.json"
        env_file = self.root / "ordax/proxy.env"
        self.assertEqual(stat.S_IMODE(cfg.stat().st_mode), 0o600)
        self.assertEqual(stat.S_IMODE(env_file.stat().st_mode), 0o600)
        self.assertIn("export http_proxy=", env_file.read_text())
        environ = {"http_proxy": "old"}
        proxy.apply_proxy_env(self.root, environ)
        self.assertIn("proxy.escola.local", environ["https_proxy"])
        cleared = proxy.clear_proxy(self.root)
        self.assertFalse(cleared["configured"])
        self.assertFalse(cfg.exists())
        self.assertFalse(env_file.exists())
        proxy.apply_proxy_env(self.root, environ)
        self.assertNotIn("http_proxy", environ)

    def test_validation_named(self):
        for bad, code in [
            ({"scheme": "ftp", "host": "p.local", "port": 21}, "proxy-scheme-invalid"),
            ({"host": "bad host!", "port": 3128}, "proxy-host-invalid"),
            ({"host": "p.local", "port": 0}, "proxy-port-invalid"),
            ({"host": "p.local", "port": 70000}, "proxy-port-invalid"),
            ({"host": "p.local", "port": True}, "proxy-port-invalid"),
            ({"host": "p.local", "port": 3128, "password": "x"},
             "proxy-username-invalid"),
            ({"host": "p.local", "port": 3128, "noProxy": ["$(rm -rf)"]},
             "proxy-no-proxy-invalid"),
            ({"host": "p.local", "port": 3128, "noProxy": ["a;b"]},
             "proxy-no-proxy-invalid"),
        ]:
            result = proxy.set_proxy(self.root, bad)
            self.assertFalse(result["ok"], bad)
            self.assertIn(code, [e["code"] for e in result["errors"]], bad)
        self.assertFalse(proxy.proxy_status(self.root)["configured"])

    def test_socks_and_ipv6_and_unreadable(self):
        result = proxy.set_proxy(self.root, {
            "scheme": "socks5h", "host": "::1", "port": 1080})
        self.assertTrue(result["ok"], result)
        self.assertEqual(proxy.proxy_env(self.root)["all_proxy"],
                         "socks5h://[::1]:1080")
        cfg = self.root / "ordax/proxy.json"
        cfg.write_text("{broken")
        status = proxy.proxy_status(self.root)
        self.assertFalse(status["ok"])
        self.assertEqual(status["errors"][0]["code"], "proxy-config-unreadable")
        self.assertEqual(proxy.proxy_env(self.root), {})

    def test_host_wiring(self):
        root = Path(__file__).resolve().parents[1]
        host = (root / "system/surface/runtime/native_host_server.py").read_text()
        self.assertIn("OWNER_PROXY_PATH", host)
        self.assertIn("_owner_proxy_action", host)
        surface = (root / "system/surface/bin/ordax-surface").read_text()
        self.assertIn('"$STATE_ROOT/proxy.env"', surface)
        pull = (root / "bootstrap/dev-base/ordax-pull").read_text()
        self.assertIn('"$STATE_DIR/proxy.env"', pull)


if __name__ == "__main__":
    unittest.main()
