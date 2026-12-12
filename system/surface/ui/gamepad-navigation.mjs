// Gamepad navigation for the Surface shell.
//
// The kernel side already worked (xpad/HID drivers, joydev, coldplug),
// but nothing in the Surface ever read a controller: a gamepad could
// play a game yet could not move focus, open the launcher or activate
// a button — exactly the input an owner with a broken keyboard needs.
// This owner bridges the standard Gamepad API mapping to the focus
// model the shell already has: directions first go out as the same
// Arrow keys the menus/launcher handle, and only when no handler
// consumed the key (and focus did not move) does spatial focus
// movement take over. A activates, B is Escape, LB/RB cycle focus.
// No authority is granted: this only synthesizes the keyboard/focus
// actions the owner could already perform.

export const GAMEPAD_STICK_THRESHOLD = 0.55;
export const GAMEPAD_REPEAT_DELAY_MS = 400;
export const GAMEPAD_REPEAT_INTERVAL_MS = 130;

// Standard mapping (https://w3c.github.io/gamepad/#remapping).
const BUTTON_ACTIONS = Object.freeze({
  0: "activate", // A / Cross
  1: "back", // B / Circle
  4: "previous", // LB / L1
  5: "next", // RB / R1
  12: "up",
  13: "down",
  14: "left",
  15: "right",
});
const DIRECTIONS = new Set(["up", "down", "left", "right"]);

export function createGamepadIntentState() {
  return { pressed: new Set(), direction: null, directionSince: 0, lastRepeat: 0 };
}

function buttonPressed(button) {
  return Boolean(button && (button.pressed || Number(button.value) > 0.5));
}

function stickDirection(pad) {
  const x = Number(pad?.axes?.[0]) || 0;
  const y = Number(pad?.axes?.[1]) || 0;
  if (Math.max(Math.abs(x), Math.abs(y)) < GAMEPAD_STICK_THRESHOLD) return null;
  if (Math.abs(x) >= Math.abs(y)) return x > 0 ? "right" : "left";
  return y > 0 ? "down" : "up";
}

// Pure intent reader: edge-triggered buttons, held direction (D-pad
// or left stick) repeats after a delay like a held key. Mutates only
// the supplied state object so tests can drive it with fake pads.
export function readGamepadActions(pad, state, now = 0) {
  const actions = [];
  if (!pad || pad.connected === false) {
    state.pressed.clear();
    state.direction = null;
    return actions;
  }
  let direction = null;
  for (const [index, action] of Object.entries(BUTTON_ACTIONS)) {
    const pressed = buttonPressed(pad.buttons?.[Number(index)]);
    if (DIRECTIONS.has(action)) {
      if (pressed && !direction) direction = action;
      continue;
    }
    if (pressed && !state.pressed.has(action)) actions.push(action);
    if (pressed) state.pressed.add(action);
    else state.pressed.delete(action);
  }
  direction = direction ?? stickDirection(pad);
  if (direction !== state.direction) {
    state.direction = direction;
    state.directionSince = now;
    state.lastRepeat = now;
    if (direction) actions.push(direction);
  } else if (
    direction
    && now - state.directionSince >= GAMEPAD_REPEAT_DELAY_MS
    && now - state.lastRepeat >= GAMEPAD_REPEAT_INTERVAL_MS
  ) {
    state.lastRepeat = now;
    actions.push(direction);
  }
  return actions;
}

// Pure spatial choice: nearest candidate whose center lies in the
// requested direction, penalizing off-axis distance so a grid moves
// row/column-wise instead of diagonally. Candidates: {id, rect}.
export function chooseSpatialCandidate(currentRect, candidates, direction) {
  if (!currentRect || !DIRECTIONS.has(direction)) return null;
  const cx = currentRect.left + currentRect.width / 2;
  const cy = currentRect.top + currentRect.height / 2;
  let best = null;
  let bestScore = Infinity;
  for (const candidate of candidates ?? []) {
    const rect = candidate?.rect;
    if (!rect || !(rect.width > 0) || !(rect.height > 0)) continue;
    const dx = rect.left + rect.width / 2 - cx;
    const dy = rect.top + rect.height / 2 - cy;
    const primary = direction === "right" ? dx
      : direction === "left" ? -dx
        : direction === "down" ? dy : -dy;
    if (primary <= 1) continue;
    const secondary = direction === "left" || direction === "right"
      ? Math.abs(dy) : Math.abs(dx);
    const score = primary + secondary * 2;
    if (score < bestScore) {
      bestScore = score;
      best = candidate.id;
    }
  }
  return best;
}

const FOCUSABLE_SELECTOR = [
  "a[href]", "button", "input", "select", "textarea",
  "[tabindex]:not([tabindex=\"-1\"])",
].join(",");

function focusableElements(root) {
  return [...root.querySelectorAll(FOCUSABLE_SELECTOR)].filter((element) => {
    if (element.disabled || element.hidden) return false;
    if (element.closest?.("[hidden], [inert], [aria-hidden=\"true\"]")) return false;
    const rect = element.getBoundingClientRect?.();
    return Boolean(rect && rect.width > 0 && rect.height > 0);
  });
}

function fireKey(element, key) {
  const view = element.ownerDocument?.defaultView;
  let event;
  try {
    event = new view.KeyboardEvent("keydown", {
      key, code: key, bubbles: true, cancelable: true,
    });
  } catch {
    event = { type: "keydown", key, code: key, bubbles: true, cancelable: true };
  }
  element.dispatchEvent(event);
  return event;
}

function isEditable(element) {
  const tag = String(element?.tagName ?? "").toUpperCase();
  return tag === "INPUT" || tag === "TEXTAREA" || tag === "SELECT"
    || element?.isContentEditable === true;
}

function cleanPadName(pad) {
  const name = String(pad?.id ?? "").replace(/[\u0000-\u001f\u007f]/g, " ").trim();
  return (name || "Gamepad").slice(0, 80);
}

export function mountGamepadNavigation(root, { translate } = {}) {
  const documentObject = root?.ownerDocument;
  const view = documentObject?.defaultView;
  const navigatorObject = view?.navigator;
  if (!root || typeof navigatorObject?.getGamepads !== "function") {
    return { destroy() {}, connectedNames: () => [] };
  }
  const announce = documentObject.createElement("div");
  announce.className = "ordax-gamepad-status";
  announce.setAttribute("aria-live", "polite");
  announce.setAttribute("data-gamepad-status", "");
  // Visually hidden live region: the connected device is named for
  // assistive tech and tests without adding shell chrome.
  announce.style.cssText = "position:absolute;width:1px;height:1px;overflow:hidden;"
    + "clip:rect(0 0 0 0);white-space:nowrap;";
  root.append(announce);

  const states = new Map(); // pad index -> intent state
  const names = new Map(); // pad index -> cleaned device name
  let timer = null;
  let destroyed = false;

  function say(key, name) {
    announce.textContent = typeof translate === "function"
      ? translate(key, { name })
      : name;
  }

  function focusFirst() {
    const [first] = focusableElements(root);
    first?.focus?.({ preventScroll: false });
    return Boolean(first);
  }

  function moveSpatial(direction) {
    const active = documentObject.activeElement;
    const elements = focusableElements(root);
    if (!active || !root.contains(active) || !elements.includes(active)) {
      return focusFirst();
    }
    const byElement = new Map(elements.map((element, index) => [index, element]));
    const chosen = chooseSpatialCandidate(
      active.getBoundingClientRect(),
      elements
        .filter((element) => element !== active)
        .map((element) => ({
          id: elements.indexOf(element),
          rect: element.getBoundingClientRect(),
        })),
      direction,
    );
    const target = chosen === null ? null : byElement.get(chosen);
    if (!target) return false;
    target.focus({ preventScroll: false });
    return documentObject.activeElement === target;
  }

  function cycleFocus(step) {
    const elements = focusableElements(root);
    if (elements.length === 0) return false;
    const index = elements.indexOf(documentObject.activeElement);
    const next = index === -1
      ? (step > 0 ? elements[0] : elements[elements.length - 1])
      : elements[(index + step + elements.length) % elements.length];
    next.focus({ preventScroll: false });
    return true;
  }

  function runAction(action) {
    const active = documentObject.activeElement;
    const inside = Boolean(active && root.contains(active) && active !== documentObject.body);
    if (DIRECTIONS.has(action)) {
      if (!inside) return focusFirst();
      const key = `Arrow${action[0].toUpperCase()}${action.slice(1)}`;
      const event = fireKey(active, key);
      // A menu/launcher handler that consumed the arrow (or moved
      // focus itself) wins; spatial movement is only the fallback.
      if (event.defaultPrevented || documentObject.activeElement !== active) return true;
      return moveSpatial(action);
    }
    if (action === "activate") {
      if (!inside) return focusFirst();
      if (!isEditable(active) && typeof active.click === "function"
        && String(active.tagName).toUpperCase() !== "BODY") {
        active.click();
        return true;
      }
      fireKey(active, "Enter");
      return true;
    }
    if (action === "back") {
      fireKey(inside ? active : root, "Escape");
      return true;
    }
    if (action === "next") return cycleFocus(1);
    if (action === "previous") return cycleFocus(-1);
    return false;
  }

  function poll() {
    if (destroyed) return;
    const now = view.performance?.now?.() ?? Date.now();
    for (const pad of navigatorObject.getGamepads() ?? []) {
      if (!pad || pad.connected === false) continue;
      if (!states.has(pad.index)) {
        states.set(pad.index, createGamepadIntentState());
        names.set(pad.index, cleanPadName(pad));
        say("gamepad.connected", names.get(pad.index));
      }
      for (const action of readGamepadActions(pad, states.get(pad.index), now)) {
        runAction(action);
      }
    }
  }

  function ensurePolling() {
    if (timer === null && !destroyed) {
      timer = view.setInterval(poll, 50);
    }
  }
  function stopPollingIfIdle() {
    if (names.size === 0 && timer !== null) {
      view.clearInterval(timer);
      timer = null;
    }
  }
  function onConnected(event) {
    const pad = event?.gamepad;
    if (pad) {
      names.set(pad.index, cleanPadName(pad));
      if (!states.has(pad.index)) states.set(pad.index, createGamepadIntentState());
      say("gamepad.connected", names.get(pad.index));
    }
    ensurePolling();
  }
  function onDisconnected(event) {
    const pad = event?.gamepad;
    if (pad) {
      const name = names.get(pad.index) ?? cleanPadName(pad);
      names.delete(pad.index);
      states.delete(pad.index);
      say("gamepad.disconnected", name);
    }
    stopPollingIfIdle();
  }

  view.addEventListener?.("gamepadconnected", onConnected);
  view.addEventListener?.("gamepaddisconnected", onDisconnected);
  // A pad connected before this mount (shell reload) fires no event
  // until a button is pressed; one scan catches the already-visible
  // ones without polling forever when there is no controller.
  poll();
  if (names.size > 0) ensurePolling();

  return {
    connectedNames: () => [...names.values()],
    destroy() {
      if (destroyed) return;
      destroyed = true;
      if (timer !== null) view.clearInterval(timer);
      timer = null;
      view.removeEventListener?.("gamepadconnected", onConnected);
      view.removeEventListener?.("gamepaddisconnected", onDisconnected);
      announce.remove();
      states.clear();
      names.clear();
    },
  };
}
