/**
 * Single owner for copying text from the workspace.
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
