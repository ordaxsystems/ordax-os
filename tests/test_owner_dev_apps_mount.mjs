import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import test from "node:test";
import { createCoveredBrowserSession, createViewportWatch, withAppMessages } from "../system/composition/native/owner-dev-apps.mjs";

test("a covered page is hidden instead of painting over the menu", () => {
  const sent = [];
  let panel = null;
  const page = { closest: () => page };
  const session = createCoveredBrowserSession({ getSnapshot: () => 7, setViewport: (value) => sent.push(value) }, {
    elementFromPoint: (x, y) => (panel && x > panel.x && x < panel.x + 340 && y > panel.y && y < panel.y + 280
      ? { closest: () => null } : page),
  });
  const viewport = { visible: true, x: 398, y: 106, width: 953, height: 610 };
  session.setViewport(viewport);
  panel = { x: 1008, y: 420 };
  session.setViewport(viewport);
  assert.deepEqual(sent.map((value) => value.visible), [true, false]);
  assert.equal(session.getSnapshot(), 7);
});

test("a late layout change is noticed once, moved or covered", () => {
  let height = 662;
  let dock = false;
  const page = { closest: () => ({}) };
  const moved = createViewportWatch(
    { elementFromPoint: (_x, y) => (dock && y > 700 ? { closest: () => null } : page) },
    () => ({ getBoundingClientRect: () => ({ left: 398, top: 106, width: 968, height }) }),
  );
  assert.deepEqual([moved(), moved()], [true, false]);
  dock = true;
  assert.deepEqual([moved(), moved()], [true, false]);
  height = 610;
  assert.deepEqual([moved(), moved()], [true, false]);
  assert.equal(createViewportWatch({}, () => null)(), false);
});

test("the app's own texts come first and follow the language", () => {
  let locale = "pt-BR";
  const texts = withAppMessages({ getLocale: () => locale, translate: (id) => `os:${id}` }, {
    source: { "internet.tabs": "{count} abas" }, english: { "internet.tabs": "{count} tabs" },
  });
  assert.equal(texts.translate("internet.tabs", { count: 2 }), "2 abas");
  assert.equal(texts.translate("app.title"), "os:app.title");
  locale = "en-US";
  assert.equal(texts.translate("internet.tabs", { count: 2 }), "2 tabs");
});

test("the pinned apps stay out of this repository", () => {
  const pin = JSON.parse(readFileSync(new URL("../system/services/apps/owner-dev-apps.json", import.meta.url), "utf8"));
  assert.match(pin.commit, /^[0-9a-f]{40}$/);
  assert.equal(pin.repository, "https://github.com/ordaxsystems/ordax-apps");
});
