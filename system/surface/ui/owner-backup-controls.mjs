// Backup do dono (owner-direct): consumidor UI da porta
// createOwnerSystemPorts().backup (export/inspect/restore sobre
// owner_state_backup.py), na janela Sistema ao lado das notas. Sem conta,
// sem senha; sem port a UI diz indisponível em vez de fingir. Restore só
// depois de verificar o mesmo arquivo e confirmar — clique acidental não
// substitui o state, mas também não há gate de conta/entitlement.

import { OWNER_SYSTEM_PANELS_SOURCE_MESSAGES } from "../../services/i18n/catalog/owner-system-panels.mjs";

function fallbackTranslate(id, params = {}) {
  const text = OWNER_SYSTEM_PANELS_SOURCE_MESSAGES[id] ?? id;
  return text.replace(/\{(\w+)\}/g, (_m, k) => String(params[k] ?? `{${k}}`));
}

function make(documentObject, tag, className, text) {
  const element = documentObject.createElement(tag);
  if (className) element.className = className;
  if (text !== undefined) element.textContent = text;
  return element;
}

export function mountOwnerBackupControls(rootOrOptions, maybeOptions) {
  const root = rootOrOptions && typeof rootOrOptions.append === "function"
    ? rootOrOptions
    : (rootOrOptions?.root ?? null);
  const options = root === rootOrOptions ? (maybeOptions ?? {}) : (rootOrOptions ?? {});
  const documentObject = options.documentObject ?? options.document
    ?? root?.ownerDocument ?? globalThis.document;
  if (!documentObject || typeof documentObject.createElement !== "function") {
    throw new TypeError("Owner backup controls require a document");
  }
  const translate = (id, params) => {
    const translated = typeof options.translate === "function" ? options.translate(id, params) : null;
    return translated && translated !== id ? translated : fallbackTranslate(id, params);
  };
  const port = options.port ?? null;
  if (port !== null && (typeof port.export !== "function"
    || typeof port.inspect !== "function" || typeof port.restore !== "function")) {
    throw new TypeError("Owner backup port must implement export(), inspect(archive) and restore(archive)");
  }

  const section = make(documentObject, "section", "ordax-owner-backup");
  section.dataset.ownerBackup = "";
  section.setAttribute("aria-label", translate("ownerBackup.title"));
  section.append(
    make(documentObject, "h4", "ordax-owner-backup-title", translate("ownerBackup.title")),
    make(documentObject, "p", "ordax-owner-backup-copy", translate("ownerBackup.description")),
  );
  const status = make(documentObject, "p", "ordax-owner-backup-status");
  status.setAttribute("role", "status");
  status.setAttribute("aria-live", "polite");

  const button = (datasetKey, labelId) => {
    const element = make(documentObject, "button", "ordax-owner-backup-button", translate(labelId));
    element.type = "button";
    element.dataset[datasetKey] = "true";
    return element;
  };
  const exportButton = button("ownerBackupExport", "ownerBackup.export");
  const archiveInput = make(documentObject, "input", "ordax-owner-backup-input");
  archiveInput.type = "text";
  archiveInput.dataset.ownerBackupArchive = "true";
  archiveInput.setAttribute("aria-label", translate("ownerBackup.archiveAria"));
  archiveInput.setAttribute("placeholder", translate("ownerBackup.archivePlaceholder"));
  const inspectButton = button("ownerBackupInspect", "ownerBackup.inspect");
  const restoreButton = button("ownerBackupRestore", "ownerBackup.restore");
  restoreButton.disabled = true;

  const exportRow = make(documentObject, "div", "ordax-owner-backup-row");
  exportRow.append(exportButton);
  const archiveRow = make(documentObject, "div", "ordax-owner-backup-row");
  archiveRow.append(archiveInput, inspectButton, restoreButton);
  section.append(status, exportRow, archiveRow);
  if (root) root.append(section);

  let destroyed = false;
  let busy = false;
  let verifiedArchive = null;
  let restoreArmed = false;
  const handlers = [];
  const listen = (element, name, handler) => {
    element.addEventListener(name, handler);
    handlers.push([element, name, handler]);
  };
  const setStatus = (state, text) => {
    status.dataset.state = state;
    status.textContent = text;
  };
  const setBusy = (value) => {
    busy = value;
    exportButton.disabled = value || !port;
    inspectButton.disabled = value || !port;
    restoreButton.disabled = value || !port || !verifiedArchive;
  };
  const disarmRestore = () => {
    restoreArmed = false;
    restoreButton.textContent = translate("ownerBackup.restore");
  };
  const fail = (error) => {
    const reason = error?.reason ?? error?.message ?? String(error);
    setStatus("error", translate("ownerBackup.failed", { message: reason }));
  };
  // Host devolve ok:false in-band (422 vira throw no ownerJson com reason,
  // mas export pode voltar 200 com ok:false): nunca anunciar sucesso falso.
  const ensureOk = (result) => {
    if (result && result.ok === false) {
      const detail = result.reason
        ?? (Array.isArray(result.errors) && result.errors.length
          ? result.errors.map((e) => e?.code ?? e?.message ?? String(e)).join(", ")
          : "backup-failed");
      throw Object.assign(new Error(detail), { reason: detail });
    }
    return result;
  };
  const fileCount = (result) => Array.isArray(result?.files) ? result.files.length : 0;

  if (!port) {
    setStatus("unavailable", translate("ownerBackup.unavailable"));
    setBusy(false);
  }

  listen(archiveInput, "input", () => {
    if (archiveInput.value.trim() !== verifiedArchive) {
      verifiedArchive = null;
      disarmRestore();
      restoreButton.disabled = true;
    }
  });

  listen(exportButton, "click", async () => {
    if (!port || busy || destroyed) return;
    setBusy(true);
    setStatus("working", translate("ownerBackup.working"));
    try {
      const result = ensureOk(await port.export());
      if (destroyed) return;
      const archive = String(result?.archive ?? "");
      if (archive) archiveInput.value = archive;
      verifiedArchive = null;
      disarmRestore();
      setStatus("ok", translate("ownerBackup.exported", {
        archive, files: fileCount(result),
      }));
    } catch (error) {
      if (!destroyed) fail(error);
    } finally {
      if (!destroyed) setBusy(false);
    }
  });

  listen(inspectButton, "click", async () => {
    if (!port || busy || destroyed) return;
    const archive = archiveInput.value.trim();
    if (!archive) {
      setStatus("error", translate("ownerBackup.archiveRequired"));
      return;
    }
    setBusy(true);
    setStatus("working", translate("ownerBackup.working"));
    try {
      const result = ensureOk(await port.inspect(archive));
      if (destroyed) return;
      verifiedArchive = archive;
      disarmRestore();
      setStatus("ok", translate("ownerBackup.inspected", { files: fileCount(result) }));
    } catch (error) {
      if (!destroyed) { verifiedArchive = null; fail(error); }
    } finally {
      if (!destroyed) setBusy(false);
    }
  });

  listen(restoreButton, "click", async () => {
    if (!port || busy || destroyed || !verifiedArchive) return;
    if (!restoreArmed) {
      restoreArmed = true;
      restoreButton.textContent = translate("ownerBackup.restoreConfirm");
      return;
    }
    const archive = verifiedArchive;
    setBusy(true);
    setStatus("working", translate("ownerBackup.working"));
    try {
      ensureOk(await port.restore(archive));
      if (destroyed) return;
      disarmRestore();
      setStatus("ok", translate("ownerBackup.restored", { archive }));
    } catch (error) {
      if (!destroyed) { disarmRestore(); fail(error); }
    } finally {
      if (!destroyed) setBusy(false);
    }
  });

  return Object.freeze({
    destroy() {
      destroyed = true;
      for (const [element, name, handler] of handlers) {
        element.removeEventListener?.(name, handler);
      }
      handlers.length = 0;
      section.remove?.();
      if (section.parentNode) section.parentNode.removeChild(section);
    },
  });
}
