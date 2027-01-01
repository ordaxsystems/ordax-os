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
import json
import os
import re
import shutil
import signal
import subprocess
import tempfile
import time
from pathlib import Path
from urllib.parse import quote, unquote, urlsplit, urlunsplit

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
_HOST_RE = re.compile(r"^[A-Za-z0-9_][A-Za-z0-9._-]{0,253}$|^[0-9A-Fa-f:]*:[0-9A-Fa-f:.]+$")
_USER_RE = re.compile(r"^[A-Za-z_][A-Za-z0-9_.-]{0,63}$")
_PACKAGE_RE = re.compile(
    r"^(@[a-z0-9][a-z0-9._-]*/)?[A-Za-z0-9][A-Za-z0-9._-]{0,127}"
    r"(\[[A-Za-z0-9,._-]+\])?(==[A-Za-z0-9.!+*_-]+)?$")
_PORT_MAP_RE = re.compile(r"^\d{1,5}:\d{1,5}(/(tcp|udp))?$")
# One of the doors the inbound firewall leaves open (ordax-network: 17642 to
# 17661). Sharing takes them from the other end.
SSH_PORT = 17659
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
        # The host launcher exports HOME=/root; the owner's keys/config
        # live in the persistent state home (where ssh_keygen writes).
        # Inheriting /root made git-over-ssh miss every generated key.
        home = env.get("HOME")
        if not home or not any(
            Path(home).resolve() == root.resolve()
            or root.resolve() in Path(home).resolve().parents
            for root in self.roots
        ):
            env["HOME"] = str(self.home_dir)
        # Zero typing: ssh must never prompt for host key or password.
        # accept-new records a first-seen host key (TOFU); a changed
        # key still fails honestly. Owner-provided command wins.
        env.setdefault(
            "GIT_SSH_COMMAND",
            "ssh -o BatchMode=yes -o StrictHostKeyChecking=accept-new"
            " -o ConnectTimeout=15",
        )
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
            # Own session/process group: on timeout the whole tree
            # (git-remote-https, ssh, ...) dies with the parent.
            # Killing only git left orphans writing into a partial
            # clone that then blocked every retry as dest-exists.
            proc = subprocess.Popen(
                [exe, *argv[1:]], cwd=str(cwd) if cwd else None,
                stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                env=self._env(env_extra), start_new_session=True,
            )
            try:
                out, err = proc.communicate(timeout=timeout)
                code = proc.returncode
            except subprocess.TimeoutExpired:
                try:
                    os.killpg(proc.pid, signal.SIGTERM)
                except (ProcessLookupError, PermissionError):
                    pass
                try:
                    out, err = proc.communicate(timeout=5)
                except subprocess.TimeoutExpired:
                    try:
                        os.killpg(proc.pid, signal.SIGKILL)
                    except (ProcessLookupError, PermissionError):
                        pass
                    out, err = proc.communicate()
                code = 124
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

    def _resolve_entry(self, value, *, what="path") -> Path:
        """Resolve the parent, keep the final component as named.

        _resolve() canonicalizes the final component too, so editor
        rename/delete acted on a symlink's TARGET: deleting a link to
        a directory recursively deleted the real directory and left
        the dangling link, renaming a link renamed its target, and a
        broken link could not be deleted at all. Entry operations
        (create/rename/delete, and the write target check) must name
        the entry itself; only the parent chain is resolved and
        required inside the roots, so a parent symlink escaping the
        roots is still refused.
        """
        if not isinstance(value, str) or not value.strip() or "\0" in value:
            _fail(f"devtools-{what}-invalid")
        candidate = Path(value.strip())
        if not candidate.is_absolute():
            base = next((r for r in self.roots if r.is_dir()), self.roots[0])
            candidate = base / candidate
        if candidate.name in ("", ".", ".."):
            return self._resolve(value, what=what)
        # The root itself (not a symlink to it) keeps its identity so
        # delete/create/write refuse it by name instead of by parent.
        if not candidate.is_symlink():
            for root in self.roots:
                if candidate.resolve() == root.resolve():
                    return root.resolve()
        parent = candidate.parent.resolve()
        for root in self.roots:
            try:
                parent.relative_to(root.resolve())
                return parent / candidate.name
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
        # A subdirectory of a checkout is still that checkout; walk up
        # only while staying inside an owner root.
        roots = [root.resolve() for root in self.roots]
        current = repo
        while True:
            if (current / ".git").exists():
                return current
            if current in roots or current.parent == current:
                break
            current = current.parent
        _fail("git-repo-not-a-repository")

    def _git(self, payload, args, *, repo=None, timeout=None, env_extra=None):
        repo = repo or self._repo(payload)
        return self._run(
            # The checkout may be owned by another uid than the host
            # process (root init vs owner state); trust exactly this
            # already root-confined repo, never a global wildcard.
            ["git", "-c", f"safe.directory={repo}", "-C", str(repo), *args],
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
        # -z: paths are literal (spaces/unicode unquoted) and a rename
        # is "R  new\0old" instead of the unstageable "old -> new".
        result = self._git(payload, ["status", "--porcelain=v1", "--branch", "-z"])
        if not result["ok"]:
            return result
        tokens = result["stdout"].split("\0")
        branch = None
        detached = False
        if tokens and tokens[0].startswith("## "):
            header = tokens.pop(0)[3:].strip()
            if header.startswith("No commits yet on "):
                branch = header[len("No commits yet on "):]
            elif header.startswith("HEAD"):
                detached = True
            else:
                branch = header.split("...")[0].strip() or None
        entries = []
        index = 0
        while index < len(tokens):
            line = tokens[index]
            index += 1
            if len(line) < 4:
                continue
            entry = {"status": line[:2], "path": line[3:]}
            if line[0] in "RC" or line[1] in "RC":
                if index < len(tokens) and tokens[index]:
                    entry["origPath"] = tokens[index]
                    index += 1
            entries.append(entry)
        return {"branch": branch, "detached": detached,
                "entries": entries, "clean": not entries}

    def git_diff(self, payload):
        repo = self._repo(payload)
        paths = payload.get("paths")
        if paths is None and payload.get("path") is not None:
            paths = [payload["path"]]
        rel = self._rel_paths({"paths": paths}) if paths is not None else []
        staged = payload.get("staged") is True
        args = ["diff"] + (["--cached"] if staged else [])
        if rel:
            args += ["--", *rel]
        result = self._git(payload, args, repo=repo)
        if not result["ok"]:
            return result
        diff = result.pop("stdout")
        if rel and not staged:
            # Untracked files have no index diff; `git diff` alone
            # shows empty and the UI would claim "no changes".
            tracked = self._git(
                payload, ["ls-files", "--", *rel], repo=repo)
            known = set(tracked["stdout"].splitlines()) if tracked["ok"] else set()
            for path in rel:
                if path not in known and (repo / path).is_file():
                    extra = self._run(
                        ["git", "-c", f"safe.directory={repo}", "-C", str(repo),
                         "diff", "--no-index", "--", "/dev/null", path],
                        timeout=self._timeout(payload))
                    # --no-index exits 1 exactly when it found a diff.
                    if extra.get("exitCode") in (0, 1):
                        diff += extra["stdout"]
        return {"diff": diff, **result}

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
        if name.startswith(("-", "+")) or ".." in name or "@{" in name or name.endswith(("/", ".lock", ".")):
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
        # Any "<transport>::<address>" runs git-remote-<transport>
        # from PATH (local apps included); only ext:: was blocked.
        # Schemes are allowlisted; scp-like and local paths stay.
        if (
            url.startswith("-")
            or any(ord(ch) < 0x20 for ch in url)
            or re.match(r"^[A-Za-z][A-Za-z0-9+.-]*::", url)
        ):
            _fail("git-clone-url-invalid")
        if "://" in url:
            if url.split("://", 1)[0].lower() not in {"https", "http", "ssh", "git"}:
                _fail("git-clone-url-invalid")
        elif not re.match(r"^[A-Za-z0-9._-]+@[A-Za-z0-9._-]+:.+", url):
            # Local clone only from inside the owner roots; a bare
            # /etc/... path must not become a read primitive.
            self._resolve(url, what="clone-source")
        sanitized_url = None
        secret = None
        if "://" in url:
            parts = urlsplit(url)
            if parts.scheme.lower() not in ("https", "http", "ssh", "git", "file"):
                _fail("git-clone-url-invalid")
            if parts.password:
                # A pasted token must not persist in .git/config:
                # clone with it once, then rewrite origin without it
                # and redact it from any output.
                secret = unquote(parts.password)
                netloc = parts.hostname or ""
                if ":" in netloc and not netloc.startswith("["):
                    netloc = f"[{netloc}]"
                if parts.username:
                    netloc = f"{quote(unquote(parts.username), safe='')}@{netloc}"
                if parts.port:
                    netloc = f"{netloc}:{parts.port}"
                sanitized_url = urlunsplit(parts._replace(netloc=netloc))
        dest = self._resolve(payload.get("dest"), what="dest")
        if dest in [root.resolve() for root in self.roots]:
            _fail("git-clone-dest-invalid")
        if dest.is_dir() and any(dest.iterdir()) or dest.is_file():
            _fail("git-clone-dest-exists", 409)
        args = ["git", "clone"]
        if payload.get("branch") is not None:
            args += ["--branch", self._branch_name(
                {"name": payload["branch"]})]
        depth = payload.get("depth")
        if depth is not None:
            if isinstance(depth, bool) or not isinstance(depth, int) \
                    or not 1 <= depth <= 10000:
                _fail("git-clone-depth-invalid")
            args += ["--depth", str(depth)]
        if payload.get("recurseSubmodules") is True:
            args.append("--recurse-submodules")
        try:
            dest.parent.mkdir(parents=True, exist_ok=True)
            # Clone into a staging sibling and rename on success:
            # a failed/timed-out clone used to leave a partial dest
            # that made every retry fail dest-exists forever.
            staging = Path(tempfile.mkdtemp(
                dir=str(dest.parent), prefix=".ordax-clone-"))
        except OSError:
            _fail("git-clone-dest-invalid", 409)
        # ssh needs the state home to exist for known_hosts/keys.
        try:
            self.ssh_dir.mkdir(parents=True, exist_ok=True)
            os.chmod(self.ssh_dir, 0o700)
        except OSError:
            pass
        try:
            result = self._run(
                [*args, "--", url, str(staging)],
                timeout=self._timeout(payload, 120),
            )
            if not result["ok"]:
                shutil.rmtree(staging, ignore_errors=True)
                if secret:
                    for key in ("stdout", "stderr"):
                        result[key] = result[key].replace(secret, "***")
                return {**result, "dest": str(dest)}
            if sanitized_url:
                self._run(
                    ["git", "-C", str(staging), "remote", "set-url",
                     "origin", sanitized_url],
                    timeout=10,
                )
            if dest.is_dir():
                dest.rmdir()  # pre-existing empty dir
            os.replace(staging, dest)
        except OSError:
            shutil.rmtree(staging, ignore_errors=True)
            _fail("git-clone-dest-invalid", 409)
        if secret:
            for key in ("stdout", "stderr"):
                result[key] = result[key].replace(secret, "***")
        for key in ("stdout", "stderr"):
            result[key] = result[key].replace(str(staging), str(dest))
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
                is_link = child.is_symlink()
                is_dir = child.is_dir() and not is_link
                entry = {
                    "name": child.name, "path": str(child),
                    # Symlink is named as one: a link to a directory is
                    # not a directory the tree can walk, and a broken
                    # link is not a readable file.
                    "type": "symlink" if is_link else
                            "directory" if is_dir else "file",
                    "depth": level,
                }
                if not is_dir:
                    try:
                        entry["size"] = child.lstat().st_size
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

    @staticmethod
    def _decode_editor(data: bytes):
        """(content, encoding) or None when the bytes are not text.

        UTF-8 alone classified every legacy Windows-1252 file (the
        common case for older Brazilian code/config) and every
        UTF-16 file with BOM as binary, so the editor could not open
        them at all. The encoding is reported so a save round-trips
        the same bytes instead of silently converting the file.
        Windows-1252 is only accepted without C0/C1 controls, so
        real binary stays binary.
        """
        def clean(text):
            return all(
                char in "\t\n\r\f\v" or not (ord(char) < 32 or 127 <= ord(char) < 160)
                for char in text
            )
        for bom, encoding, codec in (
            (b"\xff\xfe", "utf-16le", "utf-16-le"),
            (b"\xfe\xff", "utf-16be", "utf-16-be"),
            (b"\xef\xbb\xbf", "utf-8-bom", "utf-8-sig"),
        ):
            if data.startswith(bom):
                try:
                    content = data.decode(codec) if codec == "utf-8-sig" \
                        else data[len(bom):].decode(codec)
                except UnicodeDecodeError:
                    return None
                return (content, encoding) if clean(content) else None
        if b"\0" in data:
            return None
        try:
            return data.decode("utf-8"), "utf-8"
        except UnicodeDecodeError:
            pass
        try:
            content = data.decode("cp1252")
        except UnicodeDecodeError:
            return None
        return (content, "windows-1252") if clean(content) else None

    def editor_read(self, payload):
        entry = self._resolve_entry(payload.get("path"), what="path")
        if entry.is_symlink() and not entry.exists():
            _fail("editor-symlink-broken", 404)
        path = self._resolve(payload.get("path"), what="path")
        if not path.is_file():
            _fail("editor-file-not-found", 404)
        # Bounded read from the opened fd: stat-then-read_bytes let a
        # file growing between the two blow past the editor limit, and
        # binary detection only looked at the first 8 KiB, so a NUL
        # later in the file was handed to the textarea and mangled on
        # save. The sha256 revision lets a later write prove the file
        # did not change under the editor.
        with open(path, "rb") as handle:
            size = os.fstat(handle.fileno()).st_size
            if size > MAX_EDITOR_BYTES:
                return {
                    "ok": False, "reason": "editor-file-too-large",
                    "path": str(path), "size": size,
                    "limit": MAX_EDITOR_BYTES,
                }
            data = handle.read(MAX_EDITOR_BYTES + 1)
        if len(data) > MAX_EDITOR_BYTES:
            return {
                "ok": False, "reason": "editor-file-too-large",
                "path": str(path), "size": len(data),
                "limit": MAX_EDITOR_BYTES,
            }
        revision = hashlib.sha256(data).hexdigest()
        decoded = self._decode_editor(data)
        if decoded is None:
            return {"path": str(path), "size": len(data), "binary": True,
                    "content": None, "encoding": None, "revision": revision}
        content, encoding = decoded
        return {"path": str(path), "size": len(data), "binary": False,
                "content": content, "encoding": encoding, "revision": revision}

    @staticmethod
    def _atomic_write(path: Path, data: bytes, mode=None, exclusive=False):
        path.parent.mkdir(parents=True, exist_ok=True)
        fd, tmp = tempfile.mkstemp(dir=str(path.parent), prefix=".ordax-editor-")
        try:
            with os.fdopen(fd, "wb") as handle:
                handle.write(data)
                handle.flush()
                # USB stick: rename without fsync can resurrect an
                # empty file after power loss despite "saved".
                os.fsync(handle.fileno())
            # mkstemp is 0600; a brand-new editor file gets the normal
            # 0644 instead of silently private, existing files keep
            # their mode.
            os.chmod(tmp, mode if mode is not None else 0o644)
            if exclusive:
                # link+unlink fails if the destination appeared after
                # the exists check; os.replace would overwrite it.
                try:
                    os.link(tmp, path)
                except FileExistsError:
                    _fail("editor-path-exists", 409)
                os.unlink(tmp)
            else:
                os.replace(tmp, path)
            dir_fd = os.open(path.parent, os.O_RDONLY)
            try:
                os.fsync(dir_fd)
            finally:
                os.close(dir_fd)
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
        encoding = payload.get("encoding", "utf-8")
        codecs = {
            "utf-8": ("utf-8", b""),
            "utf-8-bom": ("utf-8", b"\xef\xbb\xbf"),
            "utf-16le": ("utf-16-le", b"\xff\xfe"),
            "utf-16be": ("utf-16-be", b"\xfe\xff"),
            "windows-1252": ("cp1252", b""),
        }
        if encoding not in codecs:
            _fail("editor-encoding-invalid")
        codec, bom = codecs[encoding]
        try:
            data = bom + content.encode(codec)
        except UnicodeEncodeError:
            # e.g. an emoji typed into a Windows-1252 file: refuse by
            # name instead of mangling or silently converting.
            _fail("editor-content-not-encodable", 422)
        if len(data) > MAX_EDITOR_BYTES:
            _fail("editor-content-too-large", 413)
        return data

    def editor_write(self, payload):
        entry = self._resolve_entry(payload.get("path"), what="path")
        if entry.is_symlink():
            # Writing through a valid link edits its target (inside
            # the roots only); a broken link used to silently create
            # the missing target file.
            if not entry.exists():
                _fail("editor-symlink-broken", 409)
            path = self._resolve(payload.get("path"), what="path")
        else:
            path = entry
        if path.is_dir():
            _fail("editor-path-is-a-directory")
        data = self._editor_content(payload)
        expected = payload.get("expectedRevision")
        if expected is not None:
            if not isinstance(expected, str) or not re.fullmatch(
                    r"[0-9a-f]{64}", expected):
                _fail("editor-revision-invalid")
            current = None
            if path.is_file():
                with open(path, "rb") as handle:
                    current = hashlib.sha256(
                        handle.read(MAX_EDITOR_BYTES + 1)).hexdigest()
            if current != expected:
                # The file changed (or vanished) since it was opened:
                # overwriting would silently destroy that change.
                _fail("editor-file-changed", 409)
        mode = path.stat().st_mode & 0o777 if path.exists() else None
        self._atomic_write(path, data, mode)
        return {"path": str(path), "size": len(data),
                "revision": hashlib.sha256(data).hexdigest(),
                "encoding": payload.get("encoding", "utf-8")}

    def editor_create(self, payload):
        # Entry identity: creating over a broken symlink is a
        # conflict, not a silent creation of its missing target.
        path = self._resolve_entry(payload.get("path"), what="path")
        if path.exists() or path.is_symlink():
            _fail("editor-path-exists", 409)
        kind = payload.get("kind", "file")
        if kind == "directory":
            path.mkdir(parents=True)
            return {"path": str(path), "type": "directory"}
        if kind != "file":
            _fail("editor-kind-invalid")
        data = self._editor_content(payload)
        self._atomic_write(path, data, exclusive=True)
        return {"path": str(path), "type": "file", "size": len(data),
                "revision": hashlib.sha256(data).hexdigest()}

    def editor_rename(self, payload):
        # Entry identity on both sides: renaming a symlink moves the
        # link, never its target; a broken link can be renamed.
        source = self._resolve_entry(payload.get("from"), what="from")
        dest = self._resolve_entry(payload.get("to"), what="to")
        if not source.exists() and not source.is_symlink():
            _fail("editor-file-not-found", 404)
        if dest.exists() or dest.is_symlink():
            _fail("editor-path-exists", 409)
        dest.parent.mkdir(parents=True, exist_ok=True)
        if source.is_dir() and not source.is_symlink():
            os.replace(source, dest)
        else:
            # link+unlink never clobbers a destination that appeared
            # after the exists check; follow_symlinks=False hardlinks
            # the link itself, so the moved entry stays a symlink.
            try:
                os.link(source, dest, follow_symlinks=False)
            except FileExistsError:
                _fail("editor-path-exists", 409)
            except OSError as exc:
                if exc.errno != 18:  # EXDEV: checkout/state mounts differ
                    raise
                if source.is_symlink():
                    os.symlink(os.readlink(source), dest)
                else:
                    fd = os.open(dest, os.O_WRONLY | os.O_CREAT | os.O_EXCL,
                                 source.stat().st_mode & 0o777)
                    with os.fdopen(fd, "wb") as handle:
                        handle.write(source.read_bytes())
            source.unlink()
        return {"from": str(source), "to": str(dest)}

    def editor_delete(self, payload):
        # Entry identity: deleting a symlink removes only the link.
        # Resolving it first made recursive delete of a link to a
        # directory wipe the real directory and leave the link.
        path = self._resolve_entry(payload.get("path"), what="path")
        if not path.is_symlink() and any(
                path == root.resolve() for root in self.roots):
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
        # --version succeeds with the daemon dead (docker); only an
        # info round-trip proves the engine answers.
        info = self._run([name, "info"], timeout=15)
        return {
            "ok": info["ok"],
            "available": True, "runtime": name, "path": exe,
            "version": version["stdout"].strip() or None,
            "daemonOk": info["ok"],
            **({} if info["ok"] else {
                "reason": "containers-daemon-unavailable",
                "detail": (info["stderr"].strip() or info.get("reason") or "")[:300],
            }),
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
        ports = payload.get("ports") or []
        if not isinstance(ports, list) or len(ports) > 64:
            _fail("containers-port-invalid")
        for port in ports:
            if not isinstance(port, str) or not _PORT_MAP_RE.fullmatch(port):
                _fail("containers-port-invalid")
            args += ["-p", port]
        env = payload.get("env") or {}
        if not isinstance(env, dict) or len(env) > 64:
            _fail("containers-env-invalid")
        for key, value in env.items():
            if not re.fullmatch(r"[A-Za-z_][A-Za-z0-9_]*", str(key)) \
                    or not isinstance(value, str) or "\0" in value:
                _fail("containers-env-invalid")
            args += ["-e", f"{key}={value}"]
        volumes = payload.get("volumes") or []
        if not isinstance(volumes, list) or len(volumes) > 64:
            _fail("containers-volume-invalid")
        for volume in volumes:
            if not isinstance(volume, str) or ":" not in volume:
                _fail("containers-volume-invalid")
            source, _, rest = volume.partition(":")
            target, _, options = rest.partition(":")
            resolved = self._resolve(source, what="volume")
            if not target.startswith("/") or ".." in Path(target).parts:
                _fail("containers-volume-invalid")
            if options and not re.fullmatch(
                    r"(ro|rw|z|Z|shared|slave|private|rshared|rslave|rprivate)"
                    r"(,(ro|rw|z|Z|shared|slave|private|rshared|rslave|rprivate))*",
                    options):
                _fail("containers-volume-invalid")
            # Pass the resolved source, not a symlink spelling of it.
            args += ["-v", f"{resolved}:{target}" + (f":{options}" if options else "")]
        args.append(image)
        command = payload.get("command") or []
        if not isinstance(command, list) or len(command) > 256 or not all(
            isinstance(c, str) and "\0" not in c for c in command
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

    def containers_start(self, payload):
        return self._container_run(payload, ["start", self._container_ref(payload)])

    def containers_restart(self, payload):
        return self._container_run(
            payload, ["restart", self._container_ref(payload)], timeout=120)

    def containers_logs(self, payload):
        tail = payload.get("tail", 200)
        if isinstance(tail, bool) or not isinstance(tail, int) \
                or not 1 <= tail <= 2000:
            _fail("containers-tail-invalid")
        return self._container_run(
            payload,
            ["logs", "--tail", str(tail), self._container_ref(payload)],
            timeout=30)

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
    def _pid_alive(pidfile: Path, markers=()):
        """PID only if alive AND still the process the pidfile named.

        PIDs are reused: a stale pidfile pointing at an unrelated
        process must never report "running" nor be signalled by
        vm.stop/ssh.server.stop. Identity is the /proc cmdline
        containing every marker; no /proc (non-Linux dev) falls back
        to liveness only.
        """
        try:
            pid = int(pidfile.read_text().strip())
            if pid <= 1:
                return None
            os.kill(pid, 0)
        except (OSError, ValueError):
            return None
        if markers:
            try:
                cmdline = Path(f"/proc/{pid}/cmdline").read_bytes()
            except OSError:
                return pid if not Path("/proc").is_dir() else None
            argv = [part.decode("utf-8", "replace")
                    for part in cmdline.split(b"\0") if part]
            joined = "\0".join(argv)
            if not all(marker in joined for marker in markers):
                return None
        return pid

    def _vm_pid(self, name: str):
        return self._pid_alive(
            self.vm_root / f"{name}.pid", markers=("qemu-system-", name))

    def _ssh_pid(self):
        # Identity of the server the pidfile names: alive AND (its
        # cmdline carries our config dir — true for a real sshd -D -f
        # <ssh_dir>/sshd_config across host restarts — OR it is a direct
        # child this process spawned, whose argv an exec may have
        # replaced). A stale pidfile pointing at an unrelated process
        # (e.g. this host itself) satisfies neither and is never
        # reported running nor signalled.
        try:
            pid = int(self._ssh_pidfile.read_text().strip())
            if pid <= 1:
                return None
            os.kill(pid, 0)
        except (OSError, ValueError):
            return None
        try:
            cmdline = Path(f"/proc/{pid}/cmdline").read_bytes()
            joined = "\0".join(
                part.decode("utf-8", "replace")
                for part in cmdline.split(b"\0") if part)
            if str(self.ssh_dir) in joined:
                return pid
            stat = Path(f"/proc/{pid}/stat").read_text()
            ppid = int(stat.rsplit(") ", 1)[-1].split()[1])
            return pid if ppid == os.getpid() else None
        except (OSError, ValueError, IndexError):
            return pid if not Path("/proc").is_dir() else None

    @staticmethod
    def _process_dead(pid: int) -> bool:
        try:
            reaped, _ = os.waitpid(pid, os.WNOHANG)
            return reaped == pid
        except ChildProcessError:
            pass
        except OSError:
            return True
        try:
            stat = Path(f"/proc/{pid}/stat").read_text()
            return stat.rsplit(") ", 1)[-1].startswith("Z")
        except OSError:
            return True

    def _stop_pid(self, pid: int, force: bool, timeout=3.0) -> bool:
        """Signal and wait; True only when the process is really gone."""
        try:
            os.kill(pid, signal.SIGKILL if force else signal.SIGTERM)
        except OSError:
            return self._process_dead(pid)
        deadline = time.monotonic() + timeout
        while time.monotonic() < deadline:
            if self._process_dead(pid):
                return True
            time.sleep(0.05)
        return self._process_dead(pid)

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
                    pid = self._vm_pid(entry.stem)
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

    @staticmethod
    def _vm_image_format(image: Path) -> str:
        """Real qemu format; guessing raw for a vmdk/qcow2 corrupts it."""
        suffix = image.suffix.lower()
        if suffix in {".qcow2", ".vmdk", ".raw"}:
            return suffix[1:]
        try:
            with image.open("rb") as handle:
                magic = handle.read(4)
        except OSError:
            magic = b""
        if magic == b"QFI\xfb":
            return "qcow2"
        if magic == b"KDMV":
            return "vmdk"
        return "raw"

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
        if not isinstance(arch, str) or not re.fullmatch(r"[A-Za-z0-9_]+", arch):
            _fail("vm-arch-invalid")
        chosen = next(
            (q for q in qemu if q["name"] == f"qemu-system-{arch}"), None
        )
        if chosen is None:
            return {"ok": False, "available": False, "reason": "vm-arch-unavailable",
                    "detail": f"qemu-system-{arch} não encontrado no PATH",
                    "qemu": qemu, "kvm": self._kvm_probe()}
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
        if self._vm_pid(name):
            return {"ok": False, "reason": "vm-already-running", "name": name}
        fmt = self._vm_image_format(image)
        kvm = self._kvm_probe()
        accel = "kvm" if kvm["accessible"] else "tcg"
        args = [
            chosen["path"], "-name", name, "-m", str(memory),
            "-smp", str(cpus), "-accel", accel,
            *(["-cdrom", str(image), "-boot", "d"] if image.suffix == ".iso"
              else ["-drive", f"file={str(image).replace(',', ',,')},format={fmt},if=virtio"]),
            "-display", display, "-daemonize", "-pidfile", str(pidfile),
        ]
        result = self._run(args, timeout=60)
        pid = self._vm_pid(name)
        if result["ok"] and pid is None:
            # -daemonize returned but no live VM owns the pidfile:
            # never report a running VM that is not there.
            result = {**result, "ok": False, "reason": "vm-start-failed",
                      "detail": "qemu saiu sem deixar VM viva (pidfile morto)"}
        return {
            **result, "name": name, "image": str(image), "accel": accel,
            "format": fmt, "kvm": kvm, "pid": pid,
        }

    def vm_stop(self, payload):
        name = self._vm_name(payload)
        if payload.get("via") == "virsh":
            if not self._which("virsh"):
                return self._vm_unavailable()
            verb = "destroy" if payload.get("force") is True else "shutdown"
            return {"via": "virsh", **self._run(["virsh", verb, name], timeout=60)}
        pid = self._vm_pid(name)
        if pid is None:
            return {"ok": False, "reason": "vm-not-running", "name": name}
        if not self._stop_pid(pid, payload.get("force") is True):
            return {"ok": False, "reason": "vm-stop-timeout",
                    "stopped": False, "pid": pid, "name": name,
                    "detail": "VM não saiu após SIGTERM; use force"}
        return {"ok": True, "name": name, "pid": pid, "stopped": True}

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

    @property
    def _ssh_wanted(self) -> Path:
        """Where the owner's last word is kept: there while the server is
        turned on, with the port and address it was turned on with."""
        return self.ssh_dir / "server.json"

    def ssh_server_resume(self):
        """At the start of the system: back on when the owner left it on."""
        try:
            wanted = json.loads(self._ssh_wanted.read_text("utf-8"))
            return self.ssh_server_start({"port": wanted["port"], "bind": wanted["bind"]})
        except (OSError, ValueError, KeyError, TypeError, OwnerDevtoolsError):
            return None

    def _authorized_keys_path(self) -> Path:
        return self.ssh_dir / "authorized_keys"

    def _authorized_raw_lines(self) -> list:
        path = self._authorized_keys_path()
        if not path.is_file():
            return []
        return path.read_text("utf-8", "replace").splitlines()

    @classmethod
    def _parse_authorized_line(cls, line: str):
        """Key entry, with any options prefix (restrict,command=...).

        Options restrict what a key may do; dropping them on rewrite
        silently widens access, so they are parsed and preserved.
        """
        stripped = line.strip()
        if not stripped or stripped.startswith("#"):
            return None
        match = _PUBKEY_RE.match(stripped)
        options = ""
        if not match:
            found = re.search(
                r"(?:^|\s)(" + _PUBKEY_RE.pattern[2:], stripped)
            if not found:
                return None
            options = stripped[:found.start(1)].strip()
            match = found
        return {
            "type": match.group(1), "blob": match.group(2),
            "comment": (match.group(3) or "").strip(),
            "options": options,
            "fingerprint": cls._fingerprint(match.group(2)),
        }

    def _read_authorized_keys(self) -> list:
        keys = []
        for line in self._authorized_raw_lines():
            entry = self._parse_authorized_line(line)
            if entry:
                keys.append(entry)
        return keys

    @staticmethod
    def _pubkey_blob_valid(key_type: str, blob: str) -> bool:
        """Blob must decode and embed the declared algorithm name."""
        try:
            raw = base64.b64decode(blob, validate=True)
        except (ValueError, TypeError):
            return False
        if len(raw) < 4:
            return False
        length = int.from_bytes(raw[:4], "big")
        return raw[4:4 + length] == key_type.encode() and len(raw) > 4 + length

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
                if entry.stem == "hostkey":
                    continue  # server identity, not a user key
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
        pid = self._ssh_pid()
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
        if not _NAME_RE.fullmatch(name) or name in {
            "hostkey", "authorized_keys", "known_hosts", "server", "server.json",
            "sshd_config", "sshd.log", "server.log", "server.pid",
        } or name.endswith(".pub"):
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
            if not (self.ssh_dir / identity).is_file():
                return {"ok": False, "available": True,
                        "reason": "ssh-identity-not-found",
                        "detail": f"chave {identity} não existe em {self.ssh_dir}"}
            args += ["-i", str(self.ssh_dir / identity), "-o", "IdentitiesOnly=yes"]
        self.ssh_dir.mkdir(parents=True, exist_ok=True)
        os.chmod(self.ssh_dir, 0o700)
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
        # Not just any process with that number: after a restart it may be another.
        if self._ssh_pid() is not None:
            return {"ok": False, "reason": "ssh-server-already-running",
                    "binary": server_name, "passwordAuth": "off"}
        port = payload.get("port", SSH_PORT)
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
            listen = f"[{bind}]:{port}" if ":" in bind else f"{bind}:{port}"
            args = [server_path, "-F", "-s", "-r", str(hostkey),
                    "-p", listen, "-P", str(self._ssh_pidfile)]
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
            # -D keeps sshd in the foreground like dropbear -F;
            # without it sshd daemonizes, the parent exits 0 and the
            # start was misreported as ssh-server-start-failed.
            args = [server_path, "-D", "-f", str(config), "-E",
                    str(self.ssh_dir / "sshd.log")]
        log = open(self.ssh_dir / "server.log", "ab")
        try:
            proc = subprocess.Popen(
                args, stdout=log, stderr=log,
                # HOME must be the owner home even when the host
                # process inherited another: dropbear finds
                # authorized_keys under $HOME/.ssh.
                env=self._env({"HOME": str(self.home_dir)}),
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
        self._atomic_write(self._ssh_wanted, json.dumps({"port": port, "bind": bind}).encode(), 0o600)
        authorized = len(self._read_authorized_keys())
        result = {"binary": server_name, "running": True, "pid": proc.pid,
                  "bind": bind, "port": port, "passwordAuth": "off",
                  "authorizedKeys": authorized}
        if not authorized:
            result["warning"] = "ssh-no-authorized-keys"
            result["detail"] = ("servidor no ar, mas nenhuma chave "
                                "autorizada: ninguém consegue entrar")
        return result

    def ssh_server_stop(self, payload):
        self._ssh_wanted.unlink(missing_ok=True)
        pid = self._ssh_pid()
        if pid is None:
            return {"ok": False, "reason": "ssh-server-not-running",
                    "passwordAuth": "off"}
        if not self._stop_pid(pid, payload.get("force") is True):
            return {"ok": False, "reason": "ssh-server-stop-timeout",
                    "stopped": False, "pid": pid, "passwordAuth": "off",
                    "detail": "servidor não saiu após SIGTERM; use force"}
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

    def _write_authorized_lines(self, lines):
        self.ssh_dir.mkdir(parents=True, exist_ok=True)
        os.chmod(self.ssh_dir, 0o700)
        self._atomic_write(
            self._authorized_keys_path(),
            ("\n".join(lines) + ("\n" if lines else "")).encode(), 0o600,
        )

    def ssh_authorized_add(self, payload):
        line = self._str(payload, "publicKey", max_len=8192)
        match = _PUBKEY_RE.match(line)
        if not match or not self._pubkey_blob_valid(match.group(1), match.group(2)):
            _fail("ssh-public-key-invalid")
        keys = self._read_authorized_keys()
        if any(k["blob"] == match.group(2) for k in keys):
            return {"added": False, "reason": "ssh-key-already-authorized",
                    "fingerprint": self._fingerprint(match.group(2))}
        # Append only: existing lines (options, comments) stay verbatim.
        lines = self._authorized_raw_lines()
        lines.append(line.strip())
        self._write_authorized_lines(lines)
        return {"added": True,
                "fingerprint": self._fingerprint(match.group(2)),
                "count": len(keys) + 1}

    def ssh_authorized_list(self, payload):
        return {"authorizedKeys": [
            {k: v for k, v in key.items() if k != "blob"}
            for key in self._read_authorized_keys()
        ]}

    def ssh_authorized_remove(self, payload):
        fingerprint = self._str(payload, "fingerprint", max_len=256)
        keys = self._read_authorized_keys()
        if not any(k["fingerprint"] == fingerprint for k in keys):
            return {"ok": False, "reason": "ssh-key-not-found",
                    "fingerprint": fingerprint}
        # Drop only the matching key lines; options/comments of the
        # remaining keys stay byte-identical.
        lines = [
            raw for raw in self._authorized_raw_lines()
            if (entry := self._parse_authorized_line(raw)) is None
            or entry["fingerprint"] != fingerprint
        ]
        self._write_authorized_lines(lines)
        return {"removed": True, "fingerprint": fingerprint,
                "count": len(keys) - 1}

    # -- sync (local dirs, sha256 manifest, conflict-aware) -----------

    def _sync_excludes(self, payload) -> list:
        excludes = payload.get("exclude", [".git"])
        # Literal names/paths only: rsync would read * ? [ as globs while
        # the python engine compares literally, so the plan would lie
        # about what one of the engines copies.
        if not isinstance(excludes, list) or not all(
            isinstance(e, str) and e.strip() and ".." not in Path(e).parts
            and not any(ch in e for ch in "*?[\\")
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
        dirs = []
        if not root.is_dir():
            return {"files": manifest, "skipped": skipped, "dirs": dirs}
        for dirpath, dirnames, filenames in os.walk(root):
            dirnames[:] = [
                d for d in dirnames
                if not self._excluded(
                    str((Path(dirpath) / d).relative_to(root)), excludes
                ) and not (Path(dirpath) / d).is_symlink()
            ]
            for d in dirnames:
                dirs.append(str((Path(dirpath) / d).relative_to(root)))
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
        return {"files": manifest, "skipped": skipped, "dirs": sorted(dirs)}

    @staticmethod
    def _sync_blocked(dest: Path, src: dict) -> list:
        """Destination entries that make a copy unsafe or impossible.

        A symlinked directory inside the destination would redirect the
        write outside it; a directory where the source has a file (or a
        file where the source needs a directory) crashed the python
        engine with a raw OSError. Both engines refuse by name instead
        of deleting a tree the owner did not ask to delete.
        """
        blocked = []
        if not dest.is_dir():
            return blocked
        wanted = set(src["files"]) | set(src["dirs"])
        for rel in sorted(wanted):
            parts = rel.split("/")
            reason = None
            for depth in range(1, len(parts)):
                ancestor = dest.joinpath(*parts[:depth])
                if ancestor.is_symlink():
                    reason = "destination-symlink"
                    break
                if ancestor.exists() and not ancestor.is_dir():
                    reason = "destination-not-a-directory"
                    break
            if reason is None:
                target = dest / rel
                if rel in src["files"]:
                    if target.is_dir() and not target.is_symlink():
                        reason = "destination-is-directory"
                elif target.is_symlink():
                    reason = "destination-symlink"
                elif target.exists() and not target.is_dir():
                    reason = "destination-not-a-directory"
            if reason:
                blocked.append({"path": rel, "reason": reason})
        return blocked

    def _sync_plan(self, payload):
        source = self._resolve(payload.get("source"), what="source")
        dest = self._resolve(payload.get("destination"), what="destination")
        if source == dest:
            _fail("sync-same-directory")
        # Nested either way is destructive, not a sync: destination
        # inside source copies into itself (copy/copy/...), and source
        # inside destination with delete=True deletes the source tree
        # as "extra" files.
        if dest.is_relative_to(source) or source.is_relative_to(dest):
            _fail("sync-nested-directory")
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
        extra_dirs = sorted(set(dst["dirs"]) - set(src["dirs"]))
        plan = {
            "source": str(source), "destination": str(dest),
            "exclude": excludes, "copy": copy, "update": update,
            "same": same, "extra": extra, "extraDirectories": extra_dirs,
            "conflicts": conflicts,
            "blocked": self._sync_blocked(dest, src),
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
        if plan["blocked"]:
            return {"ok": False, "reason": "sync-blocked",
                    "applied": False, **plan}
        delete = payload.get("delete") is True
        dest.mkdir(parents=True, exist_ok=True)
        engine = "python"
        deleted_dirs = []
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
            # Mirror empty directories too (never through a symlink).
            for dirpath, dirnames, _ in os.walk(source):
                dirnames[:] = [
                    d for d in dirnames
                    if not self._excluded(
                        str((Path(dirpath) / d).relative_to(source)), excludes
                    ) and not (Path(dirpath) / d).is_symlink()
                ]
                rel_dir = Path(dirpath).relative_to(source)
                if str(rel_dir) != ".":
                    (dest / rel_dir).mkdir(parents=True, exist_ok=True)
            if delete:
                for rel in plan["extra"]:
                    (dest / rel).unlink(missing_ok=True)
                # Same as rsync --delete: extraneous directories go too,
                # deepest first; one still holding excluded content
                # stays, it is not ours to force.
                for rel in sorted(plan["extraDirectories"],
                                  key=lambda p: -p.count("/")):
                    try:
                        (dest / rel).rmdir()
                        deleted_dirs.append(rel)
                    except OSError:
                        pass
        after = self._manifest(dest, excludes)
        verified = all(
            after["files"].get(rel, {}).get("sha256") == meta["sha256"]
            for rel, meta in src["files"].items()
        )
        if delete:
            deleted_dirs = [
                rel for rel in plan["extraDirectories"]
                if not (dest / rel).exists()
            ]
        result = {
            "dryRun": False, "applied": True, "engine": engine,
            "deleted": plan["extra"] if delete else [],
            "deletedDirectories": deleted_dirs,
            "verified": verified, **plan,
        }
        if not verified:
            # Applied but not proven is not success.
            result["ok"] = False
            result["reason"] = "sync-verify-failed"
        return result

    # -- packages (user-space, persistent home) ----------------------
    # The rootfs is read-only EROFS and has no system package manager,
    # so dev packages install into the owner's persistent home
    # (~/.local) via pip/npm when those runtimes exist. Nothing here
    # touches the system image; removing a package is the inverse.

    def _package_env(self):
        base = self.home_dir / ".local"
        return {"PYTHONUSERBASE": str(base),
                "npm_config_prefix": str(base),
                "PIP_DISABLE_PIP_VERSION_CHECK": "1",
                "PIP_NO_INPUT": "1"}

    def _package_managers(self):
        managers = []
        if self._which("python3"):
            probe = self._run(["python3", "-m", "pip", "--version"],
                              timeout=20, env_extra=self._package_env())
            managers.append({"id": "pip", "available": bool(probe.get("ok")),
                             "detail": (probe.get("stdout") or probe.get("detail") or "").strip()[:200]})
        else:
            managers.append({"id": "pip", "available": False,
                             "detail": "python3 não encontrado no PATH"})
        npm = self._which("npm")
        managers.append({"id": "npm", "available": bool(npm),
                         "detail": npm or "npm não encontrado no PATH"})
        return managers

    def _package_manager(self, payload):
        manager = self._str(payload, "manager", required=False) or "pip"
        if manager not in ("pip", "npm"):
            _fail("packages-manager-invalid")
        return manager

    def _package_name(self, payload):
        name = self._str(payload, "name")
        if not _PACKAGE_RE.match(name):
            _fail("packages-name-invalid")
        return name

    def packages_status(self, payload):
        return {"ok": True, "managers": self._package_managers(),
                "installRoot": str(self.home_dir / ".local")}

    def packages_list(self, payload):
        manager = self._package_manager(payload)
        if manager == "pip":
            result = self._run(
                ["python3", "-m", "pip", "list", "--user",
                 "--format=json", "--disable-pip-version-check"],
                timeout=60, env_extra=self._package_env())
            packages = []
            if result.get("ok"):
                try:
                    for item in json.loads(result["stdout"] or "[]"):
                        packages.append({"name": item.get("name"),
                                         "version": item.get("version")})
                except (ValueError, AttributeError):
                    result = {**result, "ok": False,
                              "reason": "packages-list-unparsable"}
            return {**result, "manager": manager, "packages": packages}
        result = self._run(["npm", "list", "-g", "--depth=0", "--json"],
                           timeout=60, env_extra=self._package_env())
        packages = []
        try:
            deps = json.loads(result.get("stdout") or "{}").get("dependencies") or {}
            packages = [{"name": k, "version": (v or {}).get("version")}
                        for k, v in sorted(deps.items())]
            if packages or result.get("exitCode") in (0, 1):
                result = {**result, "ok": True}
                result.pop("reason", None)
        except ValueError:
            pass
        return {**result, "manager": manager, "packages": packages}

    def packages_install(self, payload):
        manager = self._package_manager(payload)
        name = self._package_name(payload)
        self.home_dir.mkdir(parents=True, exist_ok=True)
        if manager == "pip":
            argv = ["python3", "-m", "pip", "install", "--user",
                    "--no-input", "--disable-pip-version-check", name]
        else:
            argv = ["npm", "install", "-g", "--no-fund", "--no-audit", name]
        result = self._run(argv, timeout=self._timeout(payload, 300),
                           env_extra=self._package_env())
        return {**result, "manager": manager, "name": name}

    def packages_remove(self, payload):
        manager = self._package_manager(payload)
        name = self._package_name(payload).split("==")[0].split("[")[0]
        if manager == "pip":
            argv = ["python3", "-m", "pip", "uninstall", "--user",
                    "-y", "--disable-pip-version-check", name]
        else:
            argv = ["npm", "uninstall", "-g", name]
        result = self._run(argv, timeout=self._timeout(payload, 120),
                           env_extra=self._package_env())
        return {**result, "manager": manager, "name": name}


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
        "containers.start": containers_start,
        "containers.restart": containers_restart,
        "containers.logs": containers_logs,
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
        "packages.status": packages_status,
        "packages.list": packages_list,
        "packages.install": packages_install,
        "packages.remove": packages_remove,
    }


def dispatch_owner_devtools(action, payload, *, checkout_roots, state_roots,
                            local_install_root=DEFAULT_LOCAL_INSTALL_ROOT):
    """Endpoint helper: one action against the host's owner roots."""
    tools = OwnerDevtools(
        checkout_roots=checkout_roots, state_roots=state_roots,
        local_install_root=local_install_root,
    )
    return tools.dispatch(action, payload)


def resume_owner_ssh_server(*, checkout_roots, state_roots,
                            local_install_root=DEFAULT_LOCAL_INSTALL_ROOT):
    """Called once by the host as it starts; off unless the owner left it on."""
    result = OwnerDevtools(
        checkout_roots=checkout_roots, state_roots=state_roots,
        local_install_root=local_install_root,
    ).ssh_server_resume()
    if result is not None and not result.get("running"):
        print(f"ordax-native-host: ssh: {result.get('reason')}", flush=True)
    return result
