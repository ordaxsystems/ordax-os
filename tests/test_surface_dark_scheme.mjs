import test from "node:test";
import assert from "node:assert/strict";
import { readFile, readdir } from "node:fs/promises";
import path from "node:path";
import { fileURLToPath } from "node:url";

import {
  createDocumentColorSchemeOwner,
  DOCUMENT_CANVAS_COLORS,
} from "../system/surface/ui/color-scheme.mjs";

const repoRoot = path.resolve(path.dirname(fileURLToPath(import.meta.url)), "..");
const read = (relative) => readFile(path.join(repoRoot, relative), "utf8");

function fakeElement(tagName = "div") {
  const attributes = new Map();
  return {
    tagName: tagName.toUpperCase(),
    style: {},
    children: [],
    setAttribute(name, value) { attributes.set(name, String(value)); },
    getAttribute(name) { return attributes.has(name) ? attributes.get(name) : null; },
    removeAttribute(name) { attributes.delete(name); },
    append(child) { this.children.push(child); child.parent = this; },
    remove() {
      if (this.parent) {
        this.parent.children = this.parent.children.filter((child) => child !== this);
        this.parent = null;
      }
    },
  };
}

function fakeDocument({ themeColor = null } = {}) {
  const head = fakeElement("head");
  let meta = null;
  if (themeColor !== null) {
    meta = fakeElement("meta");
    meta.setAttribute("name", "theme-color");
    meta.setAttribute("content", themeColor);
    head.append(meta);
  }
  const documentObject = {
    head,
    createElement: (tag) => fakeElement(tag),
    querySelector(selector) {
      assert.equal(selector, 'meta[name="theme-color"]');
      return head.children.find(
        (child) => child.tagName === "META" && child.getAttribute("name") === "theme-color",
      ) ?? null;
    },
  };
  const documentElement = fakeElement("html");
  documentElement.ownerDocument = documentObject;
  return { documentElement, head };
}

test("dark appearance projects scheme, attributes and theme-color on the document element", () => {
  const { documentElement, head } = fakeDocument({ themeColor: "#f4f2ed" });
  const owner = createDocumentColorSchemeOwner(documentElement);
  owner.apply({ colorTheme: "dark", scheme: "dark" });
  assert.equal(documentElement.getAttribute("data-theme"), "dark");
  assert.equal(documentElement.getAttribute("data-ordax-theme"), "dark");
  assert.equal(documentElement.getAttribute("data-ordax-palette"), "standard");
  assert.equal(documentElement.style.colorScheme, "dark");
  // The critical inline canvas on <html> follows the resolved scheme.
  assert.equal(documentElement.style.background, DOCUMENT_CANVAS_COLORS.dark);
  assert.equal(head.children[0].getAttribute("content"), DOCUMENT_CANVAS_COLORS.dark);

  owner.apply({ colorTheme: "native", scheme: "dark" });
  assert.equal(documentElement.getAttribute("data-theme"), "native");
  assert.equal(documentElement.getAttribute("data-ordax-palette"), "native");
  assert.equal(documentElement.style.colorScheme, "dark");

  owner.apply({ colorTheme: "light", scheme: "light" });
  assert.equal(documentElement.style.colorScheme, "light");
  assert.equal(documentElement.style.background, DOCUMENT_CANVAS_COLORS.light);
  assert.equal(head.children[0].getAttribute("content"), DOCUMENT_CANVAS_COLORS.light);

  owner.restore();
  assert.equal(documentElement.getAttribute("data-theme"), null);
  assert.equal(documentElement.getAttribute("data-ordax-theme"), null);
  assert.equal(documentElement.style.colorScheme, "");
  assert.equal(documentElement.style.background, "");
  assert.equal(head.children[0].getAttribute("content"), "#f4f2ed");
  owner.restore();
});

test("owner creates and removes the theme-color meta when the host has none", () => {
  const { documentElement, head } = fakeDocument();
  const owner = createDocumentColorSchemeOwner(documentElement);
  owner.apply({ colorTheme: "dark", scheme: "dark" });
  assert.equal(head.children.length, 1);
  assert.equal(head.children[0].getAttribute("content"), DOCUMENT_CANVAS_COLORS.dark);
  owner.restore();
  assert.equal(head.children.length, 0);
});

test("canvas colors stay pinned to the Meridian tokens", async () => {
  const tokens = await read("system/surface/ui/meridian.tokens.css");
  const light = tokens.match(/\[data-meridian\][^{]*\{[^}]*--md-canvas:(#[0-9a-f]+)/i);
  const dark = tokens.match(/\[data-meridian\]\[data-theme="dark"\][^{]*\{[^}]*--md-canvas:(#[0-9a-f]+)/i);
  assert.ok(light && dark, "meridian canvas tokens must exist in both schemes");
  assert.equal(DOCUMENT_CANVAS_COLORS.light, light[1]);
  assert.equal(DOCUMENT_CANVAS_COLORS.dark, dark[1]);
  assert.match(tokens, /scrollbar-color:var\(--md-muted\) transparent/);
});

test("both hosts consume the single owner and no other file declares a scheme", async () => {
  const surface = await read("system/surface/ui/surface.mjs");
  assert.match(surface, /createDocumentColorSchemeOwner\(documentElement\)/);
  assert.match(surface, /documentColorScheme\.apply\(appearance\)/);
  assert.match(surface, /documentColorScheme\.restore\(\)/);
  const web = await read("system/surface/workspace/components/central/preferences-context.tsx");
  assert.match(web, /createDocumentColorSchemeOwner\(root\)/);
  assert.doesNotMatch(web, /style\.colorScheme/);

  // Executable inventory: color-scheme declarations, inline scheme writes and
  // scrollbar colors may only live in their owners.
  const allowed = new Set([
    "system/surface/ui/tokens.css",
    "system/surface/ui/meridian.tokens.css",
    "system/surface/ui/color-scheme.mjs",
    "system/composition/native/index.html",
    "system/composition/web/index.html",
    // First-paint delivery under the public CSP: the boot sheet carries the
    // document color-scheme declaration and the Web theme bootstrap is the
    // classic file that writes the scheme before first paint.
    "system/surface/ui/boot-screen.css",
    "system/composition/web/boot-theme.js",
    // Standalone Store sheet mirrors the Meridian scrollbar thumb.
    "system/surface/workspace/components/store/presentation/styles.css",
  ]);
  const roots = ["system/surface/ui", "system/surface/workspace", "system/composition"];
  const offenders = [];
  async function walk(relative) {
    for (const entry of await readdir(path.join(repoRoot, relative), { withFileTypes: true })) {
      const child = `${relative}/${entry.name}`;
      if (entry.isDirectory()) await walk(child);
      else if (/\.(css|mjs|js|ts|tsx|html)$/.test(entry.name) && !allowed.has(child)) {
        const source = await read(child);
        if (/color-scheme\s*:|style\.colorScheme|scrollbar-color\s*:/.test(source)) {
          offenders.push(child);
        }
      }
    }
  }
  for (const root of roots) await walk(root);
  assert.deepEqual(offenders, []);
});
