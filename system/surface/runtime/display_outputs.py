"""Optional Wayland output control, isolated from the OrdaX product and distro.

This provider talks to the compositor through the standard wlroots output
management client. It does not install packages or assume a distribution. A
future host can replace this provider while keeping the Surface contract.
"""

from __future__ import annotations

import json
import os
import re
import secrets
import shutil
import subprocess
import threading
import time
from typing import Any, Callable


DISPLAY_OUTPUTS_SCHEMA = "ordax.display-outputs/1"
DISPLAY_STATE_SCHEMA = "ordax.display-outputs-state/1"
MAX_SAVED_OUTPUTS = 16
MAX_STATE_BYTES = 64 * 1024
RESTORE_RETRY_SECONDS = 30.0
MAX_OUTPUTS = 16
MAX_MODES = 96
MAX_OUTPUT_JSON_BYTES = 512 * 1024
PREVIEW_SECONDS = 15
# Owner-selectable output scales (fractional DPI). Bounded steps keep the
# logical desktop usable; arbitrary floats from a client are refused.
DISPLAY_SCALE_OPTIONS = (0.75, 1.0, 1.25, 1.5, 1.75, 2.0)
OUTPUT_ID = re.compile(r"^[A-Za-z0-9_.:-]{1,64}$")
MODE_ID = re.compile(r"^(\d{1,5})x(\d{1,5})@(\d{1,4}(?:\.\d{1,3})?)$")


class DisplayOutputError(ValueError):
    """A display operation could not be safely completed."""


def _refresh_hz(value: Any) -> float:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return 0.0
    result = float(value)
    # wlr-output-management reports refresh in mHz.
    if result > 1000:
        result /= 1000
    return round(result, 3)


def _mode_id(width: int, height: int, refresh_hz: float) -> str:
    refresh = f"{refresh_hz:.3f}".rstrip("0").rstrip(".")
    return f"{width}x{height}@{refresh}"


def _mode_spec(mode_id: str) -> str:
    match = MODE_ID.fullmatch(mode_id)
    if not match:
        raise DisplayOutputError("display mode identity is invalid")
    width, height, refresh = match.groups()
    return f"{width}x{height}@{refresh}Hz"


class WaylandDisplayOutputProvider:
    """Optional, distro-neutral adapter for a compositor exposing output management."""

    def __init__(
        self,
        *,
        binary: str | None = None,
        runner: Callable[..., Any] = subprocess.run,
        environ: dict[str, str] | None = None,
        state_path: str | None = None,
        restore_on_start: bool = False,
    ):
        self.environ = dict(os.environ if environ is None else environ)
        self.binary = binary or shutil.which("wlr-randr", path=self.environ.get("PATH"))
        self.runner = runner
        self._lock = threading.RLock()
        self._pending: dict[str, Any] | None = None
        self._timer: threading.Timer | None = None
        # Confirmed settings must survive reboot and hotplug: the compositor
        # only holds them for the session, so the provider persists them in
        # the owner state root and reapplies any drift it observes.
        if state_path is None:
            state_path = self.environ.get("ORDAX_DISPLAY_STATE_PATH") or None
        if state_path is None and self.environ.get("ORDAX_STATE_DIR"):
            state_path = os.path.join(self.environ["ORDAX_STATE_DIR"], "display-outputs.json")
        self.state_path = state_path
        self._restore_failed_at = 0.0
        self._restore_failed_signature: tuple[str, ...] = ()
        self._state_warned = False
        if restore_on_start and self.state_path:
            thread = threading.Thread(target=self._restore_at_startup, daemon=True)
            thread.start()

    def _restore_at_startup(self) -> None:
        # Cage/Wayland may still be coming up when the host starts; retry
        # briefly instead of leaving the confirmed layout for the first
        # settings read. Bounded: the read path keeps restoring afterwards.
        for _ in range(30):
            try:
                if self.restore():
                    return
            except Exception as exc:  # never take the host down for a monitor
                print(f"ordax-native-host: display restore failed: {exc}", flush=True)
                return
            time.sleep(1.0)

    def _unavailable(self, reason: str) -> dict[str, Any]:
        return {
            "schema": DISPLAY_OUTPUTS_SCHEMA,
            "available": False,
            "reason": reason,
            "outputs": [],
            "preview": None,
        }

    def _run(self, args: list[str]) -> Any:
        if not self.binary:
            raise FileNotFoundError("no Wayland output-management provider is installed")
        env = {
            key: value for key, value in self.environ.items()
            if key in {"PATH", "XDG_RUNTIME_DIR", "WAYLAND_DISPLAY", "DBUS_SESSION_BUS_ADDRESS"}
        }
        env["LC_ALL"] = "C"
        result = self.runner(
            [self.binary, *args],
            check=False,
            capture_output=True,
            text=True,
            timeout=3.0,
            env=env,
        )
        if result.returncode != 0:
            # One named error type for every compositor rejection, so
            # callers never see a raw CalledProcessError leak through.
            detail = (result.stderr or result.stdout or "").strip()[:200]
            raise DisplayOutputError(f"compositor rejected the display request: {detail}")
        return result

    def _read_outputs(self) -> list[dict[str, Any]]:
        if not self.environ.get("WAYLAND_DISPLAY"):
            raise ConnectionError("Wayland session is unavailable")
        result = self._run(["--json"])
        encoded = result.stdout.encode("utf-8")
        if len(encoded) > MAX_OUTPUT_JSON_BYTES:
            raise DisplayOutputError("display output report exceeds the size limit")
        raw = json.loads(result.stdout)
        if not isinstance(raw, list) or len(raw) > MAX_OUTPUTS:
            raise DisplayOutputError("display output report is malformed")

        outputs: list[dict[str, Any]] = []
        seen_outputs: set[str] = set()
        for entry in raw:
            if not isinstance(entry, dict):
                raise DisplayOutputError("display output entry is malformed")
            output_id = entry.get("name")
            if not isinstance(output_id, str) or not OUTPUT_ID.fullmatch(output_id):
                raise DisplayOutputError("display output name is invalid")
            if output_id in seen_outputs:
                raise DisplayOutputError("display output names are duplicated")
            seen_outputs.add(output_id)
            name = entry.get("description") or output_id
            if not isinstance(name, str):
                name = output_id
            name = name[:160]
            enabled = entry.get("enabled") is True
            raw_modes = entry.get("modes")
            if not isinstance(raw_modes, list):
                raise DisplayOutputError("display output modes are malformed")
            if len(raw_modes) > MAX_MODES:
                # TVs/projectors advertise >96 EDID modes; truncating
                # (current/preferred first) beats declaring the whole
                # multi-monitor capability unavailable.
                raw_modes = sorted(
                    raw_modes,
                    key=lambda m: not (isinstance(m, dict)
                                       and (m.get("current") is True
                                            or m.get("preferred") is True)),
                )[:MAX_MODES]
            current_mode = entry.get("current_mode")
            modes: list[dict[str, Any]] = []
            seen_modes: set[str] = set()
            for raw_mode in raw_modes:
                if not isinstance(raw_mode, dict):
                    raise DisplayOutputError("display output mode is malformed")
                width, height = raw_mode.get("width"), raw_mode.get("height")
                refresh = _refresh_hz(raw_mode.get("refresh"))
                if (isinstance(width, bool) or not isinstance(width, int) or not 320 <= width <= 16384
                        or isinstance(height, bool) or not isinstance(height, int) or not 200 <= height <= 16384):
                    continue
                if not 1 <= refresh <= 1000:
                    continue
                mode_id = _mode_id(width, height, refresh)
                if mode_id in seen_modes:
                    continue
                seen_modes.add(mode_id)
                is_current = raw_mode.get("current") is True
                if isinstance(current_mode, dict):
                    is_current = is_current or (
                        width == current_mode.get("width")
                        and height == current_mode.get("height")
                        and refresh == _refresh_hz(current_mode.get("refresh"))
                    )
                modes.append({
                    "id": mode_id,
                    "width": width,
                    "height": height,
                    "refreshHz": refresh,
                    "preferred": raw_mode.get("preferred") is True,
                    "current": is_current,
                })
            if enabled and not any(mode["current"] for mode in modes):
                raise DisplayOutputError("enabled output has no identifiable current mode")
            current = next((mode["id"] for mode in modes if mode["current"]), None)
            position = entry.get("position") if isinstance(entry.get("position"), dict) else {}
            transform = entry.get("transform")
            if transform not in {"normal", "90", "180", "270",
                                 "flipped", "flipped-90", "flipped-180", "flipped-270"}:
                transform = "normal"
            scale = entry.get("scale")
            outputs.append({
                "id": output_id,
                "name": name,
                "enabled": enabled,
                "currentModeId": current,
                "modes": modes,
                "position": {
                    "x": position.get("x") if isinstance(position.get("x"), int)
                    and not isinstance(position.get("x"), bool) else 0,
                    "y": position.get("y") if isinstance(position.get("y"), int)
                    and not isinstance(position.get("y"), bool) else 0,
                },
                "transform": transform,
                "scale": float(scale) if isinstance(scale, (int, float)) and not isinstance(scale, bool) and 0.25 <= float(scale) <= 4 else 1.0,
            })
        return outputs

    def _snapshot_locked(self) -> dict[str, Any]:
        try:
            outputs = self._read_outputs()
        except FileNotFoundError:
            return self._unavailable("provider-missing")
        except ConnectionError:
            return self._unavailable("host-unavailable")
        except (OSError, subprocess.SubprocessError, json.JSONDecodeError, DisplayOutputError):
            return self._unavailable("compositor-unsupported")
        if not any(output["enabled"] for output in outputs):
            return self._unavailable("host-unavailable")
        preview = None
        if self._pending:
            preview = {
                "id": self._pending["id"],
                "outputId": self._pending["outputId"],
                "modeId": self._pending["modeId"],
                "expiresAt": self._pending["expiresAt"],
            }
            if self._pending.get("kind") == "scale":
                preview["scale"] = self._pending["scale"]
                preview["previousScale"] = self._pending["previousScale"]
        return {
            "schema": DISPLAY_OUTPUTS_SCHEMA,
            "available": True,
            "reason": None,
            "outputs": outputs,
            "preview": preview,
        }

    # -- persistence -----------------------------------------------------
    # The compositor forgets mode/layout/power on reboot and hotplug.
    # Confirmed settings are the owner's SSOT: saved atomically in the
    # state root, merged so an unplugged monitor keeps its entry, and
    # reapplied whenever a read observes drift (boot, replug, reset).
    # An unconfirmed preview is never saved and never fought by restore.

    def _load_state_locked(self) -> dict[str, Any]:
        empty: dict[str, Any] = {"layout": None, "outputs": {}}
        if not self.state_path:
            return empty
        try:
            with open(self.state_path, "rb") as handle:
                raw = handle.read(MAX_STATE_BYTES + 1)
        except FileNotFoundError:
            return empty
        except OSError as exc:
            self._warn_state_once(f"unreadable ({exc})")
            return empty
        try:
            if len(raw) > MAX_STATE_BYTES:
                raise ValueError("state file too large")
            state = json.loads(raw.decode("utf-8"))
            if not isinstance(state, dict) or state.get("schema") != DISPLAY_STATE_SCHEMA:
                raise ValueError("state schema mismatch")
            layout = state.get("layout")
            if layout not in (None, "extend", "mirror"):
                raise ValueError("state layout invalid")
            entries = state.get("outputs")
            if not isinstance(entries, dict) or len(entries) > MAX_SAVED_OUTPUTS:
                raise ValueError("state outputs invalid")
            clean: dict[str, Any] = {}
            for output_id, entry in entries.items():
                if not isinstance(output_id, str) or not OUTPUT_ID.fullmatch(output_id):
                    continue
                if not isinstance(entry, dict):
                    continue
                name = entry.get("name")
                mode_id = entry.get("modeId")
                scale = entry.get("scale")
                position = entry.get("position")
                clean[output_id] = {
                    "name": name[:160] if isinstance(name, str) and name else output_id,
                    "enabled": entry.get("enabled") is not False,
                    "modeId": mode_id if isinstance(mode_id, str) and MODE_ID.fullmatch(mode_id) else None,
                    "scale": float(scale) if isinstance(scale, (int, float))
                    and not isinstance(scale, bool) and 0.25 <= float(scale) <= 4 else 1.0,
                    "position": {
                        "x": position.get("x") if isinstance(position, dict)
                        and isinstance(position.get("x"), int) else 0,
                        "y": position.get("y") if isinstance(position, dict)
                        and isinstance(position.get("y"), int) else 0,
                    },
                    "updatedAt": entry.get("updatedAt") if isinstance(entry.get("updatedAt"), int) else 0,
                }
            return {"layout": layout, "outputs": clean}
        except (ValueError, UnicodeDecodeError) as exc:
            # A corrupt file must not brick the display: fall back to the
            # compositor defaults and let the next confirm rewrite it.
            self._warn_state_once(f"ignored ({exc})")
            return empty

    def _warn_state_once(self, detail: str) -> None:
        if not self._state_warned:
            self._state_warned = True
            print(f"ordax-native-host: display state {detail}", flush=True)

    def _write_state_locked(self, state: dict[str, Any]) -> None:
        if not self.state_path:
            return
        payload = json.dumps(
            {"schema": DISPLAY_STATE_SCHEMA, **state},
            ensure_ascii=False, sort_keys=True,
        ).encode("utf-8")
        directory = os.path.dirname(os.path.abspath(self.state_path))
        tmp_path = f"{self.state_path}.tmp-{os.getpid()}"
        try:
            os.makedirs(directory, mode=0o700, exist_ok=True)
            fd = os.open(tmp_path, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
            try:
                os.write(fd, payload)
                os.fsync(fd)
            finally:
                os.close(fd)
            os.replace(tmp_path, self.state_path)
            dir_fd = os.open(directory, os.O_RDONLY)
            try:
                os.fsync(dir_fd)
            finally:
                os.close(dir_fd)
        except OSError as exc:
            try:
                os.unlink(tmp_path)
            except OSError:
                pass
            raise DisplayOutputError("display settings could not be persisted") from exc

    def _persist_outputs_locked(
        self, outputs: list[dict[str, Any]], layout_mode: str | None = None,
        *, update_modes: bool = True,
    ) -> None:
        if not self.state_path:
            return
        state = self._load_state_locked()
        entries = dict(state["outputs"])
        for output in outputs:
            previous = entries.get(output["id"], {})
            if previous.get("name") not in (None, output["name"]):
                previous = {}
            entries[output["id"]] = {
                "name": output["name"],
                "enabled": bool(output["enabled"]),
                # Layout/power persists must not rewrite the confirmed
                # per-output mode: mirror forces a common mode as a
                # compositor constraint, which is not the owner
                # confirming a new mode for that output.
                "modeId": (output.get("currentModeId") or previous.get("modeId"))
                if update_modes or not previous.get("modeId")
                else previous.get("modeId"),
                "scale": output.get("scale", 1.0) if output["enabled"]
                else previous.get("scale", output.get("scale", 1.0)),
                "position": dict(output["position"]) if output["enabled"]
                else dict(previous.get("position") or output["position"]),
                "updatedAt": int(time.time()),
            }
        if len(entries) > MAX_SAVED_OUTPUTS:
            keep = sorted(entries, key=lambda key: entries[key]["updatedAt"],
                          reverse=True)[:MAX_SAVED_OUTPUTS]
            entries = {key: entries[key] for key in keep}
        self._write_state_locked({
            "layout": layout_mode if layout_mode is not None else state["layout"],
            "outputs": entries,
        })

    def _persist_confirmed_mode_locked(self, output_id: str, mode_id: str | None) -> None:
        snapshot = self._snapshot_locked()
        if snapshot["available"]:
            self._persist_outputs_locked(snapshot["outputs"])
            return
        if not self.state_path or not mode_id:
            return
        state = self._load_state_locked()
        entries = dict(state["outputs"])
        previous = dict(entries.get(output_id) or {
            "name": output_id, "enabled": True, "scale": 1.0,
            "position": {"x": 0, "y": 0},
        })
        previous["modeId"] = mode_id
        previous["enabled"] = True
        previous["updatedAt"] = int(time.time())
        entries[output_id] = previous
        self._write_state_locked({"layout": state["layout"], "outputs": entries})

    def _state_bytes_locked(self) -> bytes | None:
        if not self.state_path:
            return None
        try:
            with open(self.state_path, "rb") as handle:
                return handle.read(MAX_STATE_BYTES + 1)
        except OSError:
            return None

    def _restore_state_bytes_locked(self, raw: bytes | None) -> None:
        if not self.state_path:
            return
        try:
            if raw is None:
                os.unlink(self.state_path)
            else:
                tmp_path = f"{self.state_path}.tmp-{os.getpid()}"
                with open(tmp_path, "wb") as handle:
                    handle.write(raw)
                os.replace(tmp_path, self.state_path)
        except OSError as exc:
            print(f"ordax-native-host: display state rollback failed: {exc}", flush=True)

    def _apply_output_locked(self, output_id: str, *args: str) -> None:
        result = self._run(["--output", output_id, *args])
        if result.returncode != 0:
            raise DisplayOutputError("compositor rejected the saved display setting")

    def _restore_drift_locked(self, snapshot: dict[str, Any]) -> bool:
        """Reapply confirmed settings the compositor has forgotten.

        Returns True when the snapshot is settled (nothing to do or the
        drift was corrected). Identity is connector + reported name, so a
        different monitor on the same port keeps its own defaults; a saved
        mode the monitor no longer advertises is skipped, never forced;
        the last enabled screen is never turned off.
        """
        if not self.state_path or self._pending or not snapshot["available"]:
            return False
        entries = self._load_state_locked()["outputs"]
        outputs = snapshot["outputs"]
        saved = {
            output["id"]: entries[output["id"]]
            for output in outputs
            if output["id"] in entries and entries[output["id"]]["name"] == output["name"]
        }
        if not saved:
            return True
        enabled_after = {
            output["id"] for output in outputs
            if saved.get(output["id"], {}).get("enabled", output["enabled"])
        }
        if not enabled_after:
            keep = next(o["id"] for o in outputs if o["enabled"])
            enabled_after = {keep}
        signature = tuple(sorted(f"{o['id']}={o['name']}" for o in outputs))
        drift = any(
            output["enabled"] != (output["id"] in enabled_after)
            or (output["id"] in enabled_after and saved.get(output["id"], {}).get("modeId")
                and output["currentModeId"] != saved[output["id"]]["modeId"]
                and any(m["id"] == saved[output["id"]]["modeId"] for m in output["modes"]))
            or (output["id"] in enabled_after and output["id"] in saved
                and (output["position"] != saved[output["id"]]["position"]
                     or abs(output["scale"] - saved[output["id"]]["scale"]) > 0.001))
            for output in outputs
        )
        if not drift:
            return True
        if (signature == self._restore_failed_signature
                and time.monotonic() - self._restore_failed_at < RESTORE_RETRY_SECONDS):
            return False
        try:
            for output in outputs:  # enable first: never zero screens
                if output["id"] in enabled_after and not output["enabled"]:
                    self._apply_output_locked(output["id"], "--on")
            for output in outputs:
                entry = saved.get(output["id"])
                if not entry or output["id"] not in enabled_after:
                    continue
                mode_id = entry["modeId"]
                if (mode_id and (output["currentModeId"] != mode_id or not output["enabled"])
                        and any(m["id"] == mode_id for m in output["modes"])):
                    self._set_mode(output["id"], mode_id)
                if abs(output["scale"] - entry["scale"]) > 0.001 or not output["enabled"]:
                    spec = f"{entry['scale']:.3f}".rstrip("0").rstrip(".")
                    self._apply_output_locked(output["id"], "--scale", spec)
                if output["position"] != entry["position"] or not output["enabled"]:
                    pos = entry["position"]
                    self._apply_output_locked(
                        output["id"], "--pos", f"{pos['x']},{pos['y']}")
            for output in outputs:  # disable last, guard already applied
                if output["id"] not in enabled_after and output["enabled"]:
                    self._apply_output_locked(output["id"], "--off")
        except (OSError, subprocess.SubprocessError, DisplayOutputError) as exc:
            self._restore_failed_at = time.monotonic()
            self._restore_failed_signature = signature
            print(f"ordax-native-host: display restore deferred: {exc}", flush=True)
            return False
        self._restore_failed_signature = ()
        return True

    def restore(self) -> bool:
        """Apply saved settings now; True once the compositor is settled."""
        with self._lock:
            self._expire_if_due_locked()
            snapshot = self._snapshot_locked()
            if not snapshot["available"] or self._pending:
                return False
            return self._restore_drift_locked(snapshot)

    def read(self) -> dict[str, Any]:
        with self._lock:
            self._expire_if_due_locked()
            snapshot = self._snapshot_locked()
            if snapshot["available"] and not self._pending:
                if self._restore_drift_locked(snapshot):
                    snapshot = self._snapshot_locked()
            return snapshot

    def _expire_if_due_locked(self) -> bool:
        if not self._pending or self._pending["expiresAt"] > int(time.time() * 1000):
            return False
        self._expire_locked(self._pending["id"])
        return True

    def _set_mode(self, output_id: str, mode_id: str) -> None:
        if not OUTPUT_ID.fullmatch(output_id):
            raise DisplayOutputError("display output identity is invalid")
        spec = _mode_spec(mode_id)
        try:
            # _run raises DisplayOutputError itself on a nonzero exit.
            self._run(["--output", output_id, "--mode", spec])
        except (OSError, subprocess.SubprocessError) as exc:
            raise DisplayOutputError("compositor rejected the display mode") from exc

    def _set_scale(self, output_id: str, scale: float) -> None:
        if not OUTPUT_ID.fullmatch(output_id):
            raise DisplayOutputError("display output identity is invalid")
        if scale not in DISPLAY_SCALE_OPTIONS:
            raise DisplayOutputError("display scale is not supported")
        spec = f"{scale:.2f}".rstrip("0").rstrip(".")
        try:
            # _run raises DisplayOutputError itself on a nonzero exit.
            self._run(["--output", output_id, "--scale", spec])
        except (OSError, subprocess.SubprocessError) as exc:
            raise DisplayOutputError("compositor rejected the display scale") from exc

    def _restore_pending(self, pending: dict[str, Any]) -> None:
        if pending.get("kind") == "scale":
            self._set_scale(pending["outputId"], pending["previousScale"])
        else:
            self._set_mode(pending["outputId"], pending["previousModeId"])

    def preview_scale(self, output_id: str, scale: float) -> dict[str, Any]:
        """Preview a fractional output scale with the same auto-revert
        safety as a mode change: a scale that makes the UI unreadable
        rolls back in PREVIEW_SECONDS unless the owner confirms."""
        if isinstance(scale, bool) or not isinstance(scale, (int, float)) or float(scale) not in DISPLAY_SCALE_OPTIONS:
            raise DisplayOutputError("display scale is not supported")
        scale = float(scale)
        with self._lock:
            self._expire_if_due_locked()
            if self._pending:
                raise DisplayOutputError("a display preview is already active")
            snapshot = self._snapshot_locked()
            if not snapshot["available"]:
                raise DisplayOutputError("display output capability is unavailable")
            output = next((item for item in snapshot["outputs"] if item["id"] == output_id and item["enabled"]), None)
            if not output:
                raise DisplayOutputError("display output is not available")
            previous_scale = output["scale"]
            if previous_scale not in DISPLAY_SCALE_OPTIONS:
                # Restoring an arbitrary compositor scale must stay possible.
                previous_scale = min(DISPLAY_SCALE_OPTIONS, key=lambda option: abs(option - previous_scale))
            if abs(output["scale"] - scale) < 0.001:
                return snapshot
            preview_id = secrets.token_urlsafe(24)
            self._set_scale(output_id, scale)
            applied = self._snapshot_locked()
            applied_output = next((item for item in applied.get("outputs", []) if item["id"] == output_id), None)
            if (not applied["available"] or not applied_output
                    or abs(applied_output["scale"] - scale) >= 0.001
                    or applied_output["currentModeId"] != output["currentModeId"]):
                try:
                    self._set_scale(output_id, previous_scale)
                finally:
                    raise DisplayOutputError("compositor did not confirm the requested display scale")
            self._pending = {
                "id": preview_id,
                "kind": "scale",
                "outputId": output_id,
                "modeId": output["currentModeId"],
                "previousModeId": output["currentModeId"],
                "scale": scale,
                "previousScale": previous_scale,
                "expiresAt": int((time.time() + PREVIEW_SECONDS) * 1000),
            }
            self._timer = threading.Timer(PREVIEW_SECONDS, self._expire, args=(preview_id,))
            self._timer.daemon = True
            self._timer.start()
            return self._snapshot_locked()

    def preview(self, output_id: str, mode_id: str) -> dict[str, Any]:
        with self._lock:
            self._expire_if_due_locked()
            if self._pending:
                raise DisplayOutputError("a display preview is already active")
            snapshot = self._snapshot_locked()
            if not snapshot["available"]:
                raise DisplayOutputError("display output capability is unavailable")
            output = next((item for item in snapshot["outputs"] if item["id"] == output_id and item["enabled"]), None)
            if not output:
                raise DisplayOutputError("display output is not available")
            mode = next((item for item in output["modes"] if item["id"] == mode_id), None)
            if not mode:
                raise DisplayOutputError("display mode is not supported by this output")
            current = next((item for item in output["modes"] if item["current"]), None)
            if not current:
                raise DisplayOutputError("current display mode cannot be restored safely")
            if current["id"] == mode_id:
                return snapshot

            preview_id = secrets.token_urlsafe(24)
            previous_mode_id = current["id"]
            self._set_mode(output_id, mode_id)
            applied = self._snapshot_locked()
            applied_output = next((item for item in applied.get("outputs", []) if item["id"] == output_id), None)
            if not applied["available"] or not applied_output or applied_output["currentModeId"] != mode_id:
                try:
                    self._set_mode(output_id, previous_mode_id)
                finally:
                    raise DisplayOutputError("compositor did not confirm the requested display mode")
            self._pending = {
                "id": preview_id,
                "kind": "mode",
                "outputId": output_id,
                "modeId": mode_id,
                "previousModeId": previous_mode_id,
                "expiresAt": int((time.time() + PREVIEW_SECONDS) * 1000),
            }
            self._timer = threading.Timer(PREVIEW_SECONDS, self._expire, args=(preview_id,))
            self._timer.daemon = True
            self._timer.start()
            return self._snapshot_locked()

    def confirm(self, preview_id: str) -> dict[str, Any]:
        with self._lock:
            expired = self._expire_if_due_locked()
            if expired:
                raise DisplayOutputError("display preview expired and was reverted")
            if not self._pending or not secrets.compare_digest(self._pending["id"], preview_id):
                raise DisplayOutputError("display preview is no longer active")
            # Persist first: if the state write fails the preview stays
            # alive and expiry reverts it, instead of a confirmed mode
            # that silently vanishes on the next reboot.
            self._persist_confirmed_mode_locked(
                self._pending["outputId"], self._pending.get("modeId"))
            if self._timer:
                self._timer.cancel()
            self._timer = None
            self._pending = None
            return self._snapshot_locked()

    def revert(self, preview_id: str) -> dict[str, Any]:
        with self._lock:
            expired = self._expire_if_due_locked()
            if expired:
                raise DisplayOutputError("display preview expired and was reverted")
            if not self._pending or not secrets.compare_digest(self._pending["id"], preview_id):
                raise DisplayOutputError("display preview is no longer active")
            pending = self._pending
            if self._timer:
                self._timer.cancel()
            self._timer = None
            try:
                self._restore_pending(pending)
            finally:
                self._pending = None
            return self._snapshot_locked()

    def _expire(self, preview_id: str) -> None:
        with self._lock:
            self._expire_locked(preview_id)

    def _expire_locked(self, preview_id: str) -> None:
        if not self._pending or not secrets.compare_digest(self._pending["id"], preview_id):
            return
        pending = self._pending
        try:
            self._restore_pending(pending)
        except (OSError, subprocess.SubprocessError, DisplayOutputError) as exc:
            print(f"ordax-native-host: display preview rollback failed: {exc}", flush=True)
        finally:
            self._pending = None
            self._timer = None

    def layout(self, mode: str) -> dict[str, Any]:
        """Multi-monitor layout: extend side by side or mirror at origin.

        Mirror also applies one mode every enabled output supports:
        same position with different resolutions is not a mirror, the
        smaller output is cropped by the compositor. Applies to every
        enabled output in reported order, restoring previous modes and
        positions if the compositor rejects any step, and verifies the
        resulting snapshot instead of trusting exit codes.
        """
        if mode not in {"extend", "mirror"}:
            raise DisplayOutputError("display layout is invalid")
        with self._lock:
            self._expire_if_due_locked()
            if self._pending:
                raise DisplayOutputError("a display preview is already active")
            snapshot = self._snapshot_locked()
            if not snapshot["available"]:
                raise DisplayOutputError("display output capability is unavailable")
            enabled = [o for o in snapshot["outputs"] if o["enabled"]]
            if len(enabled) < 2:
                self._persist_outputs_locked(snapshot["outputs"], mode, update_modes=False)
                return snapshot
            previous = [
                (o["id"], o["position"]["x"], o["position"]["y"], o["currentModeId"])
                for o in enabled
            ]
            mirror_mode = None
            if mode == "mirror":
                common = set(m["id"] for m in enabled[0]["modes"])
                for output in enabled[1:]:
                    common &= set(m["id"] for m in output["modes"])
                if not common:
                    raise DisplayOutputError("enabled displays share no common mode to mirror")
                by_id = {m["id"]: m for m in enabled[0]["modes"]}
                mirror_mode = max(
                    common,
                    key=lambda mid: (by_id[mid]["width"] * by_id[mid]["height"], by_id[mid]["refreshHz"]),
                )
            # Persist the intended layout before touching the compositor:
            # a crash mid-apply then restores the owner's choice at boot,
            # and a rejected apply rolls the state file back with it.
            intended = [dict(o, position=dict(o["position"])) for o in snapshot["outputs"]]
            intended_x = 0
            for output in intended:
                if not output["enabled"]:
                    continue
                current = next(m for m in output["modes"] if m["current"])
                output["position"] = {"x": intended_x if mode == "extend" else 0, "y": 0}
                logical_width = (current["height"]
                                 if output.get("transform") in {"90", "270", "flipped-90", "flipped-270"}
                                 else current["width"])
                intended_x += round(logical_width / output.get("scale", 1.0))
            previous_state = self._state_bytes_locked()
            self._persist_outputs_locked(intended, mode, update_modes=False)
            try:
                x = 0
                for output in enabled:
                    if mirror_mode and output["currentModeId"] != mirror_mode:
                        self._set_mode(output["id"], mirror_mode)
                    current = next(m for m in output["modes"] if m["current"])
                    target_x = x if mode == "extend" else 0
                    self._run(["--output", output["id"], "--pos", f"{target_x},0"])
                    # A rotated (portrait) output occupies its height
                    # along x; using width overlaps the next monitor.
                    logical_width = (current["height"]
                                     if output.get("transform") in {"90", "270", "flipped-90", "flipped-270"}
                                     else current["width"])
                    x += round(logical_width / output.get("scale", 1.0))
                applied = self._snapshot_locked()
                applied_enabled = [o for o in applied.get("outputs", []) if o["enabled"]]
                if not applied["available"] or len(applied_enabled) != len(enabled):
                    raise DisplayOutputError("compositor did not confirm the display layout")
                if mode == "mirror" and any(
                    o["currentModeId"] != mirror_mode or o["position"] != {"x": 0, "y": 0}
                    for o in applied_enabled
                ):
                    raise DisplayOutputError("compositor did not confirm the display layout")
                try:
                    self._persist_outputs_locked(applied["outputs"], mode, update_modes=False)
                except DisplayOutputError as exc:
                    print(f"ordax-native-host: display layout persist deferred: {exc}",
                          flush=True)
                return applied
            except Exception:
                for output_id, px, py, previous_mode in previous:
                    try:
                        if previous_mode:
                            self._set_mode(output_id, previous_mode)
                        self._run(["--output", output_id, "--pos", f"{px},{py}"])
                    except Exception:
                        pass
                self._restore_state_bytes_locked(previous_state)
                raise

    def set_enabled(self, output_id: str, enabled: bool) -> dict[str, Any]:
        with self._lock:
            self._expire_if_due_locked()
            if self._pending:
                raise DisplayOutputError("a display preview is already active")
            snapshot = self._snapshot_locked()
            if not snapshot["available"]:
                raise DisplayOutputError("display output capability is unavailable")
            target = next((o for o in snapshot["outputs"] if o["id"] == output_id), None)
            if not target:
                raise DisplayOutputError("display output is not available")
            if not enabled and sum(1 for o in snapshot["outputs"] if o["enabled"]) <= 1:
                raise DisplayOutputError("the last enabled display cannot be turned off")
            intended = [
                dict(o, enabled=enabled) if o["id"] == output_id else o
                for o in snapshot["outputs"]
            ]
            previous_state = self._state_bytes_locked()
            self._persist_outputs_locked(intended, update_modes=False)
            try:
                self._run(["--output", output_id, "--on" if enabled else "--off"])
            except (OSError, subprocess.SubprocessError) as exc:
                self._restore_state_bytes_locked(previous_state)
                raise DisplayOutputError("compositor rejected the display power change") from exc
            applied = self._snapshot_locked()
            applied_target = next(
                (o for o in applied.get("outputs", []) if o["id"] == output_id), None
            )
            if not applied["available"] or not applied_target or applied_target["enabled"] is not enabled:
                self._restore_state_bytes_locked(previous_state)
                raise DisplayOutputError("compositor did not confirm the display power change")
            try:
                self._persist_outputs_locked(applied["outputs"], update_modes=False)
            except DisplayOutputError as exc:
                print(f"ordax-native-host: display power persist deferred: {exc}",
                      flush=True)
            return applied

    def close(self) -> None:
        """Cancel an unconfirmed mode preview when its host session stops."""
        with self._lock:
            pending = self._pending
            if self._timer:
                self._timer.cancel()
            self._timer = None
            if pending:
                try:
                    self._restore_pending(pending)
                except (OSError, subprocess.SubprocessError, DisplayOutputError) as exc:
                    print(f"ordax-native-host: display preview shutdown rollback failed: {exc}", flush=True)
                finally:
                    self._pending = None
