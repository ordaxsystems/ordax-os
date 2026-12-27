import { createAskSetupForm } from "./ask-setup.mjs";

// The home bar becomes a field: the owner types a request and reads the answer
// right below. The launcher button stays inside it, reduced to its shortcut.
export function mountAskControls(root, ask, { copy, documentObject = root.ownerDocument, onError = () => {} } = {}) {
  const launcher = root.querySelector(".ordax-home-intro .ordax-home-search");
  if (!launcher) return null;
  const node = (tag, className, properties = {}) => Object.assign(documentObject.createElement(tag), { className, ...properties });

  const area = node("div", "ordax-ask");
  const form = node("form", "ordax-ask-bar");
  const input = node("input", "ordax-ask-input", {
    type: "text", maxLength: 200, autocomplete: "off", spellcheck: false,
    placeholder: copy.placeholder, title: copy.shortcut,
  });
  input.setAttribute("aria-label", copy.label);
  input.setAttribute("enterkeyhint", "go");
  const answer = node("div", "ordax-ask-answer", { hidden: true });
  const words = node("p", "");
  words.setAttribute("role", "status");
  const choices = node("div", "ordax-ask-choices");
  const setup = node("div", "");
  const origin = node("small", "ordax-ask-origin", { hidden: true, textContent: copy.fromAi });
  const adjust = node("button", "", { type: "button", textContent: copy.adjust, hidden: !ask.setup });
  origin.append(adjust);
  answer.append(words, choices, setup, origin);
  launcher.before(area);
  form.append(input, launcher);
  area.append(form, answer);

  const listeners = new AbortController();
  let turn = 0;
  const show = (reply) => {
    words.textContent = reply?.text ?? "";
    choices.replaceChildren(...(reply?.choices ?? []).map((choice) => {
      const button = node("button", "", { type: "button", textContent: choice.label });
      button.addEventListener("click", () => run(async () => choice.run()), { signal: listeners.signal });
      return button;
    }));
    setup.replaceChildren(...(reply?.form ? [createAskSetupForm(documentObject, reply.form, { finish: show, cancel: () => show(null) })] : []));
    origin.hidden = reply?.fromAi !== true;
    answer.hidden = words.textContent === "";
  };
  const run = async (work) => {
    const mine = ++turn;
    show({ text: copy.working });
    let reply;
    try { reply = await work(); } catch (error) { reply = { text: copy.failed, error }; }
    if (reply?.error) onError(reply.error);
    if (mine === turn) show(reply ?? { text: copy.done });
  };
  form.addEventListener("submit", (event) => {
    event.preventDefault();
    const text = input.value.trim();
    if (!text) return;
    input.select();
    void run(() => ask(text));
  }, { signal: listeners.signal });
  adjust.addEventListener("click", () => run(ask.setup), { signal: listeners.signal });
  area.addEventListener("keydown", (event) => {
    if (event.key !== "Escape" || launcher.contains(event.target) || (!input.value && answer.hidden)) return;
    event.stopPropagation();
    turn += 1;
    input.value = "";
    ask.forget?.();
    show(null);
  }, { signal: listeners.signal });
  // The host's own shortcut: it works even while a web page has the keyboard.
  documentObject.defaultView.addEventListener("ordax-browser-host", ({ detail }) => {
    // The lock screen and the first setup make the desktop inert and stay in front.
    if (detail?.type !== "shortcut" || detail.action !== "focus-ask" || root.closest("[inert]")) return;
    root.querySelector("[data-show-desktop]")?.click();
    input.focus();
    input.select();
  }, { signal: listeners.signal });

  return Object.freeze({
    destroy() {
      turn += 1;
      listeners.abort();
      area.before(launcher);
      area.remove();
    },
  });
}
