import assert from "node:assert/strict";
import { readFileSync, readdirSync, statSync } from "node:fs";
import test from "node:test";
import { mountOwnerSystemControls } from "../system/surface/ui/owner-system-controls.mjs";
import { createOwnerSystemPorts } from "../system/composition/native/owner-direct.mjs";

// Minimal fake DOM: enough for the panel (createElement/append/dataset/
// listeners). Real rendering proof stays with the browser smoke in CI.
class FakeNode {
  constructor(tag) {
    this.tagName = tag; this.children = []; this.dataset = {};
    this.className = ""; this.textContent = ""; this.value = "";
    this.listeners = new Map(); this.ownerDocument = null;
  }
  setAttribute() {}
  append(...nodes) { this.children.push(...nodes); }
  replaceChildren(...nodes) { this.children = [...nodes]; }
  contains(node) { return this.children.includes(node); }
  addEventListener(type, fn) { this.listeners.set(type, fn); }
  removeEventListener(type) { this.listeners.delete(type); }
  click() { this.listeners.get("click")?.(); }
  walk(out = []) {
    out.push(this);
    for (const child of this.children) child.walk?.(out);
    return out;
  }
}
function fakeDocument() {
  const doc = { createElement: (tag) => { const n = new FakeNode(tag); n.ownerDocument = doc; return n; } };
  return doc;
}
const tick = () => new Promise((resolve) => setImmediate(resolve));

test("owner ports call the previously orphan host endpoints", async () => {
  const calls = [];
  const windowRef = {
    fetch: async (path, options) => {
      calls.push([path, options?.body ? JSON.parse(options.body) : null]);
      return { ok: true, json: async () => ({ ok: true }) };
    },
  };
  const ports = createOwnerSystemPorts(windowRef);
  await ports.devices.read();
  await ports.devices.printText("oi");
  await ports.devices.installerPlan("/dev/sda");
  await ports.powerCapabilities();
  await ports.disk.usage();
  await ports.disk.cleanCaches(true);
  await ports.dns.status();
  await ports.dns.set(["1.1.1.1"]);
  await ports.dns.restoreDhcp();
  await ports.wireguard.status();
  await ports.wireguard.importConfig("casa", "[Interface]");
  await ports.wireguard.up("casa");
  await ports.wireguard.down("casa");
  await ports.localAccounts.list();
  await ports.localAccounts.create("Ana", "1234");
  await ports.notifications.snapshot();
  await ports.notifications.markRead("n1");
  await ports.notifications.markAllRead();
  await ports.routines.list();
  await ports.routines.upsert({ id: "r1", action: { type: "speak", text: "oi" } });
  await ports.routines.runDue();
  await ports.routines.history();
  await ports.routines.history(5);
  const routineBodies = calls.filter(([path]) => path === "/__ordax/native/routines").map(([, body]) => body);
  assert.deepEqual(routineBodies.at(-2), { action: "history" });
  assert.deepEqual(routineBodies.at(-1), { action: "history", limit: 5 });
  const paths = calls.map(([path]) => path);
  for (const expected of [
    "/__ordax/native/owner-devices", "/__ordax/native/owner-printer",
    "/__ordax/native/owner-installer-plan", "/__ordax/native/power-capabilities",
    "/__ordax/native/owner-disk", "/__ordax/native/owner-dns",
    "/__ordax/native/owner-wireguard", "/__ordax/native/owner-local-accounts",
    "/__ordax/native/owner-notifications", "/__ordax/native/routines",
  ]) assert.ok(paths.includes(expected), expected);
  // Per-entry mark-read reaches the host action, not just mark-all.
  assert.ok(calls.some(([, body]) => body?.action === "mark-read" && body?.id === "n1"));
});

test("system panel renders cards and wires actions, failure named", async () => {
  const doc = fakeDocument();
  const container = new FakeNode("div"); container.ownerDocument = doc;
  const calls = [];
  const ports = {
    devices: {
      read: async () => ({ printers: { printers: [{ name: "HP", state: "idle" }] }, disks: { disks: [{ device: "/dev/sda", sizeBytes: 2e9 }] },
        brightness: { displays: [{ name: "intel_backlight", kind: "display", percent: 50 }], keyboards: [{ name: "asus::kbd_backlight", kind: "keyboard", percent: 33 }] } }),
      setBrightness: async (kind, percent, name) => { calls.push(["brightness", kind, percent, name]); return { ok: true, percent }; },
      printText: async (text) => { calls.push(["print", text]); return { ok: true }; },
      installerPlan: async () => ({ ok: false, reason: "device-is-boot-disk" }),
    },
    disk: { usage: async () => ({ filesystem: { percentUsed: 42 }, cache: { cleanableBytes: 5e6 }, areas: [] }), cleanCaches: async () => ({ ok: true }) },
    powerCapabilities: async () => ({ suspend: { available: true }, hibernate: { available: false, reason: "hibernate-swap-resume-absent" } }),
    backup: { list: async () => ({ ok: true, backups: [{ archive: "/state/backup.tar.gz", at: 1767000000, bytes: 5e6 }] }), export: async () => ({ ok: true }), restore: async (archive) => { calls.push(["restore", archive]); return { ok: true }; } },
    secureBoot: async () => ({ status: "enabled" }),
    localApps: { list: async () => ({ apps: [{ id: "a1", name: "App" }] }), uninstall: async () => ({ ok: true }) },
    localAccounts: { list: async () => ({ accounts: [{ id: "u1", displayName: "Ana", isActive: true }] }), create: async () => ({}), switch: async () => ({}), remove: async () => ({}) },
    routines: { list: async () => ({ routines: [{ id: "r1", name: "Bom dia", time: "08:00" }] }), upsert: async (r) => { calls.push(["routine", r.id, r.action.type]); return {}; }, remove: async () => ({}), runDue: async () => ({ ok: true }) },
  };
  const mounted = mountOwnerSystemControls(container, { documentObject: doc, ports, group: "system" });
  await tick(); await tick();
  const nodes = container.walk();
  const cards = nodes.filter((n) => n.dataset.ownerCard).map((n) => n.dataset.ownerCard);
  assert.deepEqual(cards, ["devices", "installer", "disk", "power-capabilities", "brightness", "backup", "secure-boot", "local-apps", "local-accounts", "routines"]);
  const text = nodes.map((n) => n.textContent).join(" ");
  assert.match(text, /HP/);
  assert.match(text, /42%/);
  assert.match(text, /hibernate-swap-resume-absent/);
  // Brightness sliders wire to the host port with kind+device name.
  const slider = nodes.find((n) => n.dataset.ownerInput === "brightness-display");
  assert.ok(slider); assert.equal(slider.min, "5"); assert.equal(slider.value, "50");
  slider.value = "80"; slider.listeners.get("change")?.();
  await tick();
  assert.deepEqual(calls.filter(([c]) => c === "brightness"), [["brightness", "display", 80, "intel_backlight"]]);
  // Installer plan refusal is named, never faked as a plan.
  nodes.find((n) => n.dataset.ownerAction === "installer-plan").click();
  await tick();
  assert.match(container.walk().map((n) => n.textContent).join(" "), /device-is-boot-disk/);
  // Restore needs arm + confirm.
  const restore = nodes.find((n) => n.dataset.ownerAction === "backup-restore");
  restore.click(); await tick();
  assert.equal(calls.filter(([c]) => c === "restore").length, 0);
  restore.click(); await tick();
  assert.deepEqual(calls.filter(([c]) => c === "restore"), [["restore", "/state/backup.tar.gz"]]);
  // One press keeps a copy every day, through the same routines.
  nodes.find((n) => n.dataset.ownerAction === "backup-daily").click(); await tick();
  assert.deepEqual(calls.filter(([c]) => c === "routine"), [["routine", "daily-backup", "backup"]]);
  mounted.destroy();
  assert.equal(container.children.length, 0);
});

test("routines card: pause/resume via upsert, last result shown, run-due summary is honest, empty text refused", async () => {
  const doc = fakeDocument();
  const container = new FakeNode("div"); container.ownerDocument = doc;
  const calls = [];
  let routine = { id: "r1", name: "Bom dia", time: "08:00", enabled: true, days: null,
    action: { type: "speak", text: "oi" }, last_run_date: "2026-12-11",
    last_result: { ok: false, reason: "speak-unavailable" } };
  const ports = {
    routines: {
      list: async () => ({ routines: [routine] }),
      upsert: async (r) => { calls.push(["upsert", r]); routine = r; return { ok: true, routines: [r] }; },
      remove: async () => ({}),
      runDue: async () => ({ ok: true, ran: [{ id: "r1", result: { ok: false, reason: "speak-unavailable" } }] }),
    },
  };
  const mounted = mountOwnerSystemControls(container, { documentObject: doc, ports, group: "system" });
  await tick(); await tick();
  let text = container.walk().map((n) => n.textContent).join(" ");
  assert.match(text, /última execução falhou: speak-unavailable/);
  // Pause keeps the routine (and its config) instead of forcing a delete.
  container.walk().find((n) => n.dataset.ownerAction === "routine-toggle").click();
  await tick(); await tick();
  assert.equal(calls.filter(([c]) => c === "upsert").length, 1);
  assert.equal(calls[0][1].enabled, false);
  assert.equal(calls[0][1].action.text, "oi");
  text = container.walk().map((n) => n.textContent).join(" ");
  assert.match(text, /pausada/);
  // Run-due reports the real outcome, not a blanket "done".
  container.walk().find((n) => n.dataset.ownerAction === "routine-run-due").click();
  await tick(); await tick();
  text = container.walk().map((n) => n.textContent).join(" ");
  assert.match(text, /1 executada\(s\), 1 falha\(s\)/);
  // Adding a spoken routine with no text is refused without an upsert call.
  const before = calls.filter(([c]) => c === "upsert").length;
  container.walk().find((n) => n.dataset.ownerAction === "routine-add").click();
  await tick();
  assert.equal(calls.filter(([c]) => c === "upsert").length, before);
  text = container.walk().map((n) => n.textContent).join(" ");
  assert.match(text, /Escreva o texto da rotina/);
  mounted.destroy();
});

test("routines card: rapid toggle clicks flip the latest state and serialize upserts", async () => {
  const doc = fakeDocument();
  const container = new FakeNode("div"); container.ownerDocument = doc;
  let routine = { id: "r1", name: "Bom dia", time: "08:00", enabled: true, days: null,
    action: { type: "speak", text: "oi" } };
  const sent = [];
  const resolvers = [];
  const ports = {
    routines: {
      list: async () => ({ routines: [routine] }),
      upsert: (r) => { sent.push(r.enabled); return new Promise((resolve) => resolvers.push(() => { routine = r; resolve({ ok: true, routines: [r] }); })); },
      remove: async () => ({}),
      runDue: async () => ({ ok: true, ran: [] }),
    },
  };
  const mounted = mountOwnerSystemControls(container, { documentObject: doc, ports, group: "system" });
  await tick(); await tick();
  const toggle = () => container.walk().find((n) => n.dataset.ownerAction === "routine-toggle");
  // Double-click before the first upsert returns: the second click must
  // flip the intended state (not re-send the rendered one) and its write
  // must wait for the first to land.
  toggle().click();
  await tick();
  toggle().click();
  await tick();
  assert.deepEqual(sent, [false]);
  while (resolvers.length) { resolvers.shift()(); await tick(); await tick(); }
  await tick(); await tick();
  assert.deepEqual(sent, [false, true]);
  assert.equal(routine.enabled, true);
  mounted.destroy();
});

test("routines card: history button shows audit entries newest first and toggles back; no history method, no button", async () => {
  const doc = fakeDocument();
  const container = new FakeNode("div"); container.ownerDocument = doc;
  const calls = [];
  const ports = {
    routines: {
      list: async () => ({ routines: [{ id: "r1", name: "Bom dia", time: "08:00" }] }),
      upsert: async () => ({}),
      remove: async () => ({}),
      runDue: async () => ({ ok: true }),
      history: async () => {
        calls.push(["history"]);
        return { ok: true, schema: "ordax.owner-routines-history/1", corruptLines: 0, entries: [
          { id: "r1", at: "2026-12-10T08:00:04", date: "2026-12-10", action: { type: "speak" }, result: { ok: true } },
          { id: "r1", at: "2026-12-11T08:00:05", date: "2026-12-11", action: { type: "speak" }, result: { ok: false, reason: "speak-unavailable" } },
          { id: "ghost", at: "2026-12-11T09:00:00", date: "2026-12-11", action: { type: "backup" }, result: { ok: false, exit: 3 } },
        ] };
      },
    },
  };
  const mounted = mountOwnerSystemControls(container, { documentObject: doc, ports, group: "system" });
  await tick(); await tick();
  const historyButton = container.walk().find((n) => n.dataset.ownerAction === "routine-history");
  assert.ok(historyButton, "history button rendered when the port offers history");
  historyButton.click();
  await tick(); await tick();
  assert.deepEqual(calls, [["history"]]);
  let text = container.walk().map((n) => n.textContent).join(" ");
  // Newest first, routine name resolved from the list, failure named.
  assert.match(text, /3 execução\(ões\) registrada\(s\)/);
  assert.ok(text.indexOf("2026-12-11T09:00:00") < text.indexOf("2026-12-10T08:00:04"), "newest entry first");
  assert.match(text, /Bom dia · falhou: speak-unavailable/);
  assert.match(text, /ghost · falhou: exit 3/);
  assert.match(text, /executada com sucesso/);
  // Toggling back restores the routine list.
  historyButton.click();
  await tick(); await tick();
  text = container.walk().map((n) => n.textContent).join(" ");
  assert.match(text, /Bom dia · 08:00/);
  assert.doesNotMatch(text, /speak-unavailable/);
  mounted.destroy();

  // Older host without the history method: no button, nothing faked.
  const bare = new FakeNode("div"); bare.ownerDocument = doc;
  const barePorts = { routines: { list: async () => ({ routines: [] }), upsert: async () => ({}), remove: async () => ({}), runDue: async () => ({ ok: true }) } };
  const bareMounted = mountOwnerSystemControls(bare, { documentObject: doc, ports: barePorts, group: "system" });
  await tick(); await tick();
  assert.equal(bare.walk().filter((n) => n.dataset.ownerAction === "routine-history").length, 0);
  bareMounted.destroy();
});

test("network and notifications groups mount their cards; missing port named", async () => {
  const doc = fakeDocument();
  const container = new FakeNode("div"); container.ownerDocument = doc;
  const ports = {
    dns: { status: async () => ({ nameservers: ["1.1.1.1"] }), set: async () => ({}), restoreDhcp: async () => ({}) },
    wireguard: { status: async () => ({ configs: [{ name: "casa", active: false }] }), importConfig: async () => ({}), up: async () => ({}), down: async () => ({}) },
  };
  mountOwnerSystemControls(container, { documentObject: doc, ports, group: "network" });
  await tick(); await tick();
  assert.match(container.walk().map((n) => n.textContent).join(" "), /1\.1\.1\.1/);
  assert.match(container.walk().map((n) => n.textContent).join(" "), /casa/);

  const empty = new FakeNode("div"); empty.ownerDocument = doc;
  mountOwnerSystemControls(empty, { documentObject: doc, ports: null, group: "notifications" });
  assert.match(empty.walk().map((n) => n.textContent).join(" "), /Não disponível neste computador/);
});

test("notifications card opens the entry destination through the activation port", async () => {
  const doc = fakeDocument();
  const container = new FakeNode("div"); container.ownerDocument = doc;
  const published = [];
  const ports = {
    notifications: {
      snapshot: async () => ({
        ok: true,
        snapshot: {
          unreadCount: 1,
          entries: [
            { id: "n1", title: "Atualização", message: "Nova entrega.", read: false, destination: { appId: "system", target: "updates" } },
            { id: "n2", title: "Backup", message: "Cópia salva.", read: false, destination: null },
          ],
        },
      }),
      dismiss: async () => ({ ok: true }),
      markAllRead: async () => ({ ok: true }),
      clearRead: async () => ({ ok: true }),
    },
  };
  mountOwnerSystemControls(container, {
    documentObject: doc,
    ports,
    group: "notifications",
    activation: { publish: (value) => published.push(value) },
  });
  await tick(); await tick();
  const openButtons = container.walk().filter((n) => n.dataset?.ownerAction === "notification-open");
  assert.equal(openButtons.length, 1);
  assert.equal(openButtons[0].dataset.ownerId, "n1");
  openButtons[0].click();
  assert.deepEqual(published, [{ appId: "system", target: "updates" }]);

  // Without an activation port there is no open button at all (never a
  // dead control), and the port forwards a caller-supplied destination.
  const plain = new FakeNode("div"); plain.ownerDocument = doc;
  mountOwnerSystemControls(plain, { documentObject: doc, ports, group: "notifications" });
  await tick(); await tick();
  assert.equal(plain.walk().filter((n) => n.dataset?.ownerAction === "notification-open").length, 0);

  const calls = [];
  const windowRef = {
    fetch: async (path, options) => {
      calls.push([path, options?.body ? JSON.parse(options.body) : null]);
      return { ok: true, json: async () => ({ ok: true }) };
    },
  };
  const ownerPorts = createOwnerSystemPorts(windowRef);
  await ownerPorts.notifications.post("Título", "Mensagem.", { appId: "system", target: "updates" });
  assert.deepEqual(calls[0][1].destination, { appId: "system", target: "updates" });
  await ownerPorts.notifications.post("Título", "Mensagem.");
  assert.equal("destination" in calls[1][1], false);
});

test("notifications card marks ONE entry read without touching the others", async () => {
  const doc = fakeDocument();
  const container = new FakeNode("div"); container.ownerDocument = doc;
  let entries = [
    { id: "n1", title: "Backup", message: "ok", read: false },
    { id: "n2", title: "Update", message: "ok", read: false },
    { id: "n3", title: "Old", message: "ok", read: true },
  ];
  const marked = [];
  const snap = () => ({ entries, unreadCount: entries.filter((e) => !e.read).length });
  const ports = {
    notifications: {
      snapshot: async () => snap(),
      markRead: async (id) => {
        marked.push(id);
        entries = entries.map((e) => (e.id === id ? { ...e, read: true } : e));
        return { ok: true, snapshot: snap() };
      },
      markAllRead: async () => { throw new Error("mark-all must not be used here"); },
      clearRead: async () => ({}),
      dismiss: async () => ({}),
    },
  };
  mountOwnerSystemControls(container, { documentObject: doc, ports, group: "notifications" });
  await tick(); await tick();
  // Only the two unread entries offer the per-entry button; read ones don't.
  let buttons = container.walk().filter((n) => n.dataset.ownerAction === "notification-mark-read");
  assert.deepEqual(buttons.map((b) => b.dataset.ownerId), ["n1", "n2"]);
  buttons.find((b) => b.dataset.ownerId === "n1").click();
  await tick(); await tick();
  assert.deepEqual(marked, ["n1"]);
  // After re-render n1 lost its button; n2 is still unread and actionable.
  buttons = container.walk().filter((n) => n.dataset.ownerAction === "notification-mark-read");
  assert.deepEqual(buttons.map((b) => b.dataset.ownerId), ["n2"]);
});

test("no native host endpoint is left without a UI/composition consumer", () => {
  const server = readFileSync("system/surface/runtime/native_host_server.py", "utf8");
  const endpoints = [...new Set([...server.matchAll(/"\/(__ordax\/native\/[a-z0-9/_-]+)"/g)].map((m) => m[1]))];
  let corpus = "";
  const walk = (dir) => {
    for (const name of readdirSync(dir)) {
      const path = `${dir}/${name}`;
      if (statSync(path).isDirectory()) walk(path);
      else if (/\.(mjs|js|ts|tsx|html)$/.test(name)) corpus += readFileSync(path, "utf8");
    }
  };
  for (const dir of ["system/surface/ui", "system/composition", "system/adapters"]) walk(dir);
  const orphans = endpoints.filter((ep) => !corpus.includes(ep));
  assert.deepEqual(orphans, []);
});
