// The form that connects an AI: one the Forge already has, or a key. It holds the key only while the owner types it.
// Returns the form and destroy(), which also forgets a key left in the field.
export function createAskSetupForm(documentObject, { providers, copy, openPage, save, check }, { finish, cancel }) {
  const node = (tag, properties = {}, ...children) => {
    const made = Object.assign(documentObject.createElement(tag), properties);
    made.append(...children);
    return made;
  };
  const field = (text, properties) => {
    const input = node("input", { autocomplete: "off", spellcheck: false, ...properties });
    return { input, label: node("label", {}, node("span", { textContent: text }), input) };
  };

  const listeners = new AbortController();
  const listen = (target, type, handler) => target.addEventListener(type, handler, { signal: listeners.signal });
  let chosen = providers[0];
  const actions = node("div", { className: "ordax-ask-choices" });
  // On a small screen the buttons, and the answer above them, fall below the edge.
  const reveal = () => actions.scrollIntoView?.({ block: "nearest" });
  const say = (text) => { status.textContent = text; reveal(); };
  const url = field(copy.url, { type: "url", maxLength: 500 });
  const model = field(copy.model, { type: "text", maxLength: 200 });
  const key = field(copy.key, { type: "password", maxLength: 500 });
  const note = node("p");
  const sent = node("p");
  const status = node("p");
  status.setAttribute("role", "status");
  const createKey = node("button", { type: "button", textContent: copy.createKey });
  const submit = node("button", { type: "submit" });
  const leave = node("button", { type: "button", textContent: copy.cancel });

  const options = providers.map((provider) => {
    const button = node("button", { type: "button" }, node("strong", { textContent: provider.name }), node("small", { textContent: provider.hint }));
    listen(button, "click", () => {
      chosen = provider;
      key.input.value = ""; // a key belongs to one provider
      render();
      say("");
    });
    return button;
  });
  const render = () => {
    options.forEach((button, index) => button.setAttribute("aria-pressed", String(providers[index] === chosen)));
    url.label.hidden = model.label.hidden = Boolean(chosen.url || chosen.forge);
    key.label.hidden = Boolean(chosen.forge);
    sent.textContent = chosen.forge ? copy.sentByForge : copy.sent;
    submit.textContent = chosen.forge ? copy.check : copy.save;
    createKey.hidden = !chosen.keys;
    note.textContent = chosen.note;
  };
  const group = (label, wanted) => {
    const made = node("div", { className: "ordax-ask-choices" }, ...options.filter((_button, index) => Boolean(providers[index].forge) === wanted));
    made.setAttribute("role", "group");
    made.setAttribute("aria-label", label);
    return made;
  };

  const form = node("form", { className: "ordax-ask-setup", noValidate: true }, group(copy.providers, true),
    node("p", { textContent: copy.paste }), group(copy.paste, false), note, createKey, url.label, model.label, key.label,
    sent, status, actions);
  actions.append(submit, leave);
  listen(createKey, "click", async () => {
    try { await openPage(chosen.keys); } catch { say(copy.failed); }
  });
  listen(leave, "click", cancel);
  listen(form, "submit", async (event) => {
    event.preventDefault();
    if (submit.disabled) return;
    const values = { url: chosen.url ?? url.input.value.trim(), model: chosen.model ?? model.input.value.trim(), key: key.input.value.trim() };
    if (!chosen.forge && Object.values(values).includes("")) {
      say(copy.incomplete);
      return;
    }
    const controls = [submit, ...options];
    for (const control of controls) control.disabled = true;
    say(copy.testing);
    const result = await (chosen.forge ? check() : save(values));
    for (const control of controls) control.disabled = false;
    if (listeners.signal.aborted) return;
    if (result.problem) {
      say(result.problem);
      return;
    }
    finish(result);
  });
  render();
  queueMicrotask(reveal);
  return Object.freeze({
    form,
    destroy() {
      listeners.abort();
      key.input.value = "";
    },
  });
}
