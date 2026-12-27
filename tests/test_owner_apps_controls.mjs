import assert from "node:assert/strict";
import test from "node:test";
import { OWNER_APPS_TABS, formatMediaTime, mountOwnerAppsControls, parseSheetCellText, parseSheetText, sheetRowsToText } from "../system/surface/ui/owner-apps-controls.mjs";

class FakeElement {
  constructor(doc, tag) {
    this.ownerDocument = doc; this.tagName = tag.toUpperCase();
    this.children = []; this.dataset = {}; this.listeners = new Map();
    this.attributes = new Map(); this.hidden = false; this.value = "";
    this.textContent = ""; this.className = ""; this.style = {};
    if ((tag === "audio" || tag === "video")
      && typeof FakeElement.playBehavior === "function") {
      this.play = FakeElement.playBehavior;
    }
    // HTMLMediaElement defaults: a fresh element is born loop off, at
    // normal speed, full volume, unmuted — the player tests exercise
    // exactly those defaults.
    if (tag === "audio" || tag === "video") {
      this.loop = false; this.playbackRate = 1; this.volume = 1; this.muted = false;
    }
    if (tag === "video") {
      this.requestPictureInPicture = async () => {
        doc.pictureInPictureElement = this;
        this.dispatch("enterpictureinpicture");
      };
    }
  }
  replaceChildren(...els) { this.children = []; this.append(...els); }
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
  const doc = { createElement: (tag) => new FakeElement(doc, tag), pictureInPictureElement: null };
  doc.exitPictureInPicture = async () => {
    const el = doc.pictureInPictureElement;
    doc.pictureInPictureElement = null;
    el?.dispatch("leavepictureinpicture");
  };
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

test("docs search field queries the host and reports the filtered count", async () => {
  const calls = [];
  const all = [
    { id: "a", title: "Reunião de sexta", words: 3 },
    { id: "b", title: "Lista de compras", words: 2 },
  ];
  const port = { call: async (action, fields) => {
    calls.push([action, fields]);
    if (action === "docs.list") {
      const q = (fields?.query ?? "").trim();
      return { total: all.length, documents: q ? all.filter((d) => d.id === "a") : all };
    }
    return {};
  } };
  const mounted = mountOwnerAppsControls({ document: createDocument(), port });
  await settle();
  const tabs = findAll(mounted.element, (el) => el.dataset.appsTab);
  tabs.find((t) => t.dataset.appsTab === "docs").dispatch("click");
  await settle();
  const search = findAll(mounted.element, (el) => el.dataset.docsSearch)[0];
  assert.ok(search, "docs panel has a search field");
  search.value = "reuniao";
  findAll(mounted.element, (el) => el.dataset.docsSearchButton)[0].dispatch("click");
  await settle();
  const listCalls = calls.filter(([a]) => a === "docs.list");
  assert.deepEqual(listCalls[listCalls.length - 1][1], { query: "reuniao" });
  const status = findAll(mounted.element, (el) => el.dataset.appsStatus)[0];
  assert.equal(status.textContent, "1 de 2 documentos");
  const opens = findAll(mounted.element, (el) => el.dataset.docOpen);
  assert.equal(opens.length, 1);
});

test("photos search requested during a slow listing re-runs instead of rendering the stale result", async () => {
  const pending = [];
  const port = { call: (action, fields) => {
    if (action === "mail.list") return Promise.resolve({ messages: [] });
    if (action === "photos.list") return new Promise((resolve) => pending.push({ fields, resolve }));
    return Promise.resolve({});
  } };
  const mounted = mountOwnerAppsControls({ document: createDocument(), port });
  await settle();
  const tabs = findAll(mounted.element, (el) => el.dataset.appsTab);
  tabs.find((t) => t.dataset.appsTab === "photos").dispatch("click");
  await settle();
  assert.equal(pending.length, 1);
  assert.deepEqual(pending[0].fields, { query: "" });
  const search = findAll(mounted.element, (el) => el.dataset.photosSearch)[0];
  search.value = "aniversario";
  findAll(mounted.element, (el) => el.dataset.photosSearchButton)[0].dispatch("click");
  await settle();
  // The stale listing resolves: its result must not render, and the
  // queued search must reach the host with the field's current query.
  pending[0].resolve({ total: 2, items: [{ id: "b", name: "praia.jpg", path: "/media/praia.jpg" }] });
  await settle();
  assert.equal(pending.length, 2);
  assert.deepEqual(pending[1].fields, { query: "aniversario" });
  assert.equal(findAll(mounted.element, (el) => el.dataset.photoOpen).length, 0);
  pending[1].resolve({ total: 2, items: [{ id: "a", name: "IMG_0001.jpg", path: "/media/Aniversário/IMG_0001.jpg" }] });
  await settle();
  const opens = findAll(mounted.element, (el) => el.dataset.photoOpen);
  assert.deepEqual(opens.map((o) => o.textContent), ["IMG_0001.jpg"]);
  const status = findAll(mounted.element, (el) => el.dataset.appsStatus)[0];
  assert.equal(status.textContent, "1 de 2 fotos");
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

// ---- união: mail-search ----
{
test("mail search field queries the host and reports the filtered count", async () => {
  const calls = [];
  const all = [
    { id: "a", subject: "Reunião de sexta", from: "joao@exemplo.com", preview: "pauta" },
    { id: "b", subject: "Lista de compras", from: "ana@exemplo.com", preview: "leite" },
  ];
  const port = { call: async (action, fields) => {
    calls.push([action, fields]);
    if (action === "mail.list") {
      const q = (fields?.query ?? "").trim();
      return { total: all.length, messages: q ? all.filter((m) => m.id === "a") : all };
    }
    return {};
  } };
  const mounted = mountOwnerAppsControls({ document: createDocument(), port });
  await settle();
  const search = findAll(mounted.element, (el) => el.dataset.mailSearch)[0];
  assert.ok(search, "mail panel has a search field");
  search.value = "reuniao";
  findAll(mounted.element, (el) => el.dataset.mailSearchButton)[0].dispatch("click");
  await settle();
  const listCalls = calls.filter(([a]) => a === "mail.list");
  assert.deepEqual(listCalls[listCalls.length - 1][1], { folder: "inbox", query: "reuniao" });
  const status = findAll(mounted.element, (el) => el.dataset.appsStatus)[0];
  assert.equal(status.textContent, "1 de 2 e-mails");
});
}

// ---- união: media-folder-search ----
{
test("media search finds a track by its album folder, never by absolute root parts", async () => {
  const port = { call: async (action) => {
    if (action === "media.list") {
      return { items: [
        { id: "1", name: "track01.mp3", folder: "Reunião de Família",
          path: "/state/ordax/media/Reunião de Família/track01.mp3", kind: "audio" },
        { id: "2", name: "aula.mp3", folder: "",
          path: "/state/ordax/media/aula.mp3", kind: "audio" },
      ] };
    }
    return { messages: [] };
  } };
  const mounted = mountOwnerAppsControls({ document: createDocument(), port });
  await settle();
  mounted.selectTab("media");
  await settle();
  const plays = () => findAll(mounted.element, (el) => el.dataset.mediaPlay);
  assert.equal(plays().length, 2);
  const search = findAll(mounted.element, (el) => el.dataset.mediaSearch)[0];
  // The file name is meaningless (track01); the meaning is the folder.
  search.value = "reuniao";
  search.dispatch("input");
  await settle();
  assert.equal(plays().length, 1);
  assert.equal(plays()[0].dataset.mediaPlay, "1");
  // Tokens may split across folder and name.
  search.value = "familia track01";
  search.dispatch("input");
  await settle();
  assert.equal(plays().length, 1);
  // Absolute root components are not a search field: they would match all.
  search.value = "ordax";
  search.dispatch("input");
  await settle();
  assert.equal(plays().length, 0);
});
}

// ---- união: photos-search ----
{
test("photos search field queries the host and reports the filtered count", async () => {
  const calls = [];
  const all = [
    { id: "a", name: "IMG_0001.jpg", path: "/media/Aniversário/IMG_0001.jpg" },
    { id: "b", name: "praia.jpg", path: "/media/praia.jpg" },
  ];
  const port = { call: async (action, fields) => {
    calls.push([action, fields]);
    if (action === "photos.list") {
      const q = (fields?.query ?? "").trim();
      return { total: all.length, items: q ? all.filter((i) => i.id === "a") : all };
    }
    return {};
  } };
  const mounted = mountOwnerAppsControls({ document: createDocument(), port });
  await settle();
  const tabs = findAll(mounted.element, (el) => el.dataset.appsTab);
  tabs.find((t) => t.dataset.appsTab === "photos").dispatch("click");
  await settle();
  const search = findAll(mounted.element, (el) => el.dataset.photosSearch)[0];
  assert.ok(search, "photos panel has a search field");
  search.value = "aniversario";
  findAll(mounted.element, (el) => el.dataset.photosSearchButton)[0].dispatch("click");
  await settle();
  const listCalls = calls.filter(([a]) => a === "photos.list");
  assert.deepEqual(listCalls[listCalls.length - 1][1], { query: "aniversario" });
  const status = findAll(mounted.element, (el) => el.dataset.appsStatus)[0];
  assert.equal(status.textContent, "1 de 2 fotos");
  const opens = findAll(mounted.element, (el) => el.dataset.photoOpen);
  assert.equal(opens.length, 1);
});
}

// ---- união: player-captions ----
{
test("video with paired sidecars gets track children and a cycling text button", async () => {
  const port = { call: async (action) => action === "media.list"
    ? { items: [{ id: "1", name: "aula.mp4", path: "/state/ordax/media/aula.mp4", kind: "video",
        captions: [
          { name: "aula.pt-BR.vtt", path: "/state/ordax/media/aula.pt-BR.vtt", language: "pt-BR", label: "pt-BR" },
          { name: "aula.en.vtt", path: "/state/ordax/media/aula.en.vtt", language: "en", label: "en" },
        ] }] }
    : { messages: [] } };
  const mounted = mountOwnerAppsControls({ document: createDocument(), port });
  await settle();
  mounted.selectTab("media");
  await settle();
  findAll(mounted.element, (el) => el.dataset.mediaPlay)[0].dispatch("click");
  await settle();
  const player = findAll(mounted.element, (el) => el.dataset.mediaPlayer)[0];
  assert.equal(player.tagName, "VIDEO");
  const tracks = player.children.filter((el) => el.tagName === "TRACK");
  assert.equal(tracks.length, 2);
  assert.equal(tracks[0].kind, "captions");
  assert.equal(tracks[0].srclang, "pt-BR");
  assert.match(tracks[0].src, /owner-apps-file/);
  const toggle = findAll(mounted.element, (el) => el.dataset.mediaVideoText)[0];
  assert.ok(toggle, "text toggle button exists");
  assert.equal(toggle.getAttribute("aria-pressed"), "false");
  for (const t of tracks) t.track = { mode: "disabled" };
  const status = findAll(mounted.element, (el) => el.dataset.appsStatus)[0];
  toggle.dispatch("click");
  assert.equal(tracks[0].track.mode, "showing");
  assert.equal(tracks[1].track.mode, "disabled");
  assert.equal(toggle.getAttribute("aria-pressed"), "true");
  assert.match(status.textContent, /Texto do vídeo ligado \(pt-BR\) para aula\.mp4/);
  toggle.dispatch("click");
  assert.equal(tracks[0].track.mode, "disabled");
  assert.equal(tracks[1].track.mode, "showing");
  toggle.dispatch("click");
  assert.equal(tracks[1].track.mode, "disabled");
  assert.equal(toggle.getAttribute("aria-pressed"), "false");
  assert.match(status.textContent, /Texto do vídeo desligado para aula\.mp4/);
});

test("video without paired sidecars offers no tracks and no text button", async () => {
  const port = { call: async (action) => action === "media.list"
    ? { items: [{ id: "1", name: "filme.mp4", path: "/state/ordax/media/filme.mp4", kind: "video" }] }
    : { messages: [] } };
  const mounted = mountOwnerAppsControls({ document: createDocument(), port });
  await settle();
  mounted.selectTab("media");
  await settle();
  findAll(mounted.element, (el) => el.dataset.mediaPlay)[0].dispatch("click");
  await settle();
  const player = findAll(mounted.element, (el) => el.dataset.mediaPlayer)[0];
  assert.equal(player.children.filter((el) => el.tagName === "TRACK").length, 0);
  assert.equal(findAll(mounted.element, (el) => el.dataset.mediaVideoText).length, 0);
});
}

// ---- união: player-duration ----
{
test("media duration readout and seek slider follow the element clock", async () => {
  const port = { call: async (action) => action === "media.list"
    ? { items: [{ id: "1", name: "aula.mp3", path: "/m/aula.mp3", kind: "audio" }] }
    : {} };
  const mounted = mountOwnerAppsControls({ document: createDocument(), port });
  await settle();
  mounted.selectTab("media");
  await settle();
  findAll(mounted.element, (el) => el.dataset.mediaPlay)[0].dispatch("click");
  await settle();
  const player = findAll(mounted.element, (el) => el.dataset.mediaPlayer)[0];
  const time = findAll(mounted.element, (el) => el.dataset.mediaTime)[0];
  const seek = findAll(mounted.element, (el) => el.dataset.mediaSeek)[0];
  assert.ok(time, "readout exists");
  assert.ok(seek, "seek slider exists");
  assert.equal(time.textContent, "0:00 / --:--");
  assert.equal(seek.disabled, true);
  player.duration = 245; player.currentTime = 0;
  player.dispatch("loadedmetadata");
  assert.equal(time.textContent, "0:00 / 4:05");
  assert.equal(seek.disabled, false);
  assert.equal(seek.max, "245");
  player.currentTime = 62;
  player.dispatch("timeupdate");
  assert.equal(time.textContent, "1:02 / 4:05");
  assert.equal(seek.value, "62");
  seek.value = "120";
  seek.dispatch("input");
  assert.equal(player.currentTime, 120);
  assert.equal(time.textContent, "2:00 / 4:05");
  seek.dispatch("change");
  player.currentTime = 121;
  player.dispatch("timeupdate");
  assert.equal(seek.value, "121");
});

test("media unknown duration stays --:-- with the seek slider disabled", async () => {
  const port = { call: async (action) => action === "media.list"
    ? { items: [{ id: "1", name: "live.mp3", path: "/m/live.mp3", kind: "audio" }] }
    : {} };
  const mounted = mountOwnerAppsControls({ document: createDocument(), port });
  await settle();
  mounted.selectTab("media");
  await settle();
  findAll(mounted.element, (el) => el.dataset.mediaPlay)[0].dispatch("click");
  await settle();
  const player = findAll(mounted.element, (el) => el.dataset.mediaPlayer)[0];
  const time = findAll(mounted.element, (el) => el.dataset.mediaTime)[0];
  const seek = findAll(mounted.element, (el) => el.dataset.mediaSeek)[0];
  player.duration = Number.NaN; player.currentTime = 30;
  player.dispatch("loadedmetadata");
  player.dispatch("timeupdate");
  assert.equal(time.textContent, "0:30 / --:--");
  assert.equal(seek.disabled, true);
  player.duration = Number.POSITIVE_INFINITY;
  player.dispatch("durationchange");
  assert.equal(time.textContent, "0:30 / --:--");
  assert.equal(seek.disabled, true);
});

test("formatMediaTime renders clock text and never invents a duration", () => {
  assert.equal(formatMediaTime(0), "0:00");
  assert.equal(formatMediaTime(65), "1:05");
  assert.equal(formatMediaTime(245.9), "4:05");
  assert.equal(formatMediaTime(3725), "1:02:05");
  assert.equal(formatMediaTime(Number.NaN), "--:--");
  assert.equal(formatMediaTime(Number.POSITIVE_INFINITY), "--:--");
  assert.equal(formatMediaTime(-3), "--:--");
  assert.equal(formatMediaTime(undefined), "--:--");
});
}

// ---- união: player-favorites ----
{
function memoryStorage() {
  const map = new Map();
  return {
    getItem: (k) => map.get(k) ?? null,
    setItem: (k, v) => map.set(k, String(v)),
    removeItem: (k) => map.delete(k),
  };
}
const mediaPort = (items) => ({ call: async (action) => action === "media.list" ? { items } : { messages: [] } });

test("media favorite toggle persists, renders favorites strip and survives remount", async () => {
  const storage = memoryStorage();
  const items = [
    { id: "a", name: "aula.mp3", path: "/m/aula.mp3", kind: "audio" },
    { id: "b", name: "filme.mp4", path: "/m/filme.mp4", kind: "video" },
  ];
  const port = mediaPort(items);
  const mounted = mountOwnerAppsControls({ document: createDocument(), port, storage });
  await settle();
  mounted.selectTab("media");
  await settle();
  assert.equal(findAll(mounted.element, (el) => el.dataset.mediaFavoritePlay).length, 0);
  const favButtons = findAll(mounted.element, (el) => el.dataset.mediaFavorite);
  assert.equal(favButtons.length, 2);
  assert.equal(favButtons[0].getAttribute("aria-pressed"), "false");
  favButtons[0].dispatch("click");
  await settle();
  assert.deepEqual(JSON.parse(storage.getItem("ordax.owner-media-favorites.v1")), ["a"]);
  const status = findAll(mounted.element, (el) => el.dataset.appsStatus)[0];
  assert.match(status.textContent, /adicionado aos favoritos/);
  assert.equal(favButtons[0].getAttribute("aria-pressed"), "true");
  const strip = findAll(mounted.element, (el) => el.dataset.mediaFavoritePlay);
  assert.equal(strip.length, 1);
  strip[0].dispatch("click");
  await settle();
  assert.ok(findAll(mounted.element, (el) => el.dataset.mediaPlayer)[0]);
  const remounted = mountOwnerAppsControls({ document: createDocument(), port, storage });
  await settle();
  remounted.selectTab("media");
  await settle();
  assert.equal(findAll(remounted.element, (el) => el.dataset.mediaFavoritePlay).length, 1);
  findAll(remounted.element, (el) => el.dataset.mediaFavorite)[0].dispatch("click");
  await settle();
  assert.deepEqual(JSON.parse(storage.getItem("ordax.owner-media-favorites.v1")), []);
  assert.equal(findAll(remounted.element, (el) => el.dataset.mediaFavoritePlay).length, 0);
  assert.match(findAll(remounted.element, (el) => el.dataset.appsStatus)[0].textContent, /removido dos favoritos/);
});

test("media favorites ignore ghost ids and corrupt storage", async () => {
  const storage = memoryStorage();
  storage.setItem("ordax.owner-media-favorites.v1", JSON.stringify(["ghost", "a", 42, "a"]));
  const port = mediaPort([{ id: "a", name: "a.mp3", path: "/m/a.mp3", kind: "audio" }]);
  const mounted = mountOwnerAppsControls({ document: createDocument(), port, storage });
  await settle();
  mounted.selectTab("media");
  await settle();
  const strip = findAll(mounted.element, (el) => el.dataset.mediaFavoritePlay);
  assert.equal(strip.length, 1);
  assert.equal(strip[0].dataset.mediaFavoritePlay, "a");
  const corrupt = memoryStorage();
  corrupt.setItem("ordax.owner-media-favorites.v1", "{not json");
  const mounted2 = mountOwnerAppsControls({ document: createDocument(), port, storage: corrupt });
  await settle();
  mounted2.selectTab("media");
  await settle();
  assert.equal(findAll(mounted2.element, (el) => el.dataset.mediaFavoritePlay).length, 0);
});
}

// ---- união: player-fullscreen ----
{
const createFullscreenDocument = () => {
  const doc = { listeners: new Map(), fullscreenElement: null, exitCalls: 0 };
  doc.createElement = (tag) => new FakeElement(doc, tag);
  doc.addEventListener = (n, fn) => doc.listeners.set(n,
    [...(doc.listeners.get(n) ?? []), fn]);
  doc.dispatch = (n) => { for (const fn of doc.listeners.get(n) ?? []) fn({ target: doc }); };
  doc.exitFullscreen = async () => { doc.exitCalls += 1; doc.fullscreenElement = null; };
  return doc;
};

test("media fullscreen button toggles the playing video via the element API", async () => {
  const port = { call: async (action) => action === "media.list"
    ? { items: [{ id: "1", name: "aula.mp4", path: "/state/ordax/media/aula.mp4", kind: "video" }] }
    : { messages: [] } };
  const doc = createFullscreenDocument();
  const mounted = mountOwnerAppsControls({ document: doc, port });
  await settle();
  mounted.selectTab("media");
  await settle();
  const fsButton = findAll(mounted.element, (el) => el.dataset.mediaFullscreen)[0];
  assert.equal(fsButton.hidden, true, "hidden until a video plays");
  findAll(mounted.element, (el) => el.dataset.mediaPlay)[0].dispatch("click");
  await settle();
  assert.equal(fsButton.hidden, false);
  const player = findAll(mounted.element, (el) => el.dataset.mediaPlayer)[0];
  let enterCalls = 0;
  player.requestFullscreen = async () => { enterCalls += 1; doc.fullscreenElement = player; };
  fsButton.dispatch("click");
  await settle();
  assert.equal(enterCalls, 1);
  doc.dispatch("fullscreenchange");
  await settle();
  assert.equal(fsButton.getAttribute("aria-pressed"), "true");
  const status = findAll(mounted.element, (el) => el.dataset.appsStatus)[0];
  assert.equal(status.textContent, "Tela cheia aberta para aula.mp4");
  fsButton.dispatch("click");
  await settle();
  assert.equal(doc.exitCalls, 1);
  doc.dispatch("fullscreenchange");
  await settle();
  assert.equal(fsButton.getAttribute("aria-pressed"), "false");
  assert.equal(status.textContent, "Tela cheia fechada para aula.mp4");
});

test("media fullscreen names an unavailable API and stays hidden for audio", async () => {
  const port = { call: async (action) => action === "media.list"
    ? { items: [
        { id: "1", name: "aula.mp4", path: "/state/ordax/media/aula.mp4", kind: "video" },
        { id: "2", name: "m.mp3", path: "/state/ordax/media/m.mp3", kind: "audio" },
      ] }
    : { messages: [] } };
  const mounted = mountOwnerAppsControls({ document: createDocument(), port });
  await settle();
  mounted.selectTab("media");
  await settle();
  const plays = findAll(mounted.element, (el) => el.dataset.mediaPlay);
  plays[0].dispatch("click");
  await settle();
  const fsButton = findAll(mounted.element, (el) => el.dataset.mediaFullscreen)[0];
  assert.equal(fsButton.hidden, false);
  // FakeElement has no requestFullscreen: the click must name it, not fake it.
  fsButton.dispatch("click");
  await settle();
  const status = findAll(mounted.element, (el) => el.dataset.appsStatus)[0];
  assert.equal(status.textContent, "Tela cheia indisponível neste aparelho.");
  assert.equal(fsButton.getAttribute("aria-pressed"), "false");
  plays[1].dispatch("click");
  await settle();
  assert.equal(fsButton.hidden, true, "audio has no picture to enlarge");
});
}

// ---- união: player-loop ----
{

const loopMediaPort = { call: async (action) => action === "media.list"
  ? { items: [
      { id: "1", name: "aula.mp3", path: "/m/aula.mp3", kind: "audio" },
      { id: "2", name: "filme.mp4", path: "/m/filme.mp4", kind: "video" },
    ] }
  : { messages: [] } };
const loopMemoryStorage = () => {
  const store = new Map();
  return { getItem: (k) => store.get(k) ?? null, setItem: (k, v) => store.set(k, String(v)) };
};
async function playLoopItem(mounted, index) {
  findAll(mounted.element, (el) => el.dataset.mediaPlay)[index].dispatch("click");
  await settle();
  return findAll(mounted.element, (el) => el.dataset.mediaPlayer)[0];
}
const loopToggleOf = (mounted) => findAll(mounted.element, (el) => el.dataset.mediaLoop)[0];

test("player loop toggle applies to the playing element and survives switching media items", async () => {
  const mounted = mountOwnerAppsControls({ document: createDocument(), port: loopMediaPort, storage: loopMemoryStorage() });
  await settle();
  mounted.selectTab("media");
  await settle();
  const toggle = loopToggleOf(mounted);
  assert.equal(toggle.getAttribute("aria-pressed"), "false");
  const first = await playLoopItem(mounted, 0);
  assert.equal(first.loop, false);
  // Flipping the toggle reaches the element already on screen.
  toggle.dispatch("click");
  assert.equal(toggle.getAttribute("aria-pressed"), "true");
  assert.equal(first.loop, true);
  const status = findAll(mounted.element, (el) => el.dataset.appsStatus)[0];
  assert.match(status.textContent, /Repetição ativada/);
  // A fresh element for the next item is born with the owner's choice.
  const second = await playLoopItem(mounted, 1);
  assert.equal(second.loop, true);
  toggle.dispatch("click");
  assert.equal(second.loop, false);
});

test("player loop persists across remounts; corrupt stored value falls back to loop off", async () => {
  const storage = loopMemoryStorage();
  const mounted = mountOwnerAppsControls({ document: createDocument(), port: loopMediaPort, storage });
  await settle();
  mounted.selectTab("media");
  await settle();
  loopToggleOf(mounted).dispatch("click");
  assert.equal(storage.getItem("ordax.owner-media-loop.v1"), JSON.stringify({ loop: true }));

  const remounted = mountOwnerAppsControls({ document: createDocument(), port: loopMediaPort, storage });
  await settle();
  remounted.selectTab("media");
  await settle();
  assert.equal(loopToggleOf(remounted).getAttribute("aria-pressed"), "true");
  assert.equal((await playLoopItem(remounted, 0)).loop, true);

  storage.setItem("ordax.owner-media-loop.v1", "{not json");
  const corrupt = mountOwnerAppsControls({ document: createDocument(), port: loopMediaPort, storage });
  await settle();
  corrupt.selectTab("media");
  await settle();
  assert.equal(loopToggleOf(corrupt).getAttribute("aria-pressed"), "false");
  assert.equal((await playLoopItem(corrupt, 0)).loop, false);

  storage.setItem("ordax.owner-media-loop.v1", JSON.stringify({ loop: "yes" }));
  const wrongType = mountOwnerAppsControls({ document: createDocument(), port: loopMediaPort, storage });
  await settle();
  wrongType.selectTab("media");
  await settle();
  assert.equal((await playLoopItem(wrongType, 0)).loop, false);
});
}

// ---- união: player-media-search ----
{
test("media search filters the library locally with accent folding, without refetching", async () => {
  let listCalls = 0;
  const port = { call: async (action) => {
    if (action === "media.list") {
      listCalls += 1;
      return { items: [
        { id: "1", name: "Música Acentuada.mp3", path: "/m/a.mp3", kind: "audio" },
        { id: "2", name: "aula-video.mp4", path: "/m/b.mp4", kind: "video" },
        { id: "3", name: "podcast.mp3", path: "/m/c.mp3", kind: "audio" },
      ] };
    }
    return { messages: [] };
  } };
  const mounted = mountOwnerAppsControls({ document: createDocument(), port });
  await settle();
  mounted.selectTab("media");
  await settle();
  const plays = () => findAll(mounted.element, (el) => el.dataset.mediaPlay);
  assert.equal(plays().length, 3);
  const search = findAll(mounted.element, (el) => el.dataset.mediaSearch)[0];
  assert.ok(search, "media panel has a search field");
  // Start playback, then narrow the list: the player must survive filtering.
  plays()[0].dispatch("click");
  await settle();
  search.value = "musica acentuada"; // no accents, lower case: folds to the accented name
  search.dispatch("input");
  await settle();
  assert.equal(plays().length, 1);
  assert.equal(plays()[0].dataset.mediaPlay, "1");
  assert.ok(findAll(mounted.element, (el) => el.dataset.mediaPlayer)[0], "player survives filtering");
  const status = findAll(mounted.element, (el) => el.dataset.appsStatus)[0];
  assert.match(status.textContent, /1 de 3/);
  // Token order does not matter; every token must hit.
  search.value = "mp3 musica";
  search.dispatch("input");
  await settle();
  assert.equal(plays().length, 1);
  // Clearing the query restores the whole library, still without a refetch.
  search.value = "";
  search.dispatch("input");
  await settle();
  assert.equal(plays().length, 3);
  assert.equal(listCalls, 1, "search is a local filter, never a refetch");
});

test("media search with no hits says so instead of showing the generic empty text", async () => {
  const port = { call: async (action) => action === "media.list"
    ? { items: [{ id: "1", name: "m.mp3", path: "/m/m.mp3", kind: "audio" }] }
    : { messages: [] } };
  const mounted = mountOwnerAppsControls({ document: createDocument(), port });
  await settle();
  mounted.selectTab("media");
  await settle();
  const search = findAll(mounted.element, (el) => el.dataset.mediaSearch)[0];
  search.value = "zzz";
  search.dispatch("input");
  await settle();
  assert.equal(findAll(mounted.element, (el) => el.dataset.mediaPlay).length, 0);
  const texts = findAll(mounted.element, () => true).map((el) => el.textContent);
  assert.ok(texts.includes("Nenhum arquivo encontrado para a busca."));
  const status = findAll(mounted.element, (el) => el.dataset.appsStatus)[0];
  assert.match(status.textContent, /0 de 1/);
});
}

// ---- união: player-media-sort ----
{
function memoryStorage() {
  const map = new Map();
  return {
    getItem: (k) => (map.has(k) ? map.get(k) : null),
    setItem: (k, v) => { map.set(k, String(v)); },
  };
}
// Scan order as the host delivers it (sorted by full path): deliberately
// neither displayed-name order, nor newest-first, nor largest-first.
const SORT_ITEMS = [
  { id: "z", name: "zebra.mp3", path: "/m/zebra.mp3", kind: "audio", size: 300, modifiedAt: 100 },
  { id: "a", name: "Água viva.mp3", path: "/m/agua.mp3", kind: "audio", size: 900, modifiedAt: 300 },
  { id: "m", name: "meio.mp4", path: "/m/meio.mp4", kind: "video", size: 100, modifiedAt: 200 },
];
const sortPort = (calls) => ({ call: async (action) => {
  calls?.push(action);
  return action === "media.list" ? { items: SORT_ITEMS } : { messages: [] };
} });
const mediaOrder = (root) => findAll(root, (el) => el.dataset.mediaPlay).map((b) => b.dataset.mediaPlay);
const sortButton = (root, key) => findAll(root, (el) => el.dataset.mediaSort === key)[0];

test("media sort orders by name, date and size, toggles direction, never re-asks the host", async () => {
  const calls = [];
  const mounted = mountOwnerAppsControls({ document: createDocument(), port: sortPort(calls), storage: memoryStorage() });
  await settle();
  mounted.selectTab("media");
  await settle();
  assert.deepEqual(mediaOrder(mounted.element), ["z", "a", "m"], "no criterion keeps scan order");
  sortButton(mounted.element, "name").dispatch("click");
  await settle();
  assert.deepEqual(mediaOrder(mounted.element), ["a", "m", "z"], "name A→Z, accent-insensitive");
  const status = findAll(mounted.element, (el) => el.dataset.appsStatus)[0];
  assert.match(status.textContent, /ordenada por nome/);
  assert.equal(sortButton(mounted.element, "name").getAttribute("aria-pressed"), "true");
  assert.equal(sortButton(mounted.element, "size").getAttribute("aria-pressed"), "false");
  sortButton(mounted.element, "name").dispatch("click");
  await settle();
  assert.deepEqual(mediaOrder(mounted.element), ["z", "m", "a"], "second click reverses");
  sortButton(mounted.element, "recent").dispatch("click");
  await settle();
  assert.deepEqual(mediaOrder(mounted.element), ["a", "m", "z"], "newest first");
  sortButton(mounted.element, "size").dispatch("click");
  await settle();
  assert.deepEqual(mediaOrder(mounted.element), ["a", "z", "m"], "largest first");
  assert.equal(calls.filter((a) => a === "media.list").length, 1, "sorting is local, host asked once");
});

test("media sort persists across remounts and corrupt storage falls back to scan order", async () => {
  const storage = memoryStorage();
  const first = mountOwnerAppsControls({ document: createDocument(), port: sortPort(), storage });
  await settle();
  first.selectTab("media");
  await settle();
  sortButton(first.element, "recent").dispatch("click");
  await settle();
  assert.deepEqual(JSON.parse(storage.getItem("ordax.owner-media-sort.v1")), { key: "recent", direction: 1 });
  const remounted = mountOwnerAppsControls({ document: createDocument(), port: sortPort(), storage });
  await settle();
  remounted.selectTab("media");
  await settle();
  assert.deepEqual(mediaOrder(remounted.element), ["a", "m", "z"], "persisted criterion applies on remount");
  const corrupt = memoryStorage();
  corrupt.setItem("ordax.owner-media-sort.v1", "{not json");
  const mounted2 = mountOwnerAppsControls({ document: createDocument(), port: sortPort(), storage: corrupt });
  await settle();
  mounted2.selectTab("media");
  await settle();
  assert.deepEqual(mediaOrder(mounted2.element), ["z", "a", "m"], "corrupt preference falls back to scan order");
});
}

// ---- união: player-pip ----
{
test("video play offers the floating window toggle and entering/leaving is named", async () => {
  const doc = createDocument();
  const port = { call: async (action) => action === "media.list"
    ? { items: [{ id: "v1", name: "aula.mp4", path: "/state/ordax/media/aula.mp4", kind: "video" }] }
    : { messages: [] } };
  const mounted = mountOwnerAppsControls({ document: doc, port });
  await settle();
  mounted.selectTab("media");
  await settle();
  const pip = findAll(mounted.element, (el) => el.dataset.mediaPip)[0];
  assert.equal(pip.hidden, true, "toggle stays hidden until a video plays");
  findAll(mounted.element, (el) => el.dataset.mediaPlay)[0].dispatch("click");
  await settle();
  const player = findAll(mounted.element, (el) => el.dataset.mediaPlayer)[0];
  assert.equal(player.tagName, "VIDEO");
  assert.equal(pip.hidden, false);
  assert.equal(pip.getAttribute("aria-pressed"), "false");
  pip.dispatch("click");
  await settle();
  const status = findAll(mounted.element, (el) => el.dataset.appsStatus)[0];
  assert.equal(doc.pictureInPictureElement, player);
  assert.equal(pip.getAttribute("aria-pressed"), "true");
  assert.match(status.textContent, /Janela flutuante aberta para aula\.mp4/);
  pip.dispatch("click");
  await settle();
  assert.equal(doc.pictureInPictureElement, null);
  assert.equal(pip.getAttribute("aria-pressed"), "false");
  assert.match(status.textContent, /Janela flutuante fechada/);
});

test("floating window failure is named and audio never offers the toggle", async () => {
  const doc = createDocument();
  const port = { call: async (action) => action === "media.list"
    ? { items: [
      { id: "a1", name: "m.mp3", path: "/state/ordax/media/m.mp3", kind: "audio" },
      { id: "v1", name: "aula.mp4", path: "/state/ordax/media/aula.mp4", kind: "video" },
    ] }
    : { messages: [] } };
  const mounted = mountOwnerAppsControls({ document: doc, port });
  await settle();
  mounted.selectTab("media");
  await settle();
  const pip = findAll(mounted.element, (el) => el.dataset.mediaPip)[0];
  const status = findAll(mounted.element, (el) => el.dataset.appsStatus)[0];
  findAll(mounted.element, (el) => el.dataset.mediaPlay)[0].dispatch("click");
  await settle();
  assert.equal(pip.hidden, true, "audio has no floating window to offer");
  findAll(mounted.element, (el) => el.dataset.mediaPlay)[1].dispatch("click");
  await settle();
  assert.equal(pip.hidden, false);
  const player = findAll(mounted.element, (el) => el.dataset.mediaPlayer)[0];
  player.requestPictureInPicture = async () => { throw new Error("metadata not ready"); };
  pip.dispatch("click");
  await settle();
  assert.match(status.textContent, /Não foi possível abrir a janela flutuante de aula\.mp4/);
  assert.equal(doc.pictureInPictureElement, null);
  delete player.requestPictureInPicture;
  pip.dispatch("click");
  await settle();
  assert.match(status.textContent, /Janela flutuante indisponível neste navegador/);
});
}

// ---- união: player-playback-error ----
{
const mediaPort = (items) => ({
  call: async (action) => action === "media.list" ? { items } : { messages: [] },
});
const statusOf = (mounted) =>
  findAll(mounted.element, (el) => el.dataset.appsStatus)[0];
async function openMedia(mounted) {
  await settle();
  mounted.selectTab("media");
  await settle();
}

test("media play failure is reported instead of claiming playing", async () => {
  FakeElement.playBehavior = () => Promise.reject(new Error("NotSupportedError"));
  try {
    const mounted = mountOwnerAppsControls({
      document: createDocument(),
      port: mediaPort([{ id: "1", name: "corrompido.mp3", path: "/state/ordax/media/corrompido.mp3", kind: "audio" }]),
    });
    await openMedia(mounted);
    findAll(mounted.element, (el) => el.dataset.mediaPlay)[0].dispatch("click");
    await settle();
    // The play() promise rejected: the status must name the failure,
    // never claim the track is playing.
    assert.match(statusOf(mounted).textContent, /Não foi possível tocar corrompido\.mp3/);
  } finally { FakeElement.playBehavior = null; }
});

test("media element error event reports the failure by name", async () => {
  FakeElement.playBehavior = () => new Promise(() => {});
  try {
    const mounted = mountOwnerAppsControls({
      document: createDocument(),
      port: mediaPort([{ id: "1", name: "sumido.mp3", path: "/state/ordax/media/sumido.mp3", kind: "audio" }]),
    });
    await openMedia(mounted);
    findAll(mounted.element, (el) => el.dataset.mediaPlay)[0].dispatch("click");
    await settle();
    const player = findAll(mounted.element, (el) => el.dataset.mediaPlayer)[0];
    player.dispatch("error");
    await settle();
    assert.match(statusOf(mounted).textContent, /Não foi possível tocar sumido\.mp3/);
  } finally { FakeElement.playBehavior = null; }
});

test("media play success claims playing only after playback starts", async () => {
  let resolvePlay;
  FakeElement.playBehavior = () => new Promise((resolve) => { resolvePlay = resolve; });
  try {
    const mounted = mountOwnerAppsControls({
      document: createDocument(),
      port: mediaPort([{ id: "1", name: "ok.mp3", path: "/state/ordax/media/ok.mp3", kind: "audio" }]),
    });
    await openMedia(mounted);
    findAll(mounted.element, (el) => el.dataset.mediaPlay)[0].dispatch("click");
    await settle();
    assert.doesNotMatch(statusOf(mounted).textContent, /Tocando ok\.mp3/);
    resolvePlay();
    await settle();
    assert.match(statusOf(mounted).textContent, /Tocando ok\.mp3/);
  } finally { FakeElement.playBehavior = null; }
});

test("a replaced player's late failure does not overwrite the new track status", async () => {
  let rejectStale;
  FakeElement.playBehavior = function () {
    if (String(this.src).includes("velha")) {
      return new Promise((_, reject) => { rejectStale = reject; });
    }
    return Promise.resolve();
  };
  try {
    const mounted = mountOwnerAppsControls({
      document: createDocument(),
      port: mediaPort([
        { id: "1", name: "velha.mp3", path: "/state/ordax/media/velha.mp3", kind: "audio" },
        { id: "2", name: "nova.mp3", path: "/state/ordax/media/nova.mp3", kind: "audio" },
      ]),
    });
    await openMedia(mounted);
    const plays = findAll(mounted.element, (el) => el.dataset.mediaPlay);
    plays[0].dispatch("click");
    await settle();
    const stalePlayer = findAll(mounted.element, (el) => el.dataset.mediaPlayer)[0];
    plays[1].dispatch("click");
    await settle();
    assert.match(statusOf(mounted).textContent, /Tocando nova\.mp3/);
    rejectStale(new Error("AbortError"));
    stalePlayer.dispatch("error");
    await settle();
    assert.match(statusOf(mounted).textContent, /Tocando nova\.mp3/);
  } finally { FakeElement.playBehavior = null; }
});
}

// ---- união: player-rate ----
{

const rateMediaPort = { call: async (action) => action === "media.list"
  ? { items: [
      { id: "1", name: "aula.mp3", path: "/m/aula.mp3", kind: "audio" },
      { id: "2", name: "filme.mp4", path: "/m/filme.mp4", kind: "video" },
    ] }
  : { messages: [] } };
const rateMemoryStorage = () => {
  const store = new Map();
  return { getItem: (k) => store.get(k) ?? null, setItem: (k, v) => store.set(k, String(v)) };
};
async function playRateItem(mounted, index) {
  findAll(mounted.element, (el) => el.dataset.mediaPlay)[index].dispatch("click");
  await settle();
  return findAll(mounted.element, (el) => el.dataset.mediaPlayer)[0];
}

test("player playback rate survives switching media items", async () => {
  const mounted = mountOwnerAppsControls({ document: createDocument(), port: rateMediaPort, storage: rateMemoryStorage() });
  await settle();
  mounted.selectTab("media");
  await settle();
  const first = await playRateItem(mounted, 0);
  first.playbackRate = 1.75;
  first.dispatch("ratechange");
  const second = await playRateItem(mounted, 1);
  assert.equal(second.playbackRate, 1.75);
});

test("player playback rate persists across remounts; corrupt or out-of-range stored value never reaches the element", async () => {
  const storage = rateMemoryStorage();
  const mounted = mountOwnerAppsControls({ document: createDocument(), port: rateMediaPort, storage });
  await settle();
  mounted.selectTab("media");
  await settle();
  const first = await playRateItem(mounted, 0);
  first.playbackRate = 0.5;
  first.dispatch("ratechange");
  const remounted = mountOwnerAppsControls({ document: createDocument(), port: rateMediaPort, storage });
  await settle();
  remounted.selectTab("media");
  await settle();
  const again = await playRateItem(remounted, 0);
  assert.equal(again.playbackRate, 0.5);

  storage.setItem("ordax.owner-media-rate.v1", "{not json");
  const corrupt = mountOwnerAppsControls({ document: createDocument(), port: rateMediaPort, storage });
  await settle();
  corrupt.selectTab("media");
  await settle();
  assert.equal((await playRateItem(corrupt, 0)).playbackRate, 1);

  storage.setItem("ordax.owner-media-rate.v1", JSON.stringify({ rate: 0 }));
  const zero = mountOwnerAppsControls({ document: createDocument(), port: rateMediaPort, storage });
  await settle();
  zero.selectTab("media");
  await settle();
  assert.equal((await playRateItem(zero, 0)).playbackRate, 1);

  storage.setItem("ordax.owner-media-rate.v1", JSON.stringify({ rate: 99 }));
  const huge = mountOwnerAppsControls({ document: createDocument(), port: rateMediaPort, storage });
  await settle();
  huge.selectTab("media");
  await settle();
  assert.equal((await playRateItem(huge, 0)).playbackRate, 4);
});
}

// ---- união: player-playlist-queue ----
{
const mediaPort = (extra = {}) => ({ call: async (action) => action === "media.list"
  ? { items: [
      { id: "1", name: "a.mp3", path: "/m/a.mp3", kind: "audio" },
      { id: "2", name: "b.mp3", path: "/m/b.mp3", kind: "audio" },
      { id: "3", name: "c.mp4", path: "/m/c.mp4", kind: "video" },
    ], playlists: [], ...extra }
  : { messages: [] } });
const players = (root) => findAll(root, (el) => el.dataset.mediaPlayer);
const statusOf = (root) => findAll(root, (el) => el.dataset.appsStatus)[0];

test("media queue advances on ended and via next/previous buttons", async () => {
  const mounted = mountOwnerAppsControls({ document: createDocument(), port: mediaPort() });
  await settle();
  mounted.selectTab("media");
  await settle();
  findAll(mounted.element, (el) => el.dataset.mediaPlay)[0].dispatch("click");
  await settle();
  assert.match(players(mounted.element)[0].src, /a\.mp3/);
  players(mounted.element)[0].dispatch("ended");
  await settle();
  assert.match(players(mounted.element)[0].src, /b\.mp3/);
  assert.match(statusOf(mounted.element).textContent, /Tocando b\.mp3/);
  findAll(mounted.element, (el) => el.dataset.mediaNext)[0].dispatch("click");
  await settle();
  assert.equal(players(mounted.element)[0].tagName, "VIDEO");
  findAll(mounted.element, (el) => el.dataset.mediaPrev)[0].dispatch("click");
  await settle();
  assert.match(players(mounted.element)[0].src, /b\.mp3/);
  findAll(mounted.element, (el) => el.dataset.mediaNext)[0].dispatch("click");
  await settle();
  players(mounted.element)[0].dispatch("ended");
  await settle();
  assert.match(statusOf(mounted.element).textContent, /Fim da lista/);
});

test("saved playlist plays in its own order, skipping missing items", async () => {
  const port = mediaPort({ playlists: [
    { id: "p1", name: "Favoritas", itemIds: ["3", "1", "ghost"] },
    { id: "p2", name: "Vazia", itemIds: ["ghost"] },
  ] });
  const mounted = mountOwnerAppsControls({ document: createDocument(), port });
  await settle();
  mounted.selectTab("media");
  await settle();
  const playlistButtons = findAll(mounted.element, (el) => el.dataset.playlistPlay);
  assert.equal(playlistButtons.length, 2);
  playlistButtons[0].dispatch("click");
  await settle();
  assert.equal(players(mounted.element)[0].tagName, "VIDEO");
  players(mounted.element)[0].dispatch("ended");
  await settle();
  assert.match(players(mounted.element)[0].src, /a\.mp3/);
  players(mounted.element)[0].dispatch("ended");
  await settle();
  assert.match(statusOf(mounted.element).textContent, /Fim da lista/);
  playlistButtons[1].dispatch("click");
  await settle();
  assert.match(statusOf(mounted.element).textContent, /Selecione ao menos um arquivo/);
});
}

// ---- união: player-progress ----
{
const mediaPort = { call: async (action) => action === "media.list"
  ? { items: [{ id: "1", name: "aula.mp3", path: "/m/aula.mp3", kind: "audio" }] }
  : {} };
const memoryStorage = () => {
  const map = new Map();
  return { getItem: (k) => map.get(k) ?? null, setItem: (k, v) => map.set(k, String(v)) };
};
async function openMediaPlayer(mounted) {
  await settle();
  mounted.selectTab("media");
  await settle();
  findAll(mounted.element, (el) => el.dataset.mediaPlay)[0].dispatch("click");
  await settle();
  return findAll(mounted.element, (el) => el.dataset.mediaPlayer)[0];
}

test("media progress is saved and resumed where the owner stopped", async () => {
  const storage = memoryStorage();
  const first = mountOwnerAppsControls({ document: createDocument(), port: mediaPort, storage });
  const player = await openMediaPlayer(first);
  player.duration = 600;
  player.currentTime = 245;
  player.dispatch("timeupdate");
  player.dispatch("pause");
  const remounted = mountOwnerAppsControls({ document: createDocument(), port: mediaPort, storage });
  const resumed = await openMediaPlayer(remounted);
  resumed.duration = 600;
  resumed.dispatch("loadedmetadata");
  assert.equal(resumed.currentTime, 245);
});

test("media progress near the end restarts instead of resuming the final seconds", async () => {
  const storage = memoryStorage();
  const first = mountOwnerAppsControls({ document: createDocument(), port: mediaPort, storage });
  const player = await openMediaPlayer(first);
  player.duration = 600;
  player.currentTime = 595;
  player.dispatch("pause");
  const remounted = mountOwnerAppsControls({ document: createDocument(), port: mediaPort, storage });
  const resumed = await openMediaPlayer(remounted);
  resumed.duration = 600;
  resumed.currentTime = 0;
  resumed.dispatch("loadedmetadata");
  assert.equal(resumed.currentTime, 0);
});

test("media ended clears saved progress", async () => {
  const storage = memoryStorage();
  const mounted = mountOwnerAppsControls({ document: createDocument(), port: mediaPort, storage });
  const player = await openMediaPlayer(mounted);
  player.duration = 600;
  player.currentTime = 300;
  player.dispatch("pause");
  player.dispatch("ended");
  const again = await openMediaPlayer(mounted);
  again.duration = 600;
  again.currentTime = 0;
  again.dispatch("loadedmetadata");
  assert.equal(again.currentTime, 0);
});
}

// ---- união: player-recents ----
{
const fakeStorage = () => {
  const store = new Map();
  return {
    store,
    getItem: (k) => (store.has(k) ? store.get(k) : null),
    setItem: (k, v) => store.set(k, String(v)),
    removeItem: (k) => store.delete(k),
  };
};
const mediaItems = [
  { id: "a", name: "aula.mp3", path: "/m/aula.mp3", kind: "audio" },
  { id: "b", name: "filme.mp4", path: "/m/filme.mp4", kind: "video" },
];
const mediaPort = { call: async (action) => action === "media.list" ? { items: mediaItems } : {} };

test("media recents record plays most-recent-first, dedupe and survive remount", async () => {
  const storage = fakeStorage();
  const mounted = mountOwnerAppsControls({ document: createDocument(), port: mediaPort, storage });
  await settle();
  mounted.selectTab("media");
  await settle();
  assert.equal(findAll(mounted.element, (el) => el.dataset.mediaRecentPlay).length, 0);
  const plays = findAll(mounted.element, (el) => el.dataset.mediaPlay);
  plays[0].dispatch("click"); await settle();
  plays[1].dispatch("click"); await settle();
  plays[0].dispatch("click"); await settle();
  assert.deepEqual(JSON.parse(storage.store.get("ordax.owner-media-recents.v1")), ["a", "b"]);
  let recents = findAll(mounted.element, (el) => el.dataset.mediaRecentPlay);
  assert.deepEqual(recents.map((r) => r.dataset.mediaRecentPlay), ["a", "b"]);
  mounted.dispose();
  const remounted = mountOwnerAppsControls({ document: createDocument(), port: mediaPort, storage });
  await settle();
  remounted.selectTab("media");
  await settle();
  recents = findAll(remounted.element, (el) => el.dataset.mediaRecentPlay);
  assert.deepEqual(recents.map((r) => r.dataset.mediaRecentPlay), ["a", "b"]);
  recents[1].dispatch("click");
  await settle();
  const player = findAll(remounted.element, (el) => el.dataset.mediaPlayer)[0];
  assert.equal(player.tagName, "VIDEO");
  const status = findAll(remounted.element, (el) => el.dataset.appsStatus)[0];
  assert.match(status.textContent, /Tocando filme\.mp4/);
  assert.deepEqual(JSON.parse(storage.store.get("ordax.owner-media-recents.v1")), ["b", "a"]);
  remounted.dispose();
});

test("media recents skip ghosts, tolerate corrupt storage and clear on demand", async () => {
  const storage = fakeStorage();
  storage.setItem("ordax.owner-media-recents.v1", JSON.stringify(["ghost", "a", "a", 42]));
  const mounted = mountOwnerAppsControls({ document: createDocument(), port: mediaPort, storage });
  await settle();
  mounted.selectTab("media");
  await settle();
  const recents = findAll(mounted.element, (el) => el.dataset.mediaRecentPlay);
  assert.deepEqual(recents.map((r) => r.dataset.mediaRecentPlay), ["a"]);
  findAll(mounted.element, (el) => el.dataset.mediaRecentsClear)[0].dispatch("click");
  await settle();
  assert.equal(findAll(mounted.element, (el) => el.dataset.mediaRecentPlay).length, 0);
  assert.deepEqual(JSON.parse(storage.store.get("ordax.owner-media-recents.v1")), []);
  const status = findAll(mounted.element, (el) => el.dataset.appsStatus)[0];
  assert.match(status.textContent, /Recentes limpos/);
  mounted.dispose();
  const corrupt = fakeStorage();
  corrupt.setItem("ordax.owner-media-recents.v1", "{not json");
  const again = mountOwnerAppsControls({ document: createDocument(), port: mediaPort, storage: corrupt });
  await settle();
  again.selectTab("media");
  await settle();
  assert.equal(findAll(again.element, (el) => el.dataset.mediaRecentPlay).length, 0);
  again.dispose();
});
}

// ---- união: player-volume ----
{

const mediaPort = { call: async (action) => action === "media.list"
  ? { items: [
      { id: "1", name: "a.mp3", path: "/m/a.mp3", kind: "audio" },
      { id: "2", name: "b.mp4", path: "/m/b.mp4", kind: "video" },
    ] }
  : { messages: [] } };
const memoryStorage = () => {
  const store = new Map();
  return { getItem: (k) => store.get(k) ?? null, setItem: (k, v) => store.set(k, String(v)) };
};
async function playItem(mounted, index) {
  findAll(mounted.element, (el) => el.dataset.mediaPlay)[index].dispatch("click");
  await settle();
  return findAll(mounted.element, (el) => el.dataset.mediaPlayer)[0];
}

test("player volume and mute survive switching media items", async () => {
  const mounted = mountOwnerAppsControls({ document: createDocument(), port: mediaPort, storage: memoryStorage() });
  await settle();
  mounted.selectTab("media");
  await settle();
  const first = await playItem(mounted, 0);
  first.volume = 0.3;
  first.muted = true;
  first.dispatch("volumechange");
  const second = await playItem(mounted, 1);
  assert.equal(second.volume, 0.3);
  assert.equal(second.muted, true);
});

test("player volume persists across remounts; corrupt stored value falls back to full volume unmuted", async () => {
  const storage = memoryStorage();
  const mounted = mountOwnerAppsControls({ document: createDocument(), port: mediaPort, storage });
  await settle();
  mounted.selectTab("media");
  await settle();
  const first = await playItem(mounted, 0);
  first.volume = 0.25;
  first.dispatch("volumechange");
  const remounted = mountOwnerAppsControls({ document: createDocument(), port: mediaPort, storage });
  await settle();
  remounted.selectTab("media");
  await settle();
  const again = await playItem(remounted, 0);
  assert.equal(again.volume, 0.25);
  assert.equal(again.muted, false);

  storage.setItem("ordax.owner-media-volume.v1", "{not json");
  const corrupt = mountOwnerAppsControls({ document: createDocument(), port: mediaPort, storage });
  await settle();
  corrupt.selectTab("media");
  await settle();
  const fresh = await playItem(corrupt, 0);
  assert.equal(fresh.volume, 1);
  assert.equal(fresh.muted, false);
});
}

// ---- união: sheets-roundtrip ----
{
test("sheet text round-trip preserves text cells with delimiters and spaces", () => {
  // Render (join) and parse (split) were not inverses for text: a no-edit
  // open->save turned "peça; rara" into two cells, "linha1\nlinha2" into
  // two rows, a tab into a delimiter and trimmed edge spaces. Quoting
  // (CSV-style, '"' doubled) makes the pair exact inverses.
  const rows = [["item", "nota"], ["peça; rara", "linha1\nlinha2"],
    [" com espaços ", 'aspas "duplas"'], ["tab\taqui", "fim"], ["", 7]];
  assert.deepEqual(parseSheetText(sheetRowsToText(rows)), rows);
  // A quoted cell is verbatim text: never trimmed, never number-parsed.
  assert.deepEqual(parseSheetText('" 007 ";"a;b"'), [[" 007 ", "a;b"]]);
  assert.deepEqual(parseSheetText('""'), [[""]]);
  // Hand-typed grammar is unchanged: unquoted cells still split on ";"
  // and tab, empty lines are skipped, numbers still parse.
  assert.deepEqual(parseSheetText("a;1\n\nb\t2,5"), [["a", 1], ["b", 2.5]]);
});
}
