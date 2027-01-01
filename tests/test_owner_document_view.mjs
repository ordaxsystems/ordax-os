import assert from "node:assert/strict";
import test from "node:test";
import { columnName, createDocumentDesk, mountDocumentView } from "../system/composition/native/owner-document-view.mjs";
import { createFileOpener } from "../system/composition/native/owner-dev-windows.mjs";
import { createAppActivationChannel } from "../system/services/apps/activation.mjs";

const settle = () => new Promise((resolve) => { setTimeout(resolve, 0); });

class Node {
  constructor(tag) { this.tag = tag; this.children = []; this.own = ""; this.dataset = {}; this.style = {}; this.attributes = {}; }
  set textContent(value) { this.own = value; this.children = []; }
  get textContent() { return this.own + this.children.map((child) => child.textContent).join(""); }
  setAttribute(name, value) { this.attributes[name] = value; }
  addEventListener(name, run) { this[`on${name}`] = run; }
  append(...items) { for (const item of items) { item.parent = this; this.children.push(item); } }
  replaceChildren(...items) { this.children = []; this.append(...items); }
  remove() { if (this.parent) this.parent.children = this.parent.children.filter((child) => child !== this); }
  all(tag) { return this.children.flatMap((child) => [...(child.tag === tag ? [child] : []), ...(child.all?.(tag) ?? [])]); }
}

function open(answers) {
  const asked = [];
  const unpacked = [];
  const panel = new Node("div");
  panel.ownerDocument = { createElement: (tag) => new Node(tag), createTextNode: (text) => ({ textContent: text }) };
  const windowRef = { fetch: async (url) => {
    asked.push(url);
    const { status = 200, ...body } = answers.shift();
    return { ok: status === 200, status, json: async () => body };
  } };
  const view = mountDocumentView(windowRef, panel, { unpack: (path) => unpacked.push(path) });
  const press = (label) => panel.all("button").find((item) => item.textContent === label).onclick();
  return { view, panel, asked, unpacked, press };
}

test("a sheet shows its tabs, its letters and its numbers", async () => {
  const sheet = (part) => ({ kind: "sheet", parts: ["Um", "Dois"], part, more: false, rows: [["<b>x</b>", { n: "1,5" }], []] });
  const { view, panel, asked, press } = open([sheet(0), sheet(1)]);
  await view.show("/Downloads/conta ção.xlsx");
  assert.match(asked[0], /^\/__ordax\/native\/document\?path=%2FDownloads%2Fconta%20%C3%A7%C3%A3o\.xlsx&part=0$/);
  assert.deepEqual(panel.all("th").map((item) => item.textContent), ["", "A", "B", "1", "2"]);
  assert.equal(panel.all("td")[0].textContent, "<b>x</b>");
  assert.equal(panel.all("td")[1].dataset.number, "");
  press("Dois");
  await settle();
  assert.match(asked[1], /part=1$/);
  assert.equal(panel.all("button").find((item) => item.textContent === "Dois").attributes["aria-pressed"], "true");
  press("Voltar aos arquivos");
  assert.equal(panel.children.length, 0);
});

test("a text is drawn as elements, and only a picture becomes one", async () => {
  const { view, panel } = open([{ kind: "text", more: false, blocks: [
    { kind: "h1", runs: [["", "Contrato"]] }, { kind: "p", align: "center", runs: [["bi", "forte"], ["", " fim"]] },
    { kind: "table", rows: [[[{ kind: "p", runs: [["", "a"]] }]]] },
    { kind: "image", src: "data:image/png;base64,AA" }, { kind: "image", src: "http://fora/x.png" },
  ] }]);
  await view.show("/a.docx");
  assert.equal(panel.all("h2")[0].textContent, "Contrato");
  assert.equal(panel.all("em")[0].all("strong")[0].textContent, "forte");
  assert.equal(panel.all("td")[0].textContent, "a");
  assert.deepEqual(panel.all("img").map((item) => item.src), ["data:image/png;base64,AA", undefined]);
});

test("a zip lists what it holds and can be unpacked; a refused file says why", async () => {
  const { view, panel, unpacked, press } = open([
    { kind: "archive", count: 1, size: 2100, locked: false, more: false, entries: [{ name: "a.txt", size: 2100 }] },
    { status: 422, reason: "old" }, { status: 422, reason: "other" }]);
  await view.show("/a.zip");
  assert.match(panel.textContent, /1 arquivo, 2,1 KB depois de extrair/);
  press("Extrair tudo");
  assert.deepEqual([unpacked, panel.children.length], [["/a.zip"], 0]);
  await view.show("/a.ppt");
  assert.match(panel.textContent, /formato antigo do PowerPoint \(\.ppt\)/);
  assert.doesNotMatch(panel.textContent, /\.doc,|\.xls,/);
  await view.show("/a.xls");
  assert.match(panel.textContent, /por dentro ele é de outro tipo/);
  assert.equal(panel.all("button").find((item) => item.textContent === "Extrair tudo").hidden, true);
});

test("opening goes through the Files window, and a folder takes the place back", () => {
  const appActivation = createAppActivationChannel();
  const seen = [];
  appActivation.subscribe((value) => seen.push([value.appId, value.target]));
  let active = null;
  const documents = createDocumentDesk({ appActivation, surface: { getActiveAppId: () => active } });
  const opener = createFileOpener({ appActivation, isAppAvailable: () => true, documents });
  assert.equal(opener.open("/Downloads/programa.exe"), false);
  for (const ending of ["doc", "xls", "ods", "odt", "ODP"]) assert.equal(documents.accepts(`/a.${ending}`), true);
  assert.equal(opener.open("/Downloads/conta.XLSX"), true);
  assert.deepEqual(seen, [["files", "/Downloads"]]);
  const shown = [];
  let closed = 0;
  const release = documents.attach({ show: (path) => shown.push(path), close: () => { closed += 1; } });
  active = "files";
  assert.equal(opener.open("/b.zip"), true);
  assert.deepEqual([shown, seen.length, closed], [["/Downloads/conta.XLSX", "/b.zip"], 1, 0]);
  appActivation.publish({ appId: "files", target: "/Imagens" });
  assert.equal(closed, 1);
  release();
  assert.equal(opener.open("/c.docx"), true);
  assert.equal(shown.length, 2);
});

test("columns are named like in any sheet", () => {
  assert.deepEqual([0, 25, 26, 99].map(columnName), ["A", "Z", "AA", "CV"]);
});

test("a Windows program asks first, and only the button opens it", async () => {
  const { panel } = open([]);
  panel.ownerDocument.createElement("x");
  const sent = [];
  let answer;
  const programs = { opens: (path) => /\.(stl|docx)$/i.test(path), ask: (path) => sent.push(["ask", path]), open: (path) => sent.push(["open", path]),
    subscribe: (listener) => { answer = listener; return () => { answer = null; }; } };
  const view = mountDocumentView({}, panel, { unpack() {}, programs });
  await view.show("/Downloads/jogo.exe");
  assert.deepEqual(sent, [["ask", "/Downloads/jogo.exe"]]);
  panel.children[0].isConnected = true;
  answer({ path: "/outro.exe", text: "Outro", action: "Abrir" });
  assert.match(panel.textContent, /Conferindo/);
  answer({ path: "/Downloads/jogo.exe", text: "Confia?", action: "Abrir" });
  assert.match(panel.textContent, /Confia\?/);
  panel.all("button").find((item) => item.textContent === "Abrir").onclick();
  assert.deepEqual(sent.at(-1), ["open", "/Downloads/jogo.exe"]);
  answer({ path: "/Downloads/jogo.exe", text: "Fechado.", action: null });
  assert.equal(panel.all("button").some((item) => item.textContent === "Abrir"), false);
  view.destroy();
  assert.equal(answer, null);
  const desk = createDocumentDesk({ appActivation: createAppActivationChannel(), surface: {}, programs });
  assert.deepEqual(["/a.exe", "/a.MSI", "/a.dll", "/a.STL"].map(desk.accepts), [true, true, false, true]);
});
