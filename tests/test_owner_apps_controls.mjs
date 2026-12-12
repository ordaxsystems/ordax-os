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

test("media play creates audio element with file url", async () => {
  const port = { call: async (action) => action === "media.list"
    ? { items: [{ id: "1", name: "m.mp3", path: "/state/ordax/media/m.mp3", kind: "audio" }] }
    : { messages: [] } };
  const mounted = mountOwnerAppsControls({ document: createDocument(), port });
  await settle();
  mounted.selectTab("media");
  await settle();
  findAll(mounted.element, (el) => el.dataset.mediaPlay)[0].dispatch("click");
  await settle();
  const player = findAll(mounted.element, (el) => el.dataset.mediaPlayer)[0];
  assert.equal(player.tagName, "AUDIO");
  assert.match(player.src, /owner-apps-file/);
});
