import assert from "node:assert/strict";
import test from "node:test";
import { OWNER_APPS_TABS, mountOwnerAppsControls } from "../system/surface/ui/owner-apps-controls.mjs";

class FakeElement {
  constructor(doc, tag) {
    this.ownerDocument = doc; this.tagName = tag.toUpperCase();
    this.children = []; this.dataset = {}; this.listeners = new Map();
    this.attributes = new Map(); this.hidden = false; this.value = "";
    this.textContent = ""; this.className = ""; this.style = {};
  }
  append(...els) { for (const el of els) { el.parentNode = this; this.children.push(el); } }
  setAttribute(n, v) { this.attributes.set(n, String(v)); }
  getAttribute(n) { return this.attributes.get(n) ?? null; }
  addEventListener(n, fn) { this.listeners.set(n, [...(this.listeners.get(n) ?? []), fn]); }
  dispatch(n) { for (const fn of this.listeners.get(n) ?? []) fn({ target: this, preventDefault() {} }); }
  pause() { this.paused = true; }
  removeAttribute(n) { this.attributes.delete(n); if (n === "src") this.src = ""; }
  load() { this.loaded = true; }
}
const createDocument = () => {
  const doc = { createElement: (tag) => new FakeElement(doc, tag) };
  return doc;
};
function findAll(root, pred, found = []) {
  if (pred(root)) found.push(root);
  for (const c of root.children) findAll(c, pred, found);
  return found;
}
const settle = async () => { await Promise.resolve(); await new Promise((r) => setTimeout(r, 0)); };

test("tabs exist and switching shows panel, mail send reports queued honestly", async () => {
  const calls = [];
  const port = { call: async (action, fields) => {
    calls.push([action, fields]);
    if (action === "mail.list") return { messages: [] };
    if (action === "mail.send") return { delivered: false, reason: "smtp-not-configured-queued-locally" };
    if (action === "docs.list") return { documents: [] };
    return {};
  } };
  const mounted = mountOwnerAppsControls({ document: createDocument(), port });
  const tabs = findAll(mounted.element, (el) => el.dataset.appsTab);
  assert.deepEqual(tabs.map((t) => t.dataset.appsTab), OWNER_APPS_TABS.map(([id]) => id));
  await settle();
  const to = findAll(mounted.element, (el) => el.dataset.mailTo)[0];
  to.value = "a@b.c";
  findAll(mounted.element, (el) => el.dataset.mailSend)[0].dispatch("click");
  await settle();
  const status = findAll(mounted.element, (el) => el.dataset.appsStatus)[0];
  assert.match(status.textContent, /caixa de saída local/);
  tabs.find((t) => t.dataset.appsTab === "docs").dispatch("click");
  await settle();
  const docsPanel = findAll(mounted.element, (el) => el.dataset.appsPanel === "docs")[0];
  assert.equal(docsPanel.hidden, false);
  assert.ok(calls.some(([a]) => a === "docs.list"));
});

test("without port says unavailable instead of faking", async () => {
  const mounted = mountOwnerAppsControls({ document: createDocument(), port: null });
  await settle();
  const status = findAll(mounted.element, (el) => el.dataset.appsStatus)[0];
  assert.match(status.textContent, /indisponíveis/);
});

test("photos gallery renders a thumbnail per photo and thumb click opens the editor", async () => {
  const port = { call: async (action) => action === "photos.list"
    ? { items: [{ id: "1", name: "IMG_2041.jpg", path: "/state/ordax/media/IMG_2041.jpg", kind: "image" },
                { id: "2", name: "IMG_2042.jpg", path: "/state/ordax/media/IMG_2042.jpg", kind: "image" }] }
    : { messages: [] } };
  const mounted = mountOwnerAppsControls({ document: createDocument(), port });
  await settle();
  mounted.selectTab("photos");
  await settle();
  findAll(mounted.element, (el) => el.dataset.photosRefresh)[0].dispatch("click");
  await settle();
  const gallery = findAll(mounted.element, (el) => el.className === "ordax-apps-gallery")[0];
  const thumbs = findAll(gallery, (el) => el.dataset.photoThumb);
  assert.equal(thumbs.length, 2);
  assert.equal(thumbs[0].tagName, "IMG");
  assert.match(thumbs[0].src, /owner-apps-file/);
  assert.match(thumbs[0].src, /IMG_2041\.jpg/);
  assert.equal(thumbs[0].alt, "IMG_2041.jpg");
  thumbs[1].dispatch("click");
  await settle();
  const preview = findAll(mounted.element, (el) => el.dataset.photoPreview)[0];
  assert.ok(preview);
  assert.match(preview.src, /IMG_2042\.jpg/);
});

test("media play streams direct host url with Range, never a blob", async () => {
  const port = { call: async (action) => action === "media.list"
    ? { items: [
        { id: "1", name: "m.mp3", path: "/state/ordax/media/m.mp3", kind: "audio" },
        { id: "2", name: "f.mp4", path: "/state/ordax/media/f.mp4", kind: "video" },
      ] }
    : { messages: [] } };
  const mounted = mountOwnerAppsControls({ document: createDocument(), port });
  await settle();
  mounted.selectTab("media");
  await settle();
  const plays = findAll(mounted.element, (el) => el.dataset.mediaPlay);
  plays[0].dispatch("click");
  await settle();
  const first = findAll(mounted.element, (el) => el.dataset.mediaPlayer)[0];
  assert.equal(first.tagName, "AUDIO");
  // Direct URL the browser ranges into (206 seek); a blob: URL would mean
  // the whole file was downloaded into memory before playing.
  assert.match(first.src, /^\/__ordax\/native\/owner-apps-file\?path=/);
  assert.ok(!first.src.startsWith("blob:"));
  assert.equal(first.preload, "metadata");
  // Switching stops the previous player so its Range requests abort.
  plays[1].dispatch("click");
  await settle();
  assert.equal(first.paused, true);
  assert.equal(first.src, "");
  const second = findAll(mounted.element, (el) => el.dataset.mediaPlayer)[0];
  assert.equal(second.tagName, "VIDEO");
  assert.equal(second.playsInline, true);
  assert.equal(second.preload, "metadata");
  // A codec/host failure is named in the status, not silent dead controls.
  second.dispatch("error");
  await settle();
  const status = findAll(mounted.element, (el) => el.dataset.appsStatus)[0];
  assert.match(status.textContent, /Não foi possível tocar f\.mp4/);
});

test("every host dispatch action has a UI consumer (no orphan actions)", async () => {
  const { readFileSync } = await import("node:fs");
  const host = readFileSync(new URL(
    "../system/surface/runtime/owner_apps.py", import.meta.url), "utf8");
  const ui = readFileSync(new URL(
    "../system/surface/ui/owner-apps-controls.mjs", import.meta.url), "utf8");
  const routes = [...host.matchAll(/"([a-z]+\.[a-zA-Z]+)": lambda/g)].map((m) => m[1]);
  assert.ok(routes.length >= 20, routes.join(","));
  for (const action of routes) {
    assert.ok(ui.includes(`call("${action}"`), `orphan action: ${action}`);
  }
});

test("orphan actions wired: mail open/star/move/delete, chat delete, playlist, docs export/delete", async () => {
  const calls = [];
  const port = { call: async (action, fields) => {
    calls.push([action, fields]);
    switch (action) {
      case "mail.list": return { messages: [{ id: "m1", subject: "Oi", from: "a@b.c", preview: "p", read: false, starred: false }] };
      case "mail.get": return { message: { id: "m1", to: "x@y.z", subject: "Oi", body: "corpo", read: false } };
      case "chat.list": return { conversations: [{ id: "c1", title: "Casa", messageCount: 1, lastMessage: "oi" }] };
      case "media.list": return {
        items: [{ id: "i1", name: "m.mp3", path: "/state/m.mp3", kind: "audio" }],
        playlists: [{ id: "p1", name: "Favoritas", itemIds: ["i1"] }],
      };
      case "playlist.save": return { playlist: { id: "p2", name: fields.name, itemIds: fields.itemIds } };
      case "docs.list": return { documents: [{ id: "d1", title: "Nota", words: 2 }] };
      case "docs.get": return { document: { id: "d1", title: "Nota", body: "texto aqui" } };
      case "docs.export": return { filename: "Nota", format: fields.format, content: "# Nota" };
      default: return {};
    }
  } };
  const mounted = mountOwnerAppsControls({ document: createDocument(), port });
  const byData = (key) => findAll(mounted.element, (el) => el.dataset[key])[0];
  const click = async (el) => { el.dispatch("click"); await settle(); };
  await settle();
  // Mail: open fills compose + marks read; star; move to trash; delete is 2-click.
  await click(byData("mailOpen"));
  assert.equal(byData("mailBody").value, "corpo");
  assert.ok(calls.some(([a, f]) => a === "mail.update" && f.read === true));
  await click(byData("mailStar"));
  assert.ok(calls.some(([a, f]) => a === "mail.update" && f.starred === true));
  await click(byData("mailMove"));
  assert.ok(calls.some(([a, f]) => a === "mail.update" && f.folder === "trash"));
  await click(byData("mailDelete"));
  assert.ok(!calls.some(([a]) => a === "mail.delete"), "first click only arms");
  await click(byData("mailDelete"));
  assert.ok(calls.some(([a]) => a === "mail.delete"));
  // Chat delete.
  mounted.selectTab("chat"); await settle();
  await click(byData("chatDelete")); await click(byData("chatDelete"));
  assert.ok(calls.some(([a]) => a === "chat.delete"));
  // Playlist: select item, name, save; play existing; delete existing.
  mounted.selectTab("media"); await settle();
  await click(byData("playlistSelect"));
  byData("playlistName").value = "Nova";
  await click(byData("playlistSave"));
  assert.ok(calls.some(([a, f]) => a === "playlist.save"
    && f.name === "Nova" && f.itemIds.includes("i1")));
  await click(byData("playlistPlay"));
  assert.ok(byData("mediaPlayer"), "playlist play creates player");
  await click(byData("playlistDelete")); await click(byData("playlistDelete"));
  assert.ok(calls.some(([a]) => a === "playlist.delete"));
  // Docs: open, export md, delete.
  mounted.selectTab("docs"); await settle();
  await click(byData("docOpen"));
  const exportMd = findAll(mounted.element,
    (el) => el.dataset.docExport === "md")[0];
  await click(exportMd);
  assert.ok(calls.some(([a, f]) => a === "docs.export" && f.format === "md"));
  await click(byData("docDelete")); await click(byData("docDelete"));
  assert.ok(calls.some(([a]) => a === "docs.delete"));
});
