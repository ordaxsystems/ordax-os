import { mountTerminalControls } from "./terminal-controls.mjs";

// Terminal com abas: a página do terminal era UMA sessão só — saída,
// histórico e comando rodando dividiam a mesma tela, e rodar dez
// coisas diferentes empilhava tudo no mesmo log. Aqui cada aba é um
// painel completo do terminal (terminal-controls.mjs, sem mudar uma
// linha dele) montado com a SUA porta de sessão:
//
//   options.portFactory(sessionId) -> port daquela sessão
//   options.port                   -> porta única (host sem fábrica)
//
// Com portFactory (owner-direct.mjs, terminalSession), cada aba tem
// sessão própria no host: diretório (cwd) independente, comando
// rodando sem bloquear as outras abas e commandIds com namespace da
// sessão. Fechar a aba interrompe o comando dela, destrói o painel e
// avisa o host (port.close) para esquecer a sessão.
//
// Sem portFactory (host/composição antigos), todas as abas dividem a
// mesma porta — e, portanto, a mesma sessão do host: as abas separam
// a TELA (saída, busca e rascunho de cada uma), mas o diretório é um
// só. É degradação nomeada, nunca fingida: este cabeçalho é o registro.
//
// Histórico de comandos e escala de fonte continuam os da página
// (mesmas chaves de storage do painel): uma aba nova nasce com o
// histórico salvo pelas outras; o ↑ de uma aba já aberta não enxerga
// comandos que outra aba salvou depois que ela montou — mesmo
// comportamento de duas janelas do terminal hoje.
//
// Foco: montar NÃO rouba foco (regra da casa). Abrir aba pelo botão +
// ou trocar de aba SÃO gestos do dono, então a aba ativada recebe o
// foco no campo dela. Alvos de clique >= 44px, como no resto da
// Surface (o dono usa mouse/trackpad + OSK).

export const TERMINAL_TAB_LIMIT = 8;

function make(documentObject, tag, className, text) {
  const element = documentObject.createElement(tag);
  if (className) element.className = className;
  if (text !== undefined) element.textContent = text;
  return element;
}

// Aceita as duas chamadas, mesmo padrão do terminal-controls:
//   mountTerminalTabs(root, { ... }) / mountTerminalTabs({ root?, ... })
function normalizeArgs(rootOrOptions, maybeOptions) {
  if (rootOrOptions && typeof rootOrOptions.append === "function") {
    return { root: rootOrOptions, options: maybeOptions ?? {} };
  }
  const options = rootOrOptions ?? {};
  const root = options.root ?? options.container ?? null;
  if (root !== null && typeof root.append !== "function") {
    throw new TypeError("Terminal tabs root must be a mount element");
  }
  return { root, options };
}

export function mountTerminalTabs(rootOrOptions, maybeOptions) {
  const { root, options } = normalizeArgs(rootOrOptions, maybeOptions);
  const documentObject = options.documentObject ?? options.document
    ?? root?.ownerDocument ?? globalThis.document;
  if (!documentObject || typeof documentObject.createElement !== "function") {
    throw new TypeError("Terminal tabs require a document");
  }
  const translate = typeof options.translate === "function"
    ? options.translate
    : (id) => id;
  const basePort = options.port ?? null;
  if (basePort !== null && typeof basePort.run !== "function") {
    throw new TypeError("Terminal tabs port must implement run(command)");
  }
  const portFactory = typeof options.portFactory === "function"
    ? options.portFactory
    : null;
  const maxTabs = Number.isInteger(options.maxTabs) && options.maxTabs > 0
    ? options.maxTabs
    : TERMINAL_TAB_LIMIT;

  const section = make(documentObject, "section", "ordax-terminal-tabs");
  section.dataset.terminalTabs = "";
  section.append(
    make(documentObject, "h4", "ordax-terminal-title", translate("terminal.title")),
    make(documentObject, "p", "ordax-terminal-copy", translate("terminal.description")),
  );

  const tabBar = make(documentObject, "div", "ordax-terminal-tabbar");
  tabBar.setAttribute("role", "tablist");
  tabBar.setAttribute("aria-label", translate("terminal.tabsLabel"));
  const newTabButton = make(documentObject, "button", "ordax-terminal-newtab", "+");
  newTabButton.type = "button";
  newTabButton.dataset.terminalNewTab = "true";
  newTabButton.setAttribute("aria-label", translate("terminal.newTab"));
  tabBar.append(newTabButton);

  const panels = make(documentObject, "div", "ordax-terminal-panels");
  section.append(tabBar, panels);
  if (root) root.append(section);

  let destroyed = false;
  let sequence = 0;
  let activeId = null;
  const sessions = [];
  const handlers = [];
  const listen = (element, name, handler) => {
    element.addEventListener(name, handler);
    handlers.push([element, name, handler]);
  };

  // As opções do painel são as mesmas do terminal-controls; só a porta
  // muda por aba. Storage/histórico/fonte ficam os da página.
  const panelOptions = (port) => {
    const panel = { documentObject, translate, port };
    for (const key of ["commands", "historyLimit", "outputLimit",
      "historyStorage", "fontStorage", "storage", "copyText", "saveText"]) {
      if (options[key] !== undefined) panel[key] = options[key];
    }
    return panel;
  };

  const syncNewTabButton = () => {
    const blocked = sessions.length >= maxTabs;
    newTabButton.setAttribute("aria-disabled", String(blocked));
    newTabButton.dataset.blocked = String(blocked);
  };

  // O painel anuncia o próprio estado no elemento (data-state) e o cwd
  // (data-cwd): a aba reflete os dois — ponto aceso enquanto um comando
  // roda naquela aba e o diretório dela no título da aba.
  const syncTab = (entry) => {
    const state = entry.handle.element.dataset.state;
    entry.tabButton.dataset.running = state === "running" ? "true" : "false";
    const cwd = entry.handle.cwd();
    if (cwd) entry.tabButton.title = cwd;
    else entry.tabButton.removeAttribute?.("title");
  };

  const observe = (entry) => {
    if (typeof globalThis.MutationObserver !== "function") return null;
    const observer = new globalThis.MutationObserver(() => syncTab(entry));
    observer.observe(entry.handle.element, {
      attributes: true,
      attributeFilter: ["data-state", "data-cwd"],
    });
    return observer;
  };

  const activate = (id, { focus = false } = {}) => {
    const entry = sessions.find((session) => session.id === id);
    if (!entry) return false;
    activeId = id;
    for (const session of sessions) {
      const isActive = session.id === id;
      session.handle.element.hidden = !isActive;
      session.tabButton.setAttribute("aria-selected", String(isActive));
      session.tabButton.tabIndex = isActive ? 0 : -1;
    }
    if (focus) entry.handle.focusInput();
    return true;
  };

  const openTab = ({ focus = false } = {}) => {
    if (destroyed || sessions.length >= maxTabs) return null;
    sequence += 1;
    const id = `tab-${sequence}`;
    const port = portFactory ? portFactory(id) : basePort;
    const handle = mountTerminalControls(panelOptions(port));

    const tabSet = make(documentObject, "span", "ordax-terminal-tabset");
    const tabButton = make(documentObject, "button", "ordax-terminal-tab");
    tabButton.type = "button";
    tabButton.setAttribute("role", "tab");
    tabButton.dataset.terminalTab = id;
    const dot = make(documentObject, "span", "ordax-terminal-tab-dot");
    dot.setAttribute("aria-hidden", "true");
    const label = make(documentObject, "span", "ordax-terminal-tab-label",
      translate("terminal.tab", { number: sequence }));
    tabButton.append(dot, label);
    const closeButton = make(documentObject, "button", "ordax-terminal-tab-close", "×");
    closeButton.type = "button";
    closeButton.dataset.terminalCloseTab = id;
    closeButton.setAttribute("aria-label", translate("terminal.closeTab"));
    tabSet.append(tabButton, closeButton);
    // append() de um filho já presente o move para o fim: a aba nova
    // entra e o botão + volta a ser o último da faixa.
    tabBar.append(tabSet);
    tabBar.append(newTabButton);
    panels.append(handle.element);

    const entry = {
      id, number: sequence, port, handle, tabSet, tabButton, observer: null,
    };
    entry.observer = observe(entry);
    sessions.push(entry);
    listen(tabButton, "click", () => activate(id, { focus: true }));
    listen(closeButton, "click", () => closeTab(id));
    syncTab(entry);
    syncNewTabButton();
    activate(id, { focus });
    return entry;
  };

  const closeTab = (id) => {
    const index = sessions.findIndex((session) => session.id === id);
    if (index < 0) return false;
    const [entry] = sessions.splice(index, 1);
    entry.observer?.disconnect?.();
    // Interrompe o comando da aba (se houver) ANTES de destruir:
    // destroy() invalida a operação e o cancelamento não sairia.
    void entry.handle.interrupt();
    entry.handle.destroy();
    if (entry.port && typeof entry.port.close === "function") {
      try {
        const closing = entry.port.close();
        if (closing && typeof closing.catch === "function") {
          closing.catch(() => {});
        }
      } catch { /* fail-soft: fechar a aba nunca trava a página */ }
    }
    if (entry.tabSet.parentNode) {
      entry.tabSet.parentNode.removeChild(entry.tabSet);
    }
    if (!destroyed) {
      if (sessions.length === 0) {
        // A página do terminal nunca fica sem sessão: fecha a última,
        // nasce uma nova, vazia.
        openTab({ focus: true });
      } else if (activeId === id) {
        const next = sessions[Math.min(index, sessions.length - 1)];
        activate(next.id, { focus: true });
      }
    }
    syncNewTabButton();
    return true;
  };

  listen(newTabButton, "click", () => { openTab({ focus: true }); });
  // Ctrl+PageUp/PageDown troca de aba sem tirar as mãos do teclado;
  // os gestos do painel (Tab completa, Ctrl+L limpa, Ctrl+F busca)
  // não usam essas teclas, então não há disputa.
  listen(section, "keydown", (event) => {
    if (!(event.ctrlKey || event.metaKey)) return;
    if (event.key !== "PageUp" && event.key !== "PageDown") return;
    if (sessions.length < 2) return;
    event.preventDefault?.();
    const current = sessions.findIndex((session) => session.id === activeId);
    const step = event.key === "PageDown" ? 1 : -1;
    const next = sessions[(current + step + sessions.length) % sessions.length];
    activate(next.id, { focus: true });
  });

  openTab();
  syncNewTabButton();

  return Object.freeze({
    element: section,
    openTab: () => {
      const entry = openTab({ focus: true });
      return entry ? entry.id : null;
    },
    closeTab,
    activateTab: (id) => activate(id, { focus: true }),
    tabs: () => sessions.map((session) => ({
      id: session.id,
      number: session.number,
      active: session.id === activeId,
      cwd: session.handle.cwd(),
    })),
    activeTab: () => activeId,
    destroy() {
      destroyed = true;
      while (sessions.length > 0) closeTab(sessions[0].id);
      for (const [element, name, handler] of handlers) {
        element.removeEventListener(name, handler);
      }
      handlers.length = 0;
      if (section.parentNode) section.parentNode.removeChild(section);
    },
  });
}
