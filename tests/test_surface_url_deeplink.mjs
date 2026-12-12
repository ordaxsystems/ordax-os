import assert from "node:assert/strict";
import test from "node:test";
import { readFile, readdir } from "node:fs/promises";
import path from "node:path";
import { fileURLToPath } from "node:url";

import { parseStoreRouteHash } from "../system/surface/workspace/components/store/presentation/route.mjs";

const root = fileURLToPath(new URL("..", import.meta.url));
const options = {
  hasItem: (id) => ["notes", "media"].includes(id),
  sectionIds: ["discover", "apps", "updates"],
  collectionIds: ["daily", "create"],
};

test("forged or stale store deep links land on Discover with a canonical hash", () => {
  for (const hash of [
    "#item=nao-existe",
    "#bogus",
    "#collection=evil",
    "#content",
    "#%E0%A4%A",
    "#item=%3Cscript%3E",
    "#APPS",
    "#apps/extra",
    "#item=notes&x=1",
    "",
    "#",
    null,
    undefined,
  ]) {
    assert.deepEqual(
      parseStoreRouteHash(hash, options),
      { route: "discover", canonical: "#discover" },
      `hash ${String(hash)} must not open a route it does not name`,
    );
  }
});

test("valid store deep links keep their route and canonicalize encoding", () => {
  assert.deepEqual(parseStoreRouteHash("#apps", options), {
    route: "apps",
    canonical: "#apps",
  });
  assert.deepEqual(parseStoreRouteHash("#item=notes", options), {
    route: "detail",
    itemId: "notes",
    canonical: "#item=notes",
  });
  assert.deepEqual(parseStoreRouteHash("#item=%6Eotes", options), {
    route: "detail",
    itemId: "notes",
    canonical: "#item=notes",
  });
  assert.deepEqual(parseStoreRouteHash("#collection=daily", options), {
    route: "collection",
    collection: "daily",
    canonical: "#collection=daily",
  });
});

test("the store route owner normalizes the address instead of leaving a lying URL", async () => {
  const app = await readFile(
    path.join(root, "system/surface/workspace/components/store/presentation/app.js"),
    "utf8",
  );
  assert.match(app, /parseStoreRouteHash\(rawHash/);
  assert.match(app, /history\.replaceState\(\{ordaxStoreHistory:routeHistory\.current\(\)\.id\},'',parsed\.canonical\)/);
});

test("URL-reading owners in ui+workspace stay the inventoried set", async () => {
  const owners = new Set();
  const pattern = /location\.(hash|search|pathname|href)|URLSearchParams|hashchange|popstate|history\.(pushState|replaceState)/;
  async function walk(dir) {
    for (const entry of await readdir(dir, { withFileTypes: true })) {
      const full = path.join(dir, entry.name);
      if (entry.isDirectory()) await walk(full);
      else if (/\.(mjs|js|ts|tsx|jsx)$/.test(entry.name)) {
        const source = await readFile(full, "utf8");
        if (pattern.test(source)) owners.add(path.relative(root, full));
      }
    }
  }
  await walk(path.join(root, "system/surface/ui"));
  await walk(path.join(root, "system/surface/workspace"));
  assert.deepEqual([...owners].sort(), [
    "system/surface/workspace/components/store/presentation/app.js",
    "system/surface/workspace/components/store/presentation/history.mjs",
  ]);
});
