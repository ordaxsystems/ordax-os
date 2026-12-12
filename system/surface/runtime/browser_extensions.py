#!/usr/bin/env python3
"""Owner-local browser extensions: install folder/zip, no store, no signing.

Honest engine reality: the current host is WebKitGTK 4.1.  It has **no**
WebExtensions API -- no ``chrome.*``/``browser.*``, no background pages or
service workers, no popup/options UI, no ``webRequest``.  Pretending a
Chrome/Firefox extension "loaded" would be a lie, so every record carries
``verified: False`` (local, unsigned, owner-chosen) plus an explicit
``loadStatus``:

* ``content-scripts-active`` -- enabled and at least one ``content_scripts``
  js/css entry could be converted to a WebKit user script/style with a URL
  allowlist; those really are injected into external tabs (isolated world
  for JS, like a content script).
* ``registered-not-loaded`` -- enabled, but nothing injectable (e.g. only a
  background page / popup): installed and listed, honestly not running,
  with ``loadError: "webkitgtk-no-webextension-api"``.
* ``disabled`` -- registered, injection off.

Install sources are local only: an unpacked folder or a ``.zip`` the owner
points at.  No store, no signature check, no account -- and also no silent
trust upgrade: ``verified`` stays ``False`` forever for local installs.

Safety essentials kept: zip-slip / absolute / symlink entries rejected,
entry-count and uncompressed-size caps against zip bombs, referenced
content-script files must exist inside the extension, removal only ever
deletes inside the registry root, and match patterns that cannot be
expressed as a WebKit allowlist glob are reported, not approximated wider.

Engine-independent: no GTK/WebKit imports.  The host turns
:meth:`BrowserExtensionRegistry.injection_specs` into WebKit objects.
"""

from __future__ import annotations

import hashlib
import json
import os
import re
import shutil
import stat
import tempfile
import zipfile
from datetime import datetime, timezone
from pathlib import PurePosixPath

__all__ = [
    "SCHEMA",
    "ExtensionError",
    "BrowserExtensionRegistry",
    "match_pattern_to_globs",
]

SCHEMA = "ordax.browser-extensions/1"
MAX_ENTRIES = 10000
MAX_TOTAL_BYTES = 256 * 1024 * 1024
MAX_FILE_BYTES = 64 * 1024 * 1024
MAX_SCRIPT_BYTES = 4 * 1024 * 1024
MAX_MANIFEST_BYTES = 1024 * 1024
MAX_EXTENSIONS = 500
_ID_RE = re.compile(r"^ext-[a-z0-9][a-z0-9-]{0,62}-[0-9a-f]{12}$")
_RUN_AT = {"document_start": "start", "document_end": "end", "document_idle": "end"}


class ExtensionError(ValueError):
    """Bounded failure; ``code`` is a fixed token."""

    def __init__(self, code: str) -> None:
        super().__init__(code)
        self.code = code


def _now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def match_pattern_to_globs(pattern: object) -> list[str] | None:
    """Chrome match pattern -> WebKit allowlist globs, or None if unsafe.

    ``*://*.example.com/*`` becomes http+https globs.  Patterns we cannot
    express without widening (``file:``, ``ftp:``, ``*://*`` with a partial
    host, missing path) return ``None`` so the caller reports them instead
    of injecting somewhere the extension never asked for.
    """
    if not isinstance(pattern, str) or not pattern or len(pattern) > 2048:
        return None
    if pattern == "<all_urls>":
        return ["http://*/*", "https://*/*"]
    match = re.fullmatch(r"(\*|https?|file|ftp)://([^/]*)(/.*)", pattern)
    if match is None:
        return None
    scheme, host, path = match.groups()
    if scheme in {"file", "ftp"} or not host:
        return None
    if host != "*" and not re.fullmatch(r"(\*\.)?[A-Za-z0-9.-]+(:[0-9]{1,5})?", host):
        return None
    if ":" in host:
        host_name, _, port_text = host.rpartition(":")
        if not 1 <= int(port_text) <= 65535:
            return None
    else:
        host_name = host
    # Empty labels (``a..b``, trailing dot) can never match a real host;
    # reporting the pattern beats registering a glob that silently
    # matches nothing while the record claims the script is active.
    bare = host_name[2:] if host_name.startswith("*.") else host_name
    if bare != "*" and (not bare or ".." in bare or bare.startswith(".")
                        or bare.endswith(".")):
        return None
    if "*" in path and not path.endswith("/*") and path != "/*":
        # WebKit globs treat * anywhere; a mid-path * is still a glob the
        # owner/extension wrote, keep it -- it cannot widen past the host.
        pass
    schemes = ["http", "https"] if scheme == "*" else [scheme]
    return [f"{item}://{host}{path}" for item in schemes]


def _slug(name: str) -> str:
    slug = re.sub(r"[^a-z0-9]+", "-", name.lower()).strip("-")[:48].strip("-")
    return slug or "extension"


def _extension_id(name: str) -> str:
    digest = hashlib.sha256(name.strip().lower().encode("utf-8")).hexdigest()[:12]
    return f"ext-{_slug(name)}-{digest}"


def _safe_relative(value: str) -> PurePosixPath | None:
    if not value or "\\" in value or "\x00" in value:
        return None
    path = PurePosixPath(value)
    if path.is_absolute() or any(part in {"", ".", ".."} for part in path.parts):
        return None
    return path


def _resolve_message_name(root: str, manifest: dict) -> str:
    name = manifest.get("name")
    if not isinstance(name, str) or not name.strip():
        raise ExtensionError("manifest-name-missing")
    message = re.fullmatch(r"__MSG_([A-Za-z0-9_@]+)__", name.strip())
    if message is None:
        return name.strip()[:200]
    for locale in (manifest.get("default_locale"), "en", "en_US", "pt_BR"):
        if not isinstance(locale, str) or not re.fullmatch(r"[A-Za-z_]{2,10}", locale):
            continue
        candidate = os.path.join(root, "_locales", locale, "messages.json")
        try:
            with open(candidate, encoding="utf-8") as handle:
                messages = json.load(handle)
            entry = messages.get(message.group(1))
            text = entry.get("message") if isinstance(entry, dict) else None
            if isinstance(text, str) and text.strip():
                return text.strip()[:200]
        except (OSError, UnicodeError, json.JSONDecodeError):
            continue
    return name.strip()[:200]


def _string_list(value: object, limit: int = 200) -> list[str]:
    if not isinstance(value, list):
        return []
    return [item[:500] for item in value if isinstance(item, str)][:limit]


def _exclude_glob_to_globs(pattern: str) -> list[str] | None:
    """Chrome ``exclude_globs`` entry -> WebKit blocklist globs, or None.

    Only http/https (or ``*://``) globs can overlap the http/https
    allowlist this registry ever emits; anything else is reported by the
    caller instead of being dropped, because a dropped exclusion would
    inject the script on pages the extension explicitly excluded.
    """
    if pattern == "*":
        return ["http://*/*", "https://*/*"]
    if pattern.startswith("*://"):
        rest = pattern[4:]
        return [f"http://{rest}", f"https://{rest}"]
    if pattern.startswith(("http://", "https://")):
        return [pattern]
    return None


def _entry_scope(entry: dict) -> tuple[list[str], list[str], list[str]]:
    """(allowlist, blocklist, warnings) for one content_scripts entry.

    Single interpretation shared by install-time accounting and by
    injection, so the recorded load status can never claim a scope the
    injector does not actually apply.  An empty allowlist means "do not
    inject this entry": either no match pattern converted, or an
    exclusion/include restriction exists that a WebKit allowlist +
    blocklist pair cannot express without widening past the manifest.
    """
    warnings: list[str] = []
    allowlist: list[str] = []
    for pattern in _string_list(entry.get("matches")):
        converted = match_pattern_to_globs(pattern)
        if converted is None:
            warnings.append("unsupported-match-pattern")
        else:
            allowlist.extend(converted)
    blocklist: list[str] = []
    for pattern in _string_list(entry.get("exclude_matches")):
        converted = match_pattern_to_globs(pattern)
        if converted is None:
            # file:/ftp: exclusions cannot overlap an http/https
            # allowlist; any other unconvertible exclusion might, and
            # dropping it would widen injection past the manifest.
            if not pattern.startswith(("file:", "ftp:")):
                warnings.append("unsupported-exclude-pattern")
                return [], [], warnings
        else:
            blocklist.extend(converted)
    for pattern in _string_list(entry.get("exclude_globs")):
        converted = _exclude_glob_to_globs(pattern)
        if converted is None:
            warnings.append("unsupported-exclude-pattern")
            return [], [], warnings
        blocklist.extend(converted)
    include_globs = _string_list(entry.get("include_globs"))
    if include_globs and include_globs != ["*"]:
        # matches AND include_globs is an intersection a glob allowlist
        # cannot express; injecting on matches alone would widen scope.
        warnings.append("unsupported-include-globs")
        return [], [], warnings
    return allowlist, blocklist, warnings


def _loadable_script(path: str) -> bool:
    """True when injection_specs would really load this file."""
    try:
        info = os.lstat(path)
        if not stat.S_ISREG(info.st_mode) or info.st_size > MAX_SCRIPT_BYTES:
            return False
        with open(path, encoding="utf-8") as handle:
            handle.read()
    except (OSError, UnicodeError):
        return False
    return True


class BrowserExtensionRegistry:
    """Local registry under ``<profile>/extensions`` (0700, records 0600)."""

    def __init__(self, root: str) -> None:
        self.root = os.path.abspath(root)
        self.registry_path = os.path.join(self.root, "registry.json")

    # -- persistence -----------------------------------------------------
    def _ensure_root(self) -> None:
        try:
            info = os.lstat(self.root)
        except FileNotFoundError:
            os.makedirs(self.root, mode=0o700)
            return
        if stat.S_ISLNK(info.st_mode) or not stat.S_ISDIR(info.st_mode):
            raise ExtensionError("extensions-storage-unsafe")

    def _load(self) -> list[dict]:
        try:
            with open(self.registry_path, encoding="utf-8") as handle:
                payload = json.load(handle)
        except FileNotFoundError:
            return []
        except (OSError, UnicodeError, json.JSONDecodeError):
            raise ExtensionError("extensions-registry-corrupt") from None
        records = payload.get("extensions") if isinstance(payload, dict) else None
        if payload.get("schema") != SCHEMA or not isinstance(records, list):
            raise ExtensionError("extensions-registry-corrupt")
        return [record for record in records if self._valid_record(record)]

    @staticmethod
    def _valid_record(record: object) -> bool:
        return (
            isinstance(record, dict)
            and isinstance(record.get("id"), str)
            and _ID_RE.fullmatch(record["id"]) is not None
            and isinstance(record.get("name"), str)
            and isinstance(record.get("enabled"), bool)
        )

    def _store(self, records: list[dict]) -> None:
        self._ensure_root()
        data = (
            json.dumps(
                {"schema": SCHEMA, "extensions": records},
                ensure_ascii=False, separators=(",", ":"), sort_keys=True,
            )
            + "\n"
        ).encode("utf-8")
        descriptor, temporary = tempfile.mkstemp(prefix=".registry-", dir=self.root)
        try:
            os.fchmod(descriptor, 0o600)
            with os.fdopen(descriptor, "wb", closefd=False) as handle:
                handle.write(data)
                handle.flush()
                os.fsync(handle.fileno())
            os.close(descriptor)
            descriptor = -1
            os.replace(temporary, self.registry_path)
        finally:
            if descriptor >= 0:
                os.close(descriptor)
            try:
                os.unlink(temporary)
            except FileNotFoundError:
                pass

    def _extension_dir(self, extension_id: str) -> str:
        if _ID_RE.fullmatch(extension_id) is None:
            raise ExtensionError("invalid-extension-id")
        return os.path.join(self.root, extension_id)

    # -- manifest ---------------------------------------------------------
    def _read_manifest(self, staged_root: str) -> tuple[dict, dict]:
        manifest_path = os.path.join(staged_root, "manifest.json")
        try:
            info = os.lstat(manifest_path)
        except OSError:
            raise ExtensionError("manifest-missing") from None
        if not stat.S_ISREG(info.st_mode) or info.st_size > MAX_MANIFEST_BYTES:
            raise ExtensionError("manifest-invalid")
        try:
            with open(manifest_path, encoding="utf-8") as handle:
                manifest = json.load(handle)
        except (OSError, UnicodeError, json.JSONDecodeError):
            raise ExtensionError("manifest-invalid") from None
        if not isinstance(manifest, dict):
            raise ExtensionError("manifest-invalid")
        if manifest.get("manifest_version") not in {2, 3}:
            raise ExtensionError("manifest-version-unsupported")
        name = _resolve_message_name(staged_root, manifest)
        version = manifest.get("version")
        description = manifest.get("description")
        content_scripts = manifest.get("content_scripts")
        warnings: list[str] = []
        injectable = 0
        if isinstance(content_scripts, list):
            for entry in content_scripts:
                if not isinstance(entry, dict):
                    continue
                globs, _blocklist, entry_warnings = _entry_scope(entry)
                for warning in entry_warnings:
                    if warning not in warnings:
                        warnings.append(warning)
                files = _string_list(entry.get("js")) + _string_list(entry.get("css"))
                for relative in files:
                    safe = _safe_relative(relative)
                    if safe is None or not os.path.isfile(
                        os.path.join(staged_root, *safe.parts)
                    ):
                        raise ExtensionError("content-script-missing")
                    if not globs:
                        continue
                    # Count only what injection would really load: an
                    # oversized or non-UTF-8 script used to be counted
                    # here, then skipped by injection_specs, while the
                    # record still claimed content-scripts-active.
                    if _loadable_script(os.path.join(staged_root, *safe.parts)):
                        injectable += 1
                    elif "content-script-unloadable" not in warnings:
                        warnings.append("content-script-unloadable")
        has_background = bool(
            manifest.get("background")
            or (isinstance(manifest.get("background"), dict))
        )
        summary = {
            "name": name,
            "version": version[:100] if isinstance(version, str) else "",
            "description": description[:1000] if isinstance(description, str) else "",
            "manifestVersion": manifest["manifest_version"],
            "permissions": _string_list(manifest.get("permissions")),
            "hostPermissions": _string_list(manifest.get("host_permissions")),
            "capabilities": {
                "contentScripts": injectable > 0,
                "background": False,
                "chromeApis": False,
                "popup": False,
            },
            "declaresBackground": has_background,
            "injectableFiles": injectable,
            "warnings": warnings,
        }
        return manifest, summary

    @staticmethod
    def _public(record: dict) -> dict:
        result = dict(record)
        if not record["enabled"]:
            result["loadStatus"] = "disabled"
            result["loadError"] = None
        elif record.get("injectableFiles", 0) > 0:
            result["loadStatus"] = "content-scripts-active"
            result["loadError"] = None
        else:
            result["loadStatus"] = "registered-not-loaded"
            result["loadError"] = "webkitgtk-no-webextension-api"
        result["verified"] = False
        return result

    # -- install ----------------------------------------------------------
    def install(self, source_path: object) -> dict:
        """Install/replace from a local folder or .zip; returns the record."""
        if not isinstance(source_path, str) or not os.path.isabs(source_path):
            raise ExtensionError("install-path-must-be-absolute")
        try:
            info = os.lstat(source_path)
        except OSError:
            raise ExtensionError("install-source-missing") from None
        if stat.S_ISLNK(info.st_mode):
            raise ExtensionError("install-source-unsafe")
        self._ensure_root()
        staging = tempfile.mkdtemp(prefix=".install-", dir=self.root)
        try:
            if stat.S_ISDIR(info.st_mode):
                source_kind = "local-folder"
                self._copy_folder(source_path, staging)
            elif stat.S_ISREG(info.st_mode):
                source_kind = "local-zip"
                self._extract_zip(source_path, staging)
            else:
                raise ExtensionError("install-source-unsafe")
            staged_root = self._manifest_root(staging)
            _manifest, summary = self._read_manifest(staged_root)
            extension_id = _extension_id(summary["name"])
            records = self._load()
            existing = next((r for r in records if r["id"] == extension_id), None)
            if existing is None and len(records) >= MAX_EXTENSIONS:
                raise ExtensionError("extensions-full")
            destination = self._extension_dir(extension_id)
            # Replace payload only after the new one fully validated.
            if os.path.lexists(destination):
                shutil.rmtree(destination)
            if staged_root == staging:
                os.rename(staging, destination)
                staging = ""
            else:
                os.rename(staged_root, destination)
            now = _now()
            record = {
                "id": extension_id,
                **summary,
                "enabled": existing["enabled"] if existing else True,
                "verified": False,
                "source": source_kind,
                "installedAt": existing["installedAt"] if existing else now,
                "updatedAt": now,
            }
            records = [r for r in records if r["id"] != extension_id] + [record]
            self._store(records)
            return self._public(record)
        finally:
            if staging and os.path.lexists(staging):
                shutil.rmtree(staging, ignore_errors=True)

    @staticmethod
    def _manifest_root(staging: str) -> str:
        if os.path.isfile(os.path.join(staging, "manifest.json")):
            return staging
        children = [
            os.path.join(staging, name)
            for name in os.listdir(staging)
            if not name.startswith(".")
        ]
        if len(children) == 1 and os.path.isdir(children[0]) and os.path.isfile(
            os.path.join(children[0], "manifest.json")
        ):
            return children[0]
        raise ExtensionError("manifest-missing")

    def _copy_folder(self, source: str, staging: str) -> None:
        total = 0
        count = 0
        for current, dirs, files in os.walk(source):
            dirs[:] = [d for d in dirs if not os.path.islink(os.path.join(current, d))]
            for name in files:
                count += 1
                if count > MAX_ENTRIES:
                    raise ExtensionError("extension-too-large")
                origin = os.path.join(current, name)
                info = os.lstat(origin)
                if not stat.S_ISREG(info.st_mode):
                    raise ExtensionError("install-source-unsafe")
                total += info.st_size
                if info.st_size > MAX_FILE_BYTES or total > MAX_TOTAL_BYTES:
                    raise ExtensionError("extension-too-large")
                relative = os.path.relpath(origin, source)
                target = os.path.join(staging, relative)
                os.makedirs(os.path.dirname(target), exist_ok=True)
                shutil.copyfile(origin, target)

    def _extract_zip(self, source: str, staging: str) -> None:
        try:
            archive = zipfile.ZipFile(source)
        except (OSError, zipfile.BadZipFile):
            raise ExtensionError("install-zip-invalid") from None
        with archive:
            infos = archive.infolist()
            if len(infos) > MAX_ENTRIES:
                raise ExtensionError("extension-too-large")
            total = 0
            for info in infos:
                if info.is_dir():
                    continue
                # Unix symlink entries carry the file type in external_attr.
                mode = info.external_attr >> 16
                if mode and stat.S_ISLNK(mode):
                    raise ExtensionError("install-zip-unsafe")
                safe = _safe_relative(info.filename.rstrip("/"))
                if safe is None:
                    raise ExtensionError("install-zip-unsafe")
                total += info.file_size
                if info.file_size > MAX_FILE_BYTES or total > MAX_TOTAL_BYTES:
                    raise ExtensionError("extension-too-large")
                target = os.path.join(staging, *safe.parts)
                os.makedirs(os.path.dirname(target), exist_ok=True)
                written = 0
                with archive.open(info) as reader, open(target, "wb") as writer:
                    while True:
                        chunk = reader.read(65536)
                        if not chunk:
                            break
                        written += len(chunk)
                        if written > info.file_size or written > MAX_FILE_BYTES:
                            raise ExtensionError("extension-too-large")
                        writer.write(chunk)

    # -- list / enable / remove ------------------------------------------
    def list_extensions(self) -> list[dict]:
        return [self._public(record) for record in self._load()]

    def set_enabled(self, extension_id: object, enabled: object) -> dict:
        if not isinstance(extension_id, str) or _ID_RE.fullmatch(extension_id) is None:
            raise ExtensionError("invalid-extension-id")
        if not isinstance(enabled, bool):
            raise ExtensionError("invalid-enabled")
        records = self._load()
        for record in records:
            if record["id"] == extension_id:
                record["enabled"] = enabled
                record["updatedAt"] = _now()
                self._store(records)
                return self._public(record)
        raise ExtensionError("extension-not-found")

    def remove(self, extension_id: object) -> dict:
        if not isinstance(extension_id, str) or _ID_RE.fullmatch(extension_id) is None:
            raise ExtensionError("invalid-extension-id")
        records = self._load()
        kept = [r for r in records if r["id"] != extension_id]
        if len(kept) == len(records):
            raise ExtensionError("extension-not-found")
        destination = self._extension_dir(extension_id)
        # _extension_dir already pinned the id shape; never follow a link.
        if os.path.islink(destination):
            os.unlink(destination)
        elif os.path.isdir(destination):
            shutil.rmtree(destination)
        self._store(kept)
        return {"id": extension_id, "removed": True}

    # -- injection ---------------------------------------------------------
    def injection_specs(self) -> list[dict]:
        """Enabled content scripts/styles the host can really inject."""
        specs: list[dict] = []
        for record in self._load():
            if not record["enabled"]:
                continue
            root = self._extension_dir(record["id"])
            try:
                manifest, _summary = self._read_manifest(root)
            except ExtensionError:
                continue  # payload vanished/corrupt: skip, list still honest
            entries = manifest.get("content_scripts")
            if not isinstance(entries, list):
                continue
            for entry in entries:
                if not isinstance(entry, dict):
                    continue
                globs, blocklist, _warnings = _entry_scope(entry)
                if not globs:
                    continue
                run_at = _RUN_AT.get(entry.get("run_at"), "end")
                for kind in ("js", "css"):
                    for relative in _string_list(entry.get(kind)):
                        safe = _safe_relative(relative)
                        if safe is None:
                            continue
                        path = os.path.join(root, *safe.parts)
                        try:
                            info = os.lstat(path)
                            if not stat.S_ISREG(info.st_mode) or info.st_size > MAX_SCRIPT_BYTES:
                                continue
                            with open(path, encoding="utf-8") as handle:
                                source = handle.read()
                        except (OSError, UnicodeError):
                            continue
                        specs.append({
                            "extensionId": record["id"],
                            "kind": kind,
                            "source": source,
                            "allowlist": globs,
                            "blocklist": blocklist,
                            "runAt": run_at,
                        })
        return specs
