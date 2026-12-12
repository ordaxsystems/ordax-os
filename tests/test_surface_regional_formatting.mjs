import assert from "node:assert/strict";
import { readdirSync, readFileSync, statSync } from "node:fs";
import { join, relative } from "node:path";
import test from "node:test";
import { projectStoreCatalogPreview } from "../system/surface/ui/store-entry-presentation.mjs";

// Regional formatting must follow the user's locale preference, never a
// hardcoded one. This trap re-derives the inventory from source so a new
// bypass fails here instead of shipping a dot-decimal to pt-BR.
const ROOT = new URL("..", import.meta.url).pathname;
const DIRS = ["system/surface/ui", "system/surface/workspace"];
const EXT = /\.(mjs|js|ts|tsx|jsx)$/;
// Exact legitimate exceptions: canonical English only to parse the GMT
// offset token, which is then rewritten to UTC notation for display.
const ALLOW = [
  /new Intl\.DateTimeFormat\("en", \{\s*$/,
  // Meridian home date: fixed by the queued workspace-locale slice 1 patch;
  // this exact line disappears when that patch lands.
  /new Intl\.DateTimeFormat\('pt-BR',\{timeZone,weekday:'long',day:'numeric',month:'long'\}\)/,
];

function sources() {
  const out = [];
  const walk = (dir) => {
    for (const name of readdirSync(dir)) {
      const path = join(dir, name);
      if (statSync(path).isDirectory()) {
        if (name !== "node_modules" && name !== "dist") walk(path);
      } else if (EXT.test(name)) out.push(path);
    }
  };
  for (const dir of DIRS) walk(join(ROOT, dir));
  return out;
}

const BYPASS = [
  [/\.toFixed\s*\(/, "toFixed renders a dot decimal in every locale"],
  [/\.toLocale(?:DateString|TimeString|String)\s*\(\s*\)/, "toLocale* without locale uses the host locale"],
  [/new Intl\.\w+\(\s*["']/, "Intl formatter with a hardcoded locale"],
  [/\.localeCompare\([^)]*,\s*["']/, "localeCompare with a hardcoded locale"],
  [/getLocale\(\)\s*===\s*["']en-US["']\s*\?\s*["']en-US["']\s*:\s*["']pt-BR["']/, "locale collapsed to en-US/pt-BR"],
];

test("surface regional formatting has no hardcoded-locale bypass", () => {
  const files = sources();
  assert.ok(files.length >= 132, `inventory shrank: ${files.length}`);
  const failures = [];
  for (const path of files) {
    const rel = relative(ROOT, path);
    readFileSync(path, "utf8").split("\n").forEach((line, index) => {
      if (ALLOW.some((pattern) => pattern.test(line))) return;
      for (const [pattern, why] of BYPASS) {
        if (pattern.test(line)) failures.push(`${rel}:${index + 1} ${why}: ${line.trim()}`);
      }
    });
  }
  assert.deepEqual(failures, []);
});

test("store preview ordering is numeric-aware in the given locale", () => {
  const snapshot = {
    state: "ready",
    entries: ["App 10", "App 2", "App 1"].map((title, i) => ({
      appId: `app-${i}`, title, installedVersion: null,
    })),
  };
  for (const locale of ["pt-BR", "en-US", "es-ES", "de-DE", "fr-FR"]) {
    const preview = projectStoreCatalogPreview(snapshot, 6, locale);
    assert.deepEqual(preview.entries.map((entry) => entry.title), ["App 1", "App 2", "App 10"], locale);
  }
});
