import { MEMORY_REVIEW_VIEW_SCHEMA } from "../../services/memory/review-view-model.mjs";
import { createUnsavedExitGuard } from "../../services/surface/unsaved-exit-guard.mjs";
import { attachTextareaGrow } from "./textarea-grow.mjs";

export const MEMORY_REVIEW_CONTROLS_SCHEMA = "ordax.memory-review-controls/1";

function requireElement(value, label) {
  if (!value || typeof value !== "object" || typeof value.querySelector !== "function") {
    throw new TypeError(`${label} must be an Element-like Surface node`);
  }
  return value;
}

function requireViewModel(value) {
  if (!value || typeof value !== "object" || value.getSnapshot?.().schema !== MEMORY_REVIEW_VIEW_SCHEMA) {
    throw new TypeError("Compatible memory review view model is required");
  }
  for (const method of [
    "getSnapshot",
    "subscribe",
    "setQuery",
    "selectOwner",
    "create",
    "nextPage",
    "previousPage",
    "exportSnapshot",
    "update",
    "remove",
    "clearAll",
  ]) {
    if (typeof value[method] !== "function") {
      throw new TypeError(`Memory review view model must implement ${method}()`);
    }
  }
  return value;
}

function requireCopy(copy) {
  const required = [
    "title",
    "description",
    "searchPlaceholder",
    "ownerGroup",
    "deviceOwner",
    "accountOwner",
    "empty",
    "addPlaceholder",
    "add",
    "save",
    "remove",
    "removePrompt",
    "removeConfirm",
    "removeCancel",
    "previous",
    "next",
    "saving",
    "saved",
    "saveError",
    "contentLabel",
    "export",
    "exported",
    "exportError",
    "clearAll",
    "clearAllPrompt",
    "clearAllConfirm",
    "clearAllCancel",
  ];
  if (!copy || typeof copy !== "object") {
    throw new TypeError("Memory review copy is required");
  }
  for (const key of required) {
    if (typeof copy[key] !== "string" || copy[key].length === 0) {
      throw new TypeError(`Memory review copy.${key} must be text`);
    }
  }
  return Object.freeze({ ...copy });
}

function node(documentObject, tag, className, text) {
  const element = documentObject.createElement(tag);
  if (className) element.className = className;
  if (text !== undefined) element.textContent = text;
  return element;
}

function ownerLabel(owner, copy) {
  return owner.ownerKind === "device" ? copy.deviceOwner : copy.accountOwner;
}

function findItemTextarea(container, id) {
  return Array.from(container.querySelectorAll("textarea[data-memory-review-content]"))
    .find((entry) => entry.dataset.memoryReviewContent === id) ?? null;
}

function findItemActionButton(container, datasetKey, id) {
  return Array.from(container.querySelectorAll("button"))
    .find((entry) => entry.dataset?.[datasetKey] === id) ?? null;
}

// Every render rebuilds the controls. Capture the focused control's
// identity before the rebuild so paging, searching or an external refresh
// never drops keyboard focus to <body>.
const FOCUS_IDENTITY_KEYS = [
  "memoryReviewSearch",
  "memoryReviewOwner",
  "memoryReviewExport",
  "memoryReviewClear",
  "memoryReviewClearConfirm",
  "memoryReviewClearCancel",
  "memoryReviewNew",
  "memoryReviewCreate",
  "memoryReviewContent",
  "memoryReviewSave",
  "memoryReviewRemove",
  "memoryReviewRemoveConfirm",
  "memoryReviewRemoveCancel",
  "memoryReviewPage",
];

function captureFocusIdentity(container, documentObject) {
  const active = documentObject.activeElement;
  if (!active || !container.contains(active)) return null;
  const key = FOCUS_IDENTITY_KEYS.find((candidate) => active.dataset?.[candidate] !== undefined);
  if (!key) return null;
  let selection = null;
  if (Number.isInteger(active.selectionStart) && Number.isInteger(active.selectionEnd)) {
    selection = { start: active.selectionStart, end: active.selectionEnd };
  }
  return Object.freeze({
    key,
    value: active.dataset[key],
    ownerKind: active.dataset.ownerKind ?? null,
    ownerId: active.dataset.ownerId ?? null,
    selection,
  });
}

function findFocusIdentity(container, identity) {
  if (!identity) return null;
  return Array.from(container.querySelectorAll("button, input, textarea"))
    .find((entry) => entry.dataset?.[identity.key] === identity.value
      && (entry.dataset.ownerKind ?? null) === identity.ownerKind
      && (entry.dataset.ownerId ?? null) === identity.ownerId) ?? null;
}

export function mountMemoryReviewControls(containerValue, viewModelValue, copyValue) {
  const container = requireElement(containerValue, "Memory review container");
  const viewModel = requireViewModel(viewModelValue);
  const copy = requireCopy(copyValue);
  const documentObject = container.ownerDocument;
  let destroyed = false;
  let mutationPending = false;
  let pendingRemovalId = null;
  let clearAllConfirmation = false;
  let exportState = "idle";
  let pendingFocusIdentity = null;
  // Unsaved text belongs to this owner, keyed by memory owner, so a
  // re-render (export, search, pagination, removal prompt, snapshot
  // refresh) or an owner round trip never silently discards it. A draft
  // is dropped only when its own mutation succeeds.
  const createDrafts = new Map();
  const editDrafts = new Map();
  const editKey = (ownerKey, id) => `${ownerKey}\u0000${id}`;
  const hasUnsavedDraft = () =>
    [...createDrafts.values()].some((value) => value.trim().length > 0)
    || [...editDrafts.values()].some((draft) => draft.value !== draft.original);
  const unsavedExitGuard = createUnsavedExitGuard(
    documentObject.defaultView,
    hasUnsavedDraft,
  );

  const render = (snapshot = viewModel.getSnapshot()) => {
    if (destroyed) return;
    if (
      pendingRemovalId !== null
      && !snapshot.items.some((item) => item.id === pendingRemovalId)
    ) {
      pendingRemovalId = null;
    }
    const focusIdentity = captureFocusIdentity(container, documentObject)
      ?? (documentObject.activeElement === documentObject.body
        ? pendingFocusIdentity
        : null);
    container.replaceChildren();
    container.dataset.memoryReview = "";

    const header = node(documentObject, "header", "ordax-memory-review-header");
    header.append(
      node(documentObject, "h4", "ordax-memory-review-title", copy.title),
      node(documentObject, "p", "ordax-memory-review-description", copy.description),
    );
    container.append(header);

    const toolbar = node(documentObject, "div", "ordax-memory-review-toolbar");
    const search = documentObject.createElement("input");
    search.type = "search";
    search.maxLength = 1024;
    search.value = snapshot.query;
    search.placeholder = copy.searchPlaceholder;
    // Placeholder is not an accessible name once text is typed.
    search.setAttribute("aria-label", copy.searchPlaceholder);
    search.dataset.memoryReviewSearch = "";
    search.disabled = mutationPending;
    toolbar.append(search);

    if (snapshot.owners.length > 1) {
      const owners = node(documentObject, "div", "ordax-memory-review-owners");
      owners.setAttribute("role", "group");
      owners.setAttribute("aria-label", copy.ownerGroup);
      for (const owner of snapshot.owners) {
        const selected = owner.key === snapshot.selectedOwner.key;
        const button = node(
          documentObject,
          "button",
          "ordax-memory-review-owner",
          ownerLabel(owner, copy),
        );
        button.type = "button";
        button.dataset.memoryReviewOwner = owner.key;
        button.dataset.ownerKind = owner.ownerKind;
        if (owner.ownerId !== null) button.dataset.ownerId = owner.ownerId;
        button.setAttribute("aria-pressed", String(selected));
        button.disabled = mutationPending;
        owners.append(button);
      }
      toolbar.append(owners);
    }
    const exportButton = node(
      documentObject,
      "button",
      "ordax-memory-review-export",
      copy.export,
    );
    exportButton.type = "button";
    exportButton.dataset.memoryReviewExport = "";
    exportButton.disabled = mutationPending;
    toolbar.append(exportButton);

    if (clearAllConfirmation) {
      const clearPrompt = node(
        documentObject,
        "span",
        "ordax-memory-review-clear-prompt",
        copy.clearAllPrompt,
      );
      const clearConfirm = node(
        documentObject,
        "button",
        "ordax-memory-review-clear-confirm",
        copy.clearAllConfirm,
      );
      clearConfirm.type = "button";
      clearConfirm.dataset.memoryReviewClearConfirm = "";
      clearConfirm.disabled = mutationPending;
      const clearCancel = node(
        documentObject,
        "button",
        "ordax-memory-review-clear-cancel",
        copy.clearAllCancel,
      );
      clearCancel.type = "button";
      clearCancel.dataset.memoryReviewClearCancel = "";
      clearCancel.disabled = mutationPending;
      toolbar.append(clearPrompt, clearConfirm, clearCancel);
    } else {
      const clearButton = node(
        documentObject,
        "button",
        "ordax-memory-review-clear",
        copy.clearAll,
      );
      clearButton.type = "button";
      clearButton.dataset.memoryReviewClear = "";
      clearButton.disabled = mutationPending;
      toolbar.append(clearButton);
    }
    container.append(toolbar);

    const createBox = node(documentObject, "div", "ordax-memory-review-create");
    const createInput = documentObject.createElement("textarea");
    createInput.maxLength = 32768;
    createInput.setAttribute("spellcheck", "true");
    createInput.value = createDrafts.get(snapshot.selectedOwner.key) ?? "";
    createInput.placeholder = copy.addPlaceholder;
    createInput.setAttribute("aria-label", copy.addPlaceholder);
    createInput.dataset.memoryReviewNew = "";
    createInput.disabled = mutationPending;
    attachTextareaGrow(createInput);
    const createButton = node(
      documentObject,
      "button",
      "ordax-memory-review-create-button",
      copy.add,
    );
    createButton.type = "button";
    createButton.dataset.memoryReviewCreate = "";
    createButton.disabled = mutationPending;
    createBox.append(createInput, createButton);
    container.append(createBox);

    const status = node(documentObject, "p", "ordax-memory-review-status");
    status.setAttribute("role", "status");
    status.setAttribute("aria-live", "polite");
    if (snapshot.persistenceState === "pending") status.textContent = copy.saving;
    if (snapshot.persistenceState === "saved") status.textContent = copy.saved;
    if (snapshot.persistenceState === "error") {
      status.textContent = copy.saveError;
      status.setAttribute("role", "alert");
      status.setAttribute("aria-live", "assertive");
    }
    container.append(status);

    const exportStatus = node(documentObject, "p", "ordax-memory-review-export-status");
    exportStatus.setAttribute("role", "status");
    exportStatus.setAttribute("aria-live", "polite");
    if (exportState === "exported") exportStatus.textContent = copy.exported;
    if (exportState === "error") {
      exportStatus.textContent = copy.exportError;
      exportStatus.setAttribute("role", "alert");
      exportStatus.setAttribute("aria-live", "assertive");
    }
    container.append(exportStatus);

    const list = node(documentObject, "div", "ordax-memory-review-list");
    if (snapshot.items.length === 0) {
      list.append(node(documentObject, "p", "ordax-memory-review-empty", copy.empty));
    }
    for (const item of snapshot.items) {
      const article = node(documentObject, "article", "ordax-memory-review-item");
      article.dataset.memoryReviewItem = item.id;
      article.dataset.sensitivity = item.sensitivity;
      const meta = node(
        documentObject,
        "small",
        "ordax-memory-review-meta",
        `${item.kind} · ${item.scope} · ${item.sensitivity} · ${item.provenance}`,
      );
      const label = node(
        documentObject,
        "label",
        "ordax-memory-review-content-label",
        copy.contentLabel,
      );
      const textarea = documentObject.createElement("textarea");
      textarea.maxLength = 32768;
      textarea.setAttribute("spellcheck", "true");
      const editDraft = editDrafts.get(editKey(snapshot.selectedOwner.key, item.id));
      if (editDraft && editDraft.value === item.content) {
        editDrafts.delete(editKey(snapshot.selectedOwner.key, item.id));
      }
      textarea.value = editDraft && editDraft.value !== item.content
        ? editDraft.value
        : item.content;
      textarea.dataset.memoryReviewContent = item.id;
      textarea.disabled = mutationPending;
      label.append(textarea);
      attachTextareaGrow(textarea);
      const actions = node(documentObject, "div", "ordax-memory-review-actions");
      const save = node(documentObject, "button", "ordax-memory-review-save", copy.save);
      save.type = "button";
      save.dataset.memoryReviewSave = item.id;
      save.disabled = mutationPending;
      actions.append(save);

      if (pendingRemovalId === item.id) {
        const prompt = node(
          documentObject,
          "span",
          "ordax-memory-review-remove-prompt",
          copy.removePrompt,
        );
        const confirm = node(
          documentObject,
          "button",
          "ordax-memory-review-remove-confirm",
          copy.removeConfirm,
        );
        confirm.type = "button";
        confirm.dataset.memoryReviewRemoveConfirm = item.id;
        confirm.disabled = mutationPending;
        const cancel = node(
          documentObject,
          "button",
          "ordax-memory-review-remove-cancel",
          copy.removeCancel,
        );
        cancel.type = "button";
        cancel.dataset.memoryReviewRemoveCancel = item.id;
        cancel.disabled = mutationPending;
        actions.append(prompt, confirm, cancel);
      } else {
        const remove = node(documentObject, "button", "ordax-memory-review-remove", copy.remove);
        remove.type = "button";
        remove.dataset.memoryReviewRemove = item.id;
        remove.disabled = mutationPending;
        actions.append(remove);
      }
      article.append(meta, label, actions);
      list.append(article);
    }
    container.append(list);

    const pagination = node(documentObject, "div", "ordax-memory-review-pagination");
    const previous = node(documentObject, "button", "ordax-memory-review-page", copy.previous);
    previous.type = "button";
    previous.dataset.memoryReviewPage = "previous";
    previous.disabled = !snapshot.canPrevious || mutationPending;
    const next = node(documentObject, "button", "ordax-memory-review-page", copy.next);
    next.type = "button";
    next.dataset.memoryReviewPage = "next";
    next.disabled = !snapshot.canNext || mutationPending;
    pagination.append(previous, next);
    container.append(pagination);

    if (focusIdentity) {
      let target = findFocusIdentity(container, focusIdentity);
      if (target?.disabled && focusIdentity.key === "memoryReviewPage") {
        // Reaching the first/last page disables the button just used; land
        // on the opposite page control instead of losing focus entirely.
        target = focusIdentity.value === "next" ? previous : next;
      }
      if (target && !target.disabled) {
        pendingFocusIdentity = null;
        target.focus({ preventScroll: true });
        if (focusIdentity.selection && typeof target.setSelectionRange === "function") {
          const length = target.value?.length ?? 0;
          const start = Math.min(focusIdentity.selection.start, length);
          const end = Math.min(focusIdentity.selection.end, length);
          try { target.setSelectionRange(start, end); } catch { /* search inputs may reject ranges */ }
        }
      } else if (mutationPending) {
        // Controls are disabled mid-mutation; restore once they re-enable.
        pendingFocusIdentity = focusIdentity;
      } else {
        pendingFocusIdentity = null;
      }
    }
  };

  const onInput = (event) => {
    const target = event.target;
    if (!target) return;
    if (target.dataset?.memoryReviewNew !== undefined
      || target.dataset?.memoryReviewContent !== undefined) {
      target.removeAttribute?.("aria-invalid");
    }
    const ownerKey = viewModel.getSnapshot().selectedOwner.key;
    if (target.dataset?.memoryReviewNew !== undefined) {
      createDrafts.set(ownerKey, target.value);
      return;
    }
    if (target.dataset?.memoryReviewContent !== undefined) {
      const id = target.dataset.memoryReviewContent;
      const item = viewModel.getSnapshot().items.find((entry) => entry.id === id);
      editDrafts.set(editKey(ownerKey, id), {
        value: target.value,
        original: item?.content ?? editDrafts.get(editKey(ownerKey, id))?.original ?? "",
      });
      return;
    }
    if (target.dataset?.memoryReviewSearch === undefined) return;
    pendingRemovalId = null;
    clearAllConfirmation = false;
    viewModel.setQuery(target.value);
  };

  const runMutation = async (operation, onSuccess) => {
    if (mutationPending) return;
    exportState = "idle";
    mutationPending = true;
    render();
    try {
      await operation();
      onSuccess?.();
    } catch {
      // The view model intentionally exposes only a generic persistence state.
      // Do not leak adapter/host error details through an unhandled rejection.
    } finally {
      mutationPending = false;
      render();
    }
  };

  // A completed removal re-renders without the focused confirm button.
  // Land focus on the same item when it survived a failed removal, else on
  // the next removable item, else on the search field — never on <body>.
  const focusAfterRemoval = (id = null) => {
    if (destroyed) return;
    const target = (id === null
      ? container.querySelector("button[data-memory-review-clear]")
      : findItemActionButton(container, "memoryReviewRemove", id))
      ?? container.querySelector("button[data-memory-review-remove]")
      ?? container.querySelector("input[data-memory-review-search]");
    target?.focus({ preventScroll: true });
  };

  const downloadExport = () => {
    const payload = viewModel.exportSnapshot();
    const runtime = documentObject.defaultView ?? globalThis;
    const BlobCtor = runtime.Blob ?? globalThis.Blob;
    const urlApi = runtime.URL ?? globalThis.URL;
    if (
      typeof BlobCtor !== "function"
      || typeof urlApi?.createObjectURL !== "function"
      || typeof urlApi?.revokeObjectURL !== "function"
    ) {
      throw new Error("Local Memory export is unavailable");
    }
    const blob = new BlobCtor(
      [`${JSON.stringify(payload, null, 2)}\n`],
      { type: "application/json;charset=utf-8" },
    );
    const href = urlApi.createObjectURL(blob);
    try {
      const link = documentObject.createElement("a");
      link.href = href;
      link.download = "ordax-memory-export.json";
      link.hidden = true;
      container.append(link);
      link.click();
      link.remove();
    } finally {
      urlApi.revokeObjectURL(href);
    }
    return payload;
  };

  const onClick = (event) => {
    const source = event.target;
    const target = source?.closest?.("button") ?? null;
    if (!target || !container.contains(target)) return;
    if (target.dataset.memoryReviewOwner) {
      pendingRemovalId = null;
      clearAllConfirmation = false;
      exportState = "idle";
      viewModel.selectOwner({
        ownerKind: target.dataset.ownerKind,
        ownerId: target.dataset.ownerKind === "device" ? null : target.dataset.ownerId,
      });
      return;
    }
    if (target.dataset.memoryReviewExport !== undefined) {
      pendingRemovalId = null;
      clearAllConfirmation = false;
      try {
        downloadExport();
        exportState = "exported";
      } catch {
        exportState = "error";
      }
      render();
      return;
    }
    if (target.dataset.memoryReviewCreate !== undefined) {
      pendingRemovalId = null;
      clearAllConfirmation = false;
      const textarea = container.querySelector("textarea[data-memory-review-new]");
      if (!textarea) return;
      if (textarea.value.trim().length === 0) {
        textarea.setAttribute("aria-invalid", "true");
        textarea.focus({ preventScroll: true });
        return;
      }
      const ownerKey = viewModel.getSnapshot().selectedOwner.key;
      void runMutation(
        () => viewModel.create(textarea.value),
        () => createDrafts.delete(ownerKey),
      );
      return;
    }
    if (target.dataset.memoryReviewPage === "previous") {
      pendingRemovalId = null;
      clearAllConfirmation = false;
      viewModel.previousPage();
      return;
    }
    if (target.dataset.memoryReviewPage === "next") {
      pendingRemovalId = null;
      clearAllConfirmation = false;
      viewModel.nextPage();
      return;
    }
    if (target.dataset.memoryReviewSave) {
      pendingRemovalId = null;
      clearAllConfirmation = false;
      const id = target.dataset.memoryReviewSave;
      const textarea = findItemTextarea(container, id);
      if (!textarea) return;
      if (textarea.value.trim().length === 0) {
        // Empty content is a validation state, not a persistence failure;
        // name it on the field instead of reporting a failed save.
        textarea.setAttribute("aria-invalid", "true");
        textarea.focus({ preventScroll: true });
        return;
      }
      const ownerKey = viewModel.getSnapshot().selectedOwner.key;
      void runMutation(
        () => viewModel.update(id, { content: textarea.value }),
        () => editDrafts.delete(editKey(ownerKey, id)),
      );
      return;
    }
    if (target.dataset.memoryReviewRemove) {
      clearAllConfirmation = false;
      pendingRemovalId = target.dataset.memoryReviewRemove;
      render();
      findItemActionButton(
        container,
        "memoryReviewRemoveCancel",
        pendingRemovalId,
      )?.focus({ preventScroll: true });
      return;
    }
    if (target.dataset.memoryReviewClear !== undefined) {
      pendingRemovalId = null;
      clearAllConfirmation = true;
      render();
      container.querySelector("button[data-memory-review-clear-cancel]")?.focus({
        preventScroll: true,
      });
      return;
    }
    if (target.dataset.memoryReviewClearCancel !== undefined) {
      clearAllConfirmation = false;
      render();
      container.querySelector("button[data-memory-review-clear]")?.focus({
        preventScroll: true,
      });
      return;
    }
    if (target.dataset.memoryReviewClearConfirm !== undefined) {
      if (!clearAllConfirmation) return;
      clearAllConfirmation = false;
      pendingRemovalId = null;
      const ownerKey = viewModel.getSnapshot().selectedOwner.key;
      void runMutation(() => viewModel.clearAll(), () => {
        createDrafts.delete(ownerKey);
        for (const key of [...editDrafts.keys()]) {
          if (key.startsWith(`${ownerKey}\u0000`)) editDrafts.delete(key);
        }
      }).then(() => focusAfterRemoval());
      return;
    }
    if (target.dataset.memoryReviewRemoveCancel) {
      const id = target.dataset.memoryReviewRemoveCancel;
      if (pendingRemovalId === id) {
        pendingRemovalId = null;
        render();
        findItemActionButton(
          container,
          "memoryReviewRemove",
          id,
        )?.focus({ preventScroll: true });
      }
      return;
    }
    if (target.dataset.memoryReviewRemoveConfirm) {
      const id = target.dataset.memoryReviewRemoveConfirm;
      if (pendingRemovalId !== id) return;
      pendingRemovalId = null;
      const ownerKey = viewModel.getSnapshot().selectedOwner.key;
      void runMutation(
        () => viewModel.remove(id),
        () => editDrafts.delete(editKey(ownerKey, id)),
      ).then(() => focusAfterRemoval(id));
    }
  };

  container.addEventListener("input", onInput);
  container.addEventListener("click", onClick);
  const unsubscribe = viewModel.subscribe(render);
  render();

  return Object.freeze({
    schema: MEMORY_REVIEW_CONTROLS_SCHEMA,
    refresh() {
      render();
    },
    dispose() {
      if (destroyed) return;
      destroyed = true;
      pendingFocusIdentity = null;
      unsavedExitGuard.dispose();
      createDrafts.clear();
      editDrafts.clear();
      pendingRemovalId = null;
      clearAllConfirmation = false;
      unsubscribe();
      container.removeEventListener("input", onInput);
      container.removeEventListener("click", onClick);
      container.replaceChildren();
      delete container.dataset.memoryReview;
    },
  });
}
