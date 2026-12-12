import { copyText as copyTextToClipboard } from "../workspace/lib/clipboard.mjs";

// Terminal clicável (OSK friendly): o notebook do dono tem o teclado
// quebrado, então tudo aqui funciona com mouse/trackpad — botões grandes
// de comandos comuns, botão Executar visível, histórico navegável por
// botões ↑/↓ (o OSK não tem setas) além de ArrowUp/ArrowDown, limpar,
// copiar e salvar a saída. O campo é um <input type="text"> comum, então
// o OSK (osk.mjs) o reconhece e o Enter do OSK chega como keydown Enter.
//
// Copiar e salvar NÃO são a mesma coisa: a área de transferência Wayland
// é volátil (o conteúdo morre com o dono da seleção e exige outro app
// aberto para colar), então o transcript só sobrevive de verdade como
// arquivo. Salvar baixa o transcript em `ordax-terminal-output.txt`
// (Blob + object URL + <a download>, o padrão dos exports da casa);
// salvar só anuncia sucesso quando a entrega confirma (saveText retorna
// boolean, nunca lança) — sem Blob/URL, a falha é nomeada, nunca fingida.
//
// Fronteira honesta: este módulo NÃO executa nada sozinho. Quem executa é
// o `port` injetado pelo coordenador:
//   port.run(command, commandId) -> Promise<{ stdout, stderr, exitCode,
//                                             cwd?, truncated?, interrupted? }>
//   port.cancel(commandId) -> Promise<...>  (opcional; botão Interromper)
// Sem port, a UI diz que o terminal está indisponível em vez de fingir.
// Erro do port, resultado malformado e exitCode != 0 aparecem como erro,
// nunca como sucesso. Copiar só anuncia sucesso quando a lib de clipboard
// confirma (copyText retorna boolean, nunca lança).
// Enviar com um comando já rodando (ou sem port) NÃO apaga o campo: a
// recusa é nomeada no status e o texto digitado fica onde está, para o
// dono reenviar sem redigitar pelo OSK quando o terminal liberar.
//
// Foco: montar NÃO rouba foco. Cliques com mouse nos botões usam
// mousedown+preventDefault (mesmo padrão do OSK) para o foco continuar no
// campo de comando; navegação por teclado (Tab/Enter/Espaço) segue normal.
// Enquanto um comando roda, os botões ganham aria-disabled em vez de
// `disabled`, para um botão focado não perder o foco para o <body>.
//
// Fonte: o tamanho do texto do terminal é ajustável NO painel — botões
// A−/percentual/A+ clicáveis (44px, mouse/OSK) e Ctrl +/-/0 no campo, que
// é a convenção que o zoom global de acessibilidade reserva a
// editores/terminais enquanto o dono digita. A escala (0.8–1.6, passo 0.1)
// vive na variável CSS --ordax-terminal-font-scale da seção e persiste
// fail-soft no storage (`ordax.terminal-font-scale/1`): storage
// ausente/corrompido ou que lança degrada para 100% na sessão, nunca
// quebra o terminal. Os botões de fonte nunca são bloqueados por comando
// rodando ou port ausente: são preferência de leitura, não execução.

export const TERMINAL_COMMON_COMMANDS = Object.freeze([
  "pwd",
  "ls",
  "whoami",
  "date",
  "uname -a",
  "df -h",
  "free -h",
]);

const DEFAULT_HISTORY_LIMIT = 100;

export const TERMINAL_HISTORY_STORAGE_KEY = "ordax.terminal-history/1";

// Normaliza um valor qualquer (lido do storage ou legado) para a lista de
// comandos válida: só strings não-vazias, sem duplicados consecutivos,
// cortada no limite pelos mais recentes.
export function normalizeTerminalHistory(value, limit = DEFAULT_HISTORY_LIMIT) {
  const cap = Number.isInteger(limit) && limit > 0 ? limit : DEFAULT_HISTORY_LIMIT;
  if (!Array.isArray(value)) return [];
  const result = [];
  for (const entry of value) {
    if (typeof entry !== "string") continue;
    const command = entry.trim();
    if (!command) continue;
    if (result[result.length - 1] !== command) result.push(command);
  }
  return result.slice(-cap);
}

function defaultHistoryStorage() {
  try {
    return globalThis.localStorage ?? null;
  } catch {
    return null; // origem opaca: acessar localStorage pode lançar
  }
}

// Persistence mechanics live here, not in composition (mesmo padrão de
// loadAccessibilitySettings): o storage é injetável para testes e hosts
// sem DOM; qualquer falha de leitura/escrita degrada em silêncio para o
// histórico em memória — persistir nunca pode quebrar a execução.
export function loadTerminalHistory(storage = defaultHistoryStorage(), limit = DEFAULT_HISTORY_LIMIT) {
  try {
    return normalizeTerminalHistory(JSON.parse(storage?.getItem(TERMINAL_HISTORY_STORAGE_KEY) ?? "null"), limit);
  } catch {
    return [];
  }
}

export function saveTerminalHistory(history, storage = defaultHistoryStorage(), limit = DEFAULT_HISTORY_LIMIT) {
  const value = normalizeTerminalHistory(history, limit);
  try { storage?.setItem(TERMINAL_HISTORY_STORAGE_KEY, JSON.stringify(value)); } catch { /* fail-soft */ }
  return value;
}

export const TERMINAL_FONT_SCALE_STORAGE_KEY = "ordax.terminal-font-scale/1";
export const TERMINAL_FONT_SCALE_MIN = 0.8;
export const TERMINAL_FONT_SCALE_MAX = 1.6;
export const TERMINAL_FONT_SCALE_STEP = 0.1;
export const TERMINAL_FONT_SCALE_DEFAULT = 1;

// Normaliza um valor qualquer (lido do storage ou passado pela API) para
// a escala discreta do painel: finita, no intervalo e no passo de 0.1.
export function normalizeTerminalFontScale(raw) {
  if (typeof raw !== "number" || !Number.isFinite(raw)) return TERMINAL_FONT_SCALE_DEFAULT;
  const stepped = Math.round(raw * 10) / 10;
  return Math.min(TERMINAL_FONT_SCALE_MAX, Math.max(TERMINAL_FONT_SCALE_MIN, stepped));
}

function defaultFontStorage() {
  try {
    return globalThis.localStorage ?? null;
  } catch {
    return null; // origem opaca: acessar localStorage pode lançar
  }
}

// O storage é injetável para testes e hosts (mesmo padrão do histórico):
// qualquer falha de leitura/escrita degrada para a sessão em memória.
export function loadTerminalFontScale(storage = defaultFontStorage()) {
  try {
    return normalizeTerminalFontScale(JSON.parse(storage?.getItem(TERMINAL_FONT_SCALE_STORAGE_KEY) ?? "null"));
  } catch {
    return TERMINAL_FONT_SCALE_DEFAULT;
  }
}

export function saveTerminalFontScale(scale, storage = defaultFontStorage()) {
  const value = normalizeTerminalFontScale(scale);
  try { storage?.setItem(TERMINAL_FONT_SCALE_STORAGE_KEY, JSON.stringify(value)); } catch { /* fail-soft */ }
  return value;
}

export const TERMINAL_OUTPUT_FILENAME = "ordax-terminal-output.txt";

// Entrega durável do transcript: Blob + object URL + <a download>, o
// mesmo caminho dos exports de memória/conta. Retorna boolean e nunca
// lança: API ausente (sem Blob/URL) ou clique impossível é false, e a
// UI nomeia a falha em vez de fingir que salvou.
function downloadTextFile(documentObject, text, filename) {
  try {
    const runtime = documentObject?.defaultView ?? globalThis;
    const BlobCtor = runtime.Blob ?? globalThis.Blob;
    const urlApi = runtime.URL ?? globalThis.URL;
    if (typeof BlobCtor !== "function"
      || typeof urlApi?.createObjectURL !== "function"
      || typeof urlApi?.revokeObjectURL !== "function") {
      return false;
    }
    const blob = new BlobCtor([text], { type: "text/plain;charset=utf-8" });
    const href = urlApi.createObjectURL(blob);
    try {
      const link = documentObject.createElement("a");
      if (typeof link.click !== "function") return false;
      link.href = href;
      link.download = filename;
      link.hidden = true;
      const host = documentObject.body ?? documentObject.documentElement;
      host?.append?.(link);
      link.click();
      link.remove?.();
      return true;
    } finally {
      urlApi.revokeObjectURL(href);
    }
  } catch {
    return false;
  }
}
// A saída também tem teto: o host limita cada resultado, mas o <pre>
// acumulava TODOS os resultados da sessão sem limite — cada append
// relê e concatena a string inteira, então uma sessão longa ficava
// quadrática e congelava o terminal no notebook. Vale o mesmo
// critério do host: ficam os caracteres mais recentes.
export const TERMINAL_OUTPUT_LIMIT = 262144;

function make(documentObject, tag, className, text) {
  const element = documentObject.createElement(tag);
  if (className) element.className = className;
  if (text !== undefined) element.textContent = text;
  return element;
}

// Aceita as duas chamadas:
//   mountTerminalControls(root, { documentObject|document, port, ... })
//   mountTerminalControls({ document, port, root?, ... })
// Na segunda, sem root, o elemento volta sem montar e quem chamou anexa.
function normalizeArgs(rootOrOptions, maybeOptions) {
  if (rootOrOptions && typeof rootOrOptions.append === "function") {
    return { root: rootOrOptions, options: maybeOptions ?? {} };
  }
  const options = rootOrOptions ?? {};
  const root = options.root ?? options.container ?? null;
  if (root !== null && typeof root.append !== "function") {
    throw new TypeError("Terminal controls root must be a mount element");
  }
  return { root, options };
}

export function mountTerminalControls(rootOrOptions, maybeOptions) {
  const { root, options } = normalizeArgs(rootOrOptions, maybeOptions);
  const documentObject = options.documentObject ?? options.document
    ?? root?.ownerDocument ?? globalThis.document;
  if (!documentObject || typeof documentObject.createElement !== "function") {
    throw new TypeError("Terminal controls require a document");
  }
  const translate = typeof options.translate === "function"
    ? options.translate
    : (id) => id;
  const port = options.port ?? null;
  if (port !== null && typeof port.run !== "function") {
    throw new TypeError("Terminal controls port must implement run(command)");
  }
  const copy = typeof options.copyText === "function"
    ? options.copyText
    : (text) => copyTextToClipboard(text, { document: documentObject });
  const save = typeof options.saveText === "function"
    ? options.saveText
    : (text) => downloadTextFile(documentObject, text, TERMINAL_OUTPUT_FILENAME);
  const commands = Array.isArray(options.commands) && options.commands.length > 0
    ? options.commands.filter((command) => typeof command === "string" && command.trim())
    : TERMINAL_COMMON_COMMANDS;
  const historyLimit = Number.isInteger(options.historyLimit) && options.historyLimit > 0
    ? options.historyLimit
    : DEFAULT_HISTORY_LIMIT;
  const outputLimit = Number.isInteger(options.outputLimit) && options.outputLimit > 0
    ? options.outputLimit
    : TERMINAL_OUTPUT_LIMIT;
  const historyStorage = options.historyStorage !== undefined
    ? options.historyStorage
    : (options.storage !== undefined ? options.storage : defaultHistoryStorage());
  const fontStorage = options.fontStorage !== undefined ? options.fontStorage : defaultFontStorage();
  let fontScale = loadTerminalFontScale(fontStorage);

  const section = make(documentObject, "section", "ordax-terminal");
  section.dataset.terminal = "";
  section.append(
    make(documentObject, "h4", "ordax-terminal-title", translate("terminal.title")),
    make(documentObject, "p", "ordax-terminal-copy", translate("terminal.description")),
  );

  const status = make(documentObject, "p", "ordax-terminal-status");
  status.setAttribute("role", "status");
  status.setAttribute("aria-live", "polite");

  const output = make(documentObject, "pre", "ordax-terminal-output");
  output.setAttribute("role", "log");
  output.setAttribute("aria-live", "polite");
  output.setAttribute("aria-label", translate("terminal.outputLabel"));
  output.tabIndex = 0;
  output.dataset.terminalOutput = "true";

  const quickRow = make(documentObject, "div", "ordax-terminal-quick");
  quickRow.setAttribute("role", "group");
  quickRow.setAttribute("aria-label", translate("terminal.commonCommands"));
  const quickButtons = commands.map((command) => {
    const button = make(documentObject, "button", "ordax-terminal-quick-button", command);
    button.type = "button";
    button.dataset.terminalCommand = command;
    quickRow.append(button);
    return button;
  });

  const formRow = make(documentObject, "div", "ordax-terminal-form");
  const prompt = make(documentObject, "span", "ordax-terminal-prompt", "$");
  prompt.setAttribute("aria-hidden", "true");
  prompt.dataset.terminalPrompt = "true";
  const input = make(documentObject, "input", "ordax-terminal-input");
  input.type = "text";
  input.dataset.terminalInput = "true";
  input.setAttribute("aria-label", translate("terminal.inputLabel"));
  input.setAttribute("placeholder", translate("terminal.placeholder"));
  input.setAttribute("autocomplete", "off");
  input.setAttribute("autocapitalize", "off");
  input.setAttribute("spellcheck", "false");

  const previousButton = make(documentObject, "button", "ordax-terminal-history-button", "↑");
  previousButton.type = "button";
  previousButton.dataset.terminalHistory = "previous";
  previousButton.setAttribute("aria-label", translate("terminal.historyPrevious"));
  const nextButton = make(documentObject, "button", "ordax-terminal-history-button", "↓");
  nextButton.type = "button";
  nextButton.dataset.terminalHistory = "next";
  nextButton.setAttribute("aria-label", translate("terminal.historyNext"));

  const runButton = make(documentObject, "button", "ordax-terminal-run", translate("terminal.run"));
  runButton.type = "button";
  runButton.dataset.terminalRun = "true";
  formRow.append(prompt, input, previousButton, nextButton, runButton);

  const actionRow = make(documentObject, "div", "ordax-terminal-actions");
  const copyButton = make(documentObject, "button", "ordax-terminal-action", translate("terminal.copy"));
  copyButton.type = "button";
  copyButton.dataset.terminalCopy = "true";
  const interruptButton = make(documentObject, "button", "ordax-terminal-action", translate("terminal.interrupt"));
  interruptButton.type = "button";
  interruptButton.dataset.terminalInterrupt = "true";
  const saveButton = make(documentObject, "button", "ordax-terminal-action", translate("terminal.save"));
  saveButton.type = "button";
  saveButton.dataset.terminalSave = "true";
  const clearButton = make(documentObject, "button", "ordax-terminal-action", translate("terminal.clear"));
  clearButton.type = "button";
  clearButton.dataset.terminalClear = "true";
  const fontSmallerButton = make(documentObject, "button", "ordax-terminal-action", "A\u2212");
  fontSmallerButton.type = "button";
  fontSmallerButton.dataset.terminalFont = "smaller";
  fontSmallerButton.setAttribute("aria-label", translate("terminal.fontSmaller"));
  const fontResetButton = make(documentObject, "button", "ordax-terminal-action", "100%");
  fontResetButton.type = "button";
  fontResetButton.dataset.terminalFont = "reset";
  fontResetButton.setAttribute("aria-label", translate("terminal.fontReset"));
  const fontLargerButton = make(documentObject, "button", "ordax-terminal-action", "A+");
  fontLargerButton.type = "button";
  fontLargerButton.dataset.terminalFont = "larger";
  fontLargerButton.setAttribute("aria-label", translate("terminal.fontLarger"));
  actionRow.append(interruptButton, copyButton, saveButton, clearButton, fontSmallerButton, fontResetButton, fontLargerButton);

  const searchRow = make(documentObject, "div", "ordax-terminal-search");
  searchRow.setAttribute("role", "group");
  searchRow.setAttribute("aria-label", translate("terminal.searchLabel"));
  const searchInput = make(documentObject, "input", "ordax-terminal-search-input");
  searchInput.type = "text";
  searchInput.dataset.terminalSearchInput = "true";
  searchInput.setAttribute("aria-label", translate("terminal.searchLabel"));
  searchInput.setAttribute("placeholder", translate("terminal.searchPlaceholder"));
  searchInput.setAttribute("autocomplete", "off");
  searchInput.setAttribute("autocapitalize", "off");
  searchInput.setAttribute("spellcheck", "false");
  const searchButton = make(documentObject, "button", "ordax-terminal-action", translate("terminal.search"));
  searchButton.type = "button";
  searchButton.dataset.terminalSearchButton = "true";
  const searchPreviousButton = make(documentObject, "button", "ordax-terminal-history-button", "\u2191");
  searchPreviousButton.type = "button";
  searchPreviousButton.dataset.terminalSearchNav = "previous";
  searchPreviousButton.setAttribute("aria-label", translate("terminal.searchPrevious"));
  const searchNextButton = make(documentObject, "button", "ordax-terminal-history-button", "\u2193");
  searchNextButton.type = "button";
  searchNextButton.dataset.terminalSearchNav = "next";
  searchNextButton.setAttribute("aria-label", translate("terminal.searchNext"));
  searchRow.append(searchInput, searchButton, searchPreviousButton, searchNextButton);

  section.append(status, output, quickRow, formRow, actionRow, searchRow);
  if (root) root.append(section);

  let destroyed = false;
  let pending = false;
  let operation = 0;
  const history = loadTerminalHistory(historyStorage, historyLimit);
  let historyIndex = null; // null = rascunho atual, fora do histórico
  let draft = "";
  let activeCommandId = null;
  let commandSequence = 0;
  // Busca na saída: `matches` são offsets no texto exibido no momento da
  // busca; qualquer texto novo anexado os invalida (ver appendOutput).
  const searchState = { query: "", matches: [], index: -1 };
  // Diretório atual da sessão, como o host reporta. null = ainda
  // desconhecido: o prompt é o "$" puro, sem inventar caminho.
  let currentCwd = null;

  const promptLabel = () => (currentCwd ? `${currentCwd} $` : "$");

  const renderPrompt = () => {
    prompt.textContent = promptLabel();
    if (currentCwd) section.dataset.cwd = currentCwd;
    else delete section.dataset.cwd;
  };

  const noteResultCwd = (result) => {
    if (typeof result?.cwd === "string" && result.cwd) {
      currentCwd = result.cwd;
      renderPrompt();
    }
  };

  const resetSearchMatches = () => {
    searchState.matches = [];
    searchState.index = -1;
    delete output.dataset.searchMatches;
    delete output.dataset.searchIndex;
    delete output.dataset.searchOffset;
  };

  const computeMatches = (query) => {
    const haystack = String(output.textContent ?? "").toLowerCase();
    const needle = query.toLowerCase();
    const matches = [];
    let from = 0;
    for (;;) {
      const at = haystack.indexOf(needle, from);
      if (at < 0) break;
      matches.push(at);
      from = at + Math.max(needle.length, 1);
    }
    return matches;
  };

  const announceSearchMatch = () => {
    const offset = searchState.matches[searchState.index];
    output.dataset.searchMatches = String(searchState.matches.length);
    output.dataset.searchIndex = String(searchState.index);
    output.dataset.searchOffset = String(offset);
    if (typeof output.scrollHeight === "number" && output.textContent.length > 0) {
      output.scrollTop = Math.round((offset / output.textContent.length) * output.scrollHeight);
    }
    setStatus("ready", "terminal.searchMatch", {
      current: searchState.index + 1,
      total: searchState.matches.length,
    });
  };

  const search = (rawQuery) => {
    if (destroyed) return 0;
    const query = String(rawQuery ?? searchInput.value ?? "").trim();
    searchState.query = query;
    if (!query) {
      resetSearchMatches();
      return 0;
    }
    searchState.matches = computeMatches(query);
    searchState.index = searchState.matches.length > 0 ? 0 : -1;
    if (searchState.matches.length === 0) {
      output.dataset.searchMatches = "0";
      delete output.dataset.searchIndex;
      delete output.dataset.searchOffset;
      setStatus("ready", "terminal.searchNotFound", { query });
      return 0;
    }
    announceSearchMatch();
    return searchState.matches.length;
  };

  const stepSearch = (direction) => {
    if (destroyed) return -1;
    const query = String(searchInput.value ?? "").trim();
    if (!query) return -1;
    if (query !== searchState.query || searchState.matches.length === 0) {
      search(query);
      return searchState.index;
    }
    const total = searchState.matches.length;
    searchState.index = (((searchState.index + direction) % total) + total) % total;
    announceSearchMatch();
    return searchState.index;
  };

  const setStatus = (state, messageId, params) => {
    status.dataset.state = state;
    status.textContent = translate(messageId, params);
  };

  const applyFontScale = (next, { announce = false } = {}) => {
    fontScale = normalizeTerminalFontScale(next);
    section.style?.setProperty?.("--ordax-terminal-font-scale", String(fontScale));
    section.dataset.terminalFontScale = String(fontScale);
    fontResetButton.textContent = `${Math.round(fontScale * 100)}%`;
    fontSmallerButton.setAttribute("aria-disabled", String(fontScale <= TERMINAL_FONT_SCALE_MIN));
    fontLargerButton.setAttribute("aria-disabled", String(fontScale >= TERMINAL_FONT_SCALE_MAX));
    saveTerminalFontScale(fontScale, fontStorage);
    if (announce && !destroyed) {
      setStatus(port === null ? "unavailable" : "ready", "terminal.fontSize", { percent: Math.round(fontScale * 100) });
    }
    return fontScale;
  };
  const stepFontScale = (direction) => applyFontScale(fontScale + direction * TERMINAL_FONT_SCALE_STEP, { announce: true });

  const appendOutput = (text) => {
    if (!text) return;
    // O texto mudou: offsets de ocorrências calculados antes não valem
    // mais — invalidar ANTES de anexar e de rolar para o fim.
    if (searchState.matches.length > 0 || output.dataset.searchMatches !== undefined) {
      resetSearchMatches();
    }
    output.textContent += text.endsWith("\n") ? text : `${text}\n`;
    if (output.textContent.length > outputLimit) {
      // Corta a cabeça em fronteira de linha: o que some é a saída mais
      // antiga, nunca uma linha pela metade nem a saída recente.
      const excess = output.textContent.length - outputLimit;
      const lineBreak = output.textContent.indexOf("\n", excess);
      output.textContent = lineBreak >= 0
        ? output.textContent.slice(lineBreak + 1)
        : output.textContent.slice(excess);
    }
    if (typeof output.scrollHeight === "number") output.scrollTop = output.scrollHeight;
  };

  const render = () => {
    const unavailable = port === null;
    section.dataset.state = unavailable ? "unavailable" : pending ? "running" : "ready";
    for (const button of [...quickButtons, runButton, previousButton, nextButton]) {
      const blocked = unavailable || pending;
      button.setAttribute("aria-disabled", String(blocked));
      button.dataset.blocked = String(blocked);
    }
    // Interromper só faz sentido com comando rodando e port que cancela.
    const interruptBlocked = unavailable || !pending
      || typeof port?.cancel !== "function";
    interruptButton.setAttribute("aria-disabled", String(interruptBlocked));
    interruptButton.dataset.blocked = String(interruptBlocked);
    // O campo nunca é desabilitado: desabilitar o elemento focado joga o
    // foco para o <body> e fecha o OSK no meio da digitação.
    input.readOnly = unavailable;
  };

  const remember = (command) => {
    if (history[history.length - 1] !== command) history.push(command);
    while (history.length > historyLimit) history.shift();
    historyIndex = null;
    draft = "";
    saveTerminalHistory(history, historyStorage, historyLimit);
  };

  const run = async (rawCommand) => {
    if (destroyed) return false;
    const command = String(rawCommand ?? input.value ?? "").trim();
    if (!command) return false;
    if (port === null) {
      setStatus("unavailable", "terminal.unavailable");
      return false;
    }
    if (pending) {
      setStatus("running", "terminal.busy");
      return false;
    }
    const currentOperation = ++operation;
    pending = true;
    activeCommandId = `cmd-${++commandSequence}`;
    remember(command);
    appendOutput(`${promptLabel()} ${command}`);
    setStatus("running", "terminal.running", { command });
    render();
    try {
      const result = await port.run(command, activeCommandId);
      if (destroyed || currentOperation !== operation) return false;
      if (!result || typeof result !== "object" || !Number.isInteger(result.exitCode)) {
        appendOutput(translate("terminal.invalidResult"));
        setStatus("error", "terminal.invalidResult");
        return false;
      }
      noteResultCwd(result);
      if (typeof result.stdout === "string") appendOutput(result.stdout);
      if (typeof result.stderr === "string") appendOutput(result.stderr);
      if (result.truncated === true) appendOutput(translate("terminal.truncated"));
      if (result.interrupted === true) {
        appendOutput(`[exit ${result.exitCode}]`);
        setStatus("error", "terminal.interrupted", { command });
      } else if (result.exitCode === 0) {
        setStatus("ready", "terminal.done", { command });
      } else {
        appendOutput(`[exit ${result.exitCode}]`);
        if (typeof result.signal === "string" && result.signal) {
          setStatus("error", "terminal.signaled",
            { command, signal: result.signal, exitCode: result.exitCode });
        } else {
          setStatus("error", "terminal.exited", { command, exitCode: result.exitCode });
        }
      }
      status.dataset.exitCode = String(result.exitCode);
      return result.exitCode === 0;
    } catch (error) {
      if (destroyed || currentOperation !== operation) return false;
      const message = error instanceof Error && error.message ? error.message : String(error ?? "");
      appendOutput(message ? `${translate("terminal.failed")}: ${message}` : translate("terminal.failed"));
      setStatus("error", "terminal.failed", { command });
      delete status.dataset.exitCode;
      return false;
    } finally {
      if (!destroyed && currentOperation === operation) {
        pending = false;
        activeCommandId = null;
        render();
      }
    }
  };

  const submitInput = () => {
    const command = input.value;
    if (!String(command ?? "").trim()) return;
    if (port === null || pending) {
      // O run recusaria (indisponível/ocupado) SEM executar e sem entrar
      // no histórico: apagar o campo aqui destruiria o texto que o dono
      // digitou pelo OSK, obrigando a redigitar tudo pelo teclado
      // virtual. O texto fica no campo e o status nomeia a recusa; ele
      // envia de novo quando o terminal liberar.
      setStatus(port === null ? "unavailable" : "running",
        port === null ? "terminal.unavailable" : "terminal.busy");
      return;
    }
    input.value = "";
    void run(command);
  };

  const stepHistory = (direction) => {
    if (history.length === 0) return;
    if (historyIndex === null) {
      if (direction > 0) return;
      draft = input.value;
      historyIndex = history.length - 1;
    } else {
      historyIndex += direction;
      if (historyIndex >= history.length) {
        historyIndex = null;
        input.value = draft;
        return;
      }
      if (historyIndex < 0) historyIndex = 0;
    }
    input.value = history[historyIndex];
  };

  const interrupt = async () => {
    if (destroyed || !pending || !activeCommandId
      || typeof port?.cancel !== "function") return false;
    try {
      await port.cancel(activeCommandId);
      return true;
    } catch {
      return false;
    }
  };

  // Candidatos de completion: na posição de comando, só primeiros tokens
  // (nomes de comando); em posição de argumento, todas as palavras que a
  // sessão já viu — comandos comuns e histórico, sem fonte inventada.
  const completionCandidates = (commandPosition) => {
    const words = new Set();
    const collect = (text) => {
      String(text).split(/\s+/).filter(Boolean)
        .forEach((token, index) => {
          if (!commandPosition || index === 0) words.add(token);
        });
    };
    for (const command of commands) collect(command);
    for (const entry of history) collect(entry);
    return [...words];
  };

  const applyCompletion = (value, wordStart, caret, replacement, nextCaret) => {
    input.value = value.slice(0, wordStart) + replacement + value.slice(caret);
    if (typeof input.setSelectionRange === "function") {
      input.setSelectionRange(nextCaret, nextCaret);
    }
    return true;
  };

  const commonPrefixOf = (words) => {
    let common = words[0];
    for (const word of words.slice(1)) {
      let index = 0;
      while (index < common.length && common[index] === word[index]) index += 1;
      common = common.slice(0, index);
    }
    return common;
  };

  const completeFromWords = (words, value, wordStart, caret, token) => {
    const matches = words.filter((word) => word.startsWith(token));
    if (matches.length === 0) return false;
    const common = commonPrefixOf(matches);
    if (common.length > token.length) {
      return applyCompletion(value, wordStart, caret, common, wordStart + common.length);
    }
    if (matches.length === 1 && matches[0] === token && value[caret] !== " ") {
      return applyCompletion(value, wordStart, caret, `${token} `, caret + 1);
    }
    return false;
  };

  let completionSequence = 0;

  // Completion de arquivo: com `port.list`, os candidatos são os nomes
  // reais do diretório do trecho digitado. Ocultos só entram quando o
  // trecho já começa com ".". Sem correspondência — ou com o list
  // falhando — cai para as palavras locais.
  const completeFromFiles = async (value, wordStart, caret, token) => {
    const sequence = ++completionSequence;
    const slash = token.lastIndexOf("/");
    const dirPart = slash >= 0 ? token.slice(0, slash + 1) : "";
    const basePart = token.slice(slash + 1);
    let listing = null;
    try {
      listing = await port.list(dirPart === "" ? undefined : dirPart);
    } catch {
      listing = null;
    }
    if (destroyed || sequence !== completionSequence) return false;
    if (String(input.value ?? "") !== value) return false;
    const entries = Array.isArray(listing?.entries) ? listing.entries : null;
    if (entries !== null) {
      const showHidden = basePart.startsWith(".");
      const matches = entries.filter((entry) => entry
        && typeof entry.name === "string"
        && entry.name.startsWith(basePart)
        && (showHidden || !entry.name.startsWith(".")));
      if (matches.length > 0) {
        const common = commonPrefixOf(matches.map((entry) => entry.name));
        if (common.length > basePart.length) {
          const replacement = dirPart + common;
          return applyCompletion(value, wordStart, caret, replacement,
            wordStart + replacement.length);
        }
        if (matches.length === 1 && matches[0].name === basePart) {
          if (matches[0].directory === true) {
            const replacement = `${token}/`;
            return applyCompletion(value, wordStart, caret, replacement,
              wordStart + replacement.length);
          }
          if (value[caret] !== " ") {
            return applyCompletion(value, wordStart, caret, `${token} `, caret + 1);
          }
        }
        return false;
      }
    }
    return completeFromWords(completionCandidates(false), value, wordStart, caret, token);
  };

  const completeInput = () => {
    const value = String(input.value ?? "");
    const caret = typeof input.selectionStart === "number"
      ? Math.min(input.selectionStart, value.length)
      : value.length;
    const token = /\S*$/.exec(value.slice(0, caret))?.[0] ?? "";
    if (!token) return false;
    const wordStart = caret - token.length;
    const commandPosition = value.slice(0, wordStart).trim() === "";
    if (!commandPosition && port !== null && typeof port.list === "function") {
      void completeFromFiles(value, wordStart, caret, token);
      return true;
    }
    return completeFromWords(
      completionCandidates(commandPosition), value, wordStart, caret, token);
  };

  const clear = () => {
    output.textContent = "";
    searchState.query = "";
    resetSearchMatches();
    delete status.dataset.exitCode;
    setStatus(port === null ? "unavailable" : "ready",
      port === null ? "terminal.unavailable" : "terminal.cleared");
  };

  // Texto selecionado pelo dono DENTRO da saída, ou "" quando não há
  // seleção utilizável. Os dois extremos (âncora e foco) precisam estar
  // dentro da saída: seleção que começa ou termina fora dela inclui
  // texto de outra janela e não é a linha que o dono isolou.
  const selectedOutputText = () => {
    let selection = null;
    try {
      selection = typeof documentObject.getSelection === "function"
        ? documentObject.getSelection()
        : globalThis.getSelection?.() ?? null;
    } catch {
      selection = null;
    }
    if (!selection || selection.isCollapsed) return "";
    const text = typeof selection.toString === "function" ? String(selection.toString()) : "";
    if (!text) return "";
    const insideOutput = (node) => {
      for (let current = node; current; current = current.parentNode) {
        if (current === output) return true;
      }
      return false;
    };
    if (!insideOutput(selection.anchorNode)) return "";
    if (selection.focusNode && !insideOutput(selection.focusNode)) return "";
    return text;
  };

  const copyOutput = async () => {
    const selected = selectedOutputText();
    const text = selected || output.textContent;
    if (!text) {
      setStatus("ready", "terminal.nothingToCopy");
      return false;
    }
    let copied = false;
    try {
      copied = await copy(text) === true;
    } catch {
      copied = false;
    }
    if (destroyed) return false;
    setStatus(copied ? "ready" : "error",
      copied ? (selected ? "terminal.copiedSelection" : "terminal.copied") : "terminal.copyFailed");
    return copied;
  };

  const saveOutput = async () => {
    const text = output.textContent;
    if (!text) {
      setStatus("ready", "terminal.nothingToSave");
      return false;
    }
    let saved = false;
    try {
      saved = await save(text) === true;
    } catch {
      saved = false;
    }
    if (destroyed) return false;
    setStatus(saved ? "ready" : "error", saved ? "terminal.saved" : "terminal.saveFailed");
    return saved;
  };

  const focusSearch = () => {
    searchInput.focus?.({ preventScroll: true });
    searchInput.select?.();
  };

  const handleSearchKeydown = (event) => {
    if (event.key === "Enter") {
      event.preventDefault?.();
      if (event.shiftKey) stepSearch(-1);
      else if (String(searchInput.value ?? "").trim() !== searchState.query
        || searchState.matches.length === 0) search();
      else stepSearch(1);
    } else if (event.key === "Escape") {
      event.preventDefault?.();
      searchInput.value = "";
      searchState.query = "";
      resetSearchMatches();
      setStatus(port === null ? "unavailable" : "ready",
        port === null ? "terminal.unavailable" : "terminal.ready");
      input.focus?.({ preventScroll: true });
    }
  };

  const handleKeydown = (event) => {
    // Ctrl +/-/0 é do terminal enquanto o dono digita: ajusta a fonte.
    if (event.ctrlKey || event.metaKey) {
      if (event.key === "+" || event.key === "=") { event.preventDefault?.(); stepFontScale(1); return; }
      if (event.key === "-") { event.preventDefault?.(); stepFontScale(-1); return; }
      if (event.key === "0") { event.preventDefault?.(); applyFontScale(TERMINAL_FONT_SCALE_DEFAULT, { announce: true }); return; }
    }
    if ((event.ctrlKey || event.metaKey) && String(event.key ?? "").toLowerCase() === "f") {
      // Ctrl+F dentro do terminal é da busca na saída, não do navegador.
      event.preventDefault?.();
      focusSearch();
      return;
    }
    if (event.key === "l" && event.ctrlKey && !event.altKey && !event.metaKey) {
      // Ctrl+L: o gesto universal de limpar a tela; local, como o botão.
      event.preventDefault?.();
      clear();
      return;
    }
    if (event.key === "Tab") {
      // Tab completa a palavra (ver cabeçalho); nunca move o foco para
      // fora do campo, o que fecharia o OSK no meio da digitação.
      event.preventDefault?.();
      completeInput();
    } else if (event.key === "Enter") {
      event.preventDefault?.();
      submitInput();
    } else if (event.key === "ArrowUp") {
      event.preventDefault?.();
      stepHistory(-1);
    } else if (event.key === "ArrowDown") {
      event.preventDefault?.();
      stepHistory(1);
    } else if ((event.ctrlKey || event.metaKey)
      && String(event.key).toLowerCase() === "c" && pending
      && !input.selectionStart && !input.selectionEnd) {
      // Ctrl+C sem seleção, com comando rodando, interrompe (como
      // num terminal de verdade); com seleção continua copiando.
      event.preventDefault?.();
      void interrupt();
    }
  };
  // Clique de mouse não rouba o foco do campo (padrão do OSK); teclado sim.
  const keepFocus = (event) => event.preventDefault?.();
  const handlers = [];
  const listen = (element, name, handler) => {
    element.addEventListener(name, handler);
    handlers.push([element, name, handler]);
  };

  listen(input, "keydown", handleKeydown);
  listen(output, "keydown", handleKeydown);
  listen(searchInput, "keydown", handleSearchKeydown);
  listen(searchButton, "mousedown", keepFocus);
  listen(searchButton, "click", () => { search(); });
  listen(searchPreviousButton, "mousedown", keepFocus);
  listen(searchPreviousButton, "click", () => stepSearch(-1));
  listen(searchNextButton, "mousedown", keepFocus);
  listen(searchNextButton, "click", () => stepSearch(1));
  listen(runButton, "mousedown", keepFocus);
  listen(runButton, "click", submitInput);
  listen(previousButton, "mousedown", keepFocus);
  listen(previousButton, "click", () => stepHistory(-1));
  listen(nextButton, "mousedown", keepFocus);
  listen(nextButton, "click", () => stepHistory(1));
  listen(interruptButton, "mousedown", keepFocus);
  listen(interruptButton, "click", () => { void interrupt(); });
  listen(copyButton, "mousedown", keepFocus);
  listen(copyButton, "click", () => { void copyOutput(); });
  listen(saveButton, "mousedown", keepFocus);
  listen(saveButton, "click", () => { void saveOutput(); });
  listen(clearButton, "mousedown", keepFocus);
  listen(clearButton, "click", clear);
  listen(fontSmallerButton, "mousedown", keepFocus);
  listen(fontSmallerButton, "click", () => stepFontScale(-1));
  listen(fontResetButton, "mousedown", keepFocus);
  listen(fontResetButton, "click", () => applyFontScale(TERMINAL_FONT_SCALE_DEFAULT, { announce: true }));
  listen(fontLargerButton, "mousedown", keepFocus);
  listen(fontLargerButton, "click", () => stepFontScale(1));
  for (const button of quickButtons) {
    listen(button, "mousedown", keepFocus);
    listen(button, "click", () => { void run(button.dataset.terminalCommand); });
  }

  if (port === null) setStatus("unavailable", "terminal.unavailable");
  else setStatus("ready", "terminal.ready");
  render();
  applyFontScale(fontScale);

  // Consulta inicial do cwd da sessão, sem executar comando nenhum.
  // Só vale se nenhum comando rodou entretanto. Falha é silenciosa.
  if (port !== null && typeof port.cwd === "function") {
    const mountOperation = operation;
    void Promise.resolve()
      .then(() => port.cwd())
      .then((result) => {
        if (destroyed || operation !== mountOperation) return;
        noteResultCwd(result);
      })
      .catch(() => {});
  }

  return Object.freeze({
    element: section,
    run,
    interrupt,
    clear,
    copyOutput,
    saveOutput,
    search,
    searchNext: () => stepSearch(1),
    searchPrevious: () => stepSearch(-1),
    searchState: () => ({
      query: searchState.query,
      total: searchState.matches.length,
      index: searchState.index,
    }),
    cwd: () => currentCwd,
    fontScale: () => fontScale,
    setFontScale: (next) => applyFontScale(next, { announce: true }),
    history: () => [...history],
    focusInput() {
      input.focus?.({ preventScroll: true });
    },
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
