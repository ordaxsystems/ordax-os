import assert from "node:assert/strict";
import { readFile } from "node:fs/promises";
import test from "node:test";
import { dirname, resolve } from "node:path";
import { fileURLToPath } from "node:url";

import { createMemoryRuntime } from "../system/services/memory/runtime.mjs";
import { createMemoryReviewSession } from "../system/services/memory/review-session.mjs";
import { createMemoryReviewViewModel } from "../system/services/memory/review-view-model.mjs";

const ROOT = resolve(dirname(fileURLToPath(import.meta.url)), "..");

function setup(pageSize = 2) {
  const memory = createMemoryRuntime();
  let ordinal = 0;
  const session = createMemoryReviewSession({
    memoryPort: memory,
    idFactory: () => `id-${++ordinal}`,
    now: () => new Date(1_700_000_000_000 + ordinal * 1000),
  });
  const view = createMemoryReviewViewModel(session, { pageSize });
  return { memory, session, view };
}

test("creating under a filter or on a later page reveals the new item", async () => {
  const { session, view } = setup();
  await view.create("Aniversário da mãe em maio");
  await view.create("Comprar café preto");
  await view.create("Reunião com equipe");

  view.setQuery("xyzinexistente");
  assert.deepEqual(view.getSnapshot().items, []);
  await view.create("Segredo novo importante");
  let snapshot = view.getSnapshot();
  assert.equal(snapshot.query, "");
  assert.equal(snapshot.offset, 0);
  assert.equal(snapshot.persistenceState, "saved");
  assert.equal(snapshot.items[0].content, "Segredo novo importante");

  view.nextPage();
  assert.equal(view.getSnapshot().offset, 2);
  await view.create("Item novíssimo");
  snapshot = view.getSnapshot();
  assert.equal(snapshot.offset, 0);
  assert.equal(snapshot.items[0].content, "Item novíssimo");

  view.dispose();
  session.dispose();
});

test("memory search finds accented content when the query carries punctuation", async () => {
  const { memory, session, view } = setup(8);
  await view.create("Aniversário da mãe em maio");
  await view.create("Comprar café preto");

  for (const query of ["mae,", "(cafe)", "aniversario;", "«mae»"]) {
    view.setQuery(query);
    assert.equal(
      view.getSnapshot().items.length,
      1,
      `query ${query} should find exactly one item`,
    );
  }
  // Relevance ranking for context retrieval is unchanged: a partial token
  // match still ranks, it just never outranks a fuller match.
  const ranked = memory.search({
    ownerKind: "device",
    scopes: ["device"],
    query: "aniversario cafe",
    limit: 8,
  });
  assert.equal(ranked.length, 2);

  view.dispose();
  session.dispose();
});

test("empty create/edit is a field validation state, not a persistence failure", async () => {
  const source = await readFile(
    resolve(ROOT, "system/surface/ui/memory-review-controls.mjs"),
    "utf8",
  );
  const guards = source.match(/textarea\.value\.trim\(\)\.length === 0/g) ?? [];
  assert.equal(guards.length, 2, "create and save both guard empty content");
  assert.match(source, /setAttribute\("aria-invalid", "true"\)/);
  assert.match(source, /removeAttribute\?\.\("aria-invalid"\)/);
});
