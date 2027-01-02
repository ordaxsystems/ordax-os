#!/usr/bin/env python3
"""Serve the checked-out OrdaX system and a narrow loopback-only native control API."""

from __future__ import annotations

import argparse
import ctypes
import errno
import fcntl
import glob
import hashlib
import ipaddress
import hmac
import json
import math
import mimetypes
import os
import platform
import re
import secrets
import selectors
import signal
import socket
import struct
import stat
import subprocess
import sys
import tempfile
import threading
import time
from functools import partial
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.error import HTTPError, URLError
from urllib.parse import parse_qs, quote, urlsplit
from urllib.request import Request, urlopen

_RUNTIME_DIR = os.path.dirname(os.path.abspath(__file__))
if _RUNTIME_DIR not in sys.path:
    sys.path.insert(0, _RUNTIME_DIR)

from native_request_boundary import (
    expected_surface_authority,
    opaque_signed_module_read_is_trusted,
    request_is_trusted,
)
from native_local_ai_bridge import (
    MAX_REQUEST_BYTES as MAX_LOCAL_AI_REQUEST_BYTES,
    NATIVE_LOCAL_AI_PREFIX,
    NativeLocalAiError,
    NativeLocalAiUpstreamError,
    PATHS as LOCAL_AI_BRIDGE_PATHS,
    forward_local_ai,
)
from native_account_gateway import NativeAccountGateway, NativeAccountGatewayError, verified_account_session_reply
from native_account_vault import AccountVaultError
import owner_ai
import owner_ask_files
import owner_ask_forge
import owner_ask_voice
import owner_brain
import owner_dev_apps
import owner_documents
import owner_external_disks
import native_resources
import owner_health
from native_component_slots import (
    COMPONENT_MODULE_PREFIX,
    ComponentSlotRequestError,
    ComponentSlotUnavailableError,
    ComponentSlotVerificationError,
    component_slot_reader_available,
    parse_component_module_path,
    read_component_runtime_file,
    resolve_component_slot,
)
from native_memory_endpoint import (
    MAX_MEMORY_REQUEST_BODY_BYTES,
    MemoryEndpointRequestError,
    read_memory_endpoint,
    write_memory_endpoint,
)
from native_project_endpoint import (
    MAX_PROJECT_REQUEST_BODY_BYTES,
    ProjectEndpointRequestError,
    mutate_project_endpoint,
    read_project_endpoint,
)
from native_memory_entitlement_proxy import (
    NativeMemoryEntitlementProxyError,
    read_native_memory_cloud_entitlement,
)
from native_hardware_inventory import read_hardware_inventory
from native_profile_component_inventory import read_profile_component_inventory
from native_profile_activation_state import read_profile_activation_state
from native_profile_activation_command import execute_profile_activation_command
from native_profile_content_context import read_active_profile_content_context
from native_profile_human_consent import ProfileHumanConsentAuthority
from native_profile_consent_presenter import ProfileHumanConsentCoordinator
from native_profile_consent_ipc import request_native_decision
from native_store_catalog import StoreCatalogError, read_native_store_catalog_snapshot
from native_store_catalog_acquisition import (
    StoreCatalogAcquisitionError,
    acquire_and_promote_store_catalog,
    normalize_catalog_base_origin,
)
from native_app_artifact_store import DEFAULT_ARTIFACT_ROOT
from native_app_artifact_acquisition import (
    AppArtifactAcquisitionError,
    acquire_lifecycle_plan_artifacts,
    normalize_https_base_origin,
)
from native_app_lifecycle_executor import (
    NativeAppLifecycleError,
    execute_offline_lifecycle_plan,
    validate_lifecycle_plan,
)
from display_outputs import DisplayOutputError, WaylandDisplayOutputProvider
from audio_outputs import AudioOutputError, PipeWirePulseOutputProvider
from native_app_data import DEFAULT_APP_DATA_ROOT, erase_app_data_for_app
from owner_local_apps import (
    MAX_EXTRACTED_BYTES as _MAX_LOCAL_INSTALL_BYTES,
    OwnerLocalAppError,
    app_bin_dirs,
    ensure_install_space,
    install_local_app_from_url,
    list_local_apps,
    local_app_mutation_lock,
    owner_path_with_local_apps,
    reap_interrupted_installs,
    uninstall_local_app,
    validate_internal_symlink_target,
)
from owner_state_backup import (
    export_owner_state,
    inspect_owner_state_backup,
    list_owner_backups,
    prune_owner_backups,
    restore_owner_state,
    suggested_backup_name,
)
from owner_notes_tasks import OwnerNotesError, handle_owner_notes_action, list_notes_tasks
from owner_calendar_contacts import (
    OwnerCalendarContactsError,
    apply_action as apply_calendar_contacts_action,
)
from owner_apps import OwnerApps, OwnerAppsError
from owner_devtools import OwnerDevtoolsError, dispatch_owner_devtools, resume_owner_ssh_server
from secure_boot_status import secure_boot_status
from owner_devices import (installer_plan, owner_devices, print_file, print_text, printer_add,
                           printer_cancel, printer_discover, printer_jobs,
                           scan_document, scanner_status, set_brightness)
from native_app_data_endpoint import AppDataEndpointRequestError, MAX_APP_DATA_REQUEST_BODY_BYTES
from http_byte_range import (
    RangeNotSatisfiableError,
    if_range_matches,
    parse_byte_range,
    strong_etag,
)
from owner_ocr import ocr_image, ocr_status
from owner_media_share import (
    LanShare,
    OwnerMediaError,
    ScreenRecorder,
    capture_screenshot,
    check_app_updates,
    media_inventory,
)
from system_clipboard import SystemClipboardError, WaylandSystemClipboard
from bluetooth_devices import BluetoothError, BluetoothProvider
from captive_portal import probe_captive_portal
from owner_power import (
    power_capabilities,
    request_hibernate as owner_request_hibernate,
    request_suspend as owner_request_suspend,
)
from owner_disk import clean_caches as owner_clean_caches
from owner_disk import disk_usage as owner_disk_usage
from owner_network_extras import (
    activate_wireguard,
    deactivate_wireguard,
    dns_status as owner_dns_status,
    import_wireguard_config,
    list_wireguard_configs,
    restore_dhcp_dns,
    set_custom_dns,
    validate_wireguard_config,
    wireguard_status,
)
from owner_proxy import clear_proxy, proxy_status, set_proxy
from owner_local_accounts import (
    OwnerLocalAccountError,
    create_account as owner_create_account,
    list_accounts as owner_list_accounts,
    remove_account as owner_remove_account,
    switch_account as owner_switch_account,
)
from owner_notifications import OwnerNotificationError, OwnerNotificationStore
from voice_conversation import VoiceError, voice_conversation
from owner_voice import status as voice_status, speak as voice_speak, transcribe as voice_transcribe
from owner_routines import load as routines_load, upsert as routines_upsert, delete as routines_delete, run_due as routines_run_due, history as routines_history

SESSION_PATH = "/__ordax/native/session"
POWER_PATH = "/__ordax/native/power"
UPDATE_PATH = "/__ordax/native/update"
UPDATE_CHECK_PATH = "/__ordax/native/update-check"
UPDATE_MANUAL_REQUEST_FILE = "/run/ordax-update/manual-check-request"
UPDATE_TOKEN_HEADER = "X-OrdaX-Update-Token"
HEALTH_PATH = "/__ordax/native/health"
SURFACE_HEARTBEAT_PATH = "/__ordax/native/surface-heartbeat"
CLIENT_DIAGNOSTIC_PATH = "/__ordax/native/client-diagnostic"
PREFERENCES_PATH = "/__ordax/native/preferences"
SPACE_SELECTION_PATH = "/__ordax/native/space-selection"
MAX_SPACE_SELECTION_BODY = 1024
KEYBOARD_LAYOUT_PATH = "/__ordax/native/keyboard-layout"
KEYBOARD_LAYOUT_APPLY_PATH = "/__ordax/native/keyboard-layout/apply"
KEYBOARD_SESSION_RESTART_REQUEST = "/run/ordax-surface/keyboard-session-restart-request"
FIRST_RUN_PATH = "/__ordax/native/first-run"
FIRST_RUN_CURSOR_PATH = "/__ordax/native/first-run-cursor"
DEVICE_PROFILE_PATH = "/__ordax/native/device-profile"
LOCAL_SESSION_PATH = "/__ordax/native/local-session"
MEMORY_PATH = "/__ordax/native/intelligence-memory"
PROJECT_STATE_PATH = "/__ordax/native/project-state"
COMPONENT_STATE_PATH = "/__ordax/native/component-state"
PROFILE_COMPONENT_INVENTORY_PATH = "/__ordax/native/profile-component-inventory"
PROFILE_ACTIVATION_STATE_PATH = "/__ordax/native/profile-activation-state"
PROFILE_CONTENT_CONTEXT_PATH = "/__ordax/native/profile-content-context"
PROFILE_CONTENT_CONTEXT_CAPABILITY_PATH = "/__ordax/native/profile-content-context-capability"
PROFILE_ACTIVATION_COMMAND_PATH = "/__ordax/native/profile-activation-command"
SYNC_STATE_PATH = "/__ordax/native/sync-state"
SYNC_CHECKPOINT_PATH = "/__ordax/native/sync-checkpoint"
ACCOUNT_SESSION_PATH = "/auth/session"
PRODUCT_CONNECTOR_SETTINGS_PATH = "/__ordax/native/product-connector"
MAX_PRODUCT_CONNECTOR_SETTINGS_BODY = 128
ACCOUNT_REGISTRATION_POLICY_PATH = "/auth/registration-policy"
ACCOUNT_LOGIN_PATH = "/auth/login"
ACCOUNT_REGISTER_PATH = "/auth/register"
ACCOUNT_LOGOUT_PATH = "/auth/logout"
ACCOUNT_CLOSE_PATH = "/account/close"
ACCOUNT_EXPORT_PATH = "/account/export"
ACCOUNT_SPACES_PATH = "/account/spaces"
ACCOUNT_MEMORY_ENTITLEMENT_PATH = "/account/entitlements/memory-cloud"
ACCOUNT_SYNC_OBJECTS_PATH = "/sync/objects"
ACCOUNT_SYNC_SNAPSHOT_PATH = "/sync/snapshot"
ACCOUNT_SYNC_CHANGES_PATH = "/sync/changes"
ACCOUNT_SYNC_MUTATE_PATH = "/sync/mutate"
NETWORK_MESSAGE_SEND_PATH = "/network/v2/messages/send"
DIAGNOSTIC_JOURNAL_PATH = "/__ordax/native/diagnostic-journal"
FILES_PATH = "/__ordax/native/files"
TRASH_PATH = "/__ordax/native/trash"
FILE_CONTENT_PATH = "/__ordax/native/file-content"
FILE_EXPORT_PATH = "/__ordax/native/file-export"
IMAGE_PREVIEW_PATH = "/__ordax/native/image-preview"
MEDIA_PREVIEW_PATH = "/__ordax/native/media-preview"
DOCUMENT_PREVIEW_PATH = "/__ordax/native/document-preview"
FILE_IMPORT_PATH = "/__ordax/native/file-import"

# All native user-file HTTP operations use the same host-owned local-session
# admission. Mutations hold the lock through completion; reads/streams are
# admitted under it, then write in chunks that abort the moment the session
# locks, so a slow media client can neither delay locking nor keep receiving
# private bytes after it. This closes the locked-Surface direct-fetch bypass
# without a second filesystem service or pretending same-origin isolation.
USER_FILE_PATHS = frozenset({
    FILES_PATH, TRASH_PATH, FILE_CONTENT_PATH, FILE_EXPORT_PATH,
    IMAGE_PREVIEW_PATH, MEDIA_PREVIEW_PATH, DOCUMENT_PREVIEW_PATH,
    FILE_IMPORT_PATH, owner_external_disks.PATH, owner_dev_apps.FILE_PATH, owner_documents.PATH, *(owner_dev_apps.DATA_PATH + app for app in owner_dev_apps.DATA_APPS),
})
METRICS_PATH = "/__ordax/native/metrics"
RECOVERY_STATUS_PATH = "/__ordax/native/recovery-status"
POWER_STATUS_PATH = "/__ordax/native/power-status"
HARDWARE_INVENTORY_PATH = "/__ordax/native/hardware-inventory"
NETWORK_STATUS_PATH = "/__ordax/native/network-status"
NETWORK_MANAGEMENT_PATH = "/__ordax/native/network-management"
DISPLAY_OUTPUTS_PATH = "/__ordax/native/display-outputs"
AUDIO_OUTPUTS_PATH = "/__ordax/native/audio-outputs"
UPDATE_HISTORY_PATH = "/__ordax/native/update-history"
COMPONENT_RUNTIME_PATH = "/__ordax/native/component-runtime"
STORE_CATALOG_PATH = "/__ordax/native/store-catalog"
STORE_LIFECYCLE_PATH = "/__ordax/native/store-lifecycle"
STORE_LOCAL_INSTALL_PATH = "/__ordax/native/store-local-install"
STORE_LOCAL_APPS_PATH = "/__ordax/native/store-local-apps"
STORE_LOCAL_UNINSTALL_PATH = "/__ordax/native/store-local-uninstall"
STORE_ERASE_APP_DATA_PATH = "/__ordax/native/store-erase-app-data"
OWNER_BACKUP_PATH = "/__ordax/native/owner-backup"
SYSTEM_CLIPBOARD_PATH = "/__ordax/native/clipboard"
TERMINAL_PATH = "/__ordax/native/terminal"
DEVTOOLS_PATH = "/__ordax/native/devtools"
MAX_DEVTOOLS_BODY = 2 * 1024 * 1024
VOICE_CONVERSATION_PATH = "/__ordax/native/voice-conversation"
OWNER_VOICE_PATH = "/__ordax/native/voice"
OWNER_ROUTINES_PATH = "/__ordax/native/routines"
SECURE_BOOT_PATH = "/__ordax/native/secure-boot"
OWNER_DEVICES_PATH = "/__ordax/native/owner-devices"
OWNER_PRINTER_PATH = "/__ordax/native/owner-printer"
OWNER_BRIGHTNESS_PATH = "/__ordax/native/owner-brightness"
OWNER_SCANNER_PATH = "/__ordax/native/owner-scanner"
OWNER_OCR_PATH = "/__ordax/native/owner-ocr"
OWNER_INSTALLER_PLAN_PATH = "/__ordax/native/owner-installer-plan"
OWNER_MEDIA_PATH = "/__ordax/native/owner-media"
BLUETOOTH_PATH = "/__ordax/native/bluetooth"
CAPTIVE_PORTAL_PATH = "/__ordax/native/captive-portal"
POWER_CAPABILITIES_PATH = "/__ordax/native/power-capabilities"
OWNER_DISK_PATH = "/__ordax/native/owner-disk"
OWNER_DNS_PATH = "/__ordax/native/owner-dns"
OWNER_PROXY_PATH = "/__ordax/native/owner-proxy"
OWNER_WIREGUARD_PATH = "/__ordax/native/owner-wireguard"
OWNER_LOCAL_ACCOUNTS_PATH = "/__ordax/native/owner-local-accounts"
OWNER_NOTIFICATIONS_PATH = "/__ordax/native/owner-notifications"
CALENDAR_CONTACTS_PATH = "/__ordax/native/calendar-contacts"
OWNER_NOTES_PATH = "/__ordax/native/owner-notes"
MAX_OWNER_NOTES_BODY = 512 * 1024
OWNER_APPS_PATH = "/__ordax/native/owner-apps"
OWNER_APPS_FILE_PATH = "/__ordax/native/owner-apps-file"
# Essential security, no product barrier: while the owner has locked the
# local session, sensitive owner APIs are closed (423). Unlocked (or no
# credential configured, the default owner-direct boot) they stay direct,
# with no password/token ceremony added. Unlock, health, static assets,
# network status and lock-screen basics are deliberately not in these sets.
# Endpoints added after this guard (notes/calendar/apps/devtools/voice/
# routines) are listed too, so the lock does not leak through them.
LOCKED_SENSITIVE_GET_PATHS = frozenset({
    MEMORY_PATH, DIAGNOSTIC_JOURNAL_PATH, STORE_LOCAL_APPS_PATH,
    SYSTEM_CLIPBOARD_PATH, OWNER_DEVICES_PATH, OWNER_MEDIA_PATH,
    BLUETOOTH_PATH, OWNER_DISK_PATH, OWNER_DNS_PATH, OWNER_PROXY_PATH,
    OWNER_WIREGUARD_PATH,
    OWNER_LOCAL_ACCOUNTS_PATH, OWNER_NOTIFICATIONS_PATH,
    NETWORK_MANAGEMENT_PATH, DISPLAY_OUTPUTS_PATH, AUDIO_OUTPUTS_PATH,
    CALENDAR_CONTACTS_PATH, OWNER_NOTES_PATH, OWNER_APPS_FILE_PATH,
    SYNC_STATE_PATH, SYNC_CHECKPOINT_PATH, PROJECT_STATE_PATH,
})
LOCKED_SENSITIVE_POST_PATHS = frozenset({
    UPDATE_CHECK_PATH, PRODUCT_CONNECTOR_SETTINGS_PATH,
    STORE_LOCAL_INSTALL_PATH, STORE_LOCAL_UNINSTALL_PATH, STORE_ERASE_APP_DATA_PATH,
    STORE_LIFECYCLE_PATH,
    OWNER_BACKUP_PATH, SYSTEM_CLIPBOARD_PATH, TERMINAL_PATH,
    OWNER_PRINTER_PATH, OWNER_BRIGHTNESS_PATH, OWNER_SCANNER_PATH, OWNER_OCR_PATH, OWNER_INSTALLER_PLAN_PATH,
    OWNER_MEDIA_PATH, BLUETOOTH_PATH, OWNER_DISK_PATH, OWNER_DNS_PATH,
    OWNER_PROXY_PATH, OWNER_WIREGUARD_PATH, OWNER_LOCAL_ACCOUNTS_PATH,
    OWNER_NOTIFICATIONS_PATH, PROFILE_ACTIVATION_COMMAND_PATH,
    DISPLAY_OUTPUTS_PATH,
    AUDIO_OUTPUTS_PATH, DEVTOOLS_PATH, OWNER_NOTES_PATH,
    CALENDAR_CONTACTS_PATH, OWNER_APPS_PATH, VOICE_CONVERSATION_PATH,
    OWNER_VOICE_PATH, OWNER_ROUTINES_PATH,
    owner_brain.PATH, owner_brain.SETUP_PATH, owner_ask_voice.PATH, owner_ask_files.PATH, owner_ask_forge.PATH,
    SYNC_STATE_PATH, SYNC_CHECKPOINT_PATH, PROJECT_STATE_PATH,
    MEMORY_PATH, DIAGNOSTIC_JOURNAL_PATH, NETWORK_MANAGEMENT_PATH,
})
# Owner subject derives from the seeded stick key hash, never the raw key.
# Host-side path first, then the same file seen from the runtime chroot.
OWNER_MCP_KEY_FILES = ("/state/ordax/mcp/key", "/ordax/state/ordax/mcp/key")
OWNER_CHECKOUT_ROOTS = ("/workspace/ordax", "/ordax/workspace/ordax")
OWNER_STATE_ROOTS = ("/state", "/ordax/state")
OWNER_LOCAL_INSTALL_WARNING = (
    "Instalação local sem verificação de assinatura do catálogo."
)
MAX_STORE_LOCAL_INSTALL_BODY = 8192
# Single source for the local-install bound (owner_local_apps): 2 GiB cap
# plus a free-space reserve, shared by directory and URL installs.
MAX_LOCAL_INSTALL_BYTES = _MAX_LOCAL_INSTALL_BYTES
_LOCAL_APP_ID_RE = re.compile(r"^[a-z][a-z0-9-]{0,63}$")
DEFAULT_COMPONENT_CHANNEL_BIN = "/srv/ordax-system/bin/ordax-runtime-component-channel"
DEFAULT_COMPONENT_TRUST_PATH = "/srv/ordax-system/trust/runtime-components-ed25519.json"
DEFAULT_COMPONENT_SLOT_ROOT = "/var/lib/ordax/components"
DEFAULT_STORE_CATALOG_ENVELOPE_PATH = "/var/lib/ordax/store/catalog-envelope.json"
DEFAULT_STORE_CATALOG_WATERMARK_PATH = "/var/lib/ordax/store/catalog-watermark.json"
# Offline catalog policy: a verified last-known-good envelope is served
# immediately and revalidated in the background at most once per TTL; a
# failed refresh backs off instead of re-blocking every Store open on the
# network. Only a device with no local catalog at all waits for the network,
# and then only inside the Surface adapter's 5s read deadline.
STORE_CATALOG_REFRESH_TTL_SECONDS = 300
STORE_CATALOG_REFRESH_FAILURE_BACKOFF_SECONDS = 60
STORE_CATALOG_FIRST_FETCH_TIMEOUT_SECONDS = 4
DEFAULT_STORE_ARTIFACT_ROOT = DEFAULT_ARTIFACT_ROOT
UPDATE_STATE_FILE = "/run/ordax-update/state.json"
REMOTE_CHECK_RECEIPT_FILE = "/var/lib/ordax/remote-check-last.tsv"
OWNER_USB_POWER_RECEIPTS = "/srv/ordax-power-receipts"
HEALTH_STATE_FILE = "/run/ordax-update/healthy-sha"
# Boot timing record (ordax.boot-timing/1) persisted by the dev
# image's initramfs/dev-init chain; the native runtime is chrooted,
# so the same state dir appears under both views (cf.
# OWNER_MCP_KEY_FILES).
BOOT_TIMING_FILES = ("/state/ordax/boot-timing.tsv",
                     "/ordax/state/ordax/boot-timing.tsv")
PREFERENCES_FILE = "/var/lib/ordax/preferences.json"
SPACE_SELECTION_FILE = "/var/lib/ordax/space-selection.json"
KEYBOARD_LAYOUT_FILE = "/var/lib/ordax/keyboard-layout"
FIRST_RUN_FILE = "/var/lib/ordax/first-run.json"
FIRST_RUN_CURSOR_FILE = "/var/lib/ordax/first-run-cursor.json"
FIRST_RUN_CURSOR_STEPS = frozenset(("welcome", "regional", "network", "security", "account"))
# Later/legacy steps a previous journey may have checkpointed. They are
# never writable, but reading one resumes at account (the contract's
# safeFirstRunResumeStep rule) instead of discarding progress to welcome.
FIRST_RUN_CURSOR_LATER_STEPS = frozenset(("spaces", "aura", "ready", "privacy", "name"))
# Threaded native host: serialize OOBE completion checks with persistent writes.
_FIRST_RUN_WRITE_LOCK = threading.Lock()
DEVICE_PROFILE_FILE = "/var/lib/ordax/device-profile.json"
LOCAL_SESSION_CREDENTIAL_FILE = "/var/lib/ordax/local-session-credential.json"
COMPONENT_STATE_FILE = "/var/lib/ordax/component-state.json"
SYNC_STATE_FILE = "/var/lib/ordax/sync-state.json"
SYNC_CHECKPOINT_FILE = "/var/lib/ordax/sync-checkpoint.json"
ACCOUNT_SESSION_FILE = "/var/lib/ordax/account/session.json"
ACCOUNT_VAULT_FILE = "/var/lib/ordax/account/session.vault"
DIAGNOSTIC_JOURNAL_FILE = "/var/lib/ordax/diagnostic-journal.json"
UPDATE_HISTORY_FILE = "/var/lib/ordax/update-history.tsv"
RELEASE_HISTORY_FILE = "/var/lib/ordax/release-history.tsv"
SURFACE_HEARTBEAT_FILE = "/run/ordax-update/surface-heartbeat.json"
CLIENT_DIAGNOSTIC_FILE = "/var/lib/ordax/client-diagnostic.json"
TELEMETRY_DEVICE_ID_FILE = "/var/lib/ordax/telemetry-device-id"
RESCUE_STATUS_FILE = "/var/lib/ordax/rescue-status.json"
BOOT_ID_FILE = "/run/ordax-update/base-boot-id"
TOKEN_HEADER = "X-OrdaX-Power-Token"
NETWORK_TOKEN_HEADER = "X-OrdaX-Network-Token"
DISPLAY_OUTPUTS_TOKEN_HEADER = "X-OrdaX-Display-Token"
AUDIO_OUTPUTS_TOKEN_HEADER = "X-OrdaX-Audio-Token"
PROFILE_ACTIVATION_TOKEN_HEADER = "X-OrdaX-Profile-Activation-Token"
DIAGNOSTIC_TOKEN_HEADER = "X-OrdaX-Diagnostic-Token"
HEALTH_TOKEN_HEADER = "X-OrdaX-Health-Token"
MAX_CONTROL_BODY = 512
MAX_STORE_LIFECYCLE_BODY = 16 * 1024
MAX_NETWORK_ACTION_BODY = 1024
MAX_DISPLAY_OUTPUT_ACTION_BODY = 512
MAX_AUDIO_OUTPUT_ACTION_BODY = 512
MAX_NETWORK_SCAN_BYTES = 512 * 1024
MAX_NETWORKS = 32
MAX_PROFILE_ACTIVATION_COMMAND_BODY = 64 * 1024
MAX_SURFACE_HEARTBEAT_BODY = 512
MAX_CLIENT_DIAGNOSTIC_BODY = 512
MAX_PREFERENCE_BODY = 8192
MAX_KEYBOARD_LAYOUT_BODY = 128
MAX_FIRST_RUN_BODY = 2048
MAX_DEVICE_PROFILE_BODY = 1024
MAX_LOCAL_SESSION_BODY = 1024
MAX_LOCAL_SESSION_CREDENTIAL_BYTES = 1024
LOCAL_SESSION_SECRET_MIN_CHARS = 6
LOCAL_SESSION_SECRET_MAX_CHARS = 128
LOCAL_SESSION_SCRYPT_N = 1 << 15
LOCAL_SESSION_SCRYPT_R = 8
LOCAL_SESSION_SCRYPT_P = 1
LOCAL_SESSION_SCRYPT_DKLEN = 32
LOCAL_SESSION_SCRYPT_MAXMEM = 64 * 1024 * 1024
MAX_COMPONENT_STATE_PAYLOAD = 256 * 1024
MAX_COMPONENT_STATE_BODY = 6 * MAX_COMPONENT_STATE_PAYLOAD + 1024
MAX_SYNC_STATE_PAYLOAD = 65536
MAX_SYNC_STATE_BODY = 393216
MAX_SYNC_CHECKPOINT_BODY = 8192
MAX_ACCOUNT_CREDENTIAL_BODY = 4096
MAX_ACCOUNT_SYNC_BODY = 65536
MAX_NETWORK_MESSAGE_BODY = 24 * 1024
MAX_DIAGNOSTIC_JOURNAL_PAYLOAD = 4 * 1024 * 1024
MAX_DIAGNOSTIC_JOURNAL_BODY = 6 * MAX_DIAGNOSTIC_JOURNAL_PAYLOAD + 1024
MAX_FILE_ACTION_BODY = 2048
MAX_FILE_ENTRIES = 1000
MAX_TRASH_INFO_BYTES = 4096
TRASH_ROOT_NAME = ".ordax-trash"
TRASH_FILES_NAME = "files"
TRASH_INFO_NAME = "info"
TRASH_ID_RE = re.compile(r"^[0-9a-f]{32}$")
MAX_TEXT_FILE_BYTES = 256 * 1024
MAX_FILE_COPY_BYTES = 64 * 1024 * 1024
MAX_FILE_EXPORT_BYTES = 64 * 1024 * 1024
MAX_IMAGE_PREVIEW_BYTES = 8 * 1024 * 1024
MAX_MEDIA_PREVIEW_BYTES = 64 * 1024 * 1024
SESSION_STREAM_CHUNK_BYTES = 64 * 1024
MAX_DOCUMENT_PREVIEW_BYTES = 32 * 1024 * 1024
MAX_FILE_IMPORT_BYTES = 64 * 1024 * 1024
IMAGE_PREVIEW_TYPES = {
    ".avif": "image/avif",
    ".bmp": "image/bmp",
    ".gif": "image/gif",
    ".jpeg": "image/jpeg",
    ".jpg": "image/jpeg",
    ".png": "image/png",
    ".webp": "image/webp",
}
DOCUMENT_PREVIEW_TYPES = {".pdf": "application/pdf"}
MEDIA_PREVIEW_TYPES = {
    ".aac": "audio/aac",
    ".flac": "audio/flac",
    ".m4a": "audio/mp4",
    ".mp3": "audio/mpeg",
    ".oga": "audio/ogg",
    ".ogg": "audio/ogg",
    ".wav": "audio/wav",
    ".m4v": "video/mp4",
    ".mp4": "video/mp4",
    ".ogv": "video/ogg",
    ".webm": "video/webm",
}
MAX_UPDATE_HISTORY_BYTES = 256 * 1024
MAX_RELEASE_HISTORY_ENTRIES = 80
MAX_APPLICATION_HISTORY_ENTRIES = 200
STANDARD_USER_DIRECTORIES = ("Documentos", "Imagens", "Downloads")
PREFERENCE_ID_RE = re.compile(r"^[a-z][a-z0-9]*(?:[.-][a-z0-9]+)*$")
def _first_run_time_zones() -> frozenset:
    # Mirror of the JS single source (Intl.supportedValuesOf("timeZone")
    # plus UTC): the platform IANA database, never a hardcoded subset.
    # The Brazilian zones and UTC stay valid even without tzdata.
    zones = {
        "America/Bahia",
        "America/Sao_Paulo",
        "America/Manaus",
        "America/Rio_Branco",
        "America/Noronha",
        "UTC",
    }
    try:
        from zoneinfo import available_timezones

        zones.update(available_timezones())
    except Exception:
        pass
    return frozenset(zones)


FIRST_RUN_TIME_ZONES = _first_run_time_zones()
FIRST_RUN_ACCOUNT_MODES = frozenset(("local-only", "identity"))
FIRST_RUN_LOCALES = frozenset(("pt-BR", "en-US", "es-ES", "de-DE", "fr-FR"))
KEYBOARD_LAYOUT_IDS = ("br-abnt2", "us")
KEYBOARD_LAYOUT_ID_SET = frozenset(KEYBOARD_LAYOUT_IDS)
DEFAULT_KEYBOARD_LAYOUT_ID = "br-abnt2"
NETWORK_INTERFACE_RE = re.compile(r"^[A-Za-z0-9_.:-]{1,32}$")
CLIENT_DIAGNOSTIC_STAGE_RE = re.compile(r"^[a-z][a-z0-9.-]{0,63}$")
CLIENT_DIAGNOSTIC_NAME_RE = re.compile(r"^[A-Za-z][A-Za-z0-9]{0,63}$")
CLIENT_DIAGNOSTIC_SOURCE_RE = re.compile(r"^[A-Za-z0-9_.-]+\.mjs:[1-9][0-9]{0,5}:[1-9][0-9]{0,5}$")
POWER_ACTIONS = ("restart", "shutdown")
DEFAULT_POWER_REQUEST_PATH = "/run/ordax-surface/power-request"
DEFAULT_NETWORK_SESSION_DIR = "/run/ordax-surface"
SURFACE_HOST_RECOVERY_GENERATION = 1
RENAME_NOREPLACE = 1
_SYS_RENAMEAT2_X86_64 = 316


def read_small_text(path: str, max_chars: int = 4096) -> str:
    try:
        with open(path, "r", encoding="utf-8") as handle:
            return handle.read(max_chars).strip()
    except (OSError, UnicodeError):
        return ""


def read_owner_mcp_key(key_files=OWNER_MCP_KEY_FILES) -> bytes | None:
    """Seeded owner key bytes, or None; never logged or returned to clients."""
    for key_file in key_files:
        try:
            with open(key_file, "rb") as handle:
                key = handle.read(4096).strip()
        except OSError:
            continue
        if key:
            return key
    return None


def owner_subject_id(key_files=OWNER_MCP_KEY_FILES) -> str | None:
    """Stable owner subject from the seeded key hash; raw key never leaves."""
    key = read_owner_mcp_key(key_files)
    if key is None:
        return None
    digest = hashlib.sha256(key).hexdigest()
    return f"owner-{digest[:32]}"


# Lock recovery code: domain-separated HMAC of the seeded owner key, so the
# public ownerSubjectId hash can never be replayed as the recovery code.
# Whoever holds the key (owner/coordinator) derives the 24-hex code grouped
# as xxxx-xxxx-xxxx-xxxx-xxxx-xxxx; the host only compares digests.
OWNER_RECOVERY_HMAC_MESSAGE = b"ordax-local-session-recovery-v1"


def verify_owner_recovery_code(secret, key_files=OWNER_MCP_KEY_FILES) -> bool:
    """True only for the recovery code derived from the seeded owner key."""
    if not isinstance(secret, str):
        return False
    candidate = re.sub(r"[\s-]", "", secret).lower()
    if re.fullmatch(r"[0-9a-f]{24}", candidate) is None:
        return False
    key = read_owner_mcp_key(key_files)
    if key is None:
        return False
    expected = hmac.new(
        key, OWNER_RECOVERY_HMAC_MESSAGE, hashlib.sha256
    ).hexdigest()[:24]
    return hmac.compare_digest(candidate, expected)


class LocalInstallError(ValueError):
    def __init__(self, reason: str, status: int = 400):
        super().__init__(reason)
        self.reason = reason
        self.status = status


def _within_roots(path: Path, roots) -> bool:
    resolved = path.resolve()
    for root in roots:
        try:
            resolved.relative_to(Path(root).resolve())
            return True
        except ValueError:
            continue
    return False


def open_owner_apps_file(raw_path, roots):
    """Open an owner-apps media file for Range streaming, or None.

    The Surface player points straight at this endpoint (no blob download):
    the host must stream from an fd in bounded chunks and answer 206, or
    seek re-downloads the whole file and a large film blows host RAM via
    read_bytes().  Confinement is re-checked on the opened fd itself so a
    path swapped between resolve and open cannot escape the media roots.
    Caller owns and closes the fd.
    """
    if not raw_path:
        return None
    target = Path(raw_path).resolve()
    if not _within_roots(target, tuple(roots)):
        return None
    try:
        descriptor = os.open(
            target,
            os.O_RDONLY | getattr(os, "O_NOFOLLOW", 0)
            | getattr(os, "O_CLOEXEC", 0),
        )
    except OSError:
        return None
    try:
        metadata = os.fstat(descriptor)
        if not stat.S_ISREG(metadata.st_mode):
            os.close(descriptor)
            return None
        try:
            opened = Path(os.readlink(f"/proc/self/fd/{descriptor}"))
        except OSError:
            opened = target
        if not _within_roots(opened, tuple(roots)):
            os.close(descriptor)
            return None
    except BaseException:
        os.close(descriptor)
        raise
    mime = mimetypes.guess_type(target.name)[0] or "application/octet-stream"
    return mime, descriptor, metadata.st_size, strong_etag(metadata)

def resolve_local_install_source(source, *, checkout_roots, state_roots):
    """Return (app_id_hint, source_dir) or raise LocalInstallError."""
    if not isinstance(source, str) or not source.strip() or len(source) > 2048:
        raise LocalInstallError("local-install-source-invalid")
    value = source.strip()
    if value.lower().startswith(("http://", "https://")):
        raise LocalInstallError("local-install-url-unsupported")
    if value.startswith("checkout:"):
        relative = value[len("checkout:"):]
        parts = relative.split("/")
        if len(parts) != 3 or parts[:2] != ["system", "apps"] or not _LOCAL_APP_ID_RE.fullmatch(parts[2]):
            raise LocalInstallError("local-install-source-invalid")
        for root in checkout_roots:
            candidate = Path(root) / relative
            if candidate.is_dir() and _within_roots(candidate, checkout_roots):
                return parts[2], candidate.resolve()
        raise LocalInstallError("local-install-source-not-found", 404)
    candidate = Path(value)
    if not candidate.is_absolute():
        raise LocalInstallError("local-install-source-invalid")
    if not candidate.exists():
        raise LocalInstallError("local-install-source-not-found", 404)
    if not _within_roots(candidate, tuple(checkout_roots) + tuple(state_roots)):
        raise LocalInstallError("local-install-source-outside-allowed-roots", 403)
    if not candidate.is_dir():
        raise LocalInstallError("local-install-source-not-a-directory")
    return candidate.resolve().name, candidate.resolve()



def _owner_state_root(server=None):
    roots = getattr(server, "owner_state_roots", OWNER_STATE_ROOTS) if server else OWNER_STATE_ROOTS
    for root in roots:
        if Path(root).is_dir():
            return Path(root)
    return Path(roots[0])


TERMINAL_OUTPUT_LIMIT = 65536
TERMINAL_OUTPUT_TRUNCATED_MARKER = "[saída truncada: o início foi omitido]\n"
_TERMINAL_OUTPUT_LIMIT = TERMINAL_OUTPUT_LIMIT
_TERMINAL_PROCESSES = {}
_TERMINAL_PROCESSES_LOCK = threading.Lock()
_TERMINAL_INTERRUPTED = set()
_TERMINAL_SESSION_ID_RE = re.compile(r"[\w-]{1,64}")


def _terminal_session_cwd(server, session, state_root):
    """Current directory of one terminal session, as a string.

    The legacy session (session None) keeps its historical home: the
    ``owner_terminal_cwd`` server attribute. Named sessions (one per
    terminal tab) live in the ``owner_terminal_cwds`` dict, so a `cd`
    in one tab is invisible to the others. A stored directory that
    vanished honestly falls back to the state root."""
    if session is None:
        cwd = getattr(server, "owner_terminal_cwd", None)
    else:
        cwds = getattr(server, "owner_terminal_cwds", None)
        cwd = cwds.get(session) if isinstance(cwds, dict) else None
    if not cwd or not Path(cwd).is_dir():
        return str(state_root)
    return str(cwd)


def _terminal_session_remember(server, session, cwd):
    """Store where a session ended up after a command."""
    if session is None:
        server.owner_terminal_cwd = cwd
        return
    cwds = getattr(server, "owner_terminal_cwds", None)
    if not isinstance(cwds, dict):
        cwds = {}
        server.owner_terminal_cwds = cwds
    cwds[session] = cwd


def _terminal_session_close(server, session):
    """Forget one session's stored directory (its tab closed).

    The legacy session has no stored home beyond the attribute itself;
    deleting it resets the session to the state root, exactly like a
    fresh host start."""
    if session is None:
        if hasattr(server, "owner_terminal_cwd"):
            del server.owner_terminal_cwd
        return
    cwds = getattr(server, "owner_terminal_cwds", None)
    if isinstance(cwds, dict):
        cwds.pop(session, None)



# The owner terminal is a plain-text log (the UI renders the result with
# textContent into a <pre>), not a tty emulator: nobody downstream renders
# terminal control language. Escape sequences a program emits anyway
# (forced color, OSC hyperlinks/titles, cursor movement) would reach the
# owner as literal garbage like "[1;31m", and a bare "\r" (progress bars
# rewriting their line) has no overwrite semantics in a text log. The host
# owns the result, so the host translates: escape sequences are removed,
# each line keeps only the text after its last "\r" (what a real terminal
# would leave visible), and remaining C0 controls other than "\n"/"\t"
# are dropped. Text itself is never altered.
_TERMINAL_ESCAPE_RE = re.compile(
    r"\x1b(?:"
    r"\[[0-?]*[ -/]*[@-~]"                    # CSI (SGR, cursor, erase…)
    r"|\][^\x07\x1b]*(?:\x07|\x1b\\)"         # OSC (hyperlink, title…)
    r"|[PX^_][^\x1b]*\x1b\\"                  # DCS/SOS/PM/APC strings
    r"|[()#][0-~]"                            # charset designate etc.
    r"|[@-Z\\-_]"                             # single-character escapes
    r")|\x1b\[[0-?]*[ -/]*$"                  # CSI truncated at the end
    r"|\x1b"                                  # lone trailing ESC
)
_TERMINAL_CONTROL_RE = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f]")


def _plain_terminal_output(text):
    """Translate raw command output into the plain text the log shows."""
    text = _TERMINAL_ESCAPE_RE.sub("", text)
    lines = [
        line.rsplit("\r", 1)[-1] if "\r" in line else line
        for line in text.split("\n")
    ]
    return _TERMINAL_CONTROL_RE.sub("", "\n".join(lines))


def _decode_terminal_output(data):
    """Decode one captured terminal stream without destroying accents.

    The shell locale is UTF-8 (see the terminal env), but the bytes a
    command prints are not guaranteed UTF-8: file names created on
    Windows/exFAT media, legacy tools and old logs routinely emit
    Latin-1/Windows-1252 bytes, and decoding those as UTF-8 with
    ``replace`` turned every accented byte into U+FFFD — the owner read
    "manuten��o" and the information was gone. Decode line by line:
    a line that is valid UTF-8 stays exact UTF-8; a line that is not
    falls back to Windows-1252 (the superset legacy tools actually
    emit), whose only undecodable bytes still become U+FFFD. A leading
    UTF-8 BOM (Windows-born tools) is stripped, never shown. The
    65536-character tail cap is applied after decoding, as before.
    """
    if not data:
        return ""
    lines = []
    for chunk in data.split(b"\n"):
        try:
            lines.append(chunk.decode("utf-8"))
        except UnicodeDecodeError:
            lines.append(chunk.decode("cp1252", "replace"))
    text = "\n".join(lines)
    if text.startswith("\ufeff"):
        text = text[1:]
    return text[-TERMINAL_OUTPUT_LIMIT:]


def _terminal_output_tail(text, limit=TERMINAL_OUTPUT_LIMIT):
    """Tail of a terminal result, cut only on a line boundary.

    The per-result cap keeps the most recent output, but a raw slice
    starts in the middle of a line: the fragment reads as a whole first
    line and nothing says the beginning was dropped. When the text fits,
    it is returned untouched; when it does not, the partial first line
    of the tail is dropped whole and the truncation marker takes its
    place, inside the same limit. A single line longer than the limit
    has no boundary to cut on, so its raw tail follows the marker.
    """
    if len(text) <= limit:
        return text
    marker = TERMINAL_OUTPUT_TRUNCATED_MARKER
    tail = text[-(limit - len(marker)):]
    first_break = tail.find("\n")
    if first_break >= 0:
        tail = tail[first_break + 1:]
    return marker + tail


def _terminal_signal_name(returncode):
    """Name of the signal that killed a terminal command, or None.

    subprocess reports signal death as a negative returncode (``-N``);
    shells report the same death as exit ``128 + N``. Returning the raw
    negative number as ``exitCode`` hands the owner a code that does not
    exist and hides the difference between a crash (SIGSEGV), an OOM
    kill (SIGKILL) and a shutdown or external stop (SIGTERM).
    """
    if not isinstance(returncode, int) or isinstance(returncode, bool) \
            or returncode >= 0:
        return None
    try:
        return signal.Signals(-returncode).name
    except ValueError:
        return f"SIG{-returncode}"


def _terminal_result_stream(data, total):
    """One result stream: decode, plain-translate, tail on a line boundary."""
    text = _plain_terminal_output(_decode_terminal_output(data))
    if total > _TERMINAL_OUTPUT_LIMIT:
        # The streaming tail already cut the stream at the byte cap, so
        # the decoded text fits the limit while its first line is a
        # fragment: run the tail helper over a sentinel-prefixed copy so
        # the fragment is dropped whole and the marker takes its place.
        text = _terminal_output_tail("\n" + text)
    return text


TERMINAL_LIST_LIMIT = 512


def _entry_is_dir(entry):
    try:
        return entry.is_dir()
    except OSError:
        return False


def list_owner_terminal_directory(path=None, *, cwd=None):
    """List one directory for the terminal UI's Tab completion.

    The terminal executes commands but, until this, nothing could list
    a directory: the UI completed only words the session had already
    typed, so a real file name the owner had never typed could never be
    completed — on a broken-keyboard notebook, long paths meant typing
    every character on the OSK. A relative ``path`` resolves against
    the session ``cwd`` (the same directory the next command starts
    in); an absolute path is taken as given. The terminal already runs
    arbitrary owner commands, so listing is not a new authority: it
    only names entries, never reads file contents. Missing or
    not-a-directory targets fail named, and the result is capped with
    an honest ``truncated`` flag instead of an unbounded listing.
    """
    if path is not None and (not isinstance(path, str) or len(path) > 4096):
        raise ValueError("terminal-list-path-invalid")
    base = Path(cwd) if cwd and Path(cwd).is_dir() else None
    if path:
        target = Path(path)
        if not target.is_absolute():
            if base is None:
                raise ValueError("terminal-list-path-invalid")
            target = base / target
    elif base is not None:
        target = base
    else:
        raise ValueError("terminal-list-path-invalid")
    if not target.exists():
        raise ValueError("terminal-list-not-found")
    if not target.is_dir():
        raise ValueError("terminal-list-not-a-directory")
    entries = []
    truncated = False
    with os.scandir(target) as scanned:
        found = sorted(
            scanned,
            key=lambda entry: (not _entry_is_dir(entry), entry.name.casefold()))
        for entry in found:
            if len(entries) >= TERMINAL_LIST_LIMIT:
                truncated = True
                break
            entries.append({
                "name": entry.name,
                "directory": _entry_is_dir(entry),
            })
    return {
        "schema": "ordax.owner-terminal-list/1",
        "path": str(target.resolve()),
        "entries": entries,
        "truncated": truncated,
    }

def _terminal_signal_group(proc, sig):
    try:
        os.killpg(proc.pid, sig)
    except (ProcessLookupError, PermissionError, OSError):
        try:
            proc.send_signal(sig)
        except (ProcessLookupError, OSError):
            pass


def cancel_owner_terminal(command_id):
    """Interrupt a running owner-terminal command (Ctrl+C semantics).

    SIGINT goes to the whole process group, so pipeline children stop
    too; a command that ignores it is escalated to SIGTERM/SIGKILL so
    the UI never stays locked until the 30s timeout.
    """
    if not isinstance(command_id, str) or not re.fullmatch(r"[\w-]{1,64}", command_id):
        raise ValueError("terminal-command-id-invalid")
    with _TERMINAL_PROCESSES_LOCK:
        proc = _TERMINAL_PROCESSES.get(command_id)
    if proc is None or proc.poll() is not None:
        return {"schema": "ordax.owner-terminal-result/1",
                "interrupted": False, "reason": "terminal-command-not-running"}
    with _TERMINAL_PROCESSES_LOCK:
        _TERMINAL_INTERRUPTED.add(command_id)
    _terminal_signal_group(proc, signal.SIGINT)

    def escalate(sig, delay):
        timer = threading.Timer(delay, lambda: (
            proc.poll() is None and _terminal_signal_group(proc, sig)))
        timer.daemon = True
        timer.start()

    escalate(signal.SIGTERM, 3)
    escalate(signal.SIGKILL, 6)
    return {"schema": "ordax.owner-terminal-result/1", "interrupted": True}


def _routines_backup(state_root):
    destination = Path(state_root) / "ordax" / "backups" / suggested_backup_name()
    destination.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
    result = export_owner_state(Path(state_root), destination, overwrite=True)
    # A copy every day would otherwise fill the disk.
    if result.get("ok"):
        prune_owner_backups(destination.parent, keep=5)
    return result


def start_owner_routines_thread(server, *, interval_seconds=30):
    """Automatic routine trigger: poll run-due without any screen open."""
    def loop():
        while True:
            try:
                routines_run_due(_owner_state_root(server),
                                 speak_fn=voice_speak, backup_fn=_routines_backup)
            except Exception:
                pass  # a bad routine file never kills the trigger
            threading.Event().wait(interval_seconds)
    thread = threading.Thread(target=loop, name="ordax-routines", daemon=True)
    thread.start()
    return thread


def start_owner_ssh_server(server):
    """Back on if the owner left it on; for every host that serves the desktop."""
    threading.Thread(target=resume_owner_ssh_server, kwargs={
        "checkout_roots": OWNER_CHECKOUT_ROOTS, "state_roots": OWNER_STATE_ROOTS,
        "local_install_root": server.component_slot_root}, name="ordax-ssh", daemon=True).start()


def _terminal_env(cwd, install_root):
    """Session environment for the owner's shell, not the host's raw env.

    The Surface launcher exports ``HOME=/root`` for the host process, so
    inheriting it verbatim made ``~`` in the terminal point at /root
    instead of the persistent user home (``<state>/home``, or
    ``ORDAX_USER_HOME`` when the launcher names one): files, git config
    and ssh keys created from the terminal landed outside the owner's
    home. TERM/LANG/SHELL also arrive empty, which breaks pagers,
    prompts and UTF-8 output, and a pager or git credential prompt
    would hang until the timeout because there is no tty to answer it.
    """
    env = dict(os.environ)
    host_home = env.get("HOME")
    home = env.get("ORDAX_USER_HOME")
    if not (home and Path(home).is_dir()):
        candidate = Path(cwd) / "home" if cwd else None
        home = str(candidate) if candidate and candidate.is_dir() else None
    if home:
        env["HOME"] = home
        # XDG base directories beat HOME in every tool that follows the
        # spec, so rebasing HOME alone was not enough: the launcher's
        # XDG_CONFIG_HOME/DATA_HOME/CACHE_HOME/STATE_HOME still pointed
        # under the host's /root, and git config, CLI app data and
        # caches landed outside the owner's persistent home (or failed
        # on permissions). Rebase only values rooted at the host home
        # we just replaced — an XDG dir pointing anywhere else is an
        # explicit choice and passes through. XDG_RUNTIME_DIR is NOT
        # rebased: it names the live session's sockets (Wayland,
        # PipeWire), which exist only at the real path.
        if host_home and host_home != home:
            for key in ("XDG_CONFIG_HOME", "XDG_DATA_HOME",
                        "XDG_CACHE_HOME", "XDG_STATE_HOME"):
                value = env.get(key)
                if value and (value == host_home
                              or value.startswith(host_home + "/")):
                    env[key] = home + value[len(host_home):]
    if env.get("TERM") in (None, "", "dumb"):
        env["TERM"] = "xterm-256color"
    if not env.get("LANG"):
        env["LANG"] = "C.UTF-8"
    if not env.get("SHELL"):
        env["SHELL"] = "/bin/sh"
    # No tty: a pager or credential prompt can only hang. Default both
    # off unless the owner configured them explicitly.
    env.setdefault("PAGER", "cat")
    env.setdefault("GIT_PAGER", "cat")
    env.setdefault("GIT_TERMINAL_PROMPT", "0")
    if install_root:
        env["PATH"] = owner_path_with_local_apps(env.get("PATH"), install_root)
    return env


def run_owner_terminal(command, *, cwd=None, timeout_seconds=30,
                       install_root=None, command_id=None):
    """Owner-direct terminal: one bounded shell command, honest result.

    Locally installed apps are on PATH (their ``bin/`` first), so an app
    installed from the store runs by name here and in devtools alike.

    Bounded for real: output is streamed into a 64 KiB tail per stream
    (a ``yes`` cannot fill RAM before the old post-hoc slice), stdin is
    /dev/null (never the host's), the command runs in its own process
    group so timeout/interrupt kill pipeline children instead of
    orphaning them, and a background child holding the pipe cannot
    hold the request open after the shell exits. The final ``$PWD``
    rides back on fd 3 so ``cd`` persists across commands like a real
    terminal session.
    """
    if (not isinstance(command, str) or not command.strip()
            or len(command) > 8192 or "\x00" in command):
        raise ValueError("terminal-command-invalid")
    if command_id is not None and (
            not isinstance(command_id, str)
            or not re.fullmatch(r"[\w-]{1,64}", command_id)):
        raise ValueError("terminal-command-id-invalid")
    if (isinstance(timeout_seconds, bool)
            or not isinstance(timeout_seconds, (int, float))
            or not math.isfinite(timeout_seconds) or timeout_seconds <= 0):
        raise ValueError("terminal-timeout-invalid")
    workdir = str(cwd) if cwd and Path(cwd).is_dir() else None
    env = _terminal_env(cwd, install_root)
    cwd_read, cwd_write = os.pipe()
    # pass_fds preserves the descriptor number in the child.
    script = f"trap 'printf %s \"$PWD\" >&{cwd_write}' EXIT\n" + command
    try:
        proc = subprocess.Popen(
            ["/bin/sh", "-c", script], cwd=workdir, env=env,
            stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
            stderr=subprocess.PIPE, pass_fds=(cwd_write,),
            start_new_session=True,
        )
    finally:
        os.close(cwd_write)
    if command_id is not None:
        with _TERMINAL_PROCESSES_LOCK:
            if command_id in _TERMINAL_PROCESSES:
                _terminal_signal_group(proc, signal.SIGKILL)
                proc.wait()
                os.close(cwd_read)
                raise ValueError("terminal-command-id-in-use")
            _TERMINAL_PROCESSES[command_id] = proc
    tails = {proc.stdout: bytearray(), proc.stderr: bytearray()}
    totals = {proc.stdout: 0, proc.stderr: 0}
    cwd_bytes = bytearray()
    selector = selectors.DefaultSelector()
    for stream in (proc.stdout, proc.stderr):
        os.set_blocking(stream.fileno(), False)
        selector.register(stream, selectors.EVENT_READ, stream)
    os.set_blocking(cwd_read, False)
    selector.register(cwd_read, selectors.EVENT_READ, "cwd")
    deadline = time.monotonic() + timeout_seconds
    timed_out = False
    kill_at = None
    drain_until = None
    try:
        while selector.get_map():
            now = time.monotonic()
            if not timed_out and now >= deadline:
                timed_out = True
                _terminal_signal_group(proc, signal.SIGTERM)
                kill_at = now + 2
            if kill_at is not None and now >= kill_at and proc.poll() is None:
                _terminal_signal_group(proc, signal.SIGKILL)
                kill_at = None
            if proc.poll() is not None and drain_until is None:
                # Shell done: drain what is already written, but a
                # background grandchild holding the pipe must not hold
                # the request (or the UI) open until the timeout.
                drain_until = now + 0.25
            if drain_until is not None and now >= drain_until:
                break
            wait = 0.1
            for boundary in (deadline, kill_at, drain_until):
                if boundary is not None:
                    wait = min(wait, max(0.0, boundary - now))
            for key, _ in selector.select(wait):
                try:
                    chunk = os.read(key.fd, 65536)
                except (BlockingIOError, OSError):
                    chunk = b""
                if not chunk:
                    selector.unregister(key.fileobj)
                    continue
                if key.data == "cwd":
                    if len(cwd_bytes) < 4096:
                        cwd_bytes += chunk[:4096 - len(cwd_bytes)]
                    continue
                totals[key.data] += len(chunk)
                tail = tails[key.data]
                tail += chunk
                if len(tail) > _TERMINAL_OUTPUT_LIMIT:
                    del tail[:len(tail) - _TERMINAL_OUTPUT_LIMIT]
        returncode = proc.wait(timeout=5)
    finally:
        selector.close()
        os.close(cwd_read)
        for stream in (proc.stdout, proc.stderr):
            try:
                stream.close()
            except OSError:
                pass
        if proc.poll() is None:
            _terminal_signal_group(proc, signal.SIGKILL)
            proc.wait()
        interrupted = False
        if command_id is not None:
            with _TERMINAL_PROCESSES_LOCK:
                if _TERMINAL_PROCESSES.get(command_id) is proc:
                    del _TERMINAL_PROCESSES[command_id]
                interrupted = command_id in _TERMINAL_INTERRUPTED
                _TERMINAL_INTERRUPTED.discard(command_id)
    final_cwd = cwd_bytes.decode("utf-8", "replace").strip()
    result = {
        "schema": "ordax.owner-terminal-result/1",
        "stdout": _terminal_result_stream(
            bytes(tails[proc.stdout]), totals[proc.stdout]),
        "stderr": _terminal_result_stream(
            bytes(tails[proc.stderr]), totals[proc.stderr]),
        "exitCode": 124 if timed_out else 130 if interrupted else returncode,
        "cwd": final_cwd if final_cwd and Path(final_cwd).is_dir() else workdir,
        "truncated": any(
            total > _TERMINAL_OUTPUT_LIMIT for total in totals.values()),
        "timedOut": timed_out,
    }
    if not timed_out and not interrupted:
        # A command killed by a signal is reported in shell convention:
        # exitCode is 128 + signum and ``signal`` names the signal; a
        # normal exit carries no ``signal``.
        signal_name = _terminal_signal_name(returncode)
        if signal_name is not None:
            result["exitCode"] = 128 - returncode
            result["signal"] = signal_name
    if interrupted:
        result["interrupted"] = True
    if timed_out:
        note = f"tempo esgotado ({timeout_seconds:g}s)"
        result["stderr"] = f"{result['stderr']}\n{note}" if result["stderr"] else note
    return result


def _owner_media_action(server, payload) -> dict:
    """Owner media actions: screenshot/recording/LAN share/app updates.

    Captures land in ``<state>/ordax/captures``; the LAN share serves
    ``<state>/ordax/shared`` unless the owner names another directory
    inside the state roots. Recorder/share live on the server object
    so start/stop pair across requests. Every absent tool/device is a
    named OwnerMediaError, never a fake success.
    """
    if not isinstance(payload, dict):
        raise OwnerMediaError("owner-media-request-invalid", 400)
    state_root = _owner_state_root(server)
    captures = state_root / "ordax" / "captures"
    action = payload.get("action")
    if action == "screenshot":
        return capture_screenshot(
            captures, filename=payload.get("filename") or "screenshot.png")
    if action == "record-start":
        recorder = getattr(server, "owner_screen_recorder", None)
        if recorder is None:
            recorder = ScreenRecorder(captures)
            server.owner_screen_recorder = recorder
        return recorder.start(payload.get("filename") or "recording.mp4")
    if action == "record-stop":
        recorder = getattr(server, "owner_screen_recorder", None)
        if recorder is None:
            raise OwnerMediaError("screen-recording-not-running", 409)
        return recorder.stop()
    if action == "share-start":
        share = getattr(server, "owner_lan_share", None)
        if share is not None and share.thread is not None:
            return share.start()
        directory = payload.get("directory")
        if directory is None:
            target = state_root / "ordax" / "shared"
            target.mkdir(parents=True, exist_ok=True)
        elif isinstance(directory, str) and _within_roots(
                Path(directory),
                tuple(getattr(server, "owner_state_roots", OWNER_STATE_ROOTS))):
            target = Path(directory)
        else:
            raise OwnerMediaError("lan-share-directory-outside-state", 403)
        # Never share a tree containing owner secrets, even by accident:
        # state root / ordax dir hold mcp key, Wi-Fi, backups, WireGuard.
        resolved = target.resolve()
        for sensitive in ("ordax/mcp", "ordax/backups", "ordax/wireguard",
                          "ordax/network", "network"):
            secret_dir = (state_root / sensitive).resolve()
            if resolved == secret_dir or secret_dir.is_relative_to(resolved):
                raise OwnerMediaError("lan-share-directory-contains-secrets", 403)
        share = LanShare(target)
        server.owner_lan_share = share
        return share.start()
    if action == "share-stop":
        share = getattr(server, "owner_lan_share", None)
        if share is None or share.thread is None:
            raise OwnerMediaError("lan-share-not-running", 409)
        return share.stop()
    if action == "app-updates":
        apps = list_local_apps(server.component_slot_root)["apps"]
        return check_app_updates(apps)
    raise OwnerMediaError("owner-media-action-invalid", 400)


def _owner_power_paths(server) -> dict:
    paths = getattr(server, "owner_power_paths", None)
    return dict(paths) if isinstance(paths, dict) else {}


def _owner_resolv_conf(server) -> str:
    return getattr(server, "owner_resolv_conf", "/etc/resolv.conf")


def _owner_wireguard_dir(server) -> Path:
    configured = getattr(server, "owner_wireguard_dir", None)
    if configured:
        return Path(configured)
    return _owner_state_root(server) / "ordax" / "wireguard"


def _owner_local_accounts_file(server) -> Path:
    configured = getattr(server, "owner_local_accounts_path", None)
    if configured:
        return Path(configured)
    return _owner_state_root(server) / "ordax" / "local-accounts.json"


def _owner_notifications_store(server) -> OwnerNotificationStore:
    configured = getattr(server, "owner_notifications_path", None)
    if configured:
        return OwnerNotificationStore(configured)
    return OwnerNotificationStore(
        _owner_state_root(server) / "ordax" / "notifications.json"
    )


def _owner_disk_action(server, payload) -> tuple[int, dict]:
    if not isinstance(payload, dict) or payload.get("action") not in {
        "clean", "clean-caches",
    }:
        return 400, {"ok": False, "reason": "owner-disk-action-invalid"}
    dry_run = payload.get("dryRun", False)
    if not isinstance(dry_run, bool):
        return 400, {"ok": False, "reason": "owner-disk-dry-run-invalid"}
    kwargs: dict = {"dry_run": dry_run}
    # Module validates bounds/names and refuses unknown cache dirs; the
    # host only forwards owner-supplied limits, never arbitrary paths.
    for key, name in (("maxBytes", "max_bytes"), ("maxFiles", "max_files"),
                      ("minAgeSeconds", "min_age_seconds"), ("only", "only")):
        if key in payload:
            kwargs[name] = payload[key]
    result = owner_clean_caches(_owner_state_root(server), **kwargs)
    return (200 if result.get("ok") else 422), result


def _owner_dns_action(server, payload) -> tuple[int, dict]:
    if not isinstance(payload, dict):
        return 400, {"ok": False, "reason": "owner-dns-request-invalid"}
    action = payload.get("action")
    if action == "set":
        result = set_custom_dns(payload.get("servers"), _owner_resolv_conf(server))
    elif action in {"restore", "restore-dhcp"}:
        result = restore_dhcp_dns(_owner_resolv_conf(server))
    else:
        return 400, {"ok": False, "reason": "owner-dns-action-invalid"}
    return (200 if result.get("ok") else 422), result


def _owner_proxy_action(server, payload) -> tuple[int, dict]:
    if not isinstance(payload, dict):
        return 400, {"ok": False, "reason": "owner-proxy-request-invalid"}
    action = payload.get("action")
    if action == "set":
        result = set_proxy(_owner_state_root(server), payload.get("proxy"))
    elif action == "clear":
        result = clear_proxy(_owner_state_root(server))
    else:
        return 400, {"ok": False, "reason": "owner-proxy-action-invalid"}
    return (200 if result.get("ok") else 422), result


def _owner_wireguard_status(server) -> dict:
    dest = _owner_wireguard_dir(server)
    status = wireguard_status(dest)
    # Full key-free config summaries, not just name/valid, keeping the
    # live active/connected/handshakeState the status computed.
    live = {item["name"]: item for item in status["configs"]}
    configs = list_wireguard_configs(dest)["configs"]
    for config in configs:
        entry = live.get(config["name"], {})
        config["active"] = bool(entry.get("active"))
        config["connected"] = bool(entry.get("connected"))
        config["handshakeState"] = entry.get("handshakeState", "unknown")
    status["configs"] = configs
    return status


def _owner_wireguard_action(server, payload) -> tuple[int, dict]:
    if not isinstance(payload, dict):
        return 400, {"ok": False, "reason": "owner-wireguard-request-invalid"}
    action = payload.get("action")
    if action == "import":
        overwrite = payload.get("overwrite", False)
        if not isinstance(overwrite, bool):
            return 400, {"ok": False, "reason": "owner-wireguard-overwrite-invalid"}
        result = import_wireguard_config(
            _owner_wireguard_dir(server),
            config_text=payload.get("configText"),
            name=payload.get("name"),
            overwrite=overwrite,
        )
    elif action == "validate":
        result = validate_wireguard_config(payload.get("configText"))
    elif action in {"up", "activate", "connect"}:
        result = activate_wireguard(
            _owner_wireguard_dir(server), payload.get("name")
        )
    elif action in {"down", "deactivate", "disconnect"}:
        result = deactivate_wireguard(
            _owner_wireguard_dir(server), payload.get("name")
        )
    elif action in {"list", "status"}:
        return 200, _owner_wireguard_status(server)
    else:
        return 400, {"ok": False, "reason": "owner-wireguard-action-invalid"}
    return (200 if result.get("ok") else 422), result


def _owner_local_accounts_action(server, payload) -> tuple[int, dict]:
    if not isinstance(payload, dict):
        raise OwnerLocalAccountError("owner-local-accounts-request-invalid", 400)
    path = _owner_local_accounts_file(server)
    action = payload.get("action")
    if action == "create":
        account = owner_create_account(
            path, payload.get("displayName"), payload.get("pin"),
            principal_pin=payload.get("principalPin"),
        )
        return 200, {"ok": True, "account": account,
                     **owner_list_accounts(path)}
    if action == "switch":
        account = owner_switch_account(
            path, payload.get("accountId"), payload.get("pin"))
        return 200, {"ok": True, "account": account,
                     **owner_list_accounts(path)}
    if action == "remove":
        account = owner_remove_account(
            path, payload.get("accountId"), payload.get("pin"))
        return 200, {"ok": True, "removed": account,
                     **owner_list_accounts(path)}
    raise OwnerLocalAccountError("owner-local-accounts-action-invalid", 400)


def _owner_notifications_action(server, payload) -> tuple[int, dict]:
    if not isinstance(payload, dict):
        raise OwnerNotificationError("owner-notifications-request-invalid", 400)
    store = _owner_notifications_store(server)
    action = payload.get("action")
    if action == "post":
        entry = store.post(
            payload.get("title"), payload.get("message"),
            source_id=payload.get("sourceId") or "system",
            level=payload.get("level") or "info",
            destination=payload.get("destination"),
        )
        result = {"ok": True, "entry": entry}
    elif action == "dismiss":
        result = {"ok": True, "dismissed": store.dismiss(payload.get("id"))}
    elif action == "clear":
        result = {"ok": True, "removed": store.clear()}
    elif action == "mark-read":
        result = {"ok": True, "changed": store.mark_read(payload.get("id"))}
    elif action == "mark-all-read":
        result = {"ok": True, "changed": store.mark_all_read()}
    elif action == "clear-read":
        result = {"ok": True, "removed": store.clear_read()}
    else:
        raise OwnerNotificationError("owner-notifications-action-invalid", 400)
    result["snapshot"] = store.snapshot()
    return 200, result


def install_local_app(payload, *, install_root, checkout_roots, state_roots) -> dict:
    if not isinstance(payload, dict):
        raise LocalInstallError("local-install-request-invalid")
    if payload.get("warningAcknowledged") is not True:
        raise LocalInstallError("local-install-warning-not-acknowledged")
    if payload.get("verified") is True:
        raise LocalInstallError("local-install-verified-claim-rejected")
    hint, source_dir = resolve_local_install_source(
        payload.get("source"), checkout_roots=checkout_roots, state_roots=state_roots,
    )
    app_id = payload.get("appId") or hint
    if not isinstance(app_id, str) or not _LOCAL_APP_ID_RE.fullmatch(app_id):
        raise LocalInstallError("local-install-app-id-invalid")
    total = 0
    symlink_count = 0
    for entry in source_dir.rglob("*"):
        if entry.is_symlink():
            # Internal relative links (bin/tool -> ../lib/tool,
            # node_modules/.bin) are part of real apps; only links that
            # escape the source tree are refused.
            try:
                validate_internal_symlink_target(
                    entry.relative_to(source_dir).parts,
                    os.readlink(entry),
                )
            except OwnerLocalAppError:
                raise LocalInstallError(
                    "local-install-source-contains-symlink") from None
            symlink_count += 1
            continue
        if entry.is_dir():
            continue
        if not entry.is_file():
            # FIFO/socket/device would hang copytree as root.
            raise LocalInstallError("local-install-source-special-file")
        total += entry.stat().st_size
        if total > MAX_LOCAL_INSTALL_BYTES:
            raise LocalInstallError("local-install-source-too-large", 413)
    destination_root = Path(install_root) / "local"
    if destination_root.is_symlink():
        raise LocalInstallError("local-install-root-symlink", 403)
    destination_root.mkdir(parents=True, exist_ok=True, mode=0o700)
    # Recover any install a crash or power loss interrupted before this
    # mutation runs: the destination is the commit point, so a dead
    # process's stranded .previous goes back when the swap never
    # committed, and its staging/previous leftovers are reclaimed when
    # it did. Shared with the URL install path (owner_local_apps).
    reap_interrupted_installs(install_root)
    # mkdir's mode is ignored when the root already exists (and is
    # umask-masked when it does not): installed apps are owner-only
    # (every entry inside is tightened to 0700/0600 below), so tighten
    # a pre-existing loose root instead of inheriting it — the same
    # invariant the URL install path keeps for its root.
    os.chmod(destination_root, 0o700)
    try:
        ensure_install_space(destination_root, total)
    except OwnerLocalAppError as exc:
        raise LocalInstallError(exc.reason, exc.status) from None
    destination = destination_root / app_id
    # The transient names carry the owning pid, in the same
    # .{appId}.tmp.{pid}.{token} / .{appId}.previous.{pid}.{token}
    # shape the URL install writes, so reap_interrupted_installs can
    # tell a dead process's leftovers from an install still in flight.
    install_token = f"{os.getpid()}.{secrets.token_hex(4)}"
    staging = destination_root / f".{app_id}.tmp.{install_token}"
    import shutil

    try:
        # symlinks=True preserves the validated internal links as links;
        # dereferencing would duplicate targets and break relative
        # layouts (venv, node_modules/.bin).
        shutil.copytree(source_dir, staging, symlinks=True)
        # Never preserve setuid/setgid/sticky or group/other access from
        # an owner-supplied tree into the component slot. Links are
        # skipped: chmod would follow them onto their target.
        for entry in [staging, *staging.rglob("*")]:
            if entry.is_symlink():
                continue
            if entry.is_dir():
                os.chmod(entry, 0o700)
            elif entry.is_file():
                executable = bool(entry.stat().st_mode & 0o100)
                os.chmod(entry, 0o700 if executable else 0o600)
        receipt = {
            "schema": "ordax.store-local-install/1",
            "appId": app_id,
            "source": str(payload.get("source")).strip(),
            "verified": False,
            "warning": OWNER_LOCAL_INSTALL_WARNING,
            "installedAt": int(time.time()),
            "extractedBytes": total,
            "symlinkCount": symlink_count,
        }
        # Our receipt always wins, never through a shipped symlink.
        receipt_path = staging / ".ordax-local-install.json"
        # A shipped receipt may be a directory/symlink; it is source
        # content, never authority, and must not crash the install.
        if receipt_path.is_symlink() or receipt_path.is_file():
            receipt_path.unlink(missing_ok=True)
        elif receipt_path.is_dir():
            shutil.rmtree(receipt_path)
        receipt_path.write_text(
            json.dumps(receipt, ensure_ascii=False, sort_keys=True) + "\n",
            encoding="utf-8",
        )
        os.chmod(receipt_path, 0o600)
        previous = destination_root / f".{app_id}.previous.{install_token}"
        # Same per-app lock as URL install/uninstall: the swap must not
        # interleave with a removal or reinstall of this app.
        with local_app_mutation_lock(install_root, app_id):
            if destination.is_symlink():
                raise LocalInstallError(
                    "local-install-destination-is-symlink", 403)
            if destination.exists():
                os.replace(destination, previous)
            try:
                os.replace(staging, destination)
            except OSError:
                if previous.exists() and not destination.exists():
                    os.replace(previous, destination)
                raise
            if previous.is_symlink() or previous.is_file():
                previous.unlink(missing_ok=True)
            elif previous.is_dir():
                shutil.rmtree(previous, ignore_errors=True)
    finally:
        if staging.exists():
            shutil.rmtree(staging, ignore_errors=True)
    return {
        "schema": "ordax.store-local-install-result/1",
        "state": "installed",
        "appId": app_id,
        "verified": False,
        "warning": OWNER_LOCAL_INSTALL_WARNING,
        "source": receipt["source"],
        "installPath": str(destination),
        "binDirs": app_bin_dirs(destination),
        "symlinkCount": symlink_count,
    }


def persistent_telemetry_device_id() -> str:
    current = read_small_text(TELEMETRY_DEVICE_ID_FILE, 256)
    if re.fullmatch(r"ordax-[0-9a-f]{32}", current):
        return current

    device_id = f"ordax-{secrets.token_hex(16)}"
    directory = os.path.dirname(TELEMETRY_DEVICE_ID_FILE)
    os.makedirs(directory, mode=0o700, exist_ok=True)
    temporary = f"{TELEMETRY_DEVICE_ID_FILE}.tmp.{secrets.token_hex(8)}"
    with open(temporary, "x", encoding="utf-8") as handle:
        handle.write(device_id)
        handle.write("\n")
        handle.flush()
        os.fsync(handle.fileno())
    os.replace(temporary, TELEMETRY_DEVICE_ID_FILE)
    return device_id


def read_telemetry_config(path: str) -> dict | None:
    if not path:
        return None
    try:
        with open(path, "r", encoding="utf-8") as handle:
            payload = json.load(handle)
    except (OSError, json.JSONDecodeError):
        return None
    if not isinstance(payload, dict) or payload.get("$schema") != "ordax.telemetry-relay/1":
        return None
    endpoint = payload.get("endpoint")
    publishable_key = payload.get("publishableKey")
    interval = payload.get("intervalSeconds", 30)
    timeout = payload.get("timeoutSeconds", 4)
    if (
        not isinstance(endpoint, str)
        or not endpoint.startswith("https://")
        or len(endpoint) > 2048
        or not isinstance(publishable_key, str)
        or not publishable_key.startswith("sb_publishable_")
        or len(publishable_key) > 512
        or not isinstance(interval, int)
        or interval < 15
        or interval > 3600
        or not isinstance(timeout, int)
        or timeout < 1
        or timeout > 15
    ):
        return None
    return {
        "endpoint": endpoint,
        "publishableKey": publishable_key,
        "intervalSeconds": interval,
        "timeoutSeconds": timeout,
    }


def read_rescue_status() -> tuple[int | None, str]:
    try:
        with open(RESCUE_STATUS_FILE, "r", encoding="utf-8") as handle:
            payload = json.load(handle)
    except (OSError, json.JSONDecodeError):
        return None, "none"
    if not isinstance(payload, dict):
        return None, "none"
    generation = payload.get("generation")
    action = payload.get("action")
    if not isinstance(generation, int) or generation < 0:
        generation = None
    if action not in {"none", "noop", "clear-rejected", "retry-main"}:
        action = "none"
    return generation, action


def bounded_telemetry_duration(value: object) -> int:
    if isinstance(value, bool) or not isinstance(value, int):
        return 0
    if value < 0 or value > 3600:
        return 0
    return value


def build_telemetry_payload(device_id: str) -> dict:
    update = read_update_state() or {}
    rescue_generation, rescue_action = read_rescue_status()
    healthy_sha = read_small_text(HEALTH_STATE_FILE, 128)
    if not valid_commit_sha(healthy_sha):
        healthy_sha = ""

    last_applied_at = update.get("lastAppliedAt")
    if not isinstance(last_applied_at, str) or last_applied_at in {"", "unknown"}:
        last_applied_at = ""

    client_diagnostic = read_client_diagnostic()
    return {
        "deviceId": device_id,
        "sourceSha": update.get("sourceSha") if valid_commit_sha(update.get("sourceSha")) else "",
        "targetSha": update.get("targetSha") if valid_commit_sha(update.get("targetSha")) else "",
        "remoteSha": "",
        "updateStatus": update.get("status") if isinstance(update.get("status"), str) else "",
        "phase": update.get("phase") if isinstance(update.get("phase"), str) else "",
        "applyMode": update.get("applyMode") if isinstance(update.get("applyMode"), str) else "",
        "attemptId": update.get("attemptId") if isinstance(update.get("attemptId"), str) else "",
        "rejectedSha": update.get("rejectedSha") if valid_commit_sha(update.get("rejectedSha")) else "",
        "healthySha": healthy_sha,
        "lastAppliedSha": update.get("lastAppliedSha") if valid_commit_sha(update.get("lastAppliedSha")) else "",
        "lastAppliedAt": last_applied_at,
        "stagedReleaseSha": update.get("stagedReleaseSha") if valid_commit_sha(update.get("stagedReleaseSha")) else "",
        "lastApplyDurationSeconds": bounded_telemetry_duration(update.get("lastApplyDurationSeconds")),
        "lastStageDurationSeconds": bounded_telemetry_duration(update.get("lastStageDurationSeconds")),
        "rescueGeneration": rescue_generation,
        "rescueAction": rescue_action,
        "surfaceState": "running",
        "bootId": read_small_text(BOOT_ID_FILE, 256),
        "lastError": update.get("lastError") if isinstance(update.get("lastError"), str) else "",
        "clientDiagnosticSha": client_diagnostic.get("sourceSha", ""),
        "clientDiagnosticStage": client_diagnostic.get("stage", ""),
        "clientDiagnosticName": client_diagnostic.get("errorName", ""),
        "clientDiagnosticSource": client_diagnostic.get("source", ""),
        "clientDiagnosticEpoch": client_diagnostic.get("observedEpoch"),
        "relayVersion": 2,
    }


def submit_telemetry(config: dict, payload: dict) -> bool:
    body = json.dumps(payload, separators=(",", ":"), sort_keys=True).encode("utf-8")
    request = Request(
        config["endpoint"],
        data=body,
        method="POST",
        headers={
            "Content-Type": "application/json",
            "Accept": "application/json",
            "apikey": config["publishableKey"],
            "User-Agent": "OrdaX-OS-Telemetry/1",
        },
    )
    try:
        with urlopen(request, timeout=config["timeoutSeconds"]) as response:
            return 200 <= response.status < 300
    except (HTTPError, URLError, OSError, TimeoutError):
        return False


def telemetry_heartbeat_loop(config: dict) -> None:
    try:
        device_id = persistent_telemetry_device_id()
    except OSError as exc:
        print(f"ordax-native-host: telemetry device id unavailable: {exc}", file=sys.stderr, flush=True)
        return

    while True:
        try:
            submit_telemetry(config, build_telemetry_payload(device_id))
        except Exception as exc:
            print(f"ordax-native-host: telemetry heartbeat failed safely: {exc}", file=sys.stderr, flush=True)
        time.sleep(config["intervalSeconds"])


def start_telemetry_heartbeat(config_path: str) -> bool:
    config = read_telemetry_config(config_path)
    if config is None:
        return False
    thread = threading.Thread(
        target=telemetry_heartbeat_loop,
        args=(config,),
        name="ordax-telemetry",
        daemon=True,
    )
    thread.start()
    return True


def supported_power_actions(power_request_path: str) -> tuple[str, ...]:
    """Advertise host power only while a private FIFO has a live reader.

    Existence and mode alone are insufficient: the broker can exit while its
    FIFO remains on disk. Probe O_WRONLY|O_NONBLOCK, so an absent reader fails
    immediately without blocking the Native HTTP session or sending an action.
    The open descriptor, rather than a path stat, is checked for identity.
    """
    try:
        descriptor = os.open(
            power_request_path,
            os.O_WRONLY
            | getattr(os, "O_NONBLOCK", 0)
            | getattr(os, "O_CLOEXEC", 0)
            | getattr(os, "O_NOFOLLOW", 0),
        )
    except OSError:
        return ()
    try:
        metadata = os.fstat(descriptor)
        if (
            not stat.S_ISFIFO(metadata.st_mode)
            or metadata.st_uid != os.geteuid()
            or stat.S_IMODE(metadata.st_mode) != 0o600
        ):
            return ()
        return POWER_ACTIONS
    finally:
        os.close(descriptor)


def queue_power_action(power_request_path: str, action: str) -> None:
    if action not in POWER_ACTIONS:
        raise ValueError("unsupported power action")
    descriptor = os.open(
        power_request_path,
        os.O_WRONLY
        | getattr(os, "O_NONBLOCK", 0)
        | getattr(os, "O_CLOEXEC", 0)
        | getattr(os, "O_NOFOLLOW", 0),
    )
    try:
        metadata = os.fstat(descriptor)
        if (
            not stat.S_ISFIFO(metadata.st_mode)
            or metadata.st_uid != os.geteuid()
            or stat.S_IMODE(metadata.st_mode) != 0o600
        ):
            raise PermissionError("host power broker boundary is not a private FIFO")
        payload = f"{action}\n".encode("ascii")
        written = os.write(descriptor, payload)
        if written != len(payload):
            raise OSError("short write to host power broker")
    finally:
        os.close(descriptor)


SUSPEND_STATE_PATH = "/sys/power/state"
SUSPEND_TOKENS = ("mem", "freeze")


class SuspendUnsupportedError(OSError):
    """Named, honest failure: this hardware/kernel cannot suspend."""


def suspend_token(state_path: str = SUSPEND_STATE_PATH) -> str | None:
    """Best suspend token the kernel advertises, or None (unsupported)."""
    try:
        advertised = read_small_text(state_path, 256).split()
    except OSError:
        return None
    for token in SUSPEND_TOKENS:
        if token in advertised:
            return token
    return None


def recover_after_resume(network_paths: dict[str, str] | None = None) -> dict:
    """Fail-soft recovery after resume: revalidate link, step the clock.

    The network broker revalidates the saved link on a status request and
    its own recovery loop reconnects; the clock steps once via NTP because
    the RTC/suspend gap can leave it stale. Nothing here may raise: a
    resumed machine must stay usable even if network/NTP are down.
    """
    result = {"network": "skipped", "clock": "skipped"}
    if network_paths:
        try:
            queue_network_broker_request(network_paths, "status", timeout_seconds=5.0)
            result["network"] = "revalidated"
        except Exception as exc:  # broker down: its supervisor restarts it
            result["network"] = f"unavailable: {exc.__class__.__name__}"
    busybox = "/bin/busybox"
    if os.path.isfile(busybox) and os.access(busybox, os.X_OK):
        try:
            completed = subprocess.run(
                [busybox, "timeout", "-k", "1", "10", busybox, "ntpd", "-q", "-n",
                 "-p", "time.cloudflare.com", "-p", "time.google.com",
                 "-p", "pool.ntp.org"],
                stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                timeout=15, check=False,
            )
            result["clock"] = "stepped" if completed.returncode == 0 else "step-failed"
        except Exception as exc:
            result["clock"] = f"unavailable: {exc.__class__.__name__}"
    print(f"ordax-native-host: resume recovery {result}", file=sys.stderr, flush=True)
    return result


def request_suspend(
    state_path: str = SUSPEND_STATE_PATH,
    network_paths: dict[str, str] | None = None,
    mem_sleep_path: str | None = None,
) -> dict:
    """Suspend via the single owner_power probe/executor, then recover.

    Delegates instead of duplicating the token logic: owner_power is the
    SSOT for capability, deep-vs-s2idle selection and named errors.
    Blocks until resume; the HTTP handler runs this in a thread and
    answers 202 first.
    """
    if mem_sleep_path is None:
        mem_sleep_path = str(Path(state_path).with_name("mem_sleep"))
    try:
        result = owner_request_suspend(
            state_path=state_path, mem_sleep_path=mem_sleep_path)
    except OSError as exc:
        if getattr(exc, "reason", None) == "suspend-unsupported":
            raise SuspendUnsupportedError(str(exc)) from exc
        raise
    # Execution resumes here after wake.
    recovery = recover_after_resume(network_paths)
    return {**result, "recovery": recovery}


# One power transition at a time, shared by suspend and hibernate. The
# write to /sys/power/state blocks until resume, so a second request
# accepted while the first is in flight (double click, UI + lid, UI
# retry) would queue behind the kernel PM lock and suspend/hibernate
# the machine again the moment the owner wakes it. Refuse it by name
# instead of accepting work that fires on wake.
_POWER_TRANSITION_LOCK = threading.Lock()


def start_suspend_thread(network_paths: dict[str, str] | None = None) -> bool:
    """Start suspend in a thread; False when a transition is in flight."""
    if not _POWER_TRANSITION_LOCK.acquire(blocking=False):
        return False

    def run() -> None:
        try:
            request_suspend(network_paths=network_paths)
        except Exception as exc:
            print(
                f"ordax-native-host: suspend failed safely: {exc}",
                file=sys.stderr, flush=True,
            )
        finally:
            _POWER_TRANSITION_LOCK.release()

    threading.Thread(target=run, name="ordax-suspend", daemon=True).start()
    return True


def start_hibernate_thread(
    network_paths: dict[str, str] | None = None,
    power_paths: dict | None = None,
    disks: owner_external_disks.ExternalDisks | None = None,
) -> bool:
    """Start hibernate in a thread; False when a transition is in flight.

    Windows may be started while OrdaX sleeps, so its disk is let go first;
    a disk that is still in use keeps the computer awake."""
    if not _POWER_TRANSITION_LOCK.acquire(blocking=False):
        return False

    def run() -> None:
        try:
            if disks is not None:
                disks.leave_windows()
            # Blocks until resume, like suspend; recovery is the same.
            owner_request_hibernate(**(power_paths or {}))
            recover_after_resume(network_paths)
        except Exception as exc:
            print(
                f"ordax-native-host: hibernate failed safely: {exc}",
                file=sys.stderr, flush=True,
            )
        finally:
            if disks is not None:
                threading.Thread(target=disks.open_windows, name="ordax-windows-disk", daemon=True).start()
            _POWER_TRANSITION_LOCK.release()

    threading.Thread(target=run, name="ordax-hibernate", daemon=True).start()
    return True


def manual_update_request_pending(path: str = UPDATE_MANUAL_REQUEST_FILE) -> bool:
    return os.path.isfile(path) and not os.path.islink(path)


def manual_update_action(product_mode: str | None, distribution_profile: str, stable_layout: str) -> str:
    if product_mode == "usb":
        if distribution_profile == "owner-development":
            return "check-main"
        if distribution_profile == "stable-mvp" and stable_layout == "portable-v2":
            return "check-release"
    return ""


def queue_manual_update_check(action: str, path: str = UPDATE_MANUAL_REQUEST_FILE) -> bool:
    """Publish a complete request for the Supervisor to consume."""
    if action not in {"check-main", "check-release"}:
        raise ValueError("unknown update request action")
    parent = os.path.dirname(path)
    if not os.path.isdir(parent) or os.path.islink(parent):
        raise OSError("Supervisor update run directory unavailable")
    fd, temporary = tempfile.mkstemp(prefix=".manual-check-", dir=parent)
    try:
        with os.fdopen(fd, "w", encoding="ascii") as handle:
            handle.write(f"{action}\n")
        try:
            os.link(temporary, path, follow_symlinks=False)
        except FileExistsError:
            if manual_update_request_pending(path):
                return False
            raise OSError("unsafe or concurrently consumed update request path")
    finally:
        os.unlink(temporary)
    return True


# Native runtime is chrooted: the host /state/ordax is NOT its /ordax mount.
# Surface owns a dedicated, verified read-only bind at /srv/ordax-power-receipts.
# Never disclose boot IDs, timestamps, paths or logs through the update API.
POWER_ACTION_TOKENS = frozenset(("restart", "shutdown"))
POWER_REQUEST_STATUS_TOKENS = frozenset(("pending", "stopping", "syncing", "rebooting", "powering-off", "failed"))
POWER_STAGE_TOKENS = frozenset(("accepted", "supervisor-quiesce", "host-agents", "filesystem-sync", "root-readonly"))
POWER_FAILURE_TOKENS = frozenset(("supervisor-quiesce-failed", "host-agents-failed", "sync-failed", "remount-failed", "root-still-writable", "kernel-transition-returned"))

# The Guardian already captured BusyBox mount stderr in an ephemeral log.
# Extract a fixed diagnostic *category* from the existing shutdown attempt;
# never return any untrusted log line, filesystem path or raw kernel output.
OWNER_GUARDIAN_LOG = "/run/ordax-update/guardian.log"
HOST_REMOUNT_ERROR_CODES = (
    ("device-busy", ("device or resource busy", "target is busy", "mount point is busy", "mountpoint is busy")),
    ("invalid-argument", ("invalid argument",)),
    ("permission-denied", ("permission denied", "operation not permitted", "are you root")),
    ("not-a-mountpoint", ("not a mountpoint", "not a mount point")),
    ("unsupported-operation", ("operation not supported", "not supported")),
    ("read-only-filesystem", ("read-only file system", "read only file system")),
    ("missing-target", ("no such file or directory", "can't find", "not found")),
)


def read_guardian_remount_error(log_path: str = OWNER_GUARDIAN_LOG) -> str:
    """Classify latest failed shutdown remount in existing, size-bounded log."""
    try:
        fd = os.open(log_path, os.O_RDONLY | os.O_CLOEXEC | os.O_NOFOLLOW)
        with os.fdopen(fd, "rb") as stream:
            details = os.fstat(stream.fileno())
            if not stat.S_ISREG(details.st_mode):
                return "unavailable"
            stream.seek(max(0, details.st_size - 262144))
            lines = stream.read(262144).decode("utf-8", "replace").splitlines()
    except (OSError, ValueError):
        return "unavailable"
    target = "root filesystem could not be remounted read-only for shutdown"
    for index in range(len(lines) - 1, -1, -1):
        if target not in lines[index]:
            continue
        # Match only the error emitted in this exact attempt. The Guardian
        # records the failed transition right after the mount command returns.
        for line in reversed(lines[max(0, index - 15):index]):
            lower = line.lower()
            if "host power owner accepted shutdown" in lower:
                break
            if not lower.lstrip().startswith("mount:"):
                continue
            for code, phrases in HOST_REMOUNT_ERROR_CODES:
                if any(phrase in lower for phrase in phrases):
                    return code
            return "unclassified-mount-error"
        return "no-mount-error-output"
    return "unavailable"




def _read_owner_power_receipt(root: str, basename: str) -> str | None:
    """Read a bounded, symlink-resistant local receipt, never arbitrary logs."""
    if basename not in ("last-request", "last-stage", "last-failure"):
        raise ValueError("unsupported host power receipt")
    try:
        fd = os.open(
            os.path.join(root, basename),
            os.O_RDONLY | os.O_CLOEXEC | os.O_NOFOLLOW,
        )
        with os.fdopen(fd, "rb") as handle:
            details = os.fstat(handle.fileno())
            if not stat.S_ISREG(details.st_mode) or details.st_size > 128:
                return None
            content = handle.read(129)
    except OSError:
        return None
    if len(content) > 128 or not content.endswith(b"\n") or content.count(b"\n") != 1:
        return None
    try:
        return content[:-1].decode("ascii")
    except UnicodeError:
        return None


def read_owner_usb_power_receipts(root: str = OWNER_USB_POWER_RECEIPTS, *, log_path: str = OWNER_GUARDIAN_LOG) -> dict[str, str]:
    """Return only canonical status enums of the last physical power request."""
    result = {
        "lastAction": "unavailable",
        "lastStatus": "unavailable",
        "lastStage": "unavailable",
        "lastFailure": "unavailable",
        "lastMountError": "unavailable",
    }
    request = _read_owner_power_receipt(root, "last-request")
    if request is not None:
        fields = request.split("|")
        if len(fields) == 4:
            action, _boot_id, _epoch, status = fields
            result["lastAction"] = action if action in POWER_ACTION_TOKENS else "unknown"
            result["lastStatus"] = status if status in POWER_REQUEST_STATUS_TOKENS else "unknown"
        else:
            result["lastAction"] = "unknown"
            result["lastStatus"] = "unknown"
    stage = _read_owner_power_receipt(root, "last-stage")
    if stage is not None:
        result["lastStage"] = stage if stage in POWER_STAGE_TOKENS else "unknown"
    failure = _read_owner_power_receipt(root, "last-failure")
    if failure is not None:
        result["lastFailure"] = failure if failure in POWER_FAILURE_TOKENS else "unknown"
    if result["lastAction"] == "shutdown" and result["lastFailure"] == "remount-failed":
        result["lastMountError"] = read_guardian_remount_error(log_path)
    return result


def read_update_state() -> dict | None:
    try:
        with open(UPDATE_STATE_FILE, "r", encoding="utf-8") as handle:
            payload = json.load(handle)
    except (OSError, json.JSONDecodeError):
        return None
    if not isinstance(payload, dict):
        return None
    source_sha = payload.get("sourceSha")
    if not isinstance(source_sha, str) or not source_sha:
        return None
    return payload


# Allowlisted remote-check classifications published by the Supervisor
# (classify_fetch_error). Only these tokens cross to the UI; raw git
# output, URLs and credentials never do.
REMOTE_CHECK_REASONS = frozenset((
    "dns", "tls", "repository-not-found", "rate-limited", "auth",
    "http-error", "timeout", "connectivity", "transport",
    "runtime-unavailable", "disk-full", "unknown",
))


def remote_check_reason(update_state: dict) -> str:
    """Detailed remote-check cause for the Updates page, or "".

    Primary source is the Supervisor classification embedded in
    lastError ("remote-check-<reason>"); the persisted receipt is the
    fallback when lastError only carries the generic token.
    """
    last_error = update_state.get("lastError")
    if isinstance(last_error, str) and last_error.startswith("remote-check-"):
        reason = last_error[len("remote-check-"):]
        if reason in REMOTE_CHECK_REASONS:
            return reason
    try:
        with open(REMOTE_CHECK_RECEIPT_FILE, "r", encoding="utf-8") as handle:
            fields = handle.read(512).strip().split("\t")
    except OSError:
        return ""
    if len(fields) >= 2 and fields[0] == "ordax.remote-check-failure/1" \
            and fields[1] in REMOTE_CHECK_REASONS:
        return fields[1]
    return ""


def manual_check_completed_at(server, update_state: dict, pending: bool) -> str:
    """When the last manual check finished, tracked by this host.

    The Supervisor consumes the request file and republishes state with
    a fresh checkedAt; completion is that checkedAt once the request is
    gone. Returns "" when no manual check ran in this host session.
    """
    completed = getattr(server, "manual_check_completed_at", "")
    if completed:
        return completed
    baseline = getattr(server, "manual_check_baseline_checked_at", None)
    if baseline is None or pending:
        return ""
    checked_at = update_state.get("checkedAt")
    if isinstance(checked_at, str) and checked_at not in {"", "unknown"} \
            and checked_at != baseline:
        server.manual_check_completed_at = checked_at
        return checked_at
    return ""


def valid_commit_sha(value: object) -> bool:
    return (
        isinstance(value, str)
        and len(value) == 40
        and all(character in "0123456789abcdef" for character in value)
    )


def valid_client_diagnostic_payload(value: object) -> bool:
    return (
        isinstance(value, dict)
        and set(value) == {"sourceSha", "stage", "errorName", "source"}
        and valid_commit_sha(value.get("sourceSha"))
        and isinstance(value.get("stage"), str)
        and CLIENT_DIAGNOSTIC_STAGE_RE.fullmatch(value["stage"]) is not None
        and isinstance(value.get("errorName"), str)
        and CLIENT_DIAGNOSTIC_NAME_RE.fullmatch(value["errorName"]) is not None
        and isinstance(value.get("source"), str)
        and (
            value["source"] == ""
            or CLIENT_DIAGNOSTIC_SOURCE_RE.fullmatch(value["source"]) is not None
        )
    )


def record_client_diagnostic(payload: dict) -> None:
    if not valid_client_diagnostic_payload(payload):
        raise ValueError("invalid client diagnostic")
    directory = os.path.dirname(CLIENT_DIAGNOSTIC_FILE)
    os.makedirs(directory, mode=0o700, exist_ok=True)
    record = {
        "sourceSha": payload["sourceSha"],
        "stage": payload["stage"],
        "errorName": payload["errorName"],
        "source": payload["source"],
        "observedEpoch": max(0, int(time.time())),
    }
    temporary = f"{CLIENT_DIAGNOSTIC_FILE}.tmp.{secrets.token_hex(8)}"
    with open(temporary, "x", encoding="utf-8") as handle:
        os.fchmod(handle.fileno(), 0o600)
        json.dump(record, handle, separators=(",", ":"), sort_keys=True, allow_nan=False)
        handle.write("\n")
        handle.flush()
        os.fsync(handle.fileno())
    os.replace(temporary, CLIENT_DIAGNOSTIC_FILE)


def read_client_diagnostic() -> dict:
    try:
        with open(CLIENT_DIAGNOSTIC_FILE, "r", encoding="utf-8") as handle:
            payload = json.load(handle)
    except (OSError, json.JSONDecodeError):
        return {}
    if not isinstance(payload, dict):
        return {}
    candidate = {
        "sourceSha": payload.get("sourceSha"),
        "stage": payload.get("stage"),
        "errorName": payload.get("errorName"),
        "source": payload.get("source"),
    }
    if not valid_client_diagnostic_payload(candidate):
        return {}
    observed_epoch = payload.get("observedEpoch")
    if not isinstance(observed_epoch, int) or observed_epoch < 0:
        return {}
    return {**candidate, "observedEpoch": observed_epoch}


def valid_preference_record(value: object) -> bool:
    if not isinstance(value, dict) or len(value) > 128:
        return False
    for preference_id, preference_value in value.items():
        if not isinstance(preference_id, str) or not PREFERENCE_ID_RE.fullmatch(preference_id):
            return False
        if preference_value is None or isinstance(preference_value, (str, bool, int)):
            if isinstance(preference_value, str) and len(preference_value) > 4096:
                return False
            continue
        if isinstance(preference_value, float) and math.isfinite(preference_value):
            continue
        return False
    return True


def read_preferences() -> dict:
    try:
        with open(PREFERENCES_FILE, "r", encoding="utf-8") as handle:
            payload = json.load(handle)
    except FileNotFoundError:
        return {}
    except (OSError, UnicodeError, json.JSONDecodeError):
        return {}
    return payload if valid_preference_record(payload) else {}


def _write_private_native_json(file_path: str, payload: dict) -> None:
    """One atomic Native JSON writer, used by Preferences and Space selection."""
    directory = os.path.dirname(file_path)
    os.makedirs(directory, mode=0o700, exist_ok=True)
    if os.path.islink(file_path):
        raise ValueError("Native state destination cannot be a symlink")
    temporary = f"{file_path}.tmp.{os.getpid()}.{secrets.token_hex(8)}"
    try:
        with open(temporary, "x", encoding="utf-8") as handle:
            os.fchmod(handle.fileno(), 0o600)
            json.dump(payload, handle, separators=(",", ":"), sort_keys=True, allow_nan=False)
            handle.write("\n")
            handle.flush()
            os.fsync(handle.fileno())
        if os.path.islink(file_path):
            raise ValueError("Native state destination changed to a symlink")
        os.replace(temporary, file_path)
    finally:
        try:
            os.unlink(temporary)
        except FileNotFoundError:
            pass
    try:
        directory_fd = os.open(directory, os.O_RDONLY | getattr(os, "O_DIRECTORY", 0))
    except OSError:
        return
    try:
        os.fsync(directory_fd)
    finally:
        os.close(directory_fd)


def write_preferences(preferences: dict) -> None:
    if not valid_preference_record(preferences):
        raise ValueError("invalid preference record")
    _write_private_native_json(PREFERENCES_FILE, preferences)


def validate_native_space_selection(value: object) -> dict:
    """The Native host persists a choice, never membership or credentials."""
    if not isinstance(value, dict) or set(value) != {"record"}:
        raise ValueError("Native Space selection envelope is invalid")
    record = value["record"]
    if record is None:
        return {"record": None}
    if not isinstance(record, dict) or set(record) != {"schema", "subjectId", "selectedSpaceId"}:
        raise ValueError("Native Space selection record fields are invalid")
    if record["schema"] != "ordax.space-selection-record/1":
        raise ValueError("Native Space selection record schema is invalid")
    output = {"schema": "ordax.space-selection-record/1"}
    for key in ("subjectId", "selectedSpaceId"):
        ident = record[key]
        if not isinstance(ident, str) or "\x00" in ident:
            raise ValueError("Native Space selection id is invalid")
        ident = ident.strip()
        if not ident or len(ident) > 160:
            raise ValueError("Native Space selection id is out of bounds")
        output[key] = ident
    return {"record": output}


def read_space_selection() -> dict:
    try:
        info = os.lstat(SPACE_SELECTION_FILE)
    except FileNotFoundError:
        return {"record": None}
    if not stat.S_ISREG(info.st_mode) or stat.S_ISLNK(info.st_mode) or info.st_size > 1024:
        raise ValueError("Native Space selection file is unsafe")
    try:
        with open(SPACE_SELECTION_FILE, "r", encoding="utf-8") as handle:
            return validate_native_space_selection(json.load(handle))
    except (OSError, UnicodeError, json.JSONDecodeError) as exc:
        raise ValueError("Native Space selection state is unreadable") from exc


def write_space_selection(value: dict) -> None:
    record = validate_native_space_selection(value)
    _write_private_native_json(SPACE_SELECTION_FILE, record)


def read_keyboard_layout_id() -> str:
    try:
        info = os.lstat(KEYBOARD_LAYOUT_FILE)
        if not stat.S_ISREG(info.st_mode) or stat.S_ISLNK(info.st_mode):
            return DEFAULT_KEYBOARD_LAYOUT_ID
        with open(KEYBOARD_LAYOUT_FILE, "r", encoding="utf-8") as handle:
            layout_id = handle.read(64).strip()
    except (FileNotFoundError, OSError, UnicodeError):
        return DEFAULT_KEYBOARD_LAYOUT_ID
    return layout_id if layout_id in KEYBOARD_LAYOUT_ID_SET else DEFAULT_KEYBOARD_LAYOUT_ID


def write_keyboard_layout_id(layout_id: str) -> None:
    if layout_id not in KEYBOARD_LAYOUT_ID_SET:
        raise ValueError("invalid keyboard layout id")
    directory = os.path.dirname(KEYBOARD_LAYOUT_FILE)
    os.makedirs(directory, mode=0o700, exist_ok=True)
    temporary = f"{KEYBOARD_LAYOUT_FILE}.tmp.{secrets.token_hex(8)}"
    try:
        with open(temporary, "x", encoding="utf-8") as handle:
            os.fchmod(handle.fileno(), 0o600)
            handle.write(layout_id)
            handle.write("\n")
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(temporary, KEYBOARD_LAYOUT_FILE)
    finally:
        try:
            os.unlink(temporary)
        except FileNotFoundError:
            pass
    try:
        directory_fd = os.open(directory, os.O_RDONLY | getattr(os, "O_DIRECTORY", 0))
    except OSError:
        return
    try:
        os.fsync(directory_fd)
    finally:
        os.close(directory_fd)


def queue_keyboard_session_restart(
    layout_id: str,
    request_path: str = KEYBOARD_SESSION_RESTART_REQUEST,
) -> None:
    if layout_id not in KEYBOARD_LAYOUT_ID_SET:
        raise ValueError("invalid keyboard layout for session restart")
    info = os.lstat(request_path)
    if not stat.S_ISFIFO(info.st_mode) or stat.S_ISLNK(info.st_mode):
        raise ValueError("keyboard session restart request must be a FIFO")
    if stat.S_IMODE(info.st_mode) != 0o600:
        raise ValueError("keyboard session restart FIFO must be private")
    descriptor = os.open(
        request_path,
        os.O_WRONLY | os.O_NONBLOCK | getattr(os, "O_NOFOLLOW", 0),
    )
    try:
        opened = os.fstat(descriptor)
        if (
            not stat.S_ISFIFO(opened.st_mode)
            or opened.st_ino != info.st_ino
            or opened.st_dev != info.st_dev
        ):
            raise ValueError("keyboard session restart FIFO changed during request")
        payload = (layout_id + "\n").encode("ascii")
        if os.write(descriptor, payload) != len(payload):
            raise OSError("incomplete keyboard session restart request")
    finally:
        os.close(descriptor)


def keyboard_layout_snapshot() -> dict:
    configured_layout_id = read_keyboard_layout_id()
    applied_layout_id = os.environ.get(
        "ORDAX_KEYBOARD_LAYOUT_ID",
        DEFAULT_KEYBOARD_LAYOUT_ID,
    )
    if applied_layout_id not in KEYBOARD_LAYOUT_ID_SET:
        applied_layout_id = DEFAULT_KEYBOARD_LAYOUT_ID
    return {
        "configuredLayoutId": configured_layout_id,
        "appliedLayoutId": applied_layout_id,
        "supportedLayoutIds": list(KEYBOARD_LAYOUT_IDS),
        "restartRequired": configured_layout_id != applied_layout_id,
    }


def initial_first_run_state() -> dict:
    return {
        "schema": "ordax.first-run-state/1",
        "completed": False,
        "locale": "pt-BR",
        "timeZone": "America/Bahia",
        "accountMode": None,
    }


def valid_first_run_cursor(value: object) -> bool:
    return (
        isinstance(value, dict)
        and set(value) == {"schema", "step"}
        and value["schema"] == "ordax.first-run-cursor/1"
        and isinstance(value["step"], str)
        and value["step"] in FIRST_RUN_CURSOR_STEPS
    )


def read_first_run_cursor() -> dict:
    fallback = {"schema": "ordax.first-run-cursor/1", "step": "welcome"}
    try:
        with open(FIRST_RUN_CURSOR_FILE, "r", encoding="utf-8") as handle:
            payload = json.load(handle)
    except (FileNotFoundError, OSError, UnicodeError, json.JSONDecodeError):
        return fallback
    if valid_first_run_cursor(payload):
        return payload
    if (
        isinstance(payload, dict)
        and set(payload) == {"schema", "step"}
        and payload["schema"] == "ordax.first-run-cursor/1"
        and payload["step"] in FIRST_RUN_CURSOR_LATER_STEPS
    ):
        return {"schema": "ordax.first-run-cursor/1", "step": "account"}
    return fallback


def write_first_run_cursor(value: dict) -> None:
    if not valid_first_run_cursor(value):
        raise ValueError("invalid first-run cursor")
    directory = os.path.dirname(FIRST_RUN_CURSOR_FILE)
    os.makedirs(directory, mode=0o700, exist_ok=True)
    with _FIRST_RUN_WRITE_LOCK:
        if read_first_run_state()["completed"]:
            raise ValueError("cannot checkpoint a completed first-run")
        if os.path.islink(FIRST_RUN_CURSOR_FILE):
            raise ValueError("first-run cursor cannot be a symlink")
        temporary = f"{FIRST_RUN_CURSOR_FILE}.tmp.{secrets.token_hex(8)}"
        try:
            with open(temporary, "x", encoding="utf-8") as handle:
                os.fchmod(handle.fileno(), 0o600)
                json.dump(value, handle, separators=(",", ":"), sort_keys=True)
                handle.write("\n")
                handle.flush()
                os.fsync(handle.fileno())
            os.replace(temporary, FIRST_RUN_CURSOR_FILE)
        finally:
            try:
                os.unlink(temporary)
            except FileNotFoundError:
                pass
        _fsync_first_run_directory(directory)


def valid_first_run_state(value: object) -> bool:
    if not isinstance(value, dict) or set(value) not in ({
        "schema", "completed", "locale", "timeZone", "accountMode"
    }, {"schema", "completed", "locale", "timeZone", "accountMode", "systemTerms"}):
        return False
    if value.get("schema") != "ordax.first-run-state/1":
        return False
    if not isinstance(value.get("completed"), bool):
        return False
    if value.get("locale") not in FIRST_RUN_LOCALES:
        return False
    if value.get("timeZone") not in FIRST_RUN_TIME_ZONES:
        return False
    if "systemTerms" in value:
        terms = value["systemTerms"]
        if (value["completed"] is not True or not isinstance(terms, dict)
                or set(terms) != {"documentId", "version", "status", "accepted"}
                or terms.get("documentId") != "ordax-os-terms"
                or terms.get("status") != "draft" or terms.get("accepted") is not True
                or not isinstance(terms.get("version"), str)
                or re.fullmatch(r"draft-[A-Za-z0-9._-]{1,64}", terms["version"]) is None):
            return False
    account_mode = value.get("accountMode")
    if value["completed"]:
        return account_mode in FIRST_RUN_ACCOUNT_MODES
    return account_mode is None


def read_first_run_state() -> dict:
    try:
        with open(FIRST_RUN_FILE, "r", encoding="utf-8") as handle:
            payload = json.load(handle)
    except FileNotFoundError:
        return initial_first_run_state()
    except (OSError, UnicodeError, json.JSONDecodeError):
        return initial_first_run_state()
    return payload if valid_first_run_state(payload) else initial_first_run_state()


def _fsync_first_run_directory(directory: str) -> None:
    fd = os.open(directory, os.O_RDONLY | getattr(os, "O_DIRECTORY", 0))
    try:
        os.fsync(fd)
    finally:
        os.close(fd)


def write_first_run_state(state_value: dict) -> None:
    if not valid_first_run_state(state_value):
        raise ValueError("invalid first-run state")
    directory = os.path.dirname(FIRST_RUN_FILE)
    os.makedirs(directory, mode=0o700, exist_ok=True)
    with _FIRST_RUN_WRITE_LOCK:
        # A completed First Run receipt cannot be modified through OOBE:
        # later settings and identity changes have their own system owners.
        try:
            if os.path.islink(FIRST_RUN_FILE):
                raise ValueError("first-run receipt cannot be a symlink")
            with open(FIRST_RUN_FILE, "r", encoding="utf-8") as handle:
                previous = json.load(handle)
        except FileNotFoundError:
            previous = None
        except (json.JSONDecodeError, UnicodeError) as exc:
            raise ValueError("existing first-run receipt unreadable") from exc
        if previous is not None:
            if not valid_first_run_state(previous):
                raise ValueError("existing first-run receipt invalid")
            if previous["completed"]:
                if previous == state_value:
                    # Reconfirm durability even after an earlier uncertain reply.
                    _fsync_first_run_directory(directory)
                    return
                raise ValueError("completed first-run receipt cannot be overwritten")

        temporary = f"{FIRST_RUN_FILE}.tmp.{secrets.token_hex(8)}"
        try:
            with open(temporary, "x", encoding="utf-8") as handle:
                os.fchmod(handle.fileno(), 0o600)
                json.dump(state_value, handle, separators=(",", ":"), sort_keys=True, allow_nan=False)
                handle.write("\n")
                handle.flush()
                os.fsync(handle.fileno())
            os.replace(temporary, FIRST_RUN_FILE)
        finally:
            try:
                os.unlink(temporary)
            except FileNotFoundError:
                pass
        # This must raise if durable directory flush cannot be completed.
        _fsync_first_run_directory(directory)


def valid_device_display_name(value: object) -> bool:
    if not isinstance(value, str):
        return False
    normalized = " ".join(value.strip().split())
    return (
        1 <= len(normalized) <= 120
        and all(ord(char) >= 32 and char != "\x7f" for char in normalized)
    )


def normalize_device_display_name(value: str) -> str:
    if not valid_device_display_name(value):
        raise ValueError("invalid device display name")
    return " ".join(value.strip().split())


def initial_device_profile() -> dict:
    return {
        "schema": "ordax.device-profile/1",
        "devicePublicId": f"ordax-{secrets.token_hex(16)}",
        "displayName": "Meu OrdaX",
    }


def valid_device_profile(value: object) -> bool:
    return (
        isinstance(value, dict)
        and set(value) == {"schema", "devicePublicId", "displayName"}
        and value.get("schema") == "ordax.device-profile/1"
        and isinstance(value.get("devicePublicId"), str)
        and re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9._:-]{7,159}", value["devicePublicId"]) is not None
        and valid_device_display_name(value.get("displayName"))
    )


def write_device_profile(profile: dict) -> None:
    if not valid_device_profile(profile):
        raise ValueError("invalid device profile")
    directory = os.path.dirname(DEVICE_PROFILE_FILE)
    os.makedirs(directory, mode=0o700, exist_ok=True)
    temporary = f"{DEVICE_PROFILE_FILE}.tmp.{secrets.token_hex(8)}"
    try:
        flags = os.O_CREAT | os.O_EXCL | os.O_WRONLY
        if hasattr(os, "O_NOFOLLOW"):
            flags |= os.O_NOFOLLOW
        descriptor = os.open(temporary, flags, 0o600)
        with os.fdopen(descriptor, "w", encoding="utf-8") as handle:
            json.dump(profile, handle, separators=(",", ":"), sort_keys=True, allow_nan=False)
            handle.write("\n")
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(temporary, DEVICE_PROFILE_FILE)
        os.chmod(DEVICE_PROFILE_FILE, 0o600)
    finally:
        try:
            os.unlink(temporary)
        except FileNotFoundError:
            pass
    try:
        directory_fd = os.open(directory, os.O_RDONLY | getattr(os, "O_DIRECTORY", 0))
    except OSError:
        return
    try:
        os.fsync(directory_fd)
    finally:
        os.close(directory_fd)


def read_device_profile() -> dict:
    try:
        st = os.stat(DEVICE_PROFILE_FILE, follow_symlinks=False)
        if not stat.S_ISREG(st.st_mode) or st.st_mode & 0o077:
            raise ValueError("device profile permissions are unsafe")
        with open(DEVICE_PROFILE_FILE, "r", encoding="utf-8") as handle:
            payload = json.load(handle)
        if not valid_device_profile(payload):
            raise ValueError("device profile is invalid")
        return payload
    except FileNotFoundError:
        profile = initial_device_profile()
        write_device_profile(profile)
        return profile


def valid_local_session_secret(value: object) -> bool:
    return (
        isinstance(value, str)
        and LOCAL_SESSION_SECRET_MIN_CHARS <= len(value) <= LOCAL_SESSION_SECRET_MAX_CHARS
        and "\x00" not in value
        and bool(value.strip())
    )


def derive_local_session_verifier(secret: str, salt: bytes) -> bytes:
    if not valid_local_session_secret(secret):
        raise ValueError("invalid local session secret")
    if not isinstance(salt, bytes) or len(salt) != 32:
        raise ValueError("invalid local session salt")
    return hashlib.scrypt(
        secret.encode("utf-8"),
        salt=salt,
        n=LOCAL_SESSION_SCRYPT_N,
        r=LOCAL_SESSION_SCRYPT_R,
        p=LOCAL_SESSION_SCRYPT_P,
        maxmem=LOCAL_SESSION_SCRYPT_MAXMEM,
        dklen=LOCAL_SESSION_SCRYPT_DKLEN,
    )


def valid_local_session_credential(value: object) -> bool:
    if not isinstance(value, dict) or set(value) != {
        "schema", "kdf", "n", "r", "p", "saltHex", "verifierHex"
    }:
        return False
    if value.get("schema") != "ordax.local-session-credential/1" or value.get("kdf") != "scrypt":
        return False
    if (
        value.get("n") != LOCAL_SESSION_SCRYPT_N
        or value.get("r") != LOCAL_SESSION_SCRYPT_R
        or value.get("p") != LOCAL_SESSION_SCRYPT_P
    ):
        return False
    salt_hex = value.get("saltHex")
    verifier_hex = value.get("verifierHex")
    return (
        isinstance(salt_hex, str)
        and re.fullmatch(r"[0-9a-f]{64}", salt_hex) is not None
        and isinstance(verifier_hex, str)
        and re.fullmatch(r"[0-9a-f]{64}", verifier_hex) is not None
    )


def local_session_credential_present() -> bool:
    """Only a missing directory entry permits an unconfigured session."""
    try:
        os.lstat(LOCAL_SESSION_CREDENTIAL_FILE)
    except FileNotFoundError:
        return False
    except OSError:
        return True
    return True


def read_local_session_credential() -> dict | None:
    try:
        initial = os.lstat(LOCAL_SESSION_CREDENTIAL_FILE)
    except FileNotFoundError:
        return None
    except OSError as exc:
        raise ValueError("local session credential is unreadable") from exc

    def validate_file(metadata):
        if (not stat.S_ISREG(metadata.st_mode)
            or stat.S_IMODE(metadata.st_mode) != 0o600
            or metadata.st_uid != os.geteuid()
            or metadata.st_nlink != 1
            or not 0 < metadata.st_size <= MAX_LOCAL_SESSION_CREDENTIAL_BYTES):
            raise ValueError("local session credential file is unsafe")

    validate_file(initial)
    try:
        descriptor = os.open(
            LOCAL_SESSION_CREDENTIAL_FILE,
            os.O_RDONLY | getattr(os, "O_NOFOLLOW", 0)
            | getattr(os, "O_NONBLOCK", 0)
            | getattr(os, "O_CLOEXEC", 0),
        )
        with os.fdopen(descriptor, "rb") as handle:
            opened = os.fstat(handle.fileno())
            validate_file(opened)
            if (initial.st_dev, initial.st_ino) != (opened.st_dev, opened.st_ino):
                raise ValueError("local session credential changed while opening")
            raw = handle.read(MAX_LOCAL_SESSION_CREDENTIAL_BYTES + 1)
        if len(raw) > MAX_LOCAL_SESSION_CREDENTIAL_BYTES:
            raise ValueError("local session credential exceeds byte limit")
        payload = json.loads(raw.decode("utf-8"))
    except (OSError, UnicodeError, json.JSONDecodeError) as exc:
        raise ValueError("local session credential is unreadable") from exc
    if not valid_local_session_credential(payload):
        raise ValueError("local session credential is invalid")
    return payload


def write_local_session_credential(secret: str) -> None:
    if not valid_local_session_secret(secret):
        raise ValueError("invalid local session secret")
    salt = secrets.token_bytes(32)
    verifier = derive_local_session_verifier(secret, salt)
    payload = {
        "schema": "ordax.local-session-credential/1",
        "kdf": "scrypt",
        "n": LOCAL_SESSION_SCRYPT_N,
        "r": LOCAL_SESSION_SCRYPT_R,
        "p": LOCAL_SESSION_SCRYPT_P,
        "saltHex": salt.hex(),
        "verifierHex": verifier.hex(),
    }
    directory = os.path.dirname(LOCAL_SESSION_CREDENTIAL_FILE)
    os.makedirs(directory, mode=0o700, exist_ok=True)
    temporary = (
        f"{LOCAL_SESSION_CREDENTIAL_FILE}.tmp."
        f"{os.getpid()}.{threading.get_ident()}"
    )
    descriptor = os.open(
        temporary,
        os.O_WRONLY
        | os.O_CREAT
        | os.O_EXCL
        | getattr(os, "O_NOFOLLOW", 0)
        | getattr(os, "O_CLOEXEC", 0),
        0o600,
    )
    try:
        with os.fdopen(descriptor, "w", encoding="utf-8", closefd=True) as handle:
            json.dump(payload, handle, separators=(",", ":"), sort_keys=True, allow_nan=False)
            handle.write("\n")
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(temporary, LOCAL_SESSION_CREDENTIAL_FILE)
    finally:
        try:
            os.unlink(temporary)
        except FileNotFoundError:
            pass
    try:
        directory_fd = os.open(directory, os.O_RDONLY | getattr(os, "O_DIRECTORY", 0))
    except OSError:
        return
    try:
        os.fsync(directory_fd)
    finally:
        os.close(directory_fd)


def verify_local_session_secret(secret: str) -> bool:
    credential = read_local_session_credential()
    if credential is None or not valid_local_session_secret(secret):
        return False
    salt = bytes.fromhex(credential["saltHex"])
    expected = bytes.fromhex(credential["verifierHex"])
    actual = derive_local_session_verifier(secret, salt)
    return hmac.compare_digest(actual, expected)


def remove_local_session_credential() -> None:
    try:
        os.unlink(LOCAL_SESSION_CREDENTIAL_FILE)
    except FileNotFoundError:
        return
    directory = os.path.dirname(LOCAL_SESSION_CREDENTIAL_FILE)
    try:
        directory_fd = os.open(directory, os.O_RDONLY | getattr(os, "O_DIRECTORY", 0))
    except OSError:
        return
    try:
        os.fsync(directory_fd)
    finally:
        os.close(directory_fd)


def lock_local_session_for_power(server) -> bool:
    """Lock the session before suspend/hibernate, never after resume.

    Suspend freezes the machine exactly as it was: without this, waking
    the notebook returned an unlocked Surface with the account vault
    still open in memory, defeating the lock screen for anyone who
    opens the lid. Only a configured credential can lock; with none
    there is nothing to protect and power proceeds unchanged. Returns
    True when the session is locked after the call.
    """
    with server.local_session_lock:
        if getattr(server, "local_session_locked", False):
            return True
        if not local_session_credential_present():
            return False
        server.local_session_locked = True
        gateway = getattr(server, "account_gateway", None)
        if gateway is not None:
            gateway.lock_local_session()
        return True


def local_session_snapshot(server) -> dict:
    # Missing or corrupt file bytes must not revoke an already active lock.
    locked = bool(getattr(server, "local_session_locked", False))
    credential_configured = locked or local_session_credential_present()
    return {
        "schema": "ordax.local-session/1",
        "state": "locked" if locked else "unlocked",
        "credentialConfigured": credential_configured,
        "canLock": credential_configured,
        "protectionScope": "surface-session-not-storage-encryption",
    }


def valid_component_state_payload(value: object) -> bool:
    return (
        value is None
        or (
            isinstance(value, str)
            and len(value.encode("utf-8")) <= MAX_COMPONENT_STATE_PAYLOAD
        )
    )


def read_component_state_payload() -> str | None:
    try:
        with open(COMPONENT_STATE_FILE, "rb") as handle:
            raw = handle.read(MAX_COMPONENT_STATE_PAYLOAD + 1)
    except FileNotFoundError:
        return None
    if len(raw) > MAX_COMPONENT_STATE_PAYLOAD:
        raise ValueError("component state payload exceeds maximum size")
    return raw.decode("utf-8", errors="strict")


def write_component_state_payload(payload: str | None) -> None:
    if not valid_component_state_payload(payload):
        raise ValueError("invalid component state payload")
    directory = os.path.dirname(COMPONENT_STATE_FILE)
    os.makedirs(directory, mode=0o700, exist_ok=True)
    if payload is None:
        try:
            os.unlink(COMPONENT_STATE_FILE)
        except FileNotFoundError:
            return
    else:
        temporary = f"{COMPONENT_STATE_FILE}.tmp.{secrets.token_hex(8)}"
        try:
            descriptor = os.open(
                temporary,
                os.O_WRONLY
                | os.O_CREAT
                | os.O_EXCL
                | getattr(os, "O_NOFOLLOW", 0)
                | getattr(os, "O_CLOEXEC", 0),
                0o600,
            )
            with os.fdopen(descriptor, "w", encoding="utf-8", closefd=True) as handle:
                handle.write(payload)
                handle.flush()
                os.fsync(handle.fileno())
            os.replace(temporary, COMPONENT_STATE_FILE)
        finally:
            try:
                os.unlink(temporary)
            except FileNotFoundError:
                pass
    try:
        directory_fd = os.open(directory, os.O_RDONLY | getattr(os, "O_DIRECTORY", 0))
    except OSError:
        return
    try:
        os.fsync(directory_fd)
    finally:
        os.close(directory_fd)

def valid_sync_state_payload(value: object) -> bool:
    return (
        value is None
        or (
            isinstance(value, str)
            and len(value.encode("utf-8")) <= MAX_SYNC_STATE_PAYLOAD
        )
    )


def read_sync_state_payload() -> str | None:
    try:
        with open(SYNC_STATE_FILE, "r", encoding="utf-8") as handle:
            payload = handle.read(MAX_SYNC_STATE_PAYLOAD + 1)
    except FileNotFoundError:
        return None
    except (OSError, UnicodeError):
        return None
    return payload if valid_sync_state_payload(payload) else None


def write_sync_state_payload(payload: str | None) -> None:
    if not valid_sync_state_payload(payload):
        raise ValueError("invalid sync state payload")
    directory = os.path.dirname(SYNC_STATE_FILE)
    os.makedirs(directory, mode=0o700, exist_ok=True)
    if payload is None:
        try:
            os.unlink(SYNC_STATE_FILE)
        except FileNotFoundError:
            return
    else:
        temporary = f"{SYNC_STATE_FILE}.tmp.{secrets.token_hex(8)}"
        try:
            with open(temporary, "x", encoding="utf-8") as handle:
                handle.write(payload)
                handle.flush()
                os.fsync(handle.fileno())
            os.replace(temporary, SYNC_STATE_FILE)
        finally:
            try:
                os.unlink(temporary)
            except FileNotFoundError:
                pass
    try:
        directory_fd = os.open(directory, os.O_RDONLY | getattr(os, "O_DIRECTORY", 0))
    except OSError:
        return
    try:
        os.fsync(directory_fd)
    finally:
        os.close(directory_fd)


def valid_sync_checkpoint(value: object) -> bool:
    if value is None:
        return True
    if not isinstance(value, dict) or set(value) != {"subjectId", "cursor", "revisions"}:
        return False
    subject_id = value.get("subjectId")
    cursor = value.get("cursor")
    revisions = value.get("revisions")
    if not isinstance(subject_id, str) or not (1 <= len(subject_id) <= 200):
        return False
    if isinstance(cursor, bool) or not isinstance(cursor, int) or cursor < 0 or cursor > 9007199254740991:
        return False
    if not isinstance(revisions, dict) or len(revisions) > 64:
        return False
    for object_id, revision in revisions.items():
        if not isinstance(object_id, str) or not (1 <= len(object_id) <= 240):
            return False
        if isinstance(revision, bool) or not isinstance(revision, int) or revision < 0 or revision > 9007199254740991:
            return False
    return True


def read_sync_checkpoint() -> dict | None:
    try:
        with open(SYNC_CHECKPOINT_FILE, "r", encoding="utf-8") as handle:
            value = json.load(handle)
    except FileNotFoundError:
        return None
    except (OSError, UnicodeError, json.JSONDecodeError):
        return None
    return value if valid_sync_checkpoint(value) else None


def write_sync_checkpoint(value: dict | None) -> None:
    if not valid_sync_checkpoint(value):
        raise ValueError("invalid sync checkpoint")
    directory = os.path.dirname(SYNC_CHECKPOINT_FILE)
    os.makedirs(directory, mode=0o700, exist_ok=True)
    if value is None:
        try:
            os.unlink(SYNC_CHECKPOINT_FILE)
        except FileNotFoundError:
            return
    else:
        temporary = f"{SYNC_CHECKPOINT_FILE}.tmp.{secrets.token_hex(8)}"
        try:
            with open(temporary, "x", encoding="utf-8") as handle:
                os.fchmod(handle.fileno(), 0o600)
                json.dump(value, handle, separators=(",", ":"), sort_keys=True, allow_nan=False)
                handle.write("\n")
                handle.flush()
                os.fsync(handle.fileno())
            os.replace(temporary, SYNC_CHECKPOINT_FILE)
            os.chmod(SYNC_CHECKPOINT_FILE, 0o600)
        finally:
            try:
                os.unlink(temporary)
            except FileNotFoundError:
                pass
    try:
        directory_fd = os.open(directory, os.O_RDONLY | getattr(os, "O_DIRECTORY", 0))
    except OSError:
        return
    try:
        os.fsync(directory_fd)
    finally:
        os.close(directory_fd)


def valid_diagnostic_journal_payload(value: object) -> bool:
    return (
        value is None
        or (
            isinstance(value, str)
            and len(value.encode("utf-8")) <= MAX_DIAGNOSTIC_JOURNAL_PAYLOAD
        )
    )


STATE_TEMPORARY_RE = re.compile(r"\.tmp\.(?:[0-9]+\.)?[0-9a-f]{16}")


def remove_state_temporaries(directory: str | None = None) -> int:
    """Drop this host's half-written state files; only their exact name shape."""
    directory = directory or os.path.dirname(DIAGNOSTIC_JOURNAL_FILE)
    removed = 0
    try:
        with os.scandir(directory) as entries:
            for entry in entries:
                stem, _, _token = entry.name.partition(".tmp.")
                if (STATE_TEMPORARY_RE.fullmatch(entry.name[len(stem):])
                        and entry.is_file(follow_symlinks=False)):
                    os.unlink(entry.path)
                    removed += 1
    except OSError:
        # Leftovers cost a few kilobytes; they never stop the Surface.
        pass
    return removed


def install_termination_cleanup() -> None:
    """The launcher stops this host with SIGTERM, often in the middle of a write.

    The state file itself is never at risk (it is only ever replaced whole),
    but the unfinished copy used to stay on the stick after every restart.
    """
    def terminate(signum: int, _frame: object) -> None:
        remove_state_temporaries()
        signal.signal(signum, signal.SIG_DFL)
        os.kill(os.getpid(), signum)

    signal.signal(signal.SIGTERM, terminate)


def read_diagnostic_journal_payload() -> str | None:
    try:
        with open(DIAGNOSTIC_JOURNAL_FILE, "rb") as handle:
            raw = handle.read(MAX_DIAGNOSTIC_JOURNAL_PAYLOAD + 1)
    except FileNotFoundError:
        return None
    if len(raw) > MAX_DIAGNOSTIC_JOURNAL_PAYLOAD:
        raise ValueError("diagnostic journal payload exceeds maximum size")
    return raw.decode("utf-8", errors="strict")


def write_diagnostic_journal_payload(payload: str | None) -> None:
    if not valid_diagnostic_journal_payload(payload):
        raise ValueError("invalid diagnostic journal payload")

    directory = os.path.dirname(DIAGNOSTIC_JOURNAL_FILE)
    os.makedirs(directory, mode=0o700, exist_ok=True)
    if payload is None:
        try:
            os.unlink(DIAGNOSTIC_JOURNAL_FILE)
        except FileNotFoundError:
            pass
    else:
        encoded = payload.encode("utf-8")
        temporary = (
            f"{DIAGNOSTIC_JOURNAL_FILE}.tmp.{secrets.token_hex(8)}"
        )
        descriptor = None
        try:
            descriptor = os.open(
                temporary,
                os.O_WRONLY
                | os.O_CREAT
                | os.O_EXCL
                | getattr(os, "O_NOFOLLOW", 0)
                | getattr(os, "O_CLOEXEC", 0),
                0o600,
            )
            with os.fdopen(descriptor, "wb", closefd=True) as handle:
                descriptor = None
                handle.write(encoded)
                handle.flush()
                os.fsync(handle.fileno())
            os.replace(temporary, DIAGNOSTIC_JOURNAL_FILE)
        finally:
            if descriptor is not None:
                os.close(descriptor)
            try:
                os.unlink(temporary)
            except FileNotFoundError:
                pass

    try:
        directory_fd = os.open(directory, os.O_RDONLY | getattr(os, "O_DIRECTORY", 0))
    except OSError:
        return
    try:
        os.fsync(directory_fd)
    finally:
        os.close(directory_fd)


def parse_meminfo(text: str) -> tuple[int, int]:
    fields: dict[str, int] = {}
    for line in text.splitlines():
        if ":" not in line:
            continue
        name, raw_value = line.split(":", 1)
        parts = raw_value.strip().split()
        if not parts:
            continue
        try:
            value = int(parts[0])
        except ValueError:
            continue
        if value < 0:
            continue
        unit = parts[1] if len(parts) > 1 else ""
        if unit not in {"", "kB"}:
            continue
        fields[name] = value * 1024 if unit == "kB" else value

    total = fields.get("MemTotal")
    available = fields.get("MemAvailable")
    if total is None or available is None or available > total:
        raise ValueError("required memory metrics are unavailable")
    return total, available


FOLDER_SCAN_ENTRIES = 40_000
FOLDER_SCAN_SECONDS = 60
_folder_scan: tuple[float, str, list[dict]] | None = None


def read_user_folders(user_root: str) -> list[dict]:
    """How much each of the person's own folders holds; recounted at most once a minute."""
    global _folder_scan
    if _folder_scan and _folder_scan[1] == user_root and time.monotonic() - _folder_scan[0] < FOLDER_SCAN_SECONDS:
        return _folder_scan[2]
    folders, left = [], FOLDER_SCAN_ENTRIES
    with os.scandir(user_root) as entries:
        names = sorted(entry.name for entry in entries
                       if entry.is_dir(follow_symlinks=False) and not entry.name.startswith("."))[:32]
    for name in names:
        size, pending = 0, [os.path.join(user_root, name)]
        while pending and left > 0:
            try:
                with os.scandir(pending.pop()) as entries:
                    for entry in entries:
                        left -= 1
                        if entry.is_dir(follow_symlinks=False):
                            pending.append(entry.path)
                        elif entry.is_file(follow_symlinks=False):
                            size += entry.stat(follow_symlinks=False).st_size
            except OSError:
                continue
        folders.append({"name": name[:120], "bytes": size})
    folders.sort(key=lambda folder: -folder["bytes"])
    _folder_scan = (time.monotonic(), user_root, folders)
    return folders


def read_machine(proc_root: str, sys_root: str) -> dict:
    """What this computer answers about itself; anything it does not know is left out."""
    seen: dict = {}
    try:
        with open(os.path.join(proc_root, "loadavg"), encoding="utf-8") as handle:
            load = float(handle.read().split()[0])
        seen["processorLoadPercent"] = min(100, max(0, round(load / (os.cpu_count() or 1) * 100)))
    except (OSError, ValueError, IndexError):
        pass
    degrees = []
    for path in glob.glob(os.path.join(sys_root, "class/thermal/thermal_zone*/temp")):
        try:
            with open(path, encoding="ascii") as handle:
                degrees.append(round(int(handle.read()) / 1000))
        except (OSError, ValueError):
            continue
    if degrees and 0 < max(degrees) < 200:
        seen["temperatureCelsius"] = max(degrees)
    machine = {}
    try:
        with open(os.path.join(sys_root, "class/dmi/id/product_name"), encoding="utf-8") as handle:
            machine["model"] = " ".join(handle.read().split())[:120]
    except (OSError, ValueError):
        pass
    try:
        with open(os.path.join(proc_root, "cpuinfo"), encoding="utf-8") as handle:
            name = next((line.split(":", 1)[1] for line in handle if line.startswith("model name")), "")
        machine["processor"] = " ".join(re.sub(r"\((?:R|TM)\)|CPU", " ", name).split())[:120]
    except (OSError, ValueError):
        pass
    machine = {key: value for key, value in machine.items() if value}
    if machine:
        seen["machine"] = machine
    return seen


def read_system_metrics(user_root: str, proc_root: str = "/proc", sys_root: str = "/sys") -> dict:
    with open(os.path.join(proc_root, "uptime"), "r", encoding="utf-8") as handle:
        uptime_parts = handle.read().strip().split()
    if not uptime_parts:
        raise ValueError("uptime metric is unavailable")
    uptime_value = float(uptime_parts[0])
    if not math.isfinite(uptime_value) or uptime_value < 0:
        raise ValueError("uptime metric is invalid")

    with open(os.path.join(proc_root, "meminfo"), "r", encoding="utf-8") as handle:
        memory_total, memory_available = parse_meminfo(handle.read())

    os.makedirs(user_root, mode=0o700, exist_ok=True)
    storage = os.statvfs(user_root)
    block_size = storage.f_frsize or storage.f_bsize
    storage_total = max(0, int(storage.f_blocks) * int(block_size))
    storage_free = max(0, int(storage.f_bavail) * int(block_size))
    storage_free = min(storage_free, storage_total)

    return {
        "uptimeSeconds": max(0, int(uptime_value)),
        "memoryTotalBytes": memory_total,
        "memoryAvailableBytes": memory_available,
        "userStorageTotalBytes": storage_total,
        "userStorageFreeBytes": storage_free,
        "userFolders": read_user_folders(user_root),
        **read_machine(proc_root, sys_root),
    }


def _optional_release_sha(path: str) -> str | None:
    try:
        value = read_small_text(path, 128).strip()
    except OSError:
        return None
    if not value:
        return None
    if re.fullmatch(r"[0-9a-f]{40}", value) is None:
        raise ValueError(f"invalid portable release identity at {path}")
    return value


def read_recovery_status(
    state_root: str | None = None,
    esp_root: str = "/ordax-esp",
    environment: dict[str, str] | None = None,
) -> dict:
    env = os.environ if environment is None else environment
    layout = env.get("ORDAX_STABLE_LAYOUT", "")
    if layout != "portable-v2":
        raise ValueError("recovery status is only available for portable-v2 Stable runtime")

    root = state_root or env.get("ORDAX_PORTABLE_STATE_ROOT", "/state")
    activation_root = os.path.join(root, "ordax", "portable-release")
    running_source = env.get("ORDAX_SOURCE_SHA", "").strip()
    if re.fullmatch(r"[0-9a-f]{40}", running_source) is None:
        raise ValueError("running Stable source identity is unavailable")
    boot_slot = env.get("ORDAX_BOOT_SLOT", "unknown").strip()
    if boot_slot not in {"current", "known-good", "candidate"}:
        boot_slot = "unknown"

    current = _optional_release_sha(os.path.join(activation_root, "current"))
    known_good = _optional_release_sha(os.path.join(activation_root, "known-good"))
    candidate = _optional_release_sha(os.path.join(activation_root, "candidate"))
    transaction_present = os.path.isfile(
        os.path.join(activation_root, "activation-transaction.json")
    )

    recovery_entry = os.path.join(
        esp_root,
        "loader",
        "entries",
        "ordax-portable-recovery.conf",
    )
    if not os.path.exists(esp_root):
        recovery_entry_status = "unavailable"
    elif not os.path.isfile(recovery_entry):
        recovery_entry_status = "missing"
    else:
        try:
            recovery_text = read_small_text(recovery_entry, 8192)
        except OSError:
            recovery_entry_status = "invalid"
        else:
            required = (
                "linux /ordax/vmlinuz",
                "initrd /ordax/initrd.gz",
                "rdinit=/sbin/ordax-portable-init",
                "ordax.mode=recovery",
            )
            recovery_entry_status = (
                "verified"
                if all(marker in recovery_text for marker in required)
                else "invalid"
            )

    return {
        "schema": "ordax.recovery-status/1",
        "layout": "portable-v2",
        "bootSlot": boot_slot,
        "runningSourceSha": running_source,
        "currentSha": current,
        "knownGoodSha": known_good,
        "candidateSha": candidate,
        "transactionPresent": transaction_present,
        "recoveryEntryStatus": recovery_entry_status,
        "policy": "local-read-only",
        "automaticNetwork": False,
        "automaticMutation": False,
    }


def _power_supply_int(path: str, name: str) -> int | None:
    raw = read_small_text(os.path.join(path, name), 32)
    try:
        return int(raw)
    except ValueError:
        return None


def _power_supply_counters(path: str) -> dict | None:
    """Energy (uWh/uW) or charge (uAh/uA) counters of one battery.

    Returns one unit family only: mixing uWh and uAh weights across
    batteries would silently skew the aggregate percent and runtime.
    """
    for family, now_name, full_names, rate_name in (
        ("energy", "energy_now", ("energy_full", "energy_full_design"), "power_now"),
        ("charge", "charge_now", ("charge_full", "charge_full_design"), "current_now"),
    ):
        now = _power_supply_int(path, now_name)
        if now is None or now < 0:
            continue
        for full_name in full_names:
            full = _power_supply_int(path, full_name)
            if full is None or full <= 0:
                continue
            rate = _power_supply_int(path, rate_name)
            return {
                "family": family,
                "now": now,
                "full": full,
                "rate": abs(rate) if rate else None,
            }
    return None


def read_power_supply_percent(path: str) -> int | None:
    raw_capacity = read_small_text(os.path.join(path, "capacity"), 16)
    try:
        capacity = int(raw_capacity)
    except ValueError:
        capacity = -1
    if 0 <= capacity <= 100:
        return capacity
    counters = _power_supply_counters(path)
    if counters is None:
        return None
    return max(0, min(100, int(round((counters["now"] * 100) / counters["full"]))))


def _thermal_celsius(raw_milli: int | None) -> float | None:
    if raw_milli is None:
        return None
    celsius = raw_milli / 1000.0
    # A zone outside this band is a broken/absent sensor, not weather:
    # never present it as a real temperature.
    if not -40.0 <= celsius <= 150.0:
        return None
    return round(celsius, 1)


def read_thermal_status(
    sys_class_thermal: str = "/sys/class/thermal",
    battery_temps_celsius: list[float] | None = None,
) -> dict | None:
    """Hottest valid thermal zone (or battery sensor), honestly named."""
    candidates: list[tuple[float, str]] = []
    try:
        names = sorted(os.listdir(sys_class_thermal))
    except OSError:
        names = []
    for name in names[:64]:
        if not name.startswith("thermal_zone"):
            continue
        path = os.path.join(sys_class_thermal, name)
        if not os.path.isdir(path):
            continue
        celsius = _thermal_celsius(_power_supply_int(path, "temp"))
        if celsius is None:
            continue
        zone_type = read_small_text(os.path.join(path, "type"), 64).strip().lower()
        source = zone_type if re.fullmatch(r"[a-z0-9][a-z0-9_.-]{0,31}", zone_type) else "thermal-zone"
        candidates.append((celsius, source))
    for celsius in battery_temps_celsius or []:
        candidates.append((celsius, "battery"))
    if not candidates:
        return None
    celsius, source = max(candidates)
    return {"celsius": celsius, "source": source}


def read_power_status(
    sys_class_power_supply: str = "/sys/class/power_supply",
    sys_class_thermal: str = "/sys/class/thermal",
) -> dict:
    try:
        names = sorted(os.listdir(sys_class_power_supply))
    except FileNotFoundError:
        return {
            "battery": None,
            "externalPower": None,
            "thermal": read_thermal_status(sys_class_thermal),
        }
    except OSError as exc:
        raise ValueError("power supply inventory is unavailable") from exc

    batteries = []
    external_online = []
    battery_temps: list[float] = []
    for name in names[:64]:
        path = os.path.join(sys_class_power_supply, name)
        if not os.path.isdir(path):
            continue
        supply_type = read_small_text(os.path.join(path, "type"), 64).strip().lower()
        if supply_type == "battery":
            present = read_small_text(os.path.join(path, "present"), 8)
            if present == "0":
                continue
            capacity = read_power_supply_percent(path)
            if capacity is None:
                continue
            raw_status = read_small_text(os.path.join(path, "status"), 64).strip().lower()
            state = {
                "charging": "charging",
                "discharging": "discharging",
                "full": "full",
                "not charging": "not-charging",
            }.get(raw_status, "unknown")
            # power_supply temp is tenths of a degree Celsius.
            raw_temp = _power_supply_int(path, "temp")
            if raw_temp is not None:
                celsius = _thermal_celsius(raw_temp * 100)
                if celsius is not None:
                    battery_temps.append(celsius)
            batteries.append(
                {
                    "percent": capacity,
                    "state": state,
                    "counters": _power_supply_counters(path),
                }
            )
            continue

        raw_online = read_small_text(os.path.join(path, "online"), 8)
        if raw_online == "1":
            external_online.append(True)
        elif raw_online == "0":
            external_online.append(False)

    if batteries:
        # Weighted by real capacity when every battery reports counters
        # of one unit family; a plain average lets a small secondary
        # battery drag the headline percent away from the stored energy.
        percent = None
        minutes_remaining = None
        families = {
            item["counters"]["family"]
            for item in batteries
            if item["counters"] is not None
        }
        if len(families) == 1 and all(item["counters"] for item in batteries):
            total_now = sum(item["counters"]["now"] for item in batteries)
            total_full = sum(item["counters"]["full"] for item in batteries)
            percent = max(0, min(100, int(round((total_now * 100) / total_full))))
            rates = [item["counters"]["rate"] for item in batteries]
            states_now = {item["state"] for item in batteries}
            if all(rate for rate in rates):
                total_rate = sum(rates)
                remaining = None
                if states_now == {"discharging"}:
                    remaining = total_now / total_rate
                elif states_now == {"charging"}:
                    remaining = max(0, total_full - total_now) / total_rate
                if remaining is not None:
                    minutes = int(round(remaining * 60))
                    if 0 <= minutes <= 7 * 24 * 60:
                        minutes_remaining = minutes
        if percent is None:
            percent = int(round(sum(item["percent"] for item in batteries) / len(batteries)))
        states = {item["state"] for item in batteries}
        if "charging" in states:
            state = "charging"
        elif states == {"full"}:
            state = "full"
        elif "discharging" in states:
            state = "discharging"
        elif "not-charging" in states:
            state = "not-charging"
        else:
            state = "unknown"
        battery = {
            "percent": percent,
            "state": state,
            "minutesRemaining": minutes_remaining,
        }
    else:
        battery = None

    external_power = (
        True
        if any(external_online)
        else (False if external_online else None)
    )
    return {
        "battery": battery,
        "externalPower": external_power,
        "thermal": read_thermal_status(sys_class_thermal, battery_temps),
    }


def parse_wireless_signals(text: str) -> dict[str, int]:
    signals: dict[str, int] = {}
    for raw_line in text.splitlines()[2:]:
        if ":" not in raw_line:
            continue
        interface_name, values = raw_line.split(":", 1)
        interface_name = interface_name.strip()
        if not NETWORK_INTERFACE_RE.fullmatch(interface_name):
            continue
        fields = values.split()
        if len(fields) < 3:
            continue
        try:
            level = float(fields[2].rstrip("."))
        except ValueError:
            continue
        if not math.isfinite(level):
            continue
        signal_dbm = int(level)
        if -200 <= signal_dbm <= 0:
            signals[interface_name] = signal_dbm
    return signals


def read_network_status(
    sys_class_net: str = "/sys/class/net",
    proc_net_wireless: str = "/proc/net/wireless",
) -> dict:
    try:
        with open(proc_net_wireless, "r", encoding="utf-8") as handle:
            wireless_signals = parse_wireless_signals(handle.read(65536))
    except (OSError, UnicodeError):
        wireless_signals = {}

    interfaces = []
    try:
        names = sorted(os.listdir(sys_class_net))
    except OSError as exc:
        raise ValueError("network interface inventory is unavailable") from exc

    # The 64-interface contract bound selects by state/kind below, never by
    # enumeration order: a connected cable must not hide behind virtual
    # interfaces that merely sort earlier. Scan stays bounded.
    for name in names[:1024]:
        if name == "lo" or not NETWORK_INTERFACE_RE.fullmatch(name):
            continue
        interface_path = os.path.join(sys_class_net, name)
        if not os.path.isdir(interface_path):
            continue

        is_wifi = os.path.isdir(os.path.join(interface_path, "wireless"))
        interface_type = read_small_text(os.path.join(interface_path, "type"), 32)
        kind = "wifi" if is_wifi else ("ethernet" if interface_type == "1" else "other")

        carrier = read_small_text(os.path.join(interface_path, "carrier"), 8)
        operstate = read_small_text(os.path.join(interface_path, "operstate"), 32)
        if carrier == "1":
            link_state = "connected"
        elif carrier == "0":
            link_state = "disconnected"
        elif operstate == "up":
            link_state = "connected"
        elif operstate in {"down", "dormant", "notpresent", "lowerlayerdown"}:
            link_state = "disconnected"
        else:
            link_state = "unknown"

        interfaces.append(
            {
                "name": name,
                "kind": kind,
                "state": link_state,
                "signalDbm": wireless_signals.get(name) if is_wifi else None,
            }
        )

    def selection_rank(entry: dict) -> tuple[int, int]:
        state_rank = {"connected": 0, "unknown": 1}.get(entry["state"], 2)
        kind_rank = 0 if entry["kind"] in {"ethernet", "wifi"} else 1
        return (state_rank, kind_rank)

    if len(interfaces) > 64:
        selected = {
            id(entry) for entry in sorted(interfaces, key=selection_rank)[:64]
        }
        interfaces = [entry for entry in interfaces if id(entry) in selected]

    return {"interfaces": interfaces}


def valid_wifi_ssid(value: object) -> bool:
    if not isinstance(value, str) or not value:
        return False
    try:
        encoded = value.encode("utf-8")
    except UnicodeError:
        return False
    return (
        1 <= len(encoded) <= 32
        and "\x00" not in value
        and not any(ord(character) < 32 for character in value)
    )


def is_raw_wpa_psk(value: object) -> bool:
    # A 64-hex-digit password is the raw 256-bit PSK itself (the form
    # routers and wpa_passphrase print), not a passphrase: it must be
    # used verbatim, never PBKDF2-derived again.
    return (
        isinstance(value, str)
        and len(value) == 64
        and all(character in "0123456789abcdefABCDEF" for character in value)
    )


def valid_wifi_password(value: object) -> bool:
    # Empty password is an open network (key_mgmt=NONE), not an error:
    # the owner must be able to join open/hidden SSIDs without a barrier.
    if value == "":
        return True
    if is_raw_wpa_psk(value):
        return True
    if not isinstance(value, str):
        return False
    try:
        encoded = value.encode("utf-8")
    except UnicodeError:
        return False
    return (
        8 <= len(encoded) <= 63
        and "\x00" not in value
        and not any(ord(character) < 32 for character in value)
    )


class WifiKeyDerivationUnavailable(RuntimeError):
    pass


def _pbkdf2_hmac_sha1(password: bytes, salt: bytes, iterations: int, dklen: int) -> bytes:
    """Pure-Python PBKDF2 fallback for minimal Python builds without OpenSSL."""
    digestmod = getattr(hashlib, "sha1", None)
    if digestmod is None:
        raise WifiKeyDerivationUnavailable("WPA SHA-1 is unavailable")
    if iterations < 1 or dklen < 1:
        raise ValueError("invalid PBKDF2 parameters")

    digest_size = digestmod().digest_size
    block_count = (dklen + digest_size - 1) // digest_size
    output = bytearray()
    hmac_key = hmac.new(password, digestmod=digestmod)
    for block_index in range(1, block_count + 1):
        current = hmac_key.copy()
        current.update(salt + block_index.to_bytes(4, "big"))
        u_value = current.digest()
        block = bytearray(u_value)
        for _ in range(1, iterations):
            current = hmac_key.copy()
            current.update(u_value)
            u_value = current.digest()
            for index, value in enumerate(u_value):
                block[index] ^= value
        output.extend(block)
    return bytes(output[:dklen])


def derive_wpa_psk(ssid: str, password: str) -> str:
    if not valid_wifi_ssid(ssid) or not password or not valid_wifi_password(password):
        raise ValueError("invalid Wi-Fi credentials")
    if is_raw_wpa_psk(password):
        return password.lower()
    derive_key = getattr(hashlib, "pbkdf2_hmac", None)
    password_bytes = password.encode("utf-8")
    ssid_bytes = ssid.encode("utf-8")
    if derive_key is not None:
        derived = derive_key("sha1", password_bytes, ssid_bytes, 4096, dklen=32)
    else:
        derived = _pbkdf2_hmac_sha1(password_bytes, ssid_bytes, 4096, 32)
    return derived.hex()


def decode_wpa_ssid_line(line: str) -> str | None:
    value = line.strip()
    if not value.startswith("ssid="):
        return None
    raw = value[5:].strip()
    if len(raw) >= 2 and raw[0] == '"' and raw[-1] == '"':
        decoded_characters = []
        escaped = False
        for character in raw[1:-1]:
            if escaped:
                decoded_characters.append(character)
                escaped = False
            elif character == "\\":
                escaped = True
            else:
                decoded_characters.append(character)
        if escaped:
            return None
        decoded = "".join(decoded_characters)
        return decoded if valid_wifi_ssid(decoded) else None
    if not raw or len(raw) % 2 != 0 or any(character not in "0123456789abcdefABCDEF" for character in raw):
        return None
    try:
        decoded = bytes.fromhex(raw).decode("utf-8")
    except (ValueError, UnicodeError):
        return None
    return decoded if valid_wifi_ssid(decoded) else None


def decode_iw_ssid(raw: str) -> str | None:
    r"""Decode an SSID exactly as iw prints it.

    iw escapes every non-printable byte (and the backslash itself) as
    \xNN, so an accented SSID arrives as e.g. "Casa Jo\xc3\xa3o".
    Treating that text as the SSID derives the PSK for a network that
    does not exist and authentication can never succeed. Decode the
    escapes back to bytes, then require valid UTF-8; a literal
    backslash in the real SSID is itself escaped by iw (\x5c), so
    the encoding is unambiguous.
    """
    encoded = bytearray()
    index = 0
    while index < len(raw):
        if (
            raw[index] == "\\"
            and index + 3 < len(raw)
            and raw[index + 1] == "x"
            and all(character in "0123456789abcdefABCDEF" for character in raw[index + 2 : index + 4])
        ):
            encoded.append(int(raw[index + 2 : index + 4], 16))
            index += 4
            continue
        encoded.extend(raw[index].encode("utf-8"))
        index += 1
    try:
        decoded = bytes(encoded).decode("utf-8")
    except UnicodeError:
        return None
    return decoded if valid_wifi_ssid(decoded) else None


def _iw_ssid_value(raw_line: str) -> str | None:
    """SSID value of an iw line, preserving edge spaces of the SSID.

    Only the single separator space after "SSID:" is removed; a plain
    strip() would corrupt SSIDs that begin or end with a space.
    """
    line = raw_line.lstrip()
    if not line.startswith("SSID:"):
        return None
    value = line[5:]
    if value.startswith(" "):
        value = value[1:]
    return decode_iw_ssid(value)


def parse_iw_link(text: str) -> str | None:
    return parse_iw_link_info(text)[0]


def parse_iw_link_info(text: str) -> tuple[str | None, str | None, int | None]:
    """SSID, associated BSSID and live signal from `iw dev <iface> link`.

    The associated BSS is the roaming truth: in a multi-AP ESS the scan's
    strongest BSS for the SSID may be a different access point than the
    one actually carrying traffic (sticky client on a weak AP).
    """
    ssid = None
    bssid = None
    signal_dbm = None
    for raw_line in text.splitlines():
        line = raw_line.strip()
        if line.startswith("Connected to "):
            candidate = line[len("Connected to "):].split(" ", 1)[0].strip().lower()
            if re.fullmatch(r"[0-9a-f]{2}(?::[0-9a-f]{2}){5}", candidate):
                bssid = candidate
        elif line.startswith("SSID:"):
            ssid = _iw_ssid_value(raw_line)
        elif line.startswith("signal:"):
            raw_signal = line[7:].strip().split(" ", 1)[0]
            try:
                signal_value = float(raw_signal)
            except ValueError:
                continue
            if math.isfinite(signal_value) and -200 <= signal_value <= 0:
                signal_dbm = int(round(signal_value))
    if ssid is None:
        return None, None, None
    return ssid, bssid, signal_dbm


def parse_iw_scan(text: str, *, current_ssid: str | None, saved_ssid: str | None, current_bssid: str | None = None, current_signal_dbm: int | None = None) -> list[dict]:
    networks: dict[str, dict] = {}
    associated: dict[str, dict] = {}
    block: list[str] = []

    def consume(lines: list[str]) -> None:
        if not lines:
            return
        ssid = None
        signal_dbm = None
        bssid = None
        supports_psk = False
        has_security = False
        for raw_line in lines:
            line = raw_line.strip()
            if raw_line.startswith("BSS "):
                candidate = raw_line[4:].split("(", 1)[0].strip().lower()
                if re.fullmatch(r"[0-9a-f]{2}(?::[0-9a-f]{2}){5}", candidate):
                    bssid = candidate
            elif line.startswith("SSID:"):
                candidate = _iw_ssid_value(raw_line)
                if candidate is not None:
                    ssid = candidate
            elif line.startswith("signal:"):
                raw_signal = line[7:].strip().split(" ", 1)[0]
                try:
                    signal_value = float(raw_signal)
                except ValueError:
                    continue
                if math.isfinite(signal_value) and -200 <= signal_value <= 0:
                    signal_dbm = int(round(signal_value))
            elif "Authentication suites:" in line:
                has_security = True
                if "PSK" in line.split(":", 1)[-1].split():
                    supports_psk = True
            elif line.startswith(("RSN:", "WPA:")):
                has_security = True

        # Open networks (no RSN/WPA block) are joinable with an empty
        # password; secured non-PSK (802.1X) stays unsupported.
        if ssid is None or signal_dbm is None or (has_security and not supports_psk):
            return
        entry = {
            "ssid": ssid,
            "signalDbm": signal_dbm,
            "security": "wpa-psk" if supports_psk else "open",
            "connected": ssid == current_ssid,
            "saved": ssid == saved_ssid,
        }
        # The associated BSS wins for the connected SSID even when a
        # stronger AP with the same SSID exists: reporting the strongest
        # hid sticky roaming on a weak AP behind a "strong" label.
        if ssid == current_ssid and current_bssid is not None and bssid == current_bssid:
            associated[ssid] = entry
            return
        existing = networks.get(ssid)
        if existing is not None and existing["signalDbm"] >= signal_dbm:
            return
        networks[ssid] = entry

    for raw_line in text.splitlines():
        if raw_line.startswith("BSS "):
            consume(block)
            block = [raw_line]
        elif block:
            block.append(raw_line)
    consume(block)

    for ssid, entry in associated.items():
        networks[ssid] = entry
    # `iw link` signal is live; the scan snapshot may predate a roam.
    if current_ssid is not None and current_signal_dbm is not None:
        connected_entry = networks.get(current_ssid)
        if connected_entry is not None:
            connected_entry["signalDbm"] = current_signal_dbm

    return sorted(
        networks.values(),
        key=lambda entry: (not entry["connected"], not entry["saved"], -entry["signalDbm"], entry["ssid"].casefold()),
    )[:MAX_NETWORKS]


def network_management_wlan_failure_reason(verified_reason: str) -> str:
    """Keep a Native WLAN capability observable through broker restarts.

    For a read-only GET, independently verify real WLAN hardware before
    reporting a transient broker failure. A missing adapter or invalid
    inventory never grants management. No action is retried or acknowledged.
    """
    try:
        interfaces = read_network_status()["interfaces"]
        if not isinstance(interfaces, list) or not all(
            isinstance(interface, dict) for interface in interfaces
        ):
            return "network-native-response-invalid"
    except (OSError, ValueError, KeyError, TypeError):
        return "network-native-response-invalid"
    return (
        verified_reason
        if any(interface.get("kind") == "wifi" for interface in interfaces)
        else "no-wifi-interface"
    )


def network_management_timeout_reason() -> str:
    return network_management_wlan_failure_reason("network-broker-timeout")


def network_management_unavailable_reason() -> str:
    return network_management_wlan_failure_reason("network-broker-unavailable")


def network_broker_paths(session_dir: str) -> dict[str, str]:
    return {
        "control": os.path.join(session_dir, "network-control"),
        "request": os.path.join(session_dir, "network-request"),
        "response": os.path.join(session_dir, "network-response"),
        "scan": os.path.join(session_dir, "network-scan.raw"),
        "link": os.path.join(session_dir, "network-link.raw"),
        "saved": os.path.join(session_dir, "network-saved-ssid"),
        "linkState": os.path.join(session_dir, "network-link-state"),
    }


def network_broker_available(paths: dict[str, str]) -> bool:
    # A FIFO may remain on disk after its broker process exits. Advertise the
    # capability only while the real broker has opened the read end.
    try:
        descriptor = os.open(
            paths["control"],
            os.O_WRONLY
            | os.O_NONBLOCK
            | getattr(os, "O_CLOEXEC", 0)
            | getattr(os, "O_NOFOLLOW", 0),
        )
    except OSError:
        return False
    try:
        metadata = os.fstat(descriptor)
        return (
            stat.S_ISFIFO(metadata.st_mode)
            and metadata.st_uid == os.geteuid()
            and stat.S_IMODE(metadata.st_mode) == 0o600
        )
    finally:
        os.close(descriptor)


def _read_bounded_bytes(path: str, max_bytes: int) -> bytes:
    try:
        with open(path, "rb") as handle:
            payload = handle.read(max_bytes + 1)
    except OSError:
        return b""
    return payload if len(payload) <= max_bytes else b""


LINK_STATE_TOKENS = {
    "connected", "connecting", "authentication-failed", "handshake-timeout",
    "dhcp-failed", "ssid-mismatch", "disconnected", "paused",
    "no-wifi-interface",
}
WPA_STATE_TOKENS = {
    "COMPLETED", "4WAY_HANDSHAKE", "GROUP_HANDSHAKE", "AUTHENTICATING",
    "ASSOCIATING", "ASSOCIATED", "SCANNING", "DISCONNECTED", "INACTIVE",
    "INTERFACE_DISABLED",
}


def read_network_link_state(paths: dict[str, str]) -> dict | None:
    """Bounded, secret-free broker link state (never SSID/PSK/log)."""
    payload = _read_bounded_bytes(paths.get("linkState", ""), 1024)
    try:
        text = payload.decode("utf-8")
    except UnicodeError:
        return None
    fields = {}
    for line in text.splitlines()[:8]:
        key, sep, value = line.partition("=")
        if sep:
            fields[key.strip()] = value.strip()
    state = fields.get("state", "")
    if state not in LINK_STATE_TOKENS:
        return None
    try:
        auth_failures = int(fields.get("auth_failures", "0"))
    except ValueError:
        auth_failures = 0
    wpa_state = fields.get("wpa_state", "")
    return {
        "state": state,
        "authFailures": max(0, min(auth_failures, 999)),
        "wpaState": wpa_state if wpa_state in WPA_STATE_TOKENS else None,
        # Broker publishes rfkill=blocked|clear; expose only the boolean.
        "rfkillBlocked": fields.get("rfkill") == "blocked",
    }


def interface_addresses(
    name: str, proc_net_if_inet6: str = "/proc/net/if_inet6"
) -> tuple[str | None, str | None]:
    """Bounded IPv4 + global IPv6 for one interface; (None, None) if absent."""
    ipv4 = None
    try:
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as probe:
            packed = fcntl.ioctl(
                probe.fileno(), 0x8915,  # SIOCGIFADDR
                struct.pack("256s", name[:15].encode("utf-8")),
            )
        candidate = socket.inet_ntoa(packed[20:24])
        if ipaddress.IPv4Address(candidate).is_private or ipaddress.IPv4Address(candidate).is_global:
            ipv4 = candidate
    except (OSError, ValueError):
        ipv4 = None
    ipv6 = None
    try:
        with open(proc_net_if_inet6, "r", encoding="utf-8") as handle:
            lines = handle.read(65536).splitlines()
    except (OSError, UnicodeError):
        lines = []
    for line in lines[:256]:
        fields = line.split()
        # addr ifindex prefixlen scope flags name; scope 00 = global.
        if len(fields) != 6 or fields[5] != name or fields[3] != "00":
            continue
        try:
            candidate6 = ipaddress.IPv6Address(bytes.fromhex(fields[0]))
        except ValueError:
            continue
        if candidate6.is_global:
            ipv6 = str(candidate6)
            break
    return ipv4, ipv6


def build_network_management_snapshot(paths: dict[str, str], wifi_interface: str) -> dict:
    if wifi_interface == "":
        # No Wi-Fi adapter present: a disconnected snapshot, so the UI
        # stops showing the previous connection in real time.
        return {
            "wifiInterface": None,
            "currentSsid": None,
            "savedSsid": None,
            "networks": [],
            "unavailableReason": "no-wlan-interface",
            "linkState": read_network_link_state(paths),
            "ipAddress": None,
            "ipv6Address": None,
        }
    if not NETWORK_INTERFACE_RE.fullmatch(wifi_interface):
        raise ValueError("invalid Wi-Fi interface")
    link_payload = _read_bounded_bytes(paths["link"], 64 * 1024)
    scan_payload = _read_bounded_bytes(paths["scan"], MAX_NETWORK_SCAN_BYTES)
    saved_payload = _read_bounded_bytes(paths["saved"], 1024)
    try:
        link_text = link_payload.decode("utf-8")
        scan_text = scan_payload.decode("utf-8")
        saved_text = saved_payload.decode("utf-8")
    except UnicodeError as exc:
        raise ValueError("invalid network broker output") from exc

    ip_address, ipv6_address = interface_addresses(wifi_interface)
    link_state = read_network_link_state(paths)
    if link_state and link_state.get("state") == "dhcp-failed":
        # DHCP failed: any address still on the interface is the
        # previous lease, not a confirmed current one.
        ip_address = None
        ipv6_address = None
    current_ssid, current_bssid, current_signal_dbm = parse_iw_link_info(link_text)
    saved_ssid = None
    for line in saved_text.splitlines()[:1]:
        saved_ssid = decode_wpa_ssid_line(line)
    return {
        "wifiInterface": wifi_interface,
        "currentSsid": current_ssid,
        "savedSsid": saved_ssid,
        "networks": parse_iw_scan(
            scan_text,
            current_ssid=current_ssid,
            saved_ssid=saved_ssid,
            current_bssid=current_bssid,
            current_signal_dbm=current_signal_dbm,
        ),
        # Auth failure must be visible with an action, not silence.
        "linkState": link_state,
        "ipAddress": ip_address,
        "ipv6Address": ipv6_address,
    }


def read_network_management_snapshot(paths: dict[str, str]) -> dict:
    """Status without the broker lock: sysfs + published snapshot files.

    A connect/scan in flight must never serialize status behind it; the
    broker publishes link/scan/saved/link-state atomically and sysfs is
    the live truth for adapter presence and carrier.
    """
    interfaces = read_network_status()["interfaces"]
    wifi = next(
        (entry for entry in interfaces
         if isinstance(entry, dict) and entry.get("kind") == "wifi"),
        None,
    )
    if wifi is None:
        return build_network_management_snapshot(paths, "")
    snapshot = build_network_management_snapshot(paths, wifi["name"])
    if wifi.get("state") == "disconnected":
        # Carrier down wins over a stale link capture, including the
        # broker link-state file still claiming connected/COMPLETED.
        snapshot["currentSsid"] = None
        snapshot["ipAddress"] = None
        snapshot["ipv6Address"] = None
        for entry in snapshot["networks"]:
            entry["connected"] = False
        link_state = snapshot.get("linkState")
        if link_state and link_state.get("state") in {"connected", "connecting"}:
            snapshot["linkState"] = {
                **link_state,
                "state": "disconnected",
                "wpaState": "DISCONNECTED",
            }
    return snapshot


def queue_network_broker_request(
    paths: dict[str, str],
    action: str,
    *,
    ssid: str | None = None,
    password: str | None = None,
    timeout_seconds: float = 20.0,
) -> dict:
    if action not in {"status", "scan", "connect", "disconnect", "forget", "reconnect"}:
        raise ValueError("unsupported network action")
    deadline = time.monotonic() + timeout_seconds
    # The broker is supervised and may reopen its FIFO after restart.
    # Wait ONLY before a POST reaches it; do not replay any submitted request.
    # A status GET still returns a prompt typed unavailable response.
    if action == "status":
        if not network_broker_available(paths):
            raise FileNotFoundError("network broker unavailable")
    else:
        startup_deadline = min(deadline, time.monotonic() + 3.0)
        while not network_broker_available(paths):
            remaining = startup_deadline - time.monotonic()
            if remaining <= 0:
                raise FileNotFoundError("network broker unavailable")
            time.sleep(min(0.05, remaining))

    request_id = secrets.token_hex(12)
    lines = [request_id, action]
    if action == "connect":
        if not valid_wifi_ssid(ssid) or not valid_wifi_password(password):
            raise ValueError("invalid Wi-Fi credentials")
        # Empty password = open network: empty PSK line tells the broker
        # key_mgmt=NONE. scan_ssid=1 always, so hidden SSIDs connect too.
        lines.extend([
            ssid.encode("utf-8").hex(),
            derive_wpa_psk(ssid, password) if password else "",
            "scan_ssid=1",
            # SAE-only derives its PMK from the original passphrase, not
            # the raw PSK. Hex on its own line of this 0600 request file
            # (never log/argv); broker writes it only as sae_password=
            # in the SAE candidate. PSK/transitional keep the derived PSK.
            password.encode("utf-8").hex()
            if password and not is_raw_wpa_psk(password) else "",
        ])
    payload = ("\n".join(lines) + "\n").encode("ascii")
    request_dir = os.path.dirname(paths["request"])
    temporary = f'{paths["request"]}.tmp.{secrets.token_hex(8)}'
    with open(temporary, "xb") as handle:
        os.fchmod(handle.fileno(), 0o600)
        handle.write(payload)
        handle.flush()
        os.fsync(handle.fileno())
    os.replace(temporary, paths["request"])

    try:
        try:
            os.unlink(paths["response"])
        except FileNotFoundError:
            pass

        try:
            descriptor = os.open(
                paths["control"],
                os.O_WRONLY
                | getattr(os, "O_NONBLOCK", 0)
                | getattr(os, "O_CLOEXEC", 0)
                | getattr(os, "O_NOFOLLOW", 0),
            )
        except OSError as exc:
            # The broker may close its FIFO reader or remove the FIFO after
            # the liveness check but before this second, nonblocking open.
            # No command reached it. Preserve all other I/O failures and
            # never replay a mutating action.
            if exc.errno in {errno.ENOENT, errno.ENXIO}:
                raise FileNotFoundError("network broker unavailable") from exc
            raise
        try:
            metadata = os.fstat(descriptor)
            if (
                not stat.S_ISFIFO(metadata.st_mode)
                or metadata.st_uid != os.geteuid()
                or stat.S_IMODE(metadata.st_mode) != 0o600
            ):
                raise PermissionError("network broker boundary is not private")
            if os.write(descriptor, b"request\n") != len(b"request\n"):
                raise OSError("short write to network broker")
        finally:
            os.close(descriptor)

        # The deadline includes any bounded preflight reader wait.
        while time.monotonic() < deadline:
            response = read_small_text(paths["response"], 512)
            if response:
                fields = response.split("\t")
                if len(fields) == 4 and fields[0] == request_id:
                    _, outcome, wifi_interface, detail = fields
                    if outcome == "ok":
                        return build_network_management_snapshot(paths, wifi_interface)
                    error = RuntimeError(detail or "network-action-failed")
                    error.network_detail = detail
                    raise error
            time.sleep(0.05)
        raise TimeoutError("network broker response timed out")
    finally:
        try:
            os.unlink(paths["request"])
        except FileNotFoundError:
            pass


def _bounded_history_lines(path: str, max_entries: int) -> list[str]:
    try:
        with open(path, "rb") as handle:
            payload = handle.read(MAX_UPDATE_HISTORY_BYTES + 1)
    except OSError:
        return []
    if len(payload) > MAX_UPDATE_HISTORY_BYTES:
        return []
    try:
        text = payload.decode("utf-8")
    except UnicodeError:
        return []
    return text.splitlines()[-max_entries:]


def _history_text(value: str, max_length: int) -> str | None:
    if not value or len(value) > max_length or any(ord(character) < 32 for character in value):
        return None
    return value


def _history_version(value: str) -> int | None:
    try:
        number = int(value)
    except ValueError:
        return None
    return number if 1 <= number <= 1_000_000 else None


def _history_duration(value: str) -> int | None:
    try:
        seconds = int(value)
    except ValueError:
        return None
    return seconds if 0 <= seconds <= 3600 else None


def read_release_history(path: str = RELEASE_HISTORY_FILE) -> list[dict]:
    releases = []
    for line in _bounded_history_lines(path, MAX_RELEASE_HISTORY_ENTRIES):
        fields = line.split("\t")
        if len(fields) != 4:
            continue
        version = _history_version(fields[0])
        released_at = _history_text(fields[1], 64)
        source_sha = fields[2]
        title = _history_text(fields[3], 200)
        if version is None or released_at is None or not valid_commit_sha(source_sha) or title is None:
            continue
        releases.append(
            {
                "deliveryNumber": version,
                "versionNumber": version,
                "sourceSha": source_sha,
                "releasedAt": released_at,
                "title": title,
            }
        )
    return releases


def read_application_history(path: str = UPDATE_HISTORY_FILE) -> list[dict]:
    applications = []
    valid_modes = {"none", "reload", "surface-restart", "supervisor-restart", "initial"}
    valid_results = {"applied", "rolled-back"}
    for line in _bounded_history_lines(path, MAX_APPLICATION_HISTORY_ENTRIES):
        fields = line.split("\t")
        if len(fields) != 7:
            continue
        version = _history_version(fields[0])
        applied_at = _history_text(fields[1], 64)
        source_sha = fields[2]
        apply_mode = fields[3]
        result = fields[4]
        apply_duration = _history_duration(fields[5])
        stage_duration = _history_duration(fields[6])
        if (
            version is None
            or applied_at is None
            or not valid_commit_sha(source_sha)
            or apply_mode not in valid_modes
            or result not in valid_results
            or apply_duration is None
            or stage_duration is None
        ):
            continue
        applications.append(
            {
                "deliveryNumber": version,
                "versionNumber": version,
                "sourceSha": source_sha,
                "appliedAt": applied_at,
                "applyMode": apply_mode,
                "result": result,
                "applyDurationSeconds": apply_duration,
                "stageDurationSeconds": stage_duration,
            }
        )
    applications.reverse()
    return applications


def read_update_history() -> dict:
    return {
        "releases": read_release_history(RELEASE_HISTORY_FILE),
        "applications": read_application_history(UPDATE_HISTORY_FILE),
    }


def valid_logical_file_path(value: object) -> bool:
    if not isinstance(value, str) or not value.startswith("/") or len(value) > 4096:
        return False
    if value != "/" and value.endswith("/"):
        return False
    if value == "/":
        return True
    parts = value.split("/")[1:]
    return bool(parts) and all(valid_file_name(part) for part in parts)


def valid_file_name(value: object) -> bool:
    return (
        isinstance(value, str)
        and 0 < len(value) <= 255
        and value not in {".", "..", TRASH_ROOT_NAME}
        and "/" not in value
        and "\0" not in value
        and not any(ord(character) < 32 for character in value)
    )


def _directory_open_flags() -> int:
    return (
        os.O_RDONLY
        | getattr(os, "O_DIRECTORY", 0)
        | getattr(os, "O_NOFOLLOW", 0)
        | getattr(os, "O_CLOEXEC", 0)
    )


def open_user_directory(user_root: str, logical_path: str) -> int:
    if not valid_logical_file_path(logical_path):
        raise ValueError("invalid logical file-space path")
    os.makedirs(user_root, mode=0o700, exist_ok=True)
    segments = logical_path.split("/")[1:]
    external = owner_external_disks.folder(segments[0])
    descriptor = os.open(external or user_root, _directory_open_flags())
    try:
        for segment in segments[1:] if external else segments:
            if not segment:
                continue
            next_descriptor = os.open(segment, _directory_open_flags(), dir_fd=descriptor)
            os.close(descriptor)
            descriptor = next_descriptor
        return descriptor
    except Exception:
        os.close(descriptor)
        raise


def list_user_directory(user_root: str, logical_path: str) -> dict:
    descriptor = open_user_directory(user_root, logical_path)
    try:
        entries = []
        with os.scandir(descriptor) as iterator:
            for entry in iterator:
                if not valid_file_name(entry.name) or entry.is_symlink():
                    continue
                try:
                    metadata = entry.stat(follow_symlinks=False)
                    if entry.is_dir(follow_symlinks=False):
                        kind = "directory"
                        size = 0
                    elif entry.is_file(follow_symlinks=False):
                        kind = "file"
                        size = metadata.st_size
                    else:
                        continue
                    modified_at = max(0, int(metadata.st_mtime_ns // 1_000_000))
                except OSError:
                    continue
                entries.append(
                    {
                        "name": entry.name,
                        "kind": kind,
                        "size": max(0, int(size)),
                        "modifiedAt": modified_at,
                    }
                )
        entries.sort(key=lambda item: (item["kind"] != "directory", item["name"].casefold(), item["name"]))
        return {"path": logical_path, "entries": entries[:MAX_FILE_ENTRIES]}
    finally:
        os.close(descriptor)


class FileSpaceTextTooLargeError(Exception):
    pass


class FileSpaceTextEncodingError(Exception):
    pass


class FileSpaceCopyTooLargeError(Exception):
    pass


class FileSpaceCopyChangedError(Exception):
    pass


class FileSpaceCrossDeviceMoveError(Exception):
    pass


class FileSpaceExportTooLargeError(Exception):
    pass


class FileSpaceExportChangedError(Exception):
    pass


class FileSpaceImagePreviewTypeError(Exception):
    pass


class FileSpaceMediaPreviewTypeError(Exception):
    pass


class FileSpaceDocumentPreviewTypeError(Exception):
    pass


class FileSpaceImportTooLargeError(Exception):
    pass


class FileSpaceImportIncompleteError(Exception):
    pass


class FileSpaceTrashCrossDeviceError(Exception):
    pass


def _trash_directories(user_root: str) -> tuple[int, int]:
    os.makedirs(user_root, mode=0o700, exist_ok=True)
    root_fd = os.open(user_root, _directory_open_flags())
    trash_fd = None
    files_fd = None
    info_fd = None
    try:
        try:
            os.mkdir(TRASH_ROOT_NAME, mode=0o700, dir_fd=root_fd)
        except FileExistsError:
            pass
        trash_fd = os.open(
            TRASH_ROOT_NAME,
            _directory_open_flags(),
            dir_fd=root_fd,
        )
        for name in (TRASH_FILES_NAME, TRASH_INFO_NAME):
            try:
                os.mkdir(name, mode=0o700, dir_fd=trash_fd)
            except FileExistsError:
                pass
        files_fd = os.open(
            TRASH_FILES_NAME,
            _directory_open_flags(),
            dir_fd=trash_fd,
        )
        info_fd = os.open(
            TRASH_INFO_NAME,
            _directory_open_flags(),
            dir_fd=trash_fd,
        )
        return files_fd, info_fd
    except Exception:
        if files_fd is not None:
            os.close(files_fd)
        if info_fd is not None:
            os.close(info_fd)
        raise
    finally:
        if trash_fd is not None:
            os.close(trash_fd)
        os.close(root_fd)


def _trash_info_name(trash_id: str) -> str:
    if not isinstance(trash_id, str) or TRASH_ID_RE.fullmatch(trash_id) is None:
        raise ValueError("invalid trash id")
    return f"{trash_id}.json"


def _valid_trash_metadata(value: object, expected_id: str | None = None) -> bool:
    if not isinstance(value, dict) or set(value) != {
        "schema",
        "id",
        "name",
        "kind",
        "size",
        "modifiedAt",
        "originalPath",
        "trashedAt",
    }:
        return False
    trash_id = value.get("id")
    if not isinstance(trash_id, str) or TRASH_ID_RE.fullmatch(trash_id) is None:
        return False
    if expected_id is not None and trash_id != expected_id:
        return False
    name = value.get("name")
    original_path = value.get("originalPath")
    if not valid_file_name(name) or not valid_logical_file_path(original_path):
        return False
    if original_path == "/" or original_path.rsplit("/", 1)[-1] != name:
        return False
    if value.get("kind") not in {"file", "directory"}:
        return False
    size = value.get("size")
    modified_at = value.get("modifiedAt")
    trashed_at = value.get("trashedAt")
    if not isinstance(size, int) or isinstance(size, bool) or size < 0:
        return False
    if not isinstance(modified_at, int) or isinstance(modified_at, bool) or modified_at < 0:
        return False
    if not isinstance(trashed_at, int) or isinstance(trashed_at, bool) or trashed_at < 0:
        return False
    return value.get("schema") == "ordax.trash-entry/1"


def _write_trash_metadata(info_fd: int, payload: dict) -> None:
    if not _valid_trash_metadata(payload):
        raise ValueError("invalid trash metadata")
    name = _trash_info_name(payload["id"])
    descriptor = os.open(
        name,
        os.O_WRONLY
        | os.O_CREAT
        | os.O_EXCL
        | getattr(os, "O_NOFOLLOW", 0)
        | getattr(os, "O_CLOEXEC", 0),
        0o600,
        dir_fd=info_fd,
    )
    try:
        with os.fdopen(descriptor, "w", encoding="utf-8", closefd=True) as handle:
            json.dump(payload, handle, separators=(",", ":"), sort_keys=True, allow_nan=False)
            handle.write("\n")
            handle.flush()
            os.fsync(handle.fileno())
        os.fsync(info_fd)
    except Exception:
        try:
            os.unlink(name, dir_fd=info_fd)
        except OSError:
            pass
        raise


def _read_trash_metadata(info_fd: int, trash_id: str) -> dict:
    name = _trash_info_name(trash_id)
    descriptor = os.open(
        name,
        os.O_RDONLY
        | getattr(os, "O_NOFOLLOW", 0)
        | getattr(os, "O_CLOEXEC", 0),
        dir_fd=info_fd,
    )
    try:
        raw = os.read(descriptor, MAX_TRASH_INFO_BYTES + 1)
        if len(raw) > MAX_TRASH_INFO_BYTES:
            raise ValueError("trash metadata exceeds maximum size")
        payload = json.loads(raw.decode("utf-8", errors="strict"))
    finally:
        os.close(descriptor)
    if not _valid_trash_metadata(payload, trash_id):
        raise ValueError("invalid trash metadata")
    return payload


def _trash_payload_snapshot(files_fd: int, trash_id: str) -> tuple[str, int, int]:
    metadata = os.stat(trash_id, dir_fd=files_fd, follow_symlinks=False)
    if stat.S_ISLNK(metadata.st_mode):
        raise ValueError("trash payload cannot be a symbolic link")
    if stat.S_ISDIR(metadata.st_mode):
        kind = "directory"
        size = 0
    elif stat.S_ISREG(metadata.st_mode):
        kind = "file"
        size = max(0, int(metadata.st_size))
    else:
        raise ValueError("unsupported trash payload kind")
    modified_at = max(0, int(metadata.st_mtime_ns // 1_000_000))
    return kind, size, modified_at


def list_user_trash(user_root: str) -> dict:
    files_fd, info_fd = _trash_directories(user_root)
    entries = []
    try:
        with os.scandir(info_fd) as iterator:
            for item in iterator:
                if item.is_symlink() or not item.is_file(follow_symlinks=False):
                    continue
                if not item.name.endswith(".json"):
                    continue
                trash_id = item.name[:-5]
                if TRASH_ID_RE.fullmatch(trash_id) is None:
                    continue
                try:
                    payload = _read_trash_metadata(info_fd, trash_id)
                    kind, size, modified_at = _trash_payload_snapshot(files_fd, trash_id)
                except (OSError, UnicodeError, ValueError, json.JSONDecodeError):
                    continue
                if payload["kind"] != kind:
                    continue
                entries.append(
                    {
                        "id": trash_id,
                        "name": payload["name"],
                        "kind": kind,
                        "size": size,
                        "modifiedAt": modified_at,
                        "originalPath": payload["originalPath"],
                        "trashedAt": payload["trashedAt"],
                    }
                )
        entries.sort(key=lambda value: (-value["trashedAt"], value["name"].casefold(), value["id"]))
        return {"entries": entries[:MAX_FILE_ENTRIES]}
    finally:
        os.close(info_fd)
        os.close(files_fd)


def trash_user_entry(user_root: str, logical_path: str, name: str) -> dict:
    if not valid_logical_file_path(logical_path) or not valid_file_name(name):
        raise ValueError("invalid trash source")
    source_fd = open_user_directory(user_root, logical_path)
    files_fd = None
    info_fd = None
    metadata_name = None
    try:
        source_meta = os.stat(name, dir_fd=source_fd, follow_symlinks=False)
        if stat.S_ISLNK(source_meta.st_mode):
            raise ValueError("symbolic links cannot be trashed")
        if stat.S_ISDIR(source_meta.st_mode):
            kind = "directory"
            size = 0
        elif stat.S_ISREG(source_meta.st_mode):
            kind = "file"
            size = max(0, int(source_meta.st_size))
        else:
            raise ValueError("unsupported trash source kind")
        modified_at = max(0, int(source_meta.st_mtime_ns // 1_000_000))
        original_path = f"/{name}" if logical_path == "/" else f"{logical_path}/{name}"

        files_fd, info_fd = _trash_directories(user_root)
        trash_id = ""
        for _ in range(16):
            candidate = secrets.token_hex(16)
            try:
                os.stat(candidate, dir_fd=files_fd, follow_symlinks=False)
            except FileNotFoundError:
                try:
                    os.stat(_trash_info_name(candidate), dir_fd=info_fd, follow_symlinks=False)
                except FileNotFoundError:
                    trash_id = candidate
                    break
        if not trash_id:
            raise RuntimeError("could not allocate trash id")

        payload = {
            "schema": "ordax.trash-entry/1",
            "id": trash_id,
            "name": name,
            "kind": kind,
            "size": size,
            "modifiedAt": modified_at,
            "originalPath": original_path,
            "trashedAt": max(0, int(time.time() * 1000)),
        }
        _write_trash_metadata(info_fd, payload)
        metadata_name = _trash_info_name(trash_id)
        try:
            _renameat2_noreplace_between(source_fd, name, files_fd, trash_id)
        except OSError as exc:
            try:
                os.unlink(metadata_name, dir_fd=info_fd)
                os.fsync(info_fd)
            except OSError:
                pass
            if exc.errno == errno.EXDEV:
                raise FileSpaceTrashCrossDeviceError(
                    "trash move crossed a filesystem boundary"
                ) from exc
            raise
        os.fsync(files_fd)
        os.fsync(source_fd)
        return list_user_directory(user_root, logical_path)
    finally:
        if info_fd is not None:
            os.close(info_fd)
        if files_fd is not None:
            os.close(files_fd)
        os.close(source_fd)


def restore_user_trash_entry(user_root: str, trash_id: str) -> dict:
    if not isinstance(trash_id, str) or TRASH_ID_RE.fullmatch(trash_id) is None:
        raise ValueError("invalid trash id")
    files_fd, info_fd = _trash_directories(user_root)
    destination_fd = None
    try:
        payload = _read_trash_metadata(info_fd, trash_id)
        payload_kind, _size, _modified_at = _trash_payload_snapshot(files_fd, trash_id)
        if payload_kind != payload["kind"]:
            raise ValueError("trash payload kind mismatch")
        original_path = payload["originalPath"]
        parent_path, name = original_path.rsplit("/", 1)
        parent_path = parent_path or "/"
        destination_fd = open_user_directory(user_root, parent_path)
        try:
            _renameat2_noreplace_between(files_fd, trash_id, destination_fd, name)
        except OSError as exc:
            if exc.errno == errno.EXDEV:
                raise FileSpaceTrashCrossDeviceError(
                    "trash restore crossed a filesystem boundary"
                ) from exc
            raise
        os.fsync(destination_fd)
        os.fsync(files_fd)
        try:
            os.unlink(_trash_info_name(trash_id), dir_fd=info_fd)
            os.fsync(info_fd)
        except OSError:
            # The user data is already restored. A stale metadata record is
            # harmless because list_user_trash() requires the payload too.
            pass
        return list_user_trash(user_root)
    finally:
        if destination_fd is not None:
            os.close(destination_fd)
        os.close(info_fd)
        os.close(files_fd)


def read_user_text_file(
    user_root: str,
    logical_path: str,
    max_bytes: int = MAX_TEXT_FILE_BYTES,
) -> dict:
    if not valid_logical_file_path(logical_path) or logical_path == "/":
        raise ValueError("invalid text-file path")
    parent_path, name = logical_path.rsplit("/", 1)
    parent_path = parent_path or "/"
    if not valid_file_name(name):
        raise ValueError("invalid text-file name")

    parent_descriptor = open_user_directory(user_root, parent_path)
    descriptor = None
    try:
        descriptor = os.open(
            name,
            os.O_RDONLY
            | getattr(os, "O_NOFOLLOW", 0)
            | getattr(os, "O_CLOEXEC", 0),
            dir_fd=parent_descriptor,
        )
    finally:
        os.close(parent_descriptor)

    try:
        metadata = os.fstat(descriptor)
        if not stat.S_ISREG(metadata.st_mode):
            raise ValueError("text-file preview requires a regular file")
        if metadata.st_size > max_bytes:
            raise FileSpaceTextTooLargeError("text file exceeds preview limit")

        content = bytearray()
        while len(content) <= max_bytes:
            remaining = max_bytes + 1 - len(content)
            chunk = os.read(descriptor, min(65536, remaining))
            if not chunk:
                break
            content.extend(chunk)
            if len(content) > max_bytes:
                raise FileSpaceTextTooLargeError("text file exceeds preview limit")

        try:
            text = bytes(content).decode("utf-8", errors="strict")
        except UnicodeDecodeError as exc:
            raise FileSpaceTextEncodingError("text file is not valid UTF-8") from exc
        if "\0" in text:
            raise FileSpaceTextEncodingError("text file contains NUL bytes")
        return {"path": logical_path, "size": len(content), "text": text}
    finally:
        os.close(descriptor)


def read_user_export_file(
    user_root: str,
    logical_path: str,
    max_bytes: int = MAX_FILE_EXPORT_BYTES,
) -> tuple[str, bytes]:
    if not valid_logical_file_path(logical_path) or logical_path == "/":
        raise ValueError("invalid export path")
    parent_path, name = logical_path.rsplit("/", 1)
    parent_path = parent_path or "/"
    if not valid_file_name(name):
        raise ValueError("invalid export name")

    parent_descriptor = open_user_directory(user_root, parent_path)
    descriptor = None
    try:
        descriptor = os.open(
            name,
            os.O_RDONLY
            | getattr(os, "O_NOFOLLOW", 0)
            | getattr(os, "O_CLOEXEC", 0),
            dir_fd=parent_descriptor,
        )
    finally:
        os.close(parent_descriptor)

    try:
        before = os.fstat(descriptor)
        if not stat.S_ISREG(before.st_mode):
            raise ValueError("file export requires a regular file")
        if before.st_size > max_bytes:
            raise FileSpaceExportTooLargeError("file exceeds export limit")

        content = bytearray()
        while len(content) <= max_bytes:
            remaining = max_bytes + 1 - len(content)
            chunk = os.read(descriptor, min(65536, remaining))
            if not chunk:
                break
            content.extend(chunk)
            if len(content) > max_bytes:
                raise FileSpaceExportTooLargeError("file exceeded export limit during read")

        after = os.fstat(descriptor)
        before_identity = (
            before.st_dev,
            before.st_ino,
            before.st_size,
            before.st_mtime_ns,
            before.st_ctime_ns,
        )
        after_identity = (
            after.st_dev,
            after.st_ino,
            after.st_size,
            after.st_mtime_ns,
            after.st_ctime_ns,
        )
        if before_identity != after_identity or len(content) != after.st_size:
            raise FileSpaceExportChangedError("file changed while being exported")
        return name, bytes(content)
    finally:
        os.close(descriptor)


def read_user_image_preview(
    user_root: str,
    logical_path: str,
    max_bytes: int = MAX_IMAGE_PREVIEW_BYTES,
) -> tuple[str, str, bytes]:
    if not valid_logical_file_path(logical_path) or logical_path == "/":
        raise ValueError("invalid image preview path")
    requested_name = logical_path.rsplit("/", 1)[-1]
    extension = os.path.splitext(requested_name)[1].lower()
    mime = IMAGE_PREVIEW_TYPES.get(extension)
    if mime is None:
        raise FileSpaceImagePreviewTypeError("unsupported image preview type")

    name, payload = read_user_export_file(
        user_root,
        logical_path,
        max_bytes=max_bytes,
    )
    return name, mime, payload


def read_user_media_preview(
    user_root: str,
    logical_path: str,
    max_bytes: int = MAX_MEDIA_PREVIEW_BYTES,
) -> tuple[str, str, bytes]:
    if not valid_logical_file_path(logical_path) or logical_path == "/":
        raise ValueError("invalid media preview path")
    requested_name = logical_path.rsplit("/", 1)[-1]
    extension = os.path.splitext(requested_name)[1].lower()
    mime = MEDIA_PREVIEW_TYPES.get(extension)
    if mime is None:
        raise FileSpaceMediaPreviewTypeError("unsupported media preview type")

    name, payload = read_user_export_file(
        user_root,
        logical_path,
        max_bytes=max_bytes,
    )
    return name, mime, payload


def open_user_media_preview(user_root: str, logical_path: str, types: dict = MEDIA_PREVIEW_TYPES):
    """Open media for range streaming: (name, mime, fd, size, etag).

    Unlike read_user_media_preview this never loads the file into memory
    and has no size cap: a player seeks with Range requests and the host
    streams only the requested bytes, so a film larger than the preview
    blob limit still plays.  Same confinement as export: dir_fd walk,
    O_NOFOLLOW, regular file only.  Caller owns and closes the fd.
    """
    if not valid_logical_file_path(logical_path) or logical_path == "/":
        raise ValueError("invalid media preview path")
    requested_name = logical_path.rsplit("/", 1)[-1]
    extension = os.path.splitext(requested_name)[1].lower()
    mime = types.get(extension)
    if mime is None:
        raise FileSpaceMediaPreviewTypeError("unsupported media preview type")
    parent_path, name = logical_path.rsplit("/", 1)
    parent_path = parent_path or "/"
    if not valid_file_name(name):
        raise ValueError("invalid media preview name")
    parent_descriptor = open_user_directory(user_root, parent_path)
    try:
        descriptor = os.open(
            name,
            os.O_RDONLY
            | getattr(os, "O_NOFOLLOW", 0)
            | getattr(os, "O_CLOEXEC", 0),
            dir_fd=parent_descriptor,
        )
    finally:
        os.close(parent_descriptor)
    try:
        metadata = os.fstat(descriptor)
        if not stat.S_ISREG(metadata.st_mode):
            raise ValueError("media preview requires a regular file")
    except BaseException:
        os.close(descriptor)
        raise
    return name, mime, descriptor, metadata.st_size, strong_etag(metadata)


def read_user_document_preview(
    user_root: str,
    logical_path: str,
    max_bytes: int = MAX_DOCUMENT_PREVIEW_BYTES,
) -> tuple[str, str, bytes]:
    if not valid_logical_file_path(logical_path) or logical_path == "/":
        raise ValueError("invalid document preview path")
    requested_name = logical_path.rsplit("/", 1)[-1]
    extension = os.path.splitext(requested_name)[1].lower()
    mime = DOCUMENT_PREVIEW_TYPES.get(extension)
    if mime is None:
        raise FileSpaceDocumentPreviewTypeError("unsupported document preview type")

    name, payload = read_user_export_file(
        user_root,
        logical_path,
        max_bytes=max_bytes,
    )
    return name, mime, payload


def import_user_file(
    user_root: str,
    logical_path: str,
    name: str,
    source,
    length: int,
    max_bytes: int = MAX_FILE_IMPORT_BYTES,
) -> dict:
    if not valid_logical_file_path(logical_path):
        raise ValueError("invalid import directory path")
    if not valid_file_name(name):
        raise ValueError("invalid import name")
    if isinstance(length, bool) or not isinstance(length, int) or length < 0:
        raise ValueError("invalid import length")
    if length > max_bytes:
        raise FileSpaceImportTooLargeError("import exceeds size limit")

    directory_fd = open_user_directory(user_root, logical_path)
    destination_fd = None
    destination_created = False
    try:
        destination_fd = os.open(
            name,
            os.O_WRONLY
            | os.O_CREAT
            | os.O_EXCL
            | getattr(os, "O_NOFOLLOW", 0)
            | getattr(os, "O_CLOEXEC", 0),
            0o600,
            dir_fd=directory_fd,
        )
        destination_created = True

        remaining = length
        while remaining > 0:
            chunk = source.read(min(65536, remaining))
            if not chunk:
                raise FileSpaceImportIncompleteError(
                    "import body ended before declared content length"
                )
            if len(chunk) > remaining:
                chunk = chunk[:remaining]

            view = memoryview(chunk)
            while view:
                written = os.write(destination_fd, view)
                if written <= 0:
                    raise OSError(errno.EIO, "import write made no progress")
                view = view[written:]
            remaining -= len(chunk)

        os.fsync(destination_fd)
        os.close(destination_fd)
        destination_fd = None
        os.fsync(directory_fd)
        return list_user_directory(user_root, logical_path)
    except Exception:
        if destination_fd is not None:
            os.close(destination_fd)
            destination_fd = None
        if destination_created:
            try:
                os.unlink(name, dir_fd=directory_fd)
                os.fsync(directory_fd)
            except FileNotFoundError:
                pass
        raise
    finally:
        if destination_fd is not None:
            os.close(destination_fd)
        os.close(directory_fd)


def _file_identity(metadata) -> tuple[int, int, int, int, int]:
    return (
        metadata.st_dev,
        metadata.st_ino,
        metadata.st_size,
        metadata.st_mtime_ns,
        metadata.st_ctime_ns,
    )


def _remove_copy_destination(destination_directory_fd: int, name: str) -> None:
    try:
        os.unlink(name, dir_fd=destination_directory_fd)
    except FileNotFoundError:
        return
    os.fsync(destination_directory_fd)


def _copy_open_regular_file(
    source_fd: int,
    source_before,
    destination_directory_fd: int,
    new_name: str,
    max_bytes: int = MAX_FILE_COPY_BYTES,
):
    if not stat.S_ISREG(source_before.st_mode):
        raise ValueError("file copy requires a regular source file")
    if source_before.st_size > max_bytes:
        raise FileSpaceCopyTooLargeError("source file exceeds copy limit")

    destination_fd = None
    destination_created = False
    try:
        destination_fd = os.open(
            new_name,
            os.O_WRONLY
            | os.O_CREAT
            | os.O_EXCL
            | getattr(os, "O_NOFOLLOW", 0)
            | getattr(os, "O_CLOEXEC", 0),
            0o600,
            dir_fd=destination_directory_fd,
        )
        destination_created = True

        copied = 0
        while True:
            remaining = max_bytes + 1 - copied
            chunk = os.read(source_fd, min(65536, remaining))
            if not chunk:
                break
            copied += len(chunk)
            if copied > max_bytes:
                raise FileSpaceCopyTooLargeError(
                    "source file exceeded copy limit during read"
                )

            view = memoryview(chunk)
            while view:
                written = os.write(destination_fd, view)
                if written <= 0:
                    raise OSError(errno.EIO, "copy write made no progress")
                view = view[written:]

        source_after = os.fstat(source_fd)
        if (
            _file_identity(source_before) != _file_identity(source_after)
            or copied != source_after.st_size
        ):
            raise FileSpaceCopyChangedError("source changed while being copied")

        os.fsync(destination_fd)
        os.close(destination_fd)
        destination_fd = None
        os.fsync(destination_directory_fd)
        return source_after
    except Exception:
        if destination_fd is not None:
            os.close(destination_fd)
            destination_fd = None
        if destination_created:
            _remove_copy_destination(destination_directory_fd, new_name)
        raise
    finally:
        if destination_fd is not None:
            os.close(destination_fd)


def _renameat2_noreplace_between(
    source_directory_fd: int,
    old_name: str,
    destination_directory_fd: int,
    new_name: str,
) -> None:
    libc = ctypes.CDLL(None, use_errno=True)
    renameat2 = getattr(libc, "renameat2", None)
    if renameat2 is not None:
        renameat2.argtypes = [
            ctypes.c_int,
            ctypes.c_char_p,
            ctypes.c_int,
            ctypes.c_char_p,
            ctypes.c_uint,
        ]
        renameat2.restype = ctypes.c_int
        result = renameat2(
            source_directory_fd,
            os.fsencode(old_name),
            destination_directory_fd,
            os.fsencode(new_name),
            RENAME_NOREPLACE,
        )
        if result == 0:
            return
        error_number = ctypes.get_errno()
        if error_number != errno.ENOSYS:
            if error_number == errno.EEXIST:
                raise FileExistsError(error_number, os.strerror(error_number), new_name)
            raise OSError(error_number, os.strerror(error_number), new_name)

    # Alpine's musl libc may omit the renameat2 wrapper even though its Linux
    # kernel supports the operation. Use the x86_64 syscall directly (the only
    # architecture currently shipped for the Native USB), preserving the
    # kernel's atomic RENAME_NOREPLACE behavior. Unknown platforms fail closed.
    if sys.platform != "linux" or platform.machine().lower() not in ("x86_64", "amd64"):
        raise OSError(errno.ENOSYS, "renameat2 is unavailable on this platform", new_name)
    syscall = getattr(libc, "syscall", None)
    if syscall is None:
        raise OSError(errno.ENOSYS, "Linux syscall interface is unavailable", new_name)
    syscall.restype = ctypes.c_long
    result = syscall(
        ctypes.c_long(_SYS_RENAMEAT2_X86_64),
        ctypes.c_long(source_directory_fd),
        ctypes.c_char_p(os.fsencode(old_name)),
        ctypes.c_long(destination_directory_fd),
        ctypes.c_char_p(os.fsencode(new_name)),
        ctypes.c_long(RENAME_NOREPLACE),
    )
    if result == 0:
        return
    error_number = ctypes.get_errno()
    if error_number == errno.EEXIST:
        raise FileExistsError(error_number, os.strerror(error_number), new_name)
    raise OSError(error_number, os.strerror(error_number), new_name)


def _renameat2_noreplace(directory_fd: int, old_name: str, new_name: str) -> None:
    _renameat2_noreplace_between(directory_fd, old_name, directory_fd, new_name)


def rename_user_entry(
    user_root: str,
    logical_path: str,
    name: str,
    new_name: str,
) -> dict:
    if not valid_logical_file_path(logical_path):
        raise ValueError("invalid rename directory path")
    if not valid_file_name(name) or not valid_file_name(new_name):
        raise ValueError("invalid rename name")
    if name == new_name:
        return list_user_directory(user_root, logical_path)

    descriptor = open_user_directory(user_root, logical_path)
    try:
        metadata = os.stat(name, dir_fd=descriptor, follow_symlinks=False)
        if stat.S_ISLNK(metadata.st_mode):
            raise ValueError("symbolic links cannot be renamed through file-space")
        if not (stat.S_ISREG(metadata.st_mode) or stat.S_ISDIR(metadata.st_mode)):
            raise ValueError("unsupported file-space entry kind")
        _renameat2_noreplace(descriptor, name, new_name)
    finally:
        os.close(descriptor)
    return list_user_directory(user_root, logical_path)


def move_user_entry(
    user_root: str,
    source_path: str,
    name: str,
    destination_path: str,
    max_bytes: int = MAX_FILE_COPY_BYTES,
) -> dict:
    if not valid_logical_file_path(source_path):
        raise ValueError("invalid move source path")
    if not valid_logical_file_path(destination_path):
        raise ValueError("invalid move destination path")
    if not valid_file_name(name):
        raise ValueError("invalid move name")
    if source_path == destination_path:
        return list_user_directory(user_root, source_path)

    source_entry_path = (
        f"/{name}" if source_path == "/" else f"{source_path}/{name}"
    )
    if (
        destination_path == source_entry_path
        or destination_path.startswith(f"{source_entry_path}/")
    ):
        raise ValueError("cannot move a directory into itself")

    source_directory_fd = open_user_directory(user_root, source_path)
    destination_directory_fd = None
    source_fd = None
    try:
        metadata = os.stat(name, dir_fd=source_directory_fd, follow_symlinks=False)
        if stat.S_ISLNK(metadata.st_mode):
            raise ValueError("symbolic links cannot be moved through file-space")
        if not (stat.S_ISREG(metadata.st_mode) or stat.S_ISDIR(metadata.st_mode)):
            raise ValueError("unsupported file-space entry kind")

        source_before = None
        if stat.S_ISREG(metadata.st_mode):
            source_fd = os.open(
                name,
                os.O_RDONLY
                | getattr(os, "O_NOFOLLOW", 0)
                | getattr(os, "O_CLOEXEC", 0),
                dir_fd=source_directory_fd,
            )
            source_before = os.fstat(source_fd)
            if _file_identity(source_before)[:2] != _file_identity(metadata)[:2]:
                raise FileSpaceCopyChangedError(
                    "source changed while preparing cross-device move"
                )

        destination_directory_fd = open_user_directory(user_root, destination_path)
        try:
            _renameat2_noreplace_between(
                source_directory_fd,
                name,
                destination_directory_fd,
                name,
            )
        except OSError as exc:
            if exc.errno != errno.EXDEV:
                raise
            if source_fd is None or source_before is None:
                raise FileSpaceCrossDeviceMoveError(
                    "cross-device directory move is not supported"
                ) from exc

            source_after = _copy_open_regular_file(
                source_fd,
                source_before,
                destination_directory_fd,
                name,
                max_bytes=max_bytes,
            )
            current = os.stat(
                name,
                dir_fd=source_directory_fd,
                follow_symlinks=False,
            )
            if _file_identity(current) != _file_identity(source_after):
                _remove_copy_destination(destination_directory_fd, name)
                raise FileSpaceCopyChangedError(
                    "source path changed before cross-device move commit"
                )

            try:
                os.unlink(name, dir_fd=source_directory_fd)
            except Exception:
                _remove_copy_destination(destination_directory_fd, name)
                raise
            try:
                os.fsync(source_directory_fd)
            except OSError:
                # The destination is already durable and the source name is gone.
                # Do not delete the only remaining copy merely because directory
                # durability could not be confirmed by this filesystem.
                pass
        else:
            os.fsync(destination_directory_fd)
            os.fsync(source_directory_fd)
    finally:
        if source_fd is not None:
            os.close(source_fd)
        if destination_directory_fd is not None:
            os.close(destination_directory_fd)
        os.close(source_directory_fd)

    return list_user_directory(user_root, destination_path)


def copy_user_file(
    user_root: str,
    source_path: str,
    name: str,
    destination_path: str,
    new_name: str,
    max_bytes: int = MAX_FILE_COPY_BYTES,
) -> dict:
    if not valid_logical_file_path(source_path):
        raise ValueError("invalid copy source path")
    if not valid_logical_file_path(destination_path):
        raise ValueError("invalid copy destination path")
    if not valid_file_name(name) or not valid_file_name(new_name):
        raise ValueError("invalid copy name")
    if source_path == destination_path and name == new_name:
        raise FileExistsError(errno.EEXIST, os.strerror(errno.EEXIST), new_name)

    source_directory_fd = open_user_directory(user_root, source_path)
    destination_directory_fd = None
    source_fd = None
    try:
        source_fd = os.open(
            name,
            os.O_RDONLY
            | getattr(os, "O_NOFOLLOW", 0)
            | getattr(os, "O_CLOEXEC", 0),
            dir_fd=source_directory_fd,
        )
        source_before = os.fstat(source_fd)

        destination_directory_fd = open_user_directory(user_root, destination_path)
        _copy_open_regular_file(
            source_fd,
            source_before,
            destination_directory_fd,
            new_name,
            max_bytes=max_bytes,
        )
    finally:
        if source_fd is not None:
            os.close(source_fd)
        if destination_directory_fd is not None:
            os.close(destination_directory_fd)
        os.close(source_directory_fd)

    return list_user_directory(user_root, destination_path)


def create_user_directory(user_root: str, logical_path: str, name: str) -> dict:
    if not valid_file_name(name):
        raise ValueError("invalid directory name")
    descriptor = open_user_directory(user_root, logical_path)
    try:
        os.mkdir(name, mode=0o700, dir_fd=descriptor)
    finally:
        os.close(descriptor)
    return list_user_directory(user_root, logical_path)


def ensure_standard_user_directories(user_root: str) -> tuple[str, ...]:
    descriptor = open_user_directory(user_root, "/")
    ready = []
    try:
        for name in STANDARD_USER_DIRECTORIES:
            try:
                os.mkdir(name, mode=0o700, dir_fd=descriptor)
            except FileExistsError:
                try:
                    child = os.open(name, _directory_open_flags(), dir_fd=descriptor)
                except OSError:
                    continue
                else:
                    os.close(child)
            ready.append(name)
    finally:
        os.close(descriptor)
    return tuple(ready)


def requested_profile_content_parameters(request_target: str) -> tuple[str, str | None]:
    parsed = urlsplit(request_target)
    if parsed.path != PROFILE_CONTENT_CONTEXT_PATH or parsed.fragment:
        raise ValueError("not a Profile content context request")
    query = parse_qs(parsed.query, keep_blank_values=True, strict_parsing=True)
    if not set(query).issubset({"spaceId", "query"}) or set(query) == set():
        raise ValueError("Profile content context query fields are invalid")
    if len(query.get("spaceId", [])) != 1 or len(query.get("query", [])) > 1:
        raise ValueError("Profile content context requires one Space and at most one query")
    space_id = query["spaceId"][0].strip()
    if not space_id or len(space_id) > 160 or "\0" in space_id:
        raise ValueError("Profile content context Space id is invalid")
    relevance_query = query.get("query", [None])[0]
    if relevance_query is not None:
        relevance_query = relevance_query.strip()
        if not relevance_query or len(relevance_query) > 256 or "\0" in relevance_query:
            raise ValueError("Profile content retrieval query is invalid")
    return space_id, relevance_query


def requested_file_path(request_target: str, endpoint: str = FILES_PATH) -> str:
    parsed = urlsplit(request_target)
    if parsed.path != endpoint:
        raise ValueError("not a file-space request")
    query = parse_qs(parsed.query, keep_blank_values=True, strict_parsing=True)
    if set(query) != {"path"} or len(query["path"]) != 1:
        raise ValueError("file-space request requires exactly one path")
    logical_path = query["path"][0]
    if not valid_logical_file_path(logical_path):
        raise ValueError("invalid file-space path")
    return logical_path


def requested_file_import_target(request_target: str) -> tuple[str, str]:
    parsed = urlsplit(request_target)
    if parsed.path != FILE_IMPORT_PATH:
        raise ValueError("not a file import request")
    query = parse_qs(parsed.query, keep_blank_values=True, strict_parsing=True)
    if set(query) != {"path", "name"}:
        raise ValueError("file import requires path and name")
    if len(query["path"]) != 1 or len(query["name"]) != 1:
        raise ValueError("file import requires one path and one name")
    logical_path = query["path"][0]
    name = query["name"][0]
    if not valid_logical_file_path(logical_path) or not valid_file_name(name):
        raise ValueError("invalid file import target")
    return logical_path, name


def valid_surface_heartbeat_payload(value: object) -> bool:
    return (
        isinstance(value, dict)
        and set(value) == {"sourceSha"}
        and valid_commit_sha(value.get("sourceSha"))
    )


def record_surface_heartbeat(source_sha: str) -> None:
    if not valid_commit_sha(source_sha):
        raise ValueError("invalid Surface heartbeat SHA")
    directory = os.path.dirname(SURFACE_HEARTBEAT_FILE)
    os.makedirs(directory, mode=0o700, exist_ok=True)
    temporary = f"{SURFACE_HEARTBEAT_FILE}.tmp.{secrets.token_hex(8)}"
    boot_id = read_small_text(BOOT_ID_FILE, 128)
    if len(boot_id) != 32 or any(
        character not in "0123456789abcdef" for character in boot_id
    ):
        raise ValueError("invalid current boot id")
    payload = {
        "sourceSha": source_sha,
        "bootId": boot_id,
        "observedEpoch": max(0, int(time.time())),
    }
    try:
        with open(temporary, "x", encoding="utf-8") as handle:
            json.dump(payload, handle, separators=(",", ":"), sort_keys=True)
            handle.write("\n")
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(temporary, SURFACE_HEARTBEAT_FILE)
    finally:
        try:
            os.unlink(temporary)
        except FileNotFoundError:
            pass


# Boot timing close (ordax.boot-timing/1): the first accepted health
# ack of this server's lifetime appends the desktop_ready stamp to
# the record the initramfs/dev-init chain started, so the stretch
# from Surface start to a usable desktop has a number. Measurement
# only and fail-soft: profiles without the dev timing chain never
# create the record, and any I/O error leaves the stamp unwritten
# instead of disturbing the ack. Readers keep the first stamp, so a
# repeat append after a server restart stays honest.
_DESKTOP_READY_LOCK = threading.Lock()
_desktop_ready_stamped = False


def record_desktop_ready_timing() -> None:
    global _desktop_ready_stamped
    with _DESKTOP_READY_LOCK:
        if _desktop_ready_stamped:
            return
        try:
            with open("/proc/uptime", encoding="ascii") as handle:
                uptime = handle.read().split()[0]
            if not re.fullmatch(r"[0-9]+\.[0-9]+", uptime):
                return
            for path in BOOT_TIMING_FILES:
                if os.path.isfile(path):
                    with open(path, "a", encoding="ascii") as handle:
                        handle.write(f"desktop_ready\t{uptime}\n")
                    _desktop_ready_stamped = True
                    return
        except (OSError, ValueError, IndexError):
            return


def record_surface_health(source_sha: str) -> None:
    directory = os.path.dirname(HEALTH_STATE_FILE)
    os.makedirs(directory, exist_ok=True)
    temporary = f"{HEALTH_STATE_FILE}.tmp.{secrets.token_hex(8)}"
    with open(temporary, "x", encoding="utf-8") as handle:
        handle.write(source_sha)
        handle.write("\n")
        handle.flush()
        os.fsync(handle.fileno())
    os.replace(temporary, HEALTH_STATE_FILE)


class ProfileConsentUnavailableError(RuntimeError):
    pass


# Absolute, not idle-only: a dribbling local client must not retain a Native
# Host request thread indefinitely after advertising a valid Content-Length.
LOCAL_AI_BODY_READ_TIMEOUT_SECONDS = 5.0
LOCAL_AI_BODY_READ_CHUNK_BYTES = 64 * 1024


def _claim_store_catalog_refresh(server) -> bool:
    """Single-flight claim honoring the success TTL / failure backoff."""
    with server.store_catalog_lock:
        if server.store_catalog_refresh_inflight:
            return False
        if time.monotonic() < server.store_catalog_next_refresh_at:
            return False
        server.store_catalog_refresh_inflight = True
        return True


def _finish_store_catalog_refresh(server, *, success: bool) -> None:
    with server.store_catalog_lock:
        server.store_catalog_refresh_inflight = False
        delay = (
            STORE_CATALOG_REFRESH_TTL_SECONDS
            if success
            else STORE_CATALOG_REFRESH_FAILURE_BACKOFF_SECONDS
        )
        server.store_catalog_next_refresh_at = time.monotonic() + delay


def _acquire_store_catalog_remote(server, *, timeout_seconds: int) -> bool:
    try:
        acquire_and_promote_store_catalog(
            base_origin=server.store_catalog_base_origin,
            helper_path=Path(server.component_channel_bin),
            trust_path=Path(server.component_trust_path),
            envelope_path=Path(server.store_catalog_envelope_path),
            watermark_path=Path(server.store_catalog_watermark_path),
            timeout_seconds=timeout_seconds,
        )
    except StoreCatalogAcquisitionError as exc:
        print(
            f"ordax-native-host: remote Store catalog refresh failed closed; retaining local catalog: {exc}",
            file=sys.stderr,
            flush=True,
        )
        return False
    return True


def _schedule_store_catalog_refresh(server) -> None:
    """Revalidate the signed catalog off the request path (offline-safe)."""
    if not server.store_catalog_base_origin:
        return
    if not _claim_store_catalog_refresh(server):
        return

    def refresh() -> None:
        success = _acquire_store_catalog_remote(
            server,
            timeout_seconds=20,
        )
        _finish_store_catalog_refresh(server, success=success)

    threading.Thread(
        target=refresh,
        name="ordax-store-catalog-refresh",
        daemon=True,
    ).start()


class NativeHostServer(ThreadingHTTPServer):
    daemon_threads = True
    allow_reuse_address = True

    @property
    def supported_actions(self) -> tuple[str, ...]:
        # No cached capability: the FIFO reader can disappear after startup.
        # Suspend is host-direct (/sys/power/state), so it is advertised
        # whenever the kernel supports it, FIFO broker or not.
        actions = supported_power_actions(self.power_request_path)
        if suspend_token() is not None:
            actions = actions + ("suspend",)
        # Hibernate only when swap+resume+disk mode really allow it;
        # owner_power never advertises it on a stock boot.
        try:
            hibernate = power_capabilities(
                **_owner_power_paths(self))["hibernate"]
        except Exception:
            hibernate = {"available": False}
        if hibernate.get("available"):
            actions = actions + ("hibernate",)
        return actions

    def __init__(
        self,
        server_address,
        handler_class,
        *,
        user_root: str,
        power_request_path: str,
        network_session_dir: str,
        product_mode: str | None = None,
        distribution_profile: str = "owner-development",
        component_channel_bin: str = DEFAULT_COMPONENT_CHANNEL_BIN,
        component_trust_path: str = DEFAULT_COMPONENT_TRUST_PATH,
        component_slot_root: str = DEFAULT_COMPONENT_SLOT_ROOT,
        store_catalog_envelope_path: str = DEFAULT_STORE_CATALOG_ENVELOPE_PATH,
        store_catalog_watermark_path: str = DEFAULT_STORE_CATALOG_WATERMARK_PATH,
        store_catalog_base_origin: str = "",
        store_artifact_root: str = DEFAULT_STORE_ARTIFACT_ROOT,
        store_artifact_base_origin: str = "",
        account_gateway_origin: str = "",
        display_outputs_provider=None,
        audio_outputs_provider=None,
    ):
        super().__init__(server_address, handler_class)
        self.power_token = secrets.token_urlsafe(32)
        self.network_token = secrets.token_urlsafe(32)
        self.display_outputs_token = secrets.token_urlsafe(32)
        self.display_outputs_provider = (
            display_outputs_provider
            if display_outputs_provider is not None
            # Confirmed monitor settings persist in ORDAX_STATE_DIR and are
            # reapplied at startup (reboot/hotplug reset the compositor).
            else WaylandDisplayOutputProvider(restore_on_start=True)
        )
        self.audio_outputs_token = secrets.token_urlsafe(32)
        self.audio_outputs_provider = (
            audio_outputs_provider
            if audio_outputs_provider is not None
            else PipeWirePulseOutputProvider()
        )
        self.diagnostic_token = secrets.token_urlsafe(32)
        self.health_token = secrets.token_urlsafe(32)
        self.manual_update_token = secrets.token_urlsafe(32)
        self.manual_update_lock = threading.Lock()
        self.power_request_path = power_request_path
        self.network_paths = network_broker_paths(network_session_dir)
        self.network_lock = threading.Lock()
        # Async connect/reconnect: POST answers "connecting" at once and
        # the broker work finishes in a thread; status (lock-free) is how
        # the UI observes completion. Bounded, secret-free state only.
        self.network_action_state_lock = threading.Lock()
        self.network_action_state: dict = {"state": "idle", "action": None, "reason": None}
        self.keyboard_layout_lock = threading.Lock()
        self.file_trash_lock = threading.Lock()
        self.local_session_lock = threading.Lock()
        self.local_session_locked = local_session_credential_present()
        # Bumped on every lock transition: a stream admitted before locking
        # stays aborted even if the owner unlocks again a moment later.
        self.local_session_generation = 0
        self.local_session_failures = 0
        self.local_session_retry_after = 0.0
        self.user_root = user_root
        self.resources = native_resources.NativeResources(user_root)
        self.product_mode = product_mode if product_mode in {"usb", "native-disk"} else None
        self.distribution_profile = (
            distribution_profile
            if distribution_profile in {"owner-development", "stable-mvp"}
            else "unknown"
        )
        self.manual_update_action = manual_update_action(
            self.product_mode, self.distribution_profile, os.environ.get("ORDAX_STABLE_LAYOUT", ""),
        )
        self.profile_activation_available = self.distribution_profile in {"owner-development", "stable-mvp"}
        self.profile_activation_token = (
            secrets.token_urlsafe(32) if self.profile_activation_available else ""
        )
        self.profile_activation_lock = threading.Lock()
        self.profile_human_consent_authority = (
            ProfileHumanConsentAuthority()
            if self.profile_activation_available
            else None
        )
        self.profile_human_consent_coordinator = (
            ProfileHumanConsentCoordinator(self.profile_human_consent_authority)
            if self.profile_human_consent_authority is not None
            else None
        )
        self.ask_assistant = owner_ai.Assistant()
        self.ask_recorder = owner_ask_voice.Recorder(
            lambda: self.audio_outputs_provider.microphone(), lambda: self.local_session_locked)
        self.ask_files = owner_ask_files.AskFiles(self)
        self.ask_forge = owner_ask_forge.AskForge(locked=lambda: self.local_session_locked)
        self.owner_dev_apps = None
        self.external_disks = None
        self.disk_copy = None
        self.documents = owner_documents.Reader()
        self.component_channel_bin = component_channel_bin
        self.component_trust_path = component_trust_path
        self.component_slot_root = component_slot_root
        self.component_slot_lock = threading.Lock()
        self.store_catalog_envelope_path = store_catalog_envelope_path
        self.store_catalog_watermark_path = store_catalog_watermark_path
        self.store_catalog_base_origin = (
            normalize_catalog_base_origin(store_catalog_base_origin)
            if store_catalog_base_origin
            else ""
        )
        self.store_catalog_lock = threading.Lock()
        self.store_catalog_refresh_inflight = False
        self.store_catalog_next_refresh_at = 0.0
        self.store_lifecycle_lock = threading.Lock()
        self.store_artifact_root = store_artifact_root
        self.store_artifact_base_origin = (
            normalize_https_base_origin(store_artifact_base_origin)
            if store_artifact_base_origin
            else ""
        )
        self.component_slot_read_available = component_slot_reader_available(
            helper_path=self.component_channel_bin,
            trust_path=self.component_trust_path,
            distribution_profile=self.distribution_profile,
            product_mode=self.product_mode,
        )
        self.account_gateway = None
        if account_gateway_origin:
            try:
                self.account_gateway = NativeAccountGateway(
                    account_gateway_origin,
                    ACCOUNT_SESSION_FILE,
                    vault_path=ACCOUNT_VAULT_FILE,
                )
            except (TypeError, ValueError):
                self.account_gateway = None

    def resolve_profile_human_consent(
        self,
        *,
        permission_diff: dict,
        permission_diff_sha256: str,
        expected_revision: int,
        space_id: str,
        space_kind: str,
        profile: dict,
    ) -> dict:
        coordinator = self.profile_human_consent_coordinator
        if coordinator is None:
            raise ProfileConsentUnavailableError("Native Profile consent coordinator is unavailable")
        request = coordinator.prepare(
            permission_diff=permission_diff,
            permission_diff_sha256=permission_diff_sha256,
            expected_revision=expected_revision,
            space_id=space_id,
            space_kind=space_kind,
            profile=profile,
        )
        try:
            decision = request_native_decision(request)
        except (ConnectionError, OSError, TimeoutError, TypeError, ValueError, PermissionError) as exc:
            try:
                coordinator.decide({
                    "schema": "ordax.profile-human-consent-decision/1",
                    "requestId": request["requestId"],
                    "approved": False,
                })
            except (PermissionError, ValueError):
                pass
            raise ProfileConsentUnavailableError(
                "Trusted Native Profile consent presenter is unavailable"
            ) from exc
        receipt = coordinator.decide(decision)
        if receipt is None:
            raise PermissionError("Profile activation was rejected by the user")
        return receipt

    def server_close(self) -> None:
        close_display_provider = getattr(self.display_outputs_provider, "close", None)
        close_audio_provider = getattr(self.audio_outputs_provider, "close", None)
        try:
            if callable(close_display_provider):
                close_display_provider()
        except Exception as exc:
            print(f"ordax-native-host: display provider shutdown failed: {exc}", file=sys.stderr, flush=True)
        finally:
            try:
                if callable(close_audio_provider):
                    close_audio_provider()
            except Exception as exc:
                print(f"ordax-native-host: audio provider shutdown failed: {exc}", file=sys.stderr, flush=True)
            finally:
                super().server_close()


class NativeHostHandler(SimpleHTTPRequestHandler):
    server_version = "OrdaXNativeHost/1"
    # The Surface module graph is ~500 files / ~4 MiB fetched from this
    # loopback server on every boot. Static files revalidate by ETag
    # (Cache-Control: no-cache, see send_head): an unchanged checkout
    # answers 304 with no body and the engine may reuse its bytecode
    # cache, while any edit changes size/mtime_ns and serves fresh
    # bytes, so hot reload never runs stale code. API/state responses
    # stay no-store. HTTP/1.0
    # paid a fresh TCP connection + handler thread per module. Keep-alive
    # alone is a trap here: Nagle + delayed ACK on many small loopback
    # writes made it ~3x SLOWER in measurement; HTTP/1.1 + TCP_NODELAY
    # together measured ~2.8x faster than HTTP/1.0 for the full graph.
    # Never enable one without the other. All responses carry an
    # explicit Content-Length (304 has no body by definition), and
    # non-GET/HEAD requests still close: an unread request body must
    # never be reparsed as the next request on a reused connection.
    protocol_version = "HTTP/1.1"

    def setup(self) -> None:
        super().setup()
        try:
            self.connection.setsockopt(
                socket.IPPROTO_TCP, socket.TCP_NODELAY, 1
            )
        except OSError:
            pass

    def list_directory(self, path):  # noqa: N802 - stdlib override name
        # Static root is Surface assets, never a browsable listing.
        self._empty(404)
        return None

    def _method_not_allowed(self) -> None:
        self._empty(405)

    do_PUT = _method_not_allowed
    do_DELETE = _method_not_allowed
    do_PATCH = _method_not_allowed
    do_TRACE = _method_not_allowed

    def guess_type(self, path: str) -> str:
        # ES module MIME must not depend on Alpine/Python's optional mime.types.
        # The canonical HTTP handler already enforces request origin and paths.
        if path.lower().endswith((".mjs", ".js")):
            return "text/javascript"
        return super().guess_type(path)

    def parse_request(self) -> bool:
        # Handler instances are reused across keep-alive requests; the
        # static-file validator must never leak into the next response.
        self._static_etag = None
        if not super().parse_request():
            return False
        try:
            request_body_bytes = int(
                self.headers.get("Content-Length", "0") or "0"
            )
        except ValueError:
            request_body_bytes = 1
        if self.command not in ("GET", "HEAD") or request_body_bytes > 0:
            self.close_connection = True
        # One ingress decision for every HTTP method, including inherited
        # HEAD and any future capability-specific methods.
        return self._request_is_trusted()

    def _request_is_trusted(self) -> bool:
        if request_is_trusted(
            self.headers, self.server.server_address, self.path, self.command,
        ):
            return True
        self._empty(403)
        return False

    def send_head(self):  # noqa: N802 - stdlib override name
        # Only the static fallthrough reaches send_head (every API path
        # is answered before super().do_GET()). Give regular files a
        # strong validator from size + mtime_ns: no-cache forces
        # revalidation on every boot/reload, If-None-Match turns an
        # unchanged file into a bodyless 304, and any edit -- including
        # a same-size hot-reload edit within the same wall-clock second,
        # which Last-Modified alone would miss -- changes the ETag and
        # serves fresh bytes. Directories/index keep the no-store path
        # so the entry document is always current.
        path = self.translate_path(self.path)
        try:
            info = os.stat(path)
        except OSError:
            info = None
        if info is not None and stat.S_ISREG(info.st_mode):
            etag = f'"{info.st_size:x}-{info.st_mtime_ns:x}"'
            self._static_etag = etag
            offered = self.headers.get("If-None-Match", "")
            candidates = {
                candidate.strip().removeprefix("W/")
                for candidate in offered.split(",")
                if candidate.strip()
            }
            if "*" in candidates or etag in candidates:
                self.send_response(304)
                self.end_headers()
                return None
        return super().send_head()

    def end_headers(self) -> None:
        if self.close_connection:
            self.send_header("Connection", "close")
        parsed_path = urlsplit(self.path).path
        static_etag = getattr(self, "_static_etag", None)
        if static_etag:
            self.send_header("Cache-Control", "no-cache")
            self.send_header("ETag", static_etag)
        elif not parsed_path.startswith("/__ordax/native/"):
            self.send_header("Cache-Control", "no-store, max-age=0")
            self.send_header("Pragma", "no-cache")
        if parsed_path in USER_FILE_PATHS:
            # Reject no-cors cross-origin embeds in addition to ingress checks.
            self.send_header("Cross-Origin-Resource-Policy", "same-origin")
        if opaque_signed_module_read_is_trusted(self.headers, self.path, self.command):
            # Only signed script bytes may be imported from an isolated,
            # sandboxed document with an opaque origin. Never use wildcard
            # CORS or allow credentials on the privileged Native API.
            self.send_header("Access-Control-Allow-Origin", "null")
            self.send_header("Vary", "Origin")
        super().end_headers()

    def _write_local_ai_result(self, status: int, payload: bytes) -> None:
        if not payload:
            self._empty(status)
            return
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(payload)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.end_headers()
        self.wfile.write(payload)

    def _serve_local_ai(self, method: str, parsed_path: str) -> None:
        suffix = parsed_path[len(NATIVE_LOCAL_AI_PREFIX):]
        if (method, suffix) not in LOCAL_AI_BRIDGE_PATHS:
            self._empty(404)
            return
        if self.client_address[0] != "127.0.0.1":
            self._empty(403)
            return
        if urlsplit(self.path).query or self.path != parsed_path:
            self._empty(400)
            return
        # Read-only readiness/discovery remains available while the screen is
        # locked; otherwise a one-shot boot probe cannot recover on unlock.
        if method == "POST" and getattr(self.server, "local_session_locked", False):
            self._empty(423)
            return
        body = b""
        if method == "POST":
            if self.headers.get_all("Transfer-Encoding", []):
                self._empty(400)
                return
            content_types = self.headers.get_all("Content-Type", [])
            if len(content_types) != 1 or content_types[0].split(";", 1)[0].strip().lower() != "application/json":
                self._empty(415)
                return
            lengths = self.headers.get_all("Content-Length", [])
            if len(lengths) != 1:
                self._empty(400)
                return
            length_text = lengths[0]
            if len(length_text) > 9 or not length_text.isascii() or not length_text.isdecimal():
                self._empty(400)
                return
            length = int(length_text)
            if length > MAX_LOCAL_AI_REQUEST_BYTES:
                self._empty(413)
                return
            if length == 0:
                self._empty(400)
                return
            # A socket idle timeout alone permits slow-drip connections to hold
            # threads forever. Bound the *total* read, even when bytes trickle.
            deadline = time.monotonic() + LOCAL_AI_BODY_READ_TIMEOUT_SECONDS
            previous_timeout = self.connection.gettimeout()
            parts = []
            remaining = length
            try:
                while remaining:
                    budget = deadline - time.monotonic()
                    if budget <= 0:
                        raise TimeoutError("Native inference body read deadline exceeded")
                    self.connection.settimeout(budget)
                    part = self.rfile.read1(min(remaining, LOCAL_AI_BODY_READ_CHUNK_BYTES))
                    if not part:
                        self.close_connection = True
                        self._empty(400)
                        return
                    parts.append(part)
                    remaining -= len(part)
            except (OSError, TimeoutError):
                self.close_connection = True
                self._empty(408)
                return
            finally:
                self.connection.settimeout(previous_timeout)
            body = b"".join(parts)
        try:
            status, response_body = forward_local_ai(method, suffix, body)
        except NativeLocalAiUpstreamError:
            # Neither prompts nor completion contents belong in host logs.
            self._empty(503)
            return
        except NativeLocalAiError:
            self._empty(400)
            return
        self._write_local_ai_result(status, response_body)

    def _serve_ask_files(self) -> None:
        if self.server.owner_dev_apps is None or self.path != owner_ask_files.PATH:
            self._empty(404)
            return
        try:
            answer = self.server.ask_files.serve(
                self._read_json_body(owner_ask_files.MAX_BODY) or {}, _owner_state_root(self.server))
            self._empty(204) if answer is None else self._write_json(200, answer)
        except owner_brain.BrainError as exc:
            self._write_json(502, {"reason": str(exc), "retryAfter": exc.retry_after})
        except Exception as exc:  # one word for the page; the words of the owner stay out of the log
            reason = owner_ask_files.reason_of(exc)
            if reason == "failed":
                print(f"ordax-native-host: ask action failed: {type(exc).__name__}", file=sys.stderr, flush=True)
            self._write_json(409, {"reason": reason})

    def _serve_ask_forge(self) -> None:
        if self.server.owner_dev_apps is None or self.path != owner_ask_forge.PATH:
            self._empty(404)
            return
        try:
            answer = self.server.ask_forge.serve(
                _owner_state_root(self.server), self._read_json_body(owner_ask_forge.MAX_BODY) or {})
            self._empty(204) if answer is None else self._write_json(200, answer)
        except owner_ask_forge.ForgeRefused as exc:
            self._write_json(502, {"reason": exc.reason, "message": exc.message})
        except (OSError, ValueError, TypeError) as exc:
            # Only the kind of error: the request belongs to the owner.
            print(f"ordax-native-host: request to the Forge failed: {type(exc).__name__}", file=sys.stderr, flush=True)
            self._write_json(400, {"reason": "storage" if isinstance(exc, OSError) else "failed", "message": None})

    def _serve_owner_brain(self, parsed_path: str) -> None:
        if self.server.owner_dev_apps is None or self.path != parsed_path:
            self._empty(404)
            return
        payload = self._read_json_body(owner_brain.MAX_BODY)
        assistant = self.server.ask_assistant
        state_root = _owner_state_root(self.server)
        action = payload.pop("action", None) if payload and parsed_path != owner_brain.PATH else None
        try:
            if parsed_path == owner_brain.PATH and owner_brain.valid(payload):
                text = assistant.answer(state_root, payload)
                self._empty(204) if text is None else self._write_json(200, {"text": text})
                return
            if parsed_path == owner_ask_voice.PATH:
                if payload or action not in owner_ask_voice.ACTIONS:
                    self._empty(400)
                    return
                done = owner_ask_voice.serve(self.server.ask_recorder, assistant, state_root, action)
                self._empty(204) if done is None else self._write_json(200, done)
                return
            if action == "check-forge" and not payload:
                self._write_json(200, assistant.check_forge(state_root))
                return
            if action == "save":
                owner_brain.save(state_root, payload)
            elif action == "forget" and not payload:
                owner_brain.forget(state_root)
            elif action != "status" or payload:
                self._empty(400)
                return
            self._write_json(200, assistant.describe(state_root))
        except owner_brain.BrainError as exc:
            self._write_json(502, {"reason": str(exc), "retryAfter": exc.retry_after, "provider": exc.provider})
        except (OSError, ValueError) as exc:
            # Only the kind of error: the file and the form hold the key.
            print(f"ordax-native-host: AI choice refused: {type(exc).__name__}", file=sys.stderr, flush=True)
            self._write_json(502, {"reason": "storage" if isinstance(exc, OSError) else "misconfigured", "retryAfter": None, "provider": None})

    def _admit_session_stream(self) -> bool:
        """Capture the session generation for a read/stream response."""
        with self.server.local_session_lock:
            if getattr(self.server, "local_session_locked", False):
                return False
            self._admitted_session_generation = getattr(
                self.server, "local_session_generation", 0)
            return True

    def _session_stream_admitted(self) -> bool:
        generation = getattr(self, "_admitted_session_generation", None)
        if generation is None:
            return True
        return (
            not getattr(self.server, "local_session_locked", False)
            and generation == getattr(self.server, "local_session_generation", 0)
        )

    def _abort_session_stream(self) -> None:
        self.close_connection = True
        try:
            self.connection.shutdown(socket.SHUT_RDWR)
        except OSError:
            pass

    def _write_stream_body(self, payload: bytes) -> bool:
        """Write in chunks, aborting as soon as the session locks."""
        view = memoryview(payload)
        for offset in range(0, len(view), SESSION_STREAM_CHUNK_BYTES):
            if not self._session_stream_admitted():
                self._abort_session_stream()
                return False
            self.wfile.write(view[offset:offset + SESSION_STREAM_CHUNK_BYTES])
        return True

    def _write_json(self, status: int, payload: dict) -> None:
        self._write_json_bytes(status, json.dumps(payload, separators=(",", ":")).encode("utf-8"))

    def _write_json_bytes(self, status: int, body: bytes) -> None:
        if not self._session_stream_admitted():
            self._empty(423)
            return
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.end_headers()
        self.wfile.write(body)

    def _write_download(self, name: str, payload: bytes) -> None:
        if not self._session_stream_admitted():
            self._empty(423)
            return
        encoded_name = quote(name, safe="")
        self.send_response(200)
        self.send_header("Content-Type", "application/octet-stream")
        self.send_header("Content-Disposition", f"attachment; filename*=UTF-8''{encoded_name}")
        self.send_header("Content-Length", str(len(payload)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.end_headers()
        self._write_stream_body(payload)

    def _write_image_preview(self, mime: str, payload: bytes) -> None:
        if not self._session_stream_admitted():
            self._empty(423)
            return
        self.send_response(200)
        self.send_header("Content-Type", mime)
        self.send_header("Content-Length", str(len(payload)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.end_headers()
        self._write_stream_body(payload)

    def _write_media_preview(self, mime, descriptor, size, etag,
                             head_only=False, skip=0) -> None:
        if not self._session_stream_admitted():
            self._empty(423)
            return
        # Range streaming is what makes seek work: without 206 the player
        # must download the whole file before it can jump, and some
        # engines refuse to play at all.  Stream from the fd in bounded
        # chunks; never hold the media in memory.
        byte_range = None
        if if_range_matches(self.headers.get("If-Range"), etag):
            try:
                byte_range = parse_byte_range(self.headers.get("Range"), size)
            except RangeNotSatisfiableError:
                self.send_response(416)
                self.send_header("Content-Range", f"bytes */{size}")
                self.send_header("Accept-Ranges", "bytes")
                self.send_header("ETag", etag)
                self.send_header("Content-Length", "0")
                self.send_header("Cache-Control", "no-store")
                self.send_header("X-Content-Type-Options", "nosniff")
                self.end_headers()
                return
        start, end = byte_range if byte_range is not None else (0, size - 1)
        length = max(0, end - start + 1) if size else 0
        self.send_response(206 if byte_range is not None else 200)
        self.send_header("Content-Type", mime)
        self.send_header("Content-Length", str(length))
        self.send_header("Accept-Ranges", "bytes")
        self.send_header("ETag", etag)
        if byte_range is not None:
            self.send_header(
                "Content-Range", f"bytes {start}-{end}/{size}")
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.end_headers()
        if head_only or length == 0:
            return
        remaining = length
        offset = skip + start
        try:
            while remaining > 0:
                if not self._session_stream_admitted():
                    # Locking aborts delivery instead of the rest of the
                    # private file streaming out after the lock engaged.
                    self._abort_session_stream()
                    return
                chunk = os.pread(descriptor, min(262144, remaining), offset)
                if not chunk:
                    # File shrank mid-stream; the declared length can no
                    # longer be honoured, so stop instead of padding.
                    break
                self.wfile.write(chunk)
                offset += len(chunk)
                remaining -= len(chunk)
        except (BrokenPipeError, ConnectionResetError):
            # Player closed the range request (normal on seek); the next
            # request carries the new offset.
            pass

    def _write_document_preview(self, mime: str, payload: bytes) -> None:
        if not self._session_stream_admitted():
            self._empty(423)
            return
        self.send_response(200)
        self.send_header("Content-Type", mime)
        self.send_header("Content-Length", str(len(payload)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.end_headers()
        self._write_stream_body(payload)

    def _empty(self, status: int, reason: str = "") -> None:
        # Auth/unavailable failures always name their cause in JSON so
        # the UI can explain instead of showing a dead end. Reasons are
        # fixed tokens chosen by the caller, never request data.
        default_reasons = {
            401: "unauthorized",
            403: "forbidden",
            503: "service-unavailable",
        }
        if status in default_reasons:
            self._write_json(status, {"reason": reason or default_reasons[status]})
            return
        self.send_response(status)
        self.send_header("Content-Length", "0")
        self.send_header("Cache-Control", "no-store")
        self.end_headers()

    def _strict_content_length(self, max_bytes: int) -> int | None:
        # One exact Content-Length, no Transfer-Encoding: ambiguous framing
        # is how slow-drip / request-smuggling bodies hold threads.
        if self.headers.get_all("Transfer-Encoding", []):
            return None
        lengths = self.headers.get_all("Content-Length", [])
        if len(lengths) != 1:
            return None
        text = lengths[0].strip()
        if not text.isascii() or not text.isdecimal() or len(text) > 10:
            return None
        length = int(text)
        return length if 0 < length <= max_bytes else None

    def _read_exact_deadline(self, length: int, seconds: float = 15.0) -> bytes | None:
        deadline = time.monotonic() + seconds
        previous = self.connection.gettimeout()
        parts, remaining = [], length
        try:
            while remaining:
                budget = deadline - time.monotonic()
                if budget <= 0:
                    return None
                self.connection.settimeout(budget)
                part = self.rfile.read1(min(remaining, 65536))
                if not part:
                    return None
                parts.append(part)
                remaining -= len(part)
            return b"".join(parts)
        except OSError:
            return None
        finally:
            try:
                self.connection.settimeout(previous)
            except OSError:
                pass

    def _read_json_body(self, max_bytes: int = MAX_CONTROL_BODY) -> dict | None:
        length = self._strict_content_length(max_bytes)
        if length is None:
            return None
        content_type = self.headers.get("Content-Type", "").split(";", 1)[0].strip().lower()
        if content_type != "application/json":
            return None
        raw = self._read_exact_deadline(length)
        if raw is None:
            self.close_connection = True
            return None
        try:
            payload = json.loads(raw.decode("utf-8"))
        except (UnicodeDecodeError, json.JSONDecodeError):
            return None
        return payload if isinstance(payload, dict) else None

    def _read_account_credentials(self) -> dict | None:
        length = self._strict_content_length(MAX_ACCOUNT_CREDENTIAL_BODY)
        if length is None:
            return None
        content_type = self.headers.get("Content-Type", "").split(";", 1)[0].strip().lower()
        raw_bytes = self._read_exact_deadline(length)
        if raw_bytes is None:
            self.close_connection = True
            return None
        try:
            raw = raw_bytes.decode("utf-8")
            if content_type == "application/json":
                payload = json.loads(raw)
                return payload if isinstance(payload, dict) else None
            if content_type == "application/x-www-form-urlencoded":
                parsed = parse_qs(raw, keep_blank_values=True, strict_parsing=False)
                return {
                    key: values[-1]
                    for key, values in parsed.items()
                    if values
                }
        except (UnicodeDecodeError, json.JSONDecodeError, ValueError):
            return None
        return None

    def do_OPTIONS(self) -> None:  # noqa: N802
        if self.path.startswith("/__ordax/native/"):
            self._empty(403)
            return
        # Deliberately no CORS headers. Cross-origin callers cannot use the
        # native control/state APIs through browser preflight.
        self._empty(405)

    def _serve_unlocked_user_file_request(self, handler, *, hold: bool = False) -> None:
        """Admit under the session lock; mutations also drain under it.

        Reads/streams run outside the lock with a captured generation and
        abort their writes when the session locks, so locking is never
        delayed by a slow media client. Mutations (POST) hold the lock
        through completion: a lock transition waits for admitted writes.
        This does NOT make same-origin app JavaScript a separate principal.
        """
        if self.client_address[0] != "127.0.0.1":
            self._empty(403)
            return
        if hold:
            with self.server.local_session_lock:
                if getattr(self.server, "local_session_locked", False):
                    self._empty(423)
                    return
                self._admitted_session_generation = getattr(
                    self.server, "local_session_generation", 0)
                handler()
            return
        if not self._admit_session_stream():
            self._empty(423)
            return
        handler()

    def do_HEAD(self) -> None:  # noqa: N802
        if urlsplit(self.path).path in (MEDIA_PREVIEW_PATH, owner_dev_apps.FILE_PATH):
            # Players probe media with HEAD before ranging into it.
            self._serve_unlocked_user_file_request(
                lambda: self._do_GET(head_only=True))
            return
        if urlsplit(self.path).path == OWNER_APPS_FILE_PATH:
            # Owner-apps player probes its direct URL the same way.
            self._do_GET(head_only=True)
            return
        if urlsplit(self.path).path in USER_FILE_PATHS:
            self._serve_unlocked_user_file_request(lambda: self._empty(405))
            return
        super().do_HEAD()

    def do_GET(self) -> None:  # noqa: N802
        if urlsplit(self.path).path in USER_FILE_PATHS:
            self._serve_unlocked_user_file_request(self._do_GET)
            return
        self._do_GET()

    def _do_GET(self, head_only: bool = False) -> None:
        parsed_path = urlsplit(self.path).path
        if getattr(self.server, "local_session_locked", False) and (
            parsed_path in LOCKED_SENSITIVE_GET_PATHS
            or parsed_path == PRODUCT_CONNECTOR_SETTINGS_PATH
        ):
            self._empty(423)
            return
        if parsed_path == PRODUCT_CONNECTOR_SETTINGS_PATH:
            if urlsplit(self.path).query or self.client_address[0] != "127.0.0.1":
                self._empty(403)
                return
            status_reader = getattr(self.server.account_gateway, "connector_status", None)
            if not callable(status_reader):
                self._empty(503)
                return
            try:
                self._write_json(200, status_reader())
            except (OSError, TypeError, ValueError):
                self._empty(503)
            return
        if parsed_path.startswith(NATIVE_LOCAL_AI_PREFIX + "/"):
            self._serve_local_ai("GET", parsed_path)
            return
        if parsed_path in {ACCOUNT_SESSION_PATH, ACCOUNT_REGISTRATION_POLICY_PATH, ACCOUNT_EXPORT_PATH, ACCOUNT_SPACES_PATH, ACCOUNT_MEMORY_ENTITLEMENT_PATH, ACCOUNT_SYNC_OBJECTS_PATH, ACCOUNT_SYNC_SNAPSHOT_PATH, ACCOUNT_SYNC_CHANGES_PATH}:
            if getattr(self.server, "local_session_locked", False):
                self._empty(423)
                return
            if self.client_address[0] != "127.0.0.1":
                self._empty(403)
                return
            if parsed_path == ACCOUNT_MEMORY_ENTITLEMENT_PATH and urlsplit(self.path).query:
                self._empty(400)
                return
            if self.server.account_gateway is None:
                if parsed_path == ACCOUNT_SESSION_PATH:
                    self._write_json(200, {
                        "$schema": "prototype-ordax.public-identity-session/1",
                        "authenticated": False,
                        "provider": "unconfigured",
                        "status": "anonymous",
                        "accountCloseEnabled": False,
                    })
                else:
                    self._empty(503)
                return
            try:
                if parsed_path == ACCOUNT_MEMORY_ENTITLEMENT_PATH:
                    reply = read_native_memory_cloud_entitlement(self.server.account_gateway)
                    if reply.payload is None:
                        self._empty(reply.status)
                        return
                    self._write_json(reply.status, reply.payload)
                    return
                if parsed_path == ACCOUNT_SESSION_PATH:
                    reply = self.server.account_gateway.session()
                elif parsed_path == ACCOUNT_REGISTRATION_POLICY_PATH:
                    reply = self.server.account_gateway.registration_policy()
                elif parsed_path == ACCOUNT_EXPORT_PATH:
                    reply = self.server.account_gateway.account_export()
                elif parsed_path == ACCOUNT_SPACES_PATH:
                    reply = self.server.account_gateway.spaces()
                elif parsed_path == ACCOUNT_SYNC_SNAPSHOT_PATH:
                    reply = self.server.account_gateway.sync_snapshot(urlsplit(self.path).query)
                elif parsed_path == ACCOUNT_SYNC_CHANGES_PATH:
                    reply = self.server.account_gateway.pull_sync_changes(urlsplit(self.path).query)
                else:
                    reply = self.server.account_gateway.list_sync_objects(urlsplit(self.path).query)
                if not reply.body:
                    self._empty(reply.status)
                    return
                payload = json.loads(reply.body.decode("utf-8"))
                if not isinstance(payload, dict):
                    raise ValueError("gateway JSON object required")
            except NativeMemoryEntitlementProxyError:
                self._empty(503)
                return
            except (NativeAccountGatewayError, UnicodeError, json.JSONDecodeError, ValueError):
                self._empty(503)
                return
            self._write_json(reply.status, payload)
            return
        if parsed_path in {SESSION_PATH, MEMORY_PATH, FILES_PATH, TRASH_PATH, FILE_CONTENT_PATH, FILE_EXPORT_PATH, IMAGE_PREVIEW_PATH, MEDIA_PREVIEW_PATH, DOCUMENT_PREVIEW_PATH, METRICS_PATH, RECOVERY_STATUS_PATH, POWER_STATUS_PATH, HARDWARE_INVENTORY_PATH, STORE_LOCAL_APPS_PATH, SYSTEM_CLIPBOARD_PATH, SECURE_BOOT_PATH, OWNER_NOTES_PATH, CALENDAR_CONTACTS_PATH, OWNER_DEVICES_PATH, OWNER_MEDIA_PATH, BLUETOOTH_PATH, CAPTIVE_PORTAL_PATH, POWER_CAPABILITIES_PATH, OWNER_DISK_PATH, OWNER_DNS_PATH, OWNER_PROXY_PATH, OWNER_WIREGUARD_PATH, OWNER_LOCAL_ACCOUNTS_PATH, OWNER_NOTIFICATIONS_PATH, NETWORK_STATUS_PATH, NETWORK_MANAGEMENT_PATH, DISPLAY_OUTPUTS_PATH, AUDIO_OUTPUTS_PATH, KEYBOARD_LAYOUT_PATH, COMPONENT_RUNTIME_PATH, STORE_CATALOG_PATH, UPDATE_HISTORY_PATH, DIAGNOSTIC_JOURNAL_PATH} and self.client_address[0] != "127.0.0.1":
            self._empty(403)
            return
        if parsed_path.startswith(COMPONENT_MODULE_PREFIX) and self.client_address[0] != "127.0.0.1":
            self._empty(403)
            return
        if parsed_path in {SYNC_STATE_PATH, SYNC_CHECKPOINT_PATH, COMPONENT_STATE_PATH, PROFILE_COMPONENT_INVENTORY_PATH, PROFILE_CONTENT_CONTEXT_PATH, PROFILE_CONTENT_CONTEXT_CAPABILITY_PATH, FIRST_RUN_PATH, FIRST_RUN_CURSOR_PATH, DEVICE_PROFILE_PATH, LOCAL_SESSION_PATH} and self.client_address[0] != "127.0.0.1":
            self._empty(403)
            return
        if parsed_path == METRICS_PATH:
            try:
                metrics = read_system_metrics(self.server.user_root)
            except (OSError, ValueError) as exc:
                print(f"ordax-native-host: could not read system metrics: {exc}", file=sys.stderr, flush=True)
                self._empty(503)
                return
            self._write_json(200, metrics)
            return
        if parsed_path == RECOVERY_STATUS_PATH:
            try:
                recovery_status = read_recovery_status()
            except (OSError, ValueError) as exc:
                print(
                    f"ordax-native-host: recovery status unavailable: {exc}",
                    file=sys.stderr,
                    flush=True,
                )
                self._empty(503)
                return
            self._write_json(200, recovery_status)
            return
        if parsed_path == POWER_STATUS_PATH:
            try:
                power_status = read_power_status()
            except (OSError, ValueError) as exc:
                print(f"ordax-native-host: could not read power status: {exc}", file=sys.stderr, flush=True)
                self._empty(503)
                return
            self._write_json(200, power_status)
            return
        if parsed_path == HARDWARE_INVENTORY_PATH:
            try:
                hardware_inventory = read_hardware_inventory()
            except (OSError, ValueError) as exc:
                print(
                    f"ordax-native-host: could not read hardware inventory: {exc}",
                    file=sys.stderr,
                    flush=True,
                )
                self._empty(503)
                return
            self._write_json(200, hardware_inventory)
            return
        if parsed_path == OWNER_APPS_FILE_PATH:
            if self.client_address[0] != "127.0.0.1":
                self._empty(403); return
            _raw = (parse_qs(urlsplit(self.path).query).get("path") or [""])[0]
            _apps = getattr(self.server, "owner_apps", None) or OwnerApps(_owner_state_root(self.server))
            if (parse_qs(urlsplit(self.path).query).get("thumb") or [""])[0] == "1":
                # Host-generated cached thumbnail: the gallery must not
                # download/decode the full original per preview.
                if not self._admit_session_stream():
                    self._empty(423); return
                try:
                    _thumb = _apps.photo_thumbnail(_raw)
                except OwnerAppsError as exc:
                    self._empty(exc.status); return
                _data = _thumb.read_bytes()
                self.send_response(200)
                self.send_header("Content-Type", "image/jpeg")
                self.send_header("Content-Length", str(len(_data)))
                self.send_header("Cache-Control", "no-store")
                self.end_headers()
                if not head_only:
                    self.wfile.write(_data)
                return
            _opened = open_owner_apps_file(_raw, _apps.media_roots)
            if _opened is None:
                self._empty(404); return
            if not self._admit_session_stream():
                os.close(_opened[1])
                self._empty(423); return
            _mime, _descriptor, _size, _etag = _opened
            try:
                # Same Range writer as media-preview: direct URL + 206 seek,
                # never a whole-file blob in host or player memory. The
                # writer aborts chunk-wise if the session locks mid-stream.
                self._write_media_preview(
                    _mime, _descriptor, _size, _etag, head_only=head_only)
            finally:
                os.close(_descriptor)
            return
        if parsed_path == STORE_LOCAL_APPS_PATH:
            self._write_json(200, list_local_apps(self.server.component_slot_root))
            return
        if parsed_path == SECURE_BOOT_PATH:
            self._write_json(200, secure_boot_status())
            return
        if parsed_path == OWNER_DEVICES_PATH:
            self._write_json(200, owner_devices())
            return
        if parsed_path == OWNER_MEDIA_PATH:
            self._write_json(200, media_inventory())
            return
        if parsed_path == BLUETOOTH_PATH:
            provider = getattr(self.server, "bluetooth_provider", None) or BluetoothProvider()
            self.server.bluetooth_provider = provider
            self._write_json(200, provider.read())
            return
        if parsed_path == CAPTIVE_PORTAL_PATH:
            probe = getattr(self.server, "captive_portal_probe", None) or probe_captive_portal
            self._write_json(200, probe())
            return
        if parsed_path == POWER_CAPABILITIES_PATH:
            self._write_json(
                200, power_capabilities(**_owner_power_paths(self.server)))
            return
        if parsed_path == OWNER_DISK_PATH:
            result = owner_disk_usage(_owner_state_root(self.server))
            self._write_json(200 if result.get("ok") else 422, result)
            return
        if parsed_path == OWNER_PROXY_PATH:
            result = proxy_status(_owner_state_root(self.server))
            self._write_json(200 if result.get("ok") else 422, result)
            return
        if parsed_path == OWNER_DNS_PATH:
            result = owner_dns_status(_owner_resolv_conf(self.server))
            self._write_json(200 if result.get("ok") else 422, result)
            return
        if parsed_path == OWNER_WIREGUARD_PATH:
            self._write_json(200, _owner_wireguard_status(self.server))
            return
        if parsed_path == OWNER_LOCAL_ACCOUNTS_PATH:
            try:
                self._write_json(
                    200, owner_list_accounts(
                        _owner_local_accounts_file(self.server)))
            except OwnerLocalAccountError as exc:
                self._write_json(
                    exc.status, {"ok": False, "reason": exc.reason})
            return
        if parsed_path == OWNER_NOTIFICATIONS_PATH:
            try:
                self._write_json(
                    200, _owner_notifications_store(self.server).snapshot())
            except OwnerNotificationError as exc:
                self._write_json(
                    exc.status, {"ok": False, "reason": exc.reason})
            return
        if parsed_path == CALENDAR_CONTACTS_PATH:
            # Owner-local calendar/contacts: no account/sync gate.
            try:
                state_root = _owner_state_root(self.server)
                self._write_json(200, {
                    **apply_calendar_contacts_action(state_root, {"action": "status"}),
                    "events": apply_calendar_contacts_action(
                        state_root, {"action": "list-events"})["events"],
                    "contacts": apply_calendar_contacts_action(
                        state_root, {"action": "list-contacts"})["contacts"],
                })
            except OwnerCalendarContactsError as exc:
                self._write_json(exc.status, {"available": False, "reason": exc.reason})
            return
        if parsed_path == OWNER_NOTES_PATH:
            params = parse_qs(urlsplit(self.path).query)
            try:
                self._write_json(200, list_notes_tasks(
                    _owner_state_root(self.server),
                    (params.get("q") or [None])[0],
                    (params.get("kind") or [None])[0],
                ))
            except OwnerNotesError as exc:
                self._write_json(exc.status, {"ok": False, "reason": exc.reason})
            return
        if parsed_path == SYSTEM_CLIPBOARD_PATH:
            clipboard = getattr(self.server, "system_clipboard", None)
            if clipboard is None:
                clipboard = WaylandSystemClipboard()
                self.server.system_clipboard = clipboard
            try:
                self._write_json(200, {"schema": "ordax.system-clipboard/1", **clipboard.status(), "text": clipboard.paste_text()})
            except BluetoothError as exc:
                self._write_json(400, {"ok": False, "reason": str(exc)[:200]})
            except SystemClipboardError as exc:
                self._write_json(503, {"schema": "ordax.system-clipboard/1", "available": False, "reason": exc.reason, "text": None})
            return
        if parsed_path == NETWORK_STATUS_PATH:
            try:
                network_status = read_network_status()
            except (OSError, ValueError) as exc:
                print(f"ordax-native-host: could not read network status: {exc}", file=sys.stderr, flush=True)
                self._empty(503)
                return
            self._write_json(200, network_status)
            return
        if parsed_path == NETWORK_MANAGEMENT_PATH:
            supplied_token = self.headers.get(NETWORK_TOKEN_HEADER, "")
            if not hmac.compare_digest(supplied_token, self.server.network_token):
                self._empty(403)
                return
            # Status never waits behind a connect/scan: sysfs + the
            # broker's atomically published snapshot files, no lock.
            try:
                snapshot = read_network_management_snapshot(self.server.network_paths)
            except (OSError, ValueError, KeyError, TypeError) as exc:
                print(f"ordax-native-host: network management status unavailable: {type(exc).__name__}", file=sys.stderr, flush=True)
                self._write_json(503, {"reason": network_management_unavailable_reason()})
                return
            with self.server.network_action_state_lock:
                action_state = dict(self.server.network_action_state)
                # A wedged/expired pending state and a failure that a
                # later recovery already superseded must not mask the
                # live snapshot forever.
                age = time.monotonic() - float(action_state.get("since") or 0)
                recovered = (
                    action_state.get("state") == "failed"
                    and snapshot.get("currentSsid")
                    and (snapshot.get("linkState") or {}).get("state") == "connected"
                )
                if recovered or (
                    action_state.get("state") in {"connecting", "failed"}
                    and action_state.get("since") is not None and age > 55
                ):
                    self.server.network_action_state = {
                        "state": "idle", "action": None, "reason": None,
                    }
                    action_state = dict(self.server.network_action_state)
            if action_state.get("state") in {"connecting", "failed"}:
                snapshot["linkState"] = {
                    "state": "connecting" if action_state["state"] == "connecting"
                    else (action_state.get("reason") or "connect-failed"),
                    "authFailures": (snapshot.get("linkState") or {}).get("authFailures", 0),
                    "wpaState": (snapshot.get("linkState") or {}).get("wpaState"),
                    # Refresh must not drop the rfkill alert.
                    "rfkillBlocked": bool(
                        (snapshot.get("linkState") or {}).get("rfkillBlocked")),
                }
            self._write_json(200, snapshot)
            return
        if parsed_path == DISPLAY_OUTPUTS_PATH:
            if urlsplit(self.path).query:
                self._empty(400)
                return
            supplied_token = self.headers.get(DISPLAY_OUTPUTS_TOKEN_HEADER, "")
            if not hmac.compare_digest(supplied_token, self.server.display_outputs_token):
                self._empty(403)
                return
            try:
                self._write_json(200, self.server.display_outputs_provider.read())
            except (OSError, RuntimeError, TypeError, ValueError) as exc:
                print(f"ordax-native-host: display output discovery unavailable: {exc}", file=sys.stderr, flush=True)
                self._empty(503)
            return
        if parsed_path == AUDIO_OUTPUTS_PATH:
            if urlsplit(self.path).query:
                self._empty(400)
                return
            supplied_token = self.headers.get(AUDIO_OUTPUTS_TOKEN_HEADER, "")
            if not hmac.compare_digest(supplied_token, self.server.audio_outputs_token):
                self._empty(403)
                return
            try:
                self._write_json(200, self.server.audio_outputs_provider.read())
            except (OSError, RuntimeError, TypeError, ValueError) as exc:
                print(f"ordax-native-host: audio output discovery unavailable: {exc}", file=sys.stderr, flush=True)
                self._empty(503)
            return
        if parsed_path == owner_external_disks.PATH:
            self._serve_external_disks()
            return
        if parsed_path == owner_documents.PATH:
            self._serve_document()
            return
        if parsed_path == native_resources.PATH:
            self._serve_resources()
            return
        if parsed_path == owner_health.PATH:
            if self.client_address[0] != "127.0.0.1" or self.server.owner_dev_apps is None or urlsplit(self.path).query:
                self._empty(404)
            else:
                device = owner_ai._device(_owner_state_root(self.server))
                self._write_json(200, owner_health.read(forge=f"{device['relay']}/app" if device else None))
            return
        if parsed_path == owner_dev_apps.INDEX_PATH or parsed_path.startswith(owner_dev_apps.PREFIX):
            apps = self.server.owner_dev_apps
            if self.client_address[0] != "127.0.0.1" or apps is None or urlsplit(self.path).query:
                self._empty(404)
                return
            if parsed_path == owner_dev_apps.INDEX_PATH:
                try:
                    self._write_json(200, apps.index())
                except (OSError, ValueError):
                    self._empty(503)
                return
            served = apps.file(parsed_path)
            if served is None:
                self._empty(404)
                return
            self.send_response(200)
            self.send_header("Content-Type", served[0])
            self.send_header("Content-Length", str(len(served[1])))
            self.end_headers()
            self.wfile.write(served[1])
            return
        if parsed_path.startswith(COMPONENT_MODULE_PREFIX):
            if not self.server.component_slot_read_available:
                self._empty(404)
                return
            if urlsplit(self.path).query:
                self._empty(400)
                return
            try:
                request = parse_component_module_path(parsed_path)
                with self.server.component_slot_lock:
                    payload = read_component_runtime_file(
                        helper_path=self.server.component_channel_bin,
                        trust_path=self.server.component_trust_path,
                        component_id=request.component_id,
                        state=request.state,
                        version=request.version,
                        source_commit=request.source_commit,
                        requested_path=request.requested_path,
                        slot_root=self.server.component_slot_root,
                    )
            except ComponentSlotRequestError:
                self._empty(400)
                return
            except ComponentSlotUnavailableError as exc:
                print(
                    f"ordax-native-host: component slot reader unavailable: {exc}",
                    file=sys.stderr,
                    flush=True,
                )
                self._empty(503)
                return
            except ComponentSlotVerificationError as exc:
                print(
                    f"ordax-native-host: component slot verification failed safely: {exc}",
                    file=sys.stderr,
                    flush=True,
                )
                self._empty(409)
                return

            mime = "application/octet-stream"
            if request.requested_path.endswith((".mjs", ".js")):
                mime = "text/javascript; charset=utf-8"
            elif request.requested_path.endswith(".css"):
                mime = "text/css; charset=utf-8"
            elif request.requested_path.endswith(".json"):
                mime = "application/json; charset=utf-8"
            elif request.requested_path.endswith(".svg"):
                mime = "image/svg+xml"
            elif request.requested_path.endswith(".png"):
                mime = "image/png"
            elif request.requested_path.endswith((".jpg", ".jpeg")):
                mime = "image/jpeg"
            elif request.requested_path.endswith(".webp"):
                mime = "image/webp"
            elif request.requested_path.endswith(".avif"):
                mime = "image/avif"
            elif request.requested_path.endswith(".gif"):
                mime = "image/gif"
            elif request.requested_path.endswith(".woff2"):
                mime = "font/woff2"
            elif request.requested_path.endswith(".woff"):
                mime = "font/woff"
            elif request.requested_path.endswith(".ttf"):
                mime = "font/ttf"
            elif request.requested_path.endswith(".otf"):
                mime = "font/otf"

            self.send_response(200)
            self.send_header("Content-Type", mime)
            self.send_header("Content-Length", str(len(payload)))
            self.send_header("Cache-Control", "no-store")
            self.send_header("X-Content-Type-Options", "nosniff")
            self.end_headers()
            self.wfile.write(payload)
            return

        if parsed_path == STORE_CATALOG_PATH:
            if urlsplit(self.path).query:
                self._empty(400)
                return
            try:
                # The verified last-known-good catalog is the offline
                # catalog: serve it without waiting on the network and
                # revalidate in the background. Blocking this read on a
                # remote fetch (20s) outlived the Surface adapter's 5s
                # deadline, so an offline Store showed no catalog at all
                # despite a verified envelope on disk.
                snapshot = read_native_store_catalog_snapshot(
                    helper_path=Path(self.server.component_channel_bin),
                    trust_path=Path(self.server.component_trust_path),
                    envelope_path=Path(self.server.store_catalog_envelope_path),
                    watermark_path=Path(self.server.store_catalog_watermark_path),
                )
                if self.server.store_catalog_base_origin:
                    if snapshot.get("state") == "ready":
                        _schedule_store_catalog_refresh(self.server)
                    elif _claim_store_catalog_refresh(self.server):
                        # No local catalog yet: one bounded synchronous
                        # attempt inside the adapter deadline, then the
                        # failure backoff keeps later opens instant and
                        # honestly unavailable while offline.
                        success = _acquire_store_catalog_remote(
                            self.server,
                            timeout_seconds=STORE_CATALOG_FIRST_FETCH_TIMEOUT_SECONDS,
                        )
                        _finish_store_catalog_refresh(
                            self.server, success=success
                        )
                        if success:
                            snapshot = read_native_store_catalog_snapshot(
                                helper_path=Path(self.server.component_channel_bin),
                                trust_path=Path(self.server.component_trust_path),
                                envelope_path=Path(
                                    self.server.store_catalog_envelope_path
                                ),
                                watermark_path=Path(
                                    self.server.store_catalog_watermark_path
                                ),
                            )
            except StoreCatalogError as exc:
                print(
                    f"ordax-native-host: Store catalog read failed closed: {exc}",
                    file=sys.stderr,
                    flush=True,
                )
                self._write_json(
                    200,
                    {
                        "schema": "ordax.verified-app-store-catalog/1",
                        "state": "unavailable",
                        "sequence": None,
                        "catalogSha256": None,
                        "source": None,
                        "trust": None,
                        "entries": [],
                        "reason": "native-store-catalog-unavailable",
                        "authority": "none",
                        "catalogAgeSeconds": None,
                    },
                )
                return
            self._write_json(200, snapshot)
            return

        if parsed_path == COMPONENT_RUNTIME_PATH:
            if not self.server.component_slot_read_available:
                self._empty(404)
                return
            try:
                query = parse_qs(
                    urlsplit(self.path).query,
                    keep_blank_values=True,
                    strict_parsing=True,
                )
            except ValueError:
                self._empty(400)
                return
            if set(query) != {"component", "state"}:
                self._empty(400)
                return
            if any(len(values) != 1 for values in query.values()):
                self._empty(400)
                return
            component_id = query["component"][0]
            state = query["state"][0]
            try:
                with self.server.component_slot_lock:
                    resolution = resolve_component_slot(
                        helper_path=self.server.component_channel_bin,
                        trust_path=self.server.component_trust_path,
                        component_id=component_id,
                        state=state,
                        slot_root=self.server.component_slot_root,
                    )
            except ComponentSlotRequestError:
                self._empty(400)
                return
            except ComponentSlotUnavailableError as exc:
                print(
                    f"ordax-native-host: component slot reader unavailable: {exc}",
                    file=sys.stderr,
                    flush=True,
                )
                self._empty(503)
                return
            except ComponentSlotVerificationError as exc:
                print(
                    f"ordax-native-host: component slot verification failed safely: {exc}",
                    file=sys.stderr,
                    flush=True,
                )
                self._empty(409)
                return
            self._write_json(
                200,
                {
                    "componentId": resolution.component_id,
                    "state": resolution.state,
                    "source": resolution.source,
                    "revision": resolution.revision,
                    "version": resolution.version,
                    "sourceCommit": resolution.source_commit,
                    "entrypoint": resolution.entrypoint,
                    "pendingHealth": resolution.pending_health,
                },
            )
            return

        if parsed_path == UPDATE_HISTORY_PATH:
            self._write_json(200, read_update_history())
            return
        if parsed_path == TRASH_PATH:
            try:
                with self.server.file_trash_lock:
                    trash = list_user_trash(self.server.user_root)
            except (OSError, UnicodeError, ValueError) as exc:
                print(
                    f"ordax-native-host: could not read user trash safely: {exc}",
                    file=sys.stderr,
                    flush=True,
                )
                self._empty(503)
                return
            self._write_json(200, trash)
            return
        if parsed_path == IMAGE_PREVIEW_PATH:
            try:
                logical_path = requested_file_path(self.path, IMAGE_PREVIEW_PATH)
                _name, mime, payload = read_user_image_preview(
                    self.server.user_root,
                    logical_path,
                )
            except FileSpaceExportTooLargeError:
                self._empty(413)
                return
            except FileSpaceExportChangedError:
                self._empty(412)
                return
            except FileSpaceImagePreviewTypeError:
                self._empty(415)
                return
            except ValueError:
                self._empty(400)
                return
            except (FileNotFoundError, NotADirectoryError):
                self._empty(404)
                return
            except PermissionError:
                self._empty(403)
                return
            except OSError as exc:
                print(f"ordax-native-host: could not preview user image: {exc}", file=sys.stderr, flush=True)
                self._empty(500)
                return
            self._write_image_preview(mime, payload)
            return

        if parsed_path in (MEDIA_PREVIEW_PATH, owner_dev_apps.FILE_PATH):
            if parsed_path == owner_dev_apps.FILE_PATH and self.server.owner_dev_apps is None:
                self._empty(404)
                return
            descriptor = None
            try:
                logical_path = requested_file_path(self.path, parsed_path)
                _name, mime, descriptor, size, etag = open_user_media_preview(
                    self.server.user_root,
                    logical_path,
                    MEDIA_PREVIEW_TYPES if parsed_path == MEDIA_PREVIEW_PATH else owner_dev_apps.FILE_TYPES,
                )
            except FileSpaceMediaPreviewTypeError:
                self._empty(415)
                return
            except ValueError:
                self._empty(400)
                return
            except (FileNotFoundError, NotADirectoryError):
                self._empty(404)
                return
            except PermissionError:
                self._empty(403)
                return
            except OSError as exc:
                print(f"ordax-native-host: could not preview user media: {exc}", file=sys.stderr, flush=True)
                self._empty(500)
                return
            try:
                skip = 0
                if parsed_path == owner_dev_apps.FILE_PATH and mime == "audio/mpeg":
                    skip, size = owner_dev_apps.sound_span(descriptor, size)
                self._write_media_preview(
                    mime, descriptor, size, etag, head_only=head_only, skip=skip)
            finally:
                os.close(descriptor)
            return

        if parsed_path == DOCUMENT_PREVIEW_PATH:
            try:
                logical_path = requested_file_path(self.path, DOCUMENT_PREVIEW_PATH)
                _name, mime, payload = read_user_document_preview(
                    self.server.user_root,
                    logical_path,
                )
            except FileSpaceExportTooLargeError:
                self._empty(413)
                return
            except FileSpaceExportChangedError:
                self._empty(412)
                return
            except FileSpaceDocumentPreviewTypeError:
                self._empty(415)
                return
            except ValueError:
                self._empty(400)
                return
            except (FileNotFoundError, NotADirectoryError):
                self._empty(404)
                return
            except PermissionError:
                self._empty(403)
                return
            except OSError as exc:
                print(f"ordax-native-host: could not preview user document: {exc}", file=sys.stderr, flush=True)
                self._empty(500)
                return
            self._write_document_preview(mime, payload)
            return

        if parsed_path == FILE_EXPORT_PATH:
            try:
                logical_path = requested_file_path(self.path, FILE_EXPORT_PATH)
                name, payload = read_user_export_file(self.server.user_root, logical_path)
            except FileSpaceExportTooLargeError:
                self._empty(413)
                return
            except FileSpaceExportChangedError:
                self._empty(412)
                return
            except ValueError:
                self._empty(400)
                return
            except (FileNotFoundError, NotADirectoryError):
                self._empty(404)
                return
            except PermissionError:
                self._empty(403)
                return
            except OSError as exc:
                print(f"ordax-native-host: could not export user file: {exc}", file=sys.stderr, flush=True)
                self._empty(500)
                return
            self._write_download(name, payload)
            return

        if parsed_path == FILE_CONTENT_PATH:
            try:
                logical_path = requested_file_path(self.path, FILE_CONTENT_PATH)
                payload = read_user_text_file(self.server.user_root, logical_path)
            except FileSpaceTextTooLargeError:
                self._empty(413)
                return
            except FileSpaceTextEncodingError:
                self._empty(415)
                return
            except ValueError:
                self._empty(400)
                return
            except (FileNotFoundError, NotADirectoryError):
                self._empty(404)
                return
            except PermissionError:
                self._empty(403)
                return
            except OSError as exc:
                print(f"ordax-native-host: could not read user text file: {exc}", file=sys.stderr, flush=True)
                self._empty(500)
                return
            self._write_json(200, payload)
            return
        if parsed_path == FILES_PATH:
            try:
                logical_path = requested_file_path(self.path)
                listing = list_user_directory(self.server.user_root, logical_path)
            except ValueError:
                self._empty(400)
                return
            except (FileNotFoundError, NotADirectoryError):
                self._empty(404)
                return
            except PermissionError:
                self._empty(403)
                return
            except OSError as exc:
                print(f"ordax-native-host: could not list user files: {exc}", file=sys.stderr, flush=True)
                self._empty(500)
                return
            self._write_json(200, listing)
            return
        if self.path == SESSION_PATH:
            self._write_json(
                200,
                {
                    # Locked: only the power token (lock-screen power menu)
                    # is handed out; every other capability token stays
                    # blank until unlock. Unlocked: unchanged owner-direct.
                    "token": self.server.power_token,
                    "networkToken": "" if getattr(self.server, "local_session_locked", False) else self.server.network_token,
                    "displayOutputsToken": "" if getattr(self.server, "local_session_locked", False) else self.server.display_outputs_token,
                    "audioOutputsToken": "" if getattr(self.server, "local_session_locked", False) else self.server.audio_outputs_token,
                    "diagnosticToken": "" if getattr(self.server, "local_session_locked", False) else self.server.diagnostic_token,
                    "productMode": self.server.product_mode,
                    "profileActivationAvailable": self.server.profile_activation_available,
                    "profileActivationToken": "" if getattr(self.server, "local_session_locked", False) else self.server.profile_activation_token,
                    "componentSlotReadAvailable": self.server.component_slot_read_available,
                    "supportedActions": list(self.server.supported_actions),
                    "ownerSubjectId": owner_subject_id(
                        getattr(self.server, "owner_mcp_key_files", OWNER_MCP_KEY_FILES)
                    ),
                },
            )
            return
        if self.path == UPDATE_PATH:
            update_state = read_update_state()
            if update_state is None:
                update_state = {
                    "sourceSha": "unavailable",
                    "targetSha": "",
                    "status": "unavailable",
                    "phase": "error",
                    "applyMode": "none",
                    "attemptId": "",
                    "bootRefreshRequired": False,
                    "checkedAt": "unknown",
                    "lastAppliedSha": "",
                    "lastAppliedAt": "unknown",
                    "rejectedSha": "",
                    "lastError": "update-state-unavailable",
                }
                status = 503
            else:
                update_state = dict(update_state)
                status = 200
            update_state["healthToken"] = "" if getattr(self.server, "local_session_locked", False) else self.server.health_token
            owner_usb = (
                self.server.distribution_profile == "owner-development"
                and self.server.product_mode == "usb"
            )
            can_check = bool(self.server.manual_update_action)
            update_state["manualCheckAvailable"] = can_check
            update_state["manualCheckPending"] = can_check and (
                manual_update_request_pending() or update_state.get("status") == "updating"
            )
            update_state["manualCheckToken"] = self.server.manual_update_token if can_check and not getattr(self.server, "local_session_locked", False) else ""
            update_state["manualCheckCompletedAt"] = manual_check_completed_at(
                self.server, update_state, update_state["manualCheckPending"],
            )
            update_state["remoteCheckReason"] = remote_check_reason(update_state)
            if owner_usb:
                update_state["hostPower"] = read_owner_usb_power_receipts()
            self._write_json(status, update_state)
            return
        if self.path == PREFERENCES_PATH:
            self._write_json(200, read_preferences())
            return
        if self.path == SPACE_SELECTION_PATH:
            try:
                self._write_json(200, read_space_selection())
            except (OSError, ValueError) as exc:
                print(f"ordax-native-host: could not read Space selection: {exc}", file=sys.stderr, flush=True)
                self._empty(500)
            return
        if parsed_path == KEYBOARD_LAYOUT_PATH:
            self._write_json(200, keyboard_layout_snapshot())
            return
        if parsed_path == FIRST_RUN_PATH:
            self._write_json(200, read_first_run_state())
            return
        if parsed_path == FIRST_RUN_CURSOR_PATH:
            self._write_json(200, read_first_run_cursor())
            return
        if parsed_path == DEVICE_PROFILE_PATH:
            try:
                self._write_json(200, read_device_profile())
            except (OSError, UnicodeError, json.JSONDecodeError, ValueError) as exc:
                print(f"ordax-native-host: could not read device profile: {exc}", file=sys.stderr, flush=True)
                self._empty(500)
            return
        if parsed_path == LOCAL_SESSION_PATH:
            with self.server.local_session_lock:
                snapshot = local_session_snapshot(self.server)
            self._write_json(200, snapshot)
            return
        if self.path == MEMORY_PATH:
            try:
                payload = read_memory_endpoint()
            except (OSError, UnicodeError, ValueError) as exc:
                print(
                    f"ordax-native-host: could not read Intelligence memory: {exc}",
                    file=sys.stderr,
                    flush=True,
                )
                self._empty(500)
                return
            self._write_json(200, payload)
            return
        if self.path == PROJECT_STATE_PATH:
            try:
                payload = read_project_endpoint()
            except (OSError, UnicodeError, ValueError, ProjectEndpointRequestError) as exc:
                print(
                    f"ordax-native-host: could not read Project state: {exc}",
                    file=sys.stderr,
                    flush=True,
                )
                self._empty(500)
                return
            self._write_json(200, payload)
            return

        if self.path == COMPONENT_STATE_PATH:
            try:
                payload = read_component_state_payload()
            except (OSError, UnicodeError, ValueError) as exc:
                print(
                    f"ordax-native-host: could not read component state: {exc}",
                    file=sys.stderr,
                    flush=True,
                )
                self._empty(500)
                return
            self._write_json(200, {"payload": payload})
            return
        if self.path == PROFILE_COMPONENT_INVENTORY_PATH:
            try:
                payload = read_profile_component_inventory()
            except (OSError, UnicodeError, ValueError) as exc:
                print(
                    f"ordax-native-host: could not read Profile component inventory: {exc}",
                    file=sys.stderr,
                    flush=True,
                )
                self._empty(500)
                return
            self._write_json(200, payload)
            return
        if self.path == PROFILE_ACTIVATION_STATE_PATH:
            try:
                payload = read_profile_activation_state()
            except (OSError, UnicodeError, ValueError) as exc:
                print(
                    f"ordax-native-host: could not read Profile activation state: {exc}",
                    file=sys.stderr,
                    flush=True,
                )
                self._empty(500)
                return
            self._write_json(200, payload)
            return
        if parsed_path == PROFILE_CONTENT_CONTEXT_CAPABILITY_PATH:
            self._write_json(
                200,
                {
                    "schema": "ordax.profile-content-context-capability/1",
                    "available": self.server.distribution_profile in {"owner-development", "stable-mvp"},
                },
            )
            return
        if parsed_path == PROFILE_CONTENT_CONTEXT_PATH:
            if self.server.distribution_profile not in {"owner-development", "stable-mvp"}:
                self._empty(404)
                return
            try:
                space_id, relevance_query = requested_profile_content_parameters(self.path)
                payload = read_active_profile_content_context(space_id, query=relevance_query)
            except (OSError, UnicodeError, ValueError) as exc:
                print(
                    f"ordax-native-host: Profile content context unavailable safely: {exc}",
                    file=sys.stderr,
                    flush=True,
                )
                self._empty(409)
                return
            self._write_json(200, payload)
            return
        if self.path == SYNC_STATE_PATH:
            self._write_json(200, {"payload": read_sync_state_payload()})
            return
        if self.path == SYNC_CHECKPOINT_PATH:
            self._write_json(200, {"checkpoint": read_sync_checkpoint()})
            return
        if self.path == DIAGNOSTIC_JOURNAL_PATH:
            try:
                payload = read_diagnostic_journal_payload()
            except (OSError, UnicodeError, ValueError) as exc:
                print(
                    f"ordax-native-host: could not read diagnostic journal: {exc}",
                    file=sys.stderr,
                    flush=True,
                )
                self._empty(500)
                return
            self._write_json(200, {"payload": payload})
            return
        super().do_GET()

    def do_POST(self) -> None:  # noqa: N802
        if urlsplit(self.path).path in USER_FILE_PATHS:
            self._serve_unlocked_user_file_request(self._do_POST, hold=True)
            return
        self._do_POST()

    def _serve_external_disks(self, payload: dict | None = None) -> None:
        disks = self.server.external_disks
        if disks is None or self.path != owner_external_disks.PATH:
            self._empty(404)
            return
        try:
            if payload is None:
                self._write_json(200, {**disks.read(), "copy": self.server.disk_copy.state})
            elif payload == {"action": "stop-copy"}:
                self.server.disk_copy.stop.set()
                self._write_json(200, {})
            elif set(payload) == {"action", "path", "to", "move"} and payload["action"] == "paste":
                self.server.disk_copy.paste(payload["path"], payload["to"], payload["move"])
                self._write_json(202, {})
            elif set(payload) == {"action", "path"} and payload["action"] == "unpack":
                self.server.disk_copy.unpack(payload["path"])
                self._write_json(202, {})
            elif set(payload) == {"action", "id"} and payload["action"] == "save-mine":
                self.server.disk_copy.save_mine(disks.opened(payload["id"]))
                self._write_json(202, {})
            elif set(payload) == {"action", "path", "to"} and payload["action"] == "rescue":
                self.server.disk_copy.rescue(payload["path"], payload["to"])
                self._write_json(202, {})
            elif set(payload) != {"action", "id"} or payload["action"] not in ("open", "write", "remove"):
                self._empty(400)
            elif payload["action"] == "write":
                self._write_json(200, {"folder": disks.write(payload["id"])})
            elif payload["action"] == "open":
                self._write_json(200, {"folder": disks.open(payload["id"])})
            else:
                disks.remove(payload["id"])
                self._write_json(200, {"folder": None})
        except owner_external_disks.ExternalDiskError as exc:
            self._write_json(409, {"reason": str(exc)})
        except ValueError:
            self._empty(400)
        except OSError as exc:
            print(f"ordax-native-host: external disks unavailable: {exc}", file=sys.stderr, flush=True)
            self._empty(503)

    def _serve_document(self) -> None:
        if self.server.owner_dev_apps is None:
            self._empty(404)
            return
        descriptor = None
        try:
            logical_path, part = owner_documents.requested(self.path)
            name, _mime, descriptor, _size, _etag = open_user_media_preview(
                self.server.user_root, logical_path, dict.fromkeys(owner_documents.KINDS, ""))
            answer = self.server.documents.read(descriptor, os.path.splitext(name)[1].lower(), part)
        except owner_documents.Unreadable as exc:
            self._write_json(422, {"reason": str(exc)})
            return
        except FileSpaceMediaPreviewTypeError:
            self._empty(415)
            return
        except ValueError:
            self._empty(400)
            return
        except (FileNotFoundError, NotADirectoryError):
            self._empty(404)
            return
        except PermissionError:
            self._empty(403)
            return
        except OSError as exc:
            print(f"ordax-native-host: could not read a document: {exc}", file=sys.stderr, flush=True)
            self._empty(500)
            return
        finally:
            if descriptor is not None:
                os.close(descriptor)
        self._write_json_bytes(200, answer)

    def _serve_resources(self, payload: dict | None = None) -> None:
        if self.client_address[0] != "127.0.0.1" or self.path != native_resources.PATH:
            self._empty(404)
            return
        try:
            if payload is None:
                self._write_json(200, self.server.resources.read())
            elif set(payload) != {"action", "id"} or payload["action"] != "close" or not isinstance(payload["id"], str):
                self._empty(400)
            else:
                self.server.resources.close(payload["id"])
                self._write_json(200, {"closed": True})
        except native_resources.ResourceError as exc:
            self._write_json(409, {"reason": str(exc)})
        except ValueError:
            self._empty(503 if payload is None else 400)
        except OSError as exc:
            print(f"ordax-native-host: resources unavailable: {exc}", file=sys.stderr, flush=True)
            self._empty(503)

    def _serve_owner_dev_data(self, app: str) -> None:
        if self.server.owner_dev_apps is None:
            self._empty(404)
            return
        length = self._strict_content_length(MAX_APP_DATA_REQUEST_BODY_BYTES)
        if length is None or self.headers.get_content_type() != "application/json":
            self._empty(400)
            return
        body = self._read_exact_deadline(length)
        if body is None:
            self.close_connection = True
            self._empty(400)
            return
        try:
            self._write_json(200, self.server.owner_dev_apps.data(app, body))
        except PermissionError:
            self._empty(404)
        except AppDataEndpointRequestError as exc:
            conflict = {} if exc.actual_revision is None else {"actualRevision": exc.actual_revision}
            self._write_json(exc.status_code, {"error": str(exc), **conflict})
        except OSError as exc:
            print(f"ordax-native-host: could not keep app data: {exc}", file=sys.stderr, flush=True)
            self._empty(503)

    def _do_POST(self) -> None:
        if self.client_address[0] != "127.0.0.1":
            self._empty(403)
            return

        parsed_path = urlsplit(self.path).path
        if getattr(self.server, "local_session_locked", False) and (
            parsed_path in LOCKED_SENSITIVE_POST_PATHS
        ):
            self._empty(423)
            return
        if parsed_path == UPDATE_CHECK_PATH:
            if self.path != UPDATE_CHECK_PATH:
                self._empty(400)
                return
            if not self.server.manual_update_action:
                self._empty(404)
                return
            if not hmac.compare_digest(
                self.headers.get(UPDATE_TOKEN_HEADER, ""),
                self.server.manual_update_token,
            ):
                self._empty(403, "update-check-token-invalid")
                return
            body = self._read_json_body(MAX_CONTROL_BODY)
            if not isinstance(body, dict) or set(body) != {"action"} or body.get("action") != "check":
                self._empty(400)
                return
            try:
                with self.server.manual_update_lock:
                    queued = queue_manual_update_check(self.server.manual_update_action)
            except OSError as exc:
                print(f"ordax-native-host: update check queue unavailable: {exc}", file=sys.stderr, flush=True)
                self._empty(503, "update-check-queue-unavailable")
                return
            if queued:
                baseline_state = read_update_state() or {}
                self.server.manual_check_baseline_checked_at = baseline_state.get("checkedAt", "")
                self.server.manual_check_completed_at = ""
            self._write_json(202, {
                "schema": "ordax.manual-update-request/1",
                "state": "queued" if queued else "pending",
            })
            return
        if parsed_path == PRODUCT_CONNECTOR_SETTINGS_PATH:
            if urlsplit(self.path).query:
                self._empty(400)
                return
            configure = getattr(self.server.account_gateway, "configure_connector_visibility", None)
            if not callable(configure):
                self._empty(503)
                return
            body = self._read_json_body(MAX_PRODUCT_CONNECTOR_SETTINGS_BODY)
            if body is None or set(body) != {"enabled"} or type(body["enabled"]) is not bool:
                self._empty(400)
                return
            try:
                self._write_json(200, configure(body["enabled"]))
            except PermissionError:
                self._empty(401)
            except (OSError, RuntimeError, TypeError, ValueError):
                self._empty(503)
            return
        if parsed_path.startswith(NATIVE_LOCAL_AI_PREFIX + "/"):
            self._serve_local_ai("POST", parsed_path)
            return
        if parsed_path in (owner_brain.PATH, owner_brain.SETUP_PATH, owner_ask_voice.PATH):
            self._serve_owner_brain(parsed_path)
            return
        if parsed_path == owner_ask_files.PATH:
            self._serve_ask_files()
            return
        if parsed_path == owner_ask_forge.PATH:
            self._serve_ask_forge()
            return
        if parsed_path == native_resources.PATH:
            self._serve_resources(self._read_json_body() or {})
            return
        if parsed_path == owner_external_disks.PATH:
            self._serve_external_disks(self._read_json_body() or {})
            return
        if parsed_path.startswith(owner_dev_apps.DATA_PATH):
            self._serve_owner_dev_data(parsed_path.removeprefix(owner_dev_apps.DATA_PATH))
            return
        if parsed_path == STORE_LOCAL_INSTALL_PATH:
            if urlsplit(self.path).query:
                self._empty(400)
                return
            payload = self._read_json_body(MAX_STORE_LOCAL_INSTALL_BODY)
            if payload is None:
                self._write_json(400, {
                    "schema": "ordax.store-local-install-result/1",
                    "state": "error",
                    "reason": "local-install-request-invalid",
                    "verified": False,
                })
                return
            try:
                with self.server.store_lifecycle_lock:
                    source_value = payload.get("source") if isinstance(payload, dict) else None
                    if isinstance(source_value, str) and source_value.strip().lower().startswith(("http://", "https://")):
                        result = install_local_app_from_url(payload, install_root=self.server.component_slot_root)
                    else:
                        result = install_local_app(
                        payload,
                        install_root=self.server.component_slot_root,
                        checkout_roots=getattr(
                            self.server, "owner_checkout_roots", OWNER_CHECKOUT_ROOTS
                        ),
                        state_roots=getattr(
                            self.server, "owner_state_roots", OWNER_STATE_ROOTS
                        ),
                    )
            except (LocalInstallError, OwnerLocalAppError) as exc:
                self._write_json(exc.status, {
                    "schema": "ordax.store-local-install-result/1",
                    "state": "error",
                    "reason": exc.reason,
                    "verified": False,
                    "warning": OWNER_LOCAL_INSTALL_WARNING,
                })
                return
            except OSError as exc:
                print(
                    f"ordax-native-host: local install failed: {exc}",
                    file=sys.stderr, flush=True,
                )
                self._write_json(503, {
                    "schema": "ordax.store-local-install-result/1",
                    "state": "error",
                    "reason": "local-install-failed",
                    "verified": False,
                })
                return
            self._write_json(200, result)
            return
        if parsed_path == DEVTOOLS_PATH:
            # Owner devtools (git/editor/containers/vm/ssh/sync): loopback
            # only, same admission as terminal/backup, no account gate.
            # Operational failures ride in-band (ok/exitCode/reason) like
            # the terminal; validation/traversal use the error status.
            if self.client_address[0] != "127.0.0.1":
                self._empty(403); return
            payload = self._read_json_body(MAX_DEVTOOLS_BODY)
            if payload is None:
                self._write_json(400, {"ok": False, "reason": "devtools-request-invalid"})
                return
            action = payload.get("action")
            inner = payload.get("payload")
            if inner is None:
                inner = {k: v for k, v in payload.items() if k != "action"}
            try:
                tools = getattr(self.server, "owner_devtools", None)
                if tools is not None:
                    result = tools.dispatch(action, inner)
                else:
                    result = dispatch_owner_devtools(
                        action, inner,
                        checkout_roots=getattr(
                            self.server, "owner_checkout_roots", OWNER_CHECKOUT_ROOTS
                        ),
                        state_roots=getattr(
                            self.server, "owner_state_roots", OWNER_STATE_ROOTS
                        ),
                        local_install_root=self.server.component_slot_root,
                    )
                self._write_json(200, result)
            except OwnerDevtoolsError as exc:
                self._write_json(exc.status, {"ok": False, "reason": exc.reason})
            except OSError as exc:
                self._write_json(503, {"ok": False, "reason": "devtools-failed",
                                       "detail": str(exc)[:200]})
            return
        if parsed_path in {STORE_LOCAL_UNINSTALL_PATH, STORE_ERASE_APP_DATA_PATH, OWNER_BACKUP_PATH, SYSTEM_CLIPBOARD_PATH, TERMINAL_PATH, OWNER_PRINTER_PATH, OWNER_BRIGHTNESS_PATH, OWNER_SCANNER_PATH, OWNER_OCR_PATH, OWNER_INSTALLER_PLAN_PATH, OWNER_MEDIA_PATH, BLUETOOTH_PATH, OWNER_DISK_PATH, OWNER_DNS_PATH, OWNER_PROXY_PATH, OWNER_WIREGUARD_PATH, OWNER_LOCAL_ACCOUNTS_PATH, OWNER_NOTIFICATIONS_PATH, OWNER_NOTES_PATH, CALENDAR_CONTACTS_PATH, OWNER_APPS_PATH, VOICE_CONVERSATION_PATH, OWNER_VOICE_PATH, OWNER_ROUTINES_PATH}:
            if self.client_address[0] != "127.0.0.1":
                self._empty(403); return
            payload = self._read_json_body(
                25165824 if parsed_path == OWNER_APPS_PATH else 2621440 if parsed_path == CALENDAR_CONTACTS_PATH else MAX_OWNER_NOTES_BODY if parsed_path == OWNER_NOTES_PATH else 262144
            )
            if payload is None:
                if parsed_path == OWNER_NOTES_PATH:
                    self._write_json(400, {"ok": False, "reason": "notes-request-invalid"})
                    return
                payload = {}
            try:
                if parsed_path == STORE_LOCAL_UNINSTALL_PATH:
                    with self.server.store_lifecycle_lock:
                        self._write_json(200, uninstall_local_app(payload.get("appId"), install_root=self.server.component_slot_root))
                elif parsed_path == STORE_ERASE_APP_DATA_PATH:
                    # Explicit owner erase of the separate App Data
                    # partition(s); uninstall alone never touches them.
                    # Host resolves publisher identity from the partition
                    # manifest; the UI only names the catalog appId.
                    try:
                        with self.server.store_lifecycle_lock:
                            result = erase_app_data_for_app(
                                payload.get("appId"),
                                root=getattr(self.server, "app_data_root", None)
                                or DEFAULT_APP_DATA_ROOT,
                            )
                    except ValueError as exc:
                        self._write_json(400, {"ok": False,
                                               "reason": "store-erase-app-data-invalid",
                                               "detail": str(exc)[:200]})
                    else:
                        self._write_json(200, {"schema": "ordax.store-erase-app-data/1",
                                               "ok": True, **result})
                elif parsed_path == SYSTEM_CLIPBOARD_PATH:
                    clipboard = getattr(self.server, "system_clipboard", None)
                    if clipboard is None:
                        clipboard = WaylandSystemClipboard()
                        self.server.system_clipboard = clipboard
                    if payload.get("action") == "clear":
                        clipboard.clear()
                    else:
                        clipboard.copy_text(payload.get("text"), clear_after_seconds=30 if payload.get("sensitive") is True else None)
                    self._write_json(200, {"schema": "ordax.system-clipboard/1", "available": True, "reason": None})
                elif parsed_path == OWNER_PRINTER_PATH:
                    action = payload.get("action")
                    if action == "discover":
                        result = printer_discover()
                    elif action == "add":
                        result = printer_add(payload.get("name"), payload.get("uri"),
                                             payload.get("makeDefault"))
                    elif action == "jobs":
                        result = printer_jobs()
                    elif action == "cancel":
                        result = printer_cancel(payload.get("job"))
                    elif action == "print-file":
                        roots = tuple(getattr(self.server, "owner_state_roots", OWNER_STATE_ROOTS)) + ("/var/lib/ordax-user",)
                        result = print_file(payload.get("path"), payload.get("printer"),
                                            payload.get("copies", 1), roots=roots)
                    elif action in (None, "print"):
                        result = print_text(payload.get("text"), payload.get("printer"))
                    else:
                        result = {"ok": False, "reason": "printer-action-invalid"}
                    self._write_json(200 if result.get("ok", result.get("available")) else 422, result)
                elif parsed_path == OWNER_BRIGHTNESS_PATH:
                    result = set_brightness(payload.get("kind"), payload.get("percent"), payload.get("name"))
                    self._write_json(200 if result.get("ok") else 422, result)
                elif parsed_path == OWNER_SCANNER_PATH:
                    action = payload.get("action")
                    if action == "scan":
                        result = scan_document(payload.get("device"))
                    elif action in (None, "status"):
                        result = scanner_status()
                    else:
                        result = {"ok": False, "reason": "scanner-action-invalid"}
                    self._write_json(200 if result.get("ok", result.get("available")) else 422, result)
                elif parsed_path == OWNER_OCR_PATH:
                    if payload.get("action") == "status":
                        self._write_json(200, ocr_status())
                    elif payload.get("action") == "recognize":
                        roots = (self.server.user_root,
                                 str(_owner_state_root(self.server)))
                        result = ocr_image(payload.get("path"), roots,
                                           payload.get("language"))
                        self._write_json(200 if result.get("ok") else 422, result)
                    else:
                        self._write_json(400, {"ok": False, "reason": "ocr-action-invalid"})
                elif parsed_path == OWNER_INSTALLER_PLAN_PATH:
                    result = installer_plan(payload.get("device"))
                    self._write_json(200 if result.get("ok") else 422, result)
                elif parsed_path == OWNER_MEDIA_PATH:
                    self._write_json(200, _owner_media_action(self.server, payload))
                elif parsed_path == BLUETOOTH_PATH:
                    provider = getattr(self.server, "bluetooth_provider", None) or BluetoothProvider()
                    self.server.bluetooth_provider = provider
                    action = payload.get("action")
                    try:
                        if action == "scan":
                            self._write_json(200, provider.scan(payload.get("seconds", 8)))
                        elif action == "adapter":
                            self._write_json(200, provider.set_adapter(
                                payload.get("setting"), payload.get("enabled")))
                        elif action in {"pair", "trust", "connect", "disconnect", "remove", "untrust"}:
                            self._write_json(200, provider.act(action, payload.get("address")))
                        else:
                            self._write_json(400, {"ok": False, "reason": "bluetooth-action-invalid"})
                    except BluetoothError:
                        self._write_json(400, {"ok": False, "reason": "bluetooth-action-invalid"})
                elif parsed_path == OWNER_DISK_PATH:
                    status, result = _owner_disk_action(self.server, payload)
                    self._write_json(status, result)
                elif parsed_path == OWNER_PROXY_PATH:
                    status, result = _owner_proxy_action(self.server, payload)
                    self._write_json(status, result)
                elif parsed_path == OWNER_DNS_PATH:
                    status, result = _owner_dns_action(self.server, payload)
                    self._write_json(status, result)
                elif parsed_path == OWNER_WIREGUARD_PATH:
                    status, result = _owner_wireguard_action(
                        self.server, payload)
                    self._write_json(status, result)
                elif parsed_path == OWNER_LOCAL_ACCOUNTS_PATH:
                    status, result = _owner_local_accounts_action(
                        self.server, payload)
                    self._write_json(status, result)
                elif parsed_path == OWNER_NOTIFICATIONS_PATH:
                    status, result = _owner_notifications_action(
                        self.server, payload)
                    self._write_json(status, result)
                elif parsed_path == OWNER_NOTES_PATH:
                    self._write_json(200, handle_owner_notes_action(
                        _owner_state_root(self.server), payload))
                elif parsed_path == CALENDAR_CONTACTS_PATH:
                    self._write_json(200, apply_calendar_contacts_action(
                        _owner_state_root(self.server), payload))
                elif parsed_path == TERMINAL_PATH:
                    # Sessions: a payload may name a terminal session
                    # (one per terminal tab). Absent = the legacy
                    # session, whose cwd keeps its historical home in
                    # the server attribute. A present-but-malformed id
                    # is a named failure, never a silent fall back to
                    # the legacy session: isolation is the whole point.
                    session = payload.get("session")
                    if session is not None and (
                            not isinstance(session, str)
                            or not _TERMINAL_SESSION_ID_RE.fullmatch(session)):
                        self._write_json(400, {
                            "ok": False, "reason": "terminal-session-invalid"})
                    elif payload.get("action") == "cancel":
                        self._write_json(200, cancel_owner_terminal(payload.get("commandId")))
                    elif payload.get("action") == "close":
                        # A tab closed: forget that session's stored
                        # directory. A command still running under it
                        # was already cancelled by the UI ("cancel").
                        _terminal_session_close(self.server, session)
                        self._write_json(200, {"ok": True})
                    elif payload.get("action") == "cwd":
                        # Prompt query: report where this terminal
                        # session currently is WITHOUT running a
                        # command, so a (re)opened terminal window can
                        # show the real session directory in its
                        # prompt. A stored directory that vanished
                        # honestly falls back to the state root.
                        self._write_json(200, {
                            "ok": True,
                            "cwd": _terminal_session_cwd(
                                self.server, session,
                                _owner_state_root(self.server)),
                        })
                    elif payload.get("action") == "list":
                        # Tab completion lists the directory the next
                        # command would see: relative paths resolve
                        # against the session cwd.
                        self._write_json(200, list_owner_terminal_directory(
                            payload.get("path"),
                            cwd=_terminal_session_cwd(
                                self.server, session,
                                _owner_state_root(self.server))))
                    else:
                        # Session cwd persists across commands (cd
                        # sticks), starting at the owner state root.
                        # Each named session keeps its own cwd.
                        result = run_owner_terminal(
                            payload.get("command"),
                            cwd=_terminal_session_cwd(
                                self.server, session,
                                _owner_state_root(self.server)),
                            install_root=self.server.component_slot_root,
                            command_id=payload.get("commandId"))
                        if result.get("cwd"):
                            _terminal_session_remember(
                                self.server, session, result["cwd"])
                        self._write_json(200, result)
                elif parsed_path == OWNER_APPS_PATH:
                    apps = getattr(self.server, "owner_apps", None) or OwnerApps(_owner_state_root(self.server))
                    self._write_json(200, apps.dispatch(payload))
                elif parsed_path == VOICE_CONVERSATION_PATH:
                    try:
                        self._write_json(200, voice_conversation(payload, state_root=_owner_state_root(self.server)))
                    except VoiceError as exc:
                        self._write_json(503, {"schema": "ordax.voice-conversation/1", "available": False, "reason": exc.reason})
                elif parsed_path == OWNER_VOICE_PATH:
                    state_root = _owner_state_root(self.server)
                    action = payload.get("action", "status")
                    if action == "status":
                        self._write_json(200, voice_status(state_root))
                    elif action == "speak":
                        self._write_json(200, voice_speak(state_root, payload.get("text")))
                    elif action == "transcribe":
                        audio = payload.get("audio")
                        if not isinstance(audio, str) or not _within_roots(Path(audio), tuple(getattr(self.server, "owner_state_roots", OWNER_STATE_ROOTS))):
                            self._write_json(403, {"ok": False, "reason": "audio-outside-state"}); return
                        self._write_json(200, voice_transcribe(state_root, audio, payload.get("language", "pt")))
                    else:
                        self._write_json(400, {"ok": False, "reason": "voice-action-invalid"})
                elif parsed_path == OWNER_ROUTINES_PATH:
                    state_root = _owner_state_root(self.server)
                    action = payload.get("action", "list")
                    if action == "list":
                        self._write_json(200, routines_load(state_root))
                    elif action == "upsert":
                        self._write_json(200, routines_upsert(state_root, payload.get("routine")))
                    elif action == "delete":
                        self._write_json(200, routines_delete(state_root, payload.get("id")))
                    elif action == "run-due":
                        self._write_json(200, routines_run_due(state_root, speak_fn=voice_speak, backup_fn=_routines_backup))
                    elif action == "history":
                        self._write_json(200, routines_history(state_root, limit=payload.get("limit"), routine_id=payload.get("id")))
                    else:
                        self._write_json(400, {"ok": False, "reason": "routines-action-invalid"})
                else:
                    state_root = _owner_state_root(self.server)
                    action = payload.get("action", "export")
                    if action == "list":
                        self._write_json(200, {"ok": True, "backups": list_owner_backups(state_root / "ordax" / "backups")})
                    elif action == "export":
                        destination = state_root / "ordax" / "backups" / suggested_backup_name()
                        destination.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
                        try:
                            os.chmod(destination.parent, 0o700)
                        except OSError:
                            pass
                        result = export_owner_state(state_root, destination, overwrite=False)
                        if result.get("ok"):
                            result["prunedBackups"] = prune_owner_backups(destination.parent, keep=5)
                        self._write_json(200, result)
                    elif action in {"inspect", "restore"}:
                        archive = payload.get("archive")
                        if not isinstance(archive, str) or not _within_roots(Path(archive), tuple(getattr(self.server, "owner_state_roots", OWNER_STATE_ROOTS))):
                            self._write_json(403, {"ok": False, "reason": "backup-archive-outside-state"}); return
                        # Keep the rollback dir: restoring the wrong/old
                        # backup must be undoable; restore prunes older
                        # rollback dirs itself.
                        result = (
                            inspect_owner_state_backup(archive)
                            if action == "inspect"
                            else restore_owner_state(archive, state_root, keep_rollback=True)
                        )
                        self._write_json(200 if result.get("ok") else 422, result)
                    else:
                        self._write_json(400, {"ok": False, "reason": "backup-action-invalid"})
            except (OwnerLocalAccountError, OwnerNotificationError) as exc:
                self._write_json(
                    exc.status, {"ok": False, "reason": exc.reason})
            except OwnerMediaError as exc:
                self._write_json(exc.status, {"state": "error", "reason": exc.reason})
            except OwnerNotesError as exc:
                self._write_json(exc.status, {"ok": False, "reason": exc.reason})
            except OwnerLocalAppError as exc:
                self._write_json(exc.status, {"state": "error", "reason": exc.reason, "verified": False})
            except OwnerCalendarContactsError as exc:
                self._write_json(exc.status, {"state": "error", "reason": exc.reason})
            except OwnerAppsError as exc:
                self._write_json(exc.status, {"ok": False, "reason": exc.reason})
            except SystemClipboardError as exc:
                self._write_json(503, {"available": False, "reason": exc.reason})
            except (ValueError, OSError) as exc:
                self._write_json(400, {"ok": False, "reason": str(exc)[:200]})
            return
        if parsed_path == STORE_LIFECYCLE_PATH:
            if urlsplit(self.path).query:
                self._empty(400)
                return
            payload = self._read_json_body(MAX_STORE_LIFECYCLE_BODY)
            if payload is None:
                self._empty(400)
                return
            try:
                plan = validate_lifecycle_plan(payload)
            except NativeAppLifecycleError:
                self._empty(400)
                return
            request_value = plan["request"]
            try:
                with self.server.store_lifecycle_lock:
                    if request_value["operation"] in {"install", "update"}:
                        if not self.server.store_artifact_base_origin:
                            self._empty(503)
                            return
                        acquire_lifecycle_plan_artifacts(
                            plan,
                            base_origin=self.server.store_artifact_base_origin,
                            artifact_root=self.server.store_artifact_root,
                            watermark_path=self.server.store_catalog_watermark_path,
                        )
                    execute_offline_lifecycle_plan(
                        plan,
                        artifact_root=self.server.store_artifact_root,
                        channel_bin=self.server.component_channel_bin,
                        trust_path=self.server.component_trust_path,
                        slot_root=self.server.component_slot_root,
                        watermark_path=self.server.store_catalog_watermark_path,
                    )
            except (AppArtifactAcquisitionError, NativeAppLifecycleError) as exc:
                print(
                    f"ordax-native-host: Store lifecycle failed closed: {exc}",
                    file=sys.stderr,
                    flush=True,
                )
                self._empty(503)
                return
            self._write_json(
                200,
                {
                    "schema": "ordax.app-lifecycle-request-result/1",
                    "requestId": request_value["requestId"],
                    "appId": request_value["appId"],
                    "operation": request_value["operation"],
                    "source": request_value["source"],
                    "state": "accepted",
                    "reason": None,
                    "authority": "none",
                },
            )
            return

        if parsed_path in {ACCOUNT_LOGIN_PATH, ACCOUNT_REGISTER_PATH, ACCOUNT_LOGOUT_PATH, ACCOUNT_CLOSE_PATH, ACCOUNT_SYNC_MUTATE_PATH, NETWORK_MESSAGE_SEND_PATH}:
            if getattr(self.server, "local_session_locked", False):
                self._empty(423)
                return
            if self.server.account_gateway is None:
                self._empty(503)
                return
            try:
                if parsed_path in {ACCOUNT_LOGIN_PATH, ACCOUNT_REGISTER_PATH}:
                    payload = self._read_account_credentials()
                    expected_keys = (
                        {"email", "password"}
                        if parsed_path == ACCOUNT_LOGIN_PATH
                        else {"email", "password", "legalAcceptance"}
                    )
                    if payload is None or set(payload) != expected_keys:
                        self._empty(400)
                        return
                    email = payload.get("email")
                    password = payload.get("password")
                    if not isinstance(email, str) or not isinstance(password, str):
                        self._empty(400)
                        return
                    if parsed_path == ACCOUNT_REGISTER_PATH and payload.get("legalAcceptance") is not True:
                        self._empty(400)
                        return
                    reply = (
                        self.server.account_gateway.login(email, password)
                        if parsed_path == ACCOUNT_LOGIN_PATH
                        else self.server.account_gateway.register(email, password, legal_accepted=True)
                    )
                    if reply.status not in {200, 202, 303}:
                        self._empty(reply.status)
                        return
                    session_reply = self.server.account_gateway.session()
                    session_payload = verified_account_session_reply(
                        session_reply,
                        allow_anonymous=(parsed_path == ACCOUNT_REGISTER_PATH),
                    )
                    if not session_payload["authenticated"]:
                        # Registration is an explicit email-confirmation state,
                        # never a signed-in identity.
                        session_payload["confirmationRequired"] = True
                        self._write_json(202, session_payload)
                    else:
                        self._write_json(200, session_payload)
                    return
                if parsed_path == ACCOUNT_LOGOUT_PATH:
                    reply = self.server.account_gateway.logout()
                    if reply.status not in {200, 204, 303}:
                        self._empty(reply.status)
                        return
                    self._empty(204)
                    return
                if parsed_path == ACCOUNT_CLOSE_PATH:
                    payload = self._read_account_credentials()
                    if payload is None or set(payload) != {"password", "confirmation"}:
                        self._empty(400)
                        return
                    password = payload.get("password")
                    confirmation = payload.get("confirmation")
                    if not isinstance(password, str) or confirmation != "close-account":
                        self._empty(400)
                        return
                    reply = self.server.account_gateway.close_account(password, confirmation)
                    if not reply.body:
                        self._empty(reply.status)
                        return
                    response_payload = json.loads(reply.body.decode("utf-8"))
                    if not isinstance(response_payload, dict):
                        raise ValueError("invalid account close payload")
                    self._write_json(reply.status, response_payload)
                    return
                if parsed_path == NETWORK_MESSAGE_SEND_PATH:
                    body = self._read_json_body(MAX_NETWORK_MESSAGE_BODY)
                    if body is None or set(body) != {
                        "space_id",
                        "conversation_id",
                        "idempotency_key",
                        "body",
                    }:
                        self._empty(400)
                        return
                    raw = json.dumps(
                        body,
                        separators=(",", ":"),
                        ensure_ascii=False,
                    ).encode("utf-8")
                    reply = self.server.account_gateway.send_network_message(raw)
                    if not reply.body:
                        self._empty(reply.status)
                        return
                    response_payload = json.loads(reply.body.decode("utf-8"))
                    if not isinstance(response_payload, dict):
                        raise ValueError("invalid Network gateway payload")
                    self._write_json(reply.status, response_payload)
                    return
                body = self._read_json_body(MAX_ACCOUNT_SYNC_BODY)
                if body is None:
                    self._empty(400)
                    return
                raw = json.dumps(body, separators=(",", ":")).encode("utf-8")
                reply = self.server.account_gateway.mutate_sync(raw)
                if not reply.body:
                    self._empty(reply.status)
                    return
                response_payload = json.loads(reply.body.decode("utf-8"))
                if not isinstance(response_payload, dict):
                    raise ValueError("invalid sync payload")
                self._write_json(reply.status, response_payload)
                return
            except (NativeAccountGatewayError, UnicodeError, json.JSONDecodeError, ValueError):
                self._empty(503)
                return

        if parsed_path == PROFILE_ACTIVATION_COMMAND_PATH:
            if not self.server.profile_activation_available:
                self._empty(404)
                return
            supplied_token = self.headers.get(PROFILE_ACTIVATION_TOKEN_HEADER, "")
            if not hmac.compare_digest(
                supplied_token,
                self.server.profile_activation_token,
            ):
                self._empty(403)
                return
            payload = self._read_json_body(MAX_PROFILE_ACTIVATION_COMMAND_BODY)
            if payload is None:
                self._empty(400)
                return
            try:
                with self.server.profile_activation_lock:
                    response = execute_profile_activation_command(
                        payload,
                        distribution_profile=self.server.distribution_profile,
                        human_consent_authority=self.server.profile_human_consent_authority,
                        human_consent_resolver=self.server.resolve_profile_human_consent,
                    )
            except PermissionError as exc:
                print(
                    f"ordax-native-host: Profile activation denied safely: {exc}",
                    file=sys.stderr,
                    flush=True,
                )
                self._empty(403)
                return
            except ProfileConsentUnavailableError as exc:
                print(
                    f"ordax-native-host: Profile consent presenter unavailable: {exc}",
                    file=sys.stderr,
                    flush=True,
                )
                self._empty(503)
                return
            except RuntimeError as exc:
                print(
                    f"ordax-native-host: Profile activation revision conflict: {exc}",
                    file=sys.stderr,
                    flush=True,
                )
                self._empty(409)
                return
            except (OSError, UnicodeError, json.JSONDecodeError, ValueError) as exc:
                print(
                    f"ordax-native-host: Profile activation command rejected: {exc}",
                    file=sys.stderr,
                    flush=True,
                )
                self._empty(400)
                return
            self._write_json(200, response)
            return

        if parsed_path == LOCAL_SESSION_PATH:
            payload = self._read_json_body(MAX_LOCAL_SESSION_BODY)
            if payload is None:
                self._empty(400)
                return
            action = payload.get("action")
            allowed_keys = {"action"} if action == "lock" else {"action", "secret"}
            if set(payload) != allowed_keys:
                self._empty(400)
                return
            secret = payload.get("secret")
            if action != "lock" and not valid_local_session_secret(secret):
                self._empty(400)
                return
            try:
                with self.server.local_session_lock:
                    credential_unreadable = False
                    try:
                        credential = read_local_session_credential()
                    except ValueError:
                        # A corrupt credential must not trap the owner:
                        # unlock may still succeed via the recovery code,
                        # and once unlocked the owner may replace or remove
                        # the corrupt credential. While locked, configure
                        # and remove stay refused below.
                        credential = None
                        credential_unreadable = True
                    now = time.monotonic()
                    if action == "configure-credential":
                        if credential is not None or getattr(self.server, "local_session_locked", False):
                            self._empty(409)
                            return
                        # credential None here means absent or corrupt;
                        # an unlocked session may (re)configure either way.
                        write_local_session_credential(secret)
                        if self.server.account_gateway is not None:
                            self.server.account_gateway.unlock_local_session(secret)
                        self.server.local_session_locked = False
                        self.server.local_session_failures = 0
                        self.server.local_session_retry_after = 0.0
                    elif action == "remove-credential":
                        if credential is None and not credential_unreadable:
                            self._empty(409)
                            return
                        if getattr(self.server, "local_session_locked", False):
                            self._empty(423)
                            return
                        if credential is not None:
                            # Wrong-PIN removal guesses share the unlock
                            # backoff instead of an unlimited oracle.
                            if now < self.server.local_session_retry_after:
                                self._empty(429)
                                return
                            if not verify_local_session_secret(secret):
                                self.server.local_session_failures = min(
                                    8, self.server.local_session_failures + 1
                                )
                                delay = min(
                                    30.0,
                                    float((1 << min(5, self.server.local_session_failures)) - 1),
                                )
                                self.server.local_session_retry_after = now + delay
                                self._empty(401)
                                return
                        # A corrupt credential in an unlocked (recovery-
                        # proved) session is removed without a PIN: there
                        # is no PIN left to verify against.
                        if self.server.account_gateway is not None:
                            self.server.account_gateway.clear_local_session_vault()
                        remove_local_session_credential()
                        self.server.local_session_locked = False
                        self.server.local_session_failures = 0
                        self.server.local_session_retry_after = 0.0
                    elif action == "lock":
                        if credential is None and not credential_unreadable:
                            self._empty(409)
                            return
                        self.server.local_session_locked = True
                        self.server.local_session_generation = getattr(
                            self.server, "local_session_generation", 0) + 1
                        if self.server.account_gateway is not None:
                            self.server.account_gateway.lock_local_session()
                        # A secret copied before locking must not stay
                        # served by the Wayland selection owner while the
                        # session is locked. Best-effort: a missing
                        # clipboard provider never blocks locking.
                        try:
                            clipboard = getattr(
                                self.server, "system_clipboard", None
                            ) or WaylandSystemClipboard()
                            self.server.system_clipboard = clipboard
                            clipboard.clear()
                        except Exception:
                            pass
                    elif action == "unlock":
                        if now < self.server.local_session_retry_after:
                            self._empty(429)
                            return
                        key_files = getattr(
                            self.server, "owner_mcp_key_files", OWNER_MCP_KEY_FILES
                        )
                        pin_ok = (
                            credential is not None
                            and verify_local_session_secret(secret)
                        )
                        recovery_ok = not pin_ok and verify_owner_recovery_code(
                            secret, key_files
                        )
                        if not pin_ok and not recovery_ok:
                            if (
                                credential is None
                                and not credential_unreadable
                                and read_owner_mcp_key(key_files) is None
                            ):
                                # No credential and no seeded owner key:
                                # unchanged pre-recovery behavior.
                                self._empty(409)
                                return
                            self.server.local_session_failures = min(
                                8, self.server.local_session_failures + 1
                            )
                            delay = min(
                                30.0,
                                float((1 << min(5, self.server.local_session_failures)) - 1),
                            )
                            # Anchored at the failure, not the request
                            # start: the scrypt verify can itself take
                            # longer than the first backoff delay.
                            self.server.local_session_retry_after = (
                                time.monotonic() + delay
                            )
                            self._empty(401)
                            return
                        # The account vault only opens with the real PIN;
                        # a recovery unlock frees the session, not the vault.
                        if pin_ok and self.server.account_gateway is not None:
                            self.server.account_gateway.unlock_local_session(secret)
                        self.server.local_session_locked = False
                        self.server.local_session_failures = 0
                        self.server.local_session_retry_after = 0.0
                    else:
                        self._empty(400)
                        return
                    snapshot = local_session_snapshot(self.server)
            except (OSError, ValueError, AccountVaultError) as exc:
                print(
                    "ordax-native-host: local session action failed safely",
                    file=sys.stderr,
                    flush=True,
                )
                self._empty(503)
                return
            self._write_json(200, snapshot)
            return

        if parsed_path == FILE_IMPORT_PATH:
            try:
                logical_path, name = requested_file_import_target(self.path)
                raw_length = self.headers.get("Content-Length")
                if raw_length is None:
                    raise ValueError("file import requires Content-Length")
                length = int(raw_length)
                if length < 0:
                    raise ValueError("invalid file import Content-Length")
                if length > MAX_FILE_IMPORT_BYTES:
                    raise FileSpaceImportTooLargeError("import exceeds size limit")
                content_type = (
                    self.headers.get("Content-Type", "")
                    .split(";", 1)[0]
                    .strip()
                    .lower()
                )
                if content_type != "application/octet-stream":
                    raise ValueError("file import requires application/octet-stream")
                listing = import_user_file(
                    self.server.user_root,
                    logical_path,
                    name,
                    self.rfile,
                    length,
                )
            except FileSpaceImportTooLargeError:
                self._empty(413)
                return
            except FileSpaceImportIncompleteError:
                self._empty(400)
                return
            except ValueError:
                self._empty(400)
                return
            except FileExistsError:
                self._empty(409)
                return
            except (FileNotFoundError, NotADirectoryError):
                self._empty(404)
                return
            except PermissionError:
                self._empty(403)
                return
            except OSError as exc:
                print(f"ordax-native-host: file import failed safely: {exc}", file=sys.stderr, flush=True)
                self._empty(507 if exc.errno == errno.ENOSPC else 503)
                return
            self._write_json(201, listing)
            return

        if self.path == SURFACE_HEARTBEAT_PATH:
            payload = self._read_json_body(MAX_SURFACE_HEARTBEAT_BODY)
            if payload is None or not valid_surface_heartbeat_payload(payload):
                self._empty(400)
                return
            try:
                record_surface_heartbeat(payload["sourceSha"])
            except (OSError, ValueError) as exc:
                print(f"ordax-native-host: could not record Surface heartbeat: {exc}", file=sys.stderr, flush=True)
                self._empty(500)
                return
            self._empty(204)
            return

        if self.path == HEALTH_PATH:
            supplied_token = self.headers.get(HEALTH_TOKEN_HEADER, "")
            if not hmac.compare_digest(supplied_token, self.server.health_token):
                self._empty(403)
                return
            payload = self._read_json_body()
            source_sha = payload.get("sourceSha") if payload else None
            if not valid_commit_sha(source_sha):
                self._empty(400)
                return
            update_state = read_update_state()
            if update_state is None or update_state.get("sourceSha") != source_sha:
                self._empty(409)
                return
            try:
                record_surface_health(source_sha)
            except OSError as exc:
                print(f"ordax-native-host: could not record Surface health: {exc}", file=sys.stderr, flush=True)
                self._empty(500)
                return
            record_desktop_ready_timing()
            self._empty(204)
            return

        if self.path == CLIENT_DIAGNOSTIC_PATH:
            supplied_token = self.headers.get(DIAGNOSTIC_TOKEN_HEADER, "")
            if not hmac.compare_digest(supplied_token, self.server.diagnostic_token):
                self._empty(403)
                return
            payload = self._read_json_body(MAX_CLIENT_DIAGNOSTIC_BODY)
            if payload is None or not valid_client_diagnostic_payload(payload):
                self._empty(400)
                return
            try:
                record_client_diagnostic(payload)
            except (OSError, ValueError) as exc:
                print(f"ordax-native-host: could not record client diagnostic: {exc}", file=sys.stderr, flush=True)
                self._empty(500)
                return
            self._empty(204)
            return

        if parsed_path == DISPLAY_OUTPUTS_PATH:
            if urlsplit(self.path).query:
                self._empty(400)
                return
            supplied_token = self.headers.get(DISPLAY_OUTPUTS_TOKEN_HEADER, "")
            if not hmac.compare_digest(supplied_token, self.server.display_outputs_token):
                self._empty(403)
                return
            payload = self._read_json_body(MAX_DISPLAY_OUTPUT_ACTION_BODY)
            if payload is None or not isinstance(payload.get("action"), str):
                self._empty(400)
                return
            action = payload["action"]
            try:
                if action == "preview" and set(payload) == {"action", "outputId", "modeId"}:
                    if not isinstance(payload["outputId"], str) or not isinstance(payload["modeId"], str):
                        self._empty(400)
                        return
                    snapshot = self.server.display_outputs_provider.preview(payload["outputId"], payload["modeId"])
                elif action == "preview-scale" and set(payload) == {"action", "outputId", "scale"}:
                    if not isinstance(payload["outputId"], str) or isinstance(payload["scale"], bool) or not isinstance(payload["scale"], (int, float)):
                        self._empty(400)
                        return
                    preview_scale = getattr(self.server.display_outputs_provider, "preview_scale", None)
                    if preview_scale is None:
                        raise DisplayOutputError("display scale capability is unavailable")
                    snapshot = preview_scale(payload["outputId"], payload["scale"])
                elif action == "confirm" and set(payload) == {"action", "previewId"}:
                    if not isinstance(payload["previewId"], str):
                        self._empty(400)
                        return
                    snapshot = self.server.display_outputs_provider.confirm(payload["previewId"])
                elif action == "layout" and set(payload) == {"action", "mode"}:
                    if payload["mode"] not in {"extend", "mirror"}:
                        self._empty(400)
                        return
                    snapshot = self.server.display_outputs_provider.layout(payload["mode"])
                elif action == "revert" and set(payload) == {"action", "previewId"}:
                    if not isinstance(payload["previewId"], str):
                        self._empty(400)
                        return
                    snapshot = self.server.display_outputs_provider.revert(payload["previewId"])
                else:
                    self._empty(400)
                    return
            except DisplayOutputError as exc:
                message = str(exc)
                status = 503 if "unavailable" in message else 409
                print(f"ordax-native-host: display output action unavailable: {message}", file=sys.stderr, flush=True)
                self._empty(status)
                return
            except Exception as exc:
                print(f"ordax-native-host: display output action failed safely: {exc}", file=sys.stderr, flush=True)
                self._empty(503)
                return
            self._write_json(200, snapshot)
            return

        if parsed_path == AUDIO_OUTPUTS_PATH:
            if urlsplit(self.path).query:
                self._empty(400)
                return
            supplied_token = self.headers.get(AUDIO_OUTPUTS_TOKEN_HEADER, "")
            if not hmac.compare_digest(supplied_token, self.server.audio_outputs_token):
                self._empty(403)
                return
            payload = self._read_json_body(MAX_AUDIO_OUTPUT_ACTION_BODY)
            if payload is None or not isinstance(payload.get("action"), str):
                self._empty(400)
                return
            action = payload["action"]
            try:
                if action == "set-default-output" and set(payload) == {"action", "outputId"}:
                    if not isinstance(payload["outputId"], str):
                        self._empty(400)
                        return
                    snapshot = self.server.audio_outputs_provider.set_default_output(payload["outputId"])
                elif action == "set-volume" and set(payload) == {"action", "outputId", "volumePercent"}:
                    if (
                        not isinstance(payload["outputId"], str)
                        or isinstance(payload["volumePercent"], bool)
                        or not isinstance(payload["volumePercent"], int)
                        or not 0 <= payload["volumePercent"] <= 100
                    ):
                        self._empty(400)
                        return
                    snapshot = self.server.audio_outputs_provider.set_volume(
                        payload["outputId"], payload["volumePercent"],
                    )
                elif action == "set-muted" and set(payload) == {"action", "outputId", "muted"}:
                    if not isinstance(payload["outputId"], str) or not isinstance(payload["muted"], bool):
                        self._empty(400)
                        return
                    snapshot = self.server.audio_outputs_provider.set_muted(
                        payload["outputId"], payload["muted"],
                    )
                elif action == "set-default-input" and set(payload) == {"action", "inputId"}:
                    if not isinstance(payload["inputId"], str):
                        self._empty(400)
                        return
                    snapshot = self.server.audio_outputs_provider.set_default_input(payload["inputId"])
                elif action == "set-input-volume" and set(payload) == {"action", "inputId", "volumePercent"}:
                    if (
                        not isinstance(payload["inputId"], str)
                        or isinstance(payload["volumePercent"], bool)
                        or not isinstance(payload["volumePercent"], int)
                        or not 0 <= payload["volumePercent"] <= 100
                    ):
                        self._empty(400)
                        return
                    snapshot = self.server.audio_outputs_provider.set_input_volume(
                        payload["inputId"], payload["volumePercent"],
                    )
                elif action == "set-input-muted" and set(payload) == {"action", "inputId", "muted"}:
                    if not isinstance(payload["inputId"], str) or not isinstance(payload["muted"], bool):
                        self._empty(400)
                        return
                    snapshot = self.server.audio_outputs_provider.set_input_muted(
                        payload["inputId"], payload["muted"],
                    )
                else:
                    self._empty(400)
                    return
            except AudioOutputError as exc:
                message = str(exc)
                status = 503 if "unavailable" in message or "server" in message else 409
                print(f"ordax-native-host: audio output action unavailable: {message}", file=sys.stderr, flush=True)
                self._empty(status)
                return
            except Exception as exc:
                print(f"ordax-native-host: audio output action failed safely: {exc}", file=sys.stderr, flush=True)
                self._empty(503)
                return
            self._write_json(200, snapshot)
            return

        if self.path == NETWORK_MANAGEMENT_PATH:
            supplied_token = self.headers.get(NETWORK_TOKEN_HEADER, "")
            if not hmac.compare_digest(supplied_token, self.server.network_token):
                self._empty(403)
                return
            payload = self._read_json_body(MAX_NETWORK_ACTION_BODY)
            if payload is None:
                # A missing/malformed HTTP envelope must be distinguishable
                # from WPA or DHCP failure before the broker is ever called.
                self._write_json(400, {"reason": "network-request-invalid"})
                return
            action = payload.get("action")
            if action not in {"scan", "connect", "disconnect", "forget", "reconnect"}:
                self._write_json(400, {"reason": "network-request-invalid"})
                return
            expected = {"action", "ssid", "password"} if action == "connect" else {"action"}
            if set(payload) != expected:
                self._write_json(400, {"reason": "network-request-invalid"})
                return
            if action == "connect" and (
                not valid_wifi_ssid(payload.get("ssid"))
                or not valid_wifi_password(payload.get("password"))
            ):
                # A credential-boundary failure is not evidence of failed WPA.
                # Never echo submitted SSID, password or derived PSK.
                self._write_json(400, {"reason": "invalid-credentials"})
                return
            if action in {"connect", "reconnect"}:
                # Answer "connecting" immediately; the 42s broker work
                # runs in a thread and completion is observed through
                # lock-free status. Only one mutating action at a time.
                with self.server.network_action_state_lock:
                    already = self.server.network_action_state.get("state") == "connecting"
                    generation = int(
                        self.server.network_action_state.get("generation") or 0)
                    if not already:
                        generation += 1
                        self.server.network_action_state = {
                            "state": "connecting", "action": action,
                            "reason": None, "since": time.monotonic(),
                            "generation": generation,
                        }
                if not already:
                    server = self.server
                    ssid_value = payload.get("ssid")
                    password_value = payload.get("password")

                    def _finish_connect() -> None:
                        reason = None
                        try:
                            with server.network_lock:
                                queue_network_broker_request(
                                    server.network_paths,
                                    action,
                                    ssid=ssid_value,
                                    password=password_value,
                                    timeout_seconds=42.0,
                                )
                        except WifiKeyDerivationUnavailable:
                            # Subclass of RuntimeError: name it before the
                            # generic broker-failure branch below, or the
                            # status poll can only report connect-failed.
                            reason = "wifi-key-derivation-unavailable"
                        except RuntimeError as exc:
                            detail = getattr(exc, "network_detail", "") or "connect-failed"
                            reason = detail.partition("+")[0]
                        except TimeoutError:
                            reason = "network-broker-timeout"
                        except FileNotFoundError:
                            reason = "network-broker-unavailable"
                        except Exception as exc:  # never leak credentials
                            print(f"ordax-native-host: async network action failed: {type(exc).__name__}", file=sys.stderr, flush=True)
                            reason = "network-native-failure"
                        with server.network_action_state_lock:
                            # A late timeout/finish of an older attempt
                            # must not clear a newer pending connect.
                            if int(server.network_action_state.get(
                                    "generation") or 0) == generation:
                                server.network_action_state = {
                                    "state": "failed" if reason else "idle",
                                    "action": action,
                                    "reason": reason,
                                    "since": time.monotonic(),
                                    "generation": generation,
                                }

                    threading.Thread(
                        target=_finish_connect, name="ordax-network-connect", daemon=True,
                    ).start()
                try:
                    snapshot = read_network_management_snapshot(self.server.network_paths)
                except (OSError, ValueError, KeyError, TypeError):
                    snapshot = {
                        "wifiInterface": None, "currentSsid": None,
                        "savedSsid": None, "networks": [],
                        "unavailableReason": "no-wlan-interface",
                    }
                snapshot["linkState"] = {
                    "state": "connecting",
                    "authFailures": (snapshot.get("linkState") or {}).get(
                        "authFailures", 0),
                    "wpaState": (snapshot.get("linkState") or {}).get("wpaState"),
                    "rfkillBlocked": bool(
                        (snapshot.get("linkState") or {}).get("rfkillBlocked")),
                }
                self._write_json(200, snapshot)
                return
            try:
                with self.server.network_lock:
                    snapshot = queue_network_broker_request(
                        self.server.network_paths,
                        action,
                        ssid=payload.get("ssid"),
                        password=payload.get("password"),
                        # Native scan must outlive the broker: 6s waking an
                        # adapter plus a 15s iw timeout for each of two radios,
                        # including signal/IPC receipt overhead. Otherwise a valid
                        # scan becomes a spurious 503 before the broker replies.
                        timeout_seconds=45.0 if action == "scan" else 12.0,
                    )
            except WifiKeyDerivationUnavailable:
                self._write_json(503, {"reason": "wifi-key-derivation-unavailable"})
                return
            except ValueError:
                # The HTTP and credential contracts were already validated;
                # a later ValueError is an invalid Native/broker response.
                self._write_json(503, {"reason": "network-native-response-invalid"})
                return
            except RuntimeError as exc:
                # Only bounded, non-secret reasons cross the Native boundary.
                # SSIDs, passwords, PSKs and WPA logs never enter the response.
                detail = getattr(exc, "network_detail", "")
                known = {"authentication-failed", "dhcp-failed", "supplicant-start-failed",
                         "network-owner-unavailable", "connect-failed", "reconnect-failed",
                         "dhcp-runtime-unavailable", "scan-failed",
                         "saved-network-unavailable",
                         "wifi-tools-unavailable", "no-wifi-interface",
                         "credential-save-failed", "disconnect-state-failed",
                         "credential-delete-failed", "reconnect-state-failed"}
                base, plus, suffix = detail.partition("+")
                suffixes = {"previous-restored", "previous-restore-failed",
                            "previous-none", "previous-paused",
                            "previous-preserved"}
                if base in known and (not plus or suffix in suffixes):
                    status = 409 if base in {"authentication-failed", "dhcp-failed",
                                              "connect-failed", "reconnect-failed",
                                              "saved-network-unavailable"} else 503
                    body = {"reason": base}
                    if plus:
                        body["previousConnection"] = suffix
                    self._write_json(status, body)
                else:
                    self._empty(503)
                return
            except FileNotFoundError:
                self._write_json(503, {"reason": "network-broker-unavailable"})
                return
            except TimeoutError:
                self._write_json(503, {"reason": "network-broker-timeout"})
                return
            except (PermissionError, OSError) as exc:
                print(f"ordax-native-host: network management IPC failure: {type(exc).__name__}", file=sys.stderr, flush=True)
                self._write_json(503, {"reason": "network-broker-io-failed"})
                return
            except Exception as exc:
                # Never let a missing native crypto/host primitive abort the
                # HTTP connection: WebKit would report "host unreachable",
                # masking an internal Wi-Fi failure as a broken Surface.
                # The exception type is non-secret; never log credentials,
                # derived keys or the raw exception body.
                print(f"ordax-native-host: network action failed safely: {type(exc).__name__}", file=sys.stderr, flush=True)
                self._write_json(503, {"reason": "network-native-failure"})
                return
            self._write_json(200, snapshot)
            return

        if parsed_path == KEYBOARD_LAYOUT_APPLY_PATH:
            payload = self._read_json_body(MAX_KEYBOARD_LAYOUT_BODY)
            if (
                payload is None
                or set(payload) != {"layoutId"}
                or payload.get("layoutId") not in KEYBOARD_LAYOUT_ID_SET
            ):
                self._empty(400)
                return
            try:
                with self.server.keyboard_layout_lock:
                    write_keyboard_layout_id(payload["layoutId"])
                    pending = keyboard_layout_snapshot()
                    if pending["restartRequired"]:
                        queue_keyboard_session_restart(payload["layoutId"])
            except (OSError, ValueError) as exc:
                print(
                    f"ordax-native-host: keyboard session restart unavailable: {exc}",
                    file=sys.stderr,
                    flush=True,
                )
                self._empty(503)
                return
            self._write_json(202 if pending["restartRequired"] else 200, pending)
            return

        if parsed_path == KEYBOARD_LAYOUT_PATH:
            payload = self._read_json_body(MAX_KEYBOARD_LAYOUT_BODY)
            if (
                payload is None
                or set(payload) != {"layoutId"}
                or payload.get("layoutId") not in KEYBOARD_LAYOUT_ID_SET
            ):
                self._empty(400)
                return
            try:
                with self.server.keyboard_layout_lock:
                    write_keyboard_layout_id(payload["layoutId"])
            except (OSError, ValueError) as exc:
                print(
                    f"ordax-native-host: could not persist keyboard layout: {exc}",
                    file=sys.stderr,
                    flush=True,
                )
                self._empty(500)
                return
            self._write_json(200, keyboard_layout_snapshot())
            return

        if parsed_path == DEVICE_PROFILE_PATH:
            payload = self._read_json_body(MAX_DEVICE_PROFILE_BODY)
            if payload is None or set(payload) != {"displayName"}:
                self._empty(400)
                return
            try:
                current = read_device_profile()
                updated = {
                    "schema": current["schema"],
                    "devicePublicId": current["devicePublicId"],
                    "displayName": normalize_device_display_name(payload["displayName"]),
                }
                write_device_profile(updated)
            except (OSError, UnicodeError, json.JSONDecodeError, ValueError, TypeError) as exc:
                print(f"ordax-native-host: could not persist device profile: {exc}", file=sys.stderr, flush=True)
                self._empty(500)
                return
            # Product registration is optional and must never roll back a
            # successful local rename or create a second Surface route.
            reconcile = getattr(self.server.account_gateway, "reconcile_device_profile", None)
            if callable(reconcile):
                try:
                    reconcile(updated)
                except (OSError, RuntimeError, UnicodeError, ValueError, TypeError, AttributeError):
                    pass
            self._write_json(200, updated)
            return

        if parsed_path == FIRST_RUN_CURSOR_PATH:
            payload = self._read_json_body(128)
            if payload is None or not valid_first_run_cursor(payload):
                self._empty(400)
                return
            try:
                write_first_run_cursor(payload)
            except (OSError, ValueError) as exc:
                print(f"ordax-native-host: could not persist first-run cursor: {exc}", file=sys.stderr, flush=True)
                self._empty(503)
                return
            self._empty(204)
            return

        if parsed_path == FIRST_RUN_PATH:
            payload = self._read_json_body(MAX_FIRST_RUN_BODY)
            if payload is None or not valid_first_run_state(payload):
                self._empty(400)
                return
            try:
                write_first_run_state(payload)
            except (OSError, ValueError) as exc:
                print(f"ordax-native-host: could not persist first-run state: {exc}", file=sys.stderr, flush=True)
                self._empty(500)
                return
            self._empty(204)
            return

        if self.path == SPACE_SELECTION_PATH:
            payload = self._read_json_body(MAX_SPACE_SELECTION_BODY)
            if payload is None:
                self._empty(400)
                return
            try:
                normalized = validate_native_space_selection(payload)
                write_space_selection(normalized)
            except ValueError:
                self._empty(400)
                return
            except OSError as exc:
                print(f"ordax-native-host: could not persist Space selection: {exc}", file=sys.stderr, flush=True)
                self._empty(500)
                return
            self._write_json(200, normalized)
            return
        if self.path == PREFERENCES_PATH:
            payload = self._read_json_body(MAX_PREFERENCE_BODY)
            if payload is None or not valid_preference_record(payload):
                self._empty(400)
                return
            try:
                write_preferences(payload)
            except (OSError, ValueError) as exc:
                print(f"ordax-native-host: could not persist preferences: {exc}", file=sys.stderr, flush=True)
                self._empty(500)
                return
            self._empty(204)
            return

        if self.path == MEMORY_PATH:
            body = self._read_json_body(MAX_MEMORY_REQUEST_BODY_BYTES)
            if body is None:
                self._empty(400)
                return
            try:
                result = write_memory_endpoint(
                    json.dumps(body, separators=(",", ":")).encode("utf-8")
                )
            except MemoryEndpointRequestError as exc:
                self._empty(exc.status_code)
                return
            except OSError as exc:
                print(
                    f"ordax-native-host: could not persist Intelligence memory: {exc}",
                    file=sys.stderr,
                    flush=True,
                )
                self._empty(507 if exc.errno == errno.ENOSPC else 500)
                return
            except (UnicodeError, ValueError):
                self._empty(400)
                return
            self._write_json(200, result)
            return

        if self.path == PROJECT_STATE_PATH:
            body = self._read_json_body(MAX_PROJECT_REQUEST_BODY_BYTES)
            if body is None:
                self._empty(400)
                return
            try:
                result = mutate_project_endpoint(
                    json.dumps(body, separators=(",", ":")).encode("utf-8")
                )
            except ProjectEndpointRequestError as exc:
                self._empty(exc.status_code)
                return
            except OSError as exc:
                print(
                    f"ordax-native-host: could not persist Project state: {exc}",
                    file=sys.stderr,
                    flush=True,
                )
                self._empty(507 if exc.errno == errno.ENOSPC else 500)
                return
            except (UnicodeError, ValueError):
                self._empty(400)
                return
            self._write_json(200, result)
            return

        if self.path == COMPONENT_STATE_PATH:
            body = self._read_json_body(MAX_COMPONENT_STATE_BODY)
            if body is None or set(body) != {"payload"}:
                self._empty(400)
                return
            payload = body["payload"]
            if not valid_component_state_payload(payload):
                self._empty(400)
                return
            try:
                write_component_state_payload(payload)
            except OSError as exc:
                print(
                    f"ordax-native-host: could not persist component state: {exc}",
                    file=sys.stderr,
                    flush=True,
                )
                self._empty(507 if exc.errno == errno.ENOSPC else 500)
                return
            except ValueError:
                self._empty(400)
                return
            self._empty(204)
            return

        if self.path == SYNC_STATE_PATH:
            body = self._read_json_body(MAX_SYNC_STATE_BODY)
            payload = body.get("payload") if body is not None else object()
            if not valid_sync_state_payload(payload):
                self._empty(400)
                return
            try:
                write_sync_state_payload(payload)
            except (OSError, ValueError) as exc:
                print(f"ordax-native-host: could not persist sync state: {exc}", file=sys.stderr, flush=True)
                self._empty(500)
                return
            self._empty(204)
            return

        if self.path == SYNC_CHECKPOINT_PATH:
            body = self._read_json_body(MAX_SYNC_CHECKPOINT_BODY)
            checkpoint = body.get("checkpoint") if body is not None else object()
            if not valid_sync_checkpoint(checkpoint):
                self._empty(400)
                return
            try:
                write_sync_checkpoint(checkpoint)
            except (OSError, ValueError) as exc:
                print(f"ordax-native-host: could not persist sync checkpoint: {exc}", file=sys.stderr, flush=True)
                self._empty(500)
                return
            self._empty(204)
            return

        if self.path == DIAGNOSTIC_JOURNAL_PATH:
            body = self._read_json_body(MAX_DIAGNOSTIC_JOURNAL_BODY)
            if body is None or set(body) != {"payload"}:
                self._empty(400)
                return
            payload = body["payload"]
            if not valid_diagnostic_journal_payload(payload):
                self._empty(400)
                return
            try:
                write_diagnostic_journal_payload(payload)
            except OSError as exc:
                print(
                    f"ordax-native-host: could not persist diagnostic journal: {exc}",
                    file=sys.stderr,
                    flush=True,
                )
                self._empty(507 if exc.errno == errno.ENOSPC else 500)
                return
            except ValueError:
                self._empty(400)
                return
            self._empty(204)
            return

        if self.path == FILES_PATH:
            payload = self._read_json_body(MAX_FILE_ACTION_BODY)
            if payload is None:
                self._empty(400)
                return
            action = payload.get("action")
            try:
                if action == "create-directory":
                    listing = create_user_directory(
                        self.server.user_root,
                        payload.get("path"),
                        payload.get("name"),
                    )
                    status = 201
                elif action == "rename-entry":
                    listing = rename_user_entry(
                        self.server.user_root,
                        payload.get("path"),
                        payload.get("name"),
                        payload.get("newName"),
                    )
                    status = 200
                elif action == "copy-file":
                    listing = copy_user_file(
                        self.server.user_root,
                        payload.get("sourcePath"),
                        payload.get("name"),
                        payload.get("destinationPath"),
                        payload.get("newName"),
                    )
                    status = 201
                elif action == "move-entry":
                    listing = move_user_entry(
                        self.server.user_root,
                        payload.get("sourcePath"),
                        payload.get("name"),
                        payload.get("destinationPath"),
                    )
                    status = 200
                elif action == "trash-entry":
                    if set(payload) != {"action", "path", "name"}:
                        self._empty(400)
                        return
                    with self.server.file_trash_lock:
                        listing = trash_user_entry(
                            self.server.user_root,
                            payload.get("path"),
                            payload.get("name"),
                        )
                    status = 200
                elif action == "restore-trash-entry":
                    if set(payload) != {"action", "id"}:
                        self._empty(400)
                        return
                    with self.server.file_trash_lock:
                        listing = restore_user_trash_entry(
                            self.server.user_root,
                            payload.get("id"),
                        )
                    status = 200
                else:
                    self._empty(400)
                    return
            except FileSpaceCopyTooLargeError:
                self._empty(413)
                return
            except FileSpaceCopyChangedError:
                self._empty(412)
                return
            except (FileSpaceCrossDeviceMoveError, FileSpaceTrashCrossDeviceError):
                self._empty(422)
                return
            except ValueError:
                self._empty(400)
                return
            except FileExistsError:
                self._empty(409)
                return
            except (FileNotFoundError, NotADirectoryError):
                self._empty(404)
                return
            except PermissionError:
                self._empty(403)
                return
            except OSError as exc:
                print(f"ordax-native-host: file-space mutation failed safely: {exc}", file=sys.stderr, flush=True)
                self._empty(507 if exc.errno == errno.ENOSPC else 503)
                return
            self._write_json(status, listing)
            return

        if self.path != POWER_PATH:
            self._empty(404)
            return

        supplied_token = self.headers.get(TOKEN_HEADER, "")
        if not hmac.compare_digest(supplied_token, self.server.power_token):
            self._empty(403)
            return

        payload = self._read_json_body()
        if payload is None:
            self._empty(400)
            return
        action = payload.get("action")
        if action == "suspend":
            # Suspend is executed by the host itself via /sys/power/state,
            # not queued to the restart/shutdown FIFO broker. Unsupported
            # hardware gets a named error, never a hang.
            if suspend_token() is None:
                self._write_json(409, {
                    "accepted": False, "action": "suspend",
                    "reason": "suspend-unsupported",
                })
                return
            try:
                lock_local_session_for_power(self.server)
            except (OSError, ValueError, AccountVaultError):
                print(
                    "ordax-native-host: could not lock session before suspend",
                    file=sys.stderr, flush=True,
                )
                self._empty(503)
                return
            if not start_suspend_thread(self.server.network_paths):
                self._write_json(409, {
                    "accepted": False, "action": "suspend",
                    "reason": "power-transition-in-progress",
                })
                return
            self._write_json(202, {"accepted": True, "action": "suspend"})
            return
        if action == "hibernate":
            # Host-direct like suspend, but only when owner_power proves
            # swap+resume+disk mode; otherwise a named refusal, and
            # nothing is written to /sys/power/*.
            power_paths = _owner_power_paths(self.server)
            hibernate = power_capabilities(**power_paths)["hibernate"]
            if not hibernate.get("available"):
                self._write_json(409, {
                    "accepted": False, "action": "hibernate",
                    "reason": hibernate.get("reason") or "hibernate-unsupported",
                    "missing": hibernate.get("missing") or [],
                })
                return
            try:
                lock_local_session_for_power(self.server)
            except (OSError, ValueError, AccountVaultError):
                print(
                    "ordax-native-host: could not lock session before hibernate",
                    file=sys.stderr, flush=True,
                )
                self._empty(503)
                return
            if not start_hibernate_thread(self.server.network_paths, power_paths, self.server.external_disks):
                self._write_json(409, {
                    "accepted": False, "action": "hibernate",
                    "reason": "power-transition-in-progress",
                })
                return
            self._write_json(202, {"accepted": True, "action": "hibernate"})
            return
        if action not in self.server.supported_actions:
            self._empty(409)
            return

        try:
            queue_power_action(self.server.power_request_path, action)
        except (OSError, ValueError) as exc:
            print(
                f"ordax-native-host: could not queue host power action {action}: {exc}",
                file=sys.stderr,
                flush=True,
            )
            self._empty(503)
            return
        self._write_json(202, {"accepted": True, "action": action})

    def log_message(self, fmt: str, *args) -> None:
        # Never log the query string: it can carry user terms or tokens.
        # Keep an explicit marker so a redacted query is distinguishable
        # from a request that never had one.
        parsed = urlsplit(self.path)
        suffix = "?[query redacted]" if parsed.query else ""
        print(
            f"ordax-native-host: {self.address_string()} - "
            f"{self.command} {parsed.path}{suffix}",
            file=sys.stderr, flush=True)


def verify_first_run_receipt(path: str) -> int:
    """Strict First Run verdict for callers without a Python of their own.

    The Supervisor's update gate must not re-implement the receipt
    rule in shell, so it runs this mode inside the Surface runtime
    and trusts only the exit code: 0 exactly when the receipt at
    ``path`` parses and ``valid_first_run_state`` accepts it with
    ``completed is True`` -- the same verdict ``read_first_run_state``
    honours. Anything else (missing, non-regular, oversized,
    unparseable, schema-invalid, not completed) is 1, fail-closed.
    """
    try:
        receipt_stat = os.lstat(path)
    except OSError:
        return 1
    if not stat.S_ISREG(receipt_stat.st_mode):
        return 1
    if receipt_stat.st_size > 64 * 1024:
        return 1
    try:
        with open(path, "r", encoding="utf-8") as handle:
            payload = json.load(handle)
    except (OSError, ValueError):
        return 1
    if not valid_first_run_state(payload):
        return 1
    return 0 if payload.get("completed") is True else 1


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--bind", default="127.0.0.1")
    parser.add_argument("--port", default=8765, type=int)
    parser.add_argument("--directory", default="/srv/ordax-system")
    parser.add_argument("--user-root", default="/var/lib/ordax-user")
    parser.add_argument("--power-request", default=DEFAULT_POWER_REQUEST_PATH)
    parser.add_argument("--network-session-dir", default=DEFAULT_NETWORK_SESSION_DIR)
    parser.add_argument("--product-mode", required=True, choices=("usb", "native-disk"))
    parser.add_argument(
        "--distribution-profile",
        default="owner-development",
        choices=("owner-development", "stable-mvp"),
    )
    parser.add_argument("--telemetry-config", default="")
    parser.add_argument("--component-channel-bin", default=DEFAULT_COMPONENT_CHANNEL_BIN)
    parser.add_argument("--component-trust", default=DEFAULT_COMPONENT_TRUST_PATH)
    parser.add_argument("--component-slot-root", default=DEFAULT_COMPONENT_SLOT_ROOT)
    parser.add_argument("--store-catalog-envelope", default=DEFAULT_STORE_CATALOG_ENVELOPE_PATH)
    parser.add_argument("--store-catalog-watermark", default=DEFAULT_STORE_CATALOG_WATERMARK_PATH)
    parser.add_argument("--store-catalog-base-origin", default="")
    parser.add_argument("--store-artifact-root", default=DEFAULT_STORE_ARTIFACT_ROOT)
    parser.add_argument("--store-artifact-base-origin", default="")
    parser.add_argument("--account-gateway-origin", default="")
    return parser.parse_args()


def main() -> int:
    if sys.argv[1:2] == ["--verify-first-run-receipt"]:
        if len(sys.argv) != 3:
            print(
                "ordax-native-host: --verify-first-run-receipt needs exactly one receipt path",
                file=sys.stderr, flush=True,
            )
            return 2
        return verify_first_run_receipt(sys.argv[2])
    args = parse_args()
    try:
        expected_surface_authority((args.bind, args.port))
    except ValueError as exc:
        print(f"ordax-native-host: refusing unsafe bind: {exc}", file=sys.stderr, flush=True)
        return 2
    try:
        standard_directories = ensure_standard_user_directories(args.user_root)
    except OSError as exc:
        standard_directories = ()
        print(
            f"ordax-native-host: could not provision standard user directories: {exc}",
            file=sys.stderr,
            flush=True,
        )
    if len(standard_directories) != len(STANDARD_USER_DIRECTORIES):
        missing = sorted(set(STANDARD_USER_DIRECTORIES) - set(standard_directories))
        print(
            "ordax-native-host: standard user directories unavailable: %s" % ",".join(missing),
            file=sys.stderr,
            flush=True,
        )
    handler = partial(NativeHostHandler, directory=args.directory)
    server = NativeHostServer(
        (args.bind, args.port),
        handler,
        user_root=args.user_root,
        power_request_path=args.power_request,
        network_session_dir=args.network_session_dir,
        product_mode=args.product_mode,
        distribution_profile=args.distribution_profile,
        component_channel_bin=args.component_channel_bin,
        component_trust_path=args.component_trust,
        component_slot_root=args.component_slot_root,
        store_catalog_envelope_path=args.store_catalog_envelope,
        store_catalog_watermark_path=args.store_catalog_watermark,
        store_catalog_base_origin=args.store_catalog_base_origin,
        store_artifact_root=args.store_artifact_root,
        store_artifact_base_origin=args.store_artifact_base_origin,
        account_gateway_origin=args.account_gateway_origin,
    )
    start_owner_routines_thread(server)
    start_owner_ssh_server(server)
    telemetry_started = start_telemetry_heartbeat(args.telemetry_config)
    print(
        "ordax-native-host: serving %s on %s:%d; user root=%s; power actions=%s; recovery-generation=%d; telemetry=%s"
        % (
            args.directory,
            args.bind,
            args.port,
            args.user_root,
            ",".join(server.supported_actions) or "none",
            SURFACE_HOST_RECOVERY_GENERATION,
            "enabled" if telemetry_started else "disabled",
        ),
        file=sys.stderr,
        flush=True,
    )
    try:
        server.serve_forever(poll_interval=0.25)
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
