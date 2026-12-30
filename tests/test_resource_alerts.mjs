import test from "node:test";
import assert from "node:assert/strict";
import { RESOURCE_STATUS_SCHEMA, validateResourceStatus } from "../system/contracts/resource-status.mjs";
import { createNativeResourceStatus } from "../system/adapters/native/resource-status.mjs";
import { RESOURCE_PATIENCE, createResourceAlerts, resourceLevels } from "../system/services/notifications/resource-alerts.mjs";
import { createNotificationsRuntime } from "../system/services/notifications/runtime.mjs";
import { translateSurfaceMessage } from "../system/services/i18n/surface.mjs";

const GIB = 1024 ** 3;
const whole = (value) => Object.fromEntries(Object.entries(value).map(([key, item]) => [key, typeof item === "number" ? Math.round(item) : item]));
const status = (changes = {}) => whole({
  schema: RESOURCE_STATUS_SCHEMA, memoryTotalBytes: 4 * GIB, memoryAvailableBytes: 2 * GIB,
  storageTotalBytes: 100 * GIB, storageFreeBytes: 60 * GIB, processorPercent: 10, temperatureCelsius: 50,
  consumers: [{ id: null, kind: "system", name: null, bytes: GIB, processorPercent: 1 },
    { id: "12:900", kind: "page", name: null, bytes: 1.5 * GIB, processorPercent: 3 }],
  ...changes,
});

function bench() {
  const line = { status: status(), battery: null, time: 0 };
  let tick;
  const notifications = createNotificationsRuntime();
  const alerts = createResourceAlerts({
    resources: { schema: RESOURCE_STATUS_SCHEMA, read: async () => validateResourceStatus(line.status), close: async () => "closed" },
    power: { read: async () => ({ battery: line.battery }) },
    notifications, now: () => line.time,
    localization: { getLocale: () => "pt-BR", translate: (id, values) => translateSurfaceMessage("pt-BR", id, values) },
    poll: ({ task }) => { tick = task; return { destroy() {} }; },
  });
  const look = async (changes, times = 1) => {
    if (changes) line.status = status(changes);
    for (let count = 0; count < times; count += 1) { line.time += 15000; tick(); await alerts.refresh(); }
  };
  return { alerts, notifications, look, line, unread: () => notifications.getSnapshot().entries.filter((entry) => !entry.read) };
}

test("the limits follow the machine instead of one computer", () => {
  const level = (total, free) => resourceLevels(status({ memoryTotalBytes: total * GIB, memoryAvailableBytes: free * GIB })).memory;
  assert.equal(level(4, 0.6), "ok");
  assert.equal(level(4, 0.4), "low");
  assert.equal(level(4, 0.2), "critical");
  assert.equal(level(64, 6), "ok", "6 GB free is plenty, whatever the share");
  assert.equal(level(64, 1.2), "low");
  assert.equal(level(64, 0.5), "critical");
  assert.equal(resourceLevels(status({ storageTotalBytes: 2000 * GIB, storageFreeBytes: 50 * GIB })).storage, "ok");
  assert.equal(resourceLevels(status({ storageTotalBytes: 28 * GIB, storageFreeBytes: 2 * GIB })).storage, "low");
  assert.equal(resourceLevels(status({ temperatureCelsius: null })).temperature, "ok", "no sensor, no guess");
});

test("a passing peak is silent, a lasting one warns once and names who uses the most", async () => {
  const { alerts, look, unread } = bench();
  await look({ memoryAvailableBytes: 0.4 * GIB });
  assert.equal(unread().length, 0);
  await look({});
  await look({ memoryAvailableBytes: 0.4 * GIB }, 6);
  assert.equal(unread().length, 1);
  assert.equal(unread()[0].title, "Memória acabando");
  assert.match(unread()[0].message, /Uma página do navegador usa 1,5/);
  assert.deepEqual(unread()[0].destination, { appId: "system", target: "performance" });
  assert.deepEqual(alerts.getSnapshot().active, [{ kind: "memory", level: "low" }]);
});

test("critical does not wait, replaces the milder warning, and ends only with clear room", async () => {
  const { alerts, look, unread } = bench();
  await look({ memoryAvailableBytes: 0.4 * GIB }, 2);
  await look({ memoryAvailableBytes: 0.15 * GIB });
  assert.deepEqual(unread().map((entry) => entry.title), ["Memória quase no fim"]);
  await look({ memoryAvailableBytes: 0.5 * GIB });
  assert.equal(alerts.getSnapshot().active[0].level, "low", "just above the line is not recovered");
  await look({ memoryAvailableBytes: 2 * GIB });
  assert.deepEqual(alerts.getSnapshot().active, []);
  assert.equal(unread().length, 0, "a warning that is over stops asking");
  await look({ memoryAvailableBytes: 0.15 * GIB });
  assert.equal(alerts.getSnapshot().active.length, 1);
  assert.equal(unread().length, 0, "the bar still shows it; the history is not flooded");
});

test("processor waits minutes; battery only counts while it drains", async () => {
  const { alerts, look, line, unread } = bench();
  await look({ processorPercent: 100 }, RESOURCE_PATIENCE.processor - 1);
  assert.equal(unread().length, 0);
  await look(null);
  assert.equal(unread()[0].title, "Processador no limite");
  line.battery = { percent: 9, state: "charging", minutesRemaining: null };
  await look({});
  assert.deepEqual(alerts.getSnapshot().active, []);
  line.battery = { percent: 9, state: "discharging", minutesRemaining: null };
  await look({});
  assert.deepEqual(alerts.getSnapshot().active, [{ kind: "battery", level: "critical" }]);
});

test("the contract never lets the system itself be closed", () => {
  assert.throws(() => validateResourceStatus(status({ consumers: [{ id: "1:1", kind: "system", name: null, bytes: 1, processorPercent: 0 }] })));
  assert.throws(() => validateResourceStatus(status({ consumers: [{ id: "x; rm", kind: "page", name: null, bytes: 1, processorPercent: 0 }] })));
  assert.throws(() => validateResourceStatus(status({ memoryAvailableBytes: 5 * GIB })));
});

test("the adapter tells what already ended apart from what failed", async () => {
  let answer = { ok: true, status: 200, json: async () => status() };
  const sent = [];
  const port = await createNativeResourceStatus({ fetch: async (url, options) => { sent.push([url, options.method, options.body]); return answer; } });
  assert.equal((await port.read()).consumers.length, 2);
  answer = { ok: true, status: 200, json: async () => ({ closed: true }) };
  assert.equal(await port.close("12:900"), "closed");
  assert.deepEqual(sent.at(-1), ["/__ordax/native/resources", "POST", '{"action":"close","id":"12:900"}']);
  answer = { ok: false, status: 409, json: async () => ({ reason: "gone" }) };
  assert.equal(await port.close("12:900"), "gone");
  answer = { ok: false, status: 409, json: async () => ({ reason: "system" }) };
  await assert.rejects(port.close("12:900"));
});
