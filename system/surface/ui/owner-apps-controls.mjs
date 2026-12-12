// Apps do dono sem barreiras: E-mail, Chat, Mídia, Fotos, Documentos.
// Local-first, sem conta/gate. Tudo clicável (teclado do notebook quebrado):
// abas e botões grandes, OSK reconhece input/textarea. Sem port, diz
// indisponível em vez de fingir. Erro do host aparece como erro honesto
// (ex.: e-mail sem SMTP fica na caixa de saída local, nunca "enviado").
// Montar não rouba foco; botões usam aria-disabled durante operação.

import { OWNER_DEVTOOLS_APPS_VAULT_SOURCE_MESSAGES } from "../../services/i18n/catalog/owner-devtools-apps-vault.mjs";
import { matchesSearchQuery } from "../../services/surface/search-match.mjs";

function fallbackTranslate(id, params = {}) {
  const text = OWNER_DEVTOOLS_APPS_VAULT_SOURCE_MESSAGES[id] ?? id;
  return text.replace(/\{(\w+)\}/g, (_m, k) => String(params[k] ?? `{${k}}`));
}

// Media clock text: m:ss under an hour, h:mm:ss above. Unknown or live
// durations (NaN/Infinity/negative) render as --:--, never a fake number.
export function formatMediaTime(seconds) {
  const total = Number(seconds);
  if (!Number.isFinite(total) || total < 0) return "--:--";
  const whole = Math.floor(total);
  const ss = String(whole % 60).padStart(2, "0");
  const mm = Math.floor(whole / 60) % 60;
  const hh = Math.floor(whole / 3600);
  return hh > 0 ? `${hh}:${String(mm).padStart(2, "0")}:${ss}` : `${mm}:${ss}`;
}

// Sheet text <-> rows. The editor renders stored numbers with String(n)
// (dot decimal, no grouping, no leading zeros), so the reader only accepts
// the canonical forms that rendering can produce, plus the pt-BR forms the
// owner types by hand (decimal comma and grouped "1.234,56"). Anything else
// stays text: guessing with Number() after a single comma swap corrupted
// the read ("007" became 7, "1e5" became 100000).
export function parseSheetCellText(raw) {
  const v = String(raw ?? "").trim();
  if (/^-?(0|[1-9]\d*)(\.\d+)?$/.test(v)) return Number(v);
  if (/^-?(0|[1-9]\d*),\d+$/.test(v)) return Number(v.replace(",", "."));
  if (/^-?[1-9]\d{0,2}(\.\d{3})+,\d+$/.test(v)) return Number(v.replace(/\./g, "").replace(",", "."));
  return v;
}
// Text cells carry the grammar's own delimiters, so render and parse are
// exact inverses only with CSV-style quoting: a text cell containing
// ";", tab, a newline, a quote, or leading/trailing whitespace is wrapped
// in '"' with inner quotes doubled, and the parser reads quoted cells
// verbatim (never trimmed, never number-parsed). Hand-typed text keeps
// working as before: unquoted cells split on ";" or tab and go through
// parseSheetCellText.
function sheetCellNeedsQuotes(value) {
  return /[;\t\r\n\u0022]/.test(value) || value !== value.trim();
}
export function parseSheetText(text) {
  const source = String(text ?? "");
  const rows = [];
  let row = [], cell = "", quoted = false, cellQuoted = false, lineHasChars = false;
  const endCell = () => {
    row.push(cellQuoted ? cell : parseSheetCellText(cell));
    cell = ""; cellQuoted = false;
  };
  const endRow = () => {
    endCell();
    if (lineHasChars) rows.push(row);
    row = []; lineHasChars = false;
  };
  for (let i = 0; i < source.length; i += 1) {
    const ch = source[i];
    if (quoted) {
      if (ch === '"') {
        if (source[i + 1] === '"') { cell += '"'; i += 1; } else quoted = false;
      } else cell += ch;
    } else if (ch === '"' && cell === "" && !cellQuoted) {
      quoted = true; cellQuoted = true; lineHasChars = true;
    } else if (ch === ";" || ch === "\t") {
      endCell(); lineHasChars = true;
    } else if (ch === "\n" || ch === "\r") {
      if (ch === "\r" && source[i + 1] === "\n") i += 1;
      endRow();
    } else {
      cell += ch; lineHasChars = true;
    }
  }
  if (cell !== "" || cellQuoted || row.length) endRow();
  return rows;
}
export function sheetRowsToText(rows) {
  return (rows ?? []).map((r) => (r ?? []).map((c) => {
    if (c === null || c === undefined) return "";
    if (typeof c !== "string") return String(c);
    return sheetCellNeedsQuotes(c) ? `"${c.replace(/"/g, '""')}"` : c;
  }).join(";")).join("\n");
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
  // Storage can throw on access alone (opaque origin); resolve it once,
  // guarded, and treat "no storage" as session-only memory, never a crash.
  const storage = options.storage ?? (() => {
    try { return globalThis.localStorage ?? null; } catch { return null; }
  })();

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
  function listInto(panel, items, render, emptyText) {
    const list = make(doc, "ul", "ordax-apps-list");
    for (const item of items) {
      const li = make(doc, "li", "ordax-apps-item");
      render(li, item);
      list.append(li);
    }
    if (!items.length) list.append(make(doc, "li", "ordax-apps-empty", emptyText ?? translate("ownerApps.empty")));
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
  const mailSearch = field(doc, translate("ownerApps.mail.search"), "mailSearch");
  const mailSearchButton = button(doc, translate("ownerApps.mail.searchButton"), "mailSearchButton");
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
  mail.append(mailFolderRow, mailSearch.wrap, mailSearchButton, mailTo.wrap, mailSubject.wrap, mailBody.wrap,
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
    if (mailSearch.input.value.trim()) {
      setStatus(translate("ownerApps.mail.searchCount",
        { count: (result.messages ?? []).length, total: result.total ?? (result.messages ?? []).length }));
    } else {
      setStatus(translate("ownerApps.mail.count", { count: (result.messages ?? []).length }));
    }
  }
  listen(mailRefresh, "click", refreshMail);
  listen(mailSearchButton, "click", refreshMail);
  listen(mailSearch.input, "keydown", (event) => {
    if (event.key === "Enter") { event.preventDefault(); refreshMail(); }
  });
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
  // UNIÃO do player: UM só dono do player corrente (currentPlayer/
  // currentItem) e UM só ponto de criação (playQueueItem). playMediaItem
  // (recentes/favoritos) e a fila de playlist passam pelo mesmo ponto.
  // mediaItems/renderMedia únicos, em camadas: filtro de busca local
  // (nome+pasta) -> ordenação persistida -> listas; as faixas de
  // Favoritos e Recentes são irmãs da lista principal.
  const media = panels.media;
  const mediaRefresh = button(doc, translate("ownerApps.media.refresh"), "mediaRefresh");
  const mediaSearch = field(doc, translate("ownerApps.common.search"), "mediaSearch");
  const mediaSortButtons = {
    name: button(doc, translate("ownerApps.media.sortName"), "mediaSort", "name"),
    recent: button(doc, translate("ownerApps.media.sortRecent"), "mediaSort", "recent"),
    size: button(doc, translate("ownerApps.media.sortSize"), "mediaSort", "size"),
  };
  const mediaLoopToggle = button(doc, translate("ownerApps.media.loop"), "mediaLoop");
  const mediaPrev = button(doc, translate("ownerApps.media.previous"), "mediaPrev");
  const mediaNext = button(doc, translate("ownerApps.media.next"), "mediaNext");
  const mediaFullscreen = button(doc, translate("ownerApps.media.fullscreen"), "mediaFullscreen");
  mediaFullscreen.hidden = true;
  mediaFullscreen.setAttribute("aria-pressed", "false");
  const mediaPip = button(doc, translate("ownerApps.media.pip"), "mediaPip");
  mediaPip.hidden = true;
  mediaPip.setAttribute("aria-pressed", "false");
  const playlistName = field(doc, translate("ownerApps.media.playlistName"), "playlistName");
  const playlistSave = button(doc, translate("ownerApps.media.playlistSave"), "playlistSave");
  const mediaPlayerBox = make(doc, "div", "ordax-apps-player");
  const mediaFavoritesBox = make(doc, "div", "ordax-apps-favorites");
  const mediaRecentsBox = make(doc, "div", "ordax-apps-recents");
  const mediaListBox = make(doc, "div", "ordax-apps-listbox");
  const playlistBox = make(doc, "div", "ordax-apps-listbox");
  media.append(mediaSearch.wrap, mediaRefresh,
    mediaSortButtons.name, mediaSortButtons.recent, mediaSortButtons.size,
    mediaLoopToggle, mediaPrev, mediaNext, mediaFullscreen, mediaPip,
    playlistName.wrap, playlistSave,
    mediaPlayerBox, mediaFavoritesBox, mediaRecentsBox, mediaListBox, playlistBox);
  let mediaItems = [];
  let playlistSelection = [];
  let currentPlaylist = null;
  let currentPlayer = null;
  let currentItem = null;
  let mediaQueue = [];
  let mediaQueueIndex = -1;

  // Preferências do player: vivem no dono, não no elemento descartável —
  // cada Play cria um elemento novo, nascido com os padrões do navegador.
  // Tudo persistido fail-soft no storage da Surface (o `storage` já
  // resolvido no topo, que pode ser null ou lançar: degrada p/ a sessão).
  const MEDIA_FAVORITES_KEY = "ordax.owner-media-favorites.v1";
  const MEDIA_RECENTS_KEY = "ordax.owner-media-recents.v1";
  const MEDIA_RECENTS_LIMIT = 10;
  const MEDIA_SORT_KEY = "ordax.owner-media-sort.v1";
  const MEDIA_LOOP_KEY = "ordax.owner-media-loop.v1";
  const MEDIA_VOLUME_KEY = "ordax.owner-media-volume.v1";
  const MEDIA_RATE_KEY = "ordax.owner-media-rate.v1";
  const MEDIA_PROGRESS_KEY = "ordax.owner-media-progress.v1";
  const loadIdList = (key, limit = Infinity) => {
    try {
      const parsed = JSON.parse(storage?.getItem(key) ?? "null");
      if (!Array.isArray(parsed)) return [];
      return [...new Set(parsed.filter((id) => typeof id === "string" && id !== ""))].slice(0, limit);
    } catch { return []; }
  };
  const saveIdList = (key, ids) => {
    try { storage?.setItem(key, JSON.stringify(ids)); } catch { /* fail-soft */ }
  };
  let mediaFavorites = loadIdList(MEDIA_FAVORITES_KEY);
  const isMediaFavorite = (item) => mediaFavorites.includes(item.id);
  let mediaRecents = loadIdList(MEDIA_RECENTS_KEY, MEDIA_RECENTS_LIMIT);
  function recordMediaRecent(item) {
    mediaRecents = [item.id, ...mediaRecents.filter((id) => id !== item.id)]
      .slice(0, MEDIA_RECENTS_LIMIT);
    saveIdList(MEDIA_RECENTS_KEY, mediaRecents);
  }
  const MEDIA_SORT_KEYS = Object.keys(mediaSortButtons);
  const MEDIA_SORT_CRITERION = {
    name: "ownerApps.media.criterionName",
    recent: "ownerApps.media.criterionRecent",
    size: "ownerApps.media.criterionSize",
  };
  let mediaSort = (() => {
    try {
      const parsed = JSON.parse(storage?.getItem(MEDIA_SORT_KEY) ?? "null");
      if (parsed && MEDIA_SORT_KEYS.includes(parsed.key)
        && (parsed.direction === 1 || parsed.direction === -1)) {
        return { key: parsed.key, direction: parsed.direction };
      }
    } catch { /* corrupt storage falls back to scan order */ }
    return null;
  })();
  const mediaNameCollator = new Intl.Collator("pt-BR", { sensitivity: "base", numeric: true });
  function sortedMediaItems(items) {
    if (!mediaSort) return items;
    const numeric = (v) => (typeof v === "number" && Number.isFinite(v) ? v : 0);
    const compare = {
      name: (a, b) => mediaNameCollator.compare(String(a.name ?? ""), String(b.name ?? "")),
      recent: (a, b) => numeric(b.modifiedAt) - numeric(a.modifiedAt),
      size: (a, b) => numeric(b.size) - numeric(a.size),
    }[mediaSort.key];
    return items
      .map((item, index) => ({ item, index }))
      .sort((x, y) => mediaSort.direction * compare(x.item, y.item) || x.index - y.index)
      .map(({ item }) => item);
  }
  let mediaLoop = (() => {
    try {
      const parsed = JSON.parse(storage?.getItem(MEDIA_LOOP_KEY) ?? "null");
      return parsed?.loop === true;
    } catch { return false; }
  })();
  function renderMediaLoop() {
    mediaLoopToggle.setAttribute("aria-pressed", mediaLoop ? "true" : "false");
    mediaLoopToggle.className = mediaLoop
      ? "ordax-apps-button ordax-apps-button-active" : "ordax-apps-button";
  }
  renderMediaLoop();
  listen(mediaLoopToggle, "click", () => {
    mediaLoop = !mediaLoop;
    try { storage?.setItem(MEDIA_LOOP_KEY, JSON.stringify({ loop: mediaLoop })); } catch { /* fail-soft */ }
    renderMediaLoop();
    if (currentPlayer) { try { currentPlayer.loop = mediaLoop; } catch { /* not ready */ } }
    setStatus(translate(mediaLoop ? "ownerApps.media.loopOn" : "ownerApps.media.loopOff"));
  });
  const mediaVolumeState = (() => {
    try {
      const parsed = JSON.parse(storage?.getItem(MEDIA_VOLUME_KEY) ?? "null");
      const volume = Number(parsed?.volume);
      return {
        volume: Number.isFinite(volume) ? Math.min(1, Math.max(0, volume)) : 1,
        muted: parsed?.muted === true,
      };
    } catch { return { volume: 1, muted: false }; }
  })();
  const clampMediaRate = (value) => {
    const rate = Number(value);
    return Number.isFinite(rate) && rate > 0 ? Math.min(4, Math.max(0.25, rate)) : 1;
  };
  let mediaRate = (() => {
    try {
      const parsed = JSON.parse(storage?.getItem(MEDIA_RATE_KEY) ?? "null");
      return clampMediaRate(parsed?.rate);
    } catch { return 1; }
  })();
  const mediaProgress = (() => {
    try {
      const parsed = JSON.parse(storage?.getItem(MEDIA_PROGRESS_KEY) ?? "null");
      return parsed && typeof parsed === "object" && !Array.isArray(parsed) ? parsed : {};
    } catch { return {}; }
  })();
  function persistMediaProgress() {
    try { storage?.setItem(MEDIA_PROGRESS_KEY, JSON.stringify(mediaProgress)); } catch { /* fail-soft */ }
  }
  function rememberMediaProgress(path, player) {
    const t = Number(player?.currentTime);
    if (!path || !Number.isFinite(t) || t <= 0) return;
    mediaProgress[path] = Math.floor(t);
    persistMediaProgress();
  }
  function resumeMediaProgress(path, player) {
    const saved = Number(mediaProgress[path]);
    if (!Number.isFinite(saved) || saved <= 0) return;
    const d = Number(player?.duration);
    if (Number.isFinite(d) && d > 0 && saved >= d - 10) {
      delete mediaProgress[path];
      persistMediaProgress();
      return;
    }
    try { player.currentTime = saved; } catch { /* element not ready yet */ }
  }

  function retireMediaPlayer() {
    for (const old of [...mediaPlayerBox.children]) {
      if (!old?.dataset?.mediaPlayer) continue;
      if (typeof old.pause === "function") old.pause();
      if (typeof old.removeAttribute === "function") old.removeAttribute("src");
      else old.src = "";
      if (typeof old.load === "function") old.load();
    }
    mediaPlayerBox.children.length = 0;
  }

  function syncFullscreenButton() {
    const active = Boolean(currentPlayer) && doc.fullscreenElement === currentPlayer;
    mediaFullscreen.setAttribute("aria-pressed", active ? "true" : "false");
  }
  if (typeof doc.addEventListener === "function") {
    doc.addEventListener("fullscreenchange", () => {
      if (!currentPlayer) return;
      syncFullscreenButton();
      setStatus(translate(doc.fullscreenElement === currentPlayer
        ? "ownerApps.media.fullscreenEntered" : "ownerApps.media.fullscreenExited",
        { name: currentItem?.name ?? "" }));
    }, { signal: listenerController.signal });
  }
  listen(mediaFullscreen, "click", async () => {
    if (!currentPlayer) return;
    const exiting = doc.fullscreenElement === currentPlayer;
    const api = exiting ? doc.exitFullscreen : currentPlayer.requestFullscreen;
    if (typeof api !== "function") {
      setStatus(translate("ownerApps.media.fullscreenUnavailable"));
      return;
    }
    try {
      await api.call(exiting ? doc : currentPlayer);
      syncFullscreenButton();
    } catch {
      setStatus(translate("ownerApps.media.fullscreenFailed"));
    }
  });
  function syncMediaPip() {
    mediaPip.setAttribute("aria-pressed",
      currentPlayer && doc.pictureInPictureElement === currentPlayer ? "true" : "false");
  }
  listen(mediaPip, "click", async () => {
    const player = currentPlayer;
    if (!player || typeof player.requestPictureInPicture !== "function") {
      setStatus(translate("ownerApps.media.pipUnavailable"));
      return;
    }
    try {
      if (doc.pictureInPictureElement === player
        && typeof doc.exitPictureInPicture === "function") {
        await doc.exitPictureInPicture();
        setStatus(translate("ownerApps.media.pipExited"));
      } else {
        await player.requestPictureInPicture();
        setStatus(translate("ownerApps.media.pipEntered", { name: currentItem?.name ?? "" }));
      }
    } catch {
      setStatus(translate("ownerApps.media.pipFailed", { name: currentItem?.name ?? "" }));
    }
    syncMediaPip();
  });

  // O único ponto de criação do player. A fila anda por aqui: `ended`
  // avança (ou anuncia o fim), Anterior/Próximo idem.
  function playQueueItem(index) {
    const item = mediaQueue[index];
    if (!item) return;
    mediaQueueIndex = index;
    retireMediaPlayer();
    const player = make(doc, item.kind === "video" ? "video" : "audio", "ordax-apps-media-element");
    player.controls = true;
    // Direct host URL, never a blob: the browser streams and seeks with
    // Range (206) and only fetches metadata up front.
    player.preload = "metadata";
    if (item.kind === "video") player.playsInline = true;
    player.src = fileUrl(item.path);
    player.dataset.mediaPlayer = item.kind;
    currentPlayer = player;
    currentItem = item;
    try { player.loop = mediaLoop; } catch { /* not ready */ }
    try { player.volume = mediaVolumeState.volume; } catch { /* not ready */ }
    try { player.muted = mediaVolumeState.muted; } catch { /* not ready */ }
    try { player.playbackRate = mediaRate; } catch { /* not ready */ }
    const reportPlaybackFailure = () => {
      if (currentPlayer !== player) return;
      setStatus(translate("ownerApps.media.playError", { name: item.name }));
    };
    if (typeof player.addEventListener === "function") {
      player.addEventListener("error", reportPlaybackFailure,
        { signal: listenerController.signal });
      player.addEventListener("volumechange", () => {
        const volume = Number(player.volume);
        if (Number.isFinite(volume)) mediaVolumeState.volume = Math.min(1, Math.max(0, volume));
        mediaVolumeState.muted = player.muted === true;
        try { storage?.setItem(MEDIA_VOLUME_KEY, JSON.stringify(mediaVolumeState)); } catch { /* fail-soft */ }
      }, { signal: listenerController.signal });
      player.addEventListener("ratechange", () => {
        mediaRate = clampMediaRate(player.playbackRate);
        try { storage?.setItem(MEDIA_RATE_KEY, JSON.stringify({ rate: mediaRate })); } catch { /* fail-soft */ }
      }, { signal: listenerController.signal });
    }
    mediaPlayerBox.append(player);
    // Duration/position: slider + readout grandes, alimentados pelo
    // relógio do próprio elemento; duração desconhecida fica --:--.
    const seek = make(doc, "input", "ordax-apps-media-seek");
    seek.type = "range";
    seek.min = "0";
    seek.max = "0";
    seek.step = "1";
    seek.value = "0";
    seek.disabled = true;
    seek.dataset.mediaSeek = "true";
    seek.setAttribute("aria-label", translate("ownerApps.media.seek"));
    const time = make(doc, "span", "ordax-apps-media-time",
      `${formatMediaTime(0)} / ${formatMediaTime(Number.NaN)}`);
    time.dataset.mediaTime = "true";
    let seeking = false;
    const renderTime = () => {
      time.textContent = `${formatMediaTime(player.currentTime)} / ${formatMediaTime(player.duration)}`;
      const duration = Number(player.duration);
      if (Number.isFinite(duration) && duration > 0) {
        seek.disabled = false;
        seek.max = String(Math.floor(duration));
        if (!seeking) seek.value = String(Math.min(Math.floor(duration), Math.max(0, Math.floor(Number(player.currentTime) || 0))));
      } else {
        seek.disabled = true;
      }
    };
    let lastSavedSecond = -1;
    if (typeof player.addEventListener === "function") {
      player.addEventListener("loadedmetadata", () => {
        renderTime();
        resumeMediaProgress(item.path, player);
      }, { signal: listenerController.signal });
      player.addEventListener("durationchange", renderTime,
        { signal: listenerController.signal });
      player.addEventListener("timeupdate", () => {
        renderTime();
        const sec = Math.floor(Number(player.currentTime) || 0);
        if (sec !== lastSavedSecond) { lastSavedSecond = sec; rememberMediaProgress(item.path, player); }
      }, { signal: listenerController.signal });
      player.addEventListener("pause", () => rememberMediaProgress(item.path, player),
        { signal: listenerController.signal });
      player.addEventListener("ended", () => {
        delete mediaProgress[item.path];
        persistMediaProgress();
        if (mediaQueueIndex + 1 < mediaQueue.length) playQueueItem(mediaQueueIndex + 1);
        else setStatus(translate("ownerApps.media.finished"));
      }, { signal: listenerController.signal });
    }
    listen(seek, "input", () => {
      seeking = true;
      const target = Number(seek.value);
      if (Number.isFinite(target)) {
        player.currentTime = target;
        time.textContent = `${formatMediaTime(target)} / ${formatMediaTime(player.duration)}`;
      }
    });
    listen(seek, "change", () => { seeking = false; renderTime(); });
    mediaPlayerBox.append(seek, time);
    // WebVTT sidecars: trilhas de texto no elemento + botão que cicla
    // desligado -> cada idioma -> desligado.
    const captionList = item.kind === "video" && Array.isArray(item.captions) ? item.captions : [];
    const captionTracks = [];
    for (const caption of captionList) {
      const track = make(doc, "track", "ordax-apps-media-track");
      track.kind = "captions";
      track.label = caption.label || caption.language || caption.name || "";
      track.srclang = caption.language || "";
      track.src = fileUrl(caption.path);
      track.dataset.mediaCaption = caption.language || "";
      listen(track, "error", () => setStatus(translate("ownerApps.media.videoTextFailed", { name: item.name })));
      player.append(track);
      captionTracks.push(track);
    }
    if (captionTracks.length) {
      let captionIndex = -1;
      const captionButton = button(doc, translate("ownerApps.media.videoText"), "mediaVideoText");
      captionButton.setAttribute("aria-pressed", "false");
      listen(captionButton, "click", () => {
        captionIndex += 1;
        if (captionIndex >= captionTracks.length) captionIndex = -1;
        captionTracks.forEach((track, i) => {
          if (track.track) track.track.mode = i === captionIndex ? "showing" : "disabled";
        });
        captionButton.setAttribute("aria-pressed", captionIndex >= 0 ? "true" : "false");
        setStatus(captionIndex >= 0
          ? translate("ownerApps.media.videoTextOn", { name: item.name, language: captionList[captionIndex].language ?? "" })
          : translate("ownerApps.media.videoTextOff", { name: item.name }));
      });
      mediaPlayerBox.append(captionButton);
    }
    mediaFullscreen.hidden = item.kind !== "video";
    mediaFullscreen.setAttribute("aria-pressed", "false");
    mediaPip.hidden = item.kind !== "video";
    if (item.kind === "video" && typeof player.addEventListener === "function") {
      player.addEventListener("enterpictureinpicture", syncMediaPip,
        { signal: listenerController.signal });
      player.addEventListener("leavepictureinpicture", syncMediaPip,
        { signal: listenerController.signal });
    }
    syncMediaPip();
    recordMediaRecent(item);
    renderMediaRecents();
    renderMediaFavorites();
    if (typeof player.play === "function") {
      const started = player.play();
      if (started && typeof started.then === "function") {
        started.then(() => {
          if (currentPlayer === player) {
            setStatus(translate("ownerApps.media.playing", { name: item.name }));
          }
        }, reportPlaybackFailure);
      } else {
        setStatus(translate("ownerApps.media.playing", { name: item.name }));
      }
    } else {
      setStatus(translate("ownerApps.media.playing", { name: item.name }));
    }
  }
  function playQueue(queue, index) {
    mediaQueue = queue;
    playQueueItem(index);
  }
  function playMediaItem(item) {
    const idx = mediaItems.indexOf(item);
    if (idx >= 0) playQueue([...mediaItems], idx);
    else playQueue([item], 0);
  }
  listen(mediaNext, "click", () => {
    if (mediaQueueIndex + 1 < mediaQueue.length) playQueueItem(mediaQueueIndex + 1);
    else if (mediaQueue.length) setStatus(translate("ownerApps.media.finished"));
  });
  listen(mediaPrev, "click", () => {
    if (mediaQueueIndex > 0) playQueueItem(mediaQueueIndex - 1);
  });
  function renderMediaFavorites() {
    mediaFavoritesBox.children.length = 0;
    const byId = new Map(mediaItems.map((item) => [item.id, item]));
    const favoriteItems = mediaFavorites.map((id) => byId.get(id)).filter(Boolean);
    if (!favoriteItems.length) return;
    mediaFavoritesBox.append(make(doc, "span", "ordax-apps-favorites-label", translate("ownerApps.media.favorites")));
    for (const item of favoriteItems) {
      const playFav = button(doc, translate("ownerApps.media.play", { name: item.name }), "mediaFavoritePlay", item.id);
      listen(playFav, "click", () => playMediaItem(item));
      mediaFavoritesBox.append(playFav);
    }
  }
  function renderMediaRecents() {
    mediaRecentsBox.children.length = 0;
    const byId = new Map(mediaItems.map((item) => [item.id, item]));
    const recentItems = mediaRecents.map((id) => byId.get(id)).filter(Boolean);
    if (!recentItems.length) return;
    mediaRecentsBox.append(make(doc, "span", "ordax-apps-recents-label", translate("ownerApps.media.recents")));
    for (const item of recentItems) {
      const again = button(doc, translate("ownerApps.media.play", { name: item.name }), "mediaRecentPlay", item.id);
      listen(again, "click", () => playMediaItem(item));
      mediaRecentsBox.append(again);
    }
    const clear = button(doc, translate("ownerApps.media.clearRecents"), "mediaRecentsClear");
    listen(clear, "click", () => {
      mediaRecents = [];
      saveIdList(MEDIA_RECENTS_KEY, mediaRecents);
      renderMediaRecents();
      setStatus(translate("ownerApps.media.recentsCleared"));
    });
    mediaRecentsBox.append(clear);
  }
  function toggleMediaFavorite(item, favButton) {
    if (isMediaFavorite(item)) {
      mediaFavorites = mediaFavorites.filter((id) => id !== item.id);
      saveIdList(MEDIA_FAVORITES_KEY, mediaFavorites);
      setStatus(translate("ownerApps.media.unfavorited", { name: item.name }));
    } else {
      mediaFavorites = [...mediaFavorites, item.id];
      saveIdList(MEDIA_FAVORITES_KEY, mediaFavorites);
      setStatus(translate("ownerApps.media.favorited", { name: item.name }));
    }
    favButton.textContent = translate(isMediaFavorite(item)
      ? "ownerApps.media.unfavorite" : "ownerApps.media.favorite", { name: item.name });
    favButton.setAttribute("aria-pressed", isMediaFavorite(item) ? "true" : "false");
    renderMediaFavorites();
  }
  // A busca é filtro local sobre a última varredura (nunca refetch, nunca
  // toca o player): nome + pasta sob a raiz de mídia; o caminho absoluto
  // nunca é buscado (raiz casaria com tudo).
  function mediaSearchText(item) {
    return `${item.name ?? ""} ${item.folder ?? ""}`;
  }
  function renderMedia() {
    const query = mediaSearch.input.value ?? "";
    const visible = sortedMediaItems(
      mediaItems.filter((item) => matchesSearchQuery(mediaSearchText(item), query)));
    mediaListBox.children.length = 0;
    for (const [key, b] of Object.entries(mediaSortButtons)) {
      b.setAttribute("aria-pressed", mediaSort?.key === key ? "true" : "false");
    }
    listInto(mediaListBox, visible, (li, item) => {
      const play = button(doc, translate("ownerApps.media.play", { name: item.name }), "mediaPlay", item.id);
      listen(play, "click", () => playQueue(visible, visible.indexOf(item)));
      const fav = button(doc, translate(isMediaFavorite(item)
        ? "ownerApps.media.unfavorite" : "ownerApps.media.favorite", { name: item.name }), "mediaFavorite", item.id);
      fav.setAttribute("aria-pressed", isMediaFavorite(item) ? "true" : "false");
      listen(fav, "click", () => toggleMediaFavorite(item, fav));
      const selected = playlistSelection.includes(item.id);
      const select = button(doc, translate(selected
        ? "ownerApps.media.playlistDeselect" : "ownerApps.media.playlistSelect",
        { name: item.name }), "playlistSelect", item.id);
      select.setAttribute("aria-pressed", selected ? "true" : "false");
      listen(select, "click", () => {
        playlistSelection = playlistSelection.includes(item.id)
          ? playlistSelection.filter((id) => id !== item.id)
          : [...playlistSelection, item.id];
        renderMedia();
      });
      li.append(play, fav, select);
    }, query.trim() ? translate("ownerApps.media.noResults") : undefined);
    if (query.trim()) {
      setStatus(translate("ownerApps.media.searchCount", { count: visible.length, total: mediaItems.length }));
    } else {
      setStatus(translate("ownerApps.media.count", { count: mediaItems.length }));
    }
  }
  async function refreshMedia() {
    const result = await call("media.list", { kind: "all" });
    if (!result) return;
    mediaItems = result.items ?? [];
    renderMedia();
    renderMediaFavorites();
    renderMediaRecents();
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
        playQueue(queue, 0);
        setStatus(translate("ownerApps.media.playlistPlaying", { name: playlist.name }));
      });
      const edit = button(doc, translate("ownerApps.media.playlistEdit", { name: playlist.name }),
        "playlistEdit", playlist.id);
      listen(edit, "click", () => {
        currentPlaylist = playlist.id;
        playlistName.input.value = playlist.name;
        playlistSelection = [...(playlist.itemIds ?? [])];
        renderMedia();
      });
      const del = deleteButton("playlistDelete", playlist.id, async () => {
        if (await call("playlist.delete", { id: playlist.id })) {
          if (currentPlaylist === playlist.id) currentPlaylist = null;
          setStatus(translate("ownerApps.media.playlistDeleted")); refreshMedia();
        }
      });
      li.append(make(doc, "strong", "", label), play, edit, del);
    });
  }
  listen(mediaSearch.input, "input", renderMedia);
  listen(mediaRefresh, "click", refreshMedia);
  for (const [key, b] of Object.entries(mediaSortButtons)) {
    listen(b, "click", () => {
      mediaSort = mediaSort?.key === key
        ? { key, direction: -mediaSort.direction }
        : { key, direction: 1 };
      try { storage?.setItem(MEDIA_SORT_KEY, JSON.stringify(mediaSort)); } catch { /* fail-soft */ }
      renderMedia();
      setStatus(translate("ownerApps.media.sorted",
        { criterion: translate(MEDIA_SORT_CRITERION[key]) }));
    });
  }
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
  const photosSearch = field(doc, translate("ownerApps.photos.search"), "photosSearch");
  const photosSearchButton = button(doc, translate("ownerApps.photos.searchButton"), "photosSearchButton");
  const photosBox = make(doc, "div", "ordax-apps-gallery");
  const editorBox = make(doc, "div", "ordax-apps-editor");
  const rotate = button(doc, translate("ownerApps.photos.rotate"), "photoRotate");
  const flip = button(doc, translate("ownerApps.photos.flip"), "photoFlip");
  const gray = button(doc, translate("ownerApps.photos.grayscale"), "photoGray");
  const saveEdited = button(doc, translate("ownerApps.photos.saveEdit"), "photoSave");
  photos.append(photosSearch.wrap, photosSearchButton, photosRefresh, photosBox, editorBox, rotate, flip, gray, saveEdited);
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
  // Search race owner: o call() compartilhado descarta chamadas com
  // outra em voo (busy guard), então um clique de busca durante uma
  // listagem lenta sumia — e o resultado em voo renderizava sobre a
  // busca nova. Refresh pedido com um rodando é enfileirado e re-roda
  // com o valor atual do campo; resultado superado nunca renderiza.
  let photosRefreshRunning = false;
  let photosRefreshQueued = false;
  async function refreshPhotos() {
    if (photosRefreshRunning) { photosRefreshQueued = true; return; }
    photosRefreshRunning = true;
    try {
      const query = photosSearch.input.value;
      const result = await call("photos.list", { query });
      if (!result || photosRefreshQueued) return;
      photosBox.children.length = 0;
      listInto(photosBox, result.items ?? [], (li, item) => {
        const openPhoto = () => {
          editor = { path: item.path, name: item.name, rotation: 0, flipped: false, grayscale: false };
          drawEditor();
          setStatus(translate("ownerApps.photos.opened", { name: item.name }));
        };
        const thumb = make(doc, "img", "ordax-apps-photo-thumb");
        thumb.src = `${fileUrl(item.path)}&thumb=1`;
        thumb.alt = item.name;
        thumb.loading = "lazy";
        thumb.dataset.photoThumb = item.id;
        listen(thumb, "click", openPhoto);
        const open = button(doc, item.name, "photoOpen", item.id);
        listen(open, "click", openPhoto);
        li.append(thumb, open);
      });
      if (query.trim()) {
        setStatus(translate("ownerApps.photos.searchCount",
          { count: (result.items ?? []).length, total: result.total ?? (result.items ?? []).length }));
      } else {
        setStatus(translate("ownerApps.photos.count", { count: (result.items ?? []).length }));
      }
    } finally {
      photosRefreshRunning = false;
      if (photosRefreshQueued) {
        photosRefreshQueued = false;
        refreshPhotos();
      }
    }
  }
  listen(photosRefresh, "click", refreshPhotos);
  listen(photosSearchButton, "click", refreshPhotos);
  listen(photosSearch.input, "keydown", (event) => {
    if (event.key === "Enter") { event.preventDefault(); refreshPhotos(); }
  });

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
  const docsSearch = field(doc, translate("ownerApps.docs.search"), "docsSearch");
  const docsSearchButton = button(doc, translate("ownerApps.docs.searchButton"), "docsSearchButton");
  const docImport = button(doc, translate("ownerApps.docs.importCsv"), "docImportCsv");
  const docImportFile = make(doc, "input", "ordax-apps-file-input");
  docImportFile.type = "file";
  docImportFile.accept = ".csv,text/csv";
  docImportFile.hidden = true;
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
  docs.append(docsSearch.wrap, docsSearchButton, docTitle.wrap, docKind, docBody.wrap, docSave, docNew,
    docImport, docImportFile, docsRefresh, ...docExportButtons, docsListBox);
  let currentDoc = null;
  let armedDocDelete = null;
  async function refreshDocs() {
    const result = await call("docs.list", { query: docsSearch.input.value });
    if (!result) return;
    docsListBox.children.length = 0;
    if (docsSearch.input.value.trim()) {
      setStatus(translate("ownerApps.docs.searchCount",
        { count: (result.documents ?? []).length, total: result.total ?? (result.documents ?? []).length }));
    }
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
            ? sheetRowsToText(full.document.rows)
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
  listen(docsSearchButton, "click", refreshDocs);
  listen(docsSearch.input, "keydown", (event) => {
    if (event.key === "Enter") { event.preventDefault(); refreshDocs(); }
  });
  listen(docNew, "click", () => { currentDoc = null; docTitle.input.value = ""; docBody.input.value = ""; docKind.value = "text"; });
  listen(docSave, "click", async () => {
    const kind = docKind.value || "text";
    const text = docBody.input.value;
    const payload = { id: currentDoc, title: docTitle.input.value, kind, body: text };
    if (kind === "sheet") {
      payload.rows = parseSheetText(text);
    } else if (kind === "slides") {
      payload.slides = text.split(/\n\s*\n/).filter((b) => b.trim()).map((b) => {
        const [title, ...rest] = b.split("\n");
        return { title: title.trim(), body: rest.join("\n").trim() };
      });
    }
    const r = await call("docs.save", payload);
    if (r) { currentDoc = r.document.id; setStatus(translate("ownerApps.docs.saved")); refreshDocs(); }
  });
  listen(docImport, "click", () => docImportFile.click());
  listen(docImportFile, "change", async () => {
    const file = docImportFile.files?.[0];
    docImportFile.value = "";
    if (!file) return;
    // Bytes crus em base64 (como o mail.import): quem decide a codificação
    // (UTF-8 x Windows-1252 do Excel) é o host, não o navegador.
    const bytes = new Uint8Array(await file.arrayBuffer());
    let binary = "";
    for (let i = 0; i < bytes.length; i += 32768)
      binary += String.fromCharCode(...bytes.subarray(i, i + 32768));
    const title = file.name.replace(/\.csv$/i, "").trim() || file.name;
    const r = await call("docs.importCsv", { title, dataBase64: btoa(binary) });
    if (r) {
      currentDoc = r.document.id;
      docTitle.input.value = r.document.title;
      docKind.value = "sheet";
      docBody.input.value = sheetRowsToText(r.document.rows);
      setStatus(translate("ownerApps.docs.imported",
        { title: r.document.title, rows: r.importedRows }));
      refreshDocs();
    }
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
