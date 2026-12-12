// The Surface has no file drop target. Without a guard, dropping a file —
// or a link/image dragged in from another window, which carries
// text/uri-list — anywhere on the shell makes the browser navigate to that
// target and the running Surface (with any unsaved state) is lost. The
// guard blocks only navigation drags: text drags keep working, and a link
// dropped into an editable field still inserts, because that drop never
// navigates. A future real drop target handles its own drop before this
// window-level listener runs and calls preventDefault itself, as drop
// targets do; the guard then still prevents the navigation default.
function isEditableTarget(node) {
  if (!node || node.disabled || node.readOnly) return false;
  return node.isContentEditable === true
    || node.tagName === "INPUT"
    || node.tagName === "TEXTAREA";
}

export function installFileDropGuard(target) {
  if (!target || typeof target.addEventListener !== "function"
    || typeof target.removeEventListener !== "function") {
    throw new TypeError("File drop guard requires an EventTarget");
  }
  const block = (event) => {
    const transfer = event.dataTransfer;
    if (!transfer) return;
    const types = Array.from(transfer.types ?? []);
    const carriesFile = types.includes("Files");
    const carriesUri = types.includes("text/uri-list");
    if (!carriesFile && !carriesUri) return;
    if (!carriesFile && isEditableTarget(event.target)) return;
    // Never promise a copy the Surface will silently discard.
    if (event.type === "dragover") transfer.dropEffect = "none";
    event.preventDefault();
  };
  target.addEventListener("dragover", block);
  target.addEventListener("drop", block);
  let disposed = false;
  return () => {
    if (disposed) return;
    disposed = true;
    target.removeEventListener("dragover", block);
    target.removeEventListener("drop", block);
  };
}
