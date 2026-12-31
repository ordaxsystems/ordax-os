import { APP_ACTIVATION_SCHEMA } from "../../contracts/app-activation.mjs";
import { FILE_SPACE_SCHEMA } from "../../contracts/file-space.mjs";
import { createNativeBoundAppDataPort } from "../../adapters/native/bound-app-data.mjs";
import { createFileOpenRegistry } from "../../services/files/file-open-registry.mjs";
import { mountDocumentView } from "./owner-document-view.mjs";
import { mountExternalDisks } from "./owner-external-disks.mjs";

const DATA_URL = "/__ordax/native/dev-app-data/";
const FILE_URL = "/__ordax/native/dev-file";
const ENGINE_ALSO_PLAYS = Object.freeze({ "media-player": ["avi", "mkv", "mov", "opus"] });
const ROW = "[data-file-select-path], [data-file-recent-path]";
const SYSTEM_FOLDERS = ["browser", "audio-state"];
const MIB = 1024 * 1024;
// The desktop shares this memory: a page or a photo the engine must hold whole
// has a ceiling. Sound and video are read in pieces and have none.
const HELD_WHOLE = [[/^image\//, 48 * MIB], [/^application\/pdf$/, 64 * MIB]];

/** Knows which app opens a file, and opens it there. */
export function createFileOpener({ appActivation, recentFiles, isAppAvailable, documents = null, onError = () => {} }) {
  const manifests = new Map();
  let registry = createFileOpenRegistry();
  let used = false;
  return Object.freeze({
    learn(manifest) {
      const extra = ENGINE_ALSO_PLAYS[manifest.appId] ?? [];
      manifests.set(manifest.appId, { ...manifest, extensions: [...manifest.extensions, ...extra].sort() });
      registry = createFileOpenRegistry({ manifests: [...manifests.values()], isAppAvailable });
    },
    /** True once the owner opened something: only then may a player start by itself. */
    wasUsed: () => used,
    open(path) {
      const { state, appId } = registry.resolve(path);
      if (state === "ready") {
        used = true;
        appActivation.publish({ appId, target: path });
      } else if (documents?.accepts(path)) {
        documents.open(path);
      } else return false;
      Promise.resolve().then(() => recentFiles?.recordOpened(path)).catch(onError);
      return true;
    },
  });
}

/**
 * The owner's folder also holds the browser's own data, cookies included, and
 * hidden folders. None of it is theirs to open, move or throw away by accident.
 * USB disks show up here only: search and backup never walk into them.
 */
export function createTidyFileSpace(fileSpace, extraFolders = () => []) {
  const tidy = (listing) => (!Array.isArray(listing?.entries) || typeof listing.path !== "string" ? listing
    : Object.freeze({ ...listing, entries: Object.freeze([
      ...(listing.path === "/" ? extraFolders() : []),
      ...listing.entries.filter(({ name }) =>
        !name.startsWith(".") && !(listing.path === "/" && SYSTEM_FOLDERS.includes(name))),
    ]) }));
  return Object.freeze(Object.fromEntries(Object.entries(fileSpace).map(([name, value]) => [
    name, typeof value === "function" ? async (...args) => tidy(await value(...args)) : value,
  ])));
}

/**
 * The viewers ask for the whole file as bytes and show a copy of them. Here they
 * get one byte, and the element they create is pointed at the file on the disk,
 * so a film costs the same memory as a song.
 */
export function createStreamedPreviews(windowRef, holder, fileSpace, { mayPlay }) {
  let source = "";
  const observer = new windowRef.MutationObserver(() => {
    const view = holder.querySelector("img[src^='blob:'], video[src^='blob:'], audio[src^='blob:'], embed[src^='blob:']");
    if (!view || !source) return;
    // play() once it is ready, never "autoplay": that makes the engine first copy
    // the whole film to /var/tmp, which on the stick is memory.
    if (view.play && mayPlay()) view.addEventListener("loadedmetadata", () => view.play().catch(() => {}), { once: true });
    view.src = source;
  });
  observer.observe(holder, { childList: true, subtree: true });
  const preview = async (path) => {
    const address = `${FILE_URL}?path=${encodeURIComponent(path)}`;
    const response = await windowRef.fetch(address, { method: "HEAD", cache: "no-store", credentials: "same-origin" });
    const mime = response.headers.get("Content-Type") ?? "";
    const size = Number(response.headers.get("Content-Length"));
    const limit = HELD_WHOLE.find(([kind]) => kind.test(mime))?.[1] ?? Infinity;
    // Refusing here makes the app say so, instead of showing a dead player.
    const playable = !/^(audio|video)\//.test(mime) || holder.ownerDocument.createElement("video").canPlayType(mime);
    if (!response.ok || !(size > 0) || size > limit || !playable) {
      throw new Error(`File cannot be shown: ${response.status}`);
    }
    source = address;
    return Object.freeze({ path, size, mime, bytes: new Uint8Array(1) });
  };
  return Object.freeze({
    fileSpace: Object.freeze({
      schema: FILE_SPACE_SCHEMA,
      list: fileSpace.list,
      readTextFile: fileSpace.readTextFile,
      readImagePreview: preview,
      readMediaPreview: preview,
      readDocumentPreview: preview,
    }),
    destroy: () => observer.disconnect(),
  });
}

/** Files selects with one click. Opening a file belongs to the app made for it. */
export function mountFileOpening(windowRef, holder, openFile) {
  const pathOf = (row) => row?.dataset.fileSelectPath ?? row?.dataset.fileRecentPath ?? null;
  const openRow = (row) => row?.dataset.kind === "file" && openFile(pathOf(row));
  const take = (event) => {
    event.preventDefault();
    event.stopPropagation();
  };
  const onKeyDown = (event) => {
    if (event.key === "Enter" && openRow(event.target.closest?.(ROW))) take(event);
  };
  // The first click selects, redraws the list and slides the buttons in, maybe
  // right under the pointer. The second one still means the file first pressed.
  let pressed = null;
  const onClick = (event) => {
    if (event.detail > 1 && pressed) {
      take(event);
      if (event.detail > 2) return;
      const row = [...holder.querySelectorAll(ROW)].find((candidate) => pathOf(candidate) === pressed);
      // A folder, or a file no viewer knows: the app already handles Enter.
      if (row && !openRow(row)) {
        row.dispatchEvent(new windowRef.KeyboardEvent("keydown", { key: "Enter", bubbles: true, cancelable: true }));
      }
      return;
    }
    pressed = pathOf(event.target.closest(ROW));
    if (event.target.closest("[data-file-activate-selected], [data-file-recent-open]")
        && openRow(holder.querySelector(`:is(${ROW})[data-selected="true"]`))) take(event);
  };
  holder.addEventListener("keydown", onKeyDown, true);
  holder.addEventListener("click", onClick, true);
  return () => {
    holder.removeEventListener("keydown", onKeyDown, true);
    holder.removeEventListener("click", onClick, true);
  };
}

/** An unsigned app gets a drawer of its own, never the signed apps' data. */
export function createOwnerDevAppData(windowRef, appId) {
  return createNativeBoundAppDataPort({
    windowRef: {
      fetch: (_signed, options) => windowRef.fetch(DATA_URL + appId, options),
      btoa: (value) => windowRef.btoa(value),
      atob: (value) => windowRef.atob(value),
    },
    // The adapter only knows signed addresses; the request above never uses it.
    endpoint: `/__ordax/native/app-data/${"owner-development-".padEnd(32, "0")}`,
    identity: { publisherId: "ordax-official", appId, ownerScope: "device" },
  });
}

/** On this screen references open over the note. They start closed, one click away. */
function giveNoteRoom(windowRef, holder) {
  const observer = new windowRef.MutationObserver(() => {
    // Only a note on screen has something there, and only then does the button work.
    const panel = holder.querySelector("[data-notes-references]:has(.ordax-notes-refs-content > *)");
    if (!panel) return;
    observer.disconnect();
    if (!panel.hidden && windowRef.innerWidth <= 1500) panel.querySelector(".ordax-notes-refs-close")?.click();
  });
  observer.observe(holder, { childList: true, subtree: true });
  return () => observer.disconnect();
}

/** What the owner just downloaded or captured shows up without pressing "Atualizar". */
function mountDownloadRefresh(windowRef, holder) {
  const onHostEvent = ({ detail }) => {
    const folder = detail?.type === "browser-download" && detail.status === "saved" ? "/Downloads"
      : detail?.type === "owner-screenshot" && detail.name ? "/Imagens" : null;
    if (folder && holder.querySelector("[data-file-space-path]")?.dataset.fileSpacePath === folder) {
      holder.querySelector("[data-file-refresh]")?.click();
    }
  };
  windowRef.addEventListener("ordax-browser-host", onHostEvent);
  return () => windowRef.removeEventListener("ordax-browser-host", onHostEvent);
}

/** The app starts after its window exists, so it is told what to open first. */
function createWindowActivation(appId, appActivation, surface) {
  return Object.freeze({
    schema: APP_ACTIVATION_SCHEMA,
    publish: appActivation.publish,
    subscribe(listener) {
      const release = appActivation.subscribe(listener);
      const target = surface.getAppTarget(appId);
      if (target && appId !== "files") listener({ appId, target });
      return release;
    },
  });
}

/**
 * Apps that live in one element of their own. Their code is read when the
 * window opens, and everything they hold is released when it closes.
 */
export function createOwnerDevWindows({ windowRef, root, surface, appActivation, opener, documents = null, textsFor, onError }) {
  const known = new Map();
  const open = new Map();

  const start = async (current, { id, base, texts, context }) => {
    const module = await import(new URL(`${base}src/runtime.mjs`, windowRef.location.origin).href);
    const localization = await textsFor({ base, texts });
    if (current.closed) return;
    const { holder, cleanups } = current;
    const ports = { ...context, appActivation: createWindowActivation(id, appActivation, surface) };
    if (ports.fileSpace && id !== "files") ports.fileSpace = createTidyFileSpace(ports.fileSpace);
    if (id === "files") {
      const disks = mountExternalDisks(windowRef, current.panel, {
        currentFolder: () => holder.querySelector("[data-file-space-path]")?.dataset.fileSpacePath,
        chosenItem: () => holder.querySelector('[data-file-select-path][data-selected="true"]')?.dataset.fileSelectPath,
        goTo: (target) => appActivation.publish({ appId: "files", target }),
        refresh: () => holder.querySelector("[data-file-refresh]")?.click(),
      });
      const choices = new windowRef.MutationObserver(disks.look);
      choices.observe(holder, { childList: true, subtree: true, attributeFilter: ["data-selected"] });
      cleanups.push(disks.destroy, () => choices.disconnect());
      if (documents) {
        const view = mountDocumentView(windowRef, current.panel, { unpack: disks.unpack, programs: documents.programs });
        cleanups.push(view.destroy, documents.attach(view));
      }
      ports.fileSpace = createTidyFileSpace(ports.fileSpace, disks.folders);
      cleanups.push(mountFileOpening(windowRef, holder, opener.open), mountDownloadRefresh(windowRef, holder));
    } else if (ports.fileSpace && id !== "notes") { // a note holds many small pictures, not one big file
      const previews = createStreamedPreviews(windowRef, holder, ports.fileSpace, { mayPlay: opener.wasUsed });
      cleanups.push(previews.destroy);
      ports.fileSpace = previews.fileSpace;
    }
    if (id === "notes") {
      // Notes looks for its own window by name, inside the element it is given.
      const frame = holder.ownerDocument.createElement("section");
      frame.dataset.windowId = id;
      const slot = holder.ownerDocument.createElement("div");
      slot.className = "ordax-app-extension";
      slot.dataset.appExtension = id;
      frame.append(slot);
      holder.append(frame);
      ports.appData = createOwnerDevAppData(windowRef, id);
      cleanups.push(giveNoteRoom(windowRef, holder));
    }
    const runtime = await module.componentRuntime.mount({
      root: holder, ...ports, surfaceLifecycle: Object.freeze({ ...surface, localization }),
    });
    if (current.closed) runtime.destroy();
    else cleanups.push(() => runtime.destroy());
  };
  const close = (id) => {
    const current = open.get(id);
    open.delete(id);
    current.closed = true;
    for (const cleanup of current.cleanups.splice(0).reverse()) {
      try { cleanup(); } catch (error) { onError(id, error); }
    }
    current.holder.remove();
  };

  return Object.freeze({
    add: (entry) => known.set(entry.id, entry),
    /** Called after every render: follows the windows the owner has open. */
    sync() {
      for (const [id, entry] of known) {
        const panel = root.querySelector(`[data-window-id="${id}"] [data-app-extension="${id}"]`);
        if (open.has(id) && open.get(id).panel !== panel) close(id);
        if (!panel || open.has(id)) continue;
        const holder = root.ownerDocument.createElement("div");
        holder.className = "ordax-owner-app";
        panel.replaceChildren(holder);
        const current = { panel, holder, cleanups: [], closed: false };
        open.set(id, current);
        start(current, entry).catch((error) => {
          if (current.closed) return;
          known.delete(id);
          close(id);
          onError(id, error, { failed: true });
        });
      }
    },
    destroy() {
      for (const id of [...open.keys()]) close(id);
      known.clear();
    },
  });
}
