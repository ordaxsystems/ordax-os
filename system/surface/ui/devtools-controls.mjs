// Devtools clicável (OSK friendly), mesmo padrão do terminal-controls.mjs:
// o teclado físico do dono é quebrado, então tudo aqui funciona com
// mouse/trackpad — abas e botões grandes (>= 44px no devtools.css),
// campos comuns que o OSK reconhece, montar NÃO rouba foco, cliques de
// mouse nos botões de ação usam mousedown+preventDefault para o foco (e o
// OSK) continuar no campo, e botões ocupados ganham aria-disabled em vez
// de `disabled` para um botão focado não perder o foco para o <body>.
//
// Fronteira honesta: este módulo NÃO executa nada sozinho. Quem executa é
// o `port` injetado pelo coordenador:
//   port.devtools(action, payload) -> Promise<result>
// (também aceita port como a própria função, ou options.devtools.)
// Sem port, a UI diz que está indisponível em vez de fingir; as abas
// continuam navegáveis, mas nenhuma ação inventa saída. Erro do port,
// resultado malformado (null/undefined/não-objeto) e { ok: false } /
// { error } aparecem como erro, nunca como sucesso.
//
// Contrato de ações (alinhado ao backend owner_devtools.py; resultados
// são renderizados de forma tolerante e erro in-band
// { ok: false, reason, detail } aparece como erro com o corpo visível):
//   git.*        todo payload leva { repo } (caminho do repositório)
//   git.status   { repo }                 -> { branch, entries: [{ status: "XY", path }] }
//   git.diff     { repo, paths?, staged? } -> { diff } (path singular legado)
//   git.log      { repo }                 -> { commits: [{ shortHash, subject, ... }] }
//   git.stage    { repo, paths: [...] }
//   git.commit   { repo, message }
//   git.branch   { repo } (listar) | { repo, name } (criar)
//   git.switch   { repo, name } (trocar para branch existente)
//   git.fetch    { repo }   git.pull { repo }   git.push { repo }
//   editor.tree  { path }                 -> { entries|files: [{ path|name,
//                                              type|kind? ("directory"|"file") } | "path"] }
//   editor.read  { path }                 -> { content|text } ou texto puro
//   editor.write { path, content }
//   editor.create { path, kind: "file"|"directory", content? }
//   editor.rename { from, to }
//   editor.delete { path }  (confirmação em dois cliques no mesmo caminho;
//                            pasta não vazia é recusada pelo host, sem recursão)
//   containers.status {}  containers.list {}
//        list -> { containers|items: [{ id?, name?, image?, status|state? }] }
//   containers.run  { image, name? }      containers.stop/start/restart/logs { container }
//   vm.status {}  vm.list {}
//        list -> { vms|items: [{ id?, name?, status|state? }] }
//   vm.start { name }  vm.stop { name }
//   ssh.status {}  ssh.keygen { name }  ssh.test { host }
//   ssh.server.start {}  ssh.server.stop {}
//   sync.plan { source, destination }  sync.apply { source, destination }
//   packages.status {}  packages.list { manager }
//   packages.install { manager, name }  packages.remove { manager, name }
//   (apply pede confirmação em dois cliques)

import { OWNER_DEVTOOLS_APPS_VAULT_SOURCE_MESSAGES } from "../../services/i18n/catalog/owner-devtools-apps-vault.mjs";

function fallbackTranslate(id, params = {}) {
  const text = OWNER_DEVTOOLS_APPS_VAULT_SOURCE_MESSAGES[id] ?? id;
  return text.replace(/\{(\w+)\}/g, (_m, k) => String(params[k] ?? `{${k}}`));
}

export const DEVTOOLS_TABS = Object.freeze([
  "git",
  "editor",
  "containers-vm",
  "ssh",
  "sync",
  "packages",
]);


function make(documentObject, tag, className, text) {
  const element = documentObject.createElement(tag);
  if (className) element.className = className;
  if (text !== undefined) element.textContent = text;
  return element;
}

function clearChildren(element) {
  while (element.children.length > 0) {
    element.removeChild(element.children[0]);
  }
}

// Aceita as duas chamadas, como o terminal:
//   mountDevtoolsControls(root, { documentObject|document, port, ... })
//   mountDevtoolsControls({ document, port, root?, ... })
function normalizeArgs(rootOrOptions, maybeOptions) {
  if (rootOrOptions && typeof rootOrOptions.append === "function") {
    return { root: rootOrOptions, options: maybeOptions ?? {} };
  }
  const options = rootOrOptions ?? {};
  const root = options.root ?? options.container ?? null;
  if (root !== null && typeof root.append !== "function") {
    throw new TypeError("Devtools controls root must be a mount element");
  }
  return { root, options };
}

function resolveDevtoolsFn(options) {
  const port = options.port ?? null;
  if (typeof options.devtools === "function") return options.devtools;
  if (typeof port === "function") return port;
  if (port !== null && typeof port.devtools === "function") {
    return (action, payload) => port.devtools(action, payload);
  }
  if (port !== null || options.devtools !== undefined) {
    throw new TypeError("Devtools controls port must implement devtools(action, payload)");
  }
  return null;
}

// Texto honesto de um resultado qualquer: campos de texto conhecidos,
// senão JSON legível. Nunca inventa conteúdo.
function resultText(result) {
  if (typeof result === "string") return result;
  if (Array.isArray(result)) return JSON.stringify(result, null, 2);
  const parts = [];
  for (const key of ["diff", "log", "output", "stdout", "stderr", "text", "message"]) {
    if (typeof result[key] === "string" && result[key]) parts.push(result[key]);
  }
  if (parts.length > 0) return parts.join("\n");
  return JSON.stringify(result, null, 2);
}

function listFrom(result, keys) {
  if (Array.isArray(result)) return result;
  for (const key of keys) {
    if (Array.isArray(result?.[key])) return result[key];
  }
  return null;
}

export function mountDevtoolsControls(rootOrOptions, maybeOptions) {
  const { root, options } = normalizeArgs(rootOrOptions, maybeOptions);
  const documentObject = options.documentObject ?? options.document
    ?? root?.ownerDocument ?? globalThis.document;
  if (!documentObject || typeof documentObject.createElement !== "function") {
    throw new TypeError("Devtools controls require a document");
  }
  const translateOption = typeof options.translate === "function" ? options.translate : null;
  const translate = (id, params) => {
    if (translateOption) {
      try {
        const value = translateOption(id, params);
        if (typeof value === "string" && value && value !== id) return value;
      } catch {
        // Localização quebrada não pode derrubar o painel: cai no padrão.
      }
    }
    return fallbackTranslate(id, params);
  };
  const devtools = resolveDevtoolsFn(options);

  const handlers = [];
  const listen = (element, name, handler) => {
    element.addEventListener(name, handler);
    handlers.push([element, name, handler]);
  };
  // Clique de mouse não rouba o foco do campo (padrão do OSK); teclado sim.
  const keepFocus = (event) => event.preventDefault?.();

  let destroyed = false;
  let pending = false;
  let operation = 0;
  let activeTab = DEVTOOLS_TABS.includes(options.initialTab) ? options.initialTab : "git";
  let syncApplyArmed = false;
  const actionButtons = [];
  const textFields = [];

  const section = make(documentObject, "section", "ordax-devtools");
  section.dataset.devtools = "";
  section.append(
    make(documentObject, "h4", "ordax-devtools-title", translate("devtools.title")),
    make(documentObject, "p", "ordax-devtools-copy", translate("devtools.description")),
  );

  const status = make(documentObject, "p", "ordax-devtools-status");
  status.setAttribute("role", "status");
  status.setAttribute("aria-live", "polite");
  section.append(status);

  const setStatus = (state, message) => {
    status.dataset.state = state;
    status.textContent = message;
  };

  // --- construção de peças -------------------------------------------------
  const tabList = make(documentObject, "div", "ordax-devtools-tabs");
  tabList.setAttribute("role", "tablist");
  const tabButtons = new Map();
  const panels = new Map();
  const outputs = new Map();

  const makeOutput = (tabId) => {
    const output = make(documentObject, "pre", "ordax-devtools-output");
    output.setAttribute("role", "log");
    output.setAttribute("aria-live", "polite");
    output.setAttribute("aria-label", translate("devtools.outputLabel"));
    output.tabIndex = 0;
    output.dataset.devtoolsOutput = tabId;
    outputs.set(tabId, output);
    return output;
  };

  const makeButton = (labelId, action, onClick, className = "ordax-devtools-button") => {
    const button = make(documentObject, "button", className, translate(labelId));
    button.type = "button";
    if (action) button.dataset.devtoolsAction = action;
    listen(button, "mousedown", keepFocus);
    listen(button, "click", onClick);
    actionButtons.push(button);
    return button;
  };

  const makeField = (labelId, placeholderId, datasetKey) => {
    const wrap = make(documentObject, "label", "ordax-devtools-field");
    wrap.append(make(documentObject, "span", "ordax-devtools-field-label", translate(labelId)));
    const input = make(documentObject, "input", "ordax-devtools-input");
    input.type = "text";
    input.dataset[datasetKey] = "true";
    input.setAttribute("aria-label", translate(labelId));
    if (placeholderId) input.setAttribute("placeholder", translate(placeholderId));
    input.setAttribute("autocomplete", "off");
    input.setAttribute("autocapitalize", "off");
    input.setAttribute("spellcheck", "false");
    wrap.append(input);
    textFields.push(input);
    return { wrap, input };
  };

  const buttonRow = (...buttons) => {
    const row = make(documentObject, "div", "ordax-devtools-row");
    row.append(...buttons);
    return row;
  };

  // --- execução ------------------------------------------------------------
  const render = () => {
    const unavailable = devtools === null;
    section.dataset.state = unavailable ? "unavailable" : pending ? "running" : "ready";
    for (const button of actionButtons) {
      const blocked = unavailable || pending;
      button.setAttribute("aria-disabled", String(blocked));
      button.dataset.blocked = String(blocked);
    }
    // Campos nunca são desabilitados (foco/OSK); sem backend, readOnly.
    for (const field of textFields) field.readOnly = unavailable;
    for (const [tabId, button] of tabButtons) {
      const selected = tabId === activeTab;
      button.setAttribute("aria-selected", String(selected));
      button.dataset.selected = String(selected);
      panels.get(tabId).hidden = !selected;
    }
  };

  // Chamada crua ao port com validação honesta do resultado.
  const callPort = async (action, payload) => {
    const result = await devtools(action, payload);
    if (result === null || result === undefined
      || (typeof result !== "object" && typeof result !== "string")) {
      throw new Error(translate("devtools.invalidResult"));
    }
    if (typeof result === "object" && !Array.isArray(result)
      && (result.ok === false || typeof result.error === "string")) {
      const message = result.reason === "editor-file-changed"
        ? translate("devtools.editor.fileChanged")
        : [result.detail, result.error, result.reason, result.stderr]
          .find((part) => typeof part === "string" && part.trim());
      const error = new Error(message ? message.trim() : translate("devtools.failed"));
      error.result = result; // corpo (plano/conflitos/detalhe) continua visível
      throw error;
    }
    return result;
  };

  // Executa uma ação: trava botões, mostra saída/erro no painel da aba e
  // no status aria-live. `onResult(result)` pode renderizar UI estruturada
  // e devolver o texto do <pre>; `then` roda uma ação encadeada (refresh)
  // dentro da mesma trava, sem apagar o sucesso se o refresh falhar.
  const perform = async (tabId, action, payload, { onResult, successId, then } = {}) => {
    if (destroyed) return false;
    if (devtools === null) {
      setStatus("unavailable", translate("devtools.unavailable"));
      return false;
    }
    if (pending) {
      setStatus("running", translate("devtools.busy"));
      return false;
    }
    const currentOperation = ++operation;
    pending = true;
    status.dataset.action = action;
    setStatus("running", translate("devtools.running"));
    render();
    try {
      const result = await callPort(action, payload);
      if (destroyed || currentOperation !== operation) return false;
      const text = onResult ? onResult(result) : resultText(result);
      if (typeof text === "string") outputs.get(tabId).textContent = text;
      setStatus("ready", translate(successId ?? "devtools.done"));
      if (then) {
        try {
          const followUp = await callPort(then.action, then.payload);
          if (!destroyed && currentOperation === operation && then.onResult) {
            const followText = then.onResult(followUp);
            if (typeof followText === "string" && then.showText) {
              outputs.get(tabId).textContent = followText;
            }
          }
        } catch (error) {
          if (!destroyed && currentOperation === operation) {
            const message = error instanceof Error ? error.message : String(error ?? "");
            outputs.get(tabId).textContent += `\n${translate("devtools.failedDetail", { message })}`;
          }
        }
      }
      return true;
    } catch (error) {
      if (destroyed || currentOperation !== operation) return false;
      const message = error instanceof Error && error.message ? error.message : String(error ?? "");
      const body = error && typeof error === "object" && error.result !== undefined
        ? `\n${resultText(error.result)}`
        : "";
      outputs.get(tabId).textContent = (message
        ? translate("devtools.failedDetail", { message })
        : translate("devtools.failed")) + body;
      setStatus("error", message
        ? translate("devtools.failedDetail", { message })
        : translate("devtools.failed"));
      return false;
    } finally {
      if (!destroyed && currentOperation === operation) {
        pending = false;
        render();
      }
    }
  };

  const refuse = (messageId) => {
    // Sem backend, a verdade é "indisponível", não erro de validação.
    if (devtools === null) setStatus("unavailable", translate("devtools.unavailable"));
    else setStatus("error", translate(messageId));
    return false;
  };

  // --- Git -----------------------------------------------------------------
  const gitPanel = make(documentObject, "div", "ordax-devtools-panel");
  const gitFiles = make(documentObject, "div", "ordax-devtools-list");
  gitFiles.setAttribute("role", "group");
  gitFiles.setAttribute("aria-label", translate("devtools.git.filesLabel"));
  gitFiles.dataset.devtoolsGitFiles = "true";
  const gitCheckboxes = () => {
    const found = [];
    const walk = (element) => {
      if (element.dataset?.devtoolsGitPath) found.push(element);
      for (const child of element.children ?? []) walk(child);
    };
    walk(gitFiles);
    return found;
  };
  const renderGitStatus = (result) => {
    clearChildren(gitFiles);
    const files = listFrom(result, ["files", "entries", "changes"]) ?? [];
    if (files.length === 0) {
      gitFiles.append(make(documentObject, "p", "ordax-devtools-empty", translate("devtools.git.noFiles")));
    }
    for (const file of files) {
      const path = typeof file === "string" ? file : file?.path ?? file?.name ?? "";
      if (!path) continue;
      const row = make(documentObject, "label", "ordax-devtools-check-row");
      const checkbox = make(documentObject, "input", "ordax-devtools-checkbox");
      checkbox.type = "checkbox";
      checkbox.dataset.devtoolsGitPath = path;
      // Porcelain XY: X (stage) diferente de espaço/? significa staged.
      checkbox.checked = typeof file === "object" && file !== null && (
        file.staged === true
        || (typeof file.status === "string" && file.status[0]
          && !" ?".includes(file.status[0]))
      );
      checkbox.setAttribute("aria-label", path);
      const label = typeof file === "object" && file !== null && file.origPath
        ? `${file.origPath} → ${path}` : path;
      row.append(checkbox, make(documentObject, "span", "ordax-devtools-check-path", label));
      const state = typeof file === "object" && file !== null ? file.status ?? file.state : null;
      if (typeof state === "string" && state) {
        row.append(make(documentObject, "span", "ordax-devtools-check-state", state));
      }
      gitFiles.append(row);
    }
    const branch = typeof result === "object" && result !== null && typeof result.branch === "string"
      ? result.branch
      : null;
    const summary = files.length === 0
      ? translate("devtools.git.noFiles")
      : translate("devtools.git.changedFiles", { count: files.length });
    return branch ? translate("devtools.git.branchSummary", { branch, summary }) : summary;
  };
  const repoField = makeField(
    "devtools.git.repo", "devtools.git.repoPlaceholder", "devtoolsGitRepo",
  );
  if (typeof options.repo === "string") repoField.input.value = options.repo;
  const repoValue = () => String(repoField.input.value ?? "").trim();
  const gitPayload = (extra = {}) => ({ repo: repoValue(), ...extra });
  const gitRefresh = () => ({
    action: "git.status", payload: gitPayload(), onResult: renderGitStatus,
  });
  const stagedDiffRow = make(documentObject, "label", "ordax-devtools-check-row");
  const stagedDiffBox = make(documentObject, "input", "ordax-devtools-checkbox");
  stagedDiffBox.type = "checkbox";
  stagedDiffBox.dataset.devtoolsStagedDiff = "true";
  stagedDiffRow.append(
    stagedDiffBox,
    make(documentObject, "span", "ordax-devtools-check-path", translate("devtools.git.stagedDiff")),
  );

  const commitField = makeField(
    "devtools.git.commitMessage", "devtools.git.commitMessagePlaceholder", "devtoolsCommitMessage",
  );
  const branchField = makeField(
    "devtools.git.branchName", "devtools.git.branchPlaceholder", "devtoolsBranchName",
  );
  const gitAction = (action, payload, performOptions) => {
    if (!repoValue()) return refuse("devtools.git.emptyRepo");
    return void perform("git", action, payload, performOptions);
  };
  gitPanel.append(
    repoField.wrap,
    buttonRow(
      makeButton("devtools.git.status", "git.status", () => {
        gitAction("git.status", gitPayload(), { onResult: renderGitStatus });
      }),
      makeButton("devtools.git.diff", "git.diff", () => {
        const paths = gitCheckboxes().filter((box) => box.checked)
          .map((box) => box.dataset.devtoolsGitPath);
        gitAction("git.diff", gitPayload({
          ...(paths.length > 0 ? { paths } : {}),
          ...(stagedDiffBox.checked ? { staged: true } : {}),
        }));
      }),
      makeButton("devtools.git.log", "git.log", () => {
        gitAction("git.log", gitPayload(), {
          onResult: (result) => {
            const commits = listFrom(result, ["commits"]);
            if (!commits) return resultText(result);
            return commits.map((commit) => [
              commit.shortHash, commit.subject,
              commit.author ? `(${commit.author})` : "",
            ].filter(Boolean).join(" ")).join("\n") || translate("devtools.git.noFiles");
          },
        });
      }),
      makeButton("devtools.git.fetch", "git.fetch", () => {
        gitAction("git.fetch", gitPayload(), { then: gitRefresh() });
      }),
      makeButton("devtools.git.pull", "git.pull", () => {
        gitAction("git.pull", gitPayload(), { then: gitRefresh() });
      }),
      makeButton("devtools.git.push", "git.push", () => {
        gitAction("git.push", gitPayload(), { then: gitRefresh() });
      }),
    ),
    stagedDiffRow,
    gitFiles,
    buttonRow(
      makeButton("devtools.git.stage", "git.stage", () => {
        const paths = gitCheckboxes().filter((box) => box.checked)
          .map((box) => box.dataset.devtoolsGitPath);
        if (paths.length === 0) return refuse("devtools.git.selectFiles");
        return gitAction("git.stage", gitPayload({ paths }), { then: gitRefresh() });
      }, "ordax-devtools-button ordax-devtools-button-primary"),
      makeButton("devtools.git.unstage", "git.unstage", () => {
        const paths = gitCheckboxes().filter((box) => box.checked)
          .map((box) => box.dataset.devtoolsGitPath);
        if (paths.length === 0) return refuse("devtools.git.selectFiles");
        return gitAction("git.unstage", gitPayload({ paths }), { then: gitRefresh() });
      }),
    ),
    commitField.wrap,
    buttonRow(
      makeButton("devtools.git.commit", "git.commit", () => {
        const message = String(commitField.input.value ?? "").trim();
        if (!message) return refuse("devtools.git.emptyMessage");
        if (!repoValue()) return refuse("devtools.git.emptyRepo");
        return void perform("git", "git.commit", gitPayload({ message }), {
          then: gitRefresh(),
        }).then((ok) => { if (ok && !destroyed) commitField.input.value = ""; });
      }, "ordax-devtools-button ordax-devtools-button-primary"),
    ),
    branchField.wrap,
    buttonRow(
      makeButton("devtools.git.branch", "git.branch", () => {
        const name = String(branchField.input.value ?? "").trim();
        gitAction("git.branch", gitPayload(name ? { name } : {}), {
          then: name ? gitRefresh() : undefined,
          onResult: (result) => {
            const branches = listFrom(result, ["branches"]);
            if (!branches) return resultText(result);
            return branches
              .map((branch) => `${branch.current ? "* " : "  "}${branch.name}`)
              .join("\n");
          },
        });
      }),
      makeButton("devtools.git.switch", "git.switch", () => {
        const name = String(branchField.input.value ?? "").trim();
        if (!name) return refuse("devtools.git.emptyBranch");
        return gitAction("git.switch", gitPayload({ name }), { then: gitRefresh() });
      }),
    ),
    makeOutput("git"),
  );

  // --- Editor --------------------------------------------------------------
  const editorPanel = make(documentObject, "div", "ordax-devtools-panel");
  const editorPath = makeField(
    "devtools.editor.path", "devtools.editor.pathPlaceholder", "devtoolsEditorPath",
  );
  const editorEntries = make(documentObject, "div", "ordax-devtools-list");
  editorEntries.setAttribute("role", "group");
  editorEntries.setAttribute("aria-label", translate("devtools.editor.entriesLabel"));
  editorEntries.dataset.devtoolsEditorEntries = "true";
  const editorText = make(documentObject, "textarea", "ordax-devtools-editor");
  editorText.dataset.devtoolsEditorContent = "true";
  editorText.setAttribute("aria-label", translate("devtools.editor.contentLabel"));
  editorText.setAttribute("autocomplete", "off");
  editorText.setAttribute("autocapitalize", "off");
  editorText.setAttribute("spellcheck", "false");
  editorText.rows = 14;
  textFields.push(editorText);

  const editorPathValue = () => String(editorPath.input.value ?? "").trim();
  const editorRenameTo = makeField(
    "devtools.editor.renameTo", "devtools.editor.renameToPlaceholder",
    "devtoolsEditorRenameTo",
  );
  // Excluir pede dois cliques NO MESMO caminho: trocar o caminho rearma,
  // para um clique armado nunca apagar outro arquivo.
  let editorDeleteArmedPath = null;
  const editorDeleteButton = makeButton("devtools.editor.delete", "editor.delete", () => {
    const path = editorPathValue();
    if (!path) return refuse("devtools.editor.emptyPath");
    if (devtools === null) return refuse("devtools.editor.emptyPath");
    if (editorDeleteArmedPath !== path) {
      editorDeleteArmedPath = path;
      editorDeleteButton.dataset.armed = "true";
      setStatus("running", translate("devtools.editor.confirmDelete", { path }));
      return false;
    }
    editorDeleteArmedPath = null;
    editorDeleteButton.dataset.armed = "false";
    return void perform("editor", "editor.delete", { path }, {
      successId: "devtools.editor.deleted",
      onResult: (result) => {
        // Limpa caminho e texto: Salvar recriaria o arquivo apagado.
        editorPath.input.value = "";
        editorText.value = "";
        openedPath = null;
        openedRevision = null;
        savedContent = null;
        discardArmedFor = null;
        editorText.dataset.dirty = "false";
        return resultText(result);
      },
    });
  });
  editorDeleteButton.dataset.armed = "false";
  // Estado do arquivo aberto: revisão (anti-sobrescrita), conteúdo salvo
  // (dirty) e fim de linha original (o textarea normaliza CRLF para LF;
  // salvar sem restaurar converteria o arquivo inteiro em silêncio).
  let openedPath = null;
  let openedRevision = null;
  let savedContent = null;
  let openedLineEnding = "\n";
  let discardArmedFor = null;
  const editorDirty = () => savedContent !== null
    && String(editorText.value ?? "").replace(/\r\n/g, "\n")
      !== savedContent.replace(/\r\n/g, "\n");
  const confirmDiscard = (target) => {
    if (!editorDirty() || discardArmedFor === target) return true;
    discardArmedFor = target;
    setStatus("error", translate("devtools.editor.unsaved"));
    return false;
  };
  listen(editorText, "input", () => {
    discardArmedFor = null;
    editorText.dataset.dirty = String(editorDirty());
  });
  // Encoding do arquivo aberto: salvar devolve o mesmo encoding ao
  // host, senão um arquivo Windows-1252/UTF-16 seria convertido em
  // UTF-8 em silêncio no primeiro save.
  let editorEncodingFor = null;
  const openEditorFile = (path) => {
    if (!confirmDiscard(path)) return false;
    return perform("editor", "editor.read", { path }, {
    successId: "devtools.editor.opened",
    onResult: (result) => {
      if (typeof result === "object" && result !== null && result.binary === true) {
        throw new Error(translate("devtools.editor.binary"));
      }
      const content = typeof result === "string"
        ? result
        : result.content ?? result.text;
      if (typeof content !== "string") throw new Error(translate("devtools.invalidResult"));
      editorPath.input.value = path;
      editorText.value = content;
      openedPath = path;
      openedRevision = typeof result.revision === "string" ? result.revision : null;
      savedContent = content;
      openedLineEnding = content.includes("\r\n") ? "\r\n" : "\n";
      discardArmedFor = null;
      editorText.dataset.dirty = "false";
      editorEncodingFor = typeof result.encoding === "string"
        ? { path, encoding: result.encoding } : null;
      return translate("devtools.editor.openedFile", { path, count: content.length });
    },
    });
  };
  const listEditorTree = (path) => perform("editor", "editor.tree", { path }, {
    onResult: (result) => {
      clearChildren(editorEntries);
      const entries = listFrom(result, ["entries", "files", "items"]) ?? [];
      if (entries.length === 0) {
        editorEntries.append(
          make(documentObject, "p", "ordax-devtools-empty", translate("devtools.editor.noEntries")),
        );
      }
      for (const entry of entries) {
        const entryPath = typeof entry === "string" ? entry : entry?.path ?? entry?.name ?? "";
        if (!entryPath) continue;
        const kind = typeof entry === "object" && entry !== null
          ? entry.type ?? entry.kind
          : null;
        const isDirectory = kind === "directory" || kind === "dir"
          || (typeof entry === "object" && entry !== null && entry.directory === true);
        const depth = typeof entry === "object" && entry !== null
          && Number.isInteger(entry.depth) ? entry.depth : 0;
        const label = typeof entry === "object" && entry !== null && entry.name
          ? entry.name
          : entryPath;
        const isSymlink = kind === "symlink";
        const button = make(
          documentObject, "button", "ordax-devtools-entry",
          `${"  ".repeat(depth)}${isDirectory ? "📁" : isSymlink ? "🔗" : "📄"} ${label}`,
        );
        button.type = "button";
        button.dataset.devtoolsEditorEntry = entryPath;
        button.dataset.devtoolsEditorKind = isDirectory ? "directory"
          : isSymlink ? "symlink" : "file";
        listen(button, "mousedown", keepFocus);
        listen(button, "click", () => {
          // Arquivo: o caminho só muda quando a abertura confirma —
          // senão a guarda de dirty recusa abrir, mas o Salvar seguinte
          // escreveria o conteúdo aberto no arquivo clicado.
          if (isDirectory) {
            editorPath.input.value = entryPath;
            void listEditorTree(entryPath);
          } else {
            void openEditorFile(entryPath);
          }
        });
        actionButtons.push(button);
        editorEntries.append(button);
      }
      render();
      const summary = translate("devtools.editor.treeSummary",
        { path, count: entries.length });
      return result.truncated === true
        ? `${summary}\n${translate("devtools.editor.treeTruncated")}`
        : summary;
    },
  });

  editorPanel.append(
    editorPath.wrap,
    buttonRow(
      makeButton("devtools.editor.tree", "editor.tree", () => {
        void listEditorTree(editorPathValue() || ".");
      }),
      makeButton("devtools.editor.read", "editor.read", () => {
        const path = editorPathValue();
        if (!path) return refuse("devtools.editor.emptyPath");
        return void openEditorFile(path);
      }),
      makeButton("devtools.editor.write", "editor.write", () => {
        const path = editorPathValue();
        if (!path) return refuse("devtools.editor.emptyPath");
        let content = String(editorText.value ?? "");
        const sameFile = path === openedPath;
        if (sameFile && openedLineEnding === "\r\n" && !content.includes("\r")) {
          content = content.replace(/\n/g, "\r\n");
        }
        return void perform("editor", "editor.write", {
          path,
          content,
          // Salvar o arquivo aberto prova que ele não mudou por fora;
          // salvar com outro caminho é "salvar como", sem revisão.
          ...(sameFile && openedRevision
            ? { expectedRevision: openedRevision } : {}),
          ...(editorEncodingFor?.path === path
            ? { encoding: editorEncodingFor.encoding } : {}),
        }, {
          successId: "devtools.editor.saved",
          onResult: (result) => {
            openedPath = path;
            openedRevision = typeof result.revision === "string"
              ? result.revision : null;
            savedContent = content;
            discardArmedFor = null;
            editorText.dataset.dirty = "false";
            return resultText(result);
          },
        });
      }, "ordax-devtools-button ordax-devtools-button-primary"),
    ),
    buttonRow(
      makeButton("devtools.editor.createFile", "editor.create", () => {
        const path = editorPathValue();
        if (!path) return refuse("devtools.editor.emptyPath");
        editorDeleteArmedPath = null;
        return void perform("editor", "editor.create",
          { path, kind: "file", content: "" }, {
            successId: "devtools.editor.created",
            onResult: (result) => {
              editorText.value = "";
              return resultText(result);
            },
          });
      }),
      makeButton("devtools.editor.createFolder", "editor.create", () => {
        const path = editorPathValue();
        if (!path) return refuse("devtools.editor.emptyPath");
        editorDeleteArmedPath = null;
        return void perform("editor", "editor.create",
          { path, kind: "directory" }, { successId: "devtools.editor.created" });
      }),
      editorDeleteButton,
    ),
    editorRenameTo.wrap,
    buttonRow(
      makeButton("devtools.editor.rename", "editor.rename", () => {
        const from = editorPathValue();
        if (!from) return refuse("devtools.editor.emptyPath");
        const to = String(editorRenameTo.input.value ?? "").trim();
        if (!to) return refuse("devtools.editor.emptyRenameTo");
        editorDeleteArmedPath = null;
        return void perform("editor", "editor.rename", { from, to }, {
          successId: "devtools.editor.renamed",
          onResult: (result) => {
            editorPath.input.value = to;
            editorRenameTo.input.value = "";
            if (openedPath === from) openedPath = to;
            return resultText(result);
          },
        });
      }),
    ),
    editorEntries,
    editorText,
    makeOutput("editor"),
  );

  // --- Containers / VM -----------------------------------------------------
  const containersVmPanel = make(documentObject, "div", "ordax-devtools-panel");
  const containerList = make(documentObject, "div", "ordax-devtools-list");
  containerList.dataset.devtoolsContainerList = "true";
  const vmList = make(documentObject, "div", "ordax-devtools-list");
  vmList.dataset.devtoolsVmList = "true";

  const renderItemList = (container, result, keys, emptyId, itemActions) => {
    clearChildren(container);
    const items = listFrom(result, keys) ?? [];
    if (items.length === 0) {
      container.append(make(documentObject, "p", "ordax-devtools-empty", translate(emptyId)));
    }
    for (const item of items) {
      const name = typeof item === "string" ? item : item?.name ?? item?.id ?? "";
      if (!name) continue;
      const row = make(documentObject, "div", "ordax-devtools-item-row");
      const detail = typeof item === "object" && item !== null
        ? [
          item.status ?? item.state,
          typeof item.running === "boolean"
            ? translate(item.running ? "devtools.item.running" : "devtools.item.stopped") : null,
          item.status || item.state ? item.image : null,
        ].filter((part) => typeof part === "string" && part)
        : [];
      row.append(make(
        documentObject, "span", "ordax-devtools-item-name",
        detail.length > 0 ? `${name} — ${detail.join(" · ")}` : name,
      ));
      for (const { labelId, action, payload } of itemActions(item, name)) {
        row.append(makeButton(labelId, action, () => {
          void perform("containers-vm", action, payload, {
            then: action.endsWith(".logs") ? undefined
              : action.startsWith("vm.")
                ? { action: "vm.list", payload: {}, onResult: renderVmList }
                : { action: "containers.list", payload: {}, onResult: renderContainerList },
          });
        }));
      }
      container.append(row);
    }
    render();
    return items.length === 0 ? translate(emptyId)
      : translate("devtools.items.count", { count: items.length });
  };
  const renderContainerList = (result) => renderItemList(
    containerList, result, ["containers", "items"], "devtools.containers.none",
    (item, name) => {
      const status = typeof item === "object" && item !== null
        ? String(item.status ?? item.state ?? "") : "";
      if (!/^(up|running)\b/i.test(status)) return [];
      return [{
        labelId: "devtools.containers.stop",
        action: "containers.stop",
        payload: { container: (typeof item === "object" && item !== null && item.id) || name },
      }];
      const container = (typeof item === "object" && item !== null && item.id) || name;
      return [
        { labelId: "devtools.containers.start", action: "containers.start", payload: { container } },
        { labelId: "devtools.containers.stop", action: "containers.stop", payload: { container } },
        { labelId: "devtools.containers.restart", action: "containers.restart", payload: { container } },
        { labelId: "devtools.containers.logs", action: "containers.logs", payload: { container } },
      ];
    },
  );
  const renderVmList = (result) => renderItemList(
    vmList, result, ["vms", "items"], "devtools.vm.none",
    (item, name) => [
      typeof item === "object" && item !== null && item.running === true
        ? { labelId: "devtools.vm.stop", action: "vm.stop", payload: { name } }
        : { labelId: "devtools.vm.start", action: "vm.start", payload: { name } },
    ],
  );

  const containerImage = makeField(
    "devtools.containers.image", "devtools.containers.imagePlaceholder", "devtoolsContainerImage",
  );
  const containerName = makeField(
    "devtools.containers.name", "devtools.containers.namePlaceholder", "devtoolsContainerName",
  );
  const vmName = makeField("devtools.vm.name", "devtools.vm.namePlaceholder", "devtoolsVmName");

  containersVmPanel.append(
    make(documentObject, "h5", "ordax-devtools-subtitle", translate("devtools.containers.title")),
    buttonRow(
      makeButton("devtools.containers.status", "containers.status", () => {
        void perform("containers-vm", "containers.status", {});
      }),
      makeButton("devtools.containers.list", "containers.list", () => {
        void perform("containers-vm", "containers.list", {}, { onResult: renderContainerList });
      }),
    ),
    containerList,
    containerImage.wrap,
    containerName.wrap,
    buttonRow(
      makeButton("devtools.containers.run", "containers.run", () => {
        const image = String(containerImage.input.value ?? "").trim();
        if (!image) return refuse("devtools.containers.emptyImage");
        const name = String(containerName.input.value ?? "").trim();
        return void perform("containers-vm", "containers.run",
          name ? { image, name } : { image },
          { then: { action: "containers.list", payload: {}, onResult: renderContainerList } });
      }, "ordax-devtools-button ordax-devtools-button-primary"),
      makeButton("devtools.containers.stop", "containers.stop", () => {
        const container = String(containerName.input.value ?? "").trim();
        if (!container) return refuse("devtools.containers.emptyName");
        return void perform("containers-vm", "containers.stop", { container },
          { then: { action: "containers.list", payload: {}, onResult: renderContainerList } });
      }),
    ),
    make(documentObject, "h5", "ordax-devtools-subtitle", translate("devtools.vm.title")),
    buttonRow(
      makeButton("devtools.vm.status", "vm.status", () => {
        void perform("containers-vm", "vm.status", {});
      }),
      makeButton("devtools.vm.list", "vm.list", () => {
        void perform("containers-vm", "vm.list", {}, { onResult: renderVmList });
      }),
    ),
    vmList,
    vmName.wrap,
    buttonRow(
      makeButton("devtools.vm.start", "vm.start", () => {
        const name = String(vmName.input.value ?? "").trim();
        if (!name) return refuse("devtools.vm.emptyName");
        return void perform("containers-vm", "vm.start", { name },
          { then: { action: "vm.list", payload: {}, onResult: renderVmList } });
      }, "ordax-devtools-button ordax-devtools-button-primary"),
      makeButton("devtools.vm.stop", "vm.stop", () => {
        const name = String(vmName.input.value ?? "").trim();
        if (!name) return refuse("devtools.vm.emptyName");
        return void perform("containers-vm", "vm.stop", { name },
          { then: { action: "vm.list", payload: {}, onResult: renderVmList } });
      }),
    ),
    makeOutput("containers-vm"),
  );

  // --- SSH -----------------------------------------------------------------
  const sshPanel = make(documentObject, "div", "ordax-devtools-panel");
  const sshHost = makeField("devtools.ssh.host", "devtools.ssh.hostPlaceholder", "devtoolsSshHost");
  const sshKeyName = makeField(
    "devtools.ssh.keyName", "devtools.ssh.keyNamePlaceholder", "devtoolsSshKeyName",
  );
  sshKeyName.input.value = "id_ed25519";
  sshPanel.append(
    buttonRow(
      makeButton("devtools.ssh.status", "ssh.status", () => {
        void perform("ssh", "ssh.status", {});
      }),
      makeButton("devtools.ssh.serverStart", "ssh.server.start", () => {
        void perform("ssh", "ssh.server.start", {});
      }),
      makeButton("devtools.ssh.serverStop", "ssh.server.stop", () => {
        void perform("ssh", "ssh.server.stop", {});
      }),
    ),
    sshKeyName.wrap,
    buttonRow(
      makeButton("devtools.ssh.keygen", "ssh.keygen", () => {
        const name = String(sshKeyName.input.value ?? "").trim();
        if (!name) return refuse("devtools.ssh.emptyKeyName");
        return void perform("ssh", "ssh.keygen", { name });
      }),
    ),
    sshHost.wrap,
    buttonRow(
      makeButton("devtools.ssh.test", "ssh.test", () => {
        const host = String(sshHost.input.value ?? "").trim();
        if (!host) return refuse("devtools.ssh.emptyHost");
        return void perform("ssh", "ssh.test", { host });
      }, "ordax-devtools-button ordax-devtools-button-primary"),
    ),
    makeOutput("ssh"),
  );

  // --- Sync ----------------------------------------------------------------
  const syncPanel = make(documentObject, "div", "ordax-devtools-panel");
  const syncSource = makeField(
    "devtools.sync.source", "devtools.sync.sourcePlaceholder", "devtoolsSyncSource",
  );
  const syncDestination = makeField(
    "devtools.sync.destination", "devtools.sync.destinationPlaceholder", "devtoolsSyncDestination",
  );
  const syncPayload = () => {
    const source = String(syncSource.input.value ?? "").trim();
    const destination = String(syncDestination.input.value ?? "").trim();
    return source && destination ? { source, destination } : null;
  };
  const syncApplyButton = makeButton("devtools.sync.apply", "sync.apply", () => {
    if (devtools === null) {
      setStatus("unavailable", translate("devtools.unavailable"));
      return;
    }
    if (!syncApplyArmed) {
      syncApplyArmed = true;
      syncApplyButton.dataset.armed = "true";
      setStatus("running", translate("devtools.sync.confirmApply"));
      return;
    }
    const payload = syncPayload();
    if (!payload) return refuse("devtools.sync.emptyPaths");
    syncApplyArmed = false;
    syncApplyButton.dataset.armed = "false";
    return void perform("sync", "sync.apply", payload);
  }, "ordax-devtools-button ordax-devtools-button-primary");
  syncPanel.append(
    syncSource.wrap,
    syncDestination.wrap,
    buttonRow(
      makeButton("devtools.sync.plan", "sync.plan", () => {
        syncApplyArmed = false;
        syncApplyButton.dataset.armed = "false";
        const payload = syncPayload();
        if (!payload) return refuse("devtools.sync.emptyPaths");
        return void perform("sync", "sync.plan", payload);
      }),
      syncApplyButton,
    ),
    makeOutput("sync"),
  );

  // --- Pacotes ---------------------------------------------------------------
  const packagesPanel = make(documentObject, "div", "ordax-devtools-panel");
  const packagesManager = makeField(
    "devtools.packages.manager", "devtools.packages.managerPlaceholder",
    "devtoolsPackagesManager",
  );
  packagesManager.input.value = "pip";
  const packagesName = makeField(
    "devtools.packages.name", "devtools.packages.namePlaceholder",
    "devtoolsPackagesName",
  );
  const packagesPayload = (needName) => {
    const manager = String(packagesManager.input.value ?? "").trim() || "pip";
    const name = String(packagesName.input.value ?? "").trim();
    if (needName && !name) return null;
    return needName ? { manager, name } : { manager };
  };
  packagesPanel.append(
    packagesManager.wrap,
    packagesName.wrap,
    buttonRow(
      makeButton("devtools.packages.status", "packages.status", () => {
        void perform("packages", "packages.status", {});
      }),
      makeButton("devtools.packages.list", "packages.list", () => {
        void perform("packages", "packages.list", packagesPayload(false));
      }),
      makeButton("devtools.packages.install", "packages.install", () => {
        const payload = packagesPayload(true);
        if (!payload) return refuse("devtools.packages.emptyName");
        return void perform("packages", "packages.install", payload);
      }, "ordax-devtools-button ordax-devtools-button-primary"),
      makeButton("devtools.packages.remove", "packages.remove", () => {
        const payload = packagesPayload(true);
        if (!payload) return refuse("devtools.packages.emptyName");
        return void perform("packages", "packages.remove", payload);
      }),
    ),
    makeOutput("packages"),
  );


  // --- abas ----------------------------------------------------------------
  const panelByTab = new Map([
    ["git", gitPanel],
    ["editor", editorPanel],
    ["containers-vm", containersVmPanel],
    ["ssh", sshPanel],
    ["sync", syncPanel],
    ["packages", packagesPanel],
  ]);
  for (const tabId of DEVTOOLS_TABS) {
    const button = make(
      documentObject, "button", "ordax-devtools-tab", translate(`devtools.tab.${tabId}`),
    );
    button.type = "button";
    button.setAttribute("role", "tab");
    button.dataset.devtoolsTab = tabId;
    // Aba NÃO usa keepFocus: o painel troca e o foco tem que sair do campo
    // que vai ficar oculto.
    listen(button, "click", () => selectTab(tabId));
    tabButtons.set(tabId, button);
    tabList.append(button);
    const panel = panelByTab.get(tabId);
    panel.setAttribute("role", "tabpanel");
    panel.dataset.devtoolsPanel = tabId;
    panels.set(tabId, panel);
  }

  function selectTab(tabId) {
    if (!DEVTOOLS_TABS.includes(tabId) || destroyed) return false;
    activeTab = tabId;
    syncApplyArmed = false;
    syncApplyButton.dataset.armed = "false";
    render();
    return true;
  }

  section.append(tabList, ...DEVTOOLS_TABS.map((tabId) => panels.get(tabId)));
  if (root) root.append(section);

  if (devtools === null) setStatus("unavailable", translate("devtools.unavailable"));
  else setStatus("ready", translate("devtools.ready"));
  render();

  return Object.freeze({
    element: section,
    selectTab,
    activeTab: () => activeTab,
    // Ação genérica para o coordenador: mesma trava/erro honesto dos botões,
    // saída no painel da aba ativa.
    invoke: (action, payload = {}) => perform(activeTab, action, payload),
    destroy() {
      destroyed = true;
      operation += 1;
      for (const [element, name, handler] of handlers) {
        element.removeEventListener(name, handler);
      }
      handlers.length = 0;
      if (section.parentNode) section.parentNode.removeChild(section);
    },
  });
}
