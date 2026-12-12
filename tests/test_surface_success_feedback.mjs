import test from "node:test";
import assert from "node:assert/strict";
import { readFile } from "node:fs/promises";

// Success-feedback sweep: a completed action must say so, visibly and
// announced, after host proof — and the confirmation must survive the
// state change the action itself causes.

const account = await readFile(
  new URL("../system/surface/ui/account-overview-controls.mjs", import.meta.url),
  "utf8",
);
const intelligence = await readFile(
  new URL("../system/surface/workspace/components/intelligence/surface.tsx", import.meta.url),
  "utf8",
);

test("account close confirmation renders outside the signed-in lifecycle gate", () => {
  const identity = account.slice(
    account.indexOf("const renderIdentity"),
    account.indexOf("const authorizedSpaces"),
  );
  const confirmation = identity.indexOf("markSurfaceFeedback(node(documentObject, \"p\", \"ordax-account-message\", closeMessage), closeMessageTone)");
  const lifecycleGate = identity.indexOf("accountLifecycleSnapshot");
  assert.ok(confirmation >= 0, "close confirmation is announced feedback");
  assert.ok(confirmation < lifecycleGate, "confirmation is not gated on signed-in lifecycle");
  assert.equal(
    identity.split("closeMessage), closeMessageTone").length - 1,
    1,
    "confirmation renders exactly once",
  );
});

test("a confirmed close survives sign-out and refresh failure", () => {
  assert.match(account, /let closed = false;/);
  assert.match(account, /try \{ await sessionPort\.refresh\(\); \} catch \{ \/\* confirmation stands \*\/ \}/);
  assert.match(account, /if \(closed \|\| !isCurrentCloseContext\(\)\) return;/);
  assert.match(account, /if \(currentSubject !== null\) closeMessage = "";/);
  assert.match(
    account,
    /if \(closeMessageTone !== "information"\) closeMessage = "";/,
  );
});

test("memory conflict confirmation is announced and not gated on remaining conflicts", () => {
  const memory = account.slice(
    account.indexOf("const renderMemory"),
    account.indexOf("const renderContinuity"),
  );
  const message = memory.indexOf("memoryConflictMessage),\n        memoryConflictMessageTone");
  const gate = memory.indexOf("conflictSnapshot?.conflictCount > 0");
  assert.ok(message >= 0, "conflict message uses announced feedback with a tone");
  assert.ok(message < gate, "resolving the last conflict still shows the confirmation");
  assert.match(account, /memoryConflictMessageTone = "information";/);
  assert.match(account, /memoryConflictMessageTone = "attention";/);
});

test("project binding result is announced with a result tone", () => {
  assert.match(
    account,
    /markSurfaceFeedback\(\s*node\(documentObject, "p", "ordax-account-message", projectBindingMessage\),\s*projectBindingMessageTone,/,
  );
  assert.match(account, /projectBindingMessageTone = "information";/);
  assert.match(account, /projectBindingMessageTone = "attention";/);
});

test("intelligence PDF export confirms success like copy does", () => {
  assert.match(
    intelligence,
    /exportEntryPdf\(active, t, locale\)\.then\(\(\) => toast\.success\(t\('web\.aura\.surface\.toast\.pdfExported'\)/,
  );
});
