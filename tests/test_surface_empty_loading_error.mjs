import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import test from "node:test";
import { SETTINGS_SOURCE_MESSAGES, SETTINGS_ENGLISH_MESSAGES } from "../system/services/i18n/catalog/settings.mjs";
import {
  SURFACE_SETTINGS_HOST_SPANISH_MESSAGES,
  SURFACE_SETTINGS_HOST_GERMAN_MESSAGES,
  SURFACE_SETTINGS_HOST_FRENCH_MESSAGES,
} from "../system/services/i18n/catalog/settings-host-locales.mjs";
import {
  SURFACE_SETTINGS_OPERATIONAL_SPANISH_MESSAGES,
  SURFACE_SETTINGS_OPERATIONAL_GERMAN_MESSAGES,
  SURFACE_SETTINGS_OPERATIONAL_FRENCH_MESSAGES,
} from "../system/services/i18n/catalog/settings-operational-locales.mjs";

// Loading, read failure and resolved-unavailable are distinct visual states.
// A panel fed by an async port must never render the first two as the third.
test("connector settings distinguish reading, read failure and unavailable", () => {
  const source = readFileSync(
    new URL("../system/surface/ui/settings-overview-controls.mjs", import.meta.url), "utf8");
  assert.match(source, /connectorReadFailed \? "settings\.connector\.readFailed"/);
  assert.match(source, /connectorSnapshot === null && connectorPort \? "settings\.connector\.reading"/);
  assert.doesNotMatch(source,
    /connectorReadFailed \? "settings\.connector\.unavailable" : "settings\.connector\.unavailable"/,
    "the identical-branch ternary that hid loading and failure must not return");
  const failedBlock = source.slice(source.indexOf("if (connectorReadFailed || ("));
  assert.match(failedBlock.slice(0, 400), /settingsConnectorRefresh/,
    "read failure offers the existing refresh path as retry");
});

test("display and connector state copy exists in all five locales", () => {
  const catalogs = [
    SETTINGS_SOURCE_MESSAGES, SETTINGS_ENGLISH_MESSAGES,
    SURFACE_SETTINGS_HOST_SPANISH_MESSAGES, SURFACE_SETTINGS_HOST_GERMAN_MESSAGES,
    SURFACE_SETTINGS_HOST_FRENCH_MESSAGES,
  ];
  for (const catalog of catalogs) {
    assert.equal(typeof catalog["settings.display.host.reading"], "string");
    assert.notEqual(catalog["settings.display.host.reading"],
      catalog["settings.display.host.nativeUnavailable"]);
  }
  const connectorCatalogs = [
    SETTINGS_SOURCE_MESSAGES, SETTINGS_ENGLISH_MESSAGES,
    SURFACE_SETTINGS_OPERATIONAL_SPANISH_MESSAGES,
    SURFACE_SETTINGS_OPERATIONAL_GERMAN_MESSAGES,
    SURFACE_SETTINGS_OPERATIONAL_FRENCH_MESSAGES,
  ];
  for (const catalog of connectorCatalogs) {
    for (const key of ["settings.connector.reading", "settings.connector.readFailed"]) {
      assert.equal(typeof catalog[key], "string", key);
      assert.notEqual(catalog[key], catalog["settings.connector.unavailable"], key);
    }
  }
});
