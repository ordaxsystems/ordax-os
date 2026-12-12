// Single owner of the unsaved-exit warning. A draft owner registers how to
// tell whether it currently holds unsaved user text; closing or reloading
// the page then asks first, and only then. Clean state never warns, and
// secrets are never registered here: they are cleared on purpose, not kept.
export function createUnsavedExitGuard(target, isDirty) {
  if (
    !target
    || typeof target.addEventListener !== "function"
    || typeof target.removeEventListener !== "function"
    || typeof isDirty !== "function"
  ) {
    return Object.freeze({ dispose() {} });
  }
  const onBeforeUnload = (event) => {
    if (!isDirty()) return;
    event.preventDefault();
    // Legacy engines only show the prompt when returnValue is set.
    event.returnValue = "";
  };
  target.addEventListener("beforeunload", onBeforeUnload);
  let disposed = false;
  return Object.freeze({
    dispose() {
      if (disposed) return;
      disposed = true;
      target.removeEventListener("beforeunload", onBeforeUnload);
    },
  });
}
