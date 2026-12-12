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

  // Destructive actions need two clicks: first arms, second confirms.
  // No native confirm() — it can be unavailable/blocked in the shell.
  function deleteButton(datasetKey, id, onDelete) {
    const b = button(doc, translate("ownerApps.common.delete"), datasetKey, id);
    let armed = false;
    listen(b, "click", async () => {
      if (!armed) { armed = true; b.textContent = translate("ownerApps.common.confirmDelete"); return; }
      await onDelete();
    });
    return b;
  }

  // ---- E-mail ----
  const mail = panels.mail;
  const mailTo = field(doc, translate("ownerApps.mail.to"), "mailTo");
  const mailSubject = field(doc, translate("ownerApps.mail.subject"), "mailSubject");
  const mailBody = field(doc, translate("ownerApps.mail.body"), "mailBody", true);
  const mailSend = button(doc, translate("ownerApps.mail.send"), "mailSend");
  const mailDraft = button(doc, translate("ownerApps.mail.draft"), "mailDraft");
  const mailRefresh = button(doc, translate("ownerApps.mail.refresh"), "mailRefresh");
  const mailSearch = field(doc, translate("ownerApps.common.search"), "mailSearch");
  const mailImport = make(doc, "input", "ordax-apps-input");
  mailImport.type = "file";
  mailImport.accept = ".eml,message/rfc822";
  mailImport.dataset.mailImport = "true";
  mailImport.setAttribute("aria-label", translate("ownerApps.mail.import"));
  const mailFolderRow = make(doc, "div", "ordax-apps-tabs");
  let mailFolder = "inbox";
  const mailFolderLabels = {
    inbox: "ownerApps.mail.folder.inbox", drafts: "ownerApps.mail.folder.drafts",
    sent: "ownerApps.mail.folder.sent", outbox: "ownerApps.mail.folder.outbox",
    trash: "ownerApps.mail.folder.trash",
  };
  for (const folder of Object.keys(mailFolderLabels)) {
    const fb = button(doc, translate(mailFolderLabels[folder]), "mailFolder", folder);
    listen(fb, "click", () => { mailFolder = folder; refreshMail(); });
    mailFolderRow.append(fb);
  }
  const mailListBox = make(doc, "div", "ordax-apps-listbox");
  mail.append(mailFolderRow, mailSearch.wrap, mailTo.wrap, mailSubject.wrap, mailBody.wrap,
    mailSend, mailDraft, mailRefresh, mailImport, mailListBox);
  async function refreshMail() {
    const result = await call("mail.list", { folder: mailFolder, query: mailSearch.input.value });
    if (!result) return;
    mailListBox.children.length = 0;
    listInto(mailListBox, result.messages ?? [], (li, m) => {
      const subject = m.subject || translate("ownerApps.mail.noSubject");
      const open = button(doc, translate("ownerApps.mail.open", { subject }), "mailOpen", m.id);
      listen(open, "click", async () => {
        const full = await call("mail.get", { id: m.id });
        if (!full) return;
        mailTo.input.value = full.message.to ?? "";
        mailSubject.input.value = full.message.subject ?? "";
        mailBody.input.value = full.message.body ?? "";
        if (!full.message.read) await call("mail.update", { id: m.id, read: true });
        setStatus(translate("ownerApps.mail.opened", { subject }));
      });
      const star = button(doc, translate(m.starred ? "ownerApps.mail.unstar" : "ownerApps.mail.star"), "mailStar", m.id);
      listen(star, "click", async () => {
        if (await call("mail.update", { id: m.id, starred: !m.starred })) {
          setStatus(translate("ownerApps.mail.updated")); refreshMail();
        }
      });
      const move = button(doc, translate(mailFolder === "trash"
        ? "ownerApps.mail.restore" : "ownerApps.mail.moveTrash"), "mailMove", m.id);
      listen(move, "click", async () => {
        if (await call("mail.update", { id: m.id, folder: mailFolder === "trash" ? "inbox" : "trash" })) {
          setStatus(translate("ownerApps.mail.updated")); refreshMail();
        }
      });
      const del = deleteButton("mailDelete", m.id, async () => {
        if (await call("mail.delete", { id: m.id })) {
          setStatus(translate("ownerApps.common.deleted")); refreshMail();
        }
      });
      li.append(open, star, move, del,
        make(doc, "span", "", translate("ownerApps.mail.meta", { sender: m.from || m.to || "", preview: m.preview ?? "" })));
    });
    setStatus(translate("ownerApps.mail.count", { count: (result.messages ?? []).length }));
  }
  listen(mailRefresh, "click", refreshMail);
  listen(mailImport, "change", async () => {
    const file = mailImport.files?.[0];
    if (!file || typeof file.arrayBuffer !== "function") return;
    const bytes = new Uint8Array(await file.arrayBuffer());
    let binary = "";
    for (let i = 0; i < bytes.length; i += 0x8000) {
      binary += String.fromCharCode(...bytes.subarray(i, i + 0x8000));
    }
    if (await call("mail.import", { dataBase64: btoa(binary) })) {
      mailFolder = "inbox";
      setStatus(translate("ownerApps.mail.imported")); refreshMail();
    }
  });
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
      const del = deleteButton("chatDelete", c.id, async () => {
        if (await call("chat.delete", { id: c.id })) {
          if (currentConversation === c.id) currentConversation = null;
          setStatus(translate("ownerApps.chat.deleted")); refreshChat();
        }
      });
      li.append(open, del, make(doc, "span", "", translate("ownerApps.chat.lastMessage", { lastMessage: c.lastMessage ?? "" })));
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
  const mediaSearch = field(doc, translate("ownerApps.common.search"), "mediaSearch");
  const playlistName = field(doc, translate("ownerApps.media.playlistName"), "playlistName");
  const playlistSave = button(doc, translate("ownerApps.media.playlistSave"), "playlistSave");
  const mediaPlayerBox = make(doc, "div", "ordax-apps-player");
  const mediaListBox = make(doc, "div", "ordax-apps-listbox");
  const playlistBox = make(doc, "div", "ordax-apps-listbox");
  media.append(mediaSearch.wrap, mediaRefresh, playlistName.wrap, playlistSave,
    mediaPlayerBox, mediaListBox, playlistBox);
  let mediaItems = [];
  let playlistSelection = [];
  let currentPlaylist = null;
  function playItem(item, queue = []) {
    // Retire the previous player first: pause + drop src aborts its
    // in-flight Range requests instead of buffering two files at once.
    for (const old of [...mediaPlayerBox.children]) {
      if (typeof old.pause === "function") old.pause();
      if (typeof old.removeAttribute === "function") old.removeAttribute("src");
      else old.src = "";
      if (typeof old.load === "function") old.load();
    }
    mediaPlayerBox.children.length = 0;
    const player = make(doc, item.kind === "video" ? "video" : "audio", "ordax-apps-media-element");
    player.controls = true;
    // Direct host URL, never a blob: the browser streams and seeks with
    // Range (206) and only fetches metadata up front, so a large film
    // neither downloads whole nor sits in player memory.
    player.preload = "metadata";
    if (item.kind === "video") player.playsInline = true;
    player.src = fileUrl(item.path);
    player.dataset.mediaPlayer = item.kind;
    const reportError = () =>
      setStatus(translate("ownerApps.media.playError", { name: item.name }));
    if (typeof player.addEventListener === "function") {
      player.addEventListener("error", reportError,
        { signal: listenerController.signal });
      if (queue.length) {
        player.addEventListener("ended", () => playItem(queue[0], queue.slice(1)),
          { signal: listenerController.signal });
      }
    }
    mediaPlayerBox.append(player);
    setStatus(translate("ownerApps.media.playing", { name: item.name }));
    if (typeof player.play === "function") {
      const started = player.play();
      if (started && typeof started.catch === "function") {
        started.catch(reportError);
      }
    }
  }
  async function refreshMedia() {
    const result = await call("media.list", { kind: "all", query: mediaSearch.input.value });
    if (!result) return;
    mediaItems = result.items ?? [];
    mediaListBox.children.length = 0;
    listInto(mediaListBox, mediaItems, (li, item) => {
      const play = button(doc, translate("ownerApps.media.play", { name: item.name }), "mediaPlay", item.id);
      listen(play, "click", () => playItem(item));
      const selected = playlistSelection.includes(item.id);
      const select = button(doc, translate(selected
        ? "ownerApps.media.playlistDeselect" : "ownerApps.media.playlistSelect",
        { name: item.name }), "playlistSelect", item.id);
      select.setAttribute("aria-pressed", selected ? "true" : "false");
      listen(select, "click", () => {
        playlistSelection = playlistSelection.includes(item.id)
          ? playlistSelection.filter((id) => id !== item.id)
          : [...playlistSelection, item.id];
        refreshMedia();
      });
      li.append(play, select);
    });
    playlistBox.children.length = 0;
    listInto(playlistBox, result.playlists ?? [], (li, playlist) => {
      const label = translate("ownerApps.media.playlistLabel",
        { name: playlist.name, count: (playlist.itemIds ?? []).length });
      const play = button(doc, translate("ownerApps.media.playlistPlay", { name: playlist.name }),
        "playlistPlay", playlist.id);
      listen(play, "click", () => {
        const queue = (playlist.itemIds ?? [])
          .map((id) => mediaItems.find((item) => item.id === id)).filter(Boolean);
        if (!queue.length) { setStatus(translate("ownerApps.media.playlistNeedItems")); return; }
        playItem(queue[0], queue.slice(1));
        setStatus(translate("ownerApps.media.playlistPlaying", { name: playlist.name }));
      });
      const edit = button(doc, translate("ownerApps.media.playlistEdit", { name: playlist.name }),
        "playlistEdit", playlist.id);
      listen(edit, "click", () => {
        currentPlaylist = playlist.id;
        playlistName.input.value = playlist.name;
        playlistSelection = [...(playlist.itemIds ?? [])];
        refreshMedia();
      });
      const del = deleteButton("playlistDelete", playlist.id, async () => {
        if (await call("playlist.delete", { id: playlist.id })) {
          if (currentPlaylist === playlist.id) currentPlaylist = null;
          setStatus(translate("ownerApps.media.playlistDeleted")); refreshMedia();
        }
      });
      li.append(make(doc, "strong", "", label), play, edit, del);
    });
    setStatus(translate("ownerApps.media.count", { count: mediaItems.length }));
  }
  listen(mediaRefresh, "click", refreshMedia);
  listen(playlistSave, "click", async () => {
    if (!playlistSelection.length) {
      setStatus(translate("ownerApps.media.playlistNeedItems")); return;
    }
    const r = await call("playlist.save", {
      id: currentPlaylist, name: playlistName.input.value, itemIds: playlistSelection,
    });
    if (r) {
      currentPlaylist = r.playlist.id;
      setStatus(translate("ownerApps.media.playlistSaved")); refreshMedia();
    }
  });

  // ---- Fotos + editor (canvas) ----
  const photos = panels.photos;
  const photosRefresh = button(doc, translate("ownerApps.photos.refresh"), "photosRefresh");
  const photosSearch = field(doc, translate("ownerApps.common.search"), "photosSearch");
  const photosBox = make(doc, "div", "ordax-apps-gallery");
  const editorBox = make(doc, "div", "ordax-apps-editor");
  const rotate = button(doc, translate("ownerApps.photos.rotate"), "photoRotate");
  const flip = button(doc, translate("ownerApps.photos.flip"), "photoFlip");
  const gray = button(doc, translate("ownerApps.photos.grayscale"), "photoGray");
  const saveEdited = button(doc, translate("ownerApps.photos.saveEdit"), "photoSave");
  photos.append(photosSearch.wrap, photosRefresh, photosBox, editorBox, rotate, flip, gray, saveEdited);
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
    if (r) {
      // The edited copy must show up in the gallery right away; before
      // this refresh it only appeared after a manual reload, so the
      // owner could not tell the save had produced a visible photo.
      await refreshPhotos();
      setStatus(translate("ownerApps.photos.editedSaved", { path: r.path }));
    }
  });
  async function refreshPhotos() {
    const result = await call("photos.list", { query: photosSearch.input.value });
    if (!result) return;
    photosBox.children.length = 0;
    listInto(photosBox, result.items ?? [], (li, item) => {
      const openPhoto = () => {
        editor = { path: item.path, name: item.name, rotation: 0, flipped: false, grayscale: false };
        drawEditor();
        setStatus(translate("ownerApps.photos.opened", { name: item.name }));
      };
      // A gallery of names alone is blind: camera file names
      // (IMG_2041.jpg) do not identify a photo. Each item renders its
      // own thumbnail through the same loopback file endpoint the
      // editor preview uses, and the thumbnail is a click target too.
      const thumb = make(doc, "img", "ordax-apps-photo-thumb");
      thumb.src = fileUrl(item.path);
      thumb.alt = item.name;
      thumb.loading = "lazy";
      thumb.dataset.photoThumb = item.id;
      listen(thumb, "click", openPhoto);
      const open = button(doc, item.name, "photoOpen", item.id);
      listen(open, "click", openPhoto);
      li.append(thumb, open);
    });
    setStatus(translate("ownerApps.photos.count", { count: (result.items ?? []).length }));
  }
  listen(photosRefresh, "click", refreshPhotos);

  // ---- Documentos ----
  const docs = panels.docs;
  const docTitle = field(doc, translate("ownerApps.docs.title"), "docTitle");
  const docKind = make(doc, "select", "ordax-apps-input");
  docKind.dataset.docKind = "true";
  for (const [value, key] of [["text", "ownerApps.docs.kindText"],
      ["sheet", "ownerApps.docs.kindSheet"], ["slides", "ownerApps.docs.kindSlides"]]) {
    const option = make(doc, "option", "", translate(key));
    option.value = value;
    docKind.append(option);
  }
  docKind.value = "text";
  const docBody = field(doc, translate("ownerApps.docs.body"), "docBody", true);
  const docSave = button(doc, translate("ownerApps.docs.save"), "docSave");
  const docNew = button(doc, translate("ownerApps.docs.new"), "docNew");
  const docsRefresh = button(doc, translate("ownerApps.docs.refresh"), "docsRefresh");
  const docsSearch = field(doc, translate("ownerApps.common.search"), "docsSearch");
  const docsListBox = make(doc, "div", "ordax-apps-listbox");
  const docExportButtons = ["md", "txt", "html", "csv"].map((format) => {
    const b = button(doc, translate("ownerApps.docs.export", { format }), "docExport", format);
    listen(b, "click", async () => {
      if (!currentDoc) { setStatus(translate("ownerApps.docs.needOpen")); return; }
      const r = await call("docs.export", { id: currentDoc, format });
      if (!r) return;
      // Real download when the shell supports it; the status line always
      // names the exported file so the result is never silent.
      if (typeof Blob === "function" && typeof URL?.createObjectURL === "function") {
        const url = URL.createObjectURL(new Blob([r.content], { type: "text/plain;charset=utf-8" }));
        const a = make(doc, "a");
        a.href = url;
        a.download = `${r.filename}.${r.format}`;
        if (typeof a.click === "function") a.click();
        URL.revokeObjectURL(url);
      }
      setStatus(translate("ownerApps.docs.exported", { filename: `${r.filename}.${r.format}` }));
    });
    return b;
  });
  docs.append(docsSearch.wrap, docTitle.wrap, docKind, docBody.wrap, docSave, docNew,
    docsRefresh, ...docExportButtons, docsListBox);
  let currentDoc = null;
  let armedDocDelete = null;
  async function refreshDocs() {
    const result = await call("docs.list", { query: docsSearch.input.value });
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
          docKind.value = full.document.kind ?? "text";
          docBody.input.value = full.document.kind === "sheet"
            ? (full.document.rows ?? []).map((r) => r.map((c) => c ?? "").join(";")).join("\n")
            : full.document.kind === "slides"
              ? (full.document.slides ?? []).map((sl) => [sl.title, sl.body].filter(Boolean).join("\n")).join("\n\n")
              : (full.document.body ?? "");
          setStatus(translate("ownerApps.docs.opened", { title: d.title }));
        }
      });
      const del = button(doc, translate("ownerApps.docs.delete"), "docDelete", d.id);
      listen(del, "click", async () => {
        if (armedDocDelete !== d.id) {
          armedDocDelete = d.id;
          del.textContent = translate("ownerApps.docs.deleteConfirm");
          setStatus(translate("ownerApps.docs.deleteHint", { title: d.title }));
          return;
        }
        armedDocDelete = null;
        if (await call("docs.delete", { id: d.id })) {
          if (currentDoc === d.id) currentDoc = null;
          setStatus(translate("ownerApps.docs.deleted", { title: d.title })); refreshDocs();
        }
      });
      li.append(open, del);
    });
  }
  listen(docsRefresh, "click", refreshDocs);
  listen(docNew, "click", () => { currentDoc = null; docTitle.input.value = ""; docBody.input.value = ""; docKind.value = "text"; });
  listen(docSave, "click", async () => {
    const kind = docKind.value || "text";
    const text = docBody.input.value;
    const payload = { id: currentDoc, title: docTitle.input.value, kind, body: text };
    if (kind === "sheet") {
      payload.rows = text.split("\n").filter((l) => l.length)
        .map((l) => l.split(/[;\t]/).map((c) => {
          const v = c.trim();
          return v !== "" && Number.isFinite(Number(v.replace(",", "."))) && /^-?\d/.test(v)
            ? Number(v.replace(",", ".")) : v;
        }));
    } else if (kind === "slides") {
      payload.slides = text.split(/\n\s*\n/).filter((b) => b.trim()).map((b) => {
        const [title, ...rest] = b.split("\n");
        return { title: title.trim(), body: rest.join("\n").trim() };
      });
    }
    const r = await call("docs.save", payload);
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
