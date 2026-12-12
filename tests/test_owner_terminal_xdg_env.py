"""Terminal env: XDG base dirs rooted at the host home must follow
HOME into the owner's persistent home — they override HOME per spec,
so rebasing HOME alone left git/CLI config, data and cache in /root."""
import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1]
                       / "system" / "surface" / "runtime"))
import native_host_server as host  # noqa: E402

BASE = {"PATH": "/usr/bin:/bin", "HOME": "/root", "TERM": "xterm"}


class TerminalXdgEnvTest(unittest.TestCase):
    def run_term(self, command, env, cwd=None):
        with mock.patch.dict(os.environ, env, clear=True):
            return host.run_owner_terminal(command, cwd=cwd)

    def test_xdg_dirs_rooted_at_host_home_are_rebased(self):
        with tempfile.TemporaryDirectory() as tmp:
            state = Path(tmp)
            (state / "home").mkdir()
            result = self.run_term(
                'echo "CFG=$XDG_CONFIG_HOME DATA=$XDG_DATA_HOME'
                ' CACHE=$XDG_CACHE_HOME STATE=$XDG_STATE_HOME"',
                {**BASE,
                 "XDG_CONFIG_HOME": "/root/.config",
                 "XDG_DATA_HOME": "/root/.local/share",
                 "XDG_CACHE_HOME": "/root/.cache",
                 "XDG_STATE_HOME": "/root/.local/state"},
                cwd=state)
            home = state / "home"
            self.assertIn(f"CFG={home}/.config", result["stdout"])
            self.assertIn(f"DATA={home}/.local/share", result["stdout"])
            self.assertIn(f"CACHE={home}/.cache", result["stdout"])
            self.assertIn(f"STATE={home}/.local/state", result["stdout"])

    def test_xdg_runtime_dir_is_never_rebased(self):
        with tempfile.TemporaryDirectory() as tmp:
            state = Path(tmp)
            (state / "home").mkdir()
            result = self.run_term(
                'echo "RT=$XDG_RUNTIME_DIR"',
                {**BASE, "XDG_RUNTIME_DIR": "/run/user/0",
                 "XDG_CONFIG_HOME": "/root/.config"},
                cwd=state)
            self.assertIn("RT=/run/user/0", result["stdout"])

    def test_xdg_pointing_elsewhere_is_an_explicit_choice(self):
        with tempfile.TemporaryDirectory() as tmp:
            state = Path(tmp)
            (state / "home").mkdir()
            result = self.run_term(
                'echo "CFG=$XDG_CONFIG_HOME"',
                {**BASE, "XDG_CONFIG_HOME": "/mnt/dados/config"},
                cwd=state)
            self.assertIn("CFG=/mnt/dados/config", result["stdout"])

    def test_no_xdg_vars_stays_unset(self):
        with tempfile.TemporaryDirectory() as tmp:
            state = Path(tmp)
            (state / "home").mkdir()
            result = self.run_term(
                'echo "CFG=${XDG_CONFIG_HOME-vazio} HOME=$HOME"',
                dict(BASE), cwd=state)
            self.assertIn(f"CFG=vazio HOME={state / 'home'}",
                          result["stdout"])


if __name__ == "__main__":
    unittest.main()
