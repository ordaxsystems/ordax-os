import base64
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

    def test_editor_symlink_identity_and_encodings(self):
        # Apagar link de pasta remove só o link, nunca a pasta real.
        real = self.checkout / "real"
        real.mkdir()
        (real / "keep.txt").write_text("keep")
        linkdir = self.checkout / "linkdir"
        linkdir.symlink_to(real, target_is_directory=True)
        self.call("editor.delete", path=str(linkdir), recursive=True)
        self.assertFalse(linkdir.is_symlink())
        self.assertEqual((real / "keep.txt").read_text(), "keep")
        # Renomear link move o link; alvo fica.
        target = self.checkout / "f.txt"
        target.write_text("x")
        link = self.checkout / "lf.txt"
        link.symlink_to(target)
        self.call("editor.rename", **{
            "from": str(link), "to": str(self.checkout / "moved.txt")})
        self.assertTrue(target.exists())
        self.assertTrue((self.checkout / "moved.txt").is_symlink())
        # Link quebrado: apaga, não ressuscita alvo no write/create.
        broken = self.checkout / "broken"
        broken.symlink_to(self.checkout / "nope.txt")
        with self.assertRaises(devtools.OwnerDevtoolsError) as ctx:
            self.call("editor.write", path=str(broken), content="hi")
        self.assertEqual(ctx.exception.reason, "editor-symlink-broken")
        self.assertFalse((self.checkout / "nope.txt").exists())
        with self.assertRaises(devtools.OwnerDevtoolsError) as ctx:
            self.call("editor.create", path=str(broken), content="hi")
        self.assertEqual(ctx.exception.reason, "editor-path-exists")
        self.call("editor.delete", path=str(broken))
        self.assertFalse(broken.is_symlink())
        # Windows-1252 e UTF-16 abrem e salvam nos mesmos bytes.
        lat = self.checkout / "lat.txt"
        lat.write_bytes("coração\n".encode("cp1252"))
        read = self.call("editor.read", path=str(lat))
        self.assertFalse(read["binary"])
        self.assertEqual(read["encoding"], "windows-1252")
        self.assertEqual(read["content"], "coração\n")
        self.call("editor.write", path=str(lat), content="ação\n",
                  encoding=read["encoding"])
        self.assertEqual(lat.read_bytes(), "ação\n".encode("cp1252"))
        with self.assertRaises(devtools.OwnerDevtoolsError) as ctx:
            self.call("editor.write", path=str(lat), content="emoji \U0001f600",
                      encoding="windows-1252")
        self.assertEqual(ctx.exception.reason,
                         "editor-content-not-encodable")
        uni = self.checkout / "u.txt"
        uni.write_bytes(b"\xff\xfe" + "ola\n".encode("utf-16-le"))
        read = self.call("editor.read", path=str(uni))
        self.assertEqual(read["encoding"], "utf-16le")
        self.call("editor.write", path=str(uni), content="tchau\n",
                  encoding=read["encoding"])
        self.assertEqual(uni.read_bytes(),
                         b"\xff\xfe" + "tchau\n".encode("utf-16-le"))
        # Binário com controles continua binário.
        blob = self.checkout / "blob.dat"
        blob.write_bytes(bytes(range(1, 32)) + b"\xe7\xe3o")
        self.assertTrue(self.call("editor.read", path=str(blob))["binary"])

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

    def test_editor_revision_guard_binary_late_and_create_mode(self):
        target = self.checkout / "a.txt"
        created = self.call("editor.create", path=str(target), content="v1\n")
        self.assertEqual(target.stat().st_mode & 0o777, 0o644)
        read = self.call("editor.read", path=str(target))
        self.assertEqual(read["revision"], created["revision"])
        # Mudança externa depois de abrir: salvar com a revisão antiga
        # recusa e não destrói a mudança.
        target.write_text("externo\n")
        with self.assertRaises(devtools.OwnerDevtoolsError) as ctx:
            self.call("editor.write", path=str(target), content="meu\n",
                      expectedRevision=read["revision"])
        self.assertEqual(ctx.exception.reason, "editor-file-changed")
        self.assertEqual(ctx.exception.status, 409)
        self.assertEqual(target.read_text(), "externo\n")
        # Revisão atual salva e devolve a nova.
        fresh = self.call("editor.read", path=str(target))
        saved = self.call("editor.write", path=str(target), content="meu\n",
                          expectedRevision=fresh["revision"])
        self.assertNotEqual(saved["revision"], fresh["revision"])
        # NUL depois dos primeiros 8 KiB continua binário.
        late = self.checkout / "late.dat"
        late.write_bytes(b"a" * 9000 + b"\0bin")
        self.assertTrue(self.call("editor.read", path=str(late))["binary"])
        # Tree nomeia symlink como symlink.
        (self.checkout / "link.txt").symlink_to(target)
        tree = self.call("editor.tree", path=str(self.checkout))
        kinds = {e["name"]: e["type"] for e in tree["entries"]}
        self.assertEqual(kinds["link.txt"], "symlink")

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
        (repo / "g.txt").write_text("g\n")
        (repo / "f.txt").write_text("dois\n")
        only = self.call("git.diff", repo=str(repo), paths=["f.txt"])
        self.assertIn("f.txt", only["diff"])
        self.assertNotIn("g.txt", only["diff"], "paths[] limita o diff à seleção")
        subprocess.run(["git", "-C", str(repo), "checkout", "--", "f.txt"],
                       check=True, env=env)
        (repo / "g.txt").unlink()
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

    @unittest.skipUnless(HAS_GIT, "git não disponível")
    def test_git_clone_failure_leaves_no_partial_and_retry_works(self):
        repo = self.checkout / "src"
        repo.mkdir()
        subprocess.run(["git", "init", "-q", "-b", "main", str(repo)],
                       check=True)
        subprocess.run(["git", "-C", str(repo), "config", "user.email",
                        "dono@ordax"], check=True)
        subprocess.run(["git", "-C", str(repo), "config", "user.name",
                        "Dono"], check=True)
        (repo / "f.txt").write_text("um\n")
        subprocess.run(["git", "-C", str(repo), "add", "."], check=True)
        subprocess.run(["git", "-C", str(repo), "commit", "-qm", "c1"],
                       check=True)
        dest = self.state / "clone"
        failed = self.call(
            "git.clone", url="https://127.0.0.1:9/x.git", dest=str(dest),
            timeoutSeconds=5)
        self.assertFalse(failed["ok"])
        # No partial dest, no staging residue: retry is not bricked.
        self.assertFalse(dest.exists())
        self.assertFalse(list(self.state.glob(".ordax-clone-*")))
        retried = self.call("git.clone", url=str(repo), dest=str(dest),
                            branch="main", depth=1)
        self.assertTrue(retried["ok"], retried)
        self.assertTrue((dest / "f.txt").is_file())
        self.assertNotIn(".ordax-clone-", retried["stderr"])
        # Transport-helper URLs never reach git-remote-* in PATH.
        for url in ("fd::17", "foo::bar", "ext::sh -c id",
                    "ftp://example.com/x.git"):
            with self.assertRaises(devtools.OwnerDevtoolsError) as ctx:
                self.call("git.clone", url=url,
                           dest=str(self.state / "nope"))
            self.assertEqual(ctx.exception.reason, "git-clone-url-invalid")
        with self.assertRaises(devtools.OwnerDevtoolsError):
            self.call("git.clone", url=str(repo),
                       dest=str(self.state / "d2"), depth=0)
        # Dest under a regular file is named, not a raw OSError.
        blocker = self.state / "blocker"
        blocker.write_text("x")
        with self.assertRaises(devtools.OwnerDevtoolsError) as ctx:
            self.call("git.clone", url=str(repo),
                       dest=str(blocker / "sub"))
        self.assertEqual(ctx.exception.reason, "git-clone-dest-invalid")

    def test_git_env_never_prompts_and_uses_state_home(self):
        tools = devtools.OwnerDevtools(
            checkout_roots=(self.checkout,), state_roots=(self.state,),
            environ={**os.environ, "HOME": "/root"})
        env = tools._env()
        self.assertEqual(env["HOME"], str(self.state / "ordax" / "home"))
        self.assertIn("BatchMode=yes", env["GIT_SSH_COMMAND"])
        self.assertIn("accept-new", env["GIT_SSH_COMMAND"])
        self.assertEqual(env["GIT_TERMINAL_PROMPT"], "0")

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

    def test_sync_nested_blocked_and_delete_dirs(self):
        # Source inside destination + delete used to delete the source
        # itself as "extra"; destination inside source copied into
        # itself. Both directions refuse by name, nothing is touched.
        dest = self.state / "dst"
        source = dest / "src"
        source.mkdir(parents=True)
        (source / "a.txt").write_text("a")
        with self.assertRaises(devtools.OwnerDevtoolsError) as caught:
            self.call("sync.apply", source=str(source),
                      destination=str(dest), delete=True, engine="python")
        self.assertEqual(caught.exception.reason, "sync-nested-directory")
        self.assertTrue((source / "a.txt").exists())
        outer = self.checkout / "outer"
        outer.mkdir()
        (outer / "a.txt").write_text("a")
        with self.assertRaises(devtools.OwnerDevtoolsError) as caught:
            self.call("sync.plan", source=str(outer),
                      destination=str(outer / "copy"))
        self.assertEqual(caught.exception.reason, "sync-nested-directory")
        self.assertFalse((outer / "copy").exists())
        # A symlinked directory in the destination must not redirect
        # the write outside it, and file-vs-directory is a named
        # refusal, not a raw OSError.
        src2 = self.checkout / "src2"
        (src2 / "sub").mkdir(parents=True)
        (src2 / "sub" / "f.txt").write_text("x")
        (src2 / "x").write_text("x")
        outside = self.state / "outside"
        outside.mkdir()
        dst2 = self.state / "dst2"
        dst2.mkdir()
        os.symlink(outside, dst2 / "sub")
        (dst2 / "x").mkdir()
        refused = self.call("sync.apply", source=str(src2),
                            destination=str(dst2), engine="python")
        self.assertFalse(refused["ok"])
        self.assertEqual(refused["reason"], "sync-blocked")
        self.assertEqual(
            {(b["path"], b["reason"]) for b in refused["blocked"]},
            {("sub", "destination-symlink"),
             ("sub/f.txt", "destination-symlink"),
             ("x", "destination-is-directory")},
        )
        self.assertFalse((outside / "f.txt").exists())
        # Glob excludes diverge between rsync and python: refused.
        with self.assertRaises(devtools.OwnerDevtoolsError) as caught:
            self.call("sync.plan", source=str(src2),
                      destination=str(self.state / "dst3"),
                      exclude=["*.log"])
        self.assertEqual(caught.exception.reason, "sync-exclude-invalid")
        # delete=True also removes extraneous directories (rsync parity).
        src3 = self.checkout / "src3"
        src3.mkdir()
        (src3 / "keep.txt").write_text("k")
        dst3 = self.state / "dst3"
        (dst3 / "old" / "deep").mkdir(parents=True)
        (dst3 / "old" / "deep" / "gone.txt").write_text("g")
        applied = self.call("sync.apply", source=str(src3),
                            destination=str(dst3), delete=True,
                            engine="python")
        self.assertTrue(applied["verified"], applied)
        self.assertEqual(sorted(applied["deletedDirectories"]),
                         ["old", "old/deep"])
        self.assertFalse((dst3 / "old").exists())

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
            ("containers.start", {"container": "x"}, "containers-unavailable"),
            ("containers.restart", {"container": "x"}, "containers-unavailable"),
            ("containers.logs", {"container": "x"}, "containers-unavailable"),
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

    # -- vm / ssh server ------------------------------------------------

    def _fake_tools(self, scripts):
        bindir = Path(self.tmp.name) / "fakebin"
        bindir.mkdir(exist_ok=True)
        for name, body in scripts.items():
            exe = bindir / name
            exe.write_text("#!/bin/sh\n" + body)
            exe.chmod(0o755)
        return devtools.OwnerDevtools(
            checkout_roots=(self.checkout,), state_roots=(self.state,),
            environ={"PATH": str(bindir) + ":/usr/bin:/bin",
                     "QEMU_ARGS": str(Path(self.tmp.name) / "qemu.args")},
            kvm_path=str(self.state / "no-kvm"),
            local_install_root=str(self.state / "no-slots"),
        )

    def test_sshd_foreground_start_stop_and_empty_authorized_warning(self):
        # Real sshd daemonizes without -D: parent exits 0 and the old
        # code reported ssh-server-start-failed for a running server.
        tools = self._fake_tools({"sshd": (
            'cfg=""; prev=""\n'
            'for a in "$@"; do [ "$prev" = "-f" ] && cfg="$a"; prev="$a"; done\n'
            'pidfile=$(sed -n "s/^PidFile //p" "$cfg")\n'
            'case " $* " in *" -D "*) echo $$ > "$pidfile"; exec sleep 30;; esac\n'
            '( echo $$ > "$pidfile"; exec sleep 30 ) & exit 0\n'
        )})
        started = tools.dispatch("ssh.server.start", {"port": 2222})
        self.assertTrue(started["ok"], started)
        self.assertTrue(started["running"])
        self.assertEqual(started["warning"], "ssh-no-authorized-keys")
        self.assertTrue(
            tools.dispatch("ssh.status", {})["server"]["running"])
        stopped = tools.dispatch("ssh.server.stop", {})
        self.assertTrue(stopped["stopped"], stopped)
        self.assertFalse(
            tools.dispatch("ssh.status", {})["server"]["running"])

    def test_ssh_server_comes_back_only_if_it_was_left_on(self):
        server = {"sshd": (
            'cfg=""; prev=""\n'
            'for a in "$@"; do [ "$prev" = "-f" ] && cfg="$a"; prev="$a"; done\n'
            'sed -n "s/^Port //p" "$cfg" > "$(dirname "$cfg")/port"\n'
            'echo $$ > "$(sed -n "s/^PidFile //p" "$cfg")"; exec sleep 30\n'
        )}
        tools = self._fake_tools(server)
        self.assertIsNone(tools.ssh_server_resume())
        started = tools.dispatch("ssh.server.start", {})
        # Reachable: a port the inbound firewall lets through.
        firewall = (ROOT / "bootstrap/dev-base/ordax-network").read_text(encoding="utf-8")
        self.assertIn("--dport 17642:17661 -j ACCEPT", firewall)
        self.assertIn(started["port"], range(17642, 17662))
        # Still there when only the host restarted: one server.
        self.assertEqual(tools.ssh_server_resume()["reason"], "ssh-server-already-running")
        # The computer went off.
        os.kill(started["pid"], 9)
        os.waitpid(started["pid"], 0)
        # The number the server had belongs to another program now.
        other = subprocess.run(["sh", "-c", "sleep 30 >/dev/null 2>&1 & echo $!"], capture_output=True, text=True).stdout.strip()
        self.addCleanup(os.kill, int(other), 9)
        (tools.ssh_dir / "server.pid").write_text(other)
        back = self._fake_tools(server).ssh_server_resume()
        self.assertTrue(back["running"])
        self.assertEqual(back["port"], started["port"])
        self.assertTrue(tools.dispatch("ssh.server.stop", {})["stopped"])
        self.assertIsNone(tools.ssh_server_resume())

    def test_every_host_that_serves_the_desktop_brings_it_back(self):
        # The notebook runs the second one: started only by the first, the
        # server never came back.
        for host in ("native_host_server.py", "native_app_data_runtime.py"):
            text = (ROOT / "system/surface/runtime" / host).read_text(encoding="utf-8")
            self.assertLess(text.index("\n    start_owner_ssh_server(server)\n"), text.rindex("serve_forever("), host)

    def test_ssh_server_resume_ignores_what_it_cannot_read(self):
        tools = self._fake_tools({"sshd": "exit 1\n"})
        tools.ssh_dir.mkdir(parents=True)
        for text in ("", "[]", "{}", '{"port": "x", "bind": "0.0.0.0"}'):
            (tools.ssh_dir / "server.json").write_text(text)
            self.assertIsNone(tools.ssh_server_resume())

    def test_vm_image_format_real_and_stop_honest(self):
        tools = self._fake_tools({"qemu-system-x86_64": (
            'echo "$@" > "$QEMU_ARGS"\n'
            'pid=""; prev=""\n'
            'for a in "$@"; do [ "$prev" = "-pidfile" ] && pid="$a"; prev="$a"; done\n'
            'trap "" TERM\n'
            'echo $$ > "$pid"\n'
            'while true; do sleep 1; done >/dev/null 2>&1 &\n'
            'echo $! > "$pid"\n'
        )})
        vmroot = tools.vm_root
        vmroot.mkdir(parents=True)
        (vmroot / "win.vmdk").write_bytes(b"KDMV" + b"\0" * 64)
        started = tools.dispatch(
            "vm.start", {"name": "win", "image": str(vmroot / "win.vmdk")})
        self.assertTrue(started["ok"], started)
        self.assertEqual(started["format"], "vmdk")
        args = (Path(self.tmp.name) / "qemu.args").read_text()
        self.assertIn("format=vmdk", args)
        self.assertNotIn("format=raw", args)
        # .img with qcow2 magic is qcow2, never raw.
        (vmroot / "disk.img").write_bytes(b"QFI\xfb" + b"\0" * 64)
        self.assertEqual(
            tools._vm_image_format(vmroot / "disk.img"), "qcow2")
        # SIGTERM-ignoring VM: stop must not claim stopped.
        refused = tools.dispatch("vm.stop", {"name": "win"})
        self.assertFalse(refused["ok"], refused)
        self.assertEqual(refused["reason"], "vm-stop-timeout")
        self.assertFalse(refused["stopped"])
        forced = tools.dispatch("vm.stop", {"name": "win", "force": True})
        self.assertTrue(forced["stopped"], forced)

    def test_authorized_keys_options_preserved_on_add_remove(self):
        sshdir = self.tools.ssh_dir
        sshdir.mkdir(parents=True)
        blob = base64.b64encode(
            b"\0\0\0\x0bssh-ed25519" + b"\0" * 32).decode()
        restricted = f'restrict,command="echo oi" ssh-ed25519 {blob} restrito'
        (sshdir / "authorized_keys").write_text(
            "# comentario\n" + restricted + "\n")
        listed = self.call("ssh.authorized-keys.list")["authorizedKeys"]
        self.assertEqual(len(listed), 1)
        self.assertEqual(listed[0]["options"], 'restrict,command="echo oi"')
        blob2 = base64.b64encode(
            b"\0\0\0\x0bssh-ed25519" + b"\1" * 32).decode()
        self.call("ssh.authorized-keys.add",
                  publicKey=f"ssh-ed25519 {blob2} novo")
        content = (sshdir / "authorized_keys").read_text()
        self.assertIn("# comentario", content)
        self.assertIn(restricted, content)
        removed = self.call(
            "ssh.authorized-keys.remove",
            fingerprint=listed[0]["fingerprint"])
        self.assertTrue(removed["removed"])
        content = (sshdir / "authorized_keys").read_text()
        self.assertNotIn("restrito", content)
        self.assertIn("novo", content)
        self.assertIn("# comentario", content)

    @unittest.skipUnless(HAS_GIT, "git não disponível")
    def test_git_status_spaces_rename_untracked_diff_and_subdir(self):
        repo = self.checkout / "repo"
        repo.mkdir()
        env = {**os.environ, "GIT_CONFIG_NOSYSTEM": "1"}
        for args in (["init", "-q", "-b", "main", str(repo)],
                     ["-C", str(repo), "config", "user.email", "dono@ordax"],
                     ["-C", str(repo), "config", "user.name", "Dono"]):
            subprocess.run(["git", *args], check=True, env=env)
        (repo / "old name.txt").write_text("um\n")
        subprocess.run(["git", "-C", str(repo), "add", "."], check=True, env=env)
        subprocess.run(["git", "-C", str(repo), "commit", "-qm", "x"],
                       check=True, env=env)
        subprocess.run(["git", "-C", str(repo), "mv", "old name.txt", "new name.txt"],
                       check=True, env=env)
        (repo / "sp ace.txt").write_text("novo\n")
        sub = repo / "sub"
        sub.mkdir()
        status = self.call("git.status", repo=str(sub))
        by_path = {e["path"]: e for e in status["entries"]}
        self.assertEqual(by_path["new name.txt"]["origPath"], "old name.txt")
        self.assertIn("sp ace.txt", by_path)
        diff = self.call("git.diff", repo=str(repo), paths=["sp ace.txt"])
        self.assertIn("+novo", diff["diff"])
        self.assertTrue(self.call(
            "git.stage", repo=str(repo), paths=["sp ace.txt"])["ok"])
        with self.assertRaises(devtools.OwnerDevtoolsError):
            self.call("git.push", repo=str(repo), branch="+main")
        with self.assertRaises(devtools.OwnerDevtoolsError):
            self.call("git.clone", url="/etc", dest=str(self.state / "c1"))
        with self.assertRaises(devtools.OwnerDevtoolsError):
            self.call("git.clone", url="file:///etc", dest=str(self.state / "c2"))

    def test_stale_pidfiles_never_report_or_kill_unrelated_process(self):
        bindir = self.checkout / "bin"
        bindir.mkdir()
        qemu = bindir / "qemu-system-x86_64"
        qemu.write_text("#!/bin/sh\nexit 0\n")
        qemu.chmod(0o755)
        tools = devtools.OwnerDevtools(
            checkout_roots=(self.checkout,), state_roots=(self.state,),
            environ={"PATH": str(bindir)},
            local_install_root=str(self.state / "no-slots"))
        vm_root = self.state / "ordax" / "vms"
        vm_root.mkdir(parents=True)
        (vm_root / "vm1.qcow2").write_bytes(b"x")
        (vm_root / "vm1.pid").write_text(str(os.getpid()))
        listed = tools.dispatch("vm.list", {})
        self.assertFalse(listed["vms"][0]["running"])
        stopped = tools.dispatch("vm.stop", {"name": "vm1"})
        self.assertEqual(stopped["reason"], "vm-not-running")
        ssh_dir = self.state / "ordax" / "home" / ".ssh"
        ssh_dir.mkdir(parents=True)
        (ssh_dir / "server.pid").write_text(str(os.getpid()))
        (ssh_dir / "hostkey.pub").write_text("ssh-ed25519 AAAA host\n")
        status = tools.dispatch("ssh.status", {})
        self.assertFalse(status["server"]["running"])
        self.assertEqual(status["keys"], [])
        stopped = tools.dispatch("ssh.server.stop", {})
        self.assertEqual(stopped["reason"], "ssh-server-not-running")
        os.kill(os.getpid(), 0)  # still alive: never signalled
        arch = tools.dispatch("vm.start", {"name": "vm1", "arch": "aarch64"})
        self.assertEqual(arch["reason"], "vm-arch-unavailable")

    def test_containers_daemon_probe_and_run_validation(self):
        bindir = self.checkout / "bin"
        bindir.mkdir()
        podman = bindir / "podman"
        podman.write_text(
            "#!/bin/sh\n"
            "if [ \"$1\" = \"--version\" ]; then echo 'podman 5.0'; exit 0; fi\n"
            "echo 'cannot connect' >&2; exit 1\n")
        podman.chmod(0o755)
        tools = devtools.OwnerDevtools(
            checkout_roots=(self.checkout,), state_roots=(self.state,),
            environ={"PATH": str(bindir)},
            local_install_root=str(self.state / "no-slots"))
        status = tools.dispatch("containers.status", {})
        self.assertTrue(status["available"])
        self.assertFalse(status["daemonOk"])
        self.assertFalse(status["ok"])
        self.assertEqual(status["reason"], "containers-daemon-unavailable")
        for payload in ({"image": "alpine", "ports": "8080:80"},
                        {"image": "alpine", "env": {"A": 1}},
                        {"image": "alpine", "volumes": ["/etc:/x"]},
                        {"image": "alpine", "volumes": [f"{self.checkout}:/x:exec"]}):
            with self.assertRaises(devtools.OwnerDevtoolsError):
                tools.dispatch("containers.run", payload)

    def test_ssh_reserved_names_and_invalid_authorized_blob(self):
        for name in ("hostkey", "authorized_keys", "id.pub"):
            with self.assertRaises(devtools.OwnerDevtoolsError):
                self.call("ssh.keygen", name=name)
        with self.assertRaises(devtools.OwnerDevtoolsError):
            self.call("ssh.authorized-keys.add",
                      publicKey="ssh-ed25519 AAAABogusBlob dono")
    def test_container_lifecycle_start_restart_logs(self):
        # Fake runtime records argv; stopped container must be startable
        # again and its logs readable without recreating it.
        bin_dir = self.state / "bin"; bin_dir.mkdir()
        log = self.state / "argv.log"
        exe = bin_dir / "podman"
        exe.write_text("#!/bin/sh\nprintf '%s\\n' \"$*\" >> " + str(log) + "\necho ok\n")
        exe.chmod(0o755)
        tools = devtools.OwnerDevtools(
            checkout_roots=(self.checkout,), state_roots=(self.state,),
            environ={"PATH": str(bin_dir)},
            kvm_path=str(self.state / "no-kvm"),
            local_install_root=str(self.state / "no-slots"))
        for action, payload in (
                ("containers.start", {"container": "web"}),
                ("containers.restart", {"container": "web"}),
                ("containers.logs", {"container": "web", "tail": 50})):
            self.assertTrue(tools.dispatch(action, payload)["ok"], action)
        self.assertEqual(log.read_text().splitlines(),
                         ["start web", "restart web", "logs --tail 50 web"])
        for tail in (0, 2001, "50", True):
            with self.assertRaises(devtools.OwnerDevtoolsError):
                tools.dispatch("containers.logs",
                               {"container": "web", "tail": tail})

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
