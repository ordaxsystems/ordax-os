// The owner tools (tasks, terminal, passwords...) as pages of the System
// window. Each one draws and runs itself; here they are only loaded when
// first opened and kept alive after that, so a half-written command or
// message survives leaving the page and coming back.

/**
 * @param {Array<{ id: string, load: (place: Element) => Promise<{ destroy?: () => void } | null | void> }>} tools
 */
export function createSystemTools(tools, { onError = () => {} } = {}) {
  if (!Array.isArray(tools) || tools.some((tool) => typeof tool?.id !== "string" || typeof tool?.load !== "function")) {
    throw new TypeError("System tools require an id and a load function each");
  }
  const open = new Map();
  let destroyed = false;

  return Object.freeze({
    ids: Object.freeze(tools.map((tool) => tool.id)),
    /** The living element of a tool; the first call starts loading it. */
    place(id, documentObject) {
      const tool = tools.find((candidate) => candidate.id === id);
      if (!tool || destroyed) return null;
      let entry = open.get(id);
      if (!entry) {
        const element = documentObject.createElement("div");
        element.className = "ordax-page-tool ordax-page-scroll";
        element.dataset.systemToolPlace = id;
        entry = { element, controls: null };
        open.set(id, entry);
        Promise.resolve().then(() => tool.load(element)).then((controls) => {
          if (destroyed) controls?.destroy?.();
          else entry.controls = controls ?? null;
        }).catch((error) => {
          // A failed load is reported by name and tried again next time.
          open.delete(id);
          onError(id, error);
        });
      }
      return entry.element;
    },
    destroy() {
      destroyed = true;
      for (const { controls } of open.values()) controls?.destroy?.();
      open.clear();
    },
  });
}
