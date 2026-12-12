// Senhas e extensões do navegador do dono, via bridge (vault.* /
// extensions.*). Lista nunca traz senha: revelar é clique explícito e
// ocultar limpa da tela; autofill vai direto pra aba ativa pelo host,
// sem a senha passar pela UI. Sem bridge a UI diz indisponível; erro do
// host (token fixo) aparece nomeado, nunca como sucesso.


import { OWNER_DEVTOOLS_APPS_VAULT_SOURCE_MESSAGES } from "../../services/i18n/catalog/owner-devtools-apps-vault.mjs";

function fallbackTranslate(id, params = {}) {
  const text = OWNER_DEVTOOLS_APPS_VAULT_SOURCE_MESSAGES[id] ?? id;
  return text.replace(/\{(\w+)\}/g, (_m, k) => String(params[k] ?? `{${k}}`));
}

function make(documentObject, tag, className, text) {
  const element = documentObject.createElement(tag);
  if (className) element.className = className;
  if (text !== undefined) element.textContent = text;
  return element;
}

function clear(element) {
  while (element.children.length > 0) element.removeChild(element.children[0]);
}

function field(documentObject, label, type = "text") {
  const input = make(documentObject, "input", "ordax-browser-vault-input");
  input.setAttribute("type", type);
  input.setAttribute("placeholder", label);
  input.setAttribute("aria-label", label);
  if (type === "password") input.setAttribute("autocomplete", "new-password");
  return input;
}

function button(documentObject, signal, label, onClick) {
  const element = make(documentObject, "button", "ordax-browser-vault-button", label);
  element.setAttribute("type", "button");
  element.addEventListener("click", () => { void onClick(); }, { signal });
  return element;
}

export function mountBrowserVaultControls(rootOrOptions, maybeOptions) {
  const root = rootOrOptions && typeof rootOrOptions.append === "function"
    ? rootOrOptions
    : (rootOrOptions?.root ?? null);
  const options = root === rootOrOptions ? (maybeOptions ?? {}) : (rootOrOptions ?? {});
  const documentObject = options.documentObject ?? options.document
    ?? root?.ownerDocument ?? globalThis.document;
  if (!documentObject || typeof documentObject.createElement !== "function") {
    throw new TypeError("Browser vault controls require a document");
  }
  const translate = (id, params) => {
    const translated = typeof options.translate === "function"
      ? options.translate(id, params) : null;
    return translated && translated !== id ? translated : fallbackTranslate(id, params);
  };
  const bridge = options.bridge ?? null;
  const getActiveTabId = typeof options.getActiveTabId === "function"
    ? options.getActiveTabId : () => null;

  // Listener cleanup owner: every listener this mount registers carries
  // this signal; dispose() aborts it so remounts never stack handlers.
  const listenerController = new AbortController();
  // Revealed passwords auto-hide: a reveal left on screen indefinitely
  // (or surviving dispose in a detached node) defeats the vault.
  const revealTimers = new Set();
  const revealTimeoutMs = Number.isFinite(options.revealTimeoutMs)
    && options.revealTimeoutMs > 0 ? options.revealTimeoutMs : 30000;
  const clearRevealTimers = () => {
    for (const timer of revealTimers) clearTimeout(timer);
    revealTimers.clear();
  };
  const listen = (element, type, handler) =>
    element.addEventListener(type, handler, { signal: listenerController.signal });
  const section = make(documentObject, "section", "ordax-browser-vault");
  section.dataset.browserVault = "";
  section.append(make(documentObject, "h3", "", translate("browserVault.title")));
  section.append(make(documentObject, "p", "ordax-browser-vault-description",
    translate("browserVault.description")));
  const status = make(documentObject, "p", "ordax-browser-vault-status");
  status.setAttribute("role", "status");
  status.setAttribute("aria-live", "polite");

  if (bridge === null || typeof bridge.vaultList !== "function") {
    status.textContent = translate("browserVault.unavailable");
    section.append(status);
    root?.append(section);
    return Object.freeze({ element: section, dispose() {} });
  }

  const fail = (error) => {
    status.textContent = translate("browserVault.failedDetail",
      { message: error?.code ?? error?.message ?? error });
  };

  // -- senhas ------------------------------------------------------------
  const originInput = field(documentObject, translate("browserVault.origin"));
  const usernameInput = field(documentObject, translate("browserVault.username"));
  const passwordInput = field(documentObject, translate("browserVault.password"), "password");
  const labelInput = field(documentObject, translate("browserVault.label"));
  const saveRow = make(documentObject, "div", "ordax-browser-vault-row");
  const vaultList = make(documentObject, "ul", "ordax-browser-vault-list");

  const renderVault = async () => {
    clearRevealTimers();
    try {
      const { entries } = await bridge.vaultList();
      clear(vaultList);
      if (!entries || entries.length === 0) {
        vaultList.append(make(documentObject, "li", "", translate("browserVault.empty")));
        return;
      }
      for (const entry of entries) {
        const item = make(documentObject, "li", "ordax-browser-vault-entry");
        item.dataset.entryId = entry.id;
        const title = entry.label
          ? translate("browserVault.entryTitle", { label: entry.label, origin: entry.origin })
          : entry.origin;
        item.append(
          make(documentObject, "strong", "", title),
          make(documentObject, "span", "ordax-browser-vault-user", entry.username),
        );
        const revealed = make(documentObject, "span", "ordax-browser-vault-revealed");
        revealed.hidden = true;
        let showing = false;
        let revealTimer = null;
        const hideRevealed = () => {
          showing = false;
          if (revealTimer !== null) {
            clearTimeout(revealTimer);
            revealTimers.delete(revealTimer);
            revealTimer = null;
          }
          revealed.textContent = "";
          revealed.hidden = true;
          revealButton.textContent = translate("browserVault.reveal");
        };
        const revealButton = button(documentObject, listenerController.signal, translate("browserVault.reveal"), async () => {
          if (showing) { hideRevealed(); return; }
          try {
            const result = await bridge.vaultReveal(entry.id);
            revealed.textContent = result.entry?.password ?? "";
            revealed.hidden = false;
            showing = true;
            revealButton.textContent = translate("browserVault.hide");
            revealTimer = setTimeout(hideRevealed, revealTimeoutMs);
            revealTimers.add(revealTimer);
          } catch (error) { fail(error); }
        });
        item.append(
          revealed,
          revealButton,
          button(documentObject, listenerController.signal, translate("browserVault.autofill"), async () => {
            const tabId = getActiveTabId();
            if (!tabId) { fail(Object.assign(new Error("autofill-tab-unavailable"), { code: "autofill-tab-unavailable" })); return; }
            try {
              await bridge.vaultAutofill(tabId, entry.id);
              status.textContent = translate("browserVault.filled");
            } catch (error) { fail(error); }
          }),
          button(documentObject, listenerController.signal, translate("browserVault.delete"), async () => {
            try {
              await bridge.vaultDelete(entry.id);
              status.textContent = translate("browserVault.deleted");
              await renderVault();
            } catch (error) { fail(error); }
          }),
        );
        vaultList.append(item);
      }
    } catch (error) { fail(error); }
  };

  saveRow.append(
    originInput, usernameInput, passwordInput, labelInput,
    button(documentObject, listenerController.signal, translate("browserVault.save"), async () => {
      try {
        const submittedPassword = String(passwordInput.value ?? "");
        await bridge.vaultSave({
          origin: String(originInput.value ?? "").trim(),
          username: String(usernameInput.value ?? ""),
          password: submittedPassword,
          label: String(labelInput.value ?? "").trim(),
        });
        if (passwordInput.value === submittedPassword) passwordInput.value = "";
        status.textContent = translate("browserVault.saved");
        await renderVault();
      } catch (error) { fail(error); }
    }),
  );

  // -- extensões -----------------------------------------------------------
  const extensionsTitle = make(documentObject, "h3", "", translate("extensions.title"));
  const extensionsDescription = make(documentObject, "p", "ordax-browser-vault-description",
    translate("extensions.description"));
  const pathInput = field(documentObject, translate("extensions.path"));
  const installRow = make(documentObject, "div", "ordax-browser-vault-row");
  const extensionsList = make(documentObject, "ul", "ordax-browser-vault-list");

  const renderExtensions = async () => {
    try {
      const { extensions } = await bridge.extensionsList();
      clear(extensionsList);
      if (!extensions || extensions.length === 0) {
        extensionsList.append(make(documentObject, "li", "", translate("extensions.empty")));
        return;
      }
      for (const extension of extensions) {
        const item = make(documentObject, "li", "ordax-browser-vault-entry");
        item.dataset.extensionId = extension.id;
        item.append(
          make(documentObject, "strong", "", extension.name),
          make(documentObject, "span", "ordax-browser-vault-user",
            translate(extension.enabled ? "extensions.active" : "extensions.inactive")),
          button(documentObject, listenerController.signal,
            translate(extension.enabled ? "extensions.disable" : "extensions.enable"),
            async () => {
              try {
                await bridge.extensionsSetEnabled(extension.id, !extension.enabled);
                await renderExtensions();
              } catch (error) { fail(error); }
            }),
          button(documentObject, listenerController.signal, translate("extensions.remove"), async () => {
            try {
              await bridge.extensionsRemove(extension.id);
              status.textContent = translate("extensions.removed");
              await renderExtensions();
            } catch (error) { fail(error); }
          }),
        );
        extensionsList.append(item);
      }
    } catch (error) { fail(error); }
  };

  installRow.append(
    pathInput,
    button(documentObject, listenerController.signal, translate("extensions.install"), async () => {
      try {
        await bridge.extensionsInstall(String(pathInput.value ?? "").trim());
        pathInput.value = "";
        status.textContent = translate("extensions.installed");
        await renderExtensions();
      } catch (error) { fail(error); }
    }),
  );

  section.append(
    saveRow, vaultList, extensionsTitle, extensionsDescription,
    installRow, extensionsList, status,
  );
  root?.append(section);
  void renderVault();
  void renderExtensions();
  return Object.freeze({
    element: section,
    refresh: async () => { await renderVault(); await renderExtensions(); },
    dispose() {
      clearRevealTimers();
      // A revealed password or a typed one must not outlive the panel.
      for (const node of section.querySelectorAll?.(
        ".ordax-browser-vault-revealed") ?? []) {
        node.textContent = "";
        node.hidden = true;
      }
      passwordInput.value = "";
      clear(vaultList);
      clear(extensionsList);
      status.textContent = "";
      listenerController.abort();
    },
  });
}
