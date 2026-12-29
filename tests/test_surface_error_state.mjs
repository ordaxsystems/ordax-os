import assert from "node:assert/strict";
import test from "node:test";
import { readFile, readdir } from "node:fs/promises";
import path from "node:path";
import { fileURLToPath } from "node:url";

const root = path.resolve(path.dirname(fileURLToPath(import.meta.url)), "..");
const read = (rel) => readFile(path.join(root, rel), "utf8");

// Error-state rule: a failure the user must act on is never a plain
// paragraph. It goes through the shared feedback owner with the attention
// tone (assertive once composed), and a failure rendered into a polite
// status node escalates to an alert. Recovery (refresh/retry) stays beside
// it; this trap pins the announcement half.
test("catalog and connector errors announce through the feedback owner", async () => {
  const account = await read("system/surface/ui/account-overview-controls.mjs");
  assert.match(account, /markSurfaceFeedback\(\s*node\(documentObject, "p", "ordax-account-message", t\("account\.spaces\.error"\)\), "attention"\)/);
  assert.match(account, /projectBindingSnapshot\.state === "error"[\s\S]{0,400}markSurfaceFeedback/);
  const switcher = await read("system/surface/ui/space-switcher-controls.mjs");
  assert.match(switcher, /from "\.\/surface-feedback\.mjs"/);
  assert.match(switcher, /markSurfaceFeedback\(\s*element\("p", "ordax-space-switcher-empty", t\("account\.spaces\.error"\)\), "attention"\)/);
  const settings = await read("system/surface/ui/settings-overview-controls.mjs");
  assert.match(settings, /if \(connectorError\) view\.append\(note\(t\("settings\.connector\.error"\), "attention"\)\)/);
});

test("mixed-tone account messages carry their tone to the owner", async () => {
  const account = await read("system/surface/ui/account-overview-controls.mjs");
  assert.match(account, /let projectBindingMessageTone = "information";/);
  assert.match(account, /projectBindingMessage = t\("account\.projects\.mcp\.failed"\); projectBindingMessageTone = "attention";/);
  assert.match(account, /markSurfaceFeedback\(\s*node\(documentObject, "p", "ordax-account-message", projectBindingMessage\),\s*projectBindingMessageTone,?\s*\)/);
  assert.match(account, /let memoryConflictMessageTone = "information";/);
  assert.match(account, /memoryConflictMessage = t\("account\.memory\.conflicts\.failed"\); memoryConflictMessageTone = "attention";/);
  // The message class carries the tone styling (attention danger,
  // information neutral); the plain subtitle class has no tone variant.
  assert.match(account, /markSurfaceFeedback\(\s*node\(documentObject, "p", "ordax-account-message", memoryConflictMessage\),\s*memoryConflictMessageTone,?\s*\)/);
});

test("memory and store failures escalate from polite status to alert", async () => {
  const memory = await read("system/surface/ui/memory-review-controls.mjs");
  assert.match(memory, /snapshot\.persistenceState === "error"[\s\S]{0,200}setAttribute\("role", "alert"\)/);
  assert.match(memory, /exportState === "error"[\s\S]{0,200}setAttribute\("role", "alert"\)/);
  const store = await read("system/surface/ui/store-overview-controls.mjs");
  assert.match(store, /message\.dataset\.storeFeedbackState === "attention"[\s\S]{0,160}setAttribute\("role", "alert"\)/);
  assert.match(store, /status\.dataset\.storeFeedbackState === "attention"[\s\S]{0,160}setAttribute\("role", "alert"\)/);
});

test("no plain error paragraph remains in the native UI owners", async () => {
  const dir = path.join(root, "system/surface/ui");
  const offenders = [];
  for (const name of await readdir(dir)) {
    if (!name.endsWith(".mjs")) continue;
    const source = await readFile(path.join(dir, name), "utf8");
    for (const match of source.matchAll(/append\((?:node|element)\([^;]*?t\("[^"]*\.(?:error|failed|readFailed)"/g)) {
      offenders.push(`${name}: ${match[0].slice(0, 80)}`);
    }
  }
  assert.deepEqual(offenders, []);
  const readme = await read("system/surface/README.md");
  assert.match(readme, /## Error state rule/);
});
