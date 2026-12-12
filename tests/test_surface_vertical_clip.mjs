import assert from "node:assert/strict";
import test from "node:test";
import { readFileSync, readdirSync, statSync } from "node:fs";
import { join, relative } from "node:path";
import { fileURLToPath } from "node:url";

// Vertical clip sweep: in a short window, content must scroll instead of
// being cut off with the primary action off-screen. jsdom has no layout,
// so this trap proves the resolved CSS rules; real rendering is CI.

const root = fileURLToPath(new URL("..", import.meta.url));

function cssFiles(dir, out = []) {
  for (const name of readdirSync(dir)) {
    const path = join(dir, name);
    if (statSync(path).isDirectory()) cssFiles(path, out);
    else if (name.endsWith(".css")) out.push(path);
  }
  return out;
}

function parseRules(css, file) {
  const text = css.replace(/\/\*[\s\S]*?\*\//g, "");
  const rules = [];
  (function scan(body) {
    let i = 0;
    while (i < body.length) {
      const open = body.indexOf("{", i);
      if (open === -1) break;
      const prelude = body.slice(i, open).trim();
      let depth = 1;
      let j = open + 1;
      while (j < body.length && depth > 0) {
        if (body[j] === "{") depth++;
        else if (body[j] === "}") depth--;
        j++;
      }
      const inner = body.slice(open + 1, j - 1);
      if (/^@(media|supports|layer|container)/.test(prelude)) scan(inner);
      else if (prelude && !prelude.startsWith("@")) {
        const decls = new Map();
        for (const part of inner.split(";")) {
          const idx = part.indexOf(":");
          if (idx === -1) continue;
          decls.set(
            part.slice(0, idx).trim().toLowerCase(),
            part.slice(idx + 1).trim().replace(/\s*!important$/, ""),
          );
        }
        for (const selector of prelude.split(",")) {
          rules.push({ file, selector: selector.trim(), decls });
        }
      }
      i = j;
    }
  })(text);
  return rules;
}

const rules = [
  ...cssFiles(join(root, "system/surface/ui")),
  ...cssFiles(join(root, "system/surface/workspace")),
].flatMap((file) => parseRules(readFileSync(file, "utf8"), relative(root, file)));

const find = (selector) => rules.filter((rule) => rule.selector === selector);
const decl = (selector, prop) =>
  find(selector).map((rule) => rule.decls.get(prop)).filter(Boolean);

test("local-session lock scrolls instead of clipping the unlock action", () => {
  assert.ok(
    decl(".ordax-local-session-lock", "overflow-y").includes("auto") ||
      decl(".ordax-local-session-lock", "overflow").includes("auto"),
    "lock container must scroll vertically in short windows",
  );
  assert.ok(
    !decl(".ordax-local-session-lock", "overflow").includes("hidden"),
    "lock container must not clip with overflow:hidden",
  );
  assert.ok(
    decl(".ordax-local-session-lock-card", "margin").includes("auto"),
    "lock card needs auto margins for safe centering when taller than the window",
  );
});

test("Radix dialog center/bottom placements cap height and scroll", () => {
  const source = readFileSync(
    join(root, "system/surface/workspace/components/ui/dialog.tsx"),
    "utf8",
  );
  for (const placement of ["bottom", "center"]) {
    const branch = source.match(
      new RegExp(`placement === "${placement}"[\\s\\S]*?"([^"]*)"`),
    );
    assert.ok(branch, `dialog ${placement} branch exists`);
    assert.match(branch[1], /max-h-\[calc\(100dvh-2rem\)\]/, placement);
    assert.match(branch[1], /overflow-y-auto/, placement);
  }
});

test("store presentation sidebar cannot stick taller than its container", () => {
  assert.ok(
    decl(".presentation-scroll .sidebar", "min-height").includes(
      "min(560px,100cqh)",
    ),
    "sidebar min-height must be capped by the container height",
  );
  assert.ok(
    decl(".presentation-scroll .sidebar", "overflow-y").includes("auto"),
    "sidebar content must scroll in short containers",
  );
});

test("lightbox image fits the padded viewport in short windows", () => {
  assert.ok(
    decl(".oi-lightbox img", "max-height").includes(
      "min(88dvh,calc(100dvh - 48px))",
    ),
  );
});

test("no full-viewport fixed layer clips variable content", () => {
  // Allowlist: boot screen (fixed composition, out of Surface scope) and
  // the display-scale root/body (the scaled canvas itself).
  const allowed = new Set([
    ".ordax-boot-screen",
    "html[data-ordax-display-scale] body",
    "html[data-ordax-display-scale] #ordax-root",
  ]);
  const offenders = rules.filter(
    (rule) =>
      rule.decls.get("position") === "fixed" &&
      rule.decls.get("inset") === "0" &&
      rule.decls.get("overflow") === "hidden" &&
      !allowed.has(rule.selector),
  );
  assert.deepEqual(
    offenders.map((rule) => `${rule.file} ${rule.selector}`),
    [],
  );
});

test("no sticky/fixed layer forces a tall uncapped min-height", () => {
  const offenders = rules.filter((rule) => {
    if (!["sticky", "fixed"].includes(rule.decls.get("position"))) return false;
    const match = (rule.decls.get("min-height") || "").match(/^([\d.]+)px$/);
    return match && parseFloat(match[1]) >= 400;
  });
  assert.deepEqual(
    offenders.map((rule) => `${rule.file} ${rule.selector}`),
    [],
  );
});
