import assert from "node:assert/strict";
import test from "node:test";
import { readdir, readFile } from "node:fs/promises";
import { join } from "node:path";
import { fileURLToPath } from "node:url";

const root = fileURLToPath(new URL("..", import.meta.url));

async function walk(dir, exts) {
  const out = [];
  for (const entry of await readdir(dir, { withFileTypes: true })) {
    const path = join(dir, entry.name);
    if (entry.isDirectory()) out.push(...(await walk(path, exts)));
    else if (exts.some((ext) => entry.name.endsWith(ext))) out.push(path);
  }
  return out;
}

async function surfaceFiles(exts) {
  return [
    ...(await walk(join(root, "system/surface/ui"), exts)),
    ...(await walk(join(root, "system/surface/workspace"), exts)),
  ];
}

test("text-transform inventory: uppercase eyebrows only, no capitalize/lowercase", async () => {
  let uppercase = 0;
  for (const file of await surfaceFiles([".css"])) {
    const css = await readFile(file, "utf8");
    for (const match of css.matchAll(/text-transform\s*:\s*([a-z-]+)/g)) {
      assert.ok(
        match[1] === "uppercase" || match[1] === "none",
        `${file}: unexpected text-transform ${match[1]}`,
      );
      if (match[1] === "uppercase") uppercase += 1;
    }
  }
  assert.equal(uppercase, 23, "new uppercase owner must be reviewed for user text");
});

test("literal modifiers cancel the eyebrow transform and tracking", async () => {
  const account = await readFile(join(root, "system/surface/ui/account.css"), "utf8");
  assert.match(
    account,
    /\.ordax-account-card-label\.ordax-account-card-label-literal\s*\{[^}]*letter-spacing:\s*0\.02em;[^}]*text-transform:\s*none;/,
  );
  const meridian = await readFile(
    join(root, "system/surface/workspace/components/central/meridian.css"),
    "utf8",
  );
  assert.match(
    meridian,
    /\.meridian-eyebrow>\.meridian-eyebrow-literal\s*\{[^}]*letter-spacing:\.02em;[^}]*text-transform:none;/,
  );
  // Static eyebrow copy keeps the designed uppercase.
  assert.match(account, /\.ordax-account-eyebrow,\s*\.ordax-account-card-label\s*\{[^}]*text-transform:\s*uppercase;/);
  assert.match(meridian, /\.meridian-eyebrow\s*\{[^}]*text-transform:uppercase;/);
});

test("user text and identifiers inside labels render literal", async () => {
  const account = await readFile(
    join(root, "system/surface/ui/account-overview-controls.mjs"),
    "utf8",
  );
  const repository = account.split("\n").find((line) => line.includes("repositoryFullName ??"));
  assert.ok(repository?.includes("ordax-account-card-label-literal"), repository);
  const conflict = account
    .split("\n")
    .find((line) => line.includes("account.memory.conflicts.item"));
  assert.ok(conflict?.includes("ordax-account-card-label-literal"), conflict);
  const home = await readFile(
    join(root, "system/surface/workspace/components/central/meridian-home.tsx"),
    "utf8",
  );
  assert.ok(
    home.includes(
      '<span className="meridian-eyebrow-literal">{authorized.activeSpace?isolateDisplayText(authorized.activeSpace.name)',
    ),
    "active Space name must be wrapped literal inside the eyebrow",
  );
});

test("README carries the text-transform rule", async () => {
  const readme = await readFile(join(root, "system/surface/README.md"), "utf8");
  assert.match(readme, /## Text-transform rule/);
  assert.match(readme, /meridian-eyebrow-literal/);
  assert.match(readme, /ordax-account-card-label-literal/);
});
