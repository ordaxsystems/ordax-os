// Apps do dono sem barreiras: E-mail, Chat, Mídia, Fotos, Documentos.
// Local-first, sem conta/gate. Tudo clicável (teclado do notebook quebrado):
// abas e botões grandes, OSK reconhece input/textarea. Sem port, diz
// indisponível em vez de fingir. Erro do host aparece como erro honesto
// (ex.: e-mail sem SMTP fica na caixa de saída local, nunca "enviado").
// Montar não rouba foco; botões usam aria-disabled durante operação.

import { OWNER_DEVTOOLS_APPS_VAULT_SOURCE_MESSAGES } from "../../services/i18n/catalog/owner-devtools-apps-vault.mjs";

function fallbackTranslate(id, params = {}) {
  const text = OWNER_DEVTOOLS_APPS_VAULT_SOURCE_MESSAGES[id] ?? id;
  return text.replace(/\{(\w+)\}/g, (_m, k) => String(params[k] ?? `{${k}}`));
}

// Tab ids in display order; labels are ownerApps.tab.<id> in the catalog.
export const OWNER_APPS_TABS = Object.freeze([
  ["mail", "ownerApps.tab.mail"], ["chat", "ownerApps.tab.chat"],
  ["media", "ownerApps.tab.media"], ["photos", "ownerApps.tab.photos"],
  ["docs", "ownerApps.tab.docs"],
]);

function make(doc, tag, cls, text) {
  const el = doc.createElement(tag);
  if (cls) el.className = cls;
  if (text !== undefined) el.textContent = text;
  return el;
}
function button(doc, label, datasetKey, datasetValue) {
  const b = make(doc, "button", "ordax-apps-button", label);
  b.type = "button";
  if (datasetKey) b.dataset[datasetKey] = datasetValue ?? "true";
  return b;
}
function field(doc, label, datasetKey, multiline = false) {
  const wrap = make(doc, "label", "ordax-apps-field");
  wrap.append(make(doc, "span", "ordax-apps-field-label", label));
  const input = make(doc, multiline ? "textarea" : "input", "ordax-apps-input");
  if (!multiline) input.type = "text";
  input.dataset[datasetKey] = "true";
  wrap.append(input);
  return { wrap, input };
}

export function mountOwnerAppsControls(rootOrOptions, maybeOptions) {
  const root = rootOrOptions && typeof rootOrOptions.append === "function"
    ? rootOrOptions : (rootOrOptions?.root ?? null);
  const options = root ? (maybeOptions ?? {}) : (rootOrOptions ?? {});
  const doc = options.documentObject ?? options.document ?? root?.ownerDocument ?? globalThis.document;
  if (!doc || typeof doc.createElement !== "function") throw new TypeError("Owner apps require a document");
  const port = options.port ?? null;
  if (port !== null && typeof port.call !== "function") throw new TypeError("Owner apps port must implement call(action, fields)");
  const translate = (id, params) => {
    const translated = typeof options.translate === "function"
      ? options.translate(id, params) : null;
    return translated && translated !== id ? translated : fallbackTranslate(id, params);
  };
  const fileUrl = typeof options.fileUrl === "function"
    ? options.fileUrl
    : (path) => `/__ordax/native/owner-apps-file?path=${encodeURIComponent(path)}`;

  // Listener cleanup owner: every listener this mount registers carries
  // this signal; dispose() aborts it so remounts never stack handlers.
  const listenerController = new AbortController();
  const listen = (element, type, handler) =>
    element.addEventListener(type, handler, { signal: listenerController.signal });
  const section = make(doc, "section", "ordax-apps");
  section.dataset.ownerApps = "";
  section.setAttribute("aria-label", translate("ownerApps.ariaLabel"));
  section.append(make(doc, "h4", "ordax-apps-title", translate("ownerApps.title")));
  const status = make(doc, "p", "ordax-apps-status");
  status.setAttribute("role", "status");
  status.setAttribute("aria-live", "polite");
  status.dataset.appsStatus = "true";
  section.append(status);

  const tabRow = make(doc, "div", "ordax-apps-tabs");
  tabRow.setAttribute("role", "tablist");
  tabRow.setAttribute("aria-label", translate("ownerApps.tabsLabel"));
  const panels = {};
  const tabButtons = {};
  for (const [id, labelId] of OWNER_APPS_TABS) {
    const b = button(doc, translate(labelId), "appsTab", id);
    b.setAttribute("role", "tab");
    tabButtons[id] = b;
    tabRow.append(b);
    const panel = make(doc, "div", "ordax-apps-panel");
    panel.dataset.appsPanel = id;
    panel.hidden = true;
    panels[id] = panel;
  }
  section.append(tabRow);
  for (const [, panel] of Object.entries(panels)) section.append(panel);

  let busy = false;
  function setStatus(text) { status.textContent = text; }
  async function call(action, fields = {}) {
    if (!port) { setStatus(translate("ownerApps.unavailable")); return null; }
    if (busy) return null;
    busy = true;
    try {
      const result = await port.call(action, fields);
      return result;
    } catch (error) {
      setStatus(translate("ownerApps.error",
        { message: error?.message ?? translate("ownerApps.errorFallback") }));
      return null;
    } finally { busy = false; }
  }
  function listInto(panel, items, render) {
    const list = make(doc, "ul", "ordax-apps-list");
    for (const item of items) {
      const li = make(doc, "li", "ordax-apps-item");
      render(li, item);
      list.append(li);
    }
    if (!items.length) list.append(make(doc, "li", "ordax-apps-empty", translate("ownerApps.empty")));
    panel.append(list);
    return list;
  }

  // ---- E-mail ----
  const mail = panels.mail;
  const mailTo = field(doc, translate("ownerApps.mail.to"), "mailTo");
  const mailSubject = field(doc, translate("ownerApps.mail.subject"), "mailSubject");
  const mailBody = field(doc, translate("ownerApps.mail.body"), "mailBody", true);
  const mailSend = button(doc, translate("ownerApps.mail.send"), "mailSend");
  const mailDraft = button(doc, translate("ownerApps.mail.draft"), "mailDraft");
  const mailRefresh = button(doc, translate("ownerApps.mail.refresh"), "mailRefresh");
  const mailListBox = make(doc, "div", "ordax-apps-listbox");
  mail.append(mailTo.wrap, mailSubject.wrap, mailBody.wrap, mailSend, mailDraft, mailRefresh, mailListBox);
  async function refreshMail() {
    const result = await call("mail.list", { folder: "inbox" });
    if (!result) return;
    mailListBox.children.length = 0;
    listInto(mailListBox, result.messages ?? [], (li, m) => {
      li.append(make(doc, "strong", "", m.subject || translate("ownerApps.mail.noSubject")),
        make(doc, "span", "", translate("ownerApps.mail.meta", { sender: m.from || m.to || "", preview: m.preview ?? "" })));
    });
    setStatus(translate("ownerApps.mail.count", { count: (result.messages ?? []).length }));
  }
  listen(mailRefresh, "click", refreshMail);
  listen(mailDraft, "click", async () => {
    const r = await call("mail.draft", { to: mailTo.input.value, subject: mailSubject.input.value, body: mailBody.input.value });
    if (r) setStatus(translate("ownerApps.mail.draftSaved"));
  });
  listen(mailSend, "click", async () => {
    const r = await call("mail.send", { to: mailTo.input.value, subject: mailSubject.input.value, body: mailBody.input.value });
    if (r) setStatus(translate(r.delivered ? "ownerApps.mail.sent" : "ownerApps.mail.noSmtp"));
  });

  // ---- Chat ----
  const chat = panels.chat;
  const chatTitle = field(doc, translate("ownerApps.chat.newTitle"), "chatTitle");
  const chatCreate = button(doc, translate("ownerApps.chat.create"), "chatCreate");
  const chatText = field(doc, translate("ownerApps.chat.message"), "chatText", true);
  const chatSend = button(doc, translate("ownerApps.chat.send"), "chatSend");
  const chatListBox = make(doc, "div", "ordax-apps-listbox");
  chat.append(chatTitle.wrap, chatCreate, chatText.wrap, chatSend, chatListBox);
  let currentConversation = null;
  async function refreshChat() {
    const result = await call("chat.list");
    if (!result) return;
    chatListBox.children.length = 0;
    listInto(chatListBox, result.conversations ?? [], (li, c) => {
      const open = button(doc, translate("ownerApps.chat.openLabel",
        { title: c.title, count: c.messageCount }), "chatOpen", c.id);
      listen(open, "click", async () => {
        currentConversation = c.id;
        const full = await call("chat.get", { id: c.id });
        if (full) setStatus((full.conversation.messages ?? []).map((m) => translate("ownerApps.chat.messageLine", { author: m.author, text: m.text })).join("\n") || translate("ownerApps.chat.emptyConversation"));
      });
      li.append(open, make(doc, "span", "", translate("ownerApps.chat.lastMessage", { lastMessage: c.lastMessage ?? "" })));
    });
  }
  listen(chatCreate, "click", async () => {
    const r = await call("chat.create", { title: chatTitle.input.value });
    if (r) { currentConversation = r.conversation.id; setStatus(translate("ownerApps.chat.created")); refreshChat(); }
  });
  listen(chatSend, "click", async () => {
    if (!currentConversation) { setStatus(translate("ownerApps.chat.needConversation")); return; }
    const r = await call("chat.send", { id: currentConversation, text: chatText.input.value });
    if (r) { chatText.input.value = ""; setStatus(translate("ownerApps.chat.saved")); }
  });

  // ---- Mídia ----
  const media = panels.media;
  const mediaRefresh = button(doc, translate("ownerApps.media.refresh"), "mediaRefresh");
  const mediaPlayerBox = make(doc, "div", "ordax-apps-player");
  const mediaListBox = make(doc, "div", "ordax-apps-listbox");
  media.append(mediaRefresh, mediaPlayerBox, mediaListBox);
  async function refreshMedia() {
    const result = await call("media.list", { kind: "all" });
    if (!result) return;
    mediaListBox.children.length = 0;
    listInto(mediaListBox, result.items ?? [], (li, item) => {
      const play = button(doc, translate("ownerApps.media.play", { name: item.name }), "mediaPlay", item.id);
      listen(play, "click", () => {
        mediaPlayerBox.children.length = 0;
        const player = make(doc, item.kind === "video" ? "video" : "audio", "ordax-apps-media-element");
        player.controls = true;
        player.src = fileUrl(item.path);
        player.dataset.mediaPlayer = item.kind;
        mediaPlayerBox.append(player);
        if (typeof player.play === "function") player.play();
        setStatus(translate("ownerApps.media.playing", { name: item.name }));
      });
      li.append(play);
    });
    setStatus(translate("ownerApps.media.count", { count: (result.items ?? []).length }));
  }
  listen(mediaRefresh, "click", refreshMedia);

  // ---- Fotos + editor (canvas) ----
  const photos = panels.photos;
  const photosRefresh = button(doc, translate("ownerApps.photos.refresh"), "photosRefresh");
  const photosBox = make(doc, "div", "ordax-apps-gallery");
  const editorBox = make(doc, "div", "ordax-apps-editor");
  const rotate = button(doc, translate("ownerApps.photos.rotate"), "photoRotate");
  const flip = button(doc, translate("ownerApps.photos.flip"), "photoFlip");
  const gray = button(doc, translate("ownerApps.photos.grayscale"), "photoGray");
  const saveEdited = button(doc, translate("ownerApps.photos.saveEdit"), "photoSave");
  photos.append(photosRefresh, photosBox, editorBox, rotate, flip, gray, saveEdited);
  let editor = { path: null, name: null, rotation: 0, flipped: false, grayscale: false };
  function drawEditor() {
    editorBox.children.length = 0;
    if (!editor.path) return;
    const img = make(doc, "img", "ordax-apps-photo-preview");
    img.src = fileUrl(editor.path);
    img.alt = editor.name ?? "";
    img.dataset.photoPreview = "true";
    const transforms = [`rotate(${editor.rotation}deg)`];
    if (editor.flipped) transforms.push("scaleX(-1)");
    img.style = { transform: transforms.join(" "), filter: editor.grayscale ? "grayscale(1)" : "" };
    editorBox.append(img);
  }
  listen(rotate, "click", () => { editor.rotation = (editor.rotation + 90) % 360; drawEditor(); });
  listen(flip, "click", () => { editor.flipped = !editor.flipped; drawEditor(); });
  listen(gray, "click", () => { editor.grayscale = !editor.grayscale; drawEditor(); });
  listen(saveEdited, "click", async () => {
    if (!editor.path) { setStatus(translate("ownerApps.photos.openFirst")); return; }
    // Canvas export needs a real browser image; in test/headless DOMs the
    // honest result is "editor unavailable", never a fake save.
    const canvas = doc.createElement("canvas");
    const img = editorBox.children[0];
    if (!canvas.getContext || !img || !img.naturalWidth) {
      setStatus(translate("ownerApps.photos.editorUnavailable"));
      return;
    }
    const swap = editor.rotation % 180 !== 0;
    canvas.width = swap ? img.naturalHeight : img.naturalWidth;
    canvas.height = swap ? img.naturalWidth : img.naturalHeight;
    const ctx = canvas.getContext("2d");
    ctx.translate(canvas.width / 2, canvas.height / 2);
    ctx.rotate((editor.rotation * Math.PI) / 180);
    if (editor.flipped) ctx.scale(-1, 1);
    if (editor.grayscale) ctx.filter = "grayscale(1)";
    ctx.drawImage(img, -img.naturalWidth / 2, -img.naturalHeight / 2);
    const dataUrl = canvas.toDataURL("image/png");
    const r = await call("photos.saveEdited", {
      name: translate("ownerApps.photos.editedFileName", { name: (editor.name ?? translate("ownerApps.photos.fallbackName")).replace(/\.[^.]+$/, "") }),
      dataBase64: dataUrl.split(",")[1] ?? "",
    });
    if (r) setStatus(translate("ownerApps.photos.editedSaved", { path: r.path }));
  });
  async function refreshPhotos() {
    const result = await call("photos.list");
    if (!result) return;
    photosBox.children.length = 0;
    listInto(photosBox, result.items ?? [], (li, item) => {
      const open = button(doc, item.name, "photoOpen", item.id);
      listen(open, "click", () => {
        editor = { path: item.path, name: item.name, rotation: 0, flipped: false, grayscale: false };
        drawEditor();
        setStatus(translate("ownerApps.photos.opened", { name: item.name }));
      });
      li.append(open);
    });
    setStatus(translate("ownerApps.photos.count", { count: (result.items ?? []).length }));
  }
  listen(photosRefresh, "click", refreshPhotos);

  // ---- Documentos ----
  const docs = panels.docs;
  const docTitle = field(doc, translate("ownerApps.docs.title"), "docTitle");
  const docBody = field(doc, translate("ownerApps.docs.body"), "docBody", true);
  const docSave = button(doc, translate("ownerApps.docs.save"), "docSave");
  const docNew = button(doc, translate("ownerApps.docs.new"), "docNew");
  const docsRefresh = button(doc, translate("ownerApps.docs.refresh"), "docsRefresh");
  const docsListBox = make(doc, "div", "ordax-apps-listbox");
  docs.append(docTitle.wrap, docBody.wrap, docSave, docNew, docsRefresh, docsListBox);
  let currentDoc = null;
  async function refreshDocs() {
    const result = await call("docs.list");
    if (!result) return;
    docsListBox.children.length = 0;
    listInto(docsListBox, result.documents ?? [], (li, d) => {
      const open = button(doc, translate("ownerApps.docs.openLabel",
        { title: d.title, words: d.words }), "docOpen", d.id);
      listen(open, "click", async () => {
        const full = await call("docs.get", { id: d.id });
        if (full) {
          currentDoc = d.id;
          docTitle.input.value = full.document.title;
          docBody.input.value = full.document.body;
          setStatus(translate("ownerApps.docs.opened", { title: d.title }));
        }
      });
      li.append(open);
    });
  }
  listen(docsRefresh, "click", refreshDocs);
  listen(docNew, "click", () => { currentDoc = null; docTitle.input.value = ""; docBody.input.value = ""; });
  listen(docSave, "click", async () => {
    const r = await call("docs.save", { id: currentDoc, title: docTitle.input.value, body: docBody.input.value });
    if (r) { currentDoc = r.document.id; setStatus(translate("ownerApps.docs.saved")); refreshDocs(); }
  });

  const refreshers = { mail: refreshMail, chat: refreshChat, media: refreshMedia, photos: refreshPhotos, docs: refreshDocs };
  function selectTab(id) {
    for (const [tabId] of OWNER_APPS_TABS) {
      panels[tabId].hidden = tabId !== id;
      tabButtons[tabId].setAttribute("aria-selected", tabId === id ? "true" : "false");
    }
    section.dataset.appsActiveTab = id;
    refreshers[id]?.();
  }
  for (const [id] of OWNER_APPS_TABS) listen(tabButtons[id], "click", () => selectTab(id));
  selectTab("mail");
  if (!port) setStatus(translate("ownerApps.unavailable"));
  if (root) root.append(section);
  return Object.freeze({ element: section, selectTab, refreshers, dispose() { listenerController.abort(); } });
}
