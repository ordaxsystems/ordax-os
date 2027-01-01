#!/usr/bin/env python3
"""Native OrdaX graphical host with an isolated WebKit browser plane.

The privileged OrdaX Surface lives in one WebView that alone owns the native
message bridge. Arbitrary Internet content lives in separate WebViews created
from a separate persistent WebContext and never receives that bridge.
"""

from __future__ import annotations

import argparse
import json
import os
import re
import secrets
import socket
import sys
import threading
import time
from urllib.parse import urlsplit


def _scope_owner_virtio_compositor_environment() -> None:
    """Keep Owner/QEMU Cage renderer overrides out of WebKit child processes."""
    if (
        os.environ.get("LIBGL_ALWAYS_SOFTWARE") == "1"
        and os.environ.get("WLR_RENDERER") == "pixman"
        and os.environ.get("WEBKIT_DISABLE_DMABUF_RENDERER") == "1"
    ):
        # Cage has already consumed its renderer selection before launching this
        # command. WebKit must retain only the non-DMA-BUF transport policy; a
        # global Mesa software override forces its WebProcess back into the
        # softpipe path that the Owner/QEMU transport is intended to avoid.
        os.environ.pop("LIBGL_ALWAYS_SOFTWARE", None)
        os.environ.pop("WLR_RENDERER", None)


_scope_owner_virtio_compositor_environment()

import gi

gi.require_version("Gtk", "3.0")
gi.require_version("WebKit2", "4.1")
from gi.repository import Gdk, GLib, Gtk, WebKit2  # type: ignore  # noqa: E402

from external_web_content import ExternalWebContent
from browser_session_runtime import InternetBrowserSession
from browser_tab_registry import InternetTabRegistry
from browser_page_tools import PageTools, prepare_media_folder
from browser_extensions import BrowserExtensionRegistry, ExtensionError
from browser_password_vault import (
    BrowserPasswordVault,
    VaultError,
    build_autofill_script,
)
from native_internet_downloads import InternetDownloadHost
from owner_activity import OwnerActivity
from owner_ai_courier import AiCourier, CourierPage
from owner_browser import OWNER_BROWSER_TAB_ID, OwnerBrowserWindow
from owner_files import OwnerFilesWindow
from overlay_placement import ExactPlacement  # type: ignore  # noqa: E402
from owner_chrome import OwnerChrome  # type: ignore  # noqa: E402
from owner_forge import OwnerForge  # type: ignore  # noqa: E402
from owner_keys import VARIABLE as KEYS_VARIABLE, OwnerKeys  # type: ignore  # noqa: E402
from owner_games import OwnerGames  # type: ignore  # noqa: E402
from owner_windows import OwnerWindows  # type: ignore  # noqa: E402
from owner_panel import OwnerPanels, checked_area
from owner_remote_access import OwnerRemoteAccessWindow
from owner_screenshot import OwnerScreenshot
from native_internet_navigation import InternetNavigationHost, BrowserTab, MAX_TABS, allowed_external_uri, page_made_uri
from native_app_data_port_bootstrap import (
    DEFAULT_APP_DATA_PORT_BOOTSTRAP_PATH,
    NativeAppDataPortBootstrapError,
    consume_app_data_port_bootstrap,
)
from native_component_probation import (
    SUPPORTED_COMPONENTS as SUPPORTED_NATIVE_PROBATION_COMPONENTS,
    ComponentProbationReceiptError,
    record_system_component_probation,
)
from native_intelligence_ipc import (
    NativeIntelligenceIpcServer,
    completed_response as completed_intelligence_response,
    unknown_response as unknown_intelligence_response,
)
from native_profile_consent_ipc import (
    DECISION_SCHEMA as PROFILE_CONSENT_DECISION_SCHEMA,
    ProfileConsentIpcServer,
)
from native_security_prompt_i18n import (
    profile_consent_messages,
    read_native_security_locale,
)

BRIDGE_NAME = "ordaxBrowser"
BRIDGE_WORLD_NAME = "ordax-native-host-bridge-v1"
BRIDGE_READY_ATTRIBUTE = "data-ordax-native-host-bridge"
BRIDGE_READY_VALUE = "v1"
BRIDGE_MAX_MESSAGE_CHARS = 131072
NATIVE_HOST_BRIDGE_SCRIPT = r"""(() => {
  const expectedOrigin = __ORDAX_NATIVE_HOST_ORIGIN__;
  if (window.location.origin !== expectedOrigin) return;

  const markReady = () => {
    const root = document.documentElement;
    if (!root) return false;
    root.setAttribute(__ORDAX_NATIVE_HOST_READY_ATTRIBUTE__, __ORDAX_NATIVE_HOST_READY_VALUE__);
    return true;
  };
  if (!markReady()) {
    const observer = new MutationObserver(() => {
      if (markReady()) observer.disconnect();
    });
    observer.observe(document, { childList: true, subtree: true });
  }

  window.addEventListener("message", (event) => {
    if (event.source !== window || event.origin !== expectedOrigin) return;
    if (typeof event.data !== "string" || event.data.length > __ORDAX_NATIVE_HOST_MAX_MESSAGE_CHARS__) return;
    try {
      const payload = JSON.parse(event.data);
      if (!payload || typeof payload !== "object" || Array.isArray(payload)) return;
    } catch {
      return;
    }
    window.webkit.messageHandlers[__ORDAX_NATIVE_HOST_BRIDGE_NAME__].postMessage(event.data);
  });
})();"""


def native_surface_origin(start_uri: str) -> str:
    parsed = urlsplit(start_uri)
    try:
        port = parsed.port
    except ValueError as exc:
        raise ValueError("Native Surface start URI has an invalid loopback port") from exc
    if parsed.scheme == "http" and port is None:
        port = 80
    if (
        parsed.scheme != "http"
        or parsed.hostname != "127.0.0.1"
        or port is None
        or port == 0
        or parsed.username is not None
        or parsed.password is not None
    ):
        raise ValueError("Native Surface bridge requires an exact HTTP loopback origin")
    return "http://127.0.0.1" if port == 80 else f"http://127.0.0.1:{port}"


def native_host_bridge_user_script(surface_origin: str) -> str:
    if native_surface_origin(surface_origin + "/") != surface_origin:
        raise ValueError("Native Surface bridge origin is not canonical")
    script = NATIVE_HOST_BRIDGE_SCRIPT.replace(
        "__ORDAX_NATIVE_HOST_ORIGIN__", json.dumps(surface_origin)
    )
    script = script.replace(
        "__ORDAX_NATIVE_HOST_BRIDGE_NAME__", json.dumps(BRIDGE_NAME)
    )
    script = script.replace(
        "__ORDAX_NATIVE_HOST_READY_ATTRIBUTE__", json.dumps(BRIDGE_READY_ATTRIBUTE)
    )
    script = script.replace(
        "__ORDAX_NATIVE_HOST_READY_VALUE__", json.dumps(BRIDGE_READY_VALUE)
    )
    return script.replace(
        "__ORDAX_NATIVE_HOST_MAX_MESSAGE_CHARS__", str(BRIDGE_MAX_MESSAGE_CHARS)
    )
# A distinct GTK view uses the unprivileged external context, never Surface's.
OFFICIAL_ACCOUNT_SIGNUP_URL = "https://ordax.com.br/cadastro/"
APP_DATA_COMPOSITION_BOOTSTRAP_SCHEMA = "ordax.native-app-data-composition-bootstrap/1"
TRUSTED_STATE_UID = 0
TAB_ID_RE = re.compile(r"^[a-z][a-z0-9-]{0,63}$")
OWNER_REQUEST_ID_RE = re.compile(r"^[a-z][a-z0-9-]{0,63}$")
INTELLIGENCE_HOST_TIMEOUT_SECONDS = 150.0
INTELLIGENCE_HOST_REQUEST_EVENT = "ordax-native-intelligence-request"
# Keep the privileged browser probe scope identical to the Native probation
# adapter; that adapter consumes the component package SSOT.
FORGE_START_SECONDS = 8  # the desktop first, then Forge
WATCHED_FILE = "/run/ordax-forge-screen"
WATCHED_SECONDS = 25
SUPPORTED_PROBATION_COMPONENTS = tuple(sorted(SUPPORTED_NATIVE_PROBATION_COMPONENTS))
OWNER_QEMU_GRAPHICS_PROBE_TOKEN = "ordax.owner_qemu_graphics_probe=1"
# Fixed vocabulary only: never write page content, URLs or credentials to serial.
OWNER_GRAPHICS_PROBE_EVENTS = frozenset({
    "surface-page-load-started",
    "surface-page-load-committed",
    "surface-page-load-finished",
    "surface-page-load-failed",
    "surface-web-process-terminated",
    "surface-boot-loading",
    "surface-boot-error",
    "surface-boot-ready",
    "surface-boot-missing",
    "surface-boot-probe-unavailable",
    "surface-first-run-welcome-rendered",
})


SURFACE_BOOT_UPTIME_RE = re.compile(r"[0-9]+(?:\.[0-9]+)?")


def surface_boot_uptime(proc_uptime_path: str = "/proc/uptime") -> str:
    """Raw /proc/uptime stamp, in the exact ordax.boot-timing/1 format.

    Same clock and validation as the initramfs ``boot_uptime``: seconds
    since kernel start with one dot, no arithmetic. Fail-soft: an
    unreadable or malformed value yields "" and the caller emits the
    bare marker instead of failing or inventing a stamp.
    """
    try:
        with open(proc_uptime_path, encoding="ascii") as proc_uptime:
            fields = proc_uptime.read(64).split()
    except (OSError, UnicodeError):
        return ""
    if not fields or SURFACE_BOOT_UPTIME_RE.fullmatch(fields[0]) is None:
        return ""
    return fields[0]


def surface_boot_timing_line(event: str, uptime: str | None = None) -> str:
    """One Surface marker as a boot-timing record line: event<TAB>uptime.

    Closes the post-handoff gap (S1): the page-load and first-run
    welcome markers used to carry no stamp, so on physical hardware no
    duration could be attributed to dev-init -> Surface -> first paint.
    The stamp is appended in the same ``stage<TAB>uptime`` shape the
    ordax.boot-timing/1 record uses, so the two records join on the
    same clock. When no valid stamp exists the bare event is returned:
    timing never blocks or fails the marker itself.
    """
    if event not in OWNER_GRAPHICS_PROBE_EVENTS:
        raise ValueError("unsupported native WebKit lifecycle event")
    stamp = surface_boot_uptime() if uptime is None else uptime
    if not stamp or SURFACE_BOOT_UPTIME_RE.fullmatch(stamp) is None:
        return event
    return f"{event}\t{stamp}"


# The one post-handoff stage this host can stamp honestly into the
# persisted ordax.boot-timing/1 record: WebKit load FINISHED is the end
# of the composition page's fetch+parse stretch (the module graph is
# loaded by then). It is NOT first paint and NOT shell readiness --
# module bootstrap continues asynchronously past it (see
# on_surface_load_changed), and no always-on paint observable exists on
# physical boots: the boot-overlay sampling that sees the rendered
# Welcome/desktop is QEMU-probe-only by design.
SURFACE_PAGE_LOAD_FINISHED_TIMING_STAGE = "surface_page_load_finished"
# The same file the initramfs created and dev-init appended to, seen
# from inside the graphical chroot, where bind_runtime_mounts exposes
# the ORDAX partition at /ordax (the stick MCP agent's state root lives
# at /ordax/state/ordax for the same reason).
BOOT_TIMING_PATH_IN_RUNTIME = "/ordax/state/ordax/boot-timing.tsv"


def append_surface_boot_timing_stage(
    stage: str, path: str = BOOT_TIMING_PATH_IN_RUNTIME
) -> bool:
    """Append one stage stamp to this boot's timing record, fail-soft.

    Mirrors the shell writers (dev-init boot_timing_mark): append only
    when the record already exists (the initramfs creates it on Owner
    Development boots), stamp from the same /proc/uptime clock in the
    same ``stage<TAB>uptime`` shape, never raise -- timing must not
    fail or delay the Surface.
    """
    stamp = surface_boot_uptime()
    if not stamp:
        return False
    try:
        if not os.path.isfile(path):
            return False
        with open(path, "a", encoding="ascii") as record:
            record.write(f"{stage}\t{stamp}\n")
    except OSError:
        return False
    return True


def owner_qemu_graphics_probe_enabled(distribution_profile: str) -> bool:
    if distribution_profile != "owner-development":
        return False
    try:
        with open("/proc/cmdline", encoding="utf-8") as boot_arguments:
            return OWNER_QEMU_GRAPHICS_PROBE_TOKEN in boot_arguments.read(8192).split()
    except OSError:
        return False


def _emit_owner_qemu_serial(enabled: bool, line: str) -> None:
    if not enabled or not isinstance(line, str) or len(line) > 240 or not line.isascii():
        return
    # One QEMU-only serial authority. Ordinary physical boots emit nothing.
    try:
        descriptor = os.open("/dev/ttyS0", os.O_WRONLY | os.O_NOCTTY | os.O_NONBLOCK)
        try:
            os.write(descriptor, (line + "\n").encode("ascii"))
        finally:
            os.close(descriptor)
    except OSError:
        pass


def owner_qemu_webkit_executable_maps(proc_root: str = "/proc") -> tuple[str, ...]:
    """Capture executable modules for future QEMU-only WebProcess crash attribution.

    The GTK 3/WebKit2 4.1 WebView API does not provide a WebProcess PID.
    The Owner/QEMU boot starts only the privileged view; identify its Linux
    WebKitWebProcess by the kernel's bounded comm, never by untrusted content.
    No address maps, process identifiers, paths or user data leave physical
    boots. When /proc is inaccessible, no evidence is synthesized.
    """
    try:
        with os.scandir(proc_root) as processes:
            pids = sorted(int(entry.name) for entry in processes
                          if entry.name.isdecimal())
    except OSError:
        return ()
    for pid in pids:
        try:
            with open(f"{proc_root}/{pid}/comm", encoding="ascii") as proc:
                if proc.read(32).strip() not in {"WebKitWebProces", "WebKitWebProcess"}:
                    continue
            maps: list[str] = []
            with open(f"{proc_root}/{pid}/maps", encoding="ascii") as proc:
                for raw in proc:
                    columns = raw.strip().split(maxsplit=5)
                    if len(columns) != 6 or not columns[1].startswith("r-x"):
                        continue
                    span, offset, full_path = columns[0], columns[2], columns[5]
                    if not full_path.startswith(("/usr/", "/lib/", "/opt/")):
                        continue
                    module = os.path.basename(full_path)
                    if (re.fullmatch(r"[0-9a-f]{8,16}-[0-9a-f]{8,16}", span) is None
                            or re.fullmatch(r"[0-9a-f]{1,16}", offset) is None
                            or re.fullmatch(r"[A-Za-z0-9_.+-]{1,80}", module) is None):
                        continue
                    maps.append(
                        f"ORDAX_OWNER_WEBKIT_EXEC_MAP=pid:{pid};"
                        f"range:{span};offset:{offset};module:{module}"
                    )
                    if len(maps) == 192:
                        break
            if maps:
                return tuple(maps)
        except (OSError, UnicodeError):
            continue
    return ()


def emit_owner_graphics_probe(
    enabled: bool, event: str, timing_line: str | None = None
) -> None:
    if event not in OWNER_GRAPHICS_PROBE_EVENTS:
        return
    line = timing_line if timing_line is not None else surface_boot_timing_line(event)
    _emit_owner_qemu_serial(enabled, f"ORDAX_OWNER_WEBKIT_EVENT={line}")


def emit_owner_boot_error_probe(enabled: bool, error_name: str, source: str) -> None:
    # Match the already-authorized Native client-diagnostic schema exactly.
    # The exception message, stack, page HTML and user data never leave WebKit.
    if (not isinstance(error_name, str)
            or re.fullmatch(r"[A-Za-z][A-Za-z0-9]{0,63}", error_name) is None
            or not isinstance(source, str)
            or (source and re.fullmatch(
                r"[A-Za-z0-9_.-]+\.mjs:[1-9][0-9]{0,5}:[1-9][0-9]{0,5}", source
            ) is None)):
        return
    report = json.dumps(
        {"errorName": error_name, "source": source},
        separators=(",", ":"), sort_keys=True, ensure_ascii=True,
    )
    _emit_owner_qemu_serial(enabled, "ORDAX_OWNER_WEBKIT_BOOT_DIAGNOSTIC=" + report)


HOST_SHORTCUTS = (
    ("<Primary>l", "focus-address", True),
    ("<Primary>f", "focus-page-find", True),
    ("<Primary>t", "new-tab", True),
    ("<Primary>w", "close-tab", False),
    ("<Primary>r", "reload", False),
    ("<Alt>Left", "back", False),
    ("<Alt>Right", "forward", False),
)


def allowed_account_portal_uri(uri: str) -> bool:
    if not allowed_external_uri(uri):
        return False
    try:
        target = urlsplit(uri)
        return (target.scheme.lower() == "https"
                and target.hostname in {"ordax.com.br", "www.ordax.com.br"}
                and target.port in (None, 443)
                and not target.username and not target.password)
    except ValueError:
        return False


class OrdaXBrowserHost(InternetNavigationHost, InternetDownloadHost):
    def __init__(
        self,
        start_uri: str,
        profile_root: str,
        component_channel_bin: str,
        component_slot_root: str,
        cache_root: str,
        distribution_profile: str,
    ) -> None:
        self.start_uri = start_uri
        self.surface_origin = native_surface_origin(start_uri)
        self.profile_root = os.path.abspath(profile_root)
        self.component_channel_bin = component_channel_bin
        self.component_slot_root = component_slot_root
        self.cache_root = os.path.abspath(cache_root)
        self.distribution_profile = distribution_profile
        self.owner_graphics_probe_enabled = owner_qemu_graphics_probe_enabled(distribution_profile)
        self.owner_webkit_exec_maps_recorded = False
        self.surface_boot_timing_recorded = False
        self.surface_web_process_failed = False
        if self.distribution_profile not in {"owner-development", "stable-mvp"}:
            raise ValueError("invalid OrdaX distribution profile")
        if self.distribution_profile == "stable-mvp":
            if os.geteuid() != TRUSTED_STATE_UID:
                raise PermissionError("Stable App Data browser bootstrap requires root-owned runtime state")
            self.app_data_bootstrap_bindings = consume_app_data_port_bootstrap(
                DEFAULT_APP_DATA_PORT_BOOTSTRAP_PATH,
                expected_uid=TRUSTED_STATE_UID,
            )
        else:
            self.app_data_bootstrap_bindings = ()
        self.app_data_bootstrap_served = False
        self.component_probation_started = False
        self.component_probation_nonces: dict[str, str] = {}
        self.component_probation_rerun_requested: set[str] = set()
        self.browser_session = InternetBrowserSession(
            os.path.join(self.profile_root, "session.json"),
            allowed_external_uri,
            MAX_TABS,
        )
        self.tab_registry = InternetTabRegistry(TAB_ID_RE, MAX_TABS)
        # Owner-local vault/extensions live in the browser profile (0700).
        # Constructing them touches no disk; files appear on first save /
        # install, and no secret is ever logged by these paths.
        self.password_vault = BrowserPasswordVault(
            os.path.join(self.profile_root, "vault")
        )
        self.extension_registry = BrowserExtensionRegistry(
            os.path.join(self.profile_root, "extensions")
        )
        # Existing WebKit callbacks consume the one registry-owned mapping.
        self.tabs: dict[str, BrowserTab] = self.tab_registry.tabs
        self.page_tools = PageTools(self)
        self.owner_browser = OwnerBrowserWindow(self)
        self.owner_remote_access = OwnerRemoteAccessWindow(self)
        self.owner_forge: OwnerForge | None = None
        self.forge_start_asked = False
        self.watched = False
        self.owner_chrome: OwnerChrome | None = None
        self.owner_windows: OwnerWindows | None = None
        self.owner_games: OwnerGames | None = None
        self.account_portal_window = None
        self.find_active_tab_id: str | None = None
        self.find_query = ""
        self.downloads: dict[str, dict] = {}
        self.download_user_root = os.path.dirname(self.profile_root)
        self.owner_files = OwnerFilesWindow(self.download_user_root, self)
        self.allowed_untrusted_uri = allowed_external_uri
        # A web app also hands over files it built in the page itself.
        self.allowed_download_uri = lambda uri: allowed_external_uri(uri) or page_made_uri(uri)
        self.viewport = {"visible": False, "x": 0, "y": 0, "width": 0, "height": 0}
        self.accelerator_callbacks = []
        self.profile_consent_ipc = ProfileConsentIpcServer()
        self.profile_consent_listener = None
        self.profile_consent_thread = None
        self.profile_consent_stopping = threading.Event()
        self.intelligence_ipc = NativeIntelligenceIpcServer()
        self.intelligence_listener = None
        self.intelligence_thread = None
        self.intelligence_stopping = threading.Event()
        self.intelligence_pending: dict[str, dict] = {}
        self.intelligence_pending_lock = threading.Lock()

        # The external Internet/account plane must not initialize its WebKit
        # context during the privileged Surface boot. It is app-independent,
        # unprivileged and activated only on explicit demand.
        self.external_content = ExternalWebContent(
            self.profile_root, self.cache_root, self.on_download_started
        )
        os.makedirs(self.profile_root, mode=0o700, exist_ok=True)

        # The trusted Surface has a dedicated persistent WebKit profile.
        # External sites retain their separate context and cannot read this data.
        surface_profile_data = os.path.join(self.profile_root, "surface", "data")
        # Never on the stick: the pages come from this machine's own server, so
        # a cold boot read every file twice more and rewrote hundreds of records.
        surface_profile_cache = os.path.join(self.cache_root, "surface")
        os.makedirs(surface_profile_data, mode=0o700, exist_ok=True)
        os.makedirs(surface_profile_cache, mode=0o700, exist_ok=True)
        surface_data_manager = WebKit2.WebsiteDataManager(
            base_data_directory=surface_profile_data,
            base_cache_directory=surface_profile_cache,
        )
        self.surface_context = WebKit2.WebContext.new_with_website_data_manager(surface_data_manager)
        # Process-wide in WebKit. The caches live in RAM (/run): the default
        # model fills up to 200 MB of it with web files, this one stops at 20.
        self.surface_context.set_cache_model(WebKit2.CacheModel.DOCUMENT_BROWSER)
        self.surface_view = WebKit2.WebView.new_with_context(self.surface_context)
        self.manager = self.surface_view.get_user_content_manager()
        self.manager.connect(f"script-message-received::{BRIDGE_NAME}", self.on_surface_message)
        if not self.manager.register_script_message_handler_in_world(
            BRIDGE_NAME, BRIDGE_WORLD_NAME
        ):
            raise RuntimeError("failed to register OrdaX isolated browser bridge")
        bridge_script = WebKit2.UserScript.new_for_world(
            native_host_bridge_user_script(self.surface_origin),
            WebKit2.UserContentInjectedFrames.TOP_FRAME,
            WebKit2.UserScriptInjectionTime.START,
            BRIDGE_WORLD_NAME,
            # WebKit URL patterns carry no port: with one the script is never
            # injected and the whole bridge stays silently dead. The script
            # itself still checks the exact origin, port included.
            ["http://127.0.0.1/*"],
            None,
        )
        self.manager.add_script(bridge_script)
        # WebKit paints white until the page has its first frame: start on the page's own ground.
        ground = Gdk.RGBA()
        ground.parse("#04161f")
        self.surface_view.set_background_color(ground)
        self.surface_view.set_hexpand(True)
        self.surface_view.set_vexpand(True)
        self.surface_view.connect("load-changed", self.on_surface_load_changed)
        self.surface_view.connect("load-failed", self.on_surface_load_failed)
        self.surface_view.connect("web-process-terminated", self.on_surface_web_process_terminated)
        self.surface_view.load_uri(self.start_uri)

        self.overlay = Gtk.Overlay()
        self.overlay.add(self.surface_view)
        self.placement = ExactPlacement(self.overlay)

        self.window = Gtk.Window(title="OrdaX")
        self.window.set_default_size(1366, 768)
        self.window.add(self.overlay)
        self.owner_panels = OwnerPanels(
            self.placement, self.window,
            self.on_panel_shown)
        self.owner_keys = OwnerKeys(
            self.owner_panels, tell=lambda key: self.emit_host_event({"type": "owner-key", "key": key}),
            ask=lambda: self.send_shortcut("focus-ask", True), close=self.close_panel, on_machine_key=self.on_forge_key)
        self.window.connect("destroy", self.on_window_destroy)
        self.accel_group = Gtk.AccelGroup()
        self.window.add_accel_group(self.accel_group)
        for accelerator, action, focus_surface in HOST_SHORTCUTS:
            self.register_shortcut(accelerator, action, focus_surface)
        if self.distribution_profile == "owner-development":
            self.register_shortcut("<Primary>space", "focus-ask", True)
            self.owner_screenshot = OwnerScreenshot(
                os.path.join(self.download_user_root, "Imagens"),
                lambda name: GLib.idle_add(self.emit_host_event, {"type": "owner-screenshot", "name": name}))
            self.window.connect("key-press-event", self.owner_screenshot.on_key)
        self.window.connect("key-press-event", self.page_tools.on_key)
        # This window is the system: GTK's own bar only offered to close it.
        self.window.set_decorated(False)
        self.window.fullscreen()
        self.window.show_all()
        if self.distribution_profile == "owner-development":
            self.start_profile_consent_listener()
            self.owner_activity = OwnerActivity(self.owner_is_playing)
            self.owner_activity.start()
            self.owner_forge = OwnerForge(
                self.owner_panels,
                tell=lambda ready: self.emit_host_event({"type": "owner-forge.state", "ready": ready}),
                on_key=self.on_forge_key, on_use=self.owner_activity.on_input,
                later=lambda run: GLib.idle_add(lambda: run() and False), on_chrome=self.open_chrome,
                on_call=lambda call: self.emit_host_event({"type": "owner-forge.call", "call": call}),
                idle=self.owner_activity.idle_seconds)
            self.owner_forge.start()
            GLib.timeout_add_seconds(60, self.owner_forge.renew)
            GLib.timeout_add_seconds(5, self.look_for_watcher)
            self.owner_chrome = OwnerChrome(
                self.owner_panels, self.owner_forge.parts,
                tell=lambda state: self.emit_host_event({"type": "owner-chrome.state", **state}),
                later=lambda run: GLib.idle_add(lambda: run() and False))
            self.owner_chrome.start()
            self.owner_keys.listen(os.environ.get(KEYS_VARIABLE, ""), lambda descriptor, run: GLib.io_add_watch(
                descriptor, GLib.PRIORITY_DEFAULT, GLib.IOCondition.IN, lambda *_event: run() or True))
            self.owner_windows = OwnerWindows(
                self.owner_panels, self.download_user_root,
                tell=lambda state: self.emit_host_event({"type": "owner-windows.state", **state}),
                later=lambda run: GLib.idle_add(lambda: run() and False), on_link=self.open_program_link)
            self.owner_windows.start()
            self.owner_games = OwnerGames(
                self.owner_panels, self.owner_windows,
                tell=lambda state: self.emit_host_event({"type": "owner-games.state", **state}),
                later=lambda run: GLib.idle_add(lambda: run() and False))
            self.ai_courier = AiCourier("/ordax/state", CourierPage(
                lambda: self.external_context, lambda: self.placement, self.external_content.guard))
            self.ai_courier.start()

    def open_chrome(self, url: str | None) -> None:
        if url is not None and not allowed_external_uri(url):
            raise ValueError("the page for Chrome is invalid")
        if self.owner_chrome is None:
            raise PermissionError("Chrome is an Owner Development tool")
        self.owner_chrome.open(url)

    def open_program_link(self, url: str) -> None:
        """From a Windows program, which nobody vouches for: a public page or nothing."""
        if allowed_external_uri(url):
            self.open_owner_browser(url)

    def on_panel_shown(self, name: str | None) -> None:
        self.owner_keys.shown(name)
        self.emit_host_event({"type": "owner-panel.state", "visible": name})

    def close_panel(self, name: str) -> None:
        """Alt+F4: a program of its own ends; the desktop's own windows only leave the front."""
        if name == OwnerForge.NAME:
            self.owner_forge.leave()
        elif name == OwnerChrome.NAME:
            self.owner_chrome.leave()
        elif name == OwnerWindows.NAME:
            self.owner_windows.leave()
        elif name == OwnerGames.NAME:
            self.owner_games.leave()

    def on_forge_key(self, key: str) -> None:
        """Volume, brightness and PrintScreen pressed while Forge has the keyboard."""
        if key == "PrintScreen":
            self.owner_screenshot.start()
        else:
            self.emit_host_event({"type": "owner-forge.key", "key": key})

    def owner_is_playing(self) -> bool:
        """Sound on any page or a download under way."""
        if self.owner_forge is not None and self.owner_forge.playing:
            return True
        tabs = [*self.tabs.values(), *filter(None, (self.owner_browser.tab,))]
        return (any(view.is_playing_audio() for view in (self.surface_view, *(tab.view for tab in tabs)))
                or any(item["status"] == "downloading" for item in self.downloads.values()))

    @property
    def external_context(self) -> WebKit2.WebContext:
        """Untrusted context; never the Surface's privileged WebContext."""
        return self.external_content.context()

    def start_profile_consent_listener(self) -> None:
        self.profile_consent_listener = self.profile_consent_ipc.open()
        self.profile_consent_listener.settimeout(1.0)

        def serve() -> None:
            while not self.profile_consent_stopping.is_set():
                try:
                    connection, _ = self.profile_consent_listener.accept()
                except socket.timeout:
                    continue
                except OSError:
                    if self.profile_consent_stopping.is_set():
                        return
                    raise
                with connection:
                    try:
                        request = self.profile_consent_ipc.receive_request(connection)
                        decision = self.present_profile_consent_from_worker(request)
                        self.profile_consent_ipc.send_decision(
                            connection,
                            decision,
                            expected_request_id=request["requestId"],
                        )
                    except (ConnectionError, OSError, PermissionError, TypeError, ValueError) as exc:
                        print(
                            f"ordax-browser-host: Profile consent request rejected: {exc}",
                            file=sys.stderr,
                            flush=True,
                        )

        self.profile_consent_thread = threading.Thread(
            target=serve,
            name="ordax-profile-consent",
            daemon=True,
        )
        self.profile_consent_thread.start()

    def start_intelligence_listener(self) -> None:
        if self.intelligence_listener is not None:
            return
        try:
            listener = self.intelligence_ipc.open()
            listener.settimeout(1.0)
        except (OSError, RuntimeError) as exc:
            print(
                f"ordax-browser-host: Native Intelligence IPC unavailable: {exc}",
                file=sys.stderr,
                flush=True,
            )
            return
        self.intelligence_listener = listener

        def serve() -> None:
            while not self.intelligence_stopping.is_set():
                try:
                    connection, _ = listener.accept()
                except socket.timeout:
                    continue
                except OSError:
                    if (
                        self.intelligence_stopping.is_set()
                        or self.intelligence_listener is not listener
                    ):
                        return
                    raise
                with connection:
                    try:
                        request = self.intelligence_ipc.receive_request(connection)
                        request_id = request["request"]["requestId"].strip()
                        response = self.invoke_native_intelligence_from_worker(request)
                        self.intelligence_ipc.send_response(
                            connection,
                            response,
                            expected_request_id=request_id,
                        )
                    except (
                        ConnectionError,
                        OSError,
                        PermissionError,
                        TypeError,
                        ValueError,
                    ) as exc:
                        print(
                            f"ordax-browser-host: Native Intelligence IPC request rejected: {exc}",
                            file=sys.stderr,
                            flush=True,
                        )

        self.intelligence_thread = threading.Thread(
            target=serve,
            name="ordax-native-intelligence",
            daemon=True,
        )
        self.intelligence_thread.start()

    def suspend_intelligence_listener(self) -> None:
        listener = self.intelligence_listener
        self.intelligence_listener = None
        if listener is not None:
            self.intelligence_ipc.close()
        thread = self.intelligence_thread
        self.intelligence_thread = None
        if thread is not None and thread is not threading.current_thread():
            thread.join(timeout=2)
        with self.intelligence_pending_lock:
            pending_requests = list(self.intelligence_pending.values())
            self.intelligence_pending.clear()
        for pending in pending_requests:
            pending["response"] = unknown_intelligence_response(pending["requestId"])
            pending["event"].set()

    def emit_native_intelligence_request(self, nonce: str, request: dict) -> None:
        encoded = json.dumps(
            {"nonce": nonce, "request": request},
            ensure_ascii=False,
            separators=(",", ":"),
        )
        script = (
            "window.dispatchEvent(new CustomEvent("
            + json.dumps(INTELLIGENCE_HOST_REQUEST_EVENT)
            + ",{detail:"
            + encoded
            + "}));"
        )
        self.surface_view.run_javascript(script, None, None, None)

    def complete_native_intelligence_pending(self, nonce: str, response: dict) -> bool:
        with self.intelligence_pending_lock:
            pending = self.intelligence_pending.pop(nonce, None)
        if pending is None:
            return False
        pending["response"] = response
        pending["event"].set()
        return True

    def invoke_native_intelligence_from_worker(self, request: dict) -> dict:
        request_id = request["request"]["requestId"].strip()
        nonce = secrets.token_urlsafe(32)
        pending = {
            "requestId": request_id,
            "event": threading.Event(),
            "response": None,
        }
        with self.intelligence_pending_lock:
            while nonce in self.intelligence_pending:
                nonce = secrets.token_urlsafe(32)
            self.intelligence_pending[nonce] = pending

        def dispatch() -> bool:
            try:
                self.emit_native_intelligence_request(nonce, request["request"])
            except Exception as exc:  # pragma: no cover - native runtime diagnostic
                print(
                    f"ordax-browser-host: Native Intelligence dispatch failed: {exc}",
                    file=sys.stderr,
                    flush=True,
                )
                self.complete_native_intelligence_pending(
                    nonce,
                    unknown_intelligence_response(request_id),
                )
            return False

        GLib.idle_add(dispatch)
        if not pending["event"].wait(timeout=INTELLIGENCE_HOST_TIMEOUT_SECONDS):
            with self.intelligence_pending_lock:
                self.intelligence_pending.pop(nonce, None)
            return unknown_intelligence_response(request_id)
        response = pending.get("response")
        if not isinstance(response, dict):
            return unknown_intelligence_response(request_id)
        return response

    def handle_intelligence_host_ready(self, payload: dict) -> None:
        if set(payload) != {"type"}:
            raise ValueError("Native Intelligence host readiness fields are invalid")
        self.start_intelligence_listener()

    def handle_intelligence_host_result(self, payload: dict) -> None:
        base = {"type", "nonce", "requestId", "ok"}
        if not isinstance(payload, dict) or not base.issubset(payload):
            raise ValueError("Native Intelligence host result fields are invalid")
        nonce = payload.get("nonce")
        request_id = payload.get("requestId")
        ok = payload.get("ok")
        if not isinstance(nonce, str) or not isinstance(request_id, str) or not isinstance(ok, bool):
            raise ValueError("Native Intelligence host result correlation is invalid")
        with self.intelligence_pending_lock:
            pending = self.intelligence_pending.get(nonce)
        if pending is None:
            raise ValueError("Native Intelligence host result has no active nonce")
        if pending["requestId"] != request_id:
            raise PermissionError("Native Intelligence host result request id does not match")

        if ok:
            if set(payload) != base | {"response"}:
                raise ValueError("Native Intelligence completed result fields are invalid")
            response = payload.get("response")
            if not isinstance(response, dict) or response.get("requestId") != request_id:
                raise ValueError("Native Intelligence completed result is not correlated")
            ipc_response = completed_intelligence_response(request_id, response)
        else:
            if set(payload) != base | {"outcome", "error"}:
                raise ValueError("Native Intelligence unknown result fields are invalid")
            if payload.get("outcome") != "unknown" or payload.get("error") != "unavailable":
                raise ValueError("Native Intelligence failure outcome is invalid")
            ipc_response = unknown_intelligence_response(request_id)

        if not self.complete_native_intelligence_pending(nonce, ipc_response):
            raise ValueError("Native Intelligence host result nonce expired")

    def present_profile_consent_from_worker(self, request: dict) -> dict:
        finished = threading.Event()
        result: dict[str, bool] = {}

        def present() -> bool:
            try:
                result["approved"] = self.present_profile_consent_dialog(request)
            finally:
                finished.set()
            return False

        GLib.idle_add(present)
        if not finished.wait(timeout=120):
            raise TimeoutError("Profile consent Native dialog timed out")
        return {
            "schema": PROFILE_CONSENT_DECISION_SCHEMA,
            "requestId": request["requestId"],
            "approved": bool(result.get("approved", False)),
        }

    def present_profile_consent_dialog(self, request: dict) -> bool:
        profile = request["profile"]
        permission_diff = request["permissionDiff"]
        additions = permission_diff.get("componentAdds", [])
        authorities = permission_diff.get("authorityChanges", [])
        messages = profile_consent_messages(read_native_security_locale())

        dialog = Gtk.Dialog(
            title=messages["windowTitle"],
            transient_for=self.window,
            modal=True,
            destroy_with_parent=True,
        )
        dialog.add_button(messages["cancel"], Gtk.ResponseType.CANCEL)
        approve_button = dialog.add_button(messages["approve"], Gtk.ResponseType.OK)
        approve_button.get_style_context().add_class("suggested-action")
        dialog.set_default_response(Gtk.ResponseType.CANCEL)
        dialog.set_resizable(False)

        content = dialog.get_content_area()
        content.set_spacing(12)
        content.set_border_width(24)

        title = Gtk.Label()
        title.set_markup(f"<b>{messages['heading']}</b>")
        title.set_xalign(0.0)
        content.pack_start(title, False, False, 0)

        detail = Gtk.Label(
            label=(
                f"{messages['profile']}: {profile['slug']} v{profile['version']}\n"
                f"{messages['space']}: {request['spaceId']}\n"
                f"{messages['componentsAdded']}: {len(additions)}\n"
                f"{messages['authorityChanges']}: {len(authorities)}"
            )
        )
        detail.set_xalign(0.0)
        detail.set_selectable(True)
        content.pack_start(detail, False, False, 0)

        if additions:
            component_lines = "\n".join(
                f"• {entry.get('id', messages['component'])} "
                f"({entry.get('kind', messages['unknown'])})"
                for entry in additions
            )
            component_label = Gtk.Label(label=component_lines)
            component_label.set_xalign(0.0)
            component_label.set_selectable(True)
            content.pack_start(component_label, False, False, 0)

        warning = Gtk.Label(
            label=messages["warning"]
        )
        warning.set_xalign(0.0)
        warning.set_line_wrap(True)
        content.pack_start(warning, False, False, 0)

        dialog.show_all()
        response = dialog.run()
        dialog.destroy()
        return response == Gtk.ResponseType.OK

    def start_component_probation(self, component_ids: tuple[str, ...]) -> bool:
        attempts: dict[str, str] = {}
        for component_id in component_ids:
            if component_id not in SUPPORTED_PROBATION_COMPONENTS:
                raise ValueError("unsupported component probation request")
            if component_id in self.component_probation_nonces:
                self.component_probation_rerun_requested.add(component_id)
                continue
            nonce = secrets.token_urlsafe(32)
            self.component_probation_nonces[component_id] = nonce
            attempts[component_id] = nonce

        if not attempts:
            return False

        encoded_attempts = json.dumps(
            attempts,
            ensure_ascii=False,
            separators=(",", ":"),
        )
        script = f"""
(async () => {{
  const attempts = {encoded_attempts};
  let module;
  let moduleError;
  try {{
    module = await import('/composition/native/component-probation.mjs');
  }} catch (error) {{
    moduleError = error;
  }}
  for (const [componentId, nonce] of Object.entries(attempts)) {{
    let result;
    try {{
      if (moduleError) {{
        throw moduleError;
      }}
      result = await module.runNativePendingComponentProbation({{
        componentId,
      }});
    }} catch (error) {{
      result = {{
        schema: 'ordax.component-probation-result/1',
        componentId,
        version: null,
        sourceCommit: null,
        revision: null,
        health: 'failed',
        probeMode: 'import-contract',
        error: error instanceof Error ? error.message : 'System component probation failed',
      }};
    }}
    window.postMessage(JSON.stringify({{
      type: 'component.probation.result',
      nonce,
      result,
    }}), window.location.origin);
  }}
}})();
"""
        try:
            self.surface_view.run_javascript(script, None, None, None)
        except Exception as exc:  # pragma: no cover - native runtime diagnostic
            for component_id, nonce in attempts.items():
                if self.component_probation_nonces.get(component_id) == nonce:
                    self.component_probation_nonces.pop(component_id, None)
                self.component_probation_rerun_requested.discard(component_id)
            print(
                f"ordax-browser-host: failed to start component probation: {exc}",
                file=sys.stderr,
                flush=True,
            )
            return False
        return True

    def record_surface_loading_event(self, event: str) -> None:
        if event not in OWNER_GRAPHICS_PROBE_EVENTS:
            raise ValueError("unsupported native WebKit lifecycle event")
        # One stamp per event, shared by both channels, so the stderr
        # log and the QEMU serial probe can never disagree on a marker.
        timing_line = surface_boot_timing_line(event)
        print(f"ordax-browser-host: {timing_line}", file=sys.stderr, flush=True)
        emit_owner_graphics_probe(
            self.owner_graphics_probe_enabled, event, timing_line)

    def record_surface_boot_timing(self) -> None:
        # Once per host process: the first composition load is the boot
        # being measured; a later reload must not move the stamp (the
        # record's readers keep the first occurrence of a stage anyway).
        # Owner Development only: that is the profile whose initramfs
        # creates the record this appends to.
        if self.surface_boot_timing_recorded:
            return
        self.surface_boot_timing_recorded = True
        if self.distribution_profile != "owner-development":
            return
        append_surface_boot_timing_stage(
            SURFACE_PAGE_LOAD_FINISHED_TIMING_STAGE)

    def emit_owner_webkit_exec_map_evidence(self) -> bool:
        """QEMU-only /proc snapshot before a WebKit child can disappear.

        This does not touch WebKit state, promote health, or affect boot gates.
        """
        if not self.owner_graphics_probe_enabled or self.owner_webkit_exec_maps_recorded:
            return False
        lines = owner_qemu_webkit_executable_maps()
        if lines:
            for line in lines:
                _emit_owner_qemu_serial(True, line)
            self.owner_webkit_exec_maps_recorded = True
        return False

    def emit_qemu_surface_boot_observation(self) -> bool:
        """QEMU-only, bounded observation of the EXISTING boot overlay.

        Read one fixed vocabulary from the trusted Surface WebView. No HTML,
        URLs, user content, exceptions or privilege tokens leave the host.
        Never acknowledge health or change its failure/rollback policy.
        """
        if not self.owner_graphics_probe_enabled:
            return False

        def complete(view: object, result: object, _user_data: object) -> None:
            state = "probe-unavailable"
            welcome_rendered = False
            try:
                answer = view.run_javascript_finish(result)
                raw = answer.get_js_value().to_string()
                if len(raw) <= 240:
                    value = json.loads(raw)
                    if isinstance(value, dict) and value.get("state") in {
                        "loading", "error", "ready", "missing",
                    }:
                        state = value["state"]
                        welcome_rendered = value.get("firstRunWelcome") is True
                        if state == "error":
                            emit_owner_boot_error_probe(
                                self.owner_graphics_probe_enabled,
                                value.get("errorName", ""),
                                value.get("source", ""),
                            )
            except Exception:
                pass
            self.record_surface_loading_event(f"surface-boot-{state}")
            if welcome_rendered:
                self.record_surface_loading_event("surface-first-run-welcome-rendered")

        try:
            self.surface_view.run_javascript(
                "(function(){const el=document.getElementById('ordax-boot-screen');"
                "const d=el&&el.dataset;"
                "const first=document.querySelector('.ordax-first-run[data-first-run-step=\"welcome\"]');"
                "const title=document.getElementById('ordax-first-run-title');"
                "const style=first&&getComputedStyle(first);"
                "const firstRunWelcome=!!(first&&title&&first.isConnected&&title.isConnected&&"
                "first.getClientRects().length&&style&&style.display!=='none'&&style.visibility!=='hidden');"
                "return JSON.stringify({state:d&&d.state||'missing',firstRunWelcome,"
                "errorName:d&&d.errorName||'',source:d&&d.errorSource||''});})()",
                None, complete, None,
            )
        except Exception:
            self.record_surface_loading_event("surface-boot-probe-unavailable")
        return False

    def on_surface_load_changed(self, _view: object, load_event: object) -> None:
        if load_event == WebKit2.LoadEvent.STARTED:
            self.record_surface_loading_event("surface-page-load-started")
            self.suspend_intelligence_listener()
            # A new privileged page is a new boot lifecycle. Results from a
            # previous page/nonce must not attest pending components now.
            self.component_probation_started = False
            self.component_probation_nonces.clear()
            self.component_probation_rerun_requested.clear()
            self.owner_webkit_exec_maps_recorded = False
            return
        if load_event == WebKit2.LoadEvent.COMMITTED:
            self.record_surface_loading_event("surface-page-load-committed")
            return
        if load_event != WebKit2.LoadEvent.FINISHED:
            return
        self.record_surface_loading_event("surface-page-load-finished")
        self.record_surface_boot_timing()
        if self.owner_graphics_probe_enabled:
            # Capture executable module ranges BEFORE a possible WebProcess
            # crash. The evidence is serial-only under Owner/QEMU boot token.
            GLib.timeout_add_seconds(3, self.emit_owner_webkit_exec_map_evidence)
            GLib.timeout_add_seconds(12, self.emit_owner_webkit_exec_map_evidence)
            # Differentiate a JS import/bootstrap failure from a healthy shell
            # whose Native health request is not reaching the Supervisor.
            GLib.timeout_add_seconds(7, self.emit_qemu_surface_boot_observation)
            GLib.timeout_add_seconds(25, self.emit_qemu_surface_boot_observation)
        # HTML load completion is NOT Surface readiness: ES module bootstrap
        # still registers probation/trusted-context providers asynchronously.
        # The real shell-ready event below owns the only automatic start.

    def on_surface_load_failed(
        self, _view: object, _event: object, _failing_uri: str, _error: object
    ) -> bool:
        # No URLs or untrusted exception text in serial proof evidence.
        self.record_surface_loading_event("surface-page-load-failed")
        return False

    def on_surface_web_process_terminated(self, _view: object, reason: object) -> None:
        self.record_surface_loading_event("surface-web-process-terminated")
        # crashed / exceeded-memory-limit / terminated-by-api: without it a
        # WebKit crash and an out-of-memory stick look the same in host.log.
        print("ordax-browser-host: web process reason: "
              f"{getattr(reason, 'value_nick', None) or 'unknown'}",
              file=sys.stderr, flush=True)
        self.surface_web_process_failed = True
        Gtk.main_quit()

    def look_for_watcher(self) -> bool:
        """Whoever sits here knows when the phone sees this screen (forge_screen.py)."""
        try:
            watched = time.time() - os.stat(WATCHED_FILE).st_mtime < WATCHED_SECONDS
        except OSError:
            watched = False
        if watched != self.watched:
            self.watched = watched
            self.emit_host_event({"type": "owner-screen.watched", "watched": watched})
        return True

    def start_forge(self) -> bool:
        try:
            self.owner_forge.start_with_desktop()
        except OSError as error:
            print(f"ordax-forge: did not start with the desktop ({error})", file=sys.stderr, flush=True)
        return False

    def handle_surface_shell_ready(self, payload: dict) -> None:
        if set(payload) != {"type"}:
            raise ValueError("Surface shell ready fields are invalid")
        if self.distribution_profile == "owner-development":
            self.emit_host_event({"type": "owner-tools.available"})
            self.emit_host_event({"type": "owner-forge.state", "ready": self.owner_forge.is_ready()})
            self.owner_chrome.announce()
            self.owner_windows.announce()
            self.owner_games.announce()
            self.owner_forge.desktop_works()
            if not self.forge_start_asked:  # once per desktop, after it is usable
                self.forge_start_asked = True
                GLib.timeout_add_seconds(FORGE_START_SECONDS, self.start_forge)
        if self.component_probation_started:
            return
        # This notification comes through the existing isolated, same-origin
        # Native host bridge only after the real Surface shell has mounted.
        # It does not create a health receipt or bypass the Supervisor.
        self.component_probation_started = True
        self.start_component_probation(SUPPORTED_PROBATION_COMPONENTS)

    def handle_component_probation_request(self, payload: dict) -> None:
        if set(payload) != {"type", "componentId"}:
            raise ValueError("component probation request fields are invalid")
        if not self.component_probation_started:
            raise PermissionError("Component probation requires mounted Surface shell")
        component_id = payload.get("componentId")
        if component_id not in SUPPORTED_PROBATION_COMPONENTS:
            raise ValueError("unsupported component probation request")
        self.start_component_probation((component_id,))

    def handle_component_probation_result(self, payload: dict) -> None:
        result = payload.get("result") if isinstance(payload, dict) else None
        component_id = result.get("componentId") if isinstance(result, dict) else None
        expected_nonce = (
            self.component_probation_nonces.get(component_id)
            if isinstance(component_id, str)
            else None
        )
        if expected_nonce is None:
            raise ValueError(
                "component probation receipt arrived without active component nonce"
            )

        try:
            outcome = record_system_component_probation(
                payload=payload,
                expected_nonce=expected_nonce,
                helper_path=self.component_channel_bin,
                slot_root=self.component_slot_root,
            )
        except ComponentProbationReceiptError as exc:
            raise ValueError(str(exc)) from exc

        # Consume only the nonce bound to the validated component receipt.
        self.component_probation_nonces.pop(component_id, None)
        rerun_requested = component_id in self.component_probation_rerun_requested
        if rerun_requested:
            self.component_probation_rerun_requested.discard(component_id)

        if not outcome.actionable:
            print(
                f"ordax-browser-host: component probation produced no actionable pending receipt "
                f"(component={component_id})",
                file=sys.stderr,
                flush=True,
            )
            if rerun_requested:
                self.start_component_probation((component_id,))
            return
        if outcome.recorded is None:
            print(
                f"ordax-browser-host: pending component health rejected safely: {outcome.reason}",
                file=sys.stderr,
                flush=True,
            )
            if rerun_requested:
                self.start_component_probation((component_id,))
            return

        print(
            "ordax-browser-host: pending component health recorded "
            f"(component={outcome.recorded.component_id}, "
            f"revision={outcome.recorded.revision}, "
            f"health={outcome.recorded.health})",
            file=sys.stderr,
            flush=True,
        )
        if rerun_requested:
            self.start_component_probation((component_id,))

    def emit_app_data_bootstrap(self) -> None:
        if self.app_data_bootstrap_served:
            raise ValueError("App Data bootstrap was already consumed by Native composition")
        payload = {
            "schema": APP_DATA_COMPOSITION_BOOTSTRAP_SCHEMA,
            "bindings": [entry.as_payload() for entry in self.app_data_bootstrap_bindings],
        }
        encoded = json.dumps(payload, ensure_ascii=False, separators=(",", ":"))
        script = (
            "(async()=>{const module=await import('/composition/native/app-data-bootstrap.mjs');"
            "module.acceptTrustedNativeAppDataBootstrap("
            + encoded
            + ");})().catch((error)=>console.error('OrdaX App Data bootstrap delivery failed',error));"
        )
        self.surface_view.run_javascript(script, None, None, None)
        self.app_data_bootstrap_served = True
        self.app_data_bootstrap_bindings = ()

    def emit_host_event(self, payload: dict) -> None:
        encoded = json.dumps(payload, ensure_ascii=True, separators=(",", ":"))
        script = (
            "window.dispatchEvent(new CustomEvent('ordax-browser-host',{detail:"
            + encoded
            + "}));"
        )
        try:
            self.surface_view.run_javascript(script, None, None, None)
        except Exception as exc:  # pragma: no cover - native runtime diagnostic
            print(f"ordax-browser-host: failed to emit host event: {exc}", file=sys.stderr, flush=True)

    def emit_snapshot(self) -> None:
        snapshot = {
            "supported": True,
            "reason": "",
            "activeTabId": self.active_tab_id,
            "tabs": [tab.snapshot() for tab in self.tabs.values()],
        }
        self.emit_host_event({"type": "snapshot", "snapshot": snapshot})

    def register_shortcut(self, accelerator: str, action: str, focus_surface: bool) -> None:
        keyval, modifiers = Gtk.accelerator_parse(accelerator)
        if not keyval:
            raise RuntimeError(f"invalid browser accelerator {accelerator!r}")

        def callback(*_args) -> bool:
            # This accelerator is global to the GTK Surface, but page search
            # belongs only to a visible Internet viewport.
            if action == "focus-page-find" and not self.viewport["visible"]:
                return False
            self.send_shortcut(action, focus_surface)
            return True

        self.accelerator_callbacks.append(callback)
        self.accel_group.connect(
            keyval,
            modifiers,
            Gtk.AccelFlags.VISIBLE,
            callback,
        )

    def decode_message(self, result: object) -> dict | None:
        try:
            js_value = result.get_js_value()
            raw = js_value.to_string()
            payload = json.loads(raw)
        except Exception as exc:
            print(f"ordax-browser-host: rejected malformed bridge message: {exc}", file=sys.stderr, flush=True)
            return None
        return payload if isinstance(payload, dict) else None

    def send_shortcut(self, action: str, focus_surface: bool) -> None:
        if focus_surface:
            self.surface_view.grab_focus()
        self.emit_host_event({"type": "shortcut", "action": action})

    def visible_page_view(self) -> object | None:
        """The page on screen now, in either browser; None on the desktop."""
        if self.owner_panels.current is not None:
            shown = self.owner_panels.current == "browser" and not self.owner_panels.suspended
            return self.owner_browser.tab.view if shown and self.owner_browser.tab else None
        tab = self.tabs.get(self.active_tab_id) if self.viewport["visible"] else None
        return tab.view if tab is not None else None

    def apply_page_fullscreen(self) -> None:
        self.owner_browser.fill_screen(self.page_tools.fullscreen_view)
        self.update_visibility()

    def open_owner_browser(self, url: str | None = None) -> None:
        if self.distribution_profile != "owner-development":
            raise PermissionError("the plain browser is an Owner Development tool")
        self.owner_browser.open(url)

    def download_source_tab(self, view: object) -> object | None:
        tab = self.owner_browser.tab
        if tab is not None and tab.view is view:
            return tab
        return super().download_source_tab(view)

    def emit_download_state(self, item: dict, status: str) -> None:
        super().emit_download_state(item, status)
        if item["tab_id"] == OWNER_BROWSER_TAB_ID:
            self.owner_browser.download_state(item)
        elif self.distribution_profile == "owner-development":
            self.page_tools.download_state(item)

    def open_official_account_portal(self) -> None:
        """User-triggered official signup in a separate, unprivileged WebKit view."""
        if self.account_portal_window is not None:
            self.account_portal_window.present()
            return
        if not allowed_account_portal_uri(OFFICIAL_ACCOUNT_SIGNUP_URL):
            raise ValueError("official account destination is invalid")
        popup = Gtk.Window(title="Conta OrdaX — cadastro oficial")
        popup.set_default_size(1024, 740)
        popup.set_transient_for(self.window)
        popup.set_destroy_with_parent(True)
        view = WebKit2.WebView.new_with_context(self.external_context)
        view.connect("decide-policy", self.on_account_portal_policy)
        container = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=0)
        toolbar = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        back = Gtk.Button(label="Voltar")
        back.set_sensitive(False)
        back.connect("clicked", lambda _button: view.go_back() if view.can_go_back() else None)
        view.connect("load-changed", lambda *_args: back.set_sensitive(view.can_go_back()))
        toolbar.pack_start(back, False, False, 8)
        container.pack_start(toolbar, False, False, 0)
        container.pack_start(view, True, True, 0)
        popup.add(container)
        popup.connect("destroy", self.on_account_portal_destroyed)
        self.account_portal_window = popup
        self.external_content.guard(
            view, lambda ok: ok and self.account_portal_window is popup
            and view.load_uri(OFFICIAL_ACCOUNT_SIGNUP_URL))
        popup.show_all()
        popup.present()

    def on_account_portal_destroyed(self, _window: object) -> None:
        self.account_portal_window = None

    def on_account_portal_policy(self, view: object, decision: object, decision_type: object) -> bool:
        if decision_type not in {
            WebKit2.PolicyDecisionType.NAVIGATION_ACTION,
            WebKit2.PolicyDecisionType.NEW_WINDOW_ACTION,
        }:
            return False
        try:
            action = decision.get_navigation_action()
            uri = action.get_request().get_uri()
        except Exception:
            decision.ignore()
            return True
        if not allowed_account_portal_uri(uri):
            decision.ignore()
            return True
        if decision_type == WebKit2.PolicyDecisionType.NEW_WINDOW_ACTION:
            # Legal-document links remain reachable without creating a WebKit
            # related view or inheriting Surface permissions.
            decision.ignore()
            if action.is_user_gesture():
                view.load_uri(uri)
            return True
        return False

    def on_surface_message(self, _manager: object, result: object) -> None:
        payload = self.decode_message(result)
        if payload is None:
            return
        command = payload.get("type")
        try:
            if command == "app-data.bootstrap.request":
                if set(payload) != {"type"}:
                    raise ValueError("App Data bootstrap request fields are invalid")
                self.emit_app_data_bootstrap()
            elif command == "snapshot.request":
                self.emit_snapshot()
            elif command == "account.signup.open":
                if set(payload) != {"type"}:
                    raise ValueError("account portal command fields are invalid")
                self.open_official_account_portal()
            elif command == "owner-browser.open":
                if set(payload) != {"type"}:
                    raise ValueError("owner browser command fields are invalid")
                self.open_owner_browser()
            elif command == "owner-forge.open":
                url = payload.get("url")
                if set(payload) not in ({"type"}, {"type", "url"}) or (url is not None and not allowed_external_uri(url)):
                    raise ValueError("Forge command fields are invalid")
                if self.owner_forge is None:
                    raise PermissionError("Forge is an Owner Development tool")
                self.owner_forge.open(url)
            elif command == "owner-chrome.open":
                if set(payload) not in ({"type"}, {"type", "url"}):
                    raise ValueError("Chrome command fields are invalid")
                self.open_chrome(payload.get("url"))
            elif command in ("owner-windows.ask", "owner-windows.open", "owner-windows.start", "owner-windows.show"):
                extra = {"owner-windows.show": set(), "owner-windows.start": {"program"}}.get(command, {"path"})
                if set(payload) != {"type"} | extra:
                    raise ValueError("Windows program command fields are invalid")
                if self.owner_windows is None:
                    raise PermissionError("Windows programs are an Owner Development tool")
                if command == "owner-windows.show":
                    self.owner_windows.show()
                elif command == "owner-windows.start":
                    self.owner_windows.open_installed(payload["program"])
                else:
                    self.owner_windows.request(payload["path"], agreed=command == "owner-windows.open")
            elif command in ("owner-games.ask", "owner-games.open", "owner-games.show"):
                if set(payload) != {"type"} | (set() if command == "owner-games.show" else {"path"}):
                    raise ValueError("game command fields are invalid")
                if self.owner_games is None:
                    raise PermissionError("games are an Owner Development tool")
                if command == "owner-games.show":
                    self.owner_games.show()
                else:
                    self.owner_games.request(payload["path"], agreed=command == "owner-games.open")
            elif command == "owner-panel.place":
                self.owner_panels.place(checked_area(payload))
            elif command == "owner-panel.hide":
                if set(payload) != {"type"}:
                    raise ValueError("owner panel command fields are invalid")
                self.owner_panels.hide()
            elif command == "owner-panel.suspend":
                if set(payload) != {"type", "suspended"} or type(payload["suspended"]) is not bool:
                    raise ValueError("owner panel command fields are invalid")
                self.owner_panels.suspend(payload["suspended"])
            elif command == "owner-files.open":
                target = payload.get("target")
                zone = payload.get("timeZone")
                if set(payload) != {"type", "target", "timeZone"} or not isinstance(target, str) \
                        or len(target) > 512 or not isinstance(zone, str) or len(zone) > 64:
                    raise ValueError("owner files command fields are invalid")
                if self.distribution_profile != "owner-development":
                    raise PermissionError("the plain Files window is an Owner Development tool")
                self.owner_files.open(target, zone)
            elif command == "owner-remote-access.open":
                if set(payload) != {"type"}:
                    raise ValueError("remote access command fields are invalid")
                if self.distribution_profile != "owner-development":
                    raise PermissionError("remote access pairing is an Owner Development tool")
                self.owner_remote_access.open()
            elif command == "tab.open":
                self.open_tab(payload.get("tabId"), payload.get("url", ""))
            elif command == "page-selection.capture":
                if set(payload) != {"type", "requestId", "tabId"}:
                    raise ValueError("Page selection request fields are invalid")
                self.capture_page_selection(payload.get("requestId"), payload.get("tabId"))
            elif command in {"page-find.search", "page-find.next", "page-find.previous", "page-find.finish"}:
                expected = {"type", "tabId", "query"} if command == "page-find.search" else {"type", "tabId"}
                if set(payload) != expected:
                    raise ValueError("Page find command fields are invalid")
                self.handle_page_find(command, payload.get("tabId"), payload.get("query"))
            elif command in {"download.approve", "download.cancel"}:
                if set(payload) != {"type", "id"}:
                    raise ValueError("Download decision fields are invalid")
                self.handle_download_decision(command, payload.get("id"))
            elif command == "tab.close":
                self.close_tab(payload.get("tabId"))
            elif command == "tab.activate":
                self.activate_tab(payload.get("tabId"))
            elif command == "tab.navigate":
                self.navigate(payload.get("tabId"), payload.get("url"))
            elif command == "tab.back":
                self.history_action(payload.get("tabId"), "back")
            elif command == "tab.forward":
                self.history_action(payload.get("tabId"), "forward")
            elif command == "tab.reload":
                self.history_action(payload.get("tabId"), "reload")
            elif command == "viewport.set":
                self.set_viewport(payload.get("viewport"))
            elif command == "surface.shell.ready":
                self.handle_surface_shell_ready(payload)
            elif command == "component.probation.request":
                self.handle_component_probation_request(payload)
            elif command == "component.probation.result":
                self.handle_component_probation_result(payload)
            elif command == "intelligence.host.ready":
                self.handle_intelligence_host_ready(payload)
            elif command == "intelligence.host.result":
                self.handle_intelligence_host_result(payload)
            elif isinstance(command, str) and command.startswith("vault."):
                self.handle_vault_command(command, payload)
            elif isinstance(command, str) and command.startswith("extensions."):
                self.handle_extensions_command(command, payload)
        except (PermissionError, TypeError, ValueError) as exc:
            print(f"ordax-browser-host: rejected {command!r}: {exc}", file=sys.stderr, flush=True)

    # -- owner vault / extensions (Surface bridge only) -------------------
    def _owner_request_id(self, payload: dict) -> str:
        request_id = payload.get("requestId")
        if not isinstance(request_id, str) or OWNER_REQUEST_ID_RE.fullmatch(request_id) is None:
            raise ValueError("invalid owner request id")
        return request_id

    def _emit_owner_result(self, kind: str, request_id: str, **fields) -> None:
        self.emit_host_event({"type": f"{kind}.result", "requestId": request_id, **fields})

    def handle_vault_command(self, command: str, payload: dict) -> None:
        """Password CRUD/autofill.  Errors are fixed tokens, never secrets.

        ``vault.list`` returns metadata only; a password leaves the host
        only on explicit ``vault.reveal`` (to the trusted Surface) or
        ``vault.autofill`` (straight into the matching tab, never via the
        Surface).  Both require this user-triggered bridge command.
        """
        request_id = self._owner_request_id(payload)
        try:
            if command == "vault.list":
                if set(payload) not in ({"type", "requestId"}, {"type", "requestId", "origin"}):
                    raise VaultError("invalid-fields")
                entries = self.password_vault.list_entries(payload.get("origin"))
                self._emit_owner_result(
                    "vault", request_id, ok=True,
                    status=self.password_vault.status(), entries=entries,
                )
            elif command == "vault.save":
                if set(payload) not in (
                    {"type", "requestId", "origin", "username", "password"},
                    {"type", "requestId", "origin", "username", "password", "label"},
                ):
                    raise VaultError("invalid-fields")
                entry = self.password_vault.save(
                    payload.get("origin"), payload.get("username"),
                    payload.get("password"), payload.get("label", ""),
                )
                self._emit_owner_result("vault", request_id, ok=True, entry=entry)
            elif command == "vault.reveal":
                if set(payload) != {"type", "requestId", "id"}:
                    raise VaultError("invalid-fields")
                entry = self.password_vault.reveal(payload.get("id"))
                self._emit_owner_result("vault", request_id, ok=True, entry=entry)
            elif command == "vault.delete":
                if set(payload) != {"type", "requestId", "id"}:
                    raise VaultError("invalid-fields")
                result = self.password_vault.delete(payload.get("id"))
                self._emit_owner_result("vault", request_id, ok=True, **result)
            elif command == "vault.autofill":
                if set(payload) != {"type", "requestId", "tabId", "id"}:
                    raise VaultError("invalid-fields")
                self.autofill_vault_entry(request_id, payload.get("tabId"), payload.get("id"))
            else:
                raise VaultError("unknown-vault-command")
        except VaultError as exc:
            self._emit_owner_result("vault", request_id, ok=False, error=exc.code)

    def autofill_vault_entry(self, request_id: str, tab_id_value: object, entry_id: object) -> None:
        """Fill (never submit) only on this visible, explicit action.

        The tab must be the active, visible, finished-loading tab and its
        current URI origin must equal the entry origin exactly.
        """
        def fail(code: str) -> None:
            self._emit_owner_result("vault", request_id, ok=False, error=code)

        try:
            tab_id = self.valid_tab_id(tab_id_value)
        except ValueError:
            fail("autofill-tab-unavailable")
            return
        tab = self.tabs.get(tab_id)
        if (
            tab is None or tab_id != self.active_tab_id or tab.loading
            or not self.viewport.get("visible")
        ):
            fail("autofill-tab-unavailable")
            return
        uri = tab.view.get_uri() or ""
        if uri != tab.url or not allowed_external_uri(uri):
            fail("autofill-tab-unavailable")
            return
        try:
            username, password = self.password_vault.credential_for_autofill(
                entry_id, uri
            )
        except VaultError as exc:
            fail(exc.code)
            return
        view = tab.view

        def completed(_view: object, result: object) -> None:
            current = self.tabs.get(tab_id)
            if current is not tab or (view.get_uri() or "") != uri:
                fail("autofill-tab-unavailable")
                return
            try:
                answer = view.run_javascript_finish(result).get_js_value().to_string()
            except Exception:
                answer = ""
            if answer == "filled":
                self._emit_owner_result(
                    "vault", request_id, ok=True, autofill="filled", tabId=tab_id
                )
            else:
                fail("autofill-no-form")

        try:
            # The script embeds the secret by construction: never log it.
            view.run_javascript(
                build_autofill_script(username, password), None, completed, None
            )
        except Exception:
            fail("autofill-tab-unavailable")

    def handle_extensions_command(self, command: str, payload: dict) -> None:
        request_id = self._owner_request_id(payload)
        try:
            if command == "extensions.list":
                if set(payload) != {"type", "requestId"}:
                    raise ExtensionError("invalid-fields")
                self._emit_owner_result(
                    "extensions", request_id, ok=True,
                    extensions=self.extension_registry.list_extensions(),
                )
            elif command == "extensions.install":
                if set(payload) != {"type", "requestId", "path"}:
                    raise ExtensionError("invalid-fields")
                record = self.extension_registry.install(payload.get("path"))
                self.refresh_extension_injections()
                self._emit_owner_result(
                    "extensions", request_id, ok=True, extension=record
                )
            elif command == "extensions.set-enabled":
                if set(payload) != {"type", "requestId", "id", "enabled"}:
                    raise ExtensionError("invalid-fields")
                record = self.extension_registry.set_enabled(
                    payload.get("id"), payload.get("enabled")
                )
                self.refresh_extension_injections()
                self._emit_owner_result(
                    "extensions", request_id, ok=True, extension=record
                )
            elif command == "extensions.remove":
                if set(payload) != {"type", "requestId", "id"}:
                    raise ExtensionError("invalid-fields")
                result = self.extension_registry.remove(payload.get("id"))
                self.refresh_extension_injections()
                self._emit_owner_result("extensions", request_id, ok=True, **result)
            else:
                raise ExtensionError("unknown-extensions-command")
        except ExtensionError as exc:
            self._emit_owner_result("extensions", request_id, ok=False, error=exc.code)

    def create_external_view(self, tab_id: str, opener: object = None) -> WebKit2.WebView:
        view = super().create_external_view(tab_id, opener)
        self.apply_extension_injections(view)
        return view

    def refresh_extension_injections(self) -> None:
        for tab in list(self.tabs.values()):
            self.apply_extension_injections(tab.view)

    def apply_extension_injections(self, view: WebKit2.WebView) -> None:
        """Inject enabled content scripts/styles into one external view.

        WebKitGTK has no WebExtensions API (no chrome.*, background or
        popup); content scripts are the honest subset that really runs,
        each in its own isolated world with its match-pattern allowlist.
        External views carry no Surface bridge, so clearing their user
        scripts/styles here cannot remove a privileged handler.
        """
        try:
            specs = self.extension_registry.injection_specs()
        except ExtensionError as exc:
            print(
                f"ordax-browser-host: extensions unavailable: {exc.code}",
                file=sys.stderr, flush=True,
            )
            specs = []
        manager = view.get_user_content_manager()
        manager.remove_all_scripts()
        manager.remove_all_style_sheets()
        for spec in specs:
            allowlist = spec["allowlist"]
            blocklist = spec.get("blocklist") or None
            if spec["kind"] == "js":
                manager.add_script(WebKit2.UserScript.new_for_world(
                    spec["source"],
                    WebKit2.UserContentInjectedFrames.TOP_FRAME,
                    WebKit2.UserScriptInjectionTime.START
                    if spec["runAt"] == "start"
                    else WebKit2.UserScriptInjectionTime.END,
                    f"ordax-ext-{spec['extensionId']}",
                    allowlist,
                    blocklist,
                ))
            else:
                manager.add_style_sheet(WebKit2.UserStyleSheet.new(
                    spec["source"],
                    WebKit2.UserContentInjectedFrames.TOP_FRAME,
                    WebKit2.UserStyleLevel.USER,
                    allowlist,
                    blocklist,
                ))

    @property
    def active_tab_id(self) -> str | None:
        return self.tab_registry.active_tab_id

    @active_tab_id.setter
    def active_tab_id(self, tab_id: str | None) -> None:
        self.tab_registry.set_active(tab_id)

    def valid_tab_id(self, tab_id: object) -> str:
        return self.tab_registry.validate(tab_id)

    def persist_session(self) -> None:
        """The privileged Surface must not write dormant Internet state."""
        try:
            self.browser_session.persist(
                ((tab_id, tab.url) for tab_id, tab in self.tabs.items()),
                self.active_tab_id,
                {tab.url: tab.title for tab in self.tabs.values()},
            )
        except (OSError, ValueError) as exc:
            print(f"ordax-browser-host: could not persist tab session: {exc}", file=sys.stderr, flush=True)

    def activate_browser_session(self) -> None:
        if not self.browser_session.activated:
            self.restore_session()

    def restore_session(self) -> None:
        state = self.browser_session.begin_restore()
        if state is None:
            return
        # A partial WebKit failure must not rewrite the saved Internet session.
        previous_ids = set(self.tabs)
        previous_active = self.active_tab_id
        try:
            for index, url in enumerate(state.urls, start=1):
                self.open_tab(f"tab-{index}", url, parked_title=state.titles.get(url, ""))
            if state.active_index is not None:
                self.activate_tab(f"tab-{state.active_index + 1}")
        except Exception:
            self.browser_session.abort_restore()
            for tab_id in tuple(self.tabs):
                if tab_id not in previous_ids:
                    tab = self.tab_registry.detach(tab_id)
                    self.overlay.remove(tab.view)
            self.active_tab_id = previous_active
            self.update_visibility()
            raise
        else:
            self.browser_session.finish_restore()
            self.persist_session()

    def on_window_destroy(self, _window: Gtk.Window) -> None:
        for item in list(self.downloads.values()):
            self.cancel_download_item(item)
        self.app_data_bootstrap_bindings = ()
        self.persist_session()
        self.profile_consent_stopping.set()
        self.profile_consent_ipc.close()
        if self.profile_consent_thread is not None:
            self.profile_consent_thread.join(timeout=2)
        self.intelligence_stopping.set()
        self.suspend_intelligence_listener()
        Gtk.main_quit()


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="OrdaX native Surface/browser host")
    parser.add_argument("--start-uri", required=True)
    parser.add_argument("--profile-root", default="/var/lib/ordax-user/browser")
    parser.add_argument("--cache-root", default="/run/ordax/browser-cache")
    # Only the Surface's own modules (~4 MB, revalidated by ETag) are worth
    # keeping across boots; pages from the internet would wear the stick.
    parser.add_argument(
        "--component-channel-bin",
        default="/srv/ordax-system/bin/ordax-runtime-component-channel",
    )
    parser.add_argument("--component-slot-root", default="/var/lib/ordax/components")
    parser.add_argument(
        "--distribution-profile",
        choices=("owner-development", "stable-mvp"),
        required=True,
    )
    return parser.parse_args()


def main() -> int:
    args = parse_args()
    if not args.start_uri.startswith("http://127.0.0.1:"):
        print("ordax-browser-host: Surface start URI must stay on loopback", file=sys.stderr)
        return 2
    try:
        prepare_media_folder(os.path.dirname(os.path.abspath(args.profile_root)))
    except OSError as exc:
        print(f"ordax-browser-host: no media buffer folder: {exc}", file=sys.stderr, flush=True)
    try:
        host = OrdaXBrowserHost(
            args.start_uri,
            args.profile_root,
            args.component_channel_bin,
            args.component_slot_root,
            args.cache_root,
            args.distribution_profile,
        )
    except NativeAppDataPortBootstrapError as exc:
        print(f"ordax-browser-host: App Data bootstrap failed closed: {exc}", file=sys.stderr, flush=True)
        return 3
    except Exception as exc:
        print(f"ordax-browser-host: startup failed: {exc}", file=sys.stderr, flush=True)
        return 1
    Gtk.main()
    if host.owner_forge is not None:
        host.owner_forge.stop()
        host.owner_chrome.stop()
    if host.owner_windows is not None:
        host.owner_windows.stop()
    if host.owner_games is not None:
        host.owner_games.stop()
    if host.surface_web_process_failed:
        return 4
    return 0


if __name__ == "__main__":
    raise SystemExit(main())