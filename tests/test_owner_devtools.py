import importlib
import importlib.util
from functools import partial
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import threading
import unittest
from urllib.error import HTTPError
from urllib.request import Request, urlopen

ROOT = Path(__file__).resolve().parents[1]
RUNTIME = ROOT / "system" / "surface" / "runtime"
spec = importlib.util.spec_from_file_location(
    "owner_devtools", RUNTIME / "owner_devtools.py"
)
devtools = importlib.util.module_from_spec(spec)
spec.loader.exec_module(devtools)

HAS_GIT = shutil.which("git") is not None
HAS_SSH_KEYGEN = shutil.which("ssh-keygen") is not None


class OwnerDevtoolsTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        base = Path(self.tmp.name)
        self.checkout = base / "checkout"
        self.state = base / "state"
        self.checkout.mkdir()
        self.state.mkdir()
        self.tools = devtools.OwnerDevtools(
            checkout_roots=(self.checkout,), state_roots=(self.state,)
        )

    def tearDown(self):
        self.tmp.cleanup()

    def call(self, action, **payload):
        return self.tools.dispatch(action, payload)

    # -- editor --------------------------------------------------------

    def test_editor_crud_tree_binary_and_atomic_write(self):
        created = self.call(
            "editor.create", path=str(self.checkout / "a.txt"), content="ola\n"
        )
        self.assertTrue(created["ok"])
        read = self.call("editor.read", path=str(self.checkout / "a.txt"))
        self.assertEqual(read["content"], "ola\n")
        self.assertFalse(read["binary"])
        self.call("editor.write", path=str(self.checkout / "a.txt"), content="novo")
        self.assertEqual((self.checkout / "a.txt").read_text(), "novo")
        self.assertFalse(list(self.checkout.glob(".ordax-editor-*")))
        self.call("editor.create", path=str(self.checkout / "dir"), kind="directory")
        renamed = self.call(
            "editor.rename",
            **{"from": str(self.checkout / "a.txt"),
               "to": str(self.checkout / "dir/b.txt")},
        )
        self.assertTrue(renamed["ok"])
        tree = self.call("editor.tree", path=str(self.checkout))
        names = {entry["name"] for entry in tree["entries"]}
        self.assertIn("dir", names)
        self.assertIn("b.txt", names)
        (self.checkout / "bin.dat").write_bytes(b"\x00\x01\x02")
        binary = self.call("editor.read", path=str(self.checkout / "bin.dat"))
        self.assertTrue(binary["binary"])
        self.assertIsNone(binary["content"])
        with self.assertRaises(devtools.OwnerDevtoolsError):
            self.call("editor.delete", path=str(self.checkout / "dir"))
        self.call("editor.delete", path=str(self.checkout / "dir"), recursive=True)
        self.assertFalse((self.checkout / "dir").exists())

    def test_editor_traversal_and_symlink_escape_refused(self):
        outside = Path(self.tmp.name) / "outside.txt"
        outside.write_text("segredo")
        for action, payload in (
            ("editor.read", {"path": str(outside)}),
            ("editor.read", {"path": str(self.checkout / ".." / "outside.txt")}),
            ("editor.write", {"path": "/etc/ordax-devtools-pwn", "content": "x"}),
        ):
            with self.assertRaises(devtools.OwnerDevtoolsError) as ctx:
                self.call(action, **payload)
            self.assertEqual(ctx.exception.status, 403)
        link = self.checkout / "link.txt"
        link.symlink_to(outside)
        with self.assertRaises(devtools.OwnerDevtoolsError):
            self.call("editor.read", path=str(link))
        with self.assertRaises(devtools.OwnerDevtoolsError):
            self.call("editor.delete", path=str(self.checkout))

    def test_editor_size_cap(self):
        big = self.checkout / "big.txt"
        big.write_bytes(b"x" * (devtools.MAX_EDITOR_BYTES + 1))
        result = self.call("editor.read", path=str(big))
        self.assertFalse(result["ok"])
        self.assertEqual(result["reason"], "editor-file-too-large")
        with self.assertRaises(devtools.OwnerDevtoolsError):
            self.call(
                "editor.write", path=str(self.checkout / "w.txt"),
                content="x" * (devtools.MAX_EDITOR_BYTES + 1),
            )

    # -- git (real repo) ------------------------------------------------

    @unittest.skipUnless(HAS_GIT, "git não disponível")
    def test_git_full_flow_and_clone(self):
        repo = self.checkout / "repo"
        repo.mkdir()
        env = {**os.environ, "GIT_CONFIG_NOSYSTEM": "1"}
        subprocess.run(["git", "init", "-q", "-b", "main", str(repo)],
                       check=True, env=env)
        subprocess.run(["git", "-C", str(repo), "config", "user.email", "dono@ordax"],
                       check=True, env=env)
        subprocess.run(["git", "-C", str(repo), "config", "user.name", "Dono"],
                       check=True, env=env)
        (repo / "f.txt").write_text("um\n")
        status = self.call("git.status", repo=str(repo))
        self.assertTrue(status["ok"], status)
        self.assertEqual(status["branch"], "main")
        self.assertFalse(status["clean"])
        self.assertTrue(self.call("git.stage", repo=str(repo), paths=["f.txt"])["ok"])
        diff = self.call("git.diff", repo=str(repo), staged=True)
        self.assertIn("+um", diff["diff"])
        self.assertTrue(self.call("git.unstage", repo=str(repo), paths=["f.txt"])["ok"])
        self.call("git.stage", repo=str(repo), paths=["f.txt"])
        commit = self.call("git.commit", repo=str(repo), message="primeiro")
        self.assertTrue(commit["ok"], commit)
        log = self.call("git.log", repo=str(repo))
        self.assertEqual(log["commits"][0]["subject"], "primeiro")
        self.assertTrue(self.call("git.branch", repo=str(repo), name="feature")["ok"])
        branches = self.call("git.branch", repo=str(repo))["branches"]
        self.assertEqual({b["name"] for b in branches}, {"main", "feature"})
        self.assertTrue(self.call("git.switch", repo=str(repo), name="feature")["ok"])
        self.assertTrue(
            self.call("git.switch", repo=str(repo), name="outra", create=True)["ok"]
        )
        clone_dest = self.state / "clone"
        cloned = self.call("git.clone", url=str(repo), dest=str(clone_dest))
        self.assertTrue(cloned["ok"], cloned)
        self.assertTrue((clone_dest / "f.txt").is_file())
        # Honest failure: committing with nothing staged.
        failed = self.call("git.commit", repo=str(repo), message="vazio")
        self.assertFalse(failed["ok"])
        self.assertNotEqual(failed["exitCode"], 0)
        # Repo outside roots is refused.
        with self.assertRaises(devtools.OwnerDevtoolsError):
            self.call("git.status", repo="/etc")

    # -- sync -----------------------------------------------------------

    def test_sync_plan_apply_and_excludes_git(self):
        source = self.checkout / "src"
        dest = self.state / "dst"
        (source / ".git").mkdir(parents=True)
        (source / ".git" / "config").write_text("x")
        (source / "a.txt").write_text("a")
        (source / "sub").mkdir()
        (source / "sub" / "b.txt").write_text("b")
        dest.mkdir()
        (dest / "extra.txt").write_text("extra")
        plan = self.call("sync.plan", source=str(source), destination=str(dest))
        self.assertTrue(plan["dryRun"])
        self.assertEqual(sorted(plan["copy"]), ["a.txt", "sub/b.txt"])
        self.assertEqual(plan["extra"], ["extra.txt"])
        self.assertFalse(dest.joinpath("a.txt").exists())
        applied = self.call(
            "sync.apply", source=str(source), destination=str(dest),
            engine="python",
        )
        self.assertTrue(applied["applied"], applied)
        self.assertTrue(applied["verified"])
        self.assertEqual(applied["engine"], "python")
        self.assertEqual((dest / "sub" / "b.txt").read_text(), "b")
        self.assertFalse((dest / ".git").exists())
        self.assertTrue((dest / "extra.txt").exists())  # no delete by default
        again = self.call(
            "sync.apply", source=str(source), destination=str(dest),
            delete=True, engine="python",
        )
        self.assertEqual(again["deleted"], ["extra.txt"])
        self.assertFalse((dest / "extra.txt").exists())

    def test_sync_conflict_detected_and_force(self):
        source = self.checkout / "src"
        dest = self.state / "dst"
        source.mkdir()
        dest.mkdir()
        (source / "f.txt").write_text("base")
        (dest / "f.txt").write_text("base")
        plan = self.call("sync.plan", source=str(source), destination=str(dest))
        base = plan["manifest"]
        (source / "f.txt").write_text("origem mudou")
        (dest / "f.txt").write_text("destino mudou")
        conflicted = self.call(
            "sync.plan", source=str(source), destination=str(dest),
            baseManifest=base,
        )
        self.assertEqual(
            conflicted["conflicts"],
            [{"path": "f.txt", "reason": "both-changed"}],
        )
        refused = self.call(
            "sync.apply", source=str(source), destination=str(dest),
            baseManifest=base, engine="python",
        )
        self.assertFalse(refused["ok"])
        self.assertEqual(refused["reason"], "sync-conflict")
        self.assertEqual((dest / "f.txt").read_text(), "destino mudou")
        forced = self.call(
            "sync.apply", source=str(source), destination=str(dest),
            baseManifest=base, force=True, engine="python",
        )
        self.assertTrue(forced["applied"], forced)
        self.assertEqual((dest / "f.txt").read_text(), "origem mudou")
        dry = self.call(
            "sync.apply", source=str(source), destination=str(dest), dryRun=True
        )
        self.assertTrue(dry["dryRun"])
        self.assertFalse(dry["applied"])

    # -- honest unavailability (empty PATH) ------------------------------

    def test_local_app_bin_on_devtools_path(self):
        slots = Path(self.tmp.name) / "slots"
        bin_dir = slots / "local" / "mytool" / "bin"
        bin_dir.mkdir(parents=True)
        exe = bin_dir / "mytool"
        exe.write_text("#!/bin/sh\necho ok\n")
        exe.chmod(0o755)
        tools = devtools.OwnerDevtools(
            checkout_roots=(self.checkout,), state_roots=(self.state,),
            environ={"PATH": "/usr/bin"}, local_install_root=str(slots),
        )
        self.assertEqual(tools._which("mytool"), str(exe))
        self.assertTrue(
            tools._env()["PATH"].startswith(str(bin_dir) + os.pathsep))

    def test_unavailable_named_with_empty_path(self):
        bare = devtools.OwnerDevtools(
            checkout_roots=(self.checkout,), state_roots=(self.state,),
            environ={"PATH": ""}, kvm_path=str(self.state / "no-kvm"),
            local_install_root=str(self.state / "no-slots"),
        )
        for action, payload, reason in (
            ("containers.status", {}, "containers-unavailable"),
            ("containers.list", {}, "containers-unavailable"),
            ("containers.images", {}, "containers-unavailable"),
            ("containers.run", {"image": "alpine"}, "containers-unavailable"),
            ("containers.stop", {"container": "x"}, "containers-unavailable"),
            ("containers.remove", {"container": "x"}, "containers-unavailable"),
            ("vm.status", {}, "vm-unavailable"),
            ("vm.list", {}, "vm-unavailable"),
            ("vm.start", {"name": "vm1"}, "vm-unavailable"),
            ("ssh.keygen", {"name": "id"}, "ssh-keygen-unavailable"),
            ("ssh.test", {"host": "example.invalid"}, "ssh-unavailable"),
            ("ssh.server.start", {}, "ssh-server-unavailable"),
        ):
            result = bare.dispatch(action, payload)
            self.assertFalse(result["ok"], (action, result))
            self.assertFalse(result["available"], (action, result))
            self.assertEqual(result["reason"], reason, action)
            self.assertTrue(result["detail"], action)
        status = bare.dispatch("ssh.status", {})
        self.assertFalse(status["server"]["available"])
        self.assertEqual(status["server"]["passwordAuth"], "off")
        vm = bare.dispatch("vm.status", {})
        self.assertFalse(vm["kvm"]["present"])
        # Sync still works without rsync (python engine named honestly).
        source = self.checkout / "s"
        source.mkdir()
        (source / "f").write_text("f")
        applied = bare.dispatch(
            "sync.apply",
            {"source": str(source), "destination": str(self.state / "d")},
        )
        self.assertTrue(applied["applied"], applied)
        self.assertEqual(applied["engine"], "python")
        self.assertFalse(applied["rsyncAvailable"])

    # -- ssh keys ---------------------------------------------------------

    @unittest.skipUnless(HAS_SSH_KEYGEN, "ssh-keygen não disponível")
    def test_ssh_keygen_and_authorized_keys_roundtrip(self):
        generated = self.call("ssh.keygen", name="id_owner", comment="dono")
        self.assertTrue(generated["ok"], generated)
        self.assertTrue(generated["publicKey"].startswith("ssh-ed25519 "))
        self.assertTrue(generated["fingerprint"].startswith("SHA256:"))
        private = self.state / "ordax" / "home" / ".ssh" / "id_owner"
        self.assertEqual(private.stat().st_mode & 0o777, 0o600)
        with self.assertRaises(devtools.OwnerDevtoolsError):
            self.call("ssh.keygen", name="id_owner")
        added = self.call(
            "ssh.authorized-keys.add", publicKey=generated["publicKey"]
        )
        self.assertTrue(added["added"])
        again = self.call(
            "ssh.authorized-keys.add", publicKey=generated["publicKey"]
        )
        self.assertFalse(again["added"])
        listed = self.call("ssh.authorized-keys.list")["authorizedKeys"]
        self.assertEqual(len(listed), 1)
        self.assertEqual(listed[0]["fingerprint"], generated["fingerprint"])
        authorized = private.parent / "authorized_keys"
        self.assertEqual(authorized.stat().st_mode & 0o777, 0o600)
        removed = self.call(
            "ssh.authorized-keys.remove",
            fingerprint=generated["fingerprint"],
        )
        self.assertTrue(removed["removed"])
        self.assertEqual(self.call("ssh.authorized-keys.list")["authorizedKeys"], [])
        status = self.call("ssh.status")
        self.assertEqual(status["server"]["passwordAuth"], "off")
        self.assertEqual(status["keys"][0]["name"], "id_owner")

    def test_unknown_action_and_bad_payload(self):
        with self.assertRaises(devtools.OwnerDevtoolsError):
            self.call("git.explode")
        with self.assertRaises(devtools.OwnerDevtoolsError):
            self.tools.dispatch("git.status", ["nao", "dict"])


class DevtoolsEndpointTest(unittest.TestCase):
    """POST /__ordax/native/devtools over real loopback HTTP."""

    def setUp(self):
        if str(RUNTIME) not in sys.path:
            sys.path.insert(0, str(RUNTIME))
        host = importlib.import_module("native_host_server")
        self.tmp = tempfile.TemporaryDirectory()
        root = Path(self.tmp.name)
        for name in ("user", "run", "slots", "checkout", "state"):
            (root / name).mkdir()
        self.checkout = root / "checkout"
        handler = partial(host.NativeHostHandler, directory=str(root))
        self.server = host.NativeHostServer(
            ("127.0.0.1", 0), handler,
            user_root=str(root / "user"),
            power_request_path=str(root / "power"),
            network_session_dir=str(root / "run"),
            product_mode="usb", distribution_profile="owner-development",
            component_slot_root=str(root / "slots"),
            account_gateway_origin="",
        )
        self.server.owner_checkout_roots = (str(self.checkout),)
        self.server.owner_state_roots = (str(root / "state"),)
        self.thread = threading.Thread(
            target=self.server.serve_forever,
            kwargs={"poll_interval": 0.01}, daemon=True,
        )
        self.thread.start()
        self.origin = f"http://127.0.0.1:{self.server.server_address[1]}"

    def tearDown(self):
        self.server.shutdown()
        self.thread.join(timeout=2)
        self.server.server_close()
        self.tmp.cleanup()

    def post(self, value):
        req = Request(
            f"{self.origin}/__ordax/native/devtools",
            data=json.dumps(value).encode(), method="POST",
            headers={"Content-Type": "application/json"},
        )
        try:
            with urlopen(req, timeout=10) as response:
                return response.status, json.loads(response.read())
        except HTTPError as exc:
            return exc.code, json.loads(exc.read())

    def test_endpoint_dispatch_and_errors(self):
        status, body = self.post({
            "action": "editor.write",
            "payload": {"path": str(self.checkout / "x.txt"), "content": "oi"},
        })
        self.assertEqual(status, 200, body)
        self.assertTrue(body["ok"])
        self.assertEqual(body["schema"], "ordax.owner-devtools/1")
        status, body = self.post({
            "action": "editor.read", "path": str(self.checkout / "x.txt"),
        })
        self.assertEqual(body["content"], "oi")
        status, body = self.post({
            "action": "editor.read", "payload": {"path": "/etc/passwd"},
        })
        self.assertEqual(status, 403)
        self.assertEqual(body["reason"], "devtools-path-outside-roots")
        status, body = self.post({"action": "nope", "payload": {}})
        self.assertEqual(status, 400)
        status, body = self.post({"action": "containers.status", "payload": {}})
        self.assertEqual(status, 200)
        self.assertIn("available", body)


if __name__ == "__main__":
    unittest.main()
