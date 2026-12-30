// The owner's devices: which one acts when the order names none, and what each
// one is called. Chosen here once, never in the field where orders are typed.
export function createAskDevicesForm(documentObject, { devices, main, copy, save }, { finish, cancel }) {
  const node = (tag, properties = {}, ...children) => {
    const made = Object.assign(documentObject.createElement(tag), properties);
    made.append(...children);
    return made;
  };
  const select = (options, value) => {
    const made = node("select", {}, ...options.map(([id, text]) => node("option", { value: id, textContent: text })));
    made.value = value;
    return made;
  };
  const label = (text, control) => node("label", {}, node("span", { textContent: text }), control);

  const listeners = new AbortController();
  const usual = select([["", copy.anyone], ...devices.map(({ id, name, here }) => [id, here ? `${name} (${copy.here})` : name])], main ?? "");
  const rows = devices.map((device) => {
    const kind = select(copy.kinds, device.kind);
    const nicknames = node("input", { type: "text", maxLength: 200, autocomplete: "off", spellcheck: false, value: device.nicknames.join(", "), placeholder: copy.example });
    return { device, kind, nicknames, part: node("div", {}, node("strong", { textContent: `${device.name}${device.here ? ` (${copy.here})` : device.on ? "" : ` (${copy.off})`}` }),
      label(copy.kind, kind), label(copy.nicknames, nicknames)) };
  });
  const status = node("p");
  status.setAttribute("role", "status");
  const submit = node("button", { type: "submit", textContent: copy.save });
  const leave = node("button", { type: "button", textContent: copy.cancel });
  const form = node("form", { className: "ordax-ask-setup", noValidate: true }, label(copy.usual, usual),
    ...rows.map(({ part }) => part), status, node("div", { className: "ordax-ask-choices" }, submit, leave));
  leave.addEventListener("click", cancel, { signal: listeners.signal });
  form.addEventListener("submit", async (event) => {
    event.preventDefault();
    if (submit.disabled) return;
    submit.disabled = true;
    status.textContent = copy.saving;
    const result = await save({ main: usual.value || null, names: rows.map(({ device, kind, nicknames }) => ({
      id: device.id, kind: kind.value, nicknames: nicknames.value.split(",").map((name) => name.trim()).filter(Boolean),
    })) });
    submit.disabled = false;
    if (listeners.signal.aborted) return;
    if (result.problem) status.textContent = result.problem;
    else finish(result);
  }, { signal: listeners.signal });
  return Object.freeze({ form, destroy() { listeners.abort(); } });
}
