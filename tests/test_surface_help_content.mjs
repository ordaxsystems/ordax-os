import test from "node:test";
import assert from "node:assert/strict";
import { readFile } from "node:fs/promises";

// Help content sweep: every help/support destination the Surface points at
// must exist, and the help center the account model declares must be
// reachable from the Surface account panel without promising a contact
// channel that is not connected.
const read = (path) => readFile(new URL(`../${path}`, import.meta.url), "utf8");

test("account panel portal links resolve to real portal sections, help included", async () => {
  const [primitives, portal] = await Promise.all([
    read("system/surface/workspace/components/central/primitives.tsx"),
    read("site/public/assets/account-portal.js"),
  ]);
  const portalSections = new Set(
    [...portal.matchAll(/\{ id: "([a-z-]+)", (?:navigationGroup|mobileOverflow)/g)]
      .map((match) => match[1]),
  );
  assert.ok(portalSections.has("suporte"), "portal help section exists");
  const linked = [
    ...[...primitives.matchAll(/id:'([a-z-]+)'/g)].map((match) => match[1]),
    ...[...primitives.matchAll(/accountManagementUrl\+'#([a-z-]+)'/g)].map((match) => match[1]),
  ];
  assert.ok(linked.length > 0, "account panel links portal sections");
  for (const id of linked) {
    assert.ok(portalSections.has(id), `dead portal link: #${id}`);
  }
  assert.ok(
    linked.includes("suporte"),
    "Central de ajuda is declared in the account model and served by the portal, but no Surface link reaches it",
  );
  // The support channel is not connected; the Surface copy must not promise it.
  assert.doesNotMatch(primitives, /fale com|atendimento|suporte prioritário|resposta em/i);
});

test("account model section SSOT names an owner and status for every section", async () => {
  const model = await read("system/surface/workspace/lib/account/model.ts");
  const sections = [...model.matchAll(/path: '\/([a-z-]*)'/g)].map((match) => match[1]);
  const owned = new Set(
    [...model.matchAll(/'\/([a-z-]*)': \{ ownerId:/g)].map((match) => match[1]),
  );
  assert.ok(sections.includes("suporte"), "help section declared");
  for (const section of sections) {
    assert.ok(owned.has(section), `section without service owner/status: /${section}`);
  }
});

test("legal and account destinations named by the Surface exist in the site routes", async () => {
  const [firstRun, routes] = await Promise.all([
    read("system/surface/ui/first-run.mjs"),
    read("site/contracts/site-routes.json"),
  ]);
  const routePaths = new Set(
    [...routes.matchAll(/"path": "([^"]+)"/g)].map((match) => match[1]),
  );
  const named = [...firstRun.matchAll(/https:\/\/ordax\.com\.br(\/[a-z-]+\/)/g)]
    .map((match) => match[1]);
  assert.ok(named.length >= 3, "first-run names account/legal destinations");
  for (const path of new Set(named)) {
    assert.ok(routePaths.has(path), `dead destination named by first-run: ${path}`);
  }
});
