import test from "node:test";
import assert from "node:assert/strict";
import { readFile, readdir } from "node:fs/promises";
import { mountNativeSidebarFit } from "../system/surface/ui/sidebar-layout.mjs";

// Layout reads must be grouped before writes. A geometry read that follows
// a DOM write forces synchronous layout; alternating write/read per row or
// per pointermove is the thrash this file guards against.

function navigationFixture({ count = 6, gap = 5, rowHeight = 44, headingHeight = 20, scale = 1 } = {}) {
  let dirty = false, forced = 0;
  const read = (box) => { if (dirty) { forced += 1; dirty = false; } return box; };
  const mk = () => {
    let hidden = false;
    return { get hidden() { return hidden; }, set hidden(value) { if (hidden !== value) { hidden = value; dirty = true; } } };
  };
  let resize;
  const document = { activeElement: null, fonts: { ready: Promise.resolve(), addEventListener() {}, removeEventListener() {} } };
  const per = count / 2;
  const destinations = Array.from({ length: count }, mk);
  const apps = destinations.map(destination => Object.assign(mk(), {
    closest: () => destination,
    focus() { document.activeElement = this; },
  }));
  const groups = [0, 1].map(groupIndex => Object.assign(mk(), {
    querySelectorAll: selector => selector === ".meridian-nav-destination"
      ? destinations.filter((_, i) => Math.floor(i / per) === groupIndex) : [],
    querySelector: () => null,
  }));
  destinations.forEach((destination, i) => {
    destination.closest = selector => selector === "[data-nav-group]" ? groups[Math.floor(i / per)] : null;
  });
  const more = Object.assign(mk(), { focus() { document.activeElement = this; } });
  more.hidden = true; dirty = false;
  function boxes(hiddenFrom = null, moreVisible = null) {
    let cursor = 100, first = true;
    const result = new Map();
    const append = (element, height) => {
      if (!first) cursor += gap;
      first = false;
      result.set(element, { top: cursor * scale, bottom: (cursor + height) * scale, height: height * scale });
      cursor += height;
    };
    groups.forEach((group, groupIndex) => {
      const groupHidden = hiddenFrom === null ? group.hidden
        : destinations.every((_, i) => Math.floor(i / per) !== groupIndex || i >= hiddenFrom);
      if (groupHidden) return;
      const start = cursor;
      destinations.forEach((destination, i) => {
        if (Math.floor(i / per) !== groupIndex) return;
        if (hiddenFrom === null ? destination.hidden : i >= hiddenFrom) return;
        append(destination, rowHeight + (i % per === 0 ? headingHeight : 0));
      });
      result.set(group, { top: start * scale, bottom: cursor * scale, height: (cursor - start) * scale });
    });
    if (moreVisible === null ? !more.hidden : moreVisible) append(more, rowHeight);
    return result;
  }
  destinations.forEach(d => { d.getBoundingClientRect = () => read(boxes().get(d) ?? { top: 0, bottom: 0, height: 0 }); });
  groups.forEach(g => { g.getBoundingClientRect = () => read(boxes().get(g) ?? { top: 0, bottom: 0, height: 0 }); });
  more.getBoundingClientRect = () => read(boxes().get(more) ?? { top: 0, bottom: 0, height: 0 });
  const nav = {
    clientHeight: 188, ownerDocument: document,
    getBoundingClientRect: () => read({ top: 100 * scale, bottom: (100 + nav.clientHeight) * scale, height: nav.clientHeight * scale }),
    querySelectorAll: selector => selector === ".meridian-nav-destination button" ? apps
      : selector === "[data-nav-group]" ? groups : [],
    querySelector: () => more,
  };
  document.defaultView = {
    getComputedStyle: () => ({ height: `${nav.clientHeight}px`, boxSizing: "border-box", rowGap: `${gap}px` }),
    ResizeObserver: class { constructor(fn) { resize = fn; } observe() {} disconnect() {} },
  };
  // Brute-force expectation: the pre-batch measuring loop's outcome.
  function expectedVisible(height) {
    const limit = (100 + height) * scale;
    if (boxes(count, false).get(destinations.at(-1)).bottom <= limit) return count;
    for (let keep = count - 1; keep >= 0; keep -= 1) {
      if (boxes(keep, true).get(more).bottom <= limit) return keep;
    }
    return 0;
  }
  return {
    nav, apps, groups, more, expectedVisible,
    resize: () => resize(),
    forcedLayouts: () => forced,
    resetForced: () => { forced = 0; dirty = false; },
  };
}

test("sidebar fit decides from one grouped read batch, not one forced layout per hidden row", () => {
  for (const config of [{}, { count: 8 }, { scale: 1.25 }, { gap: 0, headingHeight: 0 }]) {
    const fixture = navigationFixture(config);
    const { nav, apps, more } = fixture;
    nav.clientHeight = 700;
    const fit = mountNativeSidebarFit(nav, () => {});
    for (let height = 700; height >= 40; height -= 3) {
      fixture.resetForced();
      nav.clientHeight = height;
      fixture.resize();
      const visible = apps.filter(button => !button.hidden).length;
      assert.equal(visible, fixture.expectedVisible(height), `visible count at ${height}px ${JSON.stringify(config)}`);
      assert.equal(more.hidden, visible === apps.length, `More visibility at ${height}px`);
      assert.ok(fixture.forcedLayouts() <= 2,
        `measure at ${height}px forced ${fixture.forcedLayouts()} layouts; grouped reads allow at most 2`);
    }
    fit.destroy();
  }
});

test("window drag clamps against the layer size captured at pointerdown", async () => {
  const surface = await readFile(new URL("../system/surface/ui/surface.mjs", import.meta.url), "utf8");
  const move = surface.slice(surface.indexOf("const onPointerMove"), surface.indexOf("const finishPointerDrag"));
  assert.ok(move.includes("dragSession.layerSize"), "pointermove must not re-read layer geometry after writing left/top");
  assert.ok(!move.includes("getBoundingClientRect"), "pointermove performs no layout read");
  const down = surface.slice(surface.indexOf("const onPointerDown"), surface.indexOf("const onPointerMove"));
  assert.ok(down.includes("layerSize: { width: layerRect.width, height: layerRect.height }"),
    "layer size is captured once when the drag starts, like the Web shell");
});

test("notification panel writes its edge only when the edge moved", async () => {
  const controls = await readFile(new URL("../system/surface/ui/notification-center-controls.mjs", import.meta.url), "utf8");
  assert.ok(controls.includes("if (edge === positionedEdge) return;"),
    "ResizeObserver plus window resize must not rewrite the same custom property per frame");
});

test("every layout-read and observer owner is registered with its grouping", async () => {
  // file -> why its reads cannot thrash: grouped reads before writes,
  // scroll properties only, observer callback with guarded write, or a
  // discrete user gesture. A new owner must be classified here.
  const registered = {
    "system/surface/ui/boot-screen.mjs": "one computed-style read per discrete boot/failure transition, then conditional inline writes, no read after write",
    "system/surface/ui/first-run-keyboard-focus.mjs": "client-rects presence filter, reads only, discrete focus restore",
    "system/surface/ui/osk.mjs": "field+panel rects grouped, one scroll write, discrete focus",
    "system/surface/ui/notification-center-controls.mjs": "one rect read, write guarded by moved edge",
    "system/surface/ui/section-navigation.mjs": "grouped reads, one scroll write, discrete restore",
    "system/surface/ui/sidebar-hints.mjs": "grouped reads after showing hint, then position writes, discrete hover",
    "system/surface/ui/sidebar-layout.mjs": "grouped read batch decides overflow; capacity reads without writes",
    "system/surface/ui/surface.mjs": "dock scroll properties with guarded dataset; drag geometry captured at pointerdown",
    "system/surface/workspace/components/central/central.tsx": "client-rects presence filter, reads only, discrete focus restore",
    "system/surface/workspace/components/central/favorite-shortcuts.tsx": "client-rects presence check on dialog close, discrete",
    "system/surface/workspace/components/central/meridian-navigation.tsx": "dock scroll properties, equality-guarded state",
    "system/surface/workspace/components/central/window-layer.tsx": "client-rects presence filter, reads only, discrete focus restore",
    "system/surface/workspace/components/web/shell.tsx": "observer contentRect, no geometry read in callback beyond client rects presence",
    "system/surface/workspace/components/web/window.tsx": "container captured at drag start, discrete gesture reads",
  };
  // Mutation/Intersection observers whose callback cannot thrash:
  // childList-only shielding of nodes mounted while locked (lock-apply
  // sweep), or attributes-only revalidation that groups its reads before
  // any write and never reads after writing.
  const registeredObservers = {
    "system/surface/ui/local-session-lock.mjs": "childList only, shields added body children, no layout read",
    "system/surface/ui/sidebar-hints.mjs": "attributes only, early-return unless hint active, one expanded-check read before any write",
  };
  const roots = ["../system/surface/ui/", "../system/surface/workspace/"];
  const owners = [];
  for (const root of roots) {
    const entries = await readdir(new URL(root, import.meta.url), { recursive: true });
    for (const entry of entries) {
      if (!/\.(mjs|js|tsx|ts|jsx)$/.test(entry)) continue;
      const path = `system/surface/${root.includes("/ui/") ? "ui" : "workspace"}/${entry}`;
      const source = await readFile(new URL(`../${path}`, import.meta.url), "utf8");
      if (/MutationObserver|IntersectionObserver/.test(source)) {
        assert.ok(path in registeredObservers, `${path} adds an unregistered observer`);
      }
      if (/getBoundingClientRect|getComputedStyle|ResizeObserver|getClientRects/.test(source)) owners.push(path);
    }
  }
  assert.deepEqual(owners.sort(), Object.keys(registered).sort(),
    "new layout-read owners must prove grouped reads and register here");
});
