import assert from "node:assert/strict";
import test from "node:test";
import { readdir, readFile } from "node:fs/promises";
import path from "node:path";
import { fileURLToPath } from "node:url";

const root = path.resolve(path.dirname(fileURLToPath(import.meta.url)), "..");
const scopes = ["system/surface/ui", "system/surface/workspace"];

async function sources() {
  const found = [];
  for (const scope of scopes) {
    const walk = async (dir) => {
      for (const entry of await readdir(dir, { withFileTypes: true })) {
        const full = path.join(dir, entry.name);
        if (entry.isDirectory()) {
          if (entry.name !== "node_modules") await walk(full);
        } else if (/\.(mjs|js|ts|tsx|html)$/.test(entry.name)) {
          found.push([path.relative(root, full), await readFile(full, "utf8")]);
        }
      }
    };
    await walk(path.join(root, scope));
  }
  return found;
}

test("every new-tab link carries rel=noopener and no scriptable href exists", async () => {
  const offenders = [];
  for (const [file, text] of await sources()) {
    const blanks = (text.match(/target\s*=\s*["']_blank["']|target=\{"_blank"\}|\.target\s*=\s*"_blank"/g) ?? []).length;
    const rels = (text.match(/rel\s*=\s*["'][^"']*noopener|\.rel\s*=\s*"[^"]*noopener/g) ?? []).length;
    if (rels < blanks) offenders.push(`${file}: ${blanks} target=_blank, ${rels} rel=noopener`);
    if (/href\s*=\s*["']\s*(javascript|data:text\/html|vbscript):/i.test(text)) {
      offenders.push(`${file}: scriptable href literal`);
    }
    for (const match of text.matchAll(/window\.open\(([^)]*)\)/g)) {
      if (!match[1].includes("noopener")) offenders.push(`${file}: window.open without noopener`);
    }
  }
  assert.deepEqual(offenders, []);
});

test("typed Web address is trimmed, credential-free, and a blocked tab is reported", async () => {
  const text = await readFile(
    path.join(root, "system/surface/workspace/components/web/app-content.tsx"), "utf8");
  assert.match(text, /const address = query\.trim\(\)/, "address must be trimmed before parsing");
  assert.match(text, /url\.username \|\| url\.password/, "embedded credentials must be rejected");
  assert.match(text, /const opened = window\.open\(/, "window.open result must be captured");
  assert.match(text, /if \(!opened\)/, "a blocked popup must not read as success");
});

test("account portal from Web home opens in a new tab like the Central portal", async () => {
  const text = await readFile(
    path.join(root, "system/surface/workspace/components/web/home.tsx"), "utf8");
  assert.match(
    text,
    /<a href="\/conta\/" target="_blank" rel="noopener noreferrer">/,
    "leaving the workspace for the account portal must not replace it",
  );
});
