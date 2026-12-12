"""Owner-direct devtools backend (sem barreiras, erro honesto).

One dispatch surface for the owner's own stick: git, a bounded text
editor, containers, VMs, SSH (key-only, never password typing) and local
directory sync. No account/entitlement gate: the loopback host endpoint
is the authority, exactly like the owner terminal/backup ports.

Safety kept (essential only): every path must resolve inside the
injected checkout/state roots (symlink traversal included), subprocesses
are argv-only with timeouts and capped output, git/ssh never prompt
(GIT_TERMINAL_PROMPT=0 / BatchMode), SSH password auth stays off and
host keys are 0600. Missing tools are reported by name as unavailable,
never faked.
"""

from __future__ import annotations

import base64
import hashlib
import os
import re
import shutil
import signal
import subprocess
import tempfile
import time
from pathlib import Path

try:
    from owner_local_apps import owner_path_with_local_apps
except ModuleNotFoundError:  # loaded by path (tests), sibling not on sys.path
    import importlib.util as _importlib_util
    import sys as _sys

    _spec = _importlib_util.spec_from_file_location(
        "owner_local_apps", Path(__file__).with_name("owner_local_apps.py"))
    _module = _importlib_util.module_from_spec(_spec)
    _sys.modules.setdefault("owner_local_apps", _module)
    _spec.loader.exec_module(_module)
    owner_path_with_local_apps = _module.owner_path_with_local_apps

SCHEMA = "ordax.owner-devtools/1"
# Same slot the host installs local apps into (DEFAULT_COMPONENT_SLOT_ROOT).
DEFAULT_LOCAL_INSTALL_ROOT = "/var/lib/ordax/components"
MAX_OUTPUT_BYTES = 65536
MAX_EDITOR_BYTES = 1024 * 1024
MAX_TREE_ENTRIES = 1000
MAX_SYNC_FILES = 10000
# podman is the one baked stack (usr/bin/docker is its compat
# alias); docker/nerdctl stay detectable if the owner installs a
# real dockerd/containerd as a local app in state/.
CONTAINER_RUNTIMES = ("podman", "docker", "nerdctl")
_NAME_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{0,127}$")
_REMOTE_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{0,127}$")
_HOST_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{0,253}$")
_USER_RE = re.compile(r"^[a-z_][a-z0-9_-]{0,31}$")
_PORT_MAP_RE = re.compile(r"^\d{1,5}:\d{1,5}(/(tcp|udp))?$")
_PUBKEY_RE = re.compile(
    r"^(ssh-ed25519|ssh-rsa|ecdsa-sha2-nistp256|ecdsa-sha2-nistp384|"
    r"ecdsa-sha2-nistp521|sk-ssh-ed25519@openssh\.com|"
    r"sk-ecdsa-sha2-nistp256@openssh\.com)\s+([A-Za-z0-9+/=]+)(?:\s+(.*))?$"
)


class OwnerDevtoolsError(ValueError):
    """Validation failure with a stable reason and HTTP status."""

    def __init__(self, reason: str, status: int = 400):
        super().__init__(reason)
        self.reason = reason
        self.status = status


def _fail(reason: str, status: int = 400):
    raise OwnerDevtoolsError(reason, status)


class OwnerDevtools:
    def __init__(
        self,
        *,
        checkout_roots=("/workspace/ordax", "/ordax/workspace/ordax"),
        state_roots=("/state", "/ordax/state"),
        environ=None,
        kvm_path="/dev/kvm",
        local_install_root=DEFAULT_LOCAL_INSTALL_ROOT,
    ):
        self.checkout_roots = tuple(Path(r) for r in checkout_roots)
        self.state_roots = tuple(Path(r) for r in state_roots)
        self.local_install_root = local_install_root
        self.roots = self.checkout_roots + self.state_roots
        # Injected environment replaces os.environ wholesale so tests can
        # prove honest unavailability with an empty PATH.
        self.environ = dict(environ) if environ is not None else None
        self.kvm_path = Path(kvm_path)

    # -- plumbing -----------------------------------------------------

    @property
    def state_root(self) -> Path:
        for root in self.state_roots:
            if root.is_dir():
                return root
        return self.state_roots[0]

    @property
    def vm_root(self) -> Path:
        return self.state_root / "ordax" / "vms"

    @property
    def home_dir(self) -> Path:
        return self.state_root / "ordax" / "home"

    @property
    def ssh_dir(self) -> Path:
        return self.home_dir / ".ssh"

    def _env(self, extra=None) -> dict:
        env = dict(self.environ) if self.environ is not None else dict(os.environ)
        env["GIT_TERMINAL_PROMPT"] = "0"
        env.setdefault("HOME", str(self.home_dir))
        # Locally installed apps run by name, same PATH as the terminal.
        # With an injected environ and no local apps this is a no-op, so
        # honest-unavailability tests keep their empty PATH.
        if self.local_install_root:
            env["PATH"] = owner_path_with_local_apps(
                env.get("PATH"), self.local_install_root)
        if extra:
            env.update(extra)
        return env

    def _which(self, name: str):
        path = self._env().get("PATH")
        if not path and self.environ is None:
            path = os.defpath
        return shutil.which(name, path=path)

    def _run(self, argv, *, cwd=None, timeout=30, env_extra=None) -> dict:
        """argv-only bounded subprocess; honest exit code and capped output."""
        exe = self._which(argv[0]) if "/" not in argv[0] else argv[0]
        if not exe:
            return {
                "ok": False, "available": False,
                "reason": f"{argv[0]}-unavailable",
                "detail": f"{argv[0]} não encontrado no PATH",
                "exitCode": None, "stdout": "", "stderr": "",
            }
        try:
            proc = subprocess.run(
                [exe, *argv[1:]], cwd=str(cwd) if cwd else None,
                timeout=timeout, stdout=subprocess.PIPE,
                stderr=subprocess.PIPE, env=self._env(env_extra),
            )
            out, err, code = proc.stdout, proc.stderr, proc.returncode
        except subprocess.TimeoutExpired as exc:
            out, err, code = exc.stdout or b"", exc.stderr or b"", 124
        except OSError as exc:
            return {
                "ok": False, "available": True, "reason": "command-failed",
                "detail": str(exc)[:200], "exitCode": None,
                "stdout": "", "stderr": "",
            }
        result = {
            "ok": code == 0,
            "exitCode": code,
            "stdout": out[-MAX_OUTPUT_BYTES:].decode("utf-8", "replace"),
            "stderr": err[-MAX_OUTPUT_BYTES:].decode("utf-8", "replace"),
        }
        if len(out) > MAX_OUTPUT_BYTES or len(err) > MAX_OUTPUT_BYTES:
            result["truncated"] = True
        if code == 124:
            result["reason"] = "command-timeout"
        elif code != 0:
            result["reason"] = "command-failed"
        return result

    def _resolve(self, value, *, what="path") -> Path:
        """Resolve a payload path and require it inside the owner roots."""
        if not isinstance(value, str) or not value.strip() or "\0" in value:
            _fail(f"devtools-{what}-invalid")
        candidate = Path(value.strip())
        if not candidate.is_absolute():
            base = next((r for r in self.roots if r.is_dir()), self.roots[0])
            candidate = base / candidate
        resolved = candidate.resolve()
        for root in self.roots:
            try:
                resolved.relative_to(root.resolve())
                return resolved
            except ValueError:
                continue
        _fail(f"devtools-{what}-outside-roots", 403)

    @staticmethod
    def _timeout(payload, default=30) -> int:
        value = payload.get("timeoutSeconds", default)
        if isinstance(value, bool) or not isinstance(value, (int, float)):
            _fail("devtools-timeout-invalid")
        return max(1, min(300, int(value)))

    @staticmethod
    def _str(payload, key, *, required=True, max_len=4096):
        value = payload.get(key)
        if value is None and not required:
            return None
        if not isinstance(value, str) or not value.strip() or len(value) > max_len:
            _fail(f"devtools-{key}-invalid")
        return value.strip()

    def dispatch(self, action, payload=None) -> dict:
        if not isinstance(action, str) or not action.strip():
            _fail("devtools-action-invalid")
        if payload is None:
            payload = {}
        if not isinstance(payload, dict):
            _fail("devtools-payload-invalid")
        handler = self._ACTIONS.get(action.strip())
        if handler is None:
            _fail("devtools-action-invalid")
        result = handler(self, payload)
        result.setdefault("ok", True)
        return {"schema": SCHEMA, "action": action.strip(), **result}

    # -- git ----------------------------------------------------------

    def _repo(self, payload) -> Path:
        repo = self._resolve(payload.get("repo"), what="repo")
        if not repo.is_dir():
            _fail("git-repo-not-found", 404)
        if not (repo / ".git").exists():
            _fail("git-repo-not-a-repository")
        return repo

    def _git(self, payload, args, *, repo=None, timeout=None, env_extra=None):
        repo = repo or self._repo(payload)
        return self._run(
            ["git", "-C", str(repo), *args],
            timeout=timeout or self._timeout(payload), env_extra=env_extra,
        )

    @staticmethod
    def _rel_paths(payload) -> list:
        paths = payload.get("paths")
        if not isinstance(paths, list) or not paths or len(paths) > 512:
            _fail("git-paths-invalid")
        for item in paths:
            if (
                not isinstance(item, str) or not item.strip()
                or item.startswith(("-", "/")) or "\0" in item
                or ".." in Path(item).parts
            ):
                _fail("git-paths-invalid")
        return [p.strip() for p in paths]

    def git_status(self, payload):
        result = self._git(payload, ["status", "--porcelain=v1", "--branch"])
        if not result["ok"]:
            return result
        lines = result["stdout"].splitlines()
        branch = None
        if lines and lines[0].startswith("## "):
            branch = lines[0][3:].split("...")[0].strip()
            if branch.startswith("No commits yet on "):
                branch = branch[len("No commits yet on "):]
        entries = [
            {"status": line[:2], "path": line[3:]}
            for line in lines[1:] if len(line) > 3
        ]
        return {"branch": branch, "entries": entries, "clean": not entries}

    def git_diff(self, payload):
        args = ["diff"]
        if payload.get("staged") is True:
            args.append("--cached")
        path = payload.get("path")
        if path is not None:
            args += ["--", *self._rel_paths({"paths": [path]})]
        result = self._git(payload, args)
        return {"diff": result.pop("stdout"), **result} if result["ok"] else result

    def git_log(self, payload):
        limit = payload.get("limit", 20)
        if isinstance(limit, bool) or not isinstance(limit, int):
            _fail("git-limit-invalid")
        limit = max(1, min(100, limit))
        fmt = "%H%x1f%h%x1f%an%x1f%aI%x1f%s"
        result = self._git(payload, ["log", f"-{limit}", f"--format={fmt}"])
        if not result["ok"]:
            return result
        commits = []
        for line in result["stdout"].splitlines():
            parts = line.split("\x1f")
            if len(parts) == 5:
                commits.append({
                    "hash": parts[0], "shortHash": parts[1],
                    "author": parts[2], "date": parts[3], "subject": parts[4],
                })
        return {"commits": commits}

    def git_stage(self, payload):
        return self._git(payload, ["add", "--", *self._rel_paths(payload)])

    def git_unstage(self, payload):
        # reset (not restore --staged) also works before the first commit.
        return self._git(
            payload, ["reset", "-q", "--", *self._rel_paths(payload)]
        )

    def git_commit(self, payload):
        message = self._str(payload, "message")
        env = {}
        name = self._str(payload, "authorName", required=False, max_len=200)
        email = self._str(payload, "authorEmail", required=False, max_len=320)
        if name:
            env["GIT_AUTHOR_NAME"] = env["GIT_COMMITTER_NAME"] = name
        if email:
            env["GIT_AUTHOR_EMAIL"] = env["GIT_COMMITTER_EMAIL"] = email
        return self._git(payload, ["commit", "-m", message], env_extra=env or None)

    def _branch_name(self, payload) -> str:
        name = self._str(payload, "name", max_len=255)
        if name.startswith("-") or ".." in name or name.endswith(("/", ".lock")):
            _fail("git-branch-invalid")
        check = self._run(["git", "check-ref-format", "--branch", name], timeout=10)
        if check.get("available") is False:
            return name  # git itself will fail honestly in the real command
        if not check["ok"]:
            _fail("git-branch-invalid")
        return name

    def git_branch(self, payload):
        if payload.get("name") is not None:
            return self._git(payload, ["branch", self._branch_name(payload)])
        result = self._git(
            payload, ["branch", "--format=%(refname:short)%09%(HEAD)"]
        )
        if not result["ok"]:
            return result
        branches = []
        for line in result["stdout"].splitlines():
            name, _, head = line.partition("\t")
            if name:
                branches.append({"name": name, "current": head.strip() == "*"})
        return {"branches": branches}

    def git_switch(self, payload):
        name = self._branch_name(payload)
        args = ["switch", "-c", name] if payload.get("create") is True else ["switch", name]
        return self._git(payload, args)

    def _remote_args(self, payload, verb):
        remote = payload.get("remote", "origin")
        if not isinstance(remote, str) or not _REMOTE_RE.fullmatch(remote):
            _fail("git-remote-invalid")
        args = [verb, remote]
        branch = payload.get("branch")
        if branch is not None:
            args.append(self._branch_name({"name": branch}))
        return args

    def git_fetch(self, payload):
        return self._git(payload, self._remote_args(payload, "fetch"),
                         timeout=self._timeout(payload, 120))

    def git_pull(self, payload):
        return self._git(payload, self._remote_args(payload, "pull"),
                         timeout=self._timeout(payload, 120))

    def git_push(self, payload):
        args = self._remote_args(payload, "push")
        if payload.get("setUpstream") is True:
            args.insert(1, "-u")
        return self._git(payload, args, timeout=self._timeout(payload, 120))

    def git_clone(self, payload):
        url = self._str(payload, "url", max_len=2048)
        if url.startswith("-") or url.lower().startswith("ext::"):
            _fail("git-clone-url-invalid")
        dest = self._resolve(payload.get("dest"), what="dest")
        if dest.is_dir() and any(dest.iterdir()) or dest.is_file():
            _fail("git-clone-dest-exists", 409)
        dest.parent.mkdir(parents=True, exist_ok=True)
        result = self._run(
            ["git", "clone", "--", url, str(dest)],
            timeout=self._timeout(payload, 120),
        )
        return {**result, "dest": str(dest)}

    # -- editor -------------------------------------------------------

    def editor_tree(self, payload):
        root = self._resolve(payload.get("path"), what="path")
        if not root.is_dir():
            _fail("editor-path-not-a-directory", 404)
        depth = payload.get("depth", 2)
        if isinstance(depth, bool) or not isinstance(depth, int):
            _fail("editor-depth-invalid")
        depth = max(0, min(5, depth))
        entries = []

        def walk(directory: Path, level: int):
            try:
                children = sorted(
                    directory.iterdir(), key=lambda p: (not p.is_dir(), p.name)
                )
            except OSError:
                return
            for child in children:
                if len(entries) >= MAX_TREE_ENTRIES:
                    return
                is_dir = child.is_dir() and not child.is_symlink()
                entry = {
                    "name": child.name, "path": str(child),
                    "type": "directory" if is_dir else "file",
                    "depth": level,
                }
                if not is_dir:
                    try:
                        entry["size"] = child.stat().st_size
                    except OSError:
                        entry["size"] = None
                entries.append(entry)
                if is_dir and level < depth and child.name != ".git":
                    walk(child, level + 1)

        walk(root, 0)
        return {
            "path": str(root), "entries": entries,
            "truncated": len(entries) >= MAX_TREE_ENTRIES,
        }

    def editor_read(self, payload):
        path = self._resolve(payload.get("path"), what="path")
        if not path.is_file():
            _fail("editor-file-not-found", 404)
        size = path.stat().st_size
        if size > MAX_EDITOR_BYTES:
            return {
                "ok": False, "reason": "editor-file-too-large",
                "path": str(path), "size": size, "limit": MAX_EDITOR_BYTES,
            }
        data = path.read_bytes()
        if b"\0" in data[:8192]:
            return {"path": str(path), "size": size, "binary": True, "content": None}
        try:
            content = data.decode("utf-8")
        except UnicodeDecodeError:
            return {"path": str(path), "size": size, "binary": True, "content": None}
        return {"path": str(path), "size": size, "binary": False, "content": content}

    @staticmethod
    def _atomic_write(path: Path, data: bytes, mode=None):
        path.parent.mkdir(parents=True, exist_ok=True)
        fd, tmp = tempfile.mkstemp(dir=str(path.parent), prefix=".ordax-editor-")
        try:
            with os.fdopen(fd, "wb") as handle:
                handle.write(data)
            if mode is not None:
                os.chmod(tmp, mode)
            os.replace(tmp, path)
        except BaseException:
            try:
                os.unlink(tmp)
            except OSError:
                pass
            raise

    def _editor_content(self, payload) -> bytes:
        content = payload.get("content", "")
        if not isinstance(content, str):
            _fail("editor-content-invalid")
        data = content.encode("utf-8")
        if len(data) > MAX_EDITOR_BYTES:
            _fail("editor-content-too-large", 413)
        return data

    def editor_write(self, payload):
        path = self._resolve(payload.get("path"), what="path")
        if path.is_dir():
            _fail("editor-path-is-a-directory")
        data = self._editor_content(payload)
        mode = path.stat().st_mode & 0o777 if path.exists() else None
        self._atomic_write(path, data, mode)
        return {"path": str(path), "size": len(data)}

    def editor_create(self, payload):
        path = self._resolve(payload.get("path"), what="path")
        if path.exists() or path.is_symlink():
            _fail("editor-path-exists", 409)
        kind = payload.get("kind", "file")
        if kind == "directory":
            path.mkdir(parents=True)
            return {"path": str(path), "type": "directory"}
        if kind != "file":
            _fail("editor-kind-invalid")
        data = self._editor_content(payload)
        self._atomic_write(path, data)
        return {"path": str(path), "type": "file", "size": len(data)}

    def editor_rename(self, payload):
        source = self._resolve(payload.get("from"), what="from")
        dest = self._resolve(payload.get("to"), what="to")
        if not source.exists():
            _fail("editor-file-not-found", 404)
        if dest.exists() or dest.is_symlink():
            _fail("editor-path-exists", 409)
        dest.parent.mkdir(parents=True, exist_ok=True)
        os.replace(source, dest)
        return {"from": str(source), "to": str(dest)}

    def editor_delete(self, payload):
        path = self._resolve(payload.get("path"), what="path")
        if any(path == root.resolve() for root in self.roots):
            _fail("editor-delete-root-refused", 403)
        if not path.exists() and not path.is_symlink():
            _fail("editor-file-not-found", 404)
        if path.is_dir() and not path.is_symlink():
            if any(path.iterdir()) and payload.get("recursive") is not True:
                _fail("editor-directory-not-empty", 409)
            shutil.rmtree(path)
        else:
            path.unlink()
        return {"path": str(path), "deleted": True}

    # -- containers ---------------------------------------------------

    def _container_runtime(self):
        for name in CONTAINER_RUNTIMES:
            exe = self._which(name)
            if exe:
                return name, exe
        return None, None

    def _containers_unavailable(self):
        return {
            "ok": False, "available": False, "reason": "containers-unavailable",
            "detail": "podman (alias docker) não encontrado no PATH",
            "candidates": list(CONTAINER_RUNTIMES),
        }

    def _container_run(self, payload, args, timeout=60):
        name, _ = self._container_runtime()
        if not name:
            return self._containers_unavailable()
        result = self._run([name, *args], timeout=self._timeout(payload, timeout))
        return {"runtime": name, **result}

    def containers_status(self, payload):
        name, exe = self._container_runtime()
        if not name:
            return self._containers_unavailable()
        version = self._run([name, "--version"], timeout=10)
        return {
            "available": True, "runtime": name, "path": exe,
            "version": version["stdout"].strip() or None,
            "daemonOk": version["ok"],
        }

    @staticmethod
    def _tabular(stdout, fields):
        rows = []
        for line in stdout.splitlines():
            parts = line.split("\t")
            if len(parts) == len(fields) and any(parts):
                rows.append(dict(zip(fields, parts)))
        return rows

    def containers_list(self, payload):
        result = self._container_run(payload, [
            "ps", "-a", "--format",
            "{{.ID}}\t{{.Names}}\t{{.Image}}\t{{.Status}}",
        ])
        if not result["ok"]:
            return result
        return {
            "runtime": result["runtime"],
            "containers": self._tabular(
                result["stdout"], ("id", "name", "image", "status")
            ),
        }

    def containers_images(self, payload):
        result = self._container_run(payload, [
            "images", "--format",
            "{{.Repository}}\t{{.Tag}}\t{{.ID}}\t{{.Size}}",
        ])
        if not result["ok"]:
            return result
        return {
            "runtime": result["runtime"],
            "images": self._tabular(
                result["stdout"], ("repository", "tag", "id", "size")
            ),
        }

    def containers_run(self, payload):
        image = self._str(payload, "image", max_len=512)
        if image.startswith("-") or any(c.isspace() for c in image):
            _fail("containers-image-invalid")
        args = ["run"]
        if payload.get("detach", True) is True:
            args.append("-d")
        name = payload.get("name")
        if name is not None:
            if not isinstance(name, str) or not _NAME_RE.fullmatch(name):
                _fail("containers-name-invalid")
            args += ["--name", name]
        for port in payload.get("ports") or []:
            if not isinstance(port, str) or not _PORT_MAP_RE.fullmatch(port):
                _fail("containers-port-invalid")
            args += ["-p", port]
        env = payload.get("env") or {}
        if not isinstance(env, dict) or len(env) > 64:
            _fail("containers-env-invalid")
        for key, value in env.items():
            if not re.fullmatch(r"[A-Za-z_][A-Za-z0-9_]*", str(key)):
                _fail("containers-env-invalid")
            args += ["-e", f"{key}={value}"]
        for volume in payload.get("volumes") or []:
            if not isinstance(volume, str) or ":" not in volume:
                _fail("containers-volume-invalid")
            source, _, target = volume.partition(":")
            self._resolve(source, what="volume")
            if not target.startswith("/"):
                _fail("containers-volume-invalid")
            args += ["-v", volume]
        args.append(image)
        command = payload.get("command") or []
        if not isinstance(command, list) or not all(
            isinstance(c, str) for c in command
        ):
            _fail("containers-command-invalid")
        args += command
        return self._container_run(payload, args, timeout=120)

    def _container_ref(self, payload) -> str:
        ref = self._str(payload, "container", max_len=256)
        if ref.startswith("-") or any(c.isspace() for c in ref):
            _fail("containers-ref-invalid")
        return ref

    def containers_stop(self, payload):
        return self._container_run(payload, ["stop", self._container_ref(payload)])

    def containers_remove(self, payload):
        args = ["rm"]
        if payload.get("force") is True:
            args.append("-f")
        args.append(self._container_ref(payload))
        return self._container_run(payload, args)

    # -- VMs ----------------------------------------------------------

    def _qemu_binaries(self) -> list:
        path = self._env().get("PATH", "")
        found = {}
        for directory in path.split(os.pathsep):
            if not directory:
                continue
            try:
                names = os.listdir(directory)
            except OSError:
                continue
            for name in names:
                if name.startswith("qemu-system-") and name not in found:
                    exe = self._which(name)
                    if exe:
                        found[name] = exe
        return [{"name": n, "path": found[n]} for n in sorted(found)]

    def _kvm_probe(self) -> dict:
        present = self.kvm_path.exists()
        return {
            "path": str(self.kvm_path), "present": present,
            "accessible": present and os.access(self.kvm_path, os.R_OK | os.W_OK),
        }

    def _vm_unavailable(self):
        return {
            "ok": False, "available": False, "reason": "vm-unavailable",
            "detail": "qemu-system-*/virsh não encontrado no PATH",
            "kvm": self._kvm_probe(), "vmRoot": str(self.vm_root),
        }

    @staticmethod
    def _pid_alive(pidfile: Path):
        try:
            pid = int(pidfile.read_text().strip())
            os.kill(pid, 0)
            return pid
        except (OSError, ValueError):
            return None

    def vm_status(self, payload):
        qemu = self._qemu_binaries()
        virsh = self._which("virsh")
        if not qemu and not virsh:
            return self._vm_unavailable()
        return {
            "available": True, "qemu": qemu, "virsh": bool(virsh),
            "kvm": self._kvm_probe(), "vmRoot": str(self.vm_root),
        }

    def vm_list(self, payload):
        qemu = self._qemu_binaries()
        virsh = self._which("virsh")
        if not qemu and not virsh:
            return self._vm_unavailable()
        images = []
        if self.vm_root.is_dir():
            for entry in sorted(self.vm_root.iterdir()):
                if entry.is_file() and entry.suffix in {
                    ".qcow2", ".img", ".vmdk", ".raw", ".iso",
                }:
                    pid = self._pid_alive(
                        self.vm_root / f"{entry.stem}.pid"
                    )
                    images.append({
                        "name": entry.stem, "image": str(entry),
                        "size": entry.stat().st_size,
                        "running": pid is not None, "pid": pid,
                    })
        result = {
            "available": True, "qemu": qemu, "virsh": bool(virsh),
            "kvm": self._kvm_probe(), "vmRoot": str(self.vm_root),
            "vms": images,
        }
        if virsh:
            listed = self._run(["virsh", "list", "--all"], timeout=15)
            result["virshList"] = listed["stdout"] if listed["ok"] else None
            if not listed["ok"]:
                result["virshError"] = listed["stderr"].strip()[:200] or listed.get("reason")
        return result

    def _vm_name(self, payload) -> str:
        name = self._str(payload, "name", max_len=128)
        if not _NAME_RE.fullmatch(name):
            _fail("vm-name-invalid")
        return name

    def vm_start(self, payload):
        name = self._vm_name(payload)
        if payload.get("via") == "virsh":
            if not self._which("virsh"):
                return self._vm_unavailable()
            return {"via": "virsh", **self._run(["virsh", "start", name], timeout=60)}
        qemu = self._qemu_binaries()
        if not qemu:
            return self._vm_unavailable()
        arch = payload.get("arch", "x86_64")
        chosen = next(
            (q for q in qemu if q["name"] == f"qemu-system-{arch}"), qemu[0]
        )
        image_value = payload.get("image") or str(self.vm_root / f"{name}.qcow2")
        image = self._resolve(image_value, what="image")
        if not image.is_file():
            _fail("vm-image-not-found", 404)
        memory = payload.get("memoryMiB", 2048)
        cpus = payload.get("cpus", 2)
        if isinstance(memory, bool) or not isinstance(memory, int) \
                or isinstance(cpus, bool) or not isinstance(cpus, int):
            _fail("vm-resources-invalid")
        memory = max(256, min(65536, memory))
        cpus = max(1, min(32, cpus))
        display = payload.get("display", "none")
        if display not in {"none", "gtk", "sdl"}:
            _fail("vm-display-invalid")
        self.vm_root.mkdir(parents=True, exist_ok=True)
        pidfile = self.vm_root / f"{name}.pid"
        if self._pid_alive(pidfile):
            return {"ok": False, "reason": "vm-already-running", "name": name}
        fmt = "qcow2" if image.suffix == ".qcow2" else "raw"
        kvm = self._kvm_probe()
        accel = "kvm" if kvm["accessible"] else "tcg"
        args = [
            chosen["path"], "-name", name, "-m", str(memory),
            "-smp", str(cpus), "-accel", accel,
            "-drive", f"file={image},format={fmt},if=virtio",
            "-display", display, "-daemonize", "-pidfile", str(pidfile),
        ]
        result = self._run(args, timeout=60)
        return {
            **result, "name": name, "image": str(image), "accel": accel,
            "kvm": kvm, "pid": self._pid_alive(pidfile),
        }

    def vm_stop(self, payload):
        name = self._vm_name(payload)
        if payload.get("via") == "virsh":
            if not self._which("virsh"):
                return self._vm_unavailable()
            verb = "destroy" if payload.get("force") is True else "shutdown"
            return {"via": "virsh", **self._run(["virsh", verb, name], timeout=60)}
        pidfile = self.vm_root / f"{name}.pid"
        pid = self._pid_alive(pidfile)
        if pid is None:
            return {"ok": False, "reason": "vm-not-running", "name": name}
        try:
            os.kill(pid, signal.SIGKILL if payload.get("force") is True else signal.SIGTERM)
        except OSError as exc:
            return {"ok": False, "reason": "vm-stop-failed", "detail": str(exc)[:200]}
        return {"name": name, "pid": pid, "stopped": True}

    # -- SSH (key-only; password typing never happens) -----------------

    def _ssh_server_binary(self):
        for name in ("dropbear", "sshd"):
            exe = self._which(name)
            if exe:
                return name, exe
        return None, None

    @property
    def _ssh_pidfile(self) -> Path:
        return self.ssh_dir / "server.pid"

    def _authorized_keys_path(self) -> Path:
        return self.ssh_dir / "authorized_keys"

    def _read_authorized_keys(self) -> list:
        path = self._authorized_keys_path()
        keys = []
        if path.is_file():
            for line in path.read_text("utf-8", "replace").splitlines():
                match = _PUBKEY_RE.match(line.strip())
                if match:
                    keys.append({
                        "type": match.group(1), "blob": match.group(2),
                        "comment": (match.group(3) or "").strip(),
                        "fingerprint": self._fingerprint(match.group(2)),
                    })
        return keys

    @staticmethod
    def _fingerprint(blob: str) -> str:
        try:
            digest = hashlib.sha256(base64.b64decode(blob)).digest()
        except (ValueError, TypeError):
            return ""
        return "SHA256:" + base64.b64encode(digest).decode().rstrip("=")

    def _public_keys(self) -> list:
        keys = []
        if self.ssh_dir.is_dir():
            for entry in sorted(self.ssh_dir.glob("*.pub")):
                match = _PUBKEY_RE.match(
                    entry.read_text("utf-8", "replace").strip()
                )
                if match:
                    keys.append({
                        "name": entry.stem, "type": match.group(1),
                        "comment": (match.group(3) or "").strip(),
                        "fingerprint": self._fingerprint(match.group(2)),
                        "publicKey": entry.read_text("utf-8", "replace").strip(),
                    })
        return keys

    def ssh_status(self, payload):
        server_name, server_path = self._ssh_server_binary()
        pid = self._pid_alive(self._ssh_pidfile)
        return {
            "available": bool(self._which("ssh") or server_name),
            "client": {"ssh": bool(self._which("ssh")),
                       "sshKeygen": bool(self._which("ssh-keygen"))},
            "server": {
                "available": bool(server_name), "binary": server_name,
                "path": server_path, "running": pid is not None, "pid": pid,
                "passwordAuth": "off",
                "detail": None if server_name else
                "dropbear/sshd não encontrado no PATH",
            },
            "sshDir": str(self.ssh_dir),
            "keys": self._public_keys(),
            "authorizedKeys": [
                {k: v for k, v in key.items() if k != "blob"}
                for key in self._read_authorized_keys()
            ],
        }

    def ssh_keygen(self, payload):
        if not self._which("ssh-keygen"):
            return {
                "ok": False, "available": False, "reason": "ssh-keygen-unavailable",
                "detail": "ssh-keygen não encontrado no PATH",
            }
        name = self._str(payload, "name", max_len=128)
        if not _NAME_RE.fullmatch(name):
            _fail("ssh-key-name-invalid")
        key_type = payload.get("type", "ed25519")
        if key_type not in {"ed25519", "rsa", "ecdsa"}:
            _fail("ssh-key-type-invalid")
        comment = self._str(payload, "comment", required=False, max_len=200) or "ordax-owner"
        self.ssh_dir.mkdir(parents=True, exist_ok=True)
        os.chmod(self.ssh_dir, 0o700)
        private = self.ssh_dir / name
        if private.exists() and payload.get("overwrite") is not True:
            _fail("ssh-key-exists", 409)
        if private.exists():
            private.unlink()
            Path(str(private) + ".pub").unlink(missing_ok=True)
        result = self._run([
            "ssh-keygen", "-t", key_type, "-f", str(private),
            "-N", "", "-C", comment,
        ], timeout=30)
        if not result["ok"]:
            return result
        os.chmod(private, 0o600)
        public = Path(str(private) + ".pub").read_text("utf-8").strip()
        match = _PUBKEY_RE.match(public)
        return {
            "name": name, "type": key_type, "publicKey": public,
            "fingerprint": self._fingerprint(match.group(2)) if match else None,
        }

    def ssh_test(self, payload):
        if not self._which("ssh"):
            return {
                "ok": False, "available": False, "reason": "ssh-unavailable",
                "detail": "ssh não encontrado no PATH",
            }
        host = self._str(payload, "host", max_len=253)
        if not _HOST_RE.fullmatch(host):
            _fail("ssh-host-invalid")
        port = payload.get("port", 22)
        if isinstance(port, bool) or not isinstance(port, int) or not 1 <= port <= 65535:
            _fail("ssh-port-invalid")
        user = payload.get("user")
        target = host
        if user is not None:
            if not isinstance(user, str) or not _USER_RE.fullmatch(user):
                _fail("ssh-user-invalid")
            target = f"{user}@{host}"
        args = [
            "ssh", "-o", "BatchMode=yes", "-o", "ConnectTimeout=5",
            "-o", "StrictHostKeyChecking=accept-new",
            "-o", f"UserKnownHostsFile={self.ssh_dir / 'known_hosts'}",
            "-p", str(port),
        ]
        identity = payload.get("identity")
        if identity is not None:
            if not isinstance(identity, str) or not _NAME_RE.fullmatch(identity):
                _fail("ssh-identity-invalid")
            args += ["-i", str(self.ssh_dir / identity), "-o", "IdentitiesOnly=yes"]
        self.ssh_dir.mkdir(parents=True, exist_ok=True)
        args += [target, "true"]
        return self._run(args, timeout=self._timeout(payload, 15))

    def ssh_server_status(self, payload):
        server = self.ssh_status(payload)["server"]
        return {"server": server, "available": server["available"]}

    def _ensure_host_key(self, server_name: str) -> Path:
        self.ssh_dir.mkdir(parents=True, exist_ok=True)
        os.chmod(self.ssh_dir, 0o700)
        hostkey = self.ssh_dir / "hostkey"
        if hostkey.exists():
            os.chmod(hostkey, 0o600)
            return hostkey
        if server_name == "dropbear" and self._which("dropbearkey"):
            result = self._run(
                ["dropbearkey", "-t", "ed25519", "-f", str(hostkey)], timeout=30
            )
        elif self._which("ssh-keygen"):
            result = self._run([
                "ssh-keygen", "-t", "ed25519", "-f", str(hostkey),
                "-N", "", "-C", "ordax-host",
            ], timeout=30)
        else:
            return None
        if not result["ok"] or not hostkey.exists():
            return None
        os.chmod(hostkey, 0o600)
        return hostkey

    def ssh_server_start(self, payload):
        server_name, server_path = self._ssh_server_binary()
        if not server_name:
            return {
                "ok": False, "available": False, "reason": "ssh-server-unavailable",
                "detail": "dropbear/sshd não encontrado no PATH",
                "passwordAuth": "off",
            }
        if self._pid_alive(self._ssh_pidfile):
            return {"ok": False, "reason": "ssh-server-already-running",
                    "binary": server_name, "passwordAuth": "off"}
        port = payload.get("port", 2222)
        if isinstance(port, bool) or not isinstance(port, int) or not 1 <= port <= 65535:
            _fail("ssh-port-invalid")
        bind = payload.get("bind", "0.0.0.0")
        if not isinstance(bind, str) or not _HOST_RE.fullmatch(bind):
            _fail("ssh-bind-invalid")
        hostkey = self._ensure_host_key(server_name)
        if hostkey is None:
            return {"ok": False, "reason": "ssh-hostkey-failed",
                    "detail": "não foi possível gerar a host key (0600)",
                    "passwordAuth": "off"}
        self._authorized_keys_path().touch(exist_ok=True)
        os.chmod(self._authorized_keys_path(), 0o600)
        if server_name == "dropbear":
            # -s disables password logins; HOME points at the owner home
            # so dropbear reads our authorized_keys.
            args = [server_path, "-F", "-s", "-r", str(hostkey),
                    "-p", f"{bind}:{port}", "-P", str(self._ssh_pidfile)]
        else:
            config = self.ssh_dir / "sshd_config"
            config.write_text("\n".join([
                f"Port {port}", f"ListenAddress {bind}",
                f"HostKey {hostkey}",
                f"AuthorizedKeysFile {self._authorized_keys_path()}",
                f"PidFile {self._ssh_pidfile}",
                "PasswordAuthentication no",
                "ChallengeResponseAuthentication no",
                "KbdInteractiveAuthentication no",
                "PubkeyAuthentication yes",
                "PermitRootLogin prohibit-password",
                "StrictModes no", "UsePAM no", "",
            ]), encoding="utf-8")
            os.chmod(config, 0o600)
            args = [server_path, "-f", str(config), "-E",
                    str(self.ssh_dir / "sshd.log")]
        log = open(self.ssh_dir / "server.log", "ab")
        try:
            proc = subprocess.Popen(
                args, stdout=log, stderr=log, env=self._env(),
                start_new_session=True,
            )
        except OSError as exc:
            return {"ok": False, "reason": "ssh-server-start-failed",
                    "detail": str(exc)[:200], "passwordAuth": "off"}
        finally:
            log.close()
        time.sleep(0.5)
        if proc.poll() is not None:
            tail = ""
            for log_name in ("server.log", "sshd.log"):
                log_path = self.ssh_dir / log_name
                if log_path.is_file():
                    tail = log_path.read_bytes()[-2048:].decode("utf-8", "replace")
                    if tail.strip():
                        break
            return {"ok": False, "reason": "ssh-server-start-failed",
                    "binary": server_name, "exitCode": proc.returncode,
                    "detail": tail.strip()[-500:] or "servidor saiu ao iniciar",
                    "passwordAuth": "off"}
        if server_name == "dropbear":
            self._ssh_pidfile.write_text(str(proc.pid))
        return {"binary": server_name, "running": True, "pid": proc.pid,
                "bind": bind, "port": port, "passwordAuth": "off"}

    def ssh_server_stop(self, payload):
        pid = self._pid_alive(self._ssh_pidfile)
        if pid is None:
            return {"ok": False, "reason": "ssh-server-not-running",
                    "passwordAuth": "off"}
        try:
            os.kill(pid, signal.SIGTERM)
        except OSError as exc:
            return {"ok": False, "reason": "ssh-server-stop-failed",
                    "detail": str(exc)[:200]}
        return {"stopped": True, "pid": pid, "passwordAuth": "off"}

    def _write_authorized_keys(self, keys):
        self.ssh_dir.mkdir(parents=True, exist_ok=True)
        os.chmod(self.ssh_dir, 0o700)
        lines = [
            f"{k['type']} {k['blob']}" + (f" {k['comment']}" if k["comment"] else "")
            for k in keys
        ]
        self._atomic_write(
            self._authorized_keys_path(),
            ("\n".join(lines) + ("\n" if lines else "")).encode(), 0o600,
        )

    def ssh_authorized_add(self, payload):
        line = self._str(payload, "publicKey", max_len=8192)
        match = _PUBKEY_RE.match(line)
        if not match:
            _fail("ssh-public-key-invalid")
        keys = self._read_authorized_keys()
        if any(k["blob"] == match.group(2) for k in keys):
            return {"added": False, "reason": "ssh-key-already-authorized",
                    "fingerprint": self._fingerprint(match.group(2))}
        keys.append({
            "type": match.group(1), "blob": match.group(2),
            "comment": (match.group(3) or "").strip(),
            "fingerprint": self._fingerprint(match.group(2)),
        })
        self._write_authorized_keys(keys)
        return {"added": True, "fingerprint": keys[-1]["fingerprint"],
                "count": len(keys)}

    def ssh_authorized_list(self, payload):
        return {"authorizedKeys": [
            {k: v for k, v in key.items() if k != "blob"}
            for key in self._read_authorized_keys()
        ]}

    def ssh_authorized_remove(self, payload):
        fingerprint = self._str(payload, "fingerprint", max_len=256)
        keys = self._read_authorized_keys()
        kept = [k for k in keys if k["fingerprint"] != fingerprint]
        if len(kept) == len(keys):
            return {"ok": False, "reason": "ssh-key-not-found",
                    "fingerprint": fingerprint}
        self._write_authorized_keys(kept)
        return {"removed": True, "fingerprint": fingerprint, "count": len(kept)}

    # -- sync (local dirs, sha256 manifest, conflict-aware) -----------

    def _sync_excludes(self, payload) -> list:
        excludes = payload.get("exclude", [".git"])
        if not isinstance(excludes, list) or not all(
            isinstance(e, str) and e.strip() and ".." not in Path(e).parts
            for e in excludes
        ):
            _fail("sync-exclude-invalid")
        return [e.strip().strip("/") for e in excludes]

    @staticmethod
    def _excluded(rel: str, excludes) -> bool:
        parts = rel.split("/")
        return any(
            rel == ex or rel.startswith(ex + "/") or ex in parts
            for ex in excludes
        )

    def _manifest(self, root: Path, excludes) -> dict:
        manifest = {}
        skipped = []
        if not root.is_dir():
            return {"files": manifest, "skipped": skipped}
        for dirpath, dirnames, filenames in os.walk(root):
            dirnames[:] = [
                d for d in dirnames
                if not self._excluded(
                    str((Path(dirpath) / d).relative_to(root)), excludes
                ) and not (Path(dirpath) / d).is_symlink()
            ]
            for filename in filenames:
                path = Path(dirpath) / filename
                rel = str(path.relative_to(root))
                if self._excluded(rel, excludes):
                    continue
                if path.is_symlink() or not path.is_file():
                    skipped.append(rel)
                    continue
                if len(manifest) >= MAX_SYNC_FILES:
                    _fail("sync-too-many-files", 413)
                digest = hashlib.sha256()
                with path.open("rb") as handle:
                    for chunk in iter(lambda: handle.read(65536), b""):
                        digest.update(chunk)
                manifest[rel] = {
                    "sha256": digest.hexdigest(), "size": path.stat().st_size,
                }
        return {"files": manifest, "skipped": skipped}

    def _sync_plan(self, payload):
        source = self._resolve(payload.get("source"), what="source")
        dest = self._resolve(payload.get("destination"), what="destination")
        if source == dest:
            _fail("sync-same-directory")
        if not source.is_dir():
            _fail("sync-source-not-found", 404)
        if dest.exists() and not dest.is_dir():
            _fail("sync-destination-not-a-directory")
        excludes = self._sync_excludes(payload)
        src = self._manifest(source, excludes)
        dst = self._manifest(dest, excludes)
        base = payload.get("baseManifest") or {}
        if not isinstance(base, dict):
            _fail("sync-base-manifest-invalid")
        # Accept both {rel: sha256} and {rel: {sha256: ...}} base shapes.
        base_hashes = {
            rel: (value.get("sha256") if isinstance(value, dict) else value)
            for rel, value in base.items()
        }
        copy, update, same, conflicts = [], [], 0, []
        for rel, meta in sorted(src["files"].items()):
            current = dst["files"].get(rel)
            if current is None:
                if rel in base_hashes:
                    conflicts.append({"path": rel, "reason": "deleted-at-destination"})
                else:
                    copy.append(rel)
            elif current["sha256"] == meta["sha256"]:
                same += 1
            elif rel in base_hashes and base_hashes[rel] not in (
                meta["sha256"], current["sha256"],
            ):
                conflicts.append({"path": rel, "reason": "both-changed"})
            elif rel in base_hashes and base_hashes[rel] == meta["sha256"]:
                conflicts.append({"path": rel, "reason": "destination-changed"})
            else:
                update.append(rel)
        extra = sorted(set(dst["files"]) - set(src["files"]))
        plan = {
            "source": str(source), "destination": str(dest),
            "exclude": excludes, "copy": copy, "update": update,
            "same": same, "extra": extra, "conflicts": conflicts,
            "skippedSymlinks": src["skipped"],
            "manifest": src["files"], "destinationManifest": dst["files"],
            "rsyncAvailable": bool(self._which("rsync")),
        }
        return source, dest, excludes, src, dst, plan

    def sync_plan(self, payload):
        *_, plan = self._sync_plan(payload)
        return {"dryRun": True, **plan}

    def sync_apply(self, payload):
        source, dest, excludes, src, dst, plan = self._sync_plan(payload)
        if payload.get("dryRun") is True:
            return {"dryRun": True, "applied": False, **plan}
        if plan["conflicts"] and payload.get("force") is not True:
            return {"ok": False, "reason": "sync-conflict", "applied": False, **plan}
        delete = payload.get("delete") is True
        dest.mkdir(parents=True, exist_ok=True)
        engine = "python"
        if self._which("rsync") and payload.get("engine") != "python":
            engine = "rsync"
            args = ["rsync", "-rpt", "--no-links"]
            for ex in excludes:
                args.append(f"--exclude={ex}")
            if delete:
                args.append("--delete")
            args += [f"{source}/", f"{dest}/"]
            result = self._run(args, timeout=self._timeout(payload, 300))
            if not result["ok"]:
                return {"applied": False, "engine": engine, **result, **plan}
        else:
            forced = [c["path"] for c in plan["conflicts"]] \
                if payload.get("force") is True else []
            for rel in plan["copy"] + plan["update"] + forced:
                target = dest / rel
                self._atomic_write(target, (source / rel).read_bytes())
                shutil.copystat(source / rel, target)
            # Mirror empty directories too.
            for dirpath, dirnames, _ in os.walk(source):
                dirnames[:] = [
                    d for d in dirnames
                    if not self._excluded(
                        str((Path(dirpath) / d).relative_to(source)), excludes
                    )
                ]
                rel_dir = Path(dirpath).relative_to(source)
                if str(rel_dir) != ".":
                    (dest / rel_dir).mkdir(parents=True, exist_ok=True)
            if delete:
                for rel in plan["extra"]:
                    (dest / rel).unlink(missing_ok=True)
        after = self._manifest(dest, excludes)
        verified = all(
            after["files"].get(rel, {}).get("sha256") == meta["sha256"]
            for rel, meta in src["files"].items()
        )
        return {
            "dryRun": False, "applied": True, "engine": engine,
            "deleted": plan["extra"] if delete else [],
            "verified": verified, **plan,
        }

    _ACTIONS = {
        "git.status": git_status, "git.diff": git_diff, "git.log": git_log,
        "git.stage": git_stage, "git.unstage": git_unstage,
        "git.commit": git_commit, "git.branch": git_branch,
        "git.switch": git_switch, "git.pull": git_pull,
        "git.push": git_push, "git.fetch": git_fetch, "git.clone": git_clone,
        "editor.tree": editor_tree, "editor.read": editor_read,
        "editor.write": editor_write, "editor.create": editor_create,
        "editor.rename": editor_rename, "editor.delete": editor_delete,
        "containers.status": containers_status,
        "containers.list": containers_list,
        "containers.images": containers_images,
        "containers.run": containers_run,
        "containers.stop": containers_stop,
        "containers.remove": containers_remove,
        "vm.status": vm_status, "vm.list": vm_list,
        "vm.start": vm_start, "vm.stop": vm_stop,
        "ssh.status": ssh_status, "ssh.keygen": ssh_keygen,
        "ssh.test": ssh_test,
        "ssh.server.status": ssh_server_status,
        "ssh.server.start": ssh_server_start,
        "ssh.server.stop": ssh_server_stop,
        "ssh.authorized-keys.add": ssh_authorized_add,
        "ssh.authorized-keys.list": ssh_authorized_list,
        "ssh.authorized-keys.remove": ssh_authorized_remove,
        "ssh.authorized_keys.add": ssh_authorized_add,
        "ssh.authorized_keys.list": ssh_authorized_list,
        "ssh.authorized_keys.remove": ssh_authorized_remove,
        "sync.plan": sync_plan, "sync.apply": sync_apply,
    }


def dispatch_owner_devtools(action, payload, *, checkout_roots, state_roots,
                            local_install_root=DEFAULT_LOCAL_INSTALL_ROOT):
    """Endpoint helper: one action against the host's owner roots."""
    tools = OwnerDevtools(
        checkout_roots=checkout_roots, state_roots=state_roots,
        local_install_root=local_install_root,
    )
    return tools.dispatch(action, payload)
