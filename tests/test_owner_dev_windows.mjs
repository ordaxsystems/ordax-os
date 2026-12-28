import assert from "node:assert/strict";
import test from "node:test";
import {
  createFileOpener, createOwnerDevAppData, createOwnerDevWindows, createStreamedPreviews, createTidyFileSpace, mountFileOpening,
} from "../system/composition/native/owner-dev-windows.mjs";

const manifest = (appId, ...extensions) => ({
  schema: "ordax.file-association-manifest/1", appId, appVersion: "0.2.0", authority: "none", role: "viewer", extensions,
});
const settle = () => new Promise((resolve) => { setTimeout(resolve, 0); });

test("a file opens in the app made for it, and is remembered", async () => {
  const published = [];
  const recent = [];
  let ready = true;
  const opener = createFileOpener({
    appActivation: { publish: (value) => published.push(value) },
    recentFiles: { recordOpened: (path) => recent.push(path) },
    isAppAvailable: () => ready,
  });
  opener.learn(manifest("image-viewer", "jpg", "png"));
  opener.learn(manifest("media-player", "mp3", "mp4"));
  assert.equal(opener.wasUsed(), false);
  assert.equal(opener.open("/Downloads/Foto.JPG"), true);
  assert.equal(opener.open("/Downloads/filme.mkv"), true);
  assert.equal(opener.open("/Downloads/programa.zip"), false);
  ready = false;
  assert.equal(opener.open("/Downloads/Foto.JPG"), false);
  await settle();
  assert.deepEqual(published.map((value) => value.appId), ["image-viewer", "media-player"]);
  assert.deepEqual(recent, ["/Downloads/Foto.JPG", "/Downloads/filme.mkv"]);
  assert.equal(opener.wasUsed(), true);
});

test("the browser's own data and hidden folders never appear", async () => {
  const names = ["browser", "audio-state", ".Lixeira", "Documentos"];
  const space = createTidyFileSpace({
    schema: "x", list: (path) => ({ path, entries: names.map((name) => ({ name })) }), readTextFile: () => ({ path: "/a", text: "" }),
  });
  assert.equal(space.schema, "x");
  assert.deepEqual((await space.list("/")).entries.map(({ name }) => name), ["Documentos"]);
  assert.deepEqual((await space.list("/Documentos")).entries.map(({ name }) => name), ["browser", "audio-state", "Documentos"]);
  assert.deepEqual(await space.readTextFile("/a"), { path: "/a", text: "" });
});

function previews({ mime, size, plays = "maybe", mayPlay = () => true, ok = true }) {
  let notify;
  const view = { play() { view.played = true; return Promise.resolve(); }, addEventListener(name, run) { view[name] = run; }, src: "blob:x" };
  let shown = null;
  const windowRef = {
    MutationObserver: class { constructor(run) { notify = run; } observe() {} disconnect() {} },
    fetch: async (url, options) => {
      assert.equal(options.method, "HEAD");
      return { ok, status: 200, headers: new Map([["Content-Type", mime], ["Content-Length", String(size)]]) };
    },
  };
  const holder = {
    ownerDocument: { createElement: () => ({ canPlayType: () => plays }) },
    querySelector: () => (shown?.src.startsWith("blob:") ? shown : null),
  };
  const { fileSpace } = createStreamedPreviews(windowRef, holder, {}, { mayPlay });
  return { fileSpace, view, show() { shown = view; notify(); } };
}

test("a film is played from the disk, never copied into memory", async () => {
  const film = previews({ mime: "video/mp4", size: 4e9 });
  const preview = await film.fileSpace.readMediaPreview("/Downloads/férias 1.mp4");
  assert.equal(preview.bytes.byteLength, 1);
  film.show();
  assert.equal(film.view.src, "/__ordax/native/dev-file?path=%2FDownloads%2Ff%C3%A9rias%201.mp4");
  assert.notEqual(film.view.autoplay, true, "autoplay makes the engine copy the whole film first");
  film.view.loadedmetadata();
  assert.equal(film.view.played, true);

  const restored = previews({ mime: "audio/mpeg", size: 9, mayPlay: () => false });
  await restored.fileSpace.readMediaPreview("/a.mp3");
  restored.show();
  assert.equal(restored.view.loadedmetadata, undefined, "a window that came back by itself stays silent");
});

test("what cannot be shown is refused, so the app can say so", async () => {
  const mib = 1024 * 1024;
  await assert.rejects(previews({ mime: "application/pdf", size: 65 * mib }).fileSpace.readDocumentPreview("/a.pdf"));
  await assert.rejects(previews({ mime: "audio/ogg", size: 9, plays: "" }).fileSpace.readMediaPreview("/a.ogg"));
  await assert.rejects(previews({ mime: "image/png", size: 9, ok: false }).fileSpace.readImagePreview("/a.png"));
  assert.equal((await previews({ mime: "application/pdf", size: 63 * mib }).fileSpace.readDocumentPreview("/a.pdf")).bytes.byteLength, 1);
});

test("the second click opens what the first one chose, wherever it lands", () => {
  const listeners = {};
  let rows = [];
  const holder = {
    addEventListener: (name, run) => { listeners[name] = run; }, removeEventListener: (name) => { delete listeners[name]; },
    querySelectorAll: () => rows, querySelector: () => rows.find((row) => row.dataset.selected === "true") ?? null,
  };
  const opened = [];
  const release = mountFileOpening({ KeyboardEvent: class { constructor(_type, init) { this.key = init.key; } } }, holder, (path) => {
    opened.push(path);
    return path.endsWith(".jpg");
  });
  const row = (path, kind, selected = false) => {
    const node = { keys: [], dataset: { fileSelectPath: path, kind, selected: String(selected) },
      closest: (selector) => (selector.includes("data-file-select-path") ? node : null), dispatchEvent: (event) => node.keys.push(event.key) };
    return node;
  };
  const button = (name) => ({ closest: (selector) => (selector.includes(name) ? {} : null) });
  const click = (target, detail) => {
    let taken = false;
    listeners.click({ target, detail, preventDefault() { taken = true; }, stopPropagation() {} });
    return taken;
  };
  rows = [row("/a.jpg", "file"), row("/Imagens", "directory")];
  assert.equal(click(rows[0], 1), false);
  assert.equal(click(button("data-file-trash-selected"), 2), true, "the trash button slid under the pointer");
  assert.equal(click(button("data-file-trash-selected"), 3), true);
  assert.equal(click(button("data-file-trash-selected"), 1), false, "a new click is a click again");
  assert.equal(click(rows[1], 1), false);
  assert.equal(click(rows[1], 2), true);
  assert.deepEqual([opened, rows[1].keys], [["/a.jpg"], ["Enter"]]);
  rows = [row("/b.jpg", "file", true)];
  assert.equal(click(button("data-file-activate-selected"), 1), true);
  assert.equal(opened.at(-1), "/b.jpg");
  release();
  assert.deepEqual(listeners, {});
});

test("an app is read when its window opens and let go when it closes", async () => {
  const log = [];
  globalThis.__ownerDevWindowsLog = log;
  const base = `data:text/javascript,${encodeURIComponent(
    "export const componentRuntime={async mount(ports){globalThis.__ownerDevWindowsLog.push(ports);return{destroy(){globalThis.__ownerDevWindowsLog.push('closed')}}}};//")}`;
  let panel = null;
  const failures = [];
  const windows = createOwnerDevWindows({
    windowRef: { location: { origin: "http://127.0.0.1" } },
    root: { ownerDocument: { createElement: () => ({ remove() {} }) }, querySelector: () => panel },
    surface: { getAppTarget: () => "/a.txt" },
    appActivation: { publish() {}, subscribe: () => () => {} },
    opener: { open: () => false, wasUsed: () => false },
    textsFor: async () => "texts",
    onError: (id, _error, detail) => failures.push([id, detail?.failed]),
  });
  windows.add({ id: "calculator", base, context: {} });
  windows.sync();
  await settle();
  assert.equal(log.length, 0, "nothing is loaded before the window exists");
  panel = { replaceChildren() {} };
  windows.sync();
  windows.sync();
  await settle();
  await settle();
  assert.equal(log.length, 1);
  assert.equal(log[0].surfaceLifecycle.localization, "texts");
  const heard = [];
  log[0].appActivation.subscribe((value) => heard.push(value));
  assert.deepEqual(heard, [{ appId: "calculator", target: "/a.txt" }], "it learns what to open even though it started later");
  panel = null;
  windows.sync();
  assert.equal(log[1], "closed");

  windows.add({ id: "broken", base: "data:text/javascript,throw 1//", context: {} });
  panel = { replaceChildren() {} };
  windows.sync();
  await settle();
  await settle();
  assert.deepEqual(failures, [["broken", true]]);
  windows.destroy();
});

test("notes are kept in the drawer of the unsigned apps", async () => {
  const asked = [];
  const data = createOwnerDevAppData({
    btoa, atob,
    fetch: async (url, options) => {
      asked.push(url, JSON.parse(options.body).action);
      return new Response(JSON.stringify({ revision: 0, keys: [], bytesUsed: 0, quotaBytes: 9, maxKeys: 9 }));
    },
  }, "notes");
  assert.equal(data.identity.appId, "notes");
  assert.equal((await data.list()).revision, 0);
  assert.deepEqual(asked, ["/__ordax/native/dev-app-data/notes", "list"]);
});
