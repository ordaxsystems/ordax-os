// Docs-truth trap: Surface docs and contracts must not affirm paths that do
// not exist. Backtick repo paths in the canonical Surface docs, owner paths
// in the Surface contracts, and relative Markdown links must all resolve.
// Historical dated notes are still checked for paths: a renamed file must
// update or supersede the note instead of silently rotting.
import assert from "node:assert/strict";
import { existsSync, readFileSync } from "node:fs";
import { dirname, join, normalize } from "node:path";
import { fileURLToPath } from "node:url";

const root = join(dirname(fileURLToPath(import.meta.url)), "..");
const docs = [
  "docs/LOCALIZATION.md",
  "docs/DESKTOP-IDENTITY.md",
  "docs/SPACES-AND-PROFILES.md",
  "docs/PRODUCT-MODES.md",
  "docs/INTELLIGENCE.md",
  "docs/LOCALIZATION-PACKS.md",
  "docs/CURRENT-STATE.md",
];
const contracts = [
  "docs/contracts/first-run.json",
  "docs/contracts/localization.json",
  "docs/contracts/surface-source.json",
  "docs/contracts/local-session.json",
  "docs/contracts/spaces-and-profile-packs.json",
];
const failures = [];
const pathPattern = /`((?:system|docs|tools|tests)\/[\w./-]+)`/g;
for (const doc of docs) {
  const text = readFileSync(join(root, doc), "utf8");
  for (const match of text.matchAll(pathPattern)) {
    const path = match[1].replace(/[.,;:]+$/, "");
    if (!existsSync(join(root, path))) failures.push(`${doc}: missing path ${path}`);
  }
  for (const match of text.matchAll(/\]\(([^)#]+)(?:#[^)]*)?\)/g)) {
    const target = match[1];
    if (/^(https?:|mailto:)/.test(target)) continue;
    const resolved = normalize(join(dirname(doc), target));
    if (!existsSync(join(root, resolved))) failures.push(`${doc}: broken link ${target}`);
  }
}
function walk(value, trail, contract) {
  if (Array.isArray(value)) value.forEach((item, i) => walk(item, `${trail}[${i}]`, contract));
  else if (value && typeof value === "object")
    for (const [key, item] of Object.entries(value)) walk(item, `${trail}/${key}`, contract);
  else if (typeof value === "string" && /^(system|docs|tools|tests)\/[\w./-]+$/.test(value)
      && value.split("/").at(-1).includes(".") && !existsSync(join(root, value)))
    failures.push(`${contract}${trail}: missing path ${value}`);
}
for (const contract of contracts)
  walk(JSON.parse(readFileSync(join(root, contract), "utf8")), "", contract);

assert.deepEqual(failures, [], failures.join("\n"));
console.log(`SURFACE_DOCS_TRUTH=PASS docs=${docs.length} contracts=${contracts.length}`);
