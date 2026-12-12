"""Owner-direct OCR: Tesseract over the owner's scanned/own images.

Root cause this closes: scanning existed only as a pending SANE path and
OCR existed nowhere -- no package in the Surface runtime, no host module,
no endpoint -- so a scanned page was a picture the owner could not search,
copy or feed to the local AI. Worse, the pinned Buildroot 2026.08
tesseract-ocr package offers only eng/fra/deu/spa/chi language data (no
Portuguese option exists in its Config.in), so naively selecting the
package would OCR pt-BR documents with the wrong model and return
accent-stripped garbage while claiming success. This module therefore
reports the installed languages honestly, prefers ``por`` (vendored as
the ordax-tessdata-por external package, tessdata_fast pinned by commit
and SHA-256), falls back to ``eng`` with a named warning on an image
that predates it, and refuses an
explicitly requested language that is not installed instead of silently
substituting another one.

Confinement: recognition only reads a regular image file inside the
owner roots the host passes (user root + state root, which is where scans
land), bounded in size, magic-checked, never following a symlink out of
the roots. Failures are named; absence of Tesseract is honest, never a
fake empty success.
"""
from __future__ import annotations

import re
import shutil
import subprocess
from pathlib import Path
from typing import Any, Callable

SCHEMA = "ordax.owner-ocr/1"
MAX_IMAGE_BYTES = 32 * 1024 * 1024
MAX_TEXT_CHARS = 200_000
_LANG_RE = re.compile(r"^[a-z]{3}(?:\+[a-z]{3}){0,3}$")
# Leptonica (Tesseract's image layer) reads these; extension alone is not
# trusted, the magic bytes below decide.
_MAGICS = (
    b"\x89PNG\r\n\x1a\n",          # PNG (scanimage --format=png output)
    b"\xff\xd8\xff",               # JPEG
    b"II*\x00", b"MM\x00*",        # TIFF
    b"BM",                         # BMP
    b"P5", b"P6",                  # PNM gray/color
)

Runner = Callable[..., subprocess.CompletedProcess]


def _run(argv: list[str], runner: Runner | None, timeout: int = 30):
    return (runner or subprocess.run)(
        argv, capture_output=True, text=True, timeout=timeout,
        check=False, stdin=subprocess.DEVNULL)


def _languages(runner: Runner | None) -> list[str] | None:
    """Installed traineddata codes, or None when tesseract did not answer."""
    try:
        proc = _run(["tesseract", "--list-langs"], runner)
    except (OSError, subprocess.TimeoutExpired):
        return None
    if proc.returncode != 0:
        return None
    langs = []
    for line in (proc.stdout or "").splitlines():
        code = line.strip()
        # First line is a header ("List of available languages ...").
        if re.fullmatch(r"[a-z]{3}(?:_[a-z]+)?", code):
            langs.append(code)
    return langs


def ocr_status(runner: Runner | None = None, which=shutil.which) -> dict[str, Any]:
    if which("tesseract") is None:
        return {"schema": SCHEMA, "available": False, "reason": "ocr-missing",
                "languages": [], "portuguese": False,
                "guidance": "Tesseract não está na imagem/runtime; OCR indisponível sem ele."}
    langs = _languages(runner)
    if langs is None:
        return {"schema": SCHEMA, "available": False, "reason": "ocr-unreachable",
                "languages": [], "portuguese": False,
                "guidance": "tesseract não respondeu."}
    return {"schema": SCHEMA, "available": bool(langs),
            "reason": None if langs else "ocr-no-languages",
            "languages": langs, "portuguese": "por" in langs,
            "guidance": None if "por" in langs else
            "Dados de português (por) não instalados; OCR usa inglês e perde acentos."}


def _confined_image(path: Any, allowed_roots) -> Path | str:
    """Resolved image path inside the owner roots, or a named reason."""
    if not isinstance(path, str) or not path or len(path) > 1024 or "\x00" in path:
        return "ocr-path-invalid"
    candidate = Path(path)
    if not candidate.is_absolute():
        return "ocr-path-invalid"
    try:
        resolved = candidate.resolve(strict=True)
    except (OSError, RuntimeError):
        return "ocr-image-not-found"
    inside = False
    for root in allowed_roots or ():
        try:
            resolved.relative_to(Path(root).resolve())
            inside = True
            break
        except (ValueError, OSError, RuntimeError):
            continue
    if not inside:
        return "ocr-path-outside-owner-roots"
    if not resolved.is_file():
        return "ocr-image-not-found"
    try:
        size = resolved.stat().st_size
        with resolved.open("rb") as handle:
            head = handle.read(16)
    except OSError:
        return "ocr-image-unreadable"
    if size > MAX_IMAGE_BYTES:
        return "ocr-image-too-large"
    if not any(head.startswith(magic) for magic in _MAGICS):
        return "ocr-image-format-unsupported"
    return resolved


def ocr_image(path: Any, allowed_roots, language: Any = None,
              runner: Runner | None = None, which=shutil.which) -> dict[str, Any]:
    """Recognize text in one owner image; named failures, honest language."""
    if language is not None and not (
            isinstance(language, str) and _LANG_RE.fullmatch(language)):
        return {"ok": False, "reason": "ocr-language-invalid"}
    image = _confined_image(path, allowed_roots)
    if isinstance(image, str):
        return {"ok": False, "reason": image}
    if which("tesseract") is None:
        return {"ok": False, "reason": "ocr-missing"}
    langs = _languages(runner)
    if langs is None:
        return {"ok": False, "reason": "ocr-unreachable"}
    warning = None
    if language is not None:
        missing = [code for code in language.split("+") if code not in langs]
        if missing:
            # Never silently OCR Portuguese with an English model.
            return {"ok": False, "reason": "ocr-language-missing",
                    "missing": missing, "languages": langs}
        used = language
    elif "por" in langs:
        used = "por"
    elif "eng" in langs:
        used = "eng"
        warning = "portuguese-missing"
    elif langs:
        used = langs[0]
        warning = "portuguese-missing"
    else:
        return {"ok": False, "reason": "ocr-no-languages"}
    try:
        proc = _run(["tesseract", str(image), "stdout", "-l", used,
                     "--psm", "6"], runner, timeout=120)
    except subprocess.TimeoutExpired:
        return {"ok": False, "reason": "ocr-timeout"}
    except OSError:
        return {"ok": False, "reason": "ocr-unreachable"}
    if proc.returncode != 0:
        return {"ok": False, "reason": "ocr-failed",
                "detail": (proc.stderr or "").strip()[:200]}
    text = proc.stdout or ""
    truncated = len(text) > MAX_TEXT_CHARS
    return {"ok": True, "reason": None, "path": str(image),
            "languageUsed": used, "warning": warning,
            "text": text[:MAX_TEXT_CHARS], "truncated": truncated}
