import { validateResourceStatus } from "../../contracts/resource-status.mjs";
import { resourceLevels } from "../../services/notifications/resource-alerts.mjs";
import { formatByteSize } from "../../services/i18n/byte-format.mjs";
import { createPageKit } from "./page-kit.mjs";

const REFRESH_MS = 4000;

/**
 * System › Desempenho: how tight the computer is and what is using it, live
 * while the page is in sight. alerts: { close(id) }; resources: the port.
 */
export function createSystemPerformance({ resources, localization, documentObject, onError = () => {} }) {
  const kit = createPageKit(documentObject);
  const element = kit.node("div", "ordax-page-stack");
  element.dataset.systemPerformance = "";
  const t = (id, values) => localization.translate(id, values);
  const bytes = (value) => formatByteSize(value, localization.getLocale());
  let status = null;
  let failed = false;
  let reading = false;
  let asked = null; // the row waiting for a second press
  let closing = null;
  let note = "";
  let timer = null;
  const events = new AbortController();

  const nameOf = (item) => (item.kind === "system" ? t("resources.consumer.system")
    : item.kind === "page" ? t("resources.consumer.page") : item.name);

  const rowOf = (item) => {
    const control = item.id === null ? null : kit.button(
      closing === item.id ? t("resources.action.closing") : asked === item.id ? t("resources.action.confirm") : t("resources.action.close"),
      { data: { resourceClose: item.id }, disabled: closing !== null, primary: asked === item.id },
    );
    control?.setAttribute("aria-label", `${control.textContent}: ${nameOf(item)}, ${bytes(item.bytes)}`);
    return kit.row({
      label: nameOf(item),
      detail: item.id !== null && asked === item.id ? t("resources.action.warning")
        : t("resources.consumer.detail", { memory: `${Math.round(item.bytes / status.memoryTotalBytes * 100)}%`, processor: `${item.processorPercent}%` }),
      value: bytes(item.bytes), control,
    });
  };

  const render = () => {
    const active = documentObject.activeElement;
    const focused = element.contains(active) ? active.dataset.resourceClose : undefined;
    element.lang = localization.getLocale();
    if (status === null) {
      element.replaceChildren(kit.status({
        state: failed ? "attention" : "working", title: t(failed ? "system.resources.readFailed" : "system.resources.waiting"),
      }));
      return;
    }
    const levels = resourceLevels(status);
    const tight = (kind) => (levels[kind] === "ok" ? "ok" : "attention");
    const used = 1 - status.memoryAvailableBytes / status.memoryTotalBytes;
    const stored = status.storageTotalBytes === 0 ? 0 : 1 - status.storageFreeBytes / status.storageTotalBytes;
    const dials = [
      { label: t("system.page.processor"), value: `${status.processorPercent}%`, progress: status.processorPercent / 100,
        detail: t(status.processorPercent > 90 ? "system.page.processor.busy" : "system.page.processor.normal"), state: tight("processor") },
      { label: t("system.page.memory"), value: `${Math.round(used * 100)}%`, progress: used, state: tight("memory"),
        detail: t("system.resources.memory.availableOf", { available: bytes(status.memoryAvailableBytes), total: bytes(status.memoryTotalBytes) }) },
      { label: t("system.page.storage"), value: `${Math.round(stored * 100)}%`, progress: stored, state: tight("storage"),
        detail: t("system.resources.storage.freeOf", { free: bytes(status.storageFreeBytes), total: bytes(status.storageTotalBytes) }) },
    ];
    if (status.temperatureCelsius !== null) dials.push({
      label: t("system.page.temperature"), value: `${status.temperatureCelsius} °C`, progress: status.temperatureCelsius / 105,
      detail: t(levels.temperature === "ok" ? "system.page.temperature.normal" : "system.page.temperature.hot"), state: tight("temperature"),
    });
    const parts = [
      kit.dials(t("system.section.performance"), dials),
      kit.group(t("resources.consumers.title"), status.consumers.map(rowOf), { className: "ordax-page-scroll" }),
    ];
    if (note || failed) {
      const line = kit.node("p", "ordax-page-note", note || t("system.resources.readFailedPrevious"));
      line.setAttribute("role", "status");
      parts.push(line);
    }
    element.replaceChildren(...parts);
    if (focused) element.querySelector(`[data-resource-close="${focused}"]`)?.focus({ preventScroll: true });
  };

  const inSight = () => element.isConnected && element.getClientRects().length > 0 && documentObject.visibilityState !== "hidden";
  const refresh = async () => {
    if (reading) return;
    reading = true;
    try {
      status = validateResourceStatus(await resources.read());
      failed = false;
      if (asked !== null && !status.consumers.some((item) => item.id === asked)) asked = null;
    } catch (error) {
      failed = true;
      onError(error);
    } finally {
      reading = false;
      render();
    }
  };
  const close = async (id) => {
    if (asked !== id) {
      asked = id;
      note = "";
      render();
      return;
    }
    asked = null;
    closing = id;
    render();
    try {
      await resources.close(id);
      note = t("resources.action.done");
    } catch (error) {
      note = t("resources.action.failed");
      onError(error);
    }
    closing = null;
    await refresh();
  };
  element.addEventListener("click", (event) => {
    const id = event.target.closest?.("[data-resource-close]")?.dataset.resourceClose;
    if (id) void close(id);
  }, { signal: events.signal });

  return Object.freeze({
    /** The living element; it keeps itself fresh only while it is in sight. */
    place() {
      render();
      timer ??= documentObject.defaultView.setInterval(() => { if (inSight()) void refresh(); }, REFRESH_MS);
      void refresh();
      return element;
    },
    destroy() {
      if (timer !== null) documentObject.defaultView.clearInterval(timer);
      timer = null;
      events.abort();
      element.remove();
    },
  });
}
