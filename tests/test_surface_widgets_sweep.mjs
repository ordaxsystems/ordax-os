import assert from "node:assert/strict";
import { readFile, readdir } from "node:fs/promises";
import test from "node:test";
import { createLocaleProfile } from "../system/contracts/locale-profile.mjs";
import { mountHomeStatus } from "../system/surface/ui/home-status.mjs";

class FakeElement {
  constructor() {
    this.dataset = {};
    this.textContent = "";
    this.hidden = false;
    this.attributes = new Map();
    this.children = new Map();
    this.values = [];
  }
  getAttribute(name) { return this.attributes.get(name) ?? null; }
  setAttribute(name, value) { this.attributes.set(name, String(value)); }
  addEventListener() {}
  removeEventListener() {}
  querySelector(selector) { return this.children.get(selector) ?? null; }
  querySelectorAll() { return this.values; }
}

function mountWidget(updatePort) {
  const section = new FakeElement();
  const connection = new FakeElement();
  const note = new FakeElement();
  const details = new FakeElement();
  details.hidden = true;
  const toggle = new FakeElement();
  section.children.set("[data-home-status-connection]", connection);
  section.children.set("[data-home-status-note]", note);
  section.children.set("[data-home-status-details]", details);
  section.children.set("[data-home-status-toggle]", toggle);
  section.values = ["internet", "account", "sync", "storage", "updates"].map((key) => {
    const element = new FakeElement();
    element.dataset.homeStatusValue = key;
    return element;
  });
  const root = new FakeElement();
  root.children.set(".ordax-home-status", section);
  root.ownerDocument = {
    visibilityState: "visible",
    defaultView: { addEventListener() {}, removeEventListener() {} },
    addEventListener() {},
    removeEventListener() {},
  };
  let localeListener = null;
  const localization = {
    schema: "ordax.localization/2",
    getLocale: () => "pt-BR",
    getProfile: () => createLocaleProfile("pt-BR"),
    translate: (id) => id,
    subscribe(listener) { localeListener = listener; return () => {}; },
  };
  const lifecycle = {
    schema: "ordax.surface-render-lifecycle/5",
    localization,
    subscribeRender: () => () => {},
    getAppTarget: () => null,
    setAppTarget() {},
  };
  const mounted = mountHomeStatus(root, { updateStatus: updatePort, surfaceLifecycle: lifecycle });
  const updates = section.values.find((element) => element.dataset.homeStatusValue === "updates");
  return {
    mounted,
    rerender: () => localeListener(),
    value: () => `${updates.textContent}/${updates.dataset.state}`,
  };
}

const good = { sourceSha: "abc", status: "running", applyMode: "auto", phase: "idle" };

test("status widget re-reads updates at render: unpublished and delayed states never paint stale", () => {
  let snapshot = { ...good };
  let listener = null;
  const port = {
    schema: "ordax.update-status/1",
    getSnapshot: () => snapshot,
    subscribe(next) { listener = next; return () => {}; },
  };
  const widget = mountWidget(port);
  assert.equal(widget.value(), "home.status.updates.active/success");
  // Host transition without a publication: the next render must paint it.
  snapshot = { ...good, status: "error", phase: "error" };
  widget.rerender();
  assert.equal(widget.value(), "home.status.updates.error/warning");
  // Delayed payload from before the recovery must not resurrect the error.
  snapshot = { ...good };
  listener({ ...good, status: "error", phase: "error" });
  assert.equal(widget.value(), "home.status.updates.active/success");
  widget.mounted.dispose();
});

test("status widget never paints a contract-rejected update snapshot as healthy", () => {
  let calls = 0;
  const port = {
    schema: "ordax.update-status/1",
    // The port assertion validates its own read; the widget must validate
    // the snapshot it actually paints, not trust an earlier read.
    getSnapshot: () => (++calls === 1 ? { ...good } : { status: "running" }),
    subscribe: () => () => {},
  };
  const widget = mountWidget(port);
  assert.equal(widget.value(), "home.status.unavailable/unavailable");
  widget.mounted.dispose();
});

test("widgets are fixed owned sections with no add/remove/customize promise", async () => {
  const read = (path) => readFile(new URL(path, import.meta.url), "utf8");
  const concept = await read("../system/surface/ui/home-concept.mjs");
  const shell = await read("../system/surface/ui/desktop-shell.mjs");
  const widgets = (concept + shell).match(/ordax-home-widget/g) ?? [];
  assert.equal(widgets.length, 3, "status, current Space and running windows are the only widgets");
  const catalogDir = new URL("../system/services/i18n/catalog/", import.meta.url);
  for (const name of await readdir(catalogDir)) {
    const catalog = await readFile(new URL(name, catalogDir), "utf8");
    assert.doesNotMatch(catalog, /widget/i, `${name} must not promise a widget system`);
  }
  const readme = await read("../system/surface/README.md");
  assert.match(readme, /## Widget rule/);
});
