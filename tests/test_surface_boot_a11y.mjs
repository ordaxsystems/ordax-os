import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { test } from "node:test";
import { createSurfaceBootScreen } from "../system/surface/ui/boot-screen.mjs";

class FakeElement {
  constructor(ownerDocument) {
    this.ownerDocument = ownerDocument;
    this.hidden = false;
    this.dataset = {};
    this.textContent = "";
    this.attributes = new Map();
    this.children = new Set();
    this.status = null;
    this.tabIndex = -1;
    this.inert = false;
  }

  querySelector(selector) {
    return selector === "[data-ordax-boot-status]" ? this.status : null;
  }

  setAttribute(name, value) {
    this.attributes.set(name, value);
  }

  getAttribute(name) {
    return this.attributes.get(name) ?? null;
  }

  removeAttribute(name) {
    this.attributes.delete(name);
  }

  contains(node) {
    return node === this || this.children.has(node);
  }

  focus() {
    this.ownerDocument.activeElement = this;
  }

  blur() {
    this.ownerDocument.activeElement = null;
  }
}

globalThis.Element = FakeElement;

function fixture() {
  const document = { activeElement: null };
  const boot = new FakeElement(document);
  boot.status = new FakeElement(document);
  boot.children.add(boot.status);
  const root = new FakeElement(document);
  const under = new FakeElement(document);
  root.children.add(under);
  document.querySelector = (selector) =>
    selector === "#ordax-boot-screen"
      ? boot
      : selector === "#ordax-root"
        ? root
        : null;
  return { document, boot, root, under, controller: createSurfaceBootScreen(document) };
}

test("loading stages announce politely and atomically from the status line only", () => {
  const { boot, controller } = fixture();
  assert.equal(controller.setStage("Carregando superfície…"), true);
  assert.equal(boot.getAttribute("role"), null);
  assert.equal(boot.getAttribute("aria-live"), null);
  assert.equal(boot.getAttribute("aria-busy"), "true");
  assert.equal(boot.status.getAttribute("role"), "status");
  assert.equal(boot.status.getAttribute("aria-live"), "polite");
  assert.equal(boot.status.getAttribute("aria-atomic"), "true");
  assert.equal(boot.status.textContent, "Carregando superfície…");
});

test("failure escalates to an assertive alert, takes focus and inerts the covered root", () => {
  const { document, boot, root, under, controller } = fixture();
  controller.setStage("Carregando superfície…");
  under.focus();
  assert.equal(controller.fail("Não foi possível iniciar a interface"), true);
  assert.equal(boot.status.getAttribute("role"), "alert");
  assert.equal(boot.status.getAttribute("aria-live"), "assertive");
  assert.equal(boot.getAttribute("aria-busy"), "false");
  assert.equal(document.activeElement, boot);
  assert.equal(root.inert, true);
  assert.equal(root.getAttribute("inert"), "");
  // A repeated failure updates the message without stealing focus back
  // from a control inside the error cover.
  const retry = new FakeElement(document);
  boot.children.add(retry);
  retry.focus();
  assert.equal(controller.fail("Não foi possível iniciar a interface"), true);
  assert.equal(document.activeElement, retry);
  // Resuming a stage after failure releases the root again.
  assert.equal(controller.setStage("Carregando aplicativos…"), true);
  assert.equal(boot.status.getAttribute("role"), "status");
  assert.equal(root.inert, false);
});

test("ready hands focus inside the cover to the root and never steals outside focus", () => {
  const inside = fixture();
  const retry = new FakeElement(inside.document);
  inside.boot.children.add(retry);
  retry.focus();
  assert.equal(inside.controller.ready(), true);
  assert.equal(inside.document.activeElement, inside.root);
  assert.equal(inside.boot.hidden, true);
  assert.equal(inside.boot.getAttribute("aria-busy"), "false");

  const outside = fixture();
  outside.under.focus();
  assert.equal(outside.controller.ready(), true);
  assert.equal(outside.document.activeElement, outside.under);
});

test("both hosts ship the same static semantics and reduced motion stops the spinner", () => {
  for (const path of [
    "../system/composition/native/index.html",
    "../system/composition/web/index.html",
  ]) {
    const html = readFileSync(new URL(path, import.meta.url), "utf8");
    assert.match(html, /id="ordax-boot-screen"[^>]*aria-busy="true"/s, path);
    assert.match(html, /id="ordax-boot-screen"[^>]*tabindex="-1"/s, path);
    assert.doesNotMatch(html, /id="ordax-boot-screen"[^>]*role="status"/s, path);
    assert.match(
      html,
      /data-ordax-boot-status role="status" aria-live="polite" aria-atomic="true"/,
      path,
    );
    assert.match(html, /(?:ordax-boot-spinner|ordax-ring)" aria-hidden="true"/, path);
  }
  const css = readFileSync(
    new URL("../system/surface/ui/boot-screen.css", import.meta.url),
    "utf8",
  );
  const reduced = css.slice(css.indexOf("prefers-reduced-motion"));
  assert.match(reduced, /\.ordax-boot-spinner \{\s*animation: none;/);
  assert.match(reduced, /\.ordax-boot-progress::after \{\s*animation: none;/);
  // Native: the ring only turns when neither the system nor the person asked for less motion.
  const ring = readFileSync(new URL("../system/surface/ui/ring-look.css", import.meta.url), "utf8");
  const turning = [...ring.matchAll(/[^\n]*ordax-boot-screen[^\n]*animation:[^\n]*/g)];
  assert.equal(turning.length, 1);
  assert.match(turning[0][0], /:root:not\(\[data-ordax-motion="reduced"\]\)/);
  assert.match(ring.slice(0, turning[0].index), /@media \(prefers-reduced-motion: no-preference\) \{\s*$/);
});
