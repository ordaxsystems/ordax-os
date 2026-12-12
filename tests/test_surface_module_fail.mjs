import assert from "node:assert/strict";
import { readFileSync, readdirSync, statSync } from "node:fs";
import { join } from "node:path";
import { test } from "node:test";
import vm from "node:vm";
import {
  SURFACE_BOOT_SOURCE_MESSAGES,
  SURFACE_BOOT_ENGLISH_MESSAGES,
  SURFACE_BOOT_SPANISH_MESSAGES,
  SURFACE_BOOT_GERMAN_MESSAGES,
  SURFACE_BOOT_FRENCH_MESSAGES,
} from "../system/services/i18n/catalog/boot.mjs";

const ROOT = new URL("..", import.meta.url).pathname;
const read = (rel) => readFileSync(join(ROOT, rel), "utf8");

const HOSTS = [
  { html: "system/composition/native/index.html", entry: 'src="./app-data-bootstrap.mjs"', alive: "system/composition/native/main.mjs" },
  { html: "system/composition/web/index.html", entry: 'src="./main.tsx"', alive: "system/composition/web/main.tsx" },
];

function watchdogBlock(html) {
  const match = html.match(/<script>\n([\s\S]*?__ordaxModuleAlive[\s\S]*?)<\/script>/);
  assert.ok(match, "inline module-failure watchdog present");
  const lines = match[1].split("\n").filter((line) => line.trim());
  const indent = Math.min(...lines.map((line) => line.match(/^ */)[0].length));
  return lines.map((line) => line.slice(indent)).join("\n");
}

test("both hosts carry the identical watchdog before the entry module", () => {
  const blocks = HOSTS.map(({ html, entry, alive }) => {
    const source = read(html);
    const block = watchdogBlock(source);
    assert.ok(source.indexOf(block.trim().slice(0, 40)) < source.indexOf(entry), `${html}: watchdog precedes entry module`);
    assert.ok(!/\bimport\b/.test(block), `${html}: watchdog has no imports`);
    assert.ok(read(alive).includes("__ordaxModuleAlive = true"), `${alive}: entry module stands the watchdog down`);
    return block;
  });
  assert.equal(blocks[0], blocks[1], "watchdog copies are identical");
});

test("watchdog failure copy is pinned to the canonical boot catalog", () => {
  const block = watchdogBlock(read(HOSTS[0].html));
  for (const catalog of [
    SURFACE_BOOT_SOURCE_MESSAGES,
    SURFACE_BOOT_ENGLISH_MESSAGES,
    SURFACE_BOOT_SPANISH_MESSAGES,
    SURFACE_BOOT_GERMAN_MESSAGES,
    SURFACE_BOOT_FRENCH_MESSAGES,
  ]) {
    assert.ok(block.includes(JSON.stringify(catalog["surface.boot.failed"])), catalog["surface.boot.failed"]);
  }
});

function runWatchdog({ alive = false } = {}) {
  const listeners = new Map();
  const status = { textContent: "OrdaX" };
  const card = { children: [], appendChild(node) { this.children.push(node); } };
  const boot = {
    dataset: { state: "loading" },
    hidden: false,
    removeAttribute() {},
    querySelector(selector) {
      if (selector === "[data-ordax-boot-status]") return status;
      if (selector === ".ordax-boot-screen-card") return card;
      return null;
    },
  };
  const timers = [];
  const sandbox = {
    document: {
      documentElement: { lang: "pt-BR" },
      getElementById: (id) => (id === "ordax-boot-screen" ? boot : null),
      createElement: () => ({ addEventListener() {} }),
    },
    window: {
      __ordaxModuleAlive: alive,
      addEventListener: (type, fn) => listeners.set(type, fn),
      removeEventListener: (type) => listeners.delete(type),
      location: { reload() {} },
    },
    MutationObserver: class { observe() {} disconnect() {} },
    setTimeout: (fn, ms) => { timers.push({ fn, ms }); return timers.length; },
    clearTimeout: () => {},
  };
  sandbox.window.window = sandbox.window;
  vm.runInNewContext(watchdogBlock(read(HOSTS[0].html)), sandbox);
  return { boot, status, card, listeners, timers };
}

test("entry module failure names the boot failure and offers retry", () => {
  const { boot, status, card, listeners } = runWatchdog();
  listeners.get("error")({ target: { tagName: "SCRIPT" } });
  assert.equal(boot.dataset.state, "error");
  assert.equal(status.textContent, SURFACE_BOOT_SOURCE_MESSAGES["surface.boot.failed"]);
  assert.equal(card.children.length, 1);
  assert.equal(card.children[0].textContent, "Tentar novamente");
});

test("watchdog stands down once the entry module is alive and on timeout progress", () => {
  const aliveRun = runWatchdog({ alive: true });
  aliveRun.listeners.get("error")({ message: "runtime error after imports" });
  assert.equal(aliveRun.boot.dataset.state, "loading");
  const hungRun = runWatchdog();
  assert.equal(hungRun.timers.at(-1).ms, 30000);
  hungRun.timers.at(-1).fn();
  assert.equal(hungRun.boot.dataset.state, "error");
});

test("dynamic import owners name failure instead of hanging silently", () => {
  const files = [];
  const walk = (dir) => {
    for (const entry of readdirSync(join(ROOT, dir))) {
      const rel = join(dir, entry);
      if (statSync(join(ROOT, rel)).isDirectory()) walk(rel);
      else if (/\.(mjs|js|ts|tsx)$/.test(entry)) files.push(rel);
    }
  };
  walk("system/surface/ui");
  walk("system/surface/workspace");
  walk("system/composition");
  const dynamicOwners = files.filter((rel) => /\bimport\s*\(/.test(read(rel)) && !read(rel).includes("import('react')") || rel.includes("store-preview"));
  assert.ok(dynamicOwners.length >= 8, `dynamic import owners inventoried: ${dynamicOwners.join(", ")}`);
  const preview = read("system/composition/web/store-preview/app.js");
  assert.ok(preview.includes("catch {"), "store preview dynamic import is caught");
  assert.ok(preview.includes("Não foi possível carregar a prévia da Loja."), "store preview names the failure");
  assert.ok(preview.includes("window.location.reload()"), "store preview offers a real retry");
});
