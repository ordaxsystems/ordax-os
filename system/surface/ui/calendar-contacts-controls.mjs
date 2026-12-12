// Calendário/contatos locais do dono (sem conta/sync): lista próximos
// eventos e contatos, cria/exclui pelos botões grandes (OSK friendly) e
// importa/exporta ICS/vCard por área de texto. Quem persiste é o host via
// `port` injetado (createOwnerSystemPorts().calendarContacts); sem port a
// UI diz indisponível em vez de fingir. Erro do host aparece nomeado.

import { createVisibilityPoll } from "../../services/surface/visibility-poll.mjs";

function make(documentObject, tag, className, text) {
  const element = documentObject.createElement(tag);
  if (className) element.className = className;
  if (text !== undefined) element.textContent = text;
  return element;
}

export function mountCalendarContactsControls(rootOrOptions, maybeOptions) {
  const root = rootOrOptions && typeof rootOrOptions.append === "function"
    ? rootOrOptions : (rootOrOptions?.root ?? null);
  const options = (root === rootOrOptions ? maybeOptions : rootOrOptions) ?? {};
  const documentObject = options.documentObject ?? options.document
    ?? root?.ownerDocument ?? globalThis.document;
  if (!documentObject?.createElement) {
    throw new TypeError("Calendar/contacts controls require a document");
  }
  // Listener cleanup owner: every listener this mount registers carries
  // this signal; dispose() aborts it so remounts never stack handlers.
  const listenerController = new AbortController();
  const listen = (element, type, handler) =>
    element.addEventListener(type, handler, { signal: listenerController.signal });
  const port = options.port ?? null;
  const section = make(documentObject, "section", "calendar-contacts");
  section.setAttribute("aria-label", "Calendário e contatos locais");
  section.append(make(documentObject, "h3", null, "Calendário e contatos"));
  section.append(make(documentObject, "p", "calendar-contacts-hint",
    "Locais neste aparelho, sem conta. Importe/exporte .ics e .vcf quando quiser."));
  const status = make(documentObject, "p", "calendar-contacts-status", "");
  status.setAttribute("role", "status");
  const eventsList = make(documentObject, "ul", "calendar-contacts-events");
  const contactsList = make(documentObject, "ul", "calendar-contacts-contacts");
  section.append(status, eventsList, contactsList);

  if (!port) {
    status.textContent = "Calendário/contatos indisponíveis neste host.";
    root?.append(section);
    return Object.freeze({ element: section, refresh: async () => {}, dispose() { listenerController.abort(); } });
  }

  const field = (label, type = "text") => {
    const wrap = make(documentObject, "label", "calendar-contacts-field");
    wrap.append(make(documentObject, "span", null, label));
    const input = make(documentObject, "input");
    input.setAttribute("type", type);
    wrap.append(input);
    return { wrap, input };
  };
  const eventTitle = field("Evento");
  const eventWhen = field("Quando", "datetime-local");
  const addEvent = make(documentObject, "button", null, "Adicionar evento");
  const contactName = field("Contato");
  const contactPhone = field("Telefone/e-mail");
  const addContact = make(documentObject, "button", null, "Adicionar contato");
  const transfer = make(documentObject, "textarea", "calendar-contacts-transfer");
  transfer.setAttribute("aria-label", "Texto ICS ou vCard para importar/exportar");
  const importIcs = make(documentObject, "button", null, "Importar .ics");
  const exportIcs = make(documentObject, "button", null, "Exportar .ics");
  const importVcard = make(documentObject, "button", null, "Importar .vcf");
  const exportVcard = make(documentObject, "button", null, "Exportar .vcf");
  const actions = make(documentObject, "div", "calendar-contacts-actions");
  actions.append(addEvent, addContact, importIcs, exportIcs, importVcard, exportVcard);
  section.append(eventTitle.wrap, eventWhen.wrap, contactName.wrap,
    contactPhone.wrap, transfer, actions);

  const showError = (error) => {
    status.textContent = `Erro: ${error?.message ?? "indisponível"}`;
  };
  const row = (text, onDelete) => {
    const item = make(documentObject, "li");
    item.append(make(documentObject, "span", null, text));
    const remove = make(documentObject, "button", null, "Excluir");
    listen(remove, "click", async () => {
      try { await onDelete(); await refresh(); } catch (error) { showError(error); }
    });
    item.append(remove);
    return item;
  };

  async function refresh() {
    try {
      const data = await port.list();
      eventsList.textContent = "";
      for (const event of data.events ?? []) {
        const when = event.occurrenceStart ?? event.start;
        eventsList.append(row(`${when} — ${event.title}`,
          () => port.deleteEvent(event.id)));
      }
      if (!(data.events ?? []).length) {
        eventsList.append(make(documentObject, "li", null, "Nenhum evento próximo."));
      }
      contactsList.textContent = "";
      for (const contact of data.contacts ?? []) {
        const detail = [...(contact.phones ?? []), ...(contact.emails ?? [])].join(" · ");
        contactsList.append(row(detail ? `${contact.name} — ${detail}` : contact.name,
          () => port.deleteContact(contact.id)));
      }
      if (!(data.contacts ?? []).length) {
        contactsList.append(make(documentObject, "li", null, "Nenhum contato."));
      }
      status.textContent = data.recoveredFromCorrupt
        ? `Arquivo anterior preservado como ${data.recoveredFromCorrupt}.`
        : "";
    } catch (error) {
      showError(error);
    }
  }

  listen(addEvent, "click", async () => {
    try {
      await port.createEvent({ title: eventTitle.input.value,
        start: eventWhen.input.value, reminderMinutes: 15 });
      eventTitle.input.value = "";
      await refresh();
    } catch (error) { showError(error); }
  });
  listen(addContact, "click", async () => {
    try {
      const detail = contactPhone.input.value.trim();
      await port.createContact({ name: contactName.input.value,
        ...(detail.includes("@") ? { emails: [detail] } : { phones: detail ? [detail] : [] }) });
      contactName.input.value = "";
      contactPhone.input.value = "";
      await refresh();
    } catch (error) { showError(error); }
  });
  const transferAction = (run, done) => async () => {
    try { done(await run()); await refresh(); } catch (error) { showError(error); }
  };
  listen(importIcs, "click", transferAction(
    () => port.importIcs(transfer.value),
    (r) => { status.textContent = `ICS: ${r.imported} novos, ${r.updated} atualizados, ${r.skipped} ignorados.`; }));
  listen(importVcard, "click", transferAction(
    () => port.importVcard(transfer.value),
    (r) => { status.textContent = `vCard: ${r.imported} novos, ${r.updated} atualizados, ${r.skipped} ignorados.`; }));
  listen(exportIcs, "click", transferAction(
    () => port.exportIcs(), (r) => { transfer.value = r.text ?? ""; }));
  listen(exportVcard, "click", transferAction(
    () => port.exportVcard(), (r) => { transfer.value = r.text ?? ""; }));

  root?.append(section);
  void refresh();
  // Lembretes fail-soft: tenta ao abrir e a cada minuto, só com o
  // documento visível (oculto não lê o host; ao voltar, uma tentativa
  // imediata sem rajada dos ticks perdidos). Falha só fica pendente no
  // host, nunca trava a UI.
  const poll = createVisibilityPoll({
    documentObject,
    intervalMs: 60_000,
    task: () => {
      void Promise.resolve()
        .then(() => port.reminders?.())
        .catch(() => {});
    },
    ...(typeof options.setInterval === "function"
      ? { setIntervalFn: options.setInterval }
      : {}),
    ...(typeof options.clearInterval === "function"
      ? { clearIntervalFn: options.clearInterval }
      : {}),
  });
  return Object.freeze({
    element: section,
    refresh,
    dispose() { listenerController.abort(); poll.destroy(); },
  });
}
