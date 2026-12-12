import assert from "node:assert/strict";
import test from "node:test";
import { readFile } from "node:fs/promises";

// Async-race sweep trap: every promise completion that writes presentation
// state must be owned by the destroyed/ordinal guard pattern already used
// across the Surface, so a held promise released after destroy, remount or
// account switch cannot paint feedback into the wrong context.
const read = (path) => readFile(new URL(path, import.meta.url), "utf8");

test("account project-binding and memory-conflict completions are ordinal/subject guarded", async () => {
  const source = await read("../system/surface/ui/account-overview-controls.mjs");
  assert.match(source, /const ordinal = \+\+projectBindingOrdinal;/);
  assert.match(source, /ordinal === projectBindingOrdinal\s*\n\s*&& sessionSnapshot\.subjectId === actingSubjectId/);
  assert.match(source, /const ordinal = \+\+memoryConflictOrdinal;/);
  assert.match(source, /ordinal === memoryConflictOrdinal\s*\n\s*&& sessionSnapshot\.subjectId === actingSubjectId/);
  assert.match(source, /projectBindingOrdinal \+= 1;/);
  assert.match(source, /memoryConflictOrdinal \+= 1;/);
  // No unguarded completion writes remain for these two ports.
  assert.doesNotMatch(source, /\.then\(\(\) => \{ projectBindingMessage =/);
  assert.doesNotMatch(source, /pendingMemoryConflict = null;\s*\n\s*replaceView\(\);/);
});

test("settings connector and local-session completions share one ordinal owner", async () => {
  const source = await read("../system/surface/ui/settings-overview-controls.mjs");
  // Configure supersedes an in-flight status read and vice versa.
  assert.match(source, /if \(destroyed \|\| !connectorPort \|\| connectorPending\) return;/);
  assert.match(source, /const nextSnapshot = validateProductConnectorActionResult\(\s*\n\s*await runSettingsActionWithDeadline\(\s*\n\s*\(\) => connectorPort\.configure\(requested\),[\s\S]{0,160}?requested,\s*\n\s*\);\s*\n\s*if \(destroyed \|\| ordinal !== connectorOrdinal\) return;/);
  assert.doesNotMatch(source, /connectorSnapshot = await connectorPort\.configure/);
  // Lock/configure/remove share pending + ordinal; late feedback is dropped.
  assert.match(source, /let localSessionOrdinal = 0;/);
  assert.equal(source.match(/const ordinal = \+\+localSessionOrdinal;/g)?.length, 2);
  assert.match(source, /localSessionOrdinal \+= 1;/);
  assert.doesNotMatch(source, /void localSessionPort\.lock\(\)\.catch\(\(\) => \{\s*\n\s*localSessionMessageId/);
});
