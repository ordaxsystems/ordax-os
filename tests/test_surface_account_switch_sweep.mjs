import test from "node:test";
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";

// Account-switch sweep trap: state owned by the previous account must be
// invalidated in the session-change handler before the next account paints.
// Behavioral proof for the lifecycle adapter lives in
// test_account_lifecycle.mjs; the account overview mount needs the full
// composition, so this trap pins the invalidation in its handler.
const account = readFileSync(
  new URL("../system/surface/ui/account-overview-controls.mjs", import.meta.url),
  "utf8",
);
const lifecycle = readFileSync(
  new URL("../system/adapters/web/account-lifecycle.mjs", import.meta.url),
  "utf8",
);

test("account session change clears memory conflict feedback and pending lock", () => {
  const handler = account.slice(account.indexOf("const unsubscribeSession"));
  const subjectBranch = handler.slice(
    handler.indexOf("priorSubject !== currentSubject"),
    handler.indexOf("if (sessionSnapshot.state !== \"signed-in\")", handler.indexOf("priorSubject !== currentSubject")),
  );
  assert.match(subjectBranch, /memoryConflictMessage = "";/);
  assert.match(subjectBranch, /pendingMemoryConflict = null;/);
  assert.match(subjectBranch, /spacesPort\?\.reset\(\);/);
  assert.match(subjectBranch, /projectBindingPort\?\.reset\(\);/);
});

test("lifecycle adapter invalidates close authority on subject change", () => {
  assert.match(lifecycle, /nextSubjectId !== subjectId/);
  assert.match(lifecycle, /subjectGeneration \+= 1;/);
  assert.match(lifecycle, /generation === subjectGeneration/);
});
