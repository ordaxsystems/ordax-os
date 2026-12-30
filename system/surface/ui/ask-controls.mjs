import { createAskDevicesForm } from "./ask-devices.mjs";
import { createAskSetupForm } from "./ask-setup.mjs";

const MICROPHONE = '<svg viewBox="0 0 24 24" aria-hidden="true" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round"><rect x="9" y="3" width="6" height="11" rx="3"/><path d="M5.5 11.5a6.5 6.5 0 0 0 13 0M12 18v3"/></svg>';

// The home bar becomes a field: the owner types a request and reads the answer
// right below. The launcher button stays inside it, reduced to its shortcut.
// voice, optional, adds the microphone: { listen({ onLive, onHeard }), finish(), cancel() }.
export function mountAskControls(root, ask, { copy, voice = null, documentObject = root.ownerDocument, onError = () => {} } = {}) {
  const launcher = root.querySelector(".ordax-home-intro .ordax-home-search");
  if (!launcher) return null;
  const node = (tag, className, properties = {}) => Object.assign(documentObject.createElement(tag), { className, ...properties });

  const area = node("div", "ordax-ask");
  const form = node("form", "ordax-ask-bar");
  const input = node("input", "ordax-ask-input", {
    type: "text", maxLength: 2000, autocomplete: "off", spellcheck: false,
    placeholder: copy.placeholder, title: copy.shortcut,
  });
  input.setAttribute("aria-label", copy.label);
  input.setAttribute("enterkeyhint", "go");
  const answer = node("div", "ordax-ask-answer", { hidden: true });
  const words = node("p", "");
  words.setAttribute("role", "status");
  const body = node("div", "ordax-ask-body", { tabIndex: 0, hidden: true });
  const items = node("ul", "ordax-ask-items", { tabIndex: 0 });
  const choices = node("div", "ordax-ask-choices");
  const setup = node("div", "");
  const origin = node("small", "ordax-ask-origin", { hidden: true, textContent: copy.fromAi });
  const adjust = node("button", "", { type: "button", textContent: copy.adjust, hidden: !ask.setup });
  const past = node("button", "", { type: "button", textContent: copy.history, hidden: !ask.history });
  origin.append(adjust, past);
  answer.append(words, body, items, choices, setup, origin);
  const microphone = node("button", "ordax-ask-microphone", { type: "button", hidden: !voice, innerHTML: MICROPHONE });
  launcher.before(area);
  form.append(input, microphone, launcher);
  area.append(form, answer);
  // Who answers, and what was asked of it: only on a computer linked to the Forge.
  const { orders } = ask;
  const main = node("div", "ordax-ask-main", { hidden: true });
  const who = node("button", "", { type: "button" });
  const asked = node("button", "", { type: "button", textContent: copy.orders?.list ?? "" });
  main.append(who, asked);
  if (orders) form.after(main);
  const tellWho = () => {
    const { paired, on, name } = orders.state;
    main.hidden = !paired;
    who.textContent = copy.orders.who(on ? name : null);
  };
  if (orders) tellWho();
  const unsubscribeOrders = orders?.subscribe(tellWho);

  const listeners = new AbortController();
  let turn = 0;
  let openForm = null;
  let shownOrder = null; // the order whose answer is on the screen
  let hearing = null; // null, "starting" or "live": the microphone may be open
  const button = (choice) => {
    const made = node("button", "", { type: "button", textContent: choice.label });
    made.addEventListener("click", () => run(async () => choice.run()), { signal: listeners.signal });
    return made;
  };
  const show = (reply) => {
    if (hearing !== "live") area.setAttribute("data-ask-state", reply?.busy || [copy.working, copy.understanding].includes(reply?.text) ? "working" : "");
    shownOrder = reply?.order ?? null;
    words.textContent = reply?.text ?? "";
    body.textContent = reply?.body ?? "";
    body.hidden = body.textContent === "";
    // An item is a line of text, or { text, label, run } with a button of its own.
    items.replaceChildren(...(reply?.items ?? []).map((item) => {
      const line = node("li", "", { textContent: item.text ?? item });
      if (item.run) line.append(button(item));
      return line;
    }));
    items.hidden = !reply?.items?.length;
    choices.replaceChildren(...(reply?.choices ?? []).map(button));
    openForm?.destroy();
    const ends = { finish: show, cancel: () => show(null) };
    openForm = reply?.form ? createAskSetupForm(documentObject, reply.form, ends) : reply?.devices ? createAskDevicesForm(documentObject, reply.devices, ends) : null;
    setup.replaceChildren(...(openForm ? [openForm.form] : []));
    origin.hidden = reply?.fromAi !== true;
    answer.hidden = words.textContent === "";
  };
  const setHearing = (state) => {
    hearing = state;
    area.setAttribute("data-ask-state", state === "live" ? "listening" : "");
    const live = state === "live";
    microphone.setAttribute("aria-pressed", String(live));
    microphone.title = live ? copy.stopSpeaking : copy.speak;
    microphone.setAttribute("aria-label", microphone.title);
  };
  setHearing(null);
  /** Whatever is under way no longer counts, and an open microphone closes. */
  const begin = () => {
    if (hearing) voice.cancel().catch(onError);
    setHearing(null);
    return ++turn;
  };
  const run = async (work) => {
    const mine = begin();
    show({ text: copy.working });
    let reply;
    try { reply = await work(); } catch (error) { reply = { text: copy.failed, error }; }
    if (reply?.error) onError(reply.error);
    if (mine !== turn) return;
    if (reply?.listen) return listen();
    show(reply ?? { text: copy.done });
  };
  const listen = async () => {
    const mine = begin();
    setHearing("starting");
    show({ text: copy.working });
    microphone.focus();
    const heard = await voice.listen({
      onLive() {
        if (mine !== turn) return false;
        setHearing("live");
        show({ text: copy.listening });
        return true;
      },
      onHeard() {
        if (mine !== turn) return;
        setHearing(null);
        show({ text: copy.understanding });
      },
    });
    if (mine !== turn) return;
    setHearing(null);
    if (heard?.said) {
      input.value = heard.said;
      await run(() => ask(heard.said));
      return;
    }
    if (heard?.reply?.error) onError(heard.reply.error);
    show(heard?.reply ?? null);
  };
  const discard = () => {
    begin();
    show(null);
  };
  form.addEventListener("submit", (event) => {
    event.preventDefault();
    const text = input.value.trim();
    if (!text) return;
    input.select();
    void run(() => ask(text));
  }, { signal: listeners.signal });
  microphone.addEventListener("click", () => {
    if (hearing === "live") voice.finish().catch(onError);
    else if (hearing === null) void listen();
  }, { signal: listeners.signal });
  // Nothing records behind the owner's back: going anywhere else closes it.
  for (const type of ["pointerdown", "focusin", "keydown"]) {
    documentObject.addEventListener(type, (event) => {
      if (hearing && !area.contains(event.target) && (type !== "keydown" || event.key === "Escape")) discard();
    }, { capture: true, signal: listeners.signal });
  }
  adjust.addEventListener("click", () => run(ask.setup), { signal: listeners.signal });
  past.addEventListener("click", () => run(ask.history), { signal: listeners.signal });
  if (orders) {
    who.addEventListener("click", () => run(ask.setup), { signal: listeners.signal });
    asked.addEventListener("click", () => run(orders.list), { signal: listeners.signal });
  }
  area.addEventListener("keydown", (event) => {
    if (event.key !== "Escape" || launcher.contains(event.target) || (!input.value && answer.hidden)) return;
    event.stopPropagation();
    input.value = "";
    ask.forget?.();
    discard();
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
    /** The same as typing it. */
    ask(text) {
      input.value = text;
      void run(() => ask(text));
    },
    /** An answer nobody typed for here, from another device; false while the microphone is open. */
    present(reply) {
      if (hearing) return false;
      begin();
      show(reply);
      return true;
    },
    /** An order moved: redraws it if it is the one on the screen, and says whether it was. */
    update(order, reply) {
      if (shownOrder !== order || hearing) return false;
      show(reply);
      return true;
    },
    destroy() {
      unsubscribeOrders?.();
      begin();
      openForm?.destroy();
      listeners.abort();
      area.before(launcher);
      area.remove();
    },
  });
}
