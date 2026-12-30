import test from "node:test";
import assert from "node:assert/strict";
import { readFile } from "node:fs/promises";

// Click target rule: a text-only or decorative overlay positioned over
// content never intercepts the click; a positioning layer is transparent
// with pointer-events restored on the interactive child itself.

const read = (path) => readFile(new URL("../" + path, import.meta.url), "utf8");

// Resolved rule body for the first rule whose selector contains `selector`.
function ruleBody(css, selector) {
  for (const match of css.matchAll(/([^{}]+)\{([^{}]*)\}/g)) {
    if (match[1].trim().endsWith(selector)) return match[2].replace(/\s+/g, "");
  }
  return "";
}

const STORE = "system/surface/workspace/components/store/presentation/styles.css";
const FIRST_RUN = "system/surface/ui/first-run.css";
const SPACES = "system/surface/ui/spaces/presentation/styles.css";
const SURFACE = "system/surface/ui/surface.css";

test("store toast and feature artwork never intercept clicks", async () => {
  const css = await read(STORE);
  assert.match(ruleBody(css, "#toast"), /position:fixed/);
  assert.match(ruleBody(css, "#toast"), /pointer-events:none/);
  assert.match(ruleBody(css, ".feature-art"), /pointer-events:none/);
  // The toast text never intercepts, but its dismiss button stays clickable.
  assert.match(ruleBody(css, "#toast-dismiss"), /pointer-events:auto/);
  // The model in the same sheet stays transparent too.
  assert.match(ruleBody(css, ".orbital"), /pointer-events:none/);
});

test("first-run has no overlay to click through and its marks never intercept clicks", async () => {
  const css = await read(FIRST_RUN);
  // The ground is the overlay's own background: no scrim sits over the page.
  assert.doesNotMatch(css, /\.ordax-first-run(?:\[[^\]]*\])*::(?:before|after)/);
  for (const mark of [".ordax-first-run-spaces-count", ".ordax-first-run-space-marker", ".ordax-first-run-field-check"]) {
    assert.match(ruleBody(css, mark), /pointer-events:none/, mark);
  }
});

test("spaces hero artwork and cover never intercept clicks", async () => {
  const css = await read(SPACES);
  assert.match(ruleBody(css, ".md-spaces-hero-art"), /pointer-events:none/);
  assert.match(ruleBody(css, ".md-spaces-hero-cover"), /pointer-events:none/);
});

test("positioning layers stay transparent with interactive children restored", async () => {
  const css = await read(SURFACE);
  assert.match(ruleBody(css, ".ordax-window-layer"), /pointer-events:none/);
  assert.match(ruleBody(css, ".ordax-window"), /pointer-events:auto/);
  assert.match(ruleBody(css, ".ordax-quick-panel-layer"), /pointer-events:none/);
  assert.match(ruleBody(css, ".ordax-quick-panel"), /pointer-events:auto/);
});
