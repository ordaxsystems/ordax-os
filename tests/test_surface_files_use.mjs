import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import test from "node:test";

import { createHomeContinuationPresentation } from "../system/surface/ui/home-continuation.mjs";

const recent = (name, openedAt) => ({ path: `/Documentos/${name}`, name, openedAt });
const project = (id, name, lastOpenedAt) => ({
  id, name, path: `/Documentos/${name}`, createdAt: 1, lastOpenedAt,
});

test("recent files fill every continuation slot when there are no projects", () => {
  const presentation = createHomeContinuationPresentation({
    recentFiles: {
      persistence: "device",
      entries: [recent("d.txt", 1), recent("b.txt", 3), recent("a.txt", 4), recent("c.txt", 2), recent("e.txt", 0)],
    },
  });
  assert.deepEqual(presentation.items.map((item) => item.title),
    ["a.txt", "b.txt", "c.txt", "d.txt"]);
});

test("continuation order is real activity across kinds, ties deterministic", () => {
  const presentation = createHomeContinuationPresentation({
    projects: { persistence: "device", projects: [project("project-1", "Antigo", 10)] },
    recentFiles: {
      persistence: "device",
      entries: [recent("novo.txt", 9999), recent("beta.txt", 50), recent("alfa.txt", 50)],
    },
  });
  assert.deepEqual(presentation.items.map((item) => item.title),
    ["novo.txt", "alfa.txt", "beta.txt", "Antigo"]);
  // Recent action stays honest: show in Files folder, never invent file open.
  assert.equal(presentation.items[0].target, "/Documentos");
  assert.equal(presentation.items[0].actionMessageId, "home.continuation.recentAction");
});

test("out-of-Date-range activity cannot crash the Home render", () => {
  const source = readFileSync(
    new URL("../system/surface/ui/home-continuation.mjs", import.meta.url), "utf8");
  // The guard is the Invalid Date check itself, not a range constant:
  // Date/Intl represent only +/-8.64e15 ms, so an out-of-range activity
  // yields NaN from getTime() and must render as unknown, never crash.
  assert.match(source, /Number\.isNaN\(date\.getTime\(\)\)/);
  assert.equal(Number.isNaN(new Date(Number.MAX_SAFE_INTEGER).getTime()), true);
  const presentation = createHomeContinuationPresentation({
    recentFiles: {
      persistence: "device",
      entries: [recent("x.txt", Number.MAX_SAFE_INTEGER)],
    },
  });
  assert.equal(presentation.items[0].title, "x.txt");
});
