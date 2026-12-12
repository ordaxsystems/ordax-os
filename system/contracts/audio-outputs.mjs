export const AUDIO_OUTPUTS_SCHEMA = "ordax.audio-outputs/1";
export const MAX_AUDIO_OUTPUTS = 16;
const OUTPUT_ID_RE = /^[A-Za-z0-9_.:@-]{1,192}$/;

export function validateAudioOutputsSnapshot(value) {
  if (!value || typeof value !== "object" || Array.isArray(value)
      || value.schema !== AUDIO_OUTPUTS_SCHEMA) {
    throw new TypeError("Audio outputs snapshot schema is invalid");
  }
  if (typeof value.available !== "boolean") {
    throw new TypeError("Audio outputs availability is invalid");
  }
  if (!Array.isArray(value.outputs) || value.outputs.length > MAX_AUDIO_OUTPUTS) {
    throw new TypeError("Audio outputs must be a bounded array");
  }
  if (value.available && value.reason !== null) {
    throw new TypeError("Available audio outputs cannot include an unavailable reason");
  }
  if (!value.available && (typeof value.reason !== "string" || !value.reason)) {
    throw new TypeError("Unavailable audio outputs require a reason");
  }
  const seen = new Set();
  const outputs = value.outputs.map((output) => {
    if (!output || typeof output !== "object" || Array.isArray(output)
        || typeof output.id !== "string" || !OUTPUT_ID_RE.test(output.id)
        || typeof output.name !== "string" || !output.name.trim() || output.name.length > 160
        || typeof output.muted !== "boolean"
        || !Number.isInteger(output.volumePercent) || output.volumePercent < 0 || output.volumePercent > 100) {
      throw new TypeError("Audio output entry is invalid");
    }
    if (seen.has(output.id)) throw new TypeError("Audio output ids must be unique");
    seen.add(output.id);
    return Object.freeze({
      id: output.id,
      name: output.name,
      muted: output.muted,
      volumePercent: output.volumePercent,
    });
  });
  if (value.available && outputs.length === 0) {
    throw new TypeError("Available audio output snapshot cannot be empty");
  }
  if (!value.available && outputs.length > 0) {
    throw new TypeError("Unavailable audio output snapshot cannot contain outputs");
  }
  if (value.defaultOutputId !== null
      && (typeof value.defaultOutputId !== "string" || !seen.has(value.defaultOutputId))) {
    throw new TypeError("Default audio output must identify an available output");
  }
  // Available with a null default is honest: physical outputs exist but
  // the server default route is a software sink (e.g. auto_null) that is
  // not a listed output. The user can still select a physical output.
  // Capture inputs ride the same snapshot. Older hosts omit them;
  // absence means "no input controls", never invented microphones.
  // A null defaultInputId with inputs present is honest: the server
  // default is a sink monitor/software source, not a microphone.
  const rawInputs = value.inputs ?? [];
  if (!Array.isArray(rawInputs) || rawInputs.length > MAX_AUDIO_OUTPUTS) {
    throw new TypeError("Audio inputs must be a bounded array");
  }
  const seenInputs = new Set();
  const inputs = rawInputs.map((input) => {
    if (!input || typeof input !== "object" || Array.isArray(input)
        || typeof input.id !== "string" || !OUTPUT_ID_RE.test(input.id)
        || typeof input.name !== "string" || !input.name.trim() || input.name.length > 160
        || typeof input.muted !== "boolean"
        || !Number.isInteger(input.volumePercent) || input.volumePercent < 0 || input.volumePercent > 100) {
      throw new TypeError("Audio input entry is invalid");
    }
    if (seenInputs.has(input.id)) throw new TypeError("Audio input ids must be unique");
    seenInputs.add(input.id);
    return Object.freeze({
      id: input.id, name: input.name, muted: input.muted,
      volumePercent: input.volumePercent,
    });
  });
  const defaultInputId = value.defaultInputId ?? null;
  if (defaultInputId !== null
      && (typeof defaultInputId !== "string" || !seenInputs.has(defaultInputId))) {
    throw new TypeError("Default audio input must identify an available input");
  }
  const inputReason = value.inputReason ?? (inputs.length ? null : "no-input-device");
  if (inputReason !== null && (typeof inputReason !== "string" || !inputReason)) {
    throw new TypeError("Audio input reason is invalid");
  }
  return Object.freeze({
    schema: AUDIO_OUTPUTS_SCHEMA,
    available: value.available,
    reason: value.available ? null : value.reason,
    defaultOutputId: value.defaultOutputId,
    outputs: Object.freeze(outputs),
    inputs: Object.freeze(inputs),
    defaultInputId,
    inputReason,
  });
}

export function assertAudioOutputsPort(port) {
  if (!port || typeof port !== "object" || port.schema !== AUDIO_OUTPUTS_SCHEMA) {
    throw new TypeError("A compatible audio outputs port is required");
  }
  for (const method of ["read", "setDefaultOutput", "setVolume", "setMuted"]) {
    if (typeof port[method] !== "function") {
      throw new TypeError(`Audio outputs port must implement ${method}()`);
    }
  }
  return port;
}

// A resolved write is not proof the device reached the requested state:
// a host/adapter can resolve with a snapshot where the route, volume or
// mute never changed. The action result must show the requested end
// state for the requested output, or it is an unconfirmed action.
export function validateAudioOutputActionResult(value, request) {
  const snapshot = validateAudioOutputsSnapshot(value);
  const output = snapshot.outputs.find((entry) => entry.id === request?.outputId) ?? null;
  const input = snapshot.inputs.find((entry) => entry.id === request?.inputId) ?? null;
  const reached = snapshot.available && (
    (output !== null && (
      (request.kind === "route" && snapshot.defaultOutputId === request.outputId)
      || (request.kind === "volume" && output.volumePercent === request.volumePercent)
      || (request.kind === "mute" && output.muted === request.muted)))
    || (input !== null && (
      (request.kind === "input-route" && snapshot.defaultInputId === request.inputId)
      || (request.kind === "input-volume" && input.volumePercent === request.volumePercent)
      || (request.kind === "input-mute" && input.muted === request.muted)))
  );
  if (!reached) {
    throw new TypeError("Audio output action did not reach the requested end state");
  }
  return snapshot;
}
