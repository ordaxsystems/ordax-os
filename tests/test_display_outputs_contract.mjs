import assert from "node:assert/strict";
import test from "node:test";
import {
  DISPLAY_OUTPUTS_SCHEMA,
  assertDisplayOutputsPort,
  validateDisplayOutputsSnapshot,
} from "../system/contracts/display-outputs.mjs";

const available = {
  schema: DISPLAY_OUTPUTS_SCHEMA,
  available: true,
  reason: null,
  outputs: [{
    id: "DP-1",
    name: "Monitor principal",
    enabled: true,
    modes: [
      { id: "1920x1080@60", width: 1920, height: 1080, refreshHz: 60, current: true },
      { id: "1280x720@60", width: 1280, height: 720, refreshHz: 60, preferred: true },
    ],
  }],
  preview: null,
};

test("display output contract derives the active mode and freezes the snapshot", () => {
  const snapshot = validateDisplayOutputsSnapshot(available);
  assert.equal(snapshot.outputs[0].currentModeId, "1920x1080@60");
  assert.equal(Object.isFrozen(snapshot.outputs[0].modes), true);
});

test("an available capability must expose a real enabled output and current mode", () => {
  assert.throws(() => validateDisplayOutputsSnapshot({
    ...available,
    outputs: [{ ...available.outputs[0], enabled: false }],
  }), /enabled output/);
  assert.throws(() => validateDisplayOutputsSnapshot({
    ...available,
    outputs: [{
      ...available.outputs[0],
      modes: available.outputs[0].modes.map(({ current, ...mode }) => mode),
    }],
  }), /exactly one current mode/);
});

test("unavailable capability cannot leak a fabricated output list", () => {
  assert.throws(() => validateDisplayOutputsSnapshot({
    schema: DISPLAY_OUTPUTS_SCHEMA,
    available: false,
    reason: "provider-missing",
    outputs: available.outputs,
    preview: null,
  }), /cannot report modes/);
});

test("display output adapter port requires all lifecycle operations", () => {
  const port = {
    schema: DISPLAY_OUTPUTS_SCHEMA,
    read() {},
    preview() {},
    confirm() {},
    revert() {},
  };
  assert.equal(assertDisplayOutputsPort(port), port);
  assert.throws(() => assertDisplayOutputsPort({ ...port, revert: undefined }), /revert/);
});

test("scale preview carries bounded scale and action result verifies it", async () => {
  const { validateDisplayOutputActionResult } = await import("../system/contracts/display-outputs.mjs");
  const scaled = {
    ...available,
    outputs: [{ ...available.outputs[0], scale: 1.5 }],
    preview: { id: "preview-scale-123456", outputId: "DP-1", modeId: "1920x1080@60", scale: 1.5, previousScale: 1, expiresAt: 9999999999999 },
  };
  const snapshot = validateDisplayOutputActionResult(scaled, { kind: "preview-scale", outputId: "DP-1", scale: 1.5 });
  assert.equal(snapshot.preview.scale, 1.5);
  assert.throws(() => validateDisplayOutputsSnapshot({
    ...scaled, preview: { ...scaled.preview, scale: 1.33 },
  }), /preview scale is invalid/);
  assert.throws(() => validateDisplayOutputActionResult(scaled, { kind: "preview-scale", outputId: "DP-1", scale: 2 }),
    /did not reach/);
});
