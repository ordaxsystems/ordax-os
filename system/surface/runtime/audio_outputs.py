"""Session-scoped PipeWire/PulseAudio-compatible output/input controls.

Capture was missing entirely: only sinks were listed/routed, so a
microphone muted at the server, or a default source pointing at a
sink monitor, was unfixable from the Surface even though getUserMedia
then captured silence. Sources ride the same snapshot/channel.
"""

from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
import threading
from typing import Any, Callable


AUDIO_OUTPUTS_SCHEMA = "ordax.audio-outputs/1"
MAX_OUTPUTS = 16
MAX_OUTPUT_JSON_BYTES = 512 * 1024
MAX_ACTIVE_STREAMS = 64
MAX_ACTIVE_STREAMS_BYTES = 64 * 1024
OUTPUT_ID = re.compile(r"^[A-Za-z0-9_.:@-]{1,192}$")
VOLUME_PERCENT = re.compile(r"^(\d{1,3})(?:\.\d+)?%$")
SINK_INDEX = re.compile(r"^\d{1,10}$")
SESSION_RUNTIME_DIR = "/run/ordax-surface/audio"
PHYSICAL_DEVICE_APIS = frozenset({"alsa", "bluez5"})


class AudioOutputError(ValueError):
    """An audio route or output control could not be safely applied."""


class WirePlumberCommands:
    """Answers the few pactl commands used here through pw-dump and wpctl.

    The lean runtime ships PipeWire and WirePlumber without the PulseAudio
    client tools, so without this the volume keys, Settings and the taskbar all
    reported "provider-missing" on a computer with working sound.
    """

    KINDS = {"sink": "Audio/Sink", "source": "Audio/Source"}

    def __init__(self, dump: str, control: str) -> None:
        self.dump = dump
        self.control = control

    def nodes(self, run: Callable[[list[str]], Any]) -> tuple[list[dict], dict[str, str]]:
        report = run([self.dump]).stdout
        if len(report.encode("utf-8")) > 8 * MAX_OUTPUT_JSON_BYTES:
            raise AudioOutputError("audio graph report exceeds the size limit")
        nodes: list[dict] = []
        defaults: dict[str, str] = {}
        for entry in json.loads(report):
            for item in entry.get("metadata") or []:
                value = item.get("value")
                if item.get("key") in ("default.audio.sink", "default.audio.source") and isinstance(value, dict):
                    defaults[item["key"].rsplit(".", 1)[1]] = str(value.get("name", ""))
            info = entry.get("info") or {}
            properties = info.get("props") or {}
            if properties.get("media.class") not in self.KINDS.values():
                continue
            state = next((item for item in (info.get("params") or {}).get("Props") or []
                          if item.get("channelVolumes")), None)
            if state is None:
                continue
            nodes.append({
                "index": entry["id"],
                "name": properties.get("node.name"),
                "description": properties.get("node.description"),
                "properties": properties,
                "mute": state.get("mute") is True,
                # PipeWire stores linear gain; every volume control shows its cube root.
                "volume": {str(channel): {"value_percent": f"{round(gain ** (1 / 3) * 100)}%"}
                           for channel, gain in enumerate(state["channelVolumes"])},
            })
        return nodes, defaults

    def __call__(self, args: list[str], run: Callable[[list[str]], Any]) -> Any:
        def answer(text: str) -> Any:
            return subprocess.CompletedProcess(args, 0, text, "")

        if args[:2] == ["list", "short"] or args[0].startswith("move-"):
            return answer("")  # WirePlumber moves streams along with the default.
        kind = "source" if "source" in args[-1 if args[0] in ("--format=json",) else 0] else "sink"
        nodes, defaults = self.nodes(run)
        nodes = [node for node in nodes if node["properties"]["media.class"] == self.KINDS[kind]]
        if args[0] == "--format=json":
            return answer(json.dumps(nodes))
        if args[0].startswith("get-default-"):
            return answer(defaults.get(kind, "") + "\n")
        node = next((node for node in nodes if node["name"] == args[1]), None)
        if node is None:
            raise AudioOutputError("audio device is not currently available")
        target = str(node["index"])
        if args[0].startswith("set-default-"):
            return run([self.control, "set-default", target])
        if args[0].endswith("-volume"):
            return run([self.control, "set-volume", target, args[2]])
        if args[0].endswith("-mute"):
            return run([self.control, "set-mute", target, args[2]])
        raise AudioOutputError("unsupported audio command")


class PipeWirePulseOutputProvider:
    """The Pulse compatibility API is the one host authority for output routing."""

    def __init__(
        self,
        *,
        binary: str | None = None,
        runner: Callable[..., Any] = subprocess.run,
        environ: dict[str, str] | None = None,
    ):
        self.environ = dict(os.environ if environ is None else environ)
        self.binary = binary or shutil.which("pactl", path=self.environ.get("PATH"))
        self._commands: WirePlumberCommands | None = None
        if self.binary and binary is None:
            # The HTTP server starts outside the audio session's environment.
            self.environ.setdefault("PULSE_SERVER", f"unix:{SESSION_RUNTIME_DIR}/pulse/native")
        if not self.binary:
            tools = [shutil.which(name, path=self.environ.get("PATH")) for name in ("pw-dump", "wpctl")]
            if all(tools):
                self._commands = WirePlumberCommands(*tools)
                self.binary = tools[1]
                # The HTTP server starts outside the audio session's environment.
                self.environ.setdefault("PIPEWIRE_RUNTIME_DIR", SESSION_RUNTIME_DIR)
        self.runner = runner
        self._lock = threading.RLock()
        self._sink_names_by_index: dict[str, str] = {}
        self._source_names_by_index: dict[str, str] = {}
        self._raw_default_id: str | None = None

    def _unavailable(self, reason: str) -> dict[str, Any]:
        return {
            "schema": AUDIO_OUTPUTS_SCHEMA,
            "available": False,
            "reason": reason,
            "defaultOutputId": None,
            "outputs": [],
            "inputs": [],
            "defaultInputId": None,
            "inputReason": reason,
        }

    def _run(self, args: list[str]) -> Any:
        if not self.binary:
            raise FileNotFoundError("pactl is not installed")
        env = {
            key: value for key, value in self.environ.items()
            if key in {"PATH", "XDG_RUNTIME_DIR", "PIPEWIRE_RUNTIME_DIR", "PULSE_SERVER"}
        }
        env["LC_ALL"] = "C"

        def run(command: list[str]) -> Any:
            return self.runner(
                command,
                check=True,
                capture_output=True,
                text=True,
                timeout=3.0,
                env=env,
            )

        if self._commands is not None:
            return self._commands(args, run)
        return run([self.binary, *args])

    @staticmethod
    def _volume_percent(volume: Any) -> int:
        if not isinstance(volume, dict) or not volume:
            raise AudioOutputError("audio sink volume report is malformed")
        values: list[int] = []
        for channel in volume.values():
            if not isinstance(channel, dict):
                raise AudioOutputError("audio sink channel report is malformed")
            match = VOLUME_PERCENT.fullmatch(str(channel.get("value_percent", "")))
            if not match:
                raise AudioOutputError("audio sink volume percentage is malformed")
            value = int(match.group(1))
            if value > 150:
                raise AudioOutputError("audio sink volume percentage exceeds the safe report limit")
            values.append(value)
        # Channels can differ by one rounded percent. The snapshot is one
        # integer because the Settings control changes all channels together.
        return min(values)

    def _read_locked(self) -> dict[str, Any]:
        if not self.binary:
            return self._unavailable("provider-missing")
        try:
            sinks_result = self._run(["--format=json", "list", "sinks"])
            encoded = sinks_result.stdout.encode("utf-8")
            if len(encoded) > MAX_OUTPUT_JSON_BYTES:
                raise AudioOutputError("audio sink report exceeds the size limit")
            raw_sinks = json.loads(sinks_result.stdout)
            if not isinstance(raw_sinks, list) or len(raw_sinks) > MAX_OUTPUTS:
                raise AudioOutputError("audio sink report is malformed")
            if not raw_sinks:
                return self._unavailable("no-output-device")
            result: list[dict[str, Any]] = []
            seen: set[str] = set()
            sink_names_by_index: dict[str, str] = {}
            for sink in raw_sinks:
                if not isinstance(sink, dict):
                    raise AudioOutputError("audio sink entry is malformed")
                sink_id = sink.get("name")
                if not isinstance(sink_id, str) or not OUTPUT_ID.fullmatch(sink_id):
                    raise AudioOutputError("audio sink identity is invalid")
                if sink_id in seen:
                    raise AudioOutputError("audio sink identities are duplicated")
                sink_index = sink.get("index")
                if isinstance(sink_index, bool) or not isinstance(sink_index, int) or not 0 <= sink_index <= 9_999_999_999:
                    raise AudioOutputError("audio sink index is invalid")
                index_key = str(sink_index)
                if index_key in sink_names_by_index:
                    raise AudioOutputError("audio sink indexes are duplicated")
                seen.add(sink_id)
                sink_names_by_index[index_key] = sink_id
                properties = sink.get("properties")
                if not isinstance(properties, dict):
                    continue
                if (
                    properties.get("device.class") != "sound"
                    or properties.get("device.api") not in PHYSICAL_DEVICE_APIS
                ):
                    # PipeWire can expose auto_null and other software sinks
                    # when no hardware is present. Settings controls only show
                    # outputs owned by a physical ALSA or Bluetooth device.
                    continue
                description = sink.get("description")
                if not isinstance(description, str) or not description.strip():
                    description = sink_id
                result.append({
                    "id": sink_id,
                    "name": description[:160],
                    "muted": sink.get("mute") is True,
                    "volumePercent": self._volume_percent(sink.get("volume")),
                })
            self._sink_names_by_index = sink_names_by_index
            if not result:
                return self._unavailable("no-output-device")
            default_result = self._run(["get-default-sink"])
            default_id = default_result.stdout.strip()
            if default_id not in seen:
                # A server can briefly report a stale route while devices are
                # hot-plugging. Do not expose controls until one is coherent.
                return self._unavailable("output-route-changing")
            self._raw_default_id = default_id
            physical_ids = {output["id"] for output in result}
            inputs, default_input_id, input_reason = self._read_inputs_locked()
            return {
                "schema": AUDIO_OUTPUTS_SCHEMA,
                "available": True,
                "reason": None,
                # The default route can be a software sink (auto_null)
                # while physical outputs exist. Exposing it as the
                # default broke the snapshot contract (default must be a
                # listed output) and hid usable controls; null means
                # "no physical output is the current default", and the
                # user can still pick one to fix the route.
                "defaultOutputId": default_id if default_id in physical_ids else None,
                "outputs": result,
                "inputs": inputs,
                "defaultInputId": default_input_id,
                "inputReason": input_reason,
            }
        except FileNotFoundError:
            return self._unavailable("provider-missing")
        except (subprocess.SubprocessError, OSError):
            return self._unavailable("service-unavailable")
        except (json.JSONDecodeError, AudioOutputError, UnicodeError):
            return self._unavailable("host-unsupported")

    def _read_inputs_locked(self) -> tuple[list[dict[str, Any]], str | None, str | None]:
        """Physical capture sources; sink monitors are not microphones."""
        try:
            result = self._run(["--format=json", "list", "sources"])
            if len(result.stdout.encode("utf-8")) > MAX_OUTPUT_JSON_BYTES:
                raise AudioOutputError("audio source report exceeds the size limit")
            raw = json.loads(result.stdout)
            if not isinstance(raw, list) or len(raw) > MAX_OUTPUTS:
                raise AudioOutputError("audio source report is malformed")
            inputs: list[dict[str, Any]] = []
            seen: set[str] = set()
            names_by_index: dict[str, str] = {}
            for source in raw:
                if not isinstance(source, dict):
                    raise AudioOutputError("audio source entry is malformed")
                source_id = source.get("name")
                if not isinstance(source_id, str) or not OUTPUT_ID.fullmatch(source_id):
                    raise AudioOutputError("audio source identity is invalid")
                if source_id in seen:
                    raise AudioOutputError("audio source identities are duplicated")
                index = source.get("index")
                if isinstance(index, bool) or not isinstance(index, int) or not 0 <= index <= 9_999_999_999:
                    raise AudioOutputError("audio source index is invalid")
                if str(index) in names_by_index:
                    raise AudioOutputError("audio source indexes are duplicated")
                seen.add(source_id)
                names_by_index[str(index)] = source_id
                properties = source.get("properties")
                if not isinstance(properties, dict):
                    continue
                if (
                    properties.get("device.class") != "sound"
                    or properties.get("device.api") not in PHYSICAL_DEVICE_APIS
                    or source_id.endswith(".monitor")
                    or properties.get("device.class") == "monitor"
                ):
                    continue
                description = source.get("description")
                if not isinstance(description, str) or not description.strip():
                    description = source_id
                inputs.append({
                    "id": source_id,
                    "name": description[:160],
                    "muted": source.get("mute") is True,
                    "volumePercent": self._volume_percent(source.get("volume")),
                })
            self._source_names_by_index = names_by_index
            if not inputs:
                return [], None, "no-input-device"
            default_id = self._run(["get-default-source"]).stdout.strip()
            # A default pointing at a monitor/software source captures
            # silence or playback, not the microphone: report null so
            # the owner can pick a physical input instead of trusting it.
            physical = {item["id"] for item in inputs}
            return inputs, default_id if default_id in physical else None, None
        except FileNotFoundError:
            return [], None, "provider-missing"
        except (subprocess.SubprocessError, OSError):
            return [], None, "service-unavailable"
        except (json.JSONDecodeError, AudioOutputError, UnicodeError):
            return [], None, "host-unsupported"

    def read(self) -> dict[str, Any]:
        with self._lock:
            return self._read_locked()

    def microphone(self) -> dict[str, Any] | None:
        """The physical input to record from: the default one, or the first."""
        with self._lock:
            inputs, default_id, _reason = self._read_inputs_locked()
        return next((item for item in inputs if item["id"] == default_id), inputs[0] if inputs else None)

    def _require_output_locked(self, output_id: str) -> dict[str, Any]:
        if not isinstance(output_id, str) or not OUTPUT_ID.fullmatch(output_id):
            raise AudioOutputError("audio output identity is invalid")
        snapshot = self._read_locked()
        if not snapshot["available"]:
            raise AudioOutputError("audio output capability is unavailable")
        output = next((item for item in snapshot["outputs"] if item["id"] == output_id), None)
        if output is None:
            raise AudioOutputError("audio output is not currently available")
        return output

    def _active_streams_locked(self) -> list[tuple[str, str]]:
        result = self._run(["list", "short", "sink-inputs"])
        if len(result.stdout.encode("utf-8")) > MAX_ACTIVE_STREAMS_BYTES:
            raise AudioOutputError("active audio stream report exceeds the size limit")
        streams: list[tuple[str, str]] = []
        seen: set[str] = set()
        for line in result.stdout.splitlines():
            if not line.strip():
                continue
            fields = line.split()
            if len(fields) < 2 or not SINK_INDEX.fullmatch(fields[0]) or not SINK_INDEX.fullmatch(fields[1]):
                raise AudioOutputError("active audio stream report is malformed")
            stream_id, sink_index = fields[0], fields[1]
            if stream_id in seen:
                raise AudioOutputError("active audio stream identities are duplicated")
            if sink_index not in self._sink_names_by_index:
                raise AudioOutputError("active audio stream refers to an unknown output")
            seen.add(stream_id)
            streams.append((stream_id, self._sink_names_by_index[sink_index]))
            if len(streams) > MAX_ACTIVE_STREAMS:
                raise AudioOutputError("active audio stream count exceeds the safety limit")
        return streams

    def _restore_output_route_locked(
        self,
        previous_default: str,
        moved_streams: list[tuple[str, str]],
    ) -> None:
        for stream_id, previous_sink in reversed(moved_streams):
            try:
                self._run(["move-sink-input", stream_id, previous_sink])
            except (FileNotFoundError, subprocess.SubprocessError, OSError):
                pass
        try:
            self._run(["set-default-sink", previous_default])
        except (FileNotFoundError, subprocess.SubprocessError, OSError):
            pass

    def set_default_output(self, output_id: str) -> dict[str, Any]:
        with self._lock:
            current = self._read_locked()
            if not isinstance(output_id, str) or not OUTPUT_ID.fullmatch(output_id):
                raise AudioOutputError("audio output identity is invalid")
            if not current["available"]:
                raise AudioOutputError("audio output capability is unavailable")
            if not any(output["id"] == output_id for output in current["outputs"]):
                raise AudioOutputError("audio output is not currently available")
            previous_default = current.get("defaultOutputId") or self._raw_default_id
            if not isinstance(previous_default, str):
                raise AudioOutputError("current audio output route is unavailable")
            streams = self._active_streams_locked()
            moved_streams: list[tuple[str, str]] = []
            try:
                self._run(["set-default-sink", output_id])
                for stream_id, previous_sink in streams:
                    if previous_sink == output_id:
                        continue
                    self._run(["move-sink-input", stream_id, output_id])
                    moved_streams.append((stream_id, previous_sink))
                # Re-read streams that raced with the switch and route them to
                # the same output. A bounded count keeps hot-plug churn safe.
                remaining = [
                    (stream_id, sink_id)
                    for stream_id, sink_id in self._active_streams_locked()
                    if sink_id != output_id
                ]
                if remaining:
                    for stream_id, previous_sink in remaining:
                        self._run(["move-sink-input", stream_id, output_id])
                        moved_streams.append((stream_id, previous_sink))
                if any(sink_id != output_id for _, sink_id in self._active_streams_locked()):
                    raise AudioOutputError("active audio streams did not follow the selected output")
            except (FileNotFoundError, subprocess.SubprocessError, OSError) as exc:
                self._restore_output_route_locked(previous_default, moved_streams)
                raise AudioOutputError("audio output route could not be changed") from exc
            except AudioOutputError:
                self._restore_output_route_locked(previous_default, moved_streams)
                raise
            snapshot = self._read_locked()
            if not snapshot["available"] or snapshot["defaultOutputId"] != output_id:
                self._restore_output_route_locked(previous_default, moved_streams)
                raise AudioOutputError("audio server did not confirm the selected output")
            return snapshot

    def set_volume(self, output_id: str, volume_percent: int) -> dict[str, Any]:
        if isinstance(volume_percent, bool) or not isinstance(volume_percent, int) or not 0 <= volume_percent <= 100:
            raise AudioOutputError("audio output volume must be an integer from 0 to 100")
        with self._lock:
            current = self._require_output_locked(output_id)
            try:
                self._run(["set-sink-volume", output_id, f"{volume_percent}%"])
                if volume_percent > 0 and current["muted"]:
                    # Asking for an audible level is asking for sound:
                    # moving the slider (or pressing a volume key) while
                    # muted used to change a silent number and leave the
                    # owner with no audio and no explanation. Unmute after
                    # the new level lands so a muted 100% sink never blasts
                    # at the old level on the way to a quieter one.
                    self._run(["set-sink-mute", output_id, "0"])
            except (FileNotFoundError, subprocess.SubprocessError, OSError) as exc:
                raise AudioOutputError("audio output volume could not be changed") from exc
            snapshot = self._read_locked()
            output = next((item for item in snapshot.get("outputs", []) if item["id"] == output_id), None)
            if (
                not snapshot["available"] or output is None
                or output["volumePercent"] != volume_percent
                or (volume_percent > 0 and output["muted"])
            ):
                raise AudioOutputError("audio server did not confirm the requested output volume")
            return snapshot

    def set_muted(self, output_id: str, muted: bool) -> dict[str, Any]:
        if not isinstance(muted, bool):
            raise AudioOutputError("audio output mute state must be boolean")
        with self._lock:
            self._require_output_locked(output_id)
            try:
                self._run(["set-sink-mute", output_id, "1" if muted else "0"])
            except (FileNotFoundError, subprocess.SubprocessError, OSError) as exc:
                raise AudioOutputError("audio output mute state could not be changed") from exc
            snapshot = self._read_locked()
            output = next((item for item in snapshot.get("outputs", []) if item["id"] == output_id), None)
            if not snapshot["available"] or output is None or output["muted"] is not muted:
                raise AudioOutputError("audio server did not confirm the requested mute state")
            return snapshot

    def _require_input_locked(self, input_id: str) -> dict[str, Any]:
        if not isinstance(input_id, str) or not OUTPUT_ID.fullmatch(input_id):
            raise AudioOutputError("audio input identity is invalid")
        snapshot = self._read_locked()
        if not snapshot["available"]:
            raise AudioOutputError("audio input capability is unavailable")
        entry = next((item for item in snapshot["inputs"] if item["id"] == input_id), None)
        if entry is None:
            raise AudioOutputError("audio input is not currently available")
        return entry

    def _active_capture_streams_locked(self) -> list[tuple[str, str]]:
        result = self._run(["list", "short", "source-outputs"])
        if len(result.stdout.encode("utf-8")) > MAX_ACTIVE_STREAMS_BYTES:
            raise AudioOutputError("active capture stream report exceeds the size limit")
        streams: list[tuple[str, str]] = []
        seen: set[str] = set()
        for line in result.stdout.splitlines():
            if not line.strip():
                continue
            fields = line.split()
            if len(fields) < 2 or not SINK_INDEX.fullmatch(fields[0]) or not SINK_INDEX.fullmatch(fields[1]):
                raise AudioOutputError("active capture stream report is malformed")
            if fields[0] in seen:
                raise AudioOutputError("active capture stream identities are duplicated")
            if fields[1] not in self._source_names_by_index:
                raise AudioOutputError("active capture stream refers to an unknown input")
            seen.add(fields[0])
            streams.append((fields[0], self._source_names_by_index[fields[1]]))
            if len(streams) > MAX_ACTIVE_STREAMS:
                raise AudioOutputError("active capture stream count exceeds the safety limit")
        return streams

    def set_default_input(self, input_id: str) -> dict[str, Any]:
        with self._lock:
            self._require_input_locked(input_id)
            previous_default = self._run(["get-default-source"]).stdout.strip()
            streams = self._active_capture_streams_locked()
            moved: list[tuple[str, str]] = []
            try:
                self._run(["set-default-source", input_id])
                for stream_id, previous in streams:
                    if previous == input_id:
                        continue
                    self._run(["move-source-output", stream_id, input_id])
                    moved.append((stream_id, previous))
                if any(src != input_id for _, src in self._active_capture_streams_locked()):
                    raise AudioOutputError("active capture streams did not follow the selected input")
            except (FileNotFoundError, subprocess.SubprocessError, OSError, AudioOutputError) as exc:
                for stream_id, previous in reversed(moved):
                    try:
                        self._run(["move-source-output", stream_id, previous])
                    except (FileNotFoundError, subprocess.SubprocessError, OSError):
                        pass
                try:
                    self._run(["set-default-source", previous_default])
                except (FileNotFoundError, subprocess.SubprocessError, OSError):
                    pass
                if isinstance(exc, AudioOutputError):
                    raise
                raise AudioOutputError("audio input route could not be changed") from exc
            snapshot = self._read_locked()
            if not snapshot["available"] or snapshot["defaultInputId"] != input_id:
                raise AudioOutputError("audio server did not confirm the selected input")
            return snapshot

    def set_input_volume(self, input_id: str, volume_percent: int) -> dict[str, Any]:
        if isinstance(volume_percent, bool) or not isinstance(volume_percent, int) or not 0 <= volume_percent <= 100:
            raise AudioOutputError("audio input volume must be an integer from 0 to 100")
        with self._lock:
            self._require_input_locked(input_id)
            try:
                self._run(["set-source-volume", input_id, f"{volume_percent}%"])
            except (FileNotFoundError, subprocess.SubprocessError, OSError) as exc:
                raise AudioOutputError("audio input volume could not be changed") from exc
            snapshot = self._read_locked()
            entry = next((item for item in snapshot.get("inputs", []) if item["id"] == input_id), None)
            if not snapshot["available"] or entry is None or entry["volumePercent"] != volume_percent:
                raise AudioOutputError("audio server did not confirm the requested input volume")
            return snapshot

    def set_input_muted(self, input_id: str, muted: bool) -> dict[str, Any]:
        if not isinstance(muted, bool):
            raise AudioOutputError("audio input mute state must be boolean")
        with self._lock:
            self._require_input_locked(input_id)
            try:
                self._run(["set-source-mute", input_id, "1" if muted else "0"])
            except (FileNotFoundError, subprocess.SubprocessError, OSError) as exc:
                raise AudioOutputError("audio input mute state could not be changed") from exc
            snapshot = self._read_locked()
            entry = next((item for item in snapshot.get("inputs", []) if item["id"] == input_id), None)
            if not snapshot["available"] or entry is None or entry["muted"] is not muted:
                raise AudioOutputError("audio server did not confirm the requested input mute state")
            return snapshot

    def close(self) -> None:
        return None
