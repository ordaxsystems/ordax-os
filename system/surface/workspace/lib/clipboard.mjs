/**
 * Single owner for copying and pasting text from the workspace.
 *
 * `navigator.clipboard` only exists in secure contexts, so reading
 * `.writeText` off it directly throws synchronously where the API is
 * absent (insecure origin, some WebViews) and the user gets no feedback
 * at all. This helper never throws: it tries the async Clipboard API,
 * falls back to the legacy selection copy when the API is missing or
 * denied, and reports honestly whether the text was copied so callers
 * only announce success when it really happened.
 *
 * @param {string} text
 * @param {{ navigator?: object, document?: object }} [env] injectable for tests
 * @returns {Promise<boolean>} true only when the copy actually happened
 */
export async function copyText(text, env = {}) {
  const nav = env.navigator ?? globalThis.navigator;
  const doc = env.document ?? globalThis.document;
  const writeText = nav?.clipboard?.writeText;
  if (typeof writeText === "function") {
    try {
      await writeText.call(nav.clipboard, text);
      return true;
    } catch {
      // Permission denied or document not focused: try the fallback.
    }
  }
  return legacyCopy(text, doc);
}

/**
 * Paste text through the async Clipboard API.
 *
 * Unlike copy, reading has no legacy fallback: `execCommand("paste")`
 * is blocked outside privileged contexts, so pretending otherwise
 * would only fake success. This helper never throws and reports
 * honestly: the pasted string (possibly empty) when the read really
 * happened, or `null` when the API is absent (insecure origin, some
 * WebViews), permission is denied, or the result is not text. Callers
 * must only announce a paste when the result is not `null`, and can
 * offer manual paste (Ctrl+V) in that case.
 *
 * @param {{ navigator?: object }} [env] injectable for tests
 * @returns {Promise<string|null>} pasted text, or null when unavailable
 */
export async function pasteText(env = {}) {
  const nav = env.navigator ?? globalThis.navigator;
  const readText = nav?.clipboard?.readText;
  if (typeof readText !== "function") return null;
  try {
    const text = await readText.call(nav.clipboard);
    return typeof text === "string" ? text : null;
  } catch {
    // Permission denied or document not focused: no honest fallback.
    return null;
  }
}

function legacyCopy(text, doc) {
  if (!doc || typeof doc.execCommand !== "function" || !doc.body) return false;
  const previouslyFocused = doc.activeElement;
  const field = doc.createElement("textarea");
  field.value = text;
  field.setAttribute("readonly", "");
  field.style.position = "fixed";
  field.style.opacity = "0";
  doc.body.appendChild(field);
  try {
    field.select();
    return doc.execCommand("copy") === true;
  } catch {
    return false;
  } finally {
    field.remove();
    if (previouslyFocused && typeof previouslyFocused.focus === "function") {
      previouslyFocused.focus({ preventScroll: true });
    }
  }
}
