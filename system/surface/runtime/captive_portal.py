"""Captive-portal detection for owner Wi-Fi: connected to the AP is not
the same as online. Probe a plain-HTTP 204 endpoint without following
redirects; a redirect or a 200 login page means captive, with the portal
URL surfaced so the Surface can open it. Fail-soft and bounded.

The verdict never rests on a single host: if the primary probe cannot
produce a decisive answer (its host is DNS-filtered, sinkholed or down
while the internet itself works), one independent fallback endpoint is
consulted before declaring "offline". A decisive primary answer
(online/captive) never pays for the second probe.
"""
from __future__ import annotations

import urllib.error
import urllib.parse
import urllib.request
from typing import Any, Callable

CAPTIVE_SCHEMA = "ordax.captive-portal/1"
PROBE_URL = "http://connectivitycheck.gstatic.com/generate_204"
FALLBACK_URL = "http://www.msftconnecttest.com/connecttest.txt"
FALLBACK_MARKER = b"Microsoft Connect Test"
MAX_PORTAL_URL = 2048


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):  # noqa: D102
        return None


def _default_opener(url: str, timeout: float):
    opener = urllib.request.build_opener(_NoRedirect)
    request = urllib.request.Request(url, headers={"User-Agent": "OrdaX-CaptiveProbe/1"})
    try:
        return opener.open(request, timeout=timeout)
    except urllib.error.HTTPError as exc:
        return exc  # 3xx/4xx carry status + Location we need to classify


def _classify(opener: Callable[..., Any], url: str, timeout: float,
              *, online_marker: bytes | None) -> dict[str, Any]:
    try:
        response = opener(url, timeout)
        status = int(getattr(response, "status", getattr(response, "code", 0)) or 0)
        headers = getattr(response, "headers", {}) or {}
        location = None
        if hasattr(headers, "get"):
            location = headers.get("Location") or headers.get("location")
        body = b""
        if status == 200:
            body = response.read(4096) or b""
        close = getattr(response, "close", None)
        if callable(close):
            close()
    except Exception as exc:  # DNS/timeout/refused: offline, named honestly
        return {"schema": CAPTIVE_SCHEMA, "state": "offline",
                "reason": exc.__class__.__name__, "portalUrl": None}
    if status == 204:
        return {"schema": CAPTIVE_SCHEMA, "state": "online", "reason": None, "portalUrl": None}
    if status in (301, 302, 303, 307, 308, 511):
        # Portals commonly redirect to a relative login path; resolve it
        # against the probe URL. Only http(s) targets are ever surfaced
        # for opening -- a hostile AP must not hand the Surface a
        # javascript:/file: URL to launch.
        portal = urllib.parse.urljoin(url, str(location)) if location else url
        if urllib.parse.urlsplit(portal).scheme not in {"http", "https"}:
            portal = None
        return {"schema": CAPTIVE_SCHEMA, "state": "captive",
                "reason": "redirect" if status != 511 else "http-511",
                "portalUrl": portal[:MAX_PORTAL_URL] if portal else None}
    if status == 200:
        if online_marker is not None and body.strip().startswith(online_marker):
            return {"schema": CAPTIVE_SCHEMA, "state": "online",
                    "reason": None, "portalUrl": None}
        # The probe contract is 204; any 200 (login page or empty
        # interception) means something answered instead of the probe.
        return {"schema": CAPTIVE_SCHEMA, "state": "captive",
                "reason": "login-page" if body.strip() else "unexpected-200",
                "portalUrl": url}
    return {"schema": CAPTIVE_SCHEMA, "state": "offline",
            "reason": f"http-{status}", "portalUrl": None}


def probe_captive_portal(*, opener: Callable[..., Any] = _default_opener,
                         url: str = PROBE_URL, timeout: float = 5.0,
                         fallback_url: str | None = FALLBACK_URL) -> dict[str, Any]:
    result = _classify(opener, url, timeout, online_marker=None)
    if (result["state"] != "offline" or not fallback_url
            or fallback_url == url or url != PROBE_URL):
        return result
    # The primary endpoint produced no decisive answer: its host may be
    # filtered/sinkholed while the link is fine. One independent probe
    # decides; only a decisive fallback verdict replaces "offline".
    fallback = _classify(opener, fallback_url, timeout,
                         online_marker=FALLBACK_MARKER)
    if fallback["state"] != "offline":
        return fallback
    return result
