import { assertNotificationsPort } from "../../contracts/notifications.mjs";
import { assertResourceStatusPort } from "../../contracts/resource-status.mjs";
import { formatByteSize } from "../i18n/byte-format.mjs";
import { createVisibilityPoll } from "../surface/visibility-poll.mjs";
import { SYSTEM_RESOURCES_NOTIFICATION_SOURCE_ID } from "./catalog.mjs";

const MIB = 1024 ** 2;
const GIB = 1024 ** 3;
const RANK = Object.freeze({ ok: 0, low: 1, critical: 2 });

// The limits follow the machine: a share of what it has, but never more than
// what is really short on a large one (12% of 64 GB is still plenty).
const LIMITS = Object.freeze({
  memory: { low: [0.12, 1.5 * GIB], critical: [0.06, 600 * MIB] },
  storage: { low: [0.1, 5 * GIB], critical: [0.03, GIB] },
});
// A warning ends only when there is clearly room again, so it does not blink.
const RECOVERED = 1.3;
// Readings in a row (one every 15 s) before a warning; critical never waits.
export const RESOURCE_PATIENCE = Object.freeze({ memory: 2, storage: 1, processor: 12, temperature: 4, battery: 1 });
const POLL_MS = 15000;
const REPEAT_MS = 10 * 60 * 1000;

function shortage(kind, available, total, held) {
  if (total <= 0) return "ok";
  const below = (level, slack) => {
    const [share, ceiling] = LIMITS[kind][level];
    return available < Math.min(total * share, ceiling) * slack;
  };
  if (below("critical", held === "critical" ? RECOVERED : 1)) return "critical";
  return below("low", held === "ok" ? 1 : RECOVERED) ? "low" : "ok";
}

/** What each resource says right now, given the level it was already at. */
export function resourceLevels(status, battery = null, held = {}) {
  const at = (kind) => held[kind] ?? "ok";
  const heat = status.temperatureCelsius;
  const draining = battery?.state === "discharging";
  return {
    memory: shortage("memory", status.memoryAvailableBytes, status.memoryTotalBytes, at("memory")),
    storage: shortage("storage", status.storageFreeBytes, status.storageTotalBytes, at("storage")),
    processor: status.processorPercent >= (at("processor") === "ok" ? 95 : 80) ? "low" : "ok",
    temperature: heat === null ? "ok" : heat >= 95 ? "critical" : heat >= (at("temperature") === "ok" ? 85 : 80) ? "low" : "ok",
    battery: !draining ? "ok" : battery.percent <= 10 ? "critical" : battery.percent <= 20 ? "low" : "ok",
  };
}

/**
 * Watches the computer and tells the person before it gets stuck.
 * getSnapshot(): { status, active: [{ kind, level }] }, worst first.
 */
export function createResourceAlerts({
  resources, notifications, localization, power = null, now = Date.now, poll = createVisibilityPoll, onError = () => {},
}) {
  const port = assertResourceStatusPort(resources);
  const center = assertNotificationsPort(notifications);
  const held = {};
  const streak = {};
  const published = {};
  const listeners = new Set();
  let snapshot = Object.freeze({ status: null, active: Object.freeze([]) });
  let destroyed = false;
  let reading = null;

  const heaviest = (status) => {
    const top = status.consumers.filter((item) => item.kind !== "system")
      .reduce((best, item) => (best === null || item.bytes > best.bytes ? item : best), null);
    if (top === null || top.bytes < status.memoryTotalBytes * 0.1) return localization.translate("resources.heaviest.none");
    const value = formatByteSize(top.bytes, localization.getLocale());
    return top.kind === "page"
      ? localization.translate("resources.heaviest.page", { value })
      : localization.translate("resources.heaviest.program", { value, name: top.name });
  };
  const valuesOf = (kind, status, battery) => {
    const size = (bytes) => formatByteSize(bytes, localization.getLocale());
    return {
      memory: () => ({ value: size(status.memoryAvailableBytes), heaviest: heaviest(status) }),
      storage: () => ({ value: size(status.storageFreeBytes) }),
      processor: () => ({ value: `${status.processorPercent}%` }),
      temperature: () => ({ value: `${status.temperatureCelsius} °C` }),
      battery: () => ({ value: `${battery.percent}%` }),
    }[kind]();
  };

  const settle = (kind) => {
    const old = published[kind];
    if (!old) return;
    // It is over: the warning stays in the history, but stops asking.
    if (center.getSnapshot().entries.some((entry) => entry.id === old.id && !entry.read)) center.markRead(old.id);
    delete published[kind];
  };
  const warn = (kind, level, status, battery) => {
    const values = valuesOf(kind, status, battery);
    const id = `resources.${kind}.${level}`;
    settle(kind);
    const entry = center.publish({
      sourceId: SYSTEM_RESOURCES_NOTIFICATION_SOURCE_ID,
      level: level === "critical" ? "error" : "warning",
      title: localization.translate(`${id}.title`, values),
      message: localization.translate(`${id}.message`, values),
      presentation: { id: `system-resources.${kind}-${level}`, values },
      destination: { appId: "system", target: kind === "storage" ? "storage" : "performance" },
    });
    if (entry) published[kind] = entry;
  };

  const lastWarned = {};
  const apply = (status, battery) => {
    const levels = resourceLevels(status, battery, held);
    for (const [kind, level] of Object.entries(levels)) {
      const before = held[kind] ?? "ok";
      if (RANK[level] <= RANK[before]) {
        streak[kind] = 0;
        held[kind] = level;
        if (level === "ok" && before !== "ok") settle(kind);
        continue;
      }
      streak[kind] = (streak[kind] ?? 0) + 1;
      if (level !== "critical" && streak[kind] < RESOURCE_PATIENCE[kind]) continue;
      streak[kind] = 0;
      held[kind] = level;
      const key = `${kind}.${level}`;
      if (lastWarned[key] !== undefined && now() - lastWarned[key] < REPEAT_MS) continue;
      lastWarned[key] = now();
      warn(kind, level, status, battery);
    }
    const active = Object.entries(held).filter(([, level]) => level !== "ok")
      .map(([kind, level]) => Object.freeze({ kind, level }))
      .sort((left, right) => RANK[right.level] - RANK[left.level]);
    snapshot = Object.freeze({ status, active: Object.freeze(active) });
    for (const listener of [...listeners]) listener(snapshot);
  };

  const refresh = () => {
    reading ??= (async () => {
      try {
        const [status, energy] = await Promise.all([port.read(), power === null ? null : power.read().catch(() => null)]);
        if (!destroyed) apply(status, energy?.battery ?? null);
      } catch (error) {
        // One missed reading changes nothing: the last levels stay.
        onError(error);
      } finally {
        reading = null;
      }
    })();
    return reading;
  };
  const clock = poll({ intervalMs: POLL_MS, task: () => { void refresh(); } });

  return Object.freeze({
    getSnapshot: () => snapshot,
    subscribe(listener) {
      listeners.add(listener);
      return () => listeners.delete(listener);
    },
    refresh,
    close: (id) => port.close(id),
    destroy() {
      destroyed = true;
      clock.destroy();
      listeners.clear();
    },
  });
}
