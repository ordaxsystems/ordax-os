// Spaces of this computer, without an account: a name and a folder of its own.
// Removing one only takes it off the list; its folder and files stay.
export const LOCAL_SPACES_PREFERENCE_ID = "spaces.local";
export const MAX_LOCAL_SPACES = 16;
const MAX_NAME = 40;
const LOCAL_ID = /^local-[a-z0-9]{8,40}$/;

function cleanName(value) {
  if (typeof value !== "string") throw new TypeError("Space name must be text");
  const name = value.normalize("NFC").replace(/\s+/g, " ").trim();
  if (name === "" || Array.from(name).length > MAX_NAME || /[\p{Cc}\p{Cf}]/u.test(name)) {
    throw new TypeError("Space name is invalid");
  }
  return name;
}

function folderFor(name) {
  const folder = name.replace(/[\\/:*?"<>|]/g, "-").replace(/^\.+/, "").replace(/[. ]+$/, "").trim();
  if (folder === "") throw new TypeError("Space name has no usable folder name");
  return folder;
}

const same = (left, right) => left.localeCompare(right, undefined, { sensitivity: "accent" }) === 0;

/** Text kept in the preferences -> the list; anything damaged is dropped. */
export function parseLocalSpaces(text) {
  let stored;
  try { stored = JSON.parse(text); } catch { return Object.freeze([]); }
  if (!Array.isArray(stored)) return Object.freeze([]);
  const seen = new Set();
  const spaces = [];
  for (const item of stored.slice(0, MAX_LOCAL_SPACES)) {
    try {
      const name = cleanName(item?.name);
      if (!LOCAL_ID.test(item.id) || seen.has(item.id) || folderFor(item.folder) !== item.folder) continue;
      seen.add(item.id);
      spaces.push(Object.freeze({ id: item.id, name, folder: item.folder }));
    } catch { /* one damaged entry never hides the others */ }
  }
  return Object.freeze(spaces);
}

export const localSpacesPreference = Object.freeze({
  id: LOCAL_SPACES_PREFERENCE_ID, sectionId: "workspace", label: "Espaços",
  title: "Espaços deste computador", description: "Nome e pasta de cada Espaço criado sem conta.",
  defaultValue: "[]",
  validate(value) {
    if (typeof value !== "string") throw new TypeError("Local Spaces preference must be text");
    return JSON.stringify(parseLocalSpaces(value));
  },
});

/**
 * read()/write(text): where the list is kept. ensureFolder(name): makes the
 * folder, or leaves the one that is already there.
 */
export function createLocalSpaces({ read, write, ensureFolder, reservedName, newId = () => `local-${crypto.randomUUID().replaceAll("-", "")}` }) {
  let spaces = parseLocalSpaces(read());
  const listeners = new Set();
  const save = (next) => {
    write(JSON.stringify(next));
    spaces = Object.freeze(next.map((space) => Object.freeze(space)));
    for (const listener of [...listeners]) listener(spaces);
  };
  const free = (name, except = null) => {
    if (same(name, reservedName) || spaces.some((space) => space.id !== except && same(space.name, name))) {
      throw new Error("space-name-taken");
    }
    return name;
  };
  return Object.freeze({
    list: () => spaces,
    subscribe(listener) {
      listeners.add(listener);
      return () => listeners.delete(listener);
    },
    /** The folder comes first: a Space without a place would be only a label. */
    async create(value) {
      const name = free(cleanName(value));
      if (spaces.length >= MAX_LOCAL_SPACES) throw new Error("space-limit");
      // A renamed Space keeps its first folder, so the plain name may be in use.
      const used = (folder) => spaces.some((space) => same(space.folder, folder));
      let folder = folderFor(name);
      for (let number = 2; used(folder); number += 1) folder = `${folderFor(name)} ${number}`;
      await ensureFolder(folder);
      free(name);
      const space = { id: newId(), name, folder };
      save([...spaces, space]);
      return space;
    },
    rename(id, value) {
      const name = free(cleanName(value), id);
      if (!spaces.some((space) => space.id === id)) throw new Error("space-missing");
      save(spaces.map((space) => (space.id === id ? { ...space, name } : space)));
    },
    remove(id) {
      save(spaces.filter((space) => space.id !== id));
    },
    /** Path in Files; the computer's own Space is the whole folder. */
    folderOf(id) {
      const space = spaces.find((item) => item.id === id);
      return space ? `/${space.folder}` : "/";
    },
  });
}
