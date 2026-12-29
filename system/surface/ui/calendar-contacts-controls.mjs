// Calendário/contatos locais do dono (sem conta/sync): lista próximos
// eventos e contatos, cria/exclui pelos botões grandes (OSK friendly) e
// importa/exporta ICS/vCard por área de texto. Quem persiste é o host via
// `port` injetado (createOwnerSystemPorts().calendarContacts); sem port a
// UI diz indisponível em vez de fingir. Erro do host aparece nomeado.

import { createVisibilityPoll } from "../../services/surface/visibility-poll.mjs";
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
  const translate = (id, params) => {
    const translated = typeof options.translate === "function" ? options.translate(id, params) : null;
    return translated && translated !== id ? translated : fallbackTranslate(id, params);
  };
  const port = options.port ?? null;
  const section = make(documentObject, "section", "calendar-contacts");
  section.setAttribute("aria-label", translate("calendarContacts.ariaLabel"));
  section.append(make(documentObject, "h3", null, translate("calendarContacts.title")));
  section.append(make(documentObject, "p", "calendar-contacts-hint",
    translate("calendarContacts.hint")));
  const status = make(documentObject, "p", "calendar-contacts-status", "");
  status.setAttribute("role", "status");
  const remindersList = make(documentObject, "ul", "calendar-contacts-reminders");
  const eventsList = make(documentObject, "ul", "calendar-contacts-events");
  const contactsList = make(documentObject, "ul", "calendar-contacts-contacts");
  section.append(status, remindersList);

  if (!port) {
    status.textContent = translate("calendarContacts.unavailable");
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
  const eventTitle = field(translate("calendarContacts.event"));
  const eventWhen = field(translate("calendarContacts.when"), "datetime-local");
  const addEvent = make(documentObject, "button", null, translate("calendarContacts.addEvent"));
  const contactName = field(translate("calendarContacts.contact"));
  const contactPhone = field(translate("calendarContacts.contactDetail"));
  const addContact = make(documentObject, "button", null, translate("calendarContacts.addContact"));
  const transfer = make(documentObject, "textarea", "calendar-contacts-transfer");
  transfer.setAttribute("aria-label", translate("calendarContacts.transferAria"));
  const importIcs = make(documentObject, "button", null, translate("calendarContacts.importIcs"));
  const exportIcs = make(documentObject, "button", null, translate("calendarContacts.exportIcs"));
  const importVcard = make(documentObject, "button", null, translate("calendarContacts.importVcard"));
  const exportVcard = make(documentObject, "button", null, translate("calendarContacts.exportVcard"));
  const actions = make(documentObject, "div", "calendar-contacts-actions");
  actions.append(importIcs, exportIcs, importVcard, exportVcard);
  // Events on one side, contacts on the other; files stay out of the way.
  const side = (...children) => {
    const column = make(documentObject, "div", "calendar-contacts-side");
    column.append(...children);
    return column;
  };
  const files = make(documentObject, "details", "calendar-contacts-files");
  files.append(make(documentObject, "summary", null, translate("calendarContacts.files")), transfer, actions);
  const columns = make(documentObject, "div", "calendar-contacts-columns");
  columns.append(
    side(eventTitle.wrap, eventWhen.wrap, addEvent, eventsList),
    side(contactName.wrap, contactPhone.wrap, addContact, contactsList),
  );
  section.append(columns, files);

  const showError = (error) => {
    status.textContent = translate("calendarContacts.error", {
      message: error?.message ?? translate("calendarContacts.errorUnavailable"),
    });
  };
  const row = (text, onDelete) => {
    const item = make(documentObject, "li");
    item.append(make(documentObject, "span", null, text));
    const remove = make(documentObject, "button", null, translate("calendarContacts.delete"));
    listen(remove, "click", async () => {
      try { await onDelete(); await refresh(); } catch (error) { showError(error); }
    });
    item.append(remove);
    return item;
  };

  // Lembretes devidos ganham cartão próprio com Adiar: sem isto o dono só
  // tinha a notificação do sistema (notify-send) e, entregue ou pendente,
  // a ocorrência nunca mais voltava. O cartão é chaveado por
  // evento+ocorrência: polls seguintes não empilham duplicata (pendente
  // sem notificador volta em todo poll) e, adiado, o cartão sai — quando o
  // snooze expirar o host devolve a ocorrência e o cartão reaparece.
  const shownReminders = new Map();
  const renderReminders = () => {
    remindersList.textContent = "";
    for (const item of shownReminders.values()) remindersList.append(item);
  };
  const showReminders = (result) => {
    let changed = false;
    const due = [...(result?.reminders ?? []), ...(result?.pending ?? [])];
    for (const reminder of due) {
      if (!reminder?.eventId || !reminder?.occurrenceStart) continue;
      const key = `${reminder.eventId}|${reminder.occurrenceStart}`;
      if (shownReminders.has(key)) continue;
      const item = make(documentObject, "li", "calendar-contacts-reminder");
      item.append(make(documentObject, "span", null,
        translate("calendarContacts.reminderRow",
          { when: reminder.occurrenceStart, title: reminder.title })));
      if (typeof port.snoozeReminder === "function") {
        const snooze = make(documentObject, "button", null,
          translate("calendarContacts.snooze"));
        listen(snooze, "click", async () => {
          try {
            const snoozed = await port.snoozeReminder(
              reminder.eventId, 10, reminder.occurrenceStart);
            shownReminders.delete(key);
            renderReminders();
            status.textContent = translate("calendarContacts.snoozed",
              { until: snoozed?.snoozedUntil ?? "" });
          } catch (error) { showError(error); }
        });
        item.append(snooze);
      }
      shownReminders.set(key, item);
      changed = true;
    }
    if (changed) renderReminders();
  };

  async function refresh() {
    try {
      const data = await port.list();
      eventsList.textContent = "";
      for (const event of data.events ?? []) {
        const start = event.occurrenceStart ?? event.start;
        // As people read a date; whatever is not one is shown as it came.
        const moment = new Date(start);
        const when = Number.isNaN(moment.getTime()) ? start
          : new Intl.DateTimeFormat(documentObject.documentElement?.lang || undefined, { dateStyle: "medium", timeStyle: "short", timeZone: options.getTimeZone?.() }).format(moment);
        eventsList.append(row(translate("calendarContacts.eventRow", { when, title: event.title }),
          () => port.deleteEvent(event.id)));
      }
      if (!(data.events ?? []).length) {
        eventsList.append(make(documentObject, "li", null, translate("calendarContacts.noEvents")));
      }
      contactsList.textContent = "";
      for (const contact of data.contacts ?? []) {
        const detail = [...(contact.phones ?? []), ...(contact.emails ?? [])].join(" · ");
        contactsList.append(row(detail
          ? translate("calendarContacts.contactRow", { name: contact.name, detail })
          : contact.name,
          () => port.deleteContact(contact.id)));
      }
      if (!(data.contacts ?? []).length) {
        contactsList.append(make(documentObject, "li", null, translate("calendarContacts.noContacts")));
      }
      status.textContent = data.recoveredFromCorrupt
        ? translate("calendarContacts.recovered", { file: data.recoveredFromCorrupt })
        : "";
    } catch (error) {
      showError(error);
    }
  }

  listen(addEvent, "click", async () => {
    try {
      const title = eventTitle.input.value;
      await port.createEvent({ title,
        start: eventWhen.input.value, reminderMinutes: 15 });
      if (eventTitle.input.value === title) eventTitle.input.value = "";
      await refresh();
    } catch (error) { showError(error); }
  });
  listen(addContact, "click", async () => {
    try {
      const name = contactName.input.value;
      const detail = contactPhone.input.value.trim();
      await port.createContact({ name,
        ...(detail.includes("@") ? { emails: [detail] } : { phones: detail ? [detail] : [] }) });
      // Only clear what was submitted; text typed while the host was
      // saving belongs to the next contact, not the bin.
      if (contactName.input.value === name) contactName.input.value = "";
      if (contactPhone.input.value.trim() === detail) contactPhone.input.value = "";
      await refresh();
    } catch (error) { showError(error); }
  });
  const transferAction = (run, done) => async () => {
    // Refresh first, report after: refresh() rewrites the status line,
    // so reporting before it made the import result vanish instantly.
    try { const result = await run(); await refresh(); done(result); }
    catch (error) { showError(error); }
  };
  listen(importIcs, "click", transferAction(
    () => port.importIcs(transfer.value),
    (r) => { status.textContent = translate("calendarContacts.importIcsResult", r); }));
  listen(importVcard, "click", transferAction(
    () => port.importVcard(transfer.value),
    (r) => { status.textContent = translate("calendarContacts.importVcardResult", r); }));
  listen(exportIcs, "click", transferAction(
    () => port.exportIcs(), (r) => { transfer.value = r.text ?? ""; }));
  listen(exportVcard, "click", transferAction(
    () => port.exportVcard(), (r) => { transfer.value = r.text ?? ""; }));

  root?.append(section);
  void refresh();
  // Lembretes fail-soft: tenta ao abrir e a cada minuto, só com o
  // documento visível (oculto não lê o host; ao voltar, uma tentativa
  // imediata sem rajada dos ticks perdidos). Falha só fica pendente no
  // host, nunca trava a UI. O resultado NÃO é descartado: lembrete
  // entregue ou pendente vira cartão com Adiar (showReminders).
  const poll = createVisibilityPoll({
    documentObject,
    intervalMs: 60_000,
    task: () => {
      void Promise.resolve()
        .then(() => port.reminders?.())
        .then((result) => { if (result) showReminders(result); })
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
    dispose() {
      listenerController.abort();
      poll.destroy();
      eventsList.textContent = "";
      contactsList.textContent = "";
      transfer.value = "";
    },
  });
}
