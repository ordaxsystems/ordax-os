import assert from "node:assert/strict";
import { readFileSync, readdirSync } from "node:fs";
import { join } from "node:path";
import { test } from "node:test";

const root = new URL("..", import.meta.url).pathname;
const read = (path) => readFileSync(join(root, path), "utf8");

function cssFiles(dir) {
  return readdirSync(join(root, dir), { withFileTypes: true }).flatMap((entry) => {
    const path = join(dir, entry.name);
    if (entry.isDirectory()) return cssFiles(path);
    return entry.name.endsWith(".css") ? [path] : [];
  });
}

function ruleBody(css, selector) {
  const escaped = selector.replace(/[.*+?^${}()|[\]\\]/g, "\\$&");
  const match = css.match(new RegExp(`${escaped}\\s*\\{([^}]*)\\}`));
  assert.ok(match, `missing rule ${selector}`);
  return match[1];
}

test("no Surface owner branches on orientation", () => {
  const files = [
    ...cssFiles("system/surface/ui"),
    ...cssFiles("system/surface/workspace"),
  ];
  assert.ok(files.length >= 30, `inventory too small: ${files.length}`);
  for (const file of files) {
    assert.doesNotMatch(read(file), /orientation\s*:/, file);
  }
});

test("full-screen centered overlays safe-center and scroll instead of clipping", () => {
  const owners = [
    ["system/surface/ui/local-session-lock.css", ".ordax-local-session-lock"],
    ["system/surface/ui/boot-screen.css", ".ordax-boot-screen"],
    ["system/surface/ui/first-run.css", ".ordax-first-run"],
  ];
  for (const [file, selector] of owners) {
    const body = ruleBody(read(file), selector);
    assert.match(body, /place-items:\s*safe center/, `${file} ${selector}`);
    assert.match(body, /overflow:\s*auto/, `${file} ${selector}`);
  }
});

test("lock and boot cards have a compact short-height form for landscape", () => {
  const lock = read("system/surface/ui/local-session-lock.css");
  assert.match(lock, /@media \(max-height: 520px\)/);
  const lockCompact = lock.slice(lock.indexOf("@media (max-height: 520px)"));
  assert.match(ruleBody(lockCompact, ".ordax-local-session-lock-card"), /gap:\s*\.625rem/);
  assert.match(ruleBody(lockCompact, ".ordax-local-session-lock"), /padding:\s*12px/);
  assert.match(ruleBody(lockCompact, ".ordax-local-session-lock .ordax-ring"), /display:\s*none/, "the ornament leaves first");

  const boot = read("system/surface/ui/boot-screen.css");
  assert.match(boot, /@media \(max-height: 420px\)/);
  const bootCompact = boot.slice(boot.indexOf("@media (max-height: 420px)"));
  assert.match(ruleBody(bootCompact, ".ordax-boot-screen-card"), /gap:\s*10px/);
});
