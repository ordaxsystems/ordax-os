// Busca local de arquivos do dono (fileSearch port, ordax.file-search/1):
// nome + conteúdo, sem conta/nuvem. Mouse/OSK friendly: botões grandes,
// nenhum <form>, Enter busca. Sem port a UI diz indisponível em vez de
// fingir; erro do port aparece nomeado, nunca como sucesso.

const LABELS = Object.freeze({
  "fileSearch.title": "Buscar arquivos",
  "fileSearch.description": "Nome e conteúdo, só neste aparelho.",
  "fileSearch.unavailable": "Busca de arquivos indisponível neste host.",
  "fileSearch.placeholder": "buscar nos meus arquivos…",
  "fileSearch.search": "Buscar",
  "fileSearch.refresh": "Atualizar índice",
  "fileSearch.clear": "Limpar índice",
  "fileSearch.empty": "Nada encontrado.",
  "fileSearch.idle": "Índice ainda não criado — buscar cria.",
  "fileSearch.indexing": "Indexando…",
  "fileSearch.ready": "Índice pronto",
  "fileSearch.partial": "Índice parcial",
  "fileSearch.entries": "itens",
  "fileSearch.matchName": "nome",
  "fileSearch.matchContent": "conteúdo",
  "fileSearch.matchBoth": "nome e conteúdo",
  "fileSearch.failed": "Busca falhou",
  "fileSearch.selected": "Selecionado",
});

function make(documentObject, tag, className, text) {
  const element = documentObject.createElement(tag);
  if (className) element.className = className;
  if (text !== undefined) element.textContent = text;
  return element;
}

function clear(element) {
  while (element.children.length > 0) element.removeChild(element.children[0]);
}

export function mountFileSearchControls(rootOrOptions, maybeOptions) {
  const root = rootOrOptions && typeof rootOrOptions.append === "function"
    ? rootOrOptions
    : (rootOrOptions?.root ?? null);
  const options = root === rootOrOptions ? (maybeOptions ?? {}) : (rootOrOptions ?? {});
  const documentObject = options.documentObject ?? options.document
    ?? root?.ownerDocument ?? globalThis.document;
  if (!documentObject || typeof documentObject.createElement !== "function") {
    throw new TypeError("File search controls require a document");
  }
  const translate = (id) => {
    const translated = typeof options.translate === "function" ? options.translate(id) : null;
    return translated && translated !== id ? translated : (LABELS[id] ?? id);
  };
  const port = options.port ?? null;
  if (port !== null && typeof port.search !== "function") {
    throw new TypeError("File search port must implement search(query)");
  }
  const onOpen = typeof options.onOpen === "function" ? options.onOpen : null;

  // Listener cleanup owner: every listener this mount registers carries
  // this signal; dispose() aborts it so remounts never stack handlers.
  const listenerController = new AbortController();
  const listen = (element, type, handler) =>
    element.addEventListener(type, handler, { signal: listenerController.signal });
  const section = make(documentObject, "section", "ordax-file-search");
  section.dataset.fileSearch = "";
  section.append(make(documentObject, "h3", "", translate("fileSearch.title")));
  section.append(make(documentObject, "p", "ordax-file-search-description",
    translate("fileSearch.description")));
  const status = make(documentObject, "p", "ordax-file-search-status");
  status.setAttribute("role", "status");
  status.setAttribute("aria-live", "polite");

  if (port === null) {
    status.textContent = translate("fileSearch.unavailable");
    section.append(status);
    root?.append(section);
    return Object.freeze({ element: section, dispose() { listenerController.abort(); } });
  }

  const row = make(documentObject, "div", "ordax-file-search-row");
  const input = make(documentObject, "input", "ordax-file-search-input");
  input.setAttribute("type", "search");
  input.setAttribute("placeholder", translate("fileSearch.placeholder"));
  input.setAttribute("aria-label", translate("fileSearch.title"));
  const searchButton = make(documentObject, "button", "ordax-file-search-button",
    translate("fileSearch.search"));
  searchButton.setAttribute("type", "button");
  const refreshButton = make(documentObject, "button", "ordax-file-search-button",
    translate("fileSearch.refresh"));
  refreshButton.setAttribute("type", "button");
  const clearButton = make(documentObject, "button", "ordax-file-search-button",
    translate("fileSearch.clear"));
  clearButton.setAttribute("type", "button");
  row.append(input, searchButton, refreshButton, clearButton);
  const results = make(documentObject, "ul", "ordax-file-search-results");
  section.append(row, status, results);

  const describeSnapshot = (snapshot) => {
    if (!snapshot) return "";
    if (snapshot.state === "indexing") return translate("fileSearch.indexing");
    if (snapshot.state === "idle") return translate("fileSearch.idle");
    const label = snapshot.state === "partial"
      ? translate("fileSearch.partial") : translate("fileSearch.ready");
    return `${label} · ${snapshot.indexedEntries} ${translate("fileSearch.entries")}`;
  };
  const showSnapshot = () => {
    try { status.textContent = describeSnapshot(port.getSnapshot()); } catch { /* keep last */ }
  };

  let generation = 0;
  const runSearch = async () => {
    const query = String(input.value ?? "").trim();
    const mine = ++generation;
    clear(results);
    if (!query) { showSnapshot(); return; }
    searchButton.setAttribute("aria-disabled", "true");
    try {
      const found = await port.search(query, { limit: 50 });
      if (mine !== generation) return;
      if (!found || found.length === 0) {
        status.textContent = translate("fileSearch.empty");
        return;
      }
      status.textContent = `${found.length} · ${describeSnapshot(port.getSnapshot())}`;
      for (const result of found) {
        const item = make(documentObject, "li", "ordax-file-search-result");
        const button = make(documentObject, "button", "ordax-file-search-open");
        button.setAttribute("type", "button");
        button.dataset.path = result.path;
        const matchLabel = result.match === "both"
          ? translate("fileSearch.matchBoth")
          : result.match === "content"
            ? translate("fileSearch.matchContent") : translate("fileSearch.matchName");
        button.append(
          make(documentObject, "strong", "", result.name),
          make(documentObject, "span", "ordax-file-search-path", result.path),
          make(documentObject, "span", "ordax-file-search-match", matchLabel),
        );
        if (result.snippet) {
          button.append(make(documentObject, "span", "ordax-file-search-snippet", result.snippet));
        }
        listen(button, "click", () => {
          if (onOpen) onOpen(result);
          else status.textContent = `${translate("fileSearch.selected")}: ${result.path}`;
        });
        item.append(button);
        results.append(item);
      }
    } catch (error) {
      if (mine !== generation) return;
      status.textContent = `${translate("fileSearch.failed")}: ${error?.message ?? error}`;
    } finally {
      if (mine === generation) searchButton.removeAttribute?.("aria-disabled");
    }
  };

  listen(searchButton, "click", () => { void runSearch(); });
  listen(input, "keydown", (event) => {
    if (event.key === "Enter") { event.preventDefault?.(); void runSearch(); }
  });
  listen(refreshButton, "click", async () => {
    status.textContent = translate("fileSearch.indexing");
    try { await port.refresh(); } catch { /* snapshot names the state */ }
    showSnapshot();
  });
  listen(clearButton, "click", () => {
    try { port.clearIndex(); } catch { /* keep UI honest below */ }
    clear(results);
    showSnapshot();
  });

  const unsubscribe = typeof port.subscribe === "function"
    ? port.subscribe(() => { if (results.children.length === 0) showSnapshot(); })
    : null;
  showSnapshot();
  root?.append(section);
  return Object.freeze({
    element: section,
    search: runSearch,
    dispose() { listenerController.abort(); unsubscribe?.(); },
  });
}
