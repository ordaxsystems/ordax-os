import test from "node:test";
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";

import { createNotificationsRuntime } from "../system/services/notifications/runtime.mjs";
import { SYSTEM_UPDATES_NOTIFICATION_SOURCE_ID } from "../system/services/notifications/catalog.mjs";

const read = (path) => readFileSync(new URL(`../${path}`, import.meta.url), "utf8");

test("notification policy setters are idempotent in both directions", () => {
  const runtime = createNotificationsRuntime({ now: () => 1000 });
  runtime.setSourceEnabled(SYSTEM_UPDATES_NOTIFICATION_SOURCE_ID, false);
  // Disabling an already disabled source used to throw a duplicate-source
  // TypeError, unlike every other policy setter.
  runtime.setSourceEnabled(SYSTEM_UPDATES_NOTIFICATION_SOURCE_ID, false);
  assert.deepEqual(runtime.getSnapshot().disabledSources, [
    SYSTEM_UPDATES_NOTIFICATION_SOURCE_ID,
  ]);
  runtime.setSourceEnabled(SYSTEM_UPDATES_NOTIFICATION_SOURCE_ID, true);
  runtime.setSourceEnabled(SYSTEM_UPDATES_NOTIFICATION_SOURCE_ID, true);
  assert.deepEqual(runtime.getSnapshot().disabledSources, []);
  runtime.setDoNotDisturb(true);
  runtime.setDoNotDisturb(true);
  assert.equal(runtime.getSnapshot().doNotDisturb, true);
});

test("settings notification toggles name what they flip", () => {
  const controls = read("system/surface/ui/settings-overview-controls.mjs");
  // Visible labels are bare Enable/Disable shared by the Do Not Disturb row
  // and every source row; each toggle's accessible name must name its target.
  assert.match(controls, /"notifications\.dnd\.disable"/);
  assert.match(controls, /"notifications\.dnd\.enable"/);
  assert.match(controls, /"settings\.notifications\.source\.disable"/);
  assert.match(controls, /"settings\.notifications\.source\.enable"/);
  const dndBlock = controls.slice(controls.indexOf("dndButton.dataset.settingsNotificationDnd"));
  assert.match(dndBlock.slice(0, 600), /setAttribute\(\s*"aria-label"/);
  const sourceBlock = controls.slice(
    controls.indexOf("action.dataset.settingsNotificationSource = source.id"),
  );
  assert.match(sourceBlock.slice(0, 600), /setAttribute\(\s*"aria-label"/);
});

test("source toggle names exist in all five locales", () => {
  const catalogs = [
    read("system/services/i18n/catalog/settings.mjs"),
    read("system/services/i18n/catalog/settings-operational-locales.mjs"),
  ].join("\n");
  for (const key of [
    "settings.notifications.source.enable",
    "settings.notifications.source.disable",
  ]) {
    const occurrences = catalogs.split(`"${key}"`).length - 1;
    assert.equal(occurrences, 5, `${key} must exist once per locale`);
  }
  assert.match(catalogs, /settings\.notifications\.source\.disable": "[^"]*\{source\}/);
});
