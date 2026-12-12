#!/usr/bin/env python3
"""Owner system proxy: one validated config for host, browser and pull.

Root cause this closes: the system had custom DNS and WireGuard but no
proxy at all. On a school/company network that only lets traffic out
through an HTTP proxy, the browser, store, git pull and updates all
failed with no owner-facing way to fix it -- DNS settings cannot help
when direct egress is blocked.

The config lives at ``<state>/ordax/proxy.json`` (0600 in a 0700 dir;
it may carry a password, which is never returned, logged or echoed --
status only reports ``hasPassword``). ``set_proxy`` also writes
``proxy.env`` next to it with shell-quoted ``http_proxy``/``https_proxy``/
``all_proxy``/``no_proxy`` exports (both cases) so ``ordax-surface``
can source it before launching the host and browser, and
``apply_proxy_env`` mirrors the same values into a live process env
for urllib/git children. Clearing removes both files and unsets the
variables this module owns. Validation is strict and named: scheme
http/https/socks5/socks5h, real host, port 1-65535, no path/query/
fragment, no credentials smuggled in the URL (separate fields), and
``no_proxy`` entries are plain host/domain/IP/CIDR tokens -- never
shell syntax, because the env file is sourced.
"""
from __future__ import annotations

import ipaddress
import json
import os
from pathlib import Path
import re
import shlex
from urllib import parse

__all__ = ["validate_proxy", "proxy_status", "set_proxy", "clear_proxy",
           "proxy_env", "apply_proxy_env", "PROXY_ENV_KEYS"]

SCHEMA = "ordax.owner-proxy/1"
_SCHEMES = {"http", "https", "socks5", "socks5h"}
_HOST_RE = re.compile(r"^(?=.{1,253}$)[A-Za-z0-9]([A-Za-z0-9-]*[A-Za-z0-9])?"
                      r"(\.[A-Za-z0-9]([A-Za-z0-9-]*[A-Za-z0-9])?)*$")
_NOPROXY_RE = re.compile(r"^\.?[A-Za-z0-9]([A-Za-z0-9.-]*[A-Za-z0-9])?(:\d{1,5})?$")
PROXY_ENV_KEYS = ("http_proxy", "https_proxy", "all_proxy", "no_proxy",
                  "HTTP_PROXY", "HTTPS_PROXY", "ALL_PROXY", "NO_PROXY")


def _err(errors, code):
    errors.append({"code": code})


def validate_proxy(config):
    errors = []
    if not isinstance(config, dict):
        return {"ok": False, "errors": [{"code": "proxy-request-invalid"}]}
    scheme = str(config.get("scheme") or "http").lower()
    if scheme not in _SCHEMES:
        _err(errors, "proxy-scheme-invalid")
    host = config.get("host")
    if not isinstance(host, str) or not host.strip():
        _err(errors, "proxy-host-invalid")
        host = ""
    else:
        host = host.strip()
        try:
            ipaddress.ip_address(host.strip("[]"))
        except ValueError:
            if not _HOST_RE.match(host):
                _err(errors, "proxy-host-invalid")
    port = config.get("port")
    if isinstance(port, bool) or not isinstance(port, int) or not 1 <= port <= 65535:
        _err(errors, "proxy-port-invalid")
    username = config.get("username")
    password = config.get("password")
    for value, code in ((username, "proxy-username-invalid"),
                        (password, "proxy-password-invalid")):
        if value is not None and (not isinstance(value, str) or len(value) > 256
                                  or any(ord(c) < 32 for c in value)):
            _err(errors, code)
    if password and not username:
        _err(errors, "proxy-username-invalid")
    no_proxy = config.get("noProxy") or []
    if isinstance(no_proxy, str):
        no_proxy = [t for t in re.split(r"[,\s]+", no_proxy) if t]
    if not isinstance(no_proxy, list) or len(no_proxy) > 64:
        _err(errors, "proxy-no-proxy-invalid")
        no_proxy = []
    clean_no = []
    for entry in no_proxy:
        if not isinstance(entry, str):
            _err(errors, "proxy-no-proxy-invalid")
            continue
        entry = entry.strip().lower()
        ok = bool(_NOPROXY_RE.match(entry))
        if not ok:
            try:
                ipaddress.ip_network(entry, strict=False)
                ok = True
            except ValueError:
                ok = entry == "localhost"
        if not ok:
            _err(errors, "proxy-no-proxy-invalid")
        elif entry not in clean_no:
            clean_no.append(entry)
    if errors:
        return {"ok": False, "errors": errors}
    return {"ok": True, "config": {
        "scheme": scheme, "host": host, "port": port,
        "username": username or None, "password": password or None,
        "noProxy": clean_no}}


def _paths(state_root):
    base = Path(state_root) / "ordax"
    return base / "proxy.json", base / "proxy.env"


def _atomic_write(path: Path, data: bytes, mode: int) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    try:
        os.chmod(path.parent, 0o700)
    except OSError:
        pass
    tmp = path.with_suffix(path.suffix + ".tmp")
    fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, mode)
    try:
        os.write(fd, data)
        os.fsync(fd)
    finally:
        os.close(fd)
    os.chmod(tmp, mode)
    os.replace(tmp, path)


def _read_config(state_root):
    path, _ = _paths(state_root)
    try:
        raw = path.read_bytes()
    except OSError:
        return None, None
    try:
        data = json.loads(raw)
    except ValueError:
        return None, "proxy-config-unreadable"
    if not isinstance(data, dict) or data.get("schema") != SCHEMA:
        return None, "proxy-config-unreadable"
    checked = validate_proxy(data.get("config") or {})
    if not checked["ok"]:
        return None, "proxy-config-unreadable"
    return checked["config"], None


def _proxy_url(config) -> str:
    host = config["host"]
    if ":" in host and not host.startswith("["):
        host = f"[{host}]"
    auth = ""
    if config.get("username"):
        auth = parse.quote(config["username"], safe="")
        if config.get("password"):
            auth += ":" + parse.quote(config["password"], safe="")
        auth += "@"
    return f"{config['scheme']}://{auth}{host}:{config['port']}"


def proxy_env(state_root) -> dict:
    config, _ = _read_config(state_root)
    if not config:
        return {}
    url = _proxy_url(config)
    no = ",".join(config["noProxy"] or ["localhost", "127.0.0.1", "::1"])
    return {"http_proxy": url, "https_proxy": url, "all_proxy": url,
            "no_proxy": no, "HTTP_PROXY": url, "HTTPS_PROXY": url,
            "ALL_PROXY": url, "NO_PROXY": no}


def apply_proxy_env(state_root, environ=None) -> dict:
    env = os.environ if environ is None else environ
    values = proxy_env(state_root)
    for key in PROXY_ENV_KEYS:
        if key in values:
            env[key] = values[key]
        else:
            env.pop(key, None)
    return values


def proxy_status(state_root) -> dict:
    config, error = _read_config(state_root)
    if error:
        return {"ok": False, "configured": False, "errors": [{"code": error}]}
    if not config:
        return {"ok": True, "configured": False, "proxy": None}
    return {"ok": True, "configured": True, "proxy": {
        "scheme": config["scheme"], "host": config["host"],
        "port": config["port"], "username": config["username"],
        "hasPassword": bool(config["password"]),
        "noProxy": config["noProxy"]}}


def set_proxy(state_root, config) -> dict:
    checked = validate_proxy(config)
    if not checked["ok"]:
        return checked
    clean = checked["config"]
    path, env_path = _paths(state_root)
    _atomic_write(path, json.dumps(
        {"schema": SCHEMA, "config": clean}).encode(), 0o600)
    lines = ["# Managed by OrdaX owner proxy. Clear it in Settings to undo."]
    for key, value in proxy_env(state_root).items():
        lines.append(f"export {key}={shlex.quote(value)}")
    _atomic_write(env_path, ("\n".join(lines) + "\n").encode(), 0o600)
    apply_proxy_env(state_root)
    return proxy_status(state_root)


def clear_proxy(state_root) -> dict:
    for path in _paths(state_root):
        try:
            path.unlink()
        except OSError:
            pass
    apply_proxy_env(state_root)
    return {"ok": True, "configured": False, "proxy": None}
