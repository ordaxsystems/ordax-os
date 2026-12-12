import assert from "node:assert/strict";
import test from "node:test";
import { readdirSync, readFileSync, statSync } from "node:fs";
import { join } from "node:path";
import { fileURLToPath } from "node:url";

const root = fileURLToPath(new URL("..", import.meta.url));

function sourceFiles(scope) {
  const files = [];
  const walk = (dir) => {
    for (const name of readdirSync(dir)) {
      const path = join(dir, name);
      if (statSync(path).isDirectory()) {
        if (!["node_modules", "fonts", "assets"].includes(name)) walk(path);
      } else if (/\.(mjs|js|tsx|ts)$/.test(name)) files.push(path);
    }
  };
  walk(join(root, scope));
  return files;
}

// Find in page has exactly one owner: the Internet host FindController
// behind ordax.browser-page-find-port/1, activated by the host Ctrl+F
// accelerator only while the Internet viewport is visible. The shared
// Surface DOM never intercepts Ctrl+F, so the Web host keeps the
// browser's native find and the Native Surface makes no find promise
// it cannot keep.
test("surface DOM has no ctrl+f owner and no scripted find", () => {
  const offenders = [];
  for (const scope of ["system/surface/ui", "system/surface/workspace"]) {
    for (const file of sourceFiles(scope)) {
      const text = readFileSync(file, "utf8");
      if (/window\.find\s*\(|CSS\.highlights|new Highlight\s*\(/.test(text)) {
        offenders.push(`${file}: scripted find`);
      }
      for (const line of text.split("\n")) {
        if (/(ctrlKey|metaKey)/.test(line)
          && /key(\.to(Locale)?LowerCase\(\))?\s*===?\s*["']f["']/.test(line)) {
          offenders.push(`${file}: ${line.trim()}`);
        }
      }
    }
  }
  assert.deepEqual(offenders, []);
});

test("host ctrl+f only focuses page find for a visible internet viewport", () => {
  const host = readFileSync(
    join(root, "system/surface/runtime/ordax_browser_host.py"), "utf8");
  assert.match(host, /\("<Primary>f", "focus-page-find", True\)/);
  assert.match(host,
    /if action == "focus-page-find" and not self\.viewport\["visible"\]:/);
});

// The Store presentation "/" shortcut focuses its search field; it is a
// plain-key shortcut and must never hijack modified combinations
// (Ctrl+/, Alt+/, Meta+/) or typing in a field.
test("store slash shortcut requires an unmodified key outside fields", () => {
  const app = readFileSync(join(root,
    "system/surface/workspace/components/store/presentation/app.js"), "utf8");
  const handler = app.split("\n").find(line => line.includes("e.key==='/'"));
  assert.ok(handler, "store slash handler exists");
  for (const guard of ["!e.ctrlKey", "!e.metaKey", "!e.altKey",
    "'INPUT','TEXTAREA','SELECT'", "$('confirmation').open"]) {
    assert.ok(handler.includes(guard), `slash handler keeps guard ${guard}`);
  }
});
