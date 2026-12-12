import { copyText as copyTextToClipboard } from "../workspace/lib/clipboard.mjs";

// Terminal clicável (OSK friendly): o notebook do dono tem o teclado
// quebrado, então tudo aqui funciona com mouse/trackpad — botões grandes
// de comandos comuns, botão Executar visível, histórico navegável por
// botões ↑/↓ (o OSK não tem setas) além de ArrowUp/ArrowDown, limpar e
// copiar a saída. O campo é um <input type="text"> comum, então o OSK
// (osk.mjs) o reconhece e o Enter do OSK chega como keydown Enter.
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
  const clearButton = make(documentObject, "button", "ordax-terminal-action", translate("terminal.clear"));
  clearButton.type = "button";
  clearButton.dataset.terminalClear = "true";
  actionRow.append(interruptButton, copyButton, clearButton);

  section.append(status, output, quickRow, formRow, actionRow);
  if (root) root.append(section);

  let destroyed = false;
  let pending = false;
  let operation = 0;
  const history = loadTerminalHistory(historyStorage, historyLimit);
  let historyIndex = null; // null = rascunho atual, fora do histórico
  let draft = "";
  let activeCommandId = null;
  let commandSequence = 0;

  const setStatus = (state, messageId, params) => {
    status.dataset.state = state;
    status.textContent = translate(messageId, params);
  };

  const appendOutput = (text) => {
    if (!text) return;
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
    appendOutput(`$ ${command}`);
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
      if (typeof result.stdout === "string") appendOutput(result.stdout);
      if (typeof result.stderr === "string") appendOutput(result.stderr);
      if (result.truncated === true) appendOutput(translate("terminal.truncated"));
      if (typeof result.cwd === "string" && result.cwd) {
        // Prompt mostra onde a sessão está; cd persiste no host.
        prompt.textContent = `${result.cwd} $`;
        section.dataset.cwd = result.cwd;
      }
      if (result.interrupted === true) {
        appendOutput(`[exit ${result.exitCode}]`);
        setStatus("error", "terminal.interrupted", { command });
      } else if (result.exitCode === 0) {
        setStatus("ready", "terminal.done", { command });
      } else {
        appendOutput(`[exit ${result.exitCode}]`);
        setStatus("error", "terminal.exited", { command, exitCode: result.exitCode });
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

  const clear = () => {
    output.textContent = "";
    delete status.dataset.exitCode;
    setStatus(port === null ? "unavailable" : "ready",
      port === null ? "terminal.unavailable" : "terminal.cleared");
  };

  const copyOutput = async () => {
    const text = output.textContent;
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
    setStatus(copied ? "ready" : "error", copied ? "terminal.copied" : "terminal.copyFailed");
    return copied;
  };

  const handleKeydown = (event) => {
    if (event.key === "Enter") {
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
  listen(clearButton, "mousedown", keepFocus);
  listen(clearButton, "click", clear);
  for (const button of quickButtons) {
    listen(button, "mousedown", keepFocus);
    listen(button, "click", () => { void run(button.dataset.terminalCommand); });
  }

  if (port === null) setStatus("unavailable", "terminal.unavailable");
  else setStatus("ready", "terminal.ready");
  render();

  return Object.freeze({
    element: section,
    run,
    interrupt,
    clear,
    copyOutput,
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
