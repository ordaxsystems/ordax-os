import test from "node:test";
import assert from "node:assert/strict";
import { readdirSync, readFileSync, statSync } from "node:fs";
import { join, relative } from "node:path";
import { fileURLToPath } from "node:url";

// Handwriting rule: the Surface owns no ink surface, handwriting-recognition
// or signature-pad port, so it must never promise handwriting, drawing or
// signing, and never intercept the text insertion an operating-system
// handwriting IME performs into prose fields. Recognized text is adopted
// through the same input/change owners as typed text, and Enter never
// submits while an IME composition (handwriting included) is in progress.
// Pen hover/pressure is the stylus sweep's owner; dictated insertion is the
// dictation sweep's owner — this inventory covers the ink/recognition claim.

const root = fileURLToPath(new URL("..", import.meta.url));
const SCAN_DIRS = ["system/surface/ui", "system/surface/workspace", "system/composition", "system/services"];
const EXTENSIONS = new Set([".mjs", ".js", ".ts", ".tsx", ".html", ".json"]);

function scanFiles() {
  const files = [];
  const walk = (dir) => {
    for (const entry of readdirSync(dir)) {
      const path = join(dir, entry);
      if (statSync(path).isDirectory()) walk(path);
      else if ([...EXTENSIONS].some((ext) => entry.endsWith(ext))) files.push(path);
    }
  };
  for (const dir of SCAN_DIRS) walk(join(root, dir));
  return files.map((path) => ({
    path: relative(root, path),
    text: readFileSync(path, "utf8"),
  }));
}

const files = scanFiles();
const byPath = new Map(files.map((file) => [file.path, file.text]));

test("no ink surface or handwriting-recognition API is consumed", () => {
  const forbidden = /<canvas|createElement\(["']canvas["']\)|getContext\(|OffscreenCanvas|handwrit|scribble|\bocr\b/i;
  // The only canvas owners use it offscreen to export an edited photo or a
  // captured frame (drawImage -> PNG); the canvas is never mounted, so it
  // is not an ink surface. Any other canvas owner needs a handwriting port.
  const offscreenExportOwners = new Set([
    "system/surface/ui/owner-apps-controls.mjs",
    "system/surface/ui/owner-media-controls.mjs",
  ]);
  const offenders = files
    .filter((file) => forbidden.test(file.text) && !offscreenExportOwners.has(file.path))
    .map((file) => file.path);
  assert.deepEqual(offenders, [], `ink/recognition surface without a handwriting port owner: ${offenders}`);
  for (const owner of offscreenExportOwners) {
    const text = byPath.get(owner) ?? "";
    assert.match(text, /drawImage\(/, `${owner} canvas only rasterizes an existing image`);
    assert.doesNotMatch(text, /append\(canvas\)|appendChild\(canvas\)|insertBefore\(canvas/,
      `${owner} must never mount its export canvas as an ink surface`);
    assert.doesNotMatch(text, /handwrit|scribble|\bocr\b/i, `${owner} consumes no recognition API`);
  }
  // No editable rich-text surface exists for ink to land on either; the one
  // mention is a shortcut guard that refuses to hijack editable fields.
  const editable = files.filter((file) => /contenteditable|contentEditable/.test(file.text)).map((file) => file.path);
  assert.deepEqual(editable, ["system/surface/ui/owner-media-controls.mjs"],
    `contenteditable surface without an ink owner: ${editable}`);
  assert.match(byPath.get(editable[0]) ?? "", /closest\?\.\("input, textarea, select, \[contenteditable\]"\)/,
    "contenteditable is only a do-not-hijack guard, never a mounted surface");
});

test("no copy promises handwriting, drawing or signing", () => {
  const promise = /caneta|handwrit|desenhe|desenhar|sign here|assine aqui|escreva à mão|write by hand/i;
  const offenders = files.filter((file) => promise.test(file.text)).map((file) => file.path);
  assert.deepEqual(offenders, [], `handwriting promise without a port: ${offenders}`);
});

test("recognized-text insertion is adopted, never intercepted", () => {
  const interception = /beforeinput|compositionstart|compositionupdate|compositionend/;
  const offenders = files.filter((file) => interception.test(file.text)).map((file) => file.path);
  assert.deepEqual(offenders, [], `insertion interception would drop recognized text: ${offenders}`);
  const aura = byPath.get("system/surface/workspace/components/intelligence/aura-content.tsx") ?? "";
  assert.match(aura, /onChange=\{event => setPrompt\(event\.target\.value\)\}/,
    "Aura prompt must adopt inserted (recognized) text through onChange");
  const intelligence = byPath.get("system/surface/workspace/components/intelligence/surface.tsx") ?? "";
  assert.match(intelligence, /onChange=\{e => dispatch\(\{ type: 'draft', value: e\.target\.value \}\)\}/,
    "Intelligence composer must adopt inserted (recognized) text through onChange");
  const memory = byPath.get("system/surface/ui/memory-review-controls.mjs") ?? "";
  assert.match(memory, /addEventListener\("input", onInput\)/,
    "Memory prose must adopt inserted (recognized) text through the input owner");
});

test("Enter never submits during IME composition; inventory stays pen-free", () => {
  const submit = byPath.get("system/surface/ui/keyboard-submit.mjs") ?? "";
  assert.match(submit, /event\.isComposing !== true && event\.keyCode !== 229/,
    "Enter must finish IME composition (handwriting included) before submitting");
  // The only pointerType consumer suppresses touch hints; no pen/ink branch.
  const pointerOwners = files.filter((file) => /pointerType/.test(file.text)).map((file) => file.path);
  assert.deepEqual(pointerOwners, ["system/surface/ui/sidebar-hints.mjs"],
    `new pointerType owner needs a handwriting/stylus decision: ${pointerOwners}`);
  // inputMode only ever asks for numeric/email keyboards, never handwriting.
  const modes = files.flatMap((file) => [...file.text.matchAll(/inputMode\s*=\s*"([^"]+)"/g)].map((m) => m[1]));
  assert.deepEqual([...new Set(modes)].sort(), ["email", "numeric"],
    `unexpected inputMode values: ${modes}`);
});
