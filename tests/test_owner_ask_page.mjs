import assert from "node:assert/strict";
import test from "node:test";
import { openOnce, openPage } from "../system/composition/native/owner-ask.mjs";

function browser(tabs, { losesFirst = false } = {}) {
  let state = { tabs, activeTabId: tabs.at(-1)?.id ?? null };
  let lost = losesFirst;
  const calls = [];
  return {
    calls,
    getSnapshot: () => state,
    restore(saved) { state = { tabs: saved, activeTabId: saved.at(-1).id }; },
    navigate(id, url) { calls.push(["navigate", id, url]); },
    openTab(id, url) {
      calls.push(["open", id, url]);
      if (lost) { lost = false; return; }
      state = { tabs: [...state.tabs, { id, url }], activeTabId: id };
    },
  };
}
const run = (session, options) => openPage(globalThis, session, "https://a.test/", { waitMs: 5, ...options });

test("an empty tab is used and an open page is left alone", async () => {
  const empty = browser([{ id: "tab-1", url: "" }]);
  await run(empty);
  assert.deepEqual(empty.calls, [["navigate", "tab-1", "https://a.test/"]]);
  const busy = browser([{ id: "tab-2", url: "https://b.test/" }]);
  await run(busy);
  assert.deepEqual(busy.calls, [["open", "tab-3", "https://a.test/"]]);
});

test("saved tabs that return late do not lose the request", async () => {
  const late = browser([]);
  setTimeout(() => late.restore([{ id: "tab-1", url: "https://b.test/" }]), 12);
  await run(late);
  assert.deepEqual(late.calls, [["open", "tab-2", "https://a.test/"]]);
  const lost = browser([{ id: "tab-1", url: "https://b.test/" }], { losesFirst: true });
  await run(lost);
  assert.equal(lost.calls.length, 2);
  await assert.rejects(run(browser([]), { attempts: 2 }), /did not open/);
});

test("the Forge goes back to its own tab, even one that returns late", async () => {
  const seen = [];
  const session = { tabs: [], getSnapshot() { return { tabs: this.tabs }; }, activateTab(id) { seen.push(id); } };
  const go = () => openOnce(globalThis, session, "https://forge.test/app", { show: () => seen.push("show"), open: (url) => seen.push(url), waitMs: 5 });
  setTimeout(() => { session.tabs = [{ id: "tab-4", url: "https://forge.test/app" }]; }, 8);
  await go();
  session.tabs = [{ id: "tab-1", url: "https://b.test/" }];
  await go();
  assert.deepEqual(seen, ["show", "tab-4", "show", "https://forge.test/app"]);
});
