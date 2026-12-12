import test from "node:test";
import assert from "node:assert/strict";
import { readdir, readFile } from "node:fs/promises";
import { join } from "node:path";
import { fileURLToPath } from "node:url";

const SURFACE = fileURLToPath(new URL("../system/surface/", import.meta.url));

async function cssFiles(dir) {
  const out = [];
  for (const entry of await readdir(dir, { withFileTypes: true })) {
    const path = join(dir, entry.name);
    if (entry.isDirectory()) out.push(...await cssFiles(path));
    else if (entry.name.endsWith(".css")) out.push(path);
  }
  return out;
}

// The accessibility text scale (tokens.css) enlarges the root font size, so
// only rem/em text follows it. A px font-size/line-height/font shorthand is
// frozen at the standard size no matter what the user picked.
test("surface text sizes follow the accessibility text scale (no px font sizes)", async () => {
  const offenders = [];
  for (const file of await cssFiles(SURFACE)) {
    const css = await readFile(file, "utf8");
    for (const match of css.matchAll(/(?:^|[;{]\s*)(font-size|line-height|font)\s*:([^;}]+)/g)) {
      // Sole exception: the coarse-pointer field floor (virtual keyboard
      // rule) is a physical 16px auto-zoom threshold, so it stays in px and
      // must not shrink with a smaller root font size.
      if (match[2].trim() === "max(16px, 1em) !important") continue;
      if (/\dpx/.test(match[2])) offenders.push(`${file.slice(SURFACE.length)}: ${match[1]}:${match[2].trim()}`);
    }
  }
  assert.deepEqual(offenders, []);
});

test("text scale tokens enlarge the root font size", async () => {
  const tokens = await readFile(join(SURFACE, "ui", "tokens.css"), "utf8");
  assert.match(tokens, /html\[data-ordax-text-scale="large"\]\s*\{\s*font-size:\s*112\.5%;\s*\}/);
  assert.match(tokens, /html\[data-ordax-text-scale="extra-large"\]\s*\{\s*font-size:\s*125%;\s*\}/);
});
