import { MEMORY_REVIEW_VIEW_SCHEMA } from "../../services/memory/review-view-model.mjs";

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

  const render = (snapshot = viewModel.getSnapshot()) => {
    if (destroyed) return;
    if (
      pendingRemovalId !== null
      && !snapshot.items.some((item) => item.id === pendingRemovalId)
    ) {
      pendingRemovalId = null;
    }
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
    createInput.placeholder = copy.addPlaceholder;
    createInput.setAttribute("aria-label", copy.addPlaceholder);
    createInput.dataset.memoryReviewNew = "";
    createInput.disabled = mutationPending;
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
    if (snapshot.persistenceState === "error") status.textContent = copy.saveError;
    container.append(status);

    const exportStatus = node(documentObject, "p", "ordax-memory-review-export-status");
    exportStatus.setAttribute("role", "status");
    exportStatus.setAttribute("aria-live", "polite");
    if (exportState === "exported") exportStatus.textContent = copy.exported;
    if (exportState === "error") exportStatus.textContent = copy.exportError;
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
      textarea.value = item.content;
      textarea.dataset.memoryReviewContent = item.id;
      textarea.disabled = mutationPending;
      label.append(textarea);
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
  };

  const onInput = (event) => {
    const target = event.target;
    if (!target || target.dataset?.memoryReviewSearch === undefined) return;
    pendingRemovalId = null;
    clearAllConfirmation = false;
    viewModel.setQuery(target.value);
  };

  const runMutation = async (operation) => {
    if (mutationPending) return;
    exportState = "idle";
    mutationPending = true;
    render();
    try {
      await operation();
    } catch {
      // The view model intentionally exposes only a generic persistence state.
      // Do not leak adapter/host error details through an unhandled rejection.
    } finally {
      mutationPending = false;
      render();
    }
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
      if (!textarea || textarea.value.trim().length === 0) return;
      void runMutation(() => viewModel.create(textarea.value));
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
      void runMutation(() => viewModel.update(id, { content: textarea.value }));
      return;
    }
    if (target.dataset.memoryReviewRemove) {
      clearAllConfirmation = false;
      pendingRemovalId = target.dataset.memoryReviewRemove;
      render();
      findItemActionButton(
        container,
        "memoryReviewRemoveConfirm",
        pendingRemovalId,
      )?.focus({ preventScroll: true });
      return;
    }
    if (target.dataset.memoryReviewClear !== undefined) {
      pendingRemovalId = null;
      clearAllConfirmation = true;
      render();
      container.querySelector("button[data-memory-review-clear-confirm]")?.focus({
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
      void runMutation(() => viewModel.clearAll());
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
      void runMutation(() => viewModel.remove(id));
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
