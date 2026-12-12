import test from "node:test";
import assert from "node:assert/strict";
import { readFile, readdir } from "node:fs/promises";
import path from "node:path";
import { fileURLToPath } from "node:url";

const root = path.resolve(path.dirname(fileURLToPath(import.meta.url)), "..");
const read = (relative) => readFile(path.join(root, relative), "utf8");

async function surfaceSources(directory = "system/surface") {
  const entries = await readdir(path.join(root, directory), { withFileTypes: true });
  const files = [];
  for (const entry of entries) {
    const relative = `${directory}/${entry.name}`;
    if (entry.isDirectory()) files.push(...await surfaceSources(relative));
    else if (/\.(?:mjs|tsx|js|html)$/.test(entry.name)) files.push(relative);
  }
  return files;
}

// A mounted <form> never navigates and never lets the host validation
// bubble speak for the Surface: the owner preventDefaults its own submit
// before any pending/guard return, and fields with native validation
// attributes live in a noValidate form whose custom, localized feedback
// is the only validation message.
test("form owners are exactly the inventoried set", async () => {
  const owners = [];
  for (const file of await surfaceSources()) {
    const source = await read(file);
    // `<form` + whitespace only (every real form carries attributes): comments saying "nenhum <form>," in
    // file-search/owner-notes controls are not form owners.
    if (/<form\s|createElement\("form"\)|node\(documentObject, "form"/.test(source)) {
      owners.push(file);
    }
  }
  assert.deepEqual(owners.sort(), [
    "system/surface/ui/account-overview-controls.mjs",
    "system/surface/ui/local-session-lock.mjs",
    // Unmounted presentation (no importer mounts it); declared, not a
    // mounted form owner. The queue removes it as dead code.
    "system/surface/ui/spaces/presentation/mount.mjs",
    "system/surface/workspace/components/intelligence/aura-content.tsx",
    "system/surface/workspace/components/intelligence/surface.tsx",
    "system/surface/workspace/components/web/app-content.tsx",
  ]);
});

test("native validation attributes only inside noValidate forms", async () => {
  for (const file of [
    "system/surface/ui/local-session-lock.mjs",
    "system/surface/ui/account-overview-controls.mjs",
  ]) {
    const source = await read(file);
    assert.match(source, /\.required = true/, `${file} keeps required semantics`);
    assert.match(source, /\.noValidate = true/,
      `${file} form must be noValidate so custom localized feedback is reachable`);
  }
  for (const file of [
    "system/surface/workspace/components/intelligence/aura-content.tsx",
    "system/surface/workspace/components/intelligence/surface.tsx",
    "system/surface/workspace/components/web/app-content.tsx",
  ]) {
    const source = await read(file);
    assert.doesNotMatch(source, /\brequired\b|minLength/,
      `${file} form fields must not rely on the host validation bubble`);
  }
});

test("lock submit is prevented before the pending guard", async () => {
  const source = await read("system/surface/ui/local-session-lock.mjs");
  const handler = source.slice(source.indexOf("const onSubmit"));
  const prevent = handler.indexOf("event.preventDefault()");
  const pendingGuard = handler.indexOf("if (pending) return");
  assert.ok(prevent >= 0, "lock onSubmit must preventDefault");
  assert.ok(pendingGuard > prevent,
    "a submit during pending must be prevented, never navigate away from the lock");
});

test("every mounted form handler preventDefaults and the rule is documented", async () => {
  const handlers = [
    ["system/surface/ui/account-overview-controls.mjs", /const onSubmit[\s\S]{0,300}event\.preventDefault\(\)/],
    ["system/surface/workspace/components/intelligence/aura-content.tsx", /function submit\(event: FormEvent\) \{\s*event\.preventDefault\(\)/],
    ["system/surface/workspace/components/intelligence/surface.tsx", /onSubmit=\{e => \{ e\.preventDefault\(\)/],
    ["system/surface/workspace/components/web/app-content.tsx", /function openAddress\(e: React\.FormEvent\) \{\s*e\.preventDefault\(\)/],
  ];
  for (const [file, pattern] of handlers) {
    assert.match(await read(file), pattern, `${file} submit handler must preventDefault first`);
  }
  assert.match(await read("system/surface/README.md"), /Form submit rule/);
});
