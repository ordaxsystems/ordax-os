import test from "node:test";
import assert from "node:assert/strict";

import {
  MAX_NOTIFICATIONS,
  NOTIFICATIONS_SCHEMA,
  validateNotificationDraft,
  validateNotificationPolicy,
  validateNotificationPresentation,
} from "../system/contracts/notifications.mjs";
import { NOTIFICATION_STORE_SCHEMA } from "../system/contracts/notification-store.mjs";
import { UPDATE_STATUS_SCHEMA, validateUpdateStatusSnapshot } from "../system/contracts/update-status.mjs";
import { createNativeNotificationStore } from "../system/adapters/native/notifications.mjs";
import {
  SYSTEM_UPDATES_NOTIFICATION_SOURCE_ID,
  listNotificationSources,
} from "../system/services/notifications/catalog.mjs";
import { createNotificationsRuntime } from "../system/services/notifications/runtime.mjs";
import { createUpdateNotificationBridge } from "../system/services/notifications/update-bridge.mjs";
import { LOCALIZATION_SCHEMA } from "../system/contracts/localization.mjs";
import { createLocaleProfile } from "../system/contracts/locale-profile.mjs";
import { notificationPresentationCopy } from "../system/services/notifications/presentation.mjs";

function draft(overrides = {}) {
  return {
    sourceId: SYSTEM_UPDATES_NOTIFICATION_SOURCE_ID,
    level: "info",
    title: "Aviso",
    message: "Mensagem local",
    destination: { appId: "system", target: "updates" },
    ...overrides,
  };
}

function memoryStore({ failSave = false, failPolicySave = false } = {}) {
  let entries = [];
  let policy = { doNotDisturb: false, disabledSources: [] };
  return {
    schema: NOTIFICATION_STORE_SCHEMA,
    scope: "device",
    load() {
      return entries;
    },
    save(next) {
      entries = next;
      return !failSave;
    },
    loadPolicy() {
      return policy;
    },
    savePolicy(next) {
      policy = next;
      return !failPolicySave;
    },
    snapshot() {
      return entries;
    },
    policySnapshot() {
      return policy;
    },
  };
}

function updateSnapshot(overrides = {}) {
  return validateUpdateStatusSnapshot({
    sourceSha: "aaaaaaaa",
    status: "running",
    phase: "idle",
    applyMode: "reload",
    attemptId: "attempt-1",
    targetSha: "",
    deliveryNumber: 12,
    bootRefreshRequired: false,
    ...overrides,
  });
}

function updatePort(initial) {
  let current = initial;
  const listeners = new Set();
  return {
    schema: UPDATE_STATUS_SCHEMA,
    getSnapshot() {
      return current;
    },
    subscribe(listener) {
      listeners.add(listener);
      return () => listeners.delete(listener);
    },
    push(next) {
      current = next;
      for (const listener of [...listeners]) listener(current);
    },
  };
}

test("semantic notification presentation is bounded and optional", () => {
  assert.deepEqual(
    validateNotificationPresentation({
      id: "system-updates.applied",
      values: { deliveryNumber: 12, stableLabel: "stable" },
    }),
    {
      id: "system-updates.applied",
      values: { deliveryNumber: 12, stableLabel: "stable" },
    },
  );
  assert.equal(validateNotificationPresentation(null), null);
  assert.throws(
    () => validateNotificationPresentation({
      id: "system-updates.applied",
      values: { stable: true },
    }),
    /text or a finite number/i,
  );
  assert.throws(
    () => validateNotificationPresentation({ id: "../bad", values: {} }),
    /presentation id/i,
  );
  assert.throws(
    () => validateNotificationPresentation({
      id: "system-updates.applied",
      values: { invalid_value: "x" },
    }),
    /value key/i,
  );
});

test("semantic first-party presentation rerenders without rewriting stored fallback copy", () => {
  const localization = Object.freeze({
    schema: LOCALIZATION_SCHEMA,
    getLocale() {
      return "en-US";
    },
    getProfile() {
      return createLocaleProfile("en-US");
    },
    translate(messageId, values = {}) {
      const messages = {
        "notifications.update.applied.title": "Update applied",
        "notifications.update.applied.message": "Delivery {deliveryNumber} was applied and confirmed by the updater.",
      };
      const source = messages[messageId];
      assert.equal(typeof source, "string");
      return source.replace(/\{([A-Za-z][A-Za-z0-9]*)\}/g, (match, key) => (
        values[key] === undefined ? match : String(values[key])
      ));
    },
    subscribe(listener) {
      listener("en-US");
      return () => {};
    },
  });

  const entry = {
    sourceId: SYSTEM_UPDATES_NOTIFICATION_SOURCE_ID,
    title: "Atualização aplicada",
    message: "Entrega 12 foi aplicada e confirmada pelo atualizador.",
    presentation: {
      id: "system-updates.applied",
      values: { deliveryNumber: 12 },
    },
  };
  assert.deepEqual(notificationPresentationCopy(entry, localization), {
    title: "Update applied",
    message: "Delivery 12 was applied and confirmed by the updater.",
  });

  const generic = {
    sourceId: "files",
    title: "Título do produtor",
    message: "Conteúdo arbitrário",
  };
  assert.deepEqual(notificationPresentationCopy(generic, localization), {
    title: generic.title,
    message: generic.message,
  });
});

test("notification draft and policy validate bounded sources and app destinations", () => {
  assert.deepEqual(validateNotificationDraft(draft()), draft());
  assert.deepEqual(validateNotificationPolicy({ doNotDisturb: false }), {
    doNotDisturb: false,
    disabledSources: [],
  });
  assert.deepEqual(
    validateNotificationPolicy({
      doNotDisturb: true,
      disabledSources: [SYSTEM_UPDATES_NOTIFICATION_SOURCE_ID],
    }),
    {
      doNotDisturb: true,
      disabledSources: [SYSTEM_UPDATES_NOTIFICATION_SOURCE_ID],
    },
  );
  assert.throws(() => validateNotificationDraft(draft({ level: "critical" })), /level/i);
  assert.throws(
    () => validateNotificationDraft(draft({ destination: { appId: "System", target: "updates" } })),
    /appId/i,
  );
  assert.throws(() => validateNotificationDraft(draft({ title: "bad\nline" })), /printable/i);
  assert.throws(
    () => validateNotificationPolicy({
      doNotDisturb: false,
      disabledSources: [SYSTEM_UPDATES_NOTIFICATION_SOURCE_ID, SYSTEM_UPDATES_NOTIFICATION_SOURCE_ID],
    }),
    /unique/i,
  );
});

test("notification source catalog exposes only the real integrated producers", () => {
  assert.deepEqual(listNotificationSources(), [
    {
      id: SYSTEM_UPDATES_NOTIFICATION_SOURCE_ID,
      appId: "system",
      label: "Sistema",
      topic: "Atualizações",
      description: "Avisos de atualização aplicada, falha, rollback e atualização de base pendente.",
    },
    {
      id: "system-resources",
      appId: "system",
      label: "Sistema",
      topic: "Memória, disco e bateria",
      description: "Avisos quando memória, disco ou bateria estão acabando, ou o computador esquenta ou trabalha no limite.",
    },
  ]);
});

test("notification runtime keeps monotonic bounded unread history", () => {
  const ticks = [100, 90, 90, 110];
  const runtime = createNotificationsRuntime({
    now: () => ticks.shift() ?? 110,
  });
  assert.equal(runtime.schema, NOTIFICATIONS_SCHEMA);

  const first = runtime.publish(draft({ title: "Primeiro" }));
  const second = runtime.publish(draft({ title: "Segundo" }));
  const third = runtime.publish(draft({ title: "Terceiro" }));
  assert.deepEqual([first.createdAt, second.createdAt, third.createdAt], [100, 101, 102]);
  assert.equal(runtime.getSnapshot().unreadCount, 3);
  assert.deepEqual(runtime.getSnapshot().entries.map((entry) => entry.title), [
    "Terceiro",
    "Segundo",
    "Primeiro",
  ]);

  for (let index = 0; index < MAX_NOTIFICATIONS + 5; index += 1) {
    runtime.publish(draft({ title: `Item ${index}` }));
  }
  const snapshot = runtime.getSnapshot();
  assert.equal(snapshot.entries.length, MAX_NOTIFICATIONS);
  assert.equal(snapshot.unreadCount, MAX_NOTIFICATIONS);
  assert.equal(snapshot.persistence, "session");
  assert.equal(snapshot.policyPersistence, "session");
  assert.equal(snapshot.doNotDisturb, false);
  assert.deepEqual(snapshot.disabledSources, []);
});

test("notification runtime coalesces repeats of an unread notification", () => {
  let tick = 1000;
  const runtime = createNotificationsRuntime({ now: () => tick += 1 });
  const repeated = draft({ level: "warning", title: "Erro de rede" });

  const first = runtime.publish(repeated);
  runtime.publish(draft({ title: "Outra" }));
  const refreshed = runtime.publish(repeated);
  assert.equal(refreshed.id, first.id);
  assert.ok(refreshed.createdAt > first.createdAt);
  let snapshot = runtime.getSnapshot();
  assert.equal(snapshot.entries.length, 2);
  assert.equal(snapshot.unreadCount, 2);
  assert.equal(snapshot.entries[0].id, first.id);

  // A producer retry loop cannot flood the bounded history or evict a
  // real notification with copies of the same unread entry.
  runtime.publish(draft({
    sourceId: "backup",
    level: "error",
    title: "Backup falhou",
    destination: null,
  }));
  for (let index = 0; index < MAX_NOTIFICATIONS * 2; index += 1) {
    runtime.publish(repeated);
  }
  snapshot = runtime.getSnapshot();
  assert.equal(snapshot.entries.filter((entry) => entry.id === first.id).length, 1);
  assert.ok(snapshot.entries.some((entry) => entry.title === "Backup falhou"));

  // Once the owner has read it, a repeat is a new occurrence.
  runtime.markRead(first.id);
  const republished = runtime.publish(repeated);
  assert.notEqual(republished.id, first.id);
  snapshot = runtime.getSnapshot();
  assert.equal(
    snapshot.entries.filter((entry) => entry.title === "Erro de rede").length,
    2,
  );
});

test("notification runtime persists read state and non-destructive dismissal", () => {
  const store = memoryStore();
  let tick = 1000;
  const runtime = createNotificationsRuntime({ store, now: () => tick += 1 });
  const first = runtime.publish(draft({ title: "A" }));
  const second = runtime.publish(draft({ title: "B", destination: null }));
  assert.equal(runtime.getSnapshot().persistence, "device");

  runtime.markRead(first.id);
  assert.equal(runtime.getSnapshot().unreadCount, 1);
  runtime.markAllRead();
  assert.equal(runtime.getSnapshot().unreadCount, 0);
  runtime.dismiss(second.id);
  assert.deepEqual(runtime.getSnapshot().entries.map((entry) => entry.id), [first.id]);
  runtime.clearRead();
  assert.equal(runtime.getSnapshot().entries.length, 0);
  assert.equal(store.snapshot().length, 0);
});

test("Do Not Disturb persists independently without consuming unread history", () => {
  const store = memoryStore();
  const runtime = createNotificationsRuntime({ store, now: () => 1500 });
  const entry = runtime.publish(draft({ title: "Durante DND" }));

  runtime.setDoNotDisturb(true);
  let snapshot = runtime.getSnapshot();
  assert.equal(snapshot.doNotDisturb, true);
  assert.equal(snapshot.policyPersistence, "device");
  assert.equal(snapshot.unreadCount, 1);
  assert.equal(snapshot.entries[0].id, entry.id);
  assert.deepEqual(store.policySnapshot(), { doNotDisturb: true, disabledSources: [] });

  runtime.setDoNotDisturb(false);
  snapshot = runtime.getSnapshot();
  assert.equal(snapshot.doNotDisturb, false);
  assert.equal(snapshot.unreadCount, 1, "presentation policy must not mark history read");
  assert.throws(() => runtime.setDoNotDisturb("true"), /boolean/i);
});

test("per-source policy suppresses only future notifications and preserves existing history", () => {
  const store = memoryStore();
  let tick = 1700;
  const runtime = createNotificationsRuntime({ store, now: () => tick += 1 });
  const existing = runtime.publish(draft({ title: "Antes da preferência" }));

  runtime.setSourceEnabled(SYSTEM_UPDATES_NOTIFICATION_SOURCE_ID, false);
  let snapshot = runtime.getSnapshot();
  assert.deepEqual(snapshot.disabledSources, [SYSTEM_UPDATES_NOTIFICATION_SOURCE_ID]);
  assert.equal(snapshot.entries[0].id, existing.id);
  assert.equal(runtime.publish(draft({ title: "Bloqueada" })), null);
  assert.equal(runtime.getSnapshot().entries.length, 1);

  const other = runtime.publish(draft({ sourceId: "files", title: "Outra fonte" }));
  assert.ok(other);
  assert.equal(runtime.getSnapshot().entries.length, 2);

  runtime.setSourceEnabled(SYSTEM_UPDATES_NOTIFICATION_SOURCE_ID, true);
  snapshot = runtime.getSnapshot();
  assert.deepEqual(snapshot.disabledSources, []);
  assert.ok(runtime.publish(draft({ title: "Reativada" })));
  assert.equal(runtime.getSnapshot().entries.length, 3);
  assert.throws(
    () => runtime.setSourceEnabled(SYSTEM_UPDATES_NOTIFICATION_SOURCE_ID, "false"),
    /boolean/i,
  );
});

test("notification runtime degrades history and policy persistence independently", () => {
  const runtime = createNotificationsRuntime({
    store: memoryStore({ failSave: true, failPolicySave: true }),
    now: () => 2000,
  });
  runtime.publish(draft());
  runtime.setDoNotDisturb(true);
  runtime.setSourceEnabled(SYSTEM_UPDATES_NOTIFICATION_SOURCE_ID, false);
  const snapshot = runtime.getSnapshot();
  assert.equal(snapshot.persistence, "session");
  assert.equal(snapshot.policyPersistence, "session");
  assert.equal(snapshot.doNotDisturb, true);
  assert.deepEqual(snapshot.disabledSources, [SYSTEM_UPDATES_NOTIFICATION_SOURCE_ID]);
  assert.equal(snapshot.entries.length, 1);
});

test("Native notification store migrates old policy and round-trips source preferences", () => {
  const data = new Map();
  const localStorage = {
    getItem(key) {
      return data.has(key) ? data.get(key) : null;
    },
    setItem(key, value) {
      data.set(key, String(value));
    },
  };
  data.set(
    "ordax.native.notification-policy.v1",
    JSON.stringify({
      schema: "ordax.native.notification-policy-record/1",
      policy: { doNotDisturb: true },
    }),
  );
  const migrated = createNotificationsRuntime({
    store: createNativeNotificationStore({ localStorage }),
    now: () => 2500,
  });
  assert.equal(migrated.getSnapshot().doNotDisturb, true);
  assert.deepEqual(migrated.getSnapshot().disabledSources, []);

  migrated.publish(draft({ title: "Persistido" }));
  migrated.setSourceEnabled(SYSTEM_UPDATES_NOTIFICATION_SOURCE_ID, false);

  const reloaded = createNotificationsRuntime({
    store: createNativeNotificationStore({ localStorage }),
    now: () => 4000,
  });
  assert.equal(reloaded.getSnapshot().persistence, "device");
  assert.equal(reloaded.getSnapshot().policyPersistence, "device");
  assert.equal(reloaded.getSnapshot().entries[0].title, "Persistido");
  assert.equal(reloaded.getSnapshot().doNotDisturb, true);
  assert.deepEqual(reloaded.getSnapshot().disabledSources, [SYSTEM_UPDATES_NOTIFICATION_SOURCE_ID]);

  data.set("ordax.native.notifications.v1", "{broken-json");
  data.set("ordax.native.notification-policy.v1", "{broken-json");
  const corrupted = createNotificationsRuntime({
    store: createNativeNotificationStore({ localStorage }),
    now: () => 5000,
  });
  assert.equal(corrupted.getSnapshot().entries.length, 0);
  assert.equal(corrupted.getSnapshot().doNotDisturb, false);
  assert.deepEqual(corrupted.getSnapshot().disabledSources, []);
});

test("update notification bridge ignores startup state and publishes only new actionable transitions", () => {
  let tick = 6000;
  const notifications = createNotificationsRuntime({ now: () => tick += 1 });
  const updates = updatePort(updateSnapshot({ status: "pull-error" }));
  const bridge = createUpdateNotificationBridge(updates, notifications);

  assert.equal(notifications.getSnapshot().entries.length, 0, "startup snapshot must not replay");

  updates.push(updateSnapshot({
    status: "applied",
    attemptId: "attempt-2",
    lastAppliedSha: "bbbbbbbb",
  }));
  assert.equal(notifications.getSnapshot().entries.length, 1);
  assert.equal(notifications.getSnapshot().entries[0].level, "success");
  assert.equal(
    notifications.getSnapshot().entries[0].sourceId,
    SYSTEM_UPDATES_NOTIFICATION_SOURCE_ID,
  );
  assert.deepEqual(notifications.getSnapshot().entries[0].presentation, {
    id: "system-updates.applied",
    values: { deliveryNumber: 12 },
  });
  assert.deepEqual(notifications.getSnapshot().entries[0].destination, {
    appId: "system",
    target: "updates",
  });

  notifications.setDoNotDisturb(true);
  updates.push(updateSnapshot({
    status: "running",
    attemptId: "attempt-3",
    bootRefreshRequired: true,
  }));
  assert.equal(notifications.getSnapshot().entries.length, 2);
  assert.equal(notifications.getSnapshot().unreadCount, 2);
  assert.equal(notifications.getSnapshot().doNotDisturb, true);
  assert.equal(notifications.getSnapshot().entries[0].title, "Atualização de base pendente");
  assert.deepEqual(notifications.getSnapshot().entries[0].presentation, {
    id: "system-updates.base-refresh-required",
    values: { deliveryNumber: 12 },
  });

  notifications.setSourceEnabled(SYSTEM_UPDATES_NOTIFICATION_SOURCE_ID, false);
  updates.push(updateSnapshot({
    status: "pull-error",
    attemptId: "attempt-4",
    bootRefreshRequired: true,
  }));
  assert.equal(
    notifications.getSnapshot().entries.length,
    2,
    "disabled update source must not create new history",
  );

  notifications.setSourceEnabled(SYSTEM_UPDATES_NOTIFICATION_SOURCE_ID, true);
  updates.push(updateSnapshot({ status: "rolled-back", attemptId: "attempt-5" }));
  assert.equal(notifications.getSnapshot().entries.length, 3);
  assert.equal(notifications.getSnapshot().entries[0].level, "warning");

  bridge.destroy();
  updates.push(updateSnapshot({ status: "rejected", attemptId: "attempt-6" }));
  assert.equal(notifications.getSnapshot().entries.length, 3, "destroyed bridge must unsubscribe");
});

test("a throwing notification subscriber breaks neither publish nor other subscribers", () => {
  const runtime = createNotificationsRuntime({ now: () => 1000 });
  const seen = [];
  runtime.subscribe(() => { throw new Error("broken subscriber"); });
  runtime.subscribe((snapshot) => seen.push(snapshot.entries.length));
  const entry = runtime.publish(draft());
  assert.ok(entry.id);
  assert.deepEqual(seen, [1]);
  assert.equal(runtime.getSnapshot().entries.length, 1);
});

test("a newer applied update replaces the unread older one, and nothing else", () => {
  let clock = 1;
  const center = createNotificationsRuntime({ now: () => clock++ });
  const applied = (deliveryNumber) => ({
    sourceId: "system-updates", level: "success", title: "Atualização aplicada", message: `Entrega ${deliveryNumber}`,
    presentation: { id: "system-updates.applied", values: { deliveryNumber } }, destination: { appId: "system", target: "updates" },
  });
  center.publish({ sourceId: "owner-reminder", level: "info", title: "Lembrete", message: "Testar o pendrive" });
  for (const number of [1, 2, 3]) center.publish(applied(number));
  assert.deepEqual(center.getSnapshot().entries.map(({ message }) => message), ["Entrega 3", "Testar o pendrive"]);
});
