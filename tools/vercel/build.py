#!/usr/bin/env python3
"""Build the Vercel artifact owned by the current canonical OrdaX project.

The public portal and OrdaX Web share one repository and one Vercel policy, but
not one static filesystem. Each project receives exactly one root artifact.
Unknown projects fail closed instead of publishing the wrong product surface.
"""
from __future__ import annotations

import hashlib
import importlib.util
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
from contextlib import contextmanager
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
OUTPUT = ROOT / "out" / "vercel"
PUBLIC_PROJECT_ID = "prj_mA9ew6hOfjdqlBr1cC757iMLPQJC"
WEB_PROJECT_ID = "prj_ftACluUqk6i9DoD9GPIwmgURwckP"
SHA40_RE = re.compile(r"^[0-9a-f]{40}$")
WEB_DEPLOYMENT_MANIFEST = "web-deployment-manifest.json"
WEB_DEPLOYMENT_SCHEMA = "prototype-ordax.web-deployment-bundle/1"
PUBLIC_ORIGIN = "https://ordax.com.br"
WEB_IDENTITY_SOURCE_FILES = (
    "assets/site.css",
    "assets/account.css",
    "assets/site.js",
    "i18n/catalog.js",
    "i18n/runtime.js",
    "config/public-site.json",
)
WEB_IDENTITY_SUPPORT_FILES = (
    *WEB_IDENTITY_SOURCE_FILES,
    "assets/ordax-design-tokens.css",
    "assets/ordax-symbol.png",
    "assets/ordax-font.css",
    "assets/fonts/inter-latin-wght-normal.woff2",
)


class DeploymentBuildError(RuntimeError):
    pass


def run(*args: str) -> None:
    # Python bytecode belongs to interpreter cache; the local module is immutable in CI.
    result = subprocess.run(args, cwd=ROOT, check=False,
                            env={**os.environ, "PYTHONDONTWRITEBYTECODE": "1"})
    if result.returncode:
        raise DeploymentBuildError("command failed: " + " ".join(args))


def clean_output() -> None:
    if OUTPUT.is_symlink() or OUTPUT.parent.is_symlink():
        raise DeploymentBuildError("refusing linked Vercel output directory")
    if OUTPUT.exists():
        shutil.rmtree(OUTPUT)
    OUTPUT.parent.mkdir(parents=True, exist_ok=True)


def build_independent_site_candidate(destination: Path, source_commit: str) -> str:
    """Build the canonical in-repository Site from the same OS Git commit."""
    if not SHA40_RE.fullmatch(source_commit):
        raise DeploymentBuildError("canonical OS source commit required for Site")
    builder = ROOT / "site/scripts/build.py"
    lock = ROOT / "site/contracts/dev-artifact-lock.json"
    if not builder.is_file() or not lock.is_file():
        raise DeploymentBuildError("canonical local Site module missing")
    run(sys.executable, str(builder), "build",
        "--source-commit", source_commit,
        "--dev-lock", str(lock),
        "--public-origin", PUBLIC_ORIGIN,
        "--out", str(destination))
    run(sys.executable, str(builder), "verify", "--out", str(destination))
    return source_commit


def build_public(source_commit: str) -> None:
    build_independent_site_candidate(OUTPUT, source_commit)


def copy_unique(source: Path, destination: Path) -> None:
    if source.is_symlink() or not source.is_file():
        raise DeploymentBuildError(f"invalid Web identity support file: {source}")
    if destination.exists():
        raise DeploymentBuildError(f"Web identity support collides with Surface output: {destination}")
    destination.parent.mkdir(parents=True, exist_ok=True)
    shutil.copyfile(source, destination)


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def compose_web_identity_bootstrap(source_commit: str) -> None:
    """Compose Web login from the same OS-commit Site module.

    One owner renders its HTML, styles and brand. Web selects only the
    necessary output files and rewrites off-host public-account links.
    """
    # The renderer is owned once by the local site/scripts module.
    (ROOT / "out").mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix=".ordax-web-site-", dir=ROOT / "out") as tmp:
        candidate = Path(tmp) / "site"
        build_independent_site_candidate(candidate, source_commit)
        for relative in WEB_IDENTITY_SUPPORT_FILES:
            copy_unique(candidate / relative, OUTPUT / relative)
        login_source = candidate / "login/index.html"
        if not login_source.is_file() or login_source.is_symlink():
            raise DeploymentBuildError("pinned Site bundle lacks login route")
        login_html = login_source.read_text(encoding="utf-8")

    # Match the public portal's deterministic cache-busting for the shared
    # generated token bridge and shared presentation runtime. Stable bytes keep
    # stable URLs; there is no clock-based versioning.
    for asset in ("assets/ordax-design-tokens.css", "assets/site.js"):
        version = sha256_file(OUTPUT / asset)[:16]
        pattern = r'(["\'])/' + re.escape(asset) + r'(?:\?[^"\']*)?(["\'])'
        login_html = re.sub(
            pattern,
            lambda match: match[1] + "/" + asset + "?v=" + version + match[2],
            login_html,
        )

    # Account creation/recovery, legal documents and portal-only destinations
    # keep their canonical public owner. Only password sign-in is hosted on Web
    # because its resulting cookie must be host-only for web.ordax.com.br.
    # The public Site renders the brand and "Início" as /. On the Web host, /
    # is the authenticated workspace; anonymous users would loop back to login.
    # Keep public-home links at the Site owner, not the product workspace root.
    login_html = login_html.replace('href="/"', f'href="{PUBLIC_ORIGIN}/"')
    for route in ("cadastro", "recuperar", "privacidade", "termos", "download", "licencas"):
        login_html = login_html.replace(
            f'href="/{route}/"',
            f'href="{PUBLIC_ORIGIN}/{route}/"',
        )

    login_destination = OUTPUT / "login/index.html"
    if login_destination.exists():
        raise DeploymentBuildError("Web login path already exists")
    login_destination.parent.mkdir(parents=True, exist_ok=True)
    login_destination.write_text(login_html, encoding="utf-8")

    config = json.loads((OUTPUT / "config/public-site.json").read_text(encoding="utf-8"))
    if config.get("identity", {}).get("login_url") != "/auth/login":
        raise DeploymentBuildError("Web login bootstrap lost canonical same-origin auth route")
    if not re.fullmatch(
        r"0x[A-Za-z0-9_-]{20,80}",
        str(config.get("identity", {}).get("turnstile_sitekey", "")),
    ):
        raise DeploymentBuildError("Web login bootstrap requires the canonical Turnstile sitekey")
    if 'data-identity-form="login"' not in login_html:
        raise DeploymentBuildError("Web login bootstrap is missing the canonical login form")
    if "/ordax/" in login_html:
        raise DeploymentBuildError("legacy /ordax mount leaked into Web login bootstrap")

    # Every local static dependency named by the login document must exist in
    # the final artifact. Product navigation is intentionally excluded here.
    local_static = set(
        re.findall(r'(?:href|src)="(/(?:assets|i18n|config)/[^"?#]+)', login_html)
    )
    missing = sorted(path for path in local_static if not (OUTPUT / path.lstrip("/")).is_file())
    if missing:
        raise DeploymentBuildError(f"Web login static dependency closure is incomplete: {missing}")


def write_web_deployment_manifest(source_commit: str) -> None:
    records = []
    for path in sorted(OUTPUT.rglob("*")):
        if not path.is_file() or path.name == WEB_DEPLOYMENT_MANIFEST:
            continue
        records.append({
            "path": path.relative_to(OUTPUT).as_posix(),
            "sha256": sha256_file(path),
            "size": path.stat().st_size,
        })
    manifest = {
        "$schema": WEB_DEPLOYMENT_SCHEMA,
        "source_commit": source_commit,
        "site_source_repository": "ordaxsystems/ordax-os",
        "site_source_commit": source_commit,
        "surface_manifest": "web-client-manifest.json",
        "login_path": "/login/",
        "login_presentation_owner": "ordaxsystems/ordax-os:site/public/login/index.html",
        "login_runtime_owner": "ordaxsystems/ordax-os:site/public/assets/site.js",
        "host_only_session_required": True,
        "identity_support_files": list(WEB_IDENTITY_SUPPORT_FILES),
        "files": records,
    }
    (OUTPUT / WEB_DEPLOYMENT_MANIFEST).write_text(
        json.dumps(manifest, indent=2, sort_keys=True) + "\n",
        encoding="utf-8",
    )


@contextmanager
def verified_vercel_surface():
    """Validate the committed OS Surface; never fetch or mount another source."""
    owner_path = ROOT / "tools/surface-source/materialize.py"
    spec = importlib.util.spec_from_file_location("_ordax_os_surface_verifier", owner_path)
    if spec is None or spec.loader is None:
        raise DeploymentBuildError("canonical OS Surface verifier unavailable")
    source = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(source)
    lock = source.load_lock(ROOT / "docs/contracts/surface-source.json")
    records, receipt = source.verify_source(ROOT, lock)
    if not records or receipt["source_commit"] != subprocess.check_output(
            ["git", "-C", str(ROOT), "rev-parse", "HEAD"], text=True).strip():
        raise DeploymentBuildError("unverified OS visual source")
    yield receipt


def build_web(source_commit: str) -> None:
    # Surface UI was extracted from ordax-os Git. Vercel does not execute
    # GitHub's prepare-verified-surface action, so assemble the same pinned
    # source before invoking the existing Web check/build/verify.
    with verified_vercel_surface():
        run(sys.executable, "tools/surface-web/build.py", "check")
        run(
            sys.executable,
            "tools/surface-web/build.py",
            "build",
            "--source-commit",
            source_commit,
            "--mount-path",
            "/",
            "--out-dir",
            str(OUTPUT),
        )
        run(sys.executable, "tools/surface-web/build.py", "verify", "--out-dir", str(OUTPUT))
    manifest = json.loads((OUTPUT / "web-client-manifest.json").read_text(encoding="utf-8"))
    if manifest.get("mount_path") != "/":
        raise DeploymentBuildError("OrdaX Web must own the deployment root")
    index = (OUTPUT / "index.html").read_text(encoding="utf-8")
    if "/ordax/" in index:
        raise DeploymentBuildError("legacy /ordax mount leaked into OrdaX Web root")

    compose_web_identity_bootstrap(source_commit)
    write_web_deployment_manifest(source_commit)


def checkout_head() -> str:
    """Return the checkout HEAD; the build manifest must name this commit."""
    try:
        head = subprocess.check_output(
            ["git", "-C", str(ROOT), "rev-parse", "HEAD"], text=True
        ).strip().lower()
    except (OSError, subprocess.CalledProcessError) as exc:
        raise DeploymentBuildError("checkout HEAD unavailable") from exc
    if not SHA40_RE.fullmatch(head):
        raise DeploymentBuildError("checkout HEAD is not a canonical Git commit SHA")
    return head


def main() -> int:
    project_id = (os.environ.get("VERCEL_PROJECT_ID") or "").strip()
    source_commit = (os.environ.get("VERCEL_GIT_COMMIT_SHA") or "").strip().lower()
    if not SHA40_RE.fullmatch(source_commit):
        print("VERCEL_DEPLOYMENT_ERROR=canonical Git commit SHA required", file=sys.stderr)
        return 1
    # The env SHA is recorded in the deployment manifests, so it must be the
    # commit actually checked out -- not merely a well-formed SHA supplied by
    # the platform. Fail closed on any mismatch.
    try:
        if checkout_head() != source_commit:
            print(
                "VERCEL_DEPLOYMENT_ERROR=VERCEL_GIT_COMMIT_SHA does not match checkout HEAD",
                file=sys.stderr,
            )
            return 1
    except DeploymentBuildError as exc:
        print(f"VERCEL_DEPLOYMENT_ERROR={exc}", file=sys.stderr)
        return 1

    role = {
        PUBLIC_PROJECT_ID: "public-site",
        WEB_PROJECT_ID: "ordax-web",
    }.get(project_id)
    if role is None:
        print("VERCEL_DEPLOYMENT_ERROR=unrecognized canonical project", file=sys.stderr)
        return 1

    try:
        clean_output()
        if project_id == PUBLIC_PROJECT_ID:
            build_public(source_commit)
        else:
            build_web(source_commit)
        print("VERCEL_DEPLOYMENT_BUILD=PASS")
        print(f"VERCEL_DEPLOYMENT_ROLE={role}")
        print(f"VERCEL_DEPLOYMENT_SOURCE_COMMIT={source_commit}")
        return 0
    except (DeploymentBuildError, OSError, ValueError, json.JSONDecodeError) as exc:
        print(f"VERCEL_DEPLOYMENT_ERROR={exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
