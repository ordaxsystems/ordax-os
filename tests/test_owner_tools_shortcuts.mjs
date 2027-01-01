import assert from "node:assert/strict";
import test from "node:test";
import {
  NATIVE_HOST_BRIDGE_READY_VALUE,
} from "../system/adapters/native/host-bridge.mjs";
import { createWindowsPrograms, mountOwnerToolShortcuts, needsChrome, withForge } from "../system/adapters/native/owner-tools.mjs";

function fixture(ready) {
  const children = [];
  const posted = [];
  const dock = { append: (node) => children.push(node),
    querySelector: (selector) => children.find((node) => selector.includes(`"${node.dataset.ownerTool}"`)) ?? null };
  const windowRef = Object.assign(new EventTarget(), {
    location: { protocol: "http:", hostname: "127.0.0.1", origin: "http://127.0.0.1:8765" },
    postMessage: (message) => posted.push(JSON.parse(message)),
    document: {
      documentElement: { getAttribute: () => (ready ? NATIVE_HOST_BRIDGE_READY_VALUE : null) },
      createElement: () => Object.assign(new EventTarget(), { dataset: {}, setAttribute() {}, lastElementChild: {} }),
    },
  });
  const announce = () => windowRef.dispatchEvent(
    new CustomEvent("ordax-browser-host", { detail: { type: "owner-tools.available" } }));
  return { windowRef, children, posted, announce, root: { querySelector: () => dock } };
}

test("the host's announcement adds each tool once, and each opens its own window", () => {
  const { windowRef, children, posted, announce, root } = fixture(true);
  mountOwnerToolShortcuts(windowRef, root);
  assert.equal(children.length, 0);
  announce();
  announce();
  assert.equal(children.length, 3);
  for (const button of children) button.dispatchEvent(new Event("click"));
  assert.deepEqual(posted, [{ type: "owner-files.open", target: "", timeZone: "UTC" }, { type: "owner-browser.open" }, { type: "owner-remote-access.open" }]);
});

test("without the Native bridge there is no dead button", () => {
  const { windowRef, children, announce, root } = fixture(false);
  mountOwnerToolShortcuts(windowRef, root);
  announce();
  assert.equal(children.length, 0);
});

test("a folder link opens the plain Files window only while the app is not installed", () => {
  const { windowRef, posted, announce } = fixture(true);
  let installed = null;
  const root = Object.assign(new EventTarget(), { querySelector: () => installed });
  mountOwnerToolShortcuts(windowRef, root);
  announce();
  const link = { dataset: { appTarget: "/Downloads" }, closest: () => link };
  const click = () => {
    const event = new Event("click", { cancelable: true });
    Object.defineProperty(event, "target", { value: link });
    root.dispatchEvent(event);
  };
  click();
  installed = {};
  click();
  assert.deepEqual(posted, [{ type: "owner-files.open", target: "/Downloads", timeZone: "UTC" }]);
});

test("once Forge is here it is the browser: the shelf, the assistant and the machine's keys", () => {
  const { windowRef, posted, announce } = fixture(true);
  const shell = { dataset: {} };
  const shelf = { dataset: {} };
  const root = Object.assign(new EventTarget(), { dataset: {},
    querySelector: (selector) => (selector === "[data-ordax-shell]" ? shell : null), querySelectorAll: () => [shelf] });
  windowRef.KeyboardEvent = class extends Event { constructor(type, options) { super(type, options); this.key = options.key; } };
  const keys = [];
  windowRef.document.dispatchEvent = (event) => keys.push(event.key);
  mountOwnerToolShortcuts(windowRef, root);
  announce();
  const host = (detail) => windowRef.dispatchEvent(new CustomEvent("ordax-browser-host", { detail }));
  const link = { closest: (selector) => (selector.includes('"internet"') ? link : null) };
  const click = () => {
    const event = new Event("click", { cancelable: true });
    Object.defineProperty(event, "target", { value: link });
    root.dispatchEvent(event);
    return event.defaultPrevented;
  };
  const site = () => windowRef.dispatchEvent(new CustomEvent("ordax:open-site", { detail: { url: "https://a.test/" }, cancelable: true }));
  assert.equal(click(), false);
  assert.equal(site(), true);
  assert.deepEqual(posted, []);
  host({ type: "owner-forge.state", ready: true });
  assert.equal(root.dataset.forgeBrowser, "true");
  assert.equal(click(), true);
  assert.equal(site(), false);
  assert.deepEqual(posted, [{ type: "owner-forge.open" }, { type: "owner-forge.open", url: "https://a.test/" }]);
  host({ type: "owner-panel.state", visible: "forge" });
  assert.deepEqual([shell.dataset.ownerFront, shelf.dataset.front], ["forge", "true"]);
  host({ type: "owner-panel.state", visible: null });
  assert.deepEqual([shell.dataset.ownerFront, shelf.dataset.front], ["", "false"]);
  host({ type: "owner-forge.key", key: "MonBrightnessUp" });
  assert.deepEqual(keys, ["BrightnessUp"]);
});

test("Chrome appears only where it can run, tells the download and takes Google's pages", () => {
  const { windowRef, children, posted, announce, root } = fixture(true);
  const tell = (detail) => windowRef.dispatchEvent(new CustomEvent("ordax-browser-host", { detail }));
  const chrome = (state) => tell({ type: "owner-chrome.state", available: true, ready: false, percent: null, failed: false, ...state });
  mountOwnerToolShortcuts(windowRef, root);
  chrome({ available: false });
  announce();
  assert.equal(children.length, 3);
  chrome({});
  const button = children[3];
  assert.match(button.title, /150 MB/);
  chrome({ percent: 40 });
  assert.equal(button.lastElementChild.textContent, "Chrome 40%");
  chrome({ failed: true });
  assert.match(button.lastElementChild.textContent, /tentar de novo/);
  button.dispatchEvent(new Event("click"));
  tell({ type: "owner-forge.state", ready: true });
  const site = (url) => windowRef.dispatchEvent(new CustomEvent("ordax:open-site", { detail: { url }, cancelable: true }));
  site("https://www.youtube.com/");
  chrome({ ready: true });
  site("https://www.youtube.com/");
  site("https://notyoutube.com/");
  assert.deepEqual(posted, [{ type: "owner-chrome.open" }, { type: "owner-forge.open", url: "https://www.youtube.com/" },
    { type: "owner-chrome.open", url: "https://www.youtube.com/" }, { type: "owner-forge.open", url: "https://notyoutube.com/" }]);
  assert.deepEqual(["https://studio.youtube.com/x", "https://accounts.google.com/", "https://google.com.evil.test/", "x"].map(needsChrome),
    [true, true, false, false]);
});

test("a waiting AI makes the browser's button blink and leaves a notice that opens Forge", () => {
  const { windowRef } = fixture(true);
  const button = { dataset: {}, clicks: 0, click() { this.clicks += 1; } };
  const root = Object.assign(new EventTarget(), { dataset: {}, querySelector: (selector) => (selector.includes("browser") ? button : null), querySelectorAll: () => [button] });
  const notices = [];
  mountOwnerToolShortcuts(windowRef, root, { notify: (words) => notices.push(words) });
  const host = (detail) => windowRef.dispatchEvent(new CustomEvent("ordax-browser-host", { detail }));
  const call = { title: "Muse está esperando você", message: "Abra e aprove." };
  host({ type: "owner-forge.call", call });
  assert.equal(button.dataset.calling, "true");
  assert.deepEqual(notices, [{ sourceId: "owner-forge", level: "warning", ...call, destination: { appId: "internet", target: "forge" } }]);
  host({ type: "owner-panel.state", visible: "forge" });
  assert.equal(button.dataset.calling, "false");
  host({ type: "owner-forge.call", call });
  assert.equal(notices.length, 1);
  host({ type: "owner-panel.state", visible: null });
  host({ type: "owner-forge.call", call });
  host({ type: "owner-forge.call", call: null });
  assert.equal(button.dataset.calling, "false");
  host({ type: "owner-screen.watched", watched: true });
  host({ type: "owner-screen.watched", watched: false });
  assert.deepEqual(notices.slice(2).map((notice) => notice.sourceId), ["owner-screen"]);

  const published = [];
  const activation = withForge({ publish: (value) => published.push(value) }, root);
  activation.publish(notices[0].destination);
  activation.publish({ appId: "internet", target: null });
  assert.deepEqual([button.clicks, published], [1, [{ appId: "internet", target: null }]]);
});

test("a Windows program has a button while it is open, and it brings the program back", () => {
  const { windowRef, children, posted, root } = fixture(true);
  mountOwnerToolShortcuts(windowRef, root);
  const state = (open) => windowRef.dispatchEvent(new CustomEvent("ordax-browser-host", { detail: { type: "owner-windows.state", open, path: null } }));
  state(null);
  assert.equal(children.length, 0);
  state("jogo");
  assert.deepEqual([children.length, children[0].title, children[0].hidden], [1, "jogo", false]);
  children[0].dispatchEvent(new Event("click"));
  assert.deepEqual(posted, [{ type: "owner-windows.show" }]);
  windowRef.dispatchEvent(new CustomEvent("ordax-browser-host", { detail: { type: "owner-panel.state", visible: "windows" } }));
  children[0].dispatchEvent(new Event("click"));
  assert.deepEqual(posted.at(-1), { type: "owner-panel.hide" });
  state(null);
  assert.equal(children[0].hidden, true);
});

test("a game made with Godot goes to its own part of the host, and has its own button", () => {
  const { windowRef, children, posted, root } = fixture(true);
  windowRef.document.querySelector ??= () => null;
  const programs = createWindowsPrograms(windowRef);
  const answers = [];
  const release = programs.subscribe((answer) => answers.push(answer.text));
  const host = (detail) => windowRef.dispatchEvent(new CustomEvent("ordax-browser-host", { detail }));
  assert.deepEqual([programs.opens("/Downloads/Jogo.PCK"), programs.opens("/Downloads/a.stl")], [true, false]);
  programs.ask("/Downloads/Jogo.PCK");
  programs.open("/Downloads/Jogo.PCK");
  programs.ask("/Downloads/a.exe");
  const asked = posted.splice(0).filter(({ path }) => path).map(({ type }) => type);
  assert.deepEqual(asked, ["owner-games.ask", "owner-games.open", "owner-windows.ask"]);
  mountOwnerToolShortcuts(windowRef, root);
  host({ type: "owner-games.state", open: "Jogo", path: "/Downloads/Jogo.PCK", text: "Abrindo", action: null });
  assert.deepEqual([answers, children.length, children[0].title], [["Abrindo"], 1, "Jogo"]);
  children[0].dispatchEvent(new Event("click"));
  assert.deepEqual(posted.at(-1), { type: "owner-games.show" });
  release();
});

test("the installed Windows programs the host announces are in the launcher, and one click opens each", () => {
  class Node extends EventTarget {
    constructor() { super(); Object.assign(this, { children: [], dataset: {}, attributes: {}, after: (node) => this.parent.append(node) }); }
    append(...nodes) { for (const node of nodes) this.children.push(typeof node === "string" ? { words: node } : Object.assign(node, { parent: this })); }
    remove() { this.parent.children = this.parent.children.filter((child) => child !== this); }
    setAttribute(name, value) { this.attributes[name] = value; }
    get words() { return [this.textContent, ...this.children.map((child) => child.words)].filter(Boolean).join("|"); }
  }
  const { windowRef, posted } = fixture(true);
  windowRef.document.createElement = () => new Node();
  const [panel, grid] = [new Node(), new Node()];
  panel.append(grid);
  grid.append(new Node()); // an app of the catalog
  const launcher = { hidden: false };
  const root = {
    querySelector: (selector) => ({ "[data-app-launcher]": grid, "[data-launcher]": launcher,
      "[data-launcher-toggle]": { click: () => { launcher.hidden = true; posted.push("closed"); } } })[selector] ?? null,
    querySelectorAll: () => [...grid.children, ...panel.children].filter((node) => "windowsPrograms" in node.dataset),
  };
  const notices = [];
  mountOwnerToolShortcuts(windowRef, root, { notify: (words) => notices.push(words) });
  const state = (programs, more = {}) => windowRef.dispatchEvent(new CustomEvent("ordax-browser-host",
    { detail: { type: "owner-windows.state", open: null, path: null, text: "", programs, ...more } }));
  const prova = { id: "menu/Prova.lnk", name: "<b>Prova</b>", removes: false };
  const remover = { id: "menu/Tirar.lnk", name: "Tirar Prova", removes: true };
  state([prova, remover]);
  const [, tile] = grid.children;
  assert.deepEqual([grid.children.length, tile.words, tile.dataset.launcherSearch],
    [2, "<b>Prova</b>|Programa do Windows", "<b>Prova</b> Programa do Windows"]);
  assert.match(panel.children[1].words, /^Remover programas do Windows\|Tirar Prova/);
  state([prova, remover]);
  assert.equal(grid.children[1], tile);
  tile.dispatchEvent(new Event("click"));
  assert.deepEqual(posted, ["closed", { type: "owner-windows.start", program: prova.id }]);
  assert.deepEqual(notices, []);
  state([prova], { text: "Feche-o antes.", path: null });
  state([prova], { text: "Conferindo", path: "/Downloads/a.exe" });
  assert.deepEqual(notices.map(({ message }) => message), ["Feche-o antes."]);
  state([]);
  assert.deepEqual([grid.children.length, panel.children.length], [1, 1]);
});
