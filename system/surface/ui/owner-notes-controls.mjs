// Notas e tarefas locais do dono (sem conta), na janela Sistema ao lado
// do terminal. Mouse/OSK friendly: botões grandes, nenhum <form>, Enter
// nos campos de título salva. Quem persiste é o `port` injetado
// (createOwnerSystemPorts().notesTasks); sem port a UI diz indisponível
// em vez de fingir, e erro do port aparece nomeado, nunca como sucesso.

import { OWNER_SYSTEM_PANELS_SOURCE_MESSAGES } from "../../services/i18n/catalog/owner-system-panels.mjs";

function fallbackTranslate(id, params = {}) {
  const text = OWNER_SYSTEM_PANELS_SOURCE_MESSAGES[id] ?? id;
  return text.replace(/\{(\w+)\}/g, (_m, k) => String(params[k] ?? `{${k}}`));
}

function resolveTranslate(options) {
  if (typeof options.translate !== "function") return fallbackTranslate;
  return (id, params = {}) => {
    try {
      const translated = options.translate(id, params);
      return typeof translated === "string" && translated && translated !== id
        ? translated
        : fallbackTranslate(id, params);
    } catch {
      return fallbackTranslate(id, params);
    }
  };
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

export function mountOwnerNotesControls(rootOrOptions, maybeOptions) {
  const root = rootOrOptions && typeof rootOrOptions.append === "function"
    ? rootOrOptions
    : (rootOrOptions?.root ?? null);
  const options = root === rootOrOptions ? (maybeOptions ?? {}) : (rootOrOptions ?? {});
  const documentObject = options.documentObject ?? options.document
    ?? root?.ownerDocument ?? globalThis.document;
  if (!documentObject || typeof documentObject.createElement !== "function") {
    throw new TypeError("Owner notes controls require a document");
  }
  const translate = resolveTranslate(options);
  const port = options.port ?? null;
  if (port !== null && typeof port.list !== "function") {
    throw new TypeError("Owner notes port must implement list(query, kind)");
  }

  const section = make(documentObject, "section", "ordax-owner-notes");
  section.dataset.ownerNotes = "";
  section.setAttribute("aria-label", translate("notes.title"));
  section.append(
    make(documentObject, "h4", "ordax-owner-notes-title", translate("notes.title")),
    make(documentObject, "p", "ordax-owner-notes-copy", translate("notes.description")),
  );
  const status = make(documentObject, "p", "ordax-owner-notes-status");
  status.setAttribute("role", "status");
  status.setAttribute("aria-live", "polite");

  const field = (tag, className, datasetKey, placeholderId, labelId) => {
    const element = make(documentObject, tag, className);
    element.dataset[datasetKey] = "true";
    if (placeholderId) element.setAttribute("placeholder", translate(placeholderId));
    if (labelId) element.setAttribute("aria-label", translate(labelId));
    return element;
  };
  const button = (className, datasetKey, labelId) => {
    const element = make(documentObject, "button", className, translate(labelId));
    element.type = "button";
    element.dataset[datasetKey] = "true";
    return element;
  };

  const searchInput = field("input", "ordax-owner-notes-input", "notesSearch", "notes.searchPlaceholder", "notes.searchLabel");
  searchInput.type = "search";
  const searchButton = button("ordax-owner-notes-button", "notesSearchButton", "notes.search");
  const searchRow = make(documentObject, "div", "ordax-owner-notes-row");
  searchRow.append(searchInput, searchButton);

  const noteTitle = field("input", "ordax-owner-notes-input", "notesNoteTitle", "notes.noteTitlePlaceholder", "notes.noteTitleLabel");
  noteTitle.type = "text";
  const noteBody = field("textarea", "ordax-owner-notes-body", "notesNoteBody", "notes.noteBodyPlaceholder", "notes.noteBodyLabel");
  noteBody.rows = 3;
  const saveNoteButton = button("ordax-owner-notes-button", "notesSaveNote", "notes.saveNote");
  const newNoteButton = button("ordax-owner-notes-button", "notesNewNote", "notes.newNote");
  const noteRow = make(documentObject, "div", "ordax-owner-notes-row");
  noteRow.append(saveNoteButton, newNoteButton);

  const taskTitle = field("input", "ordax-owner-notes-input", "notesTaskTitle", "notes.taskTitlePlaceholder", "notes.taskTitleLabel");
  taskTitle.type = "text";
  const taskDue = field("input", "ordax-owner-notes-due", "notesTaskDue", null);
  taskDue.type = "date";
  taskDue.setAttribute("aria-label", translate("notes.due"));
  const addTaskButton = button("ordax-owner-notes-button", "notesAddTask", "notes.addTask");
  const newTaskButton = button("ordax-owner-notes-button", "notesNewTask", "notes.newTask");
  const taskRow = make(documentObject, "div", "ordax-owner-notes-row");
  taskRow.append(taskTitle, taskDue, addTaskButton, newTaskButton);

  const exportButton = button("ordax-owner-notes-button", "notesExport", "notes.export");
  const exportOutput = field("textarea", "ordax-owner-notes-export", "notesExportOutput", null, "notes.exportOutputLabel");
  exportOutput.readOnly = true;
  exportOutput.rows = 6;
  exportOutput.hidden = true;

  const tasksList = make(documentObject, "ul", "ordax-owner-notes-list");
  tasksList.dataset.notesTasksList = "true";
  tasksList.setAttribute("aria-label", translate("notes.tasksLabel"));
  const notesList = make(documentObject, "ul", "ordax-owner-notes-list");
  notesList.dataset.notesNotesList = "true";
  notesList.setAttribute("aria-label", translate("notes.notesLabel"));

  section.append(status, searchRow, noteTitle, noteBody, noteRow,
    taskRow, tasksList, notesList, exportButton, exportOutput);
  if (root) root.append(section);

  let editingNoteId = null;
  let editingTaskId = null;
  let destroyed = false;
  let refreshSequence = 0;
  const handlers = [];
  const rowHandlers = [];
  const listen = (element, name, handler) => {
    element.addEventListener(name, handler);
    handlers.push([element, name, handler]);
  };
  const listenRow = (element, name, handler) => {
    element.addEventListener(name, handler);
    rowHandlers.push([element, name, handler]);
  };
  const setStatus = (state, text) => {
    status.dataset.state = state;
    status.textContent = text;
  };
  const fail = (error) => setStatus("error", String(error?.message ?? error));

  function render(view) {
    // Row listeners belong to the previous render's elements; dropping
    // them here keeps handlers from accumulating on every refresh.
    for (const [element, name, handler] of rowHandlers) {
      element.removeEventListener(name, handler);
    }
    rowHandlers.length = 0;
    clear(tasksList);
    clear(notesList);
    const tasks = Array.isArray(view?.tasks) ? view.tasks : [];
    const notes = Array.isArray(view?.notes) ? view.notes : [];
    if (tasks.length === 0 && notes.length === 0) {
      const item = make(documentObject, "li", "ordax-owner-notes-empty", translate("notes.empty"));
      tasksList.append(item);
    }
    for (const task of tasks) {
      const item = make(documentObject, "li", "ordax-owner-notes-item");
      item.dataset.taskId = task.id;
      const checkbox = make(documentObject, "input", "ordax-owner-notes-check");
      checkbox.type = "checkbox";
      checkbox.checked = task.done === true;
      checkbox.dataset.notesTaskDone = task.id;
      checkbox.setAttribute("aria-label", task.title);
      const labelText = task.due ? `${task.title} (${translate("notes.dueDate", { date: task.due })})` : task.title;
      const label = make(documentObject, "span", "ordax-owner-notes-item-title",
        task.overdue === true ? `${labelText} (${translate("notes.overdue")})` : labelText);
      if (task.done) label.dataset.done = "true";
      if (task.overdue === true) item.dataset.overdue = "true";
      const remove = make(documentObject, "button", "ordax-owner-notes-button", translate("notes.delete"));
      remove.type = "button";
      remove.dataset.notesDeleteTask = task.id;
      remove.setAttribute("aria-label", translate("notes.deleteNamed", { title: task.title }));
      const edit = make(documentObject, "button", "ordax-owner-notes-button", translate("notes.edit"));
      edit.type = "button";
      edit.dataset.notesEditTask = task.id;
      edit.setAttribute("aria-label", translate("notes.editNamed", { title: task.title }));
      listenRow(checkbox, "change", () => { void act(() => port.updateTask(task.id, { done: checkbox.checked })); });
      listenRow(edit, "click", () => {
        editingTaskId = task.id;
        taskTitle.value = task.title ?? "";
        // O campo é date: prazo com hora entra pela data; salvar grava a
        // data escolhida (limpar o campo limpa o prazo).
        taskDue.value = typeof task.due === "string" ? task.due.slice(0, 10) : "";
        addTaskButton.textContent = translate("notes.saveTask");
      });
      listenRow(remove, "click", () => {
        if (editingTaskId === task.id) resetTaskForm();
        void act(() => port.deleteTask(task.id));
      });
      item.append(checkbox, label, edit, remove);
      tasksList.append(item);
    }
    for (const note of notes) {
      const item = make(documentObject, "li", "ordax-owner-notes-item");
      item.dataset.noteId = note.id;
      const label = make(documentObject, "span", "ordax-owner-notes-item-title", note.title);
      const edit = make(documentObject, "button", "ordax-owner-notes-button", translate("notes.edit"));
      edit.type = "button";
      edit.dataset.notesEditNote = note.id;
      edit.setAttribute("aria-label", translate("notes.editNamed", { title: note.title }));
      const remove = make(documentObject, "button", "ordax-owner-notes-button", translate("notes.delete"));
      remove.type = "button";
      remove.dataset.notesDeleteNote = note.id;
      remove.setAttribute("aria-label", translate("notes.deleteNamed", { title: note.title }));
      listenRow(edit, "click", () => {
        editingNoteId = note.id;
        noteTitle.value = note.title ?? "";
        noteBody.value = note.body ?? "";
      });
      listenRow(remove, "click", () => {
        if (editingNoteId === note.id) editingNoteId = null;
        void act(() => port.deleteNote(note.id));
      });
      item.append(label, edit, remove);
      notesList.append(item);
    }
  }

  async function refresh() {
    if (!port || destroyed) return;
    // Só a listagem mais recente pode renderizar: uma resposta atrasada
    // de uma busca anterior (ou o erro dela) nunca sobrescreve a busca
    // que está no campo agora.
    const sequence = ++refreshSequence;
    try {
      const view = await port.list(searchInput.value ?? "", "all");
      if (destroyed || sequence !== refreshSequence) return;
      render(view);
    } catch (error) {
      if (destroyed || sequence !== refreshSequence) return;
      fail(error);
    }
  }

  async function act(operation) {
    if (!port || destroyed) return;
    try {
      await operation();
      setStatus("ready", translate("notes.saved"));
      await refresh();
    } catch (error) {
      fail(error);
    }
  }

  const saveNote = () => {
    const title = (noteTitle.value ?? "").trim();
    if (!title) { setStatus("error", translate("notes.noteTitleRequired")); return; }
    const body = noteBody.value ?? "";
    void act(async () => {
      if (editingNoteId) await port.updateNote(editingNoteId, { title, body });
      else await port.createNote(title, body);
      editingNoteId = null;
      if (noteTitle.value.trim() === title) noteTitle.value = "";
      if (noteBody.value === body) noteBody.value = "";
    });
  };
  const resetTaskForm = () => {
    editingTaskId = null;
    taskTitle.value = "";
    taskDue.value = "";
    addTaskButton.textContent = translate("notes.addTask");
  };
  const addTask = () => {
    const title = (taskTitle.value ?? "").trim();
    if (!title) { setStatus("error", translate("notes.taskTitleRequired")); return; }
    void act(async () => {
      if (editingTaskId) {
        await port.updateTask(editingTaskId, { title, due: taskDue.value || null });
        resetTaskForm();
        return;
      }
      const due = taskDue.value || null;
      await port.createTask(title, due, "");
      if (taskTitle.value.trim() === title) taskTitle.value = "";
      if ((taskDue.value || null) === due) taskDue.value = "";
    });
  };
  const onEnter = (handler) => (event) => {
    if (event.key === "Enter") { event.preventDefault?.(); handler(); }
  };

  listen(searchButton, "click", () => { void refresh(); });
  listen(searchInput, "keydown", onEnter(() => { void refresh(); }));
  listen(saveNoteButton, "click", saveNote);
  listen(noteTitle, "keydown", onEnter(saveNote));
  listen(newNoteButton, "click", () => {
    editingNoteId = null;
    noteTitle.value = "";
    noteBody.value = "";
  });
  listen(addTaskButton, "click", addTask);
  listen(newTaskButton, "click", resetTaskForm);
  listen(taskTitle, "keydown", onEnter(addTask));
  listen(exportButton, "click", () => {
    if (!port) return;
    void (async () => {
      try {
        const result = await port.exportMarkdown();
        exportOutput.value = result?.markdown ?? "";
        exportOutput.hidden = false;
        setStatus("ready", result?.path
          ? translate("notes.exported", { path: result.path })
          : translate("notes.exportedPlain"));
      } catch (error) {
        fail(error);
      }
    })();
  });

  if (port === null) setStatus("unavailable", translate("notes.unavailable"));
  else void refresh();

  return Object.freeze({
    element: section,
    refresh,
    destroy() {
      destroyed = true;
      for (const [element, name, handler] of [...handlers, ...rowHandlers]) {
        element.removeEventListener(name, handler);
      }
      handlers.length = 0;
      rowHandlers.length = 0;
      exportOutput.value = "";
      if (section.parentNode) section.parentNode.removeChild(section);
    },
  });
}
