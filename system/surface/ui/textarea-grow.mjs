// Textarea growth owner: a mounted textarea grows with its content up to the
// max-height its stylesheet declares, then scrolls inside itself. Without
// this, a one-row composer (or a short edit box) hides everything the user
// wrote behind an internal scroll while a dead max-height promises growth.

export function growTextarea(textarea) {
  if (!textarea || typeof textarea !== "object" || !textarea.style) {
    throw new TypeError("growTextarea requires a textarea element");
  }
  textarea.style.height = "auto";
  const border = (textarea.offsetHeight ?? 0) - (textarea.clientHeight ?? 0);
  textarea.style.height = `${(textarea.scrollHeight ?? 0) + Math.max(0, border)}px`;
}

export function attachTextareaGrow(textarea) {
  const onInput = () => growTextarea(textarea);
  textarea.addEventListener("input", onInput);
  growTextarea(textarea);
  return () => textarea.removeEventListener("input", onInput);
}
