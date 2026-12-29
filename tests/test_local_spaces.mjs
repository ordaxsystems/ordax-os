import test from "node:test";
import assert from "node:assert/strict";
import { MAX_LOCAL_SPACES, createLocalSpaces, localSpacesPreference, parseLocalSpaces } from "../system/services/spaces/local-spaces.mjs";
import { createOwnerSpacesCatalog } from "../system/composition/native/owner-direct.mjs";
import { SPACES_PORT_SCHEMA, SPACES_SNAPSHOT_SCHEMA } from "../system/contracts/spaces.mjs";
import { MAX_PREFERENCE_STRING_LENGTH } from "../system/contracts/preference-store.mjs";

function bench({ refuse = null } = {}) {
  const kept = { text: "[]" };
  const folders = [];
  let count = 0;
  const spaces = createLocalSpaces({
    read: () => kept.text, write: (text) => { kept.text = localSpacesPreference.validate(text); }, reservedName: "Pessoal",
    ensureFolder: async (name) => { if (refuse) throw new Error(refuse); folders.push(name); },
    newId: () => `local-${String(++count).padStart(8, "0")}`,
  });
  return { spaces, folders, kept };
}

test("a Space is a name with a folder of its own, and it is still there next time", async () => {
  const { spaces, folders, kept } = bench();
  const seen = [];
  spaces.subscribe((list) => seen.push(list.length));
  const made = await spaces.create("  Clientes:  2027 ");
  assert.deepEqual([made.name, made.folder, folders], ["Clientes: 2027", "Clientes- 2027", ["Clientes- 2027"]]);
  assert.equal(spaces.folderOf(made.id), "/Clientes- 2027");
  assert.equal(spaces.folderOf("owner-local-personal"), "/");
  assert.deepEqual(parseLocalSpaces(kept.text), spaces.list());
  assert.deepEqual(seen, [1]);
});

test("renaming keeps the folder; removing only leaves the list", async () => {
  const { spaces } = bench();
  const made = await spaces.create("Trabalho");
  spaces.rename(made.id, "Escritório");
  assert.deepEqual(spaces.list(), [{ id: made.id, name: "Escritório", folder: "Trabalho" }]);
  const second = await spaces.create("Trabalho");
  assert.equal(second.folder, "Trabalho 2", "two Spaces never share a folder");
  spaces.remove(made.id);
  assert.deepEqual(spaces.list().map((space) => space.id), [second.id]);
});

test("without its folder no Space is made, and names never repeat", async () => {
  const blocked = bench({ refuse: "disk-full" });
  await assert.rejects(blocked.spaces.create("Estudo"), /disk-full/);
  assert.deepEqual(blocked.spaces.list(), []);
  const { spaces } = bench();
  await spaces.create("Estudo");
  for (const name of ["estudo", "PESSOAL"]) await assert.rejects(spaces.create(name), /space-name-taken/);
  for (const name of ["", "   ", "..", "x".repeat(41), "a\u0000b", 7]) await assert.rejects(spaces.create(name));
  for (let index = 1; index < MAX_LOCAL_SPACES; index += 1) await spaces.create(`Espaço ${index}`);
  await assert.rejects(spaces.create("Mais um"), /space-limit/);
});

test("the full list fits where it is kept, and damage never hides the good ones", () => {
  const full = Array.from({ length: MAX_LOCAL_SPACES }, (_, index) => ({
    id: `local-${"a".repeat(30)}${String(index).padStart(2, "0")}`, name: "x".repeat(38) + String(index).padStart(2, "0"), folder: "x".repeat(38) + String(index).padStart(2, "0"),
  }));
  const text = localSpacesPreference.validate(JSON.stringify(full));
  assert.ok(text.length < MAX_PREFERENCE_STRING_LENGTH, `${text.length}`);
  assert.equal(parseLocalSpaces(text).length, MAX_LOCAL_SPACES);
  assert.deepEqual(parseLocalSpaces("{"), []);
  assert.deepEqual(parseLocalSpaces(JSON.stringify([{ id: "local-00000001", name: "Bom", folder: "Bom" }, { id: "../x", name: "Ruim", folder: "Ruim" },
    { id: "local-00000002", name: "Ruim", folder: "../etc" }, null])).map((space) => space.name), ["Bom"]);
});

test("the catalog shows them beside the computer's own Space and follows changes; an account still wins", async () => {
  const { spaces: local } = bench();
  let account = { schema: SPACES_SNAPSHOT_SCHEMA, state: "unavailable", spaces: [] };
  const catalog = createOwnerSpacesCatalog({
    schema: SPACES_PORT_SCHEMA, getSnapshot: () => account, subscribe: () => () => {}, refresh: async () => account, reset() {}, dispose() {},
  }, "owner-1", local);
  const seen = [];
  const release = catalog.subscribe((snapshot) => seen.push(snapshot.spaces.map((space) => space.name)));
  await local.create("Trabalho");
  release();
  await local.create("Estudo");
  assert.deepEqual(seen, [["Pessoal"], ["Pessoal", "Trabalho"]]);
  account = { ...account, state: "ready", spaces: [{ schema: SPACES_PORT_SCHEMA, id: "a", name: "Conta", kind: "work", state: "active", ownerId: "u", profilePack: null }] };
  assert.deepEqual(catalog.getSnapshot().spaces.map((space) => space.name), ["Conta"]);
});
