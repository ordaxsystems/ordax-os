import assert from "node:assert/strict";
import test from "node:test";
import { readFile } from "node:fs/promises";

// Double-submit rule: a mutating or sending action must hold a synchronous
// in-flight guard in its owner before the first await/timer, so a second
// click or Enter in the same tick cannot duplicate it. React state alone is
// not a guard: two submits before the next render both read the old state.
const read = (path) => readFile(new URL(path, import.meta.url), "utf8");
const surface = "../system/surface/";

test("Aura ask is guarded synchronously, not only by pending state", async () => {
  const source = await read(`${surface}workspace/components/intelligence/aura-content.tsx`);
  const run = source.slice(source.indexOf("const run = useCallback"));
  const guard = run.indexOf("activeRequest.current || conversation.getScope()");
  const ask = run.indexOf("await client.ask");
  assert.ok(guard !== -1 && guard < ask, "run must refuse while a request is in flight");
  assert.ok(!run.includes("activeRequest.current?.abort();\n    const controller"),
    "a second submit must not abort-and-resend the first request");
});

test("Intelligence session submit cannot duplicate timers or the live ask", async () => {
  const source = await read(`${surface}workspace/components/intelligence/session.tsx`);
  const submit = source.slice(source.indexOf("const submit = useCallback"));
  const guard = submit.indexOf("if (!prompt || s.stage || submitting.current) return;");
  const arm = submit.indexOf("submitting.current = true;");
  const ask = submit.indexOf("askIntelligence(");
  assert.ok(guard !== -1 && arm !== -1 && guard < arm && arm < ask,
    "submit must claim the in-flight slot synchronously before side effects");
  assert.ok(submit.includes("submitting.current = false;"),
    "the slot is released when the submission completes");
});

test("PDF export cannot download twice from a double click", async () => {
  const source = await read(`${surface}workspace/components/intelligence/surface.tsx`);
  assert.ok(source.includes("exporting.current) return;"),
    "export handler must refuse while an export is in flight");
  assert.ok(source.includes("exporting.current = true;")
    && source.includes("exporting.current = false;"),
    "export guard is claimed and released by its owner");
});

test("every async mutating owner keeps a synchronous in-flight guard", async () => {
  const owners = [
    ["ui/account-overview-controls.mjs", ["pendingAction !== null", "createPending", "createIdempotencyKey", "pendingClose"]],
    ["ui/first-run.mjs", ["identityPending", "networkPending", "localSessionPending", "finishing"]],
    ["ui/memory-review-controls.mjs", ["if (mutationPending) return;"]],
    ["ui/network-quick-panel.mjs", ["pending || destroyed"]],
    ["ui/power-controls.mjs", ["pending !== null"]],
    ["ui/local-session-lock.mjs", ["pending) return;"]],
    ["ui/store-overview-controls.mjs", ["pendingRequest !== null"]],
    ["ui/settings-overview-controls.mjs", ["connectorPending", "networkManagementPending", "keyboardLayoutPending"]],
    ["ui/audio-output-controls.mjs", ["pending) return;"]],
    ["ui/display-output-controls.mjs", ["pending || destroyed) return;"]],
    ["workspace/components/central/space-members-panel.tsx", ["pendingAction.current = true;", "attempt.idempotencyKey"]],
    ["workspace/components/central/primitives.tsx", ["if (inFlight.current) return;"]],
    ["workspace/lib/store/state.mjs", ["['requested', 'accepted', 'running'].includes(o.state)"]],
  ];
  for (const [path, tokens] of owners) {
    const source = await read(surface + path);
    for (const token of tokens) {
      assert.ok(source.includes(token), `${path} lost its in-flight guard: ${token}`);
    }
  }
});
