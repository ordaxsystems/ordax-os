import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import test from "node:test";

import {
  LOCAL_SESSION_ENGLISH_MESSAGES,
  LOCAL_SESSION_SOURCE_MESSAGES,
} from "../system/services/i18n/catalog/local-session.mjs";
import {
  NETWORK_ENGLISH_MESSAGES,
  NETWORK_SOURCE_MESSAGES,
} from "../system/services/i18n/catalog/network.mjs";
import {
  SYSTEM_ENGLISH_MESSAGES,
  SYSTEM_SOURCE_MESSAGES,
} from "../system/services/i18n/catalog/system.mjs";
import {
  SURFACE_BOOT_ENGLISH_MESSAGES,
  SURFACE_BOOT_FRENCH_MESSAGES,
  SURFACE_BOOT_GERMAN_MESSAGES,
  SURFACE_BOOT_SOURCE_MESSAGES,
  SURFACE_BOOT_SPANISH_MESSAGES,
} from "../system/services/i18n/catalog/boot.mjs";

const read = (path) => readFileSync(new URL(`../${path}`, import.meta.url), "utf8");

function assertPair(source, english, keys) {
  for (const key of keys) {
    assert.equal(typeof source[key], "string", `pt-BR missing ${key}`);
    assert.ok(source[key].length > 0, `pt-BR empty ${key}`);
    assert.equal(typeof english[key], "string", `en-US missing ${key}`);
    assert.ok(english[key].length > 0, `en-US empty ${key}`);
    assert.notEqual(source[key], english[key], `untranslated ${key}`);
  }
}

test("lock recovery and rfkill texts live in catalogs, not UI code", () => {
  assertPair(LOCAL_SESSION_SOURCE_MESSAGES, LOCAL_SESSION_ENGLISH_MESSAGES, [
    "localSession.lock.recoveryHint",
  ]);
  assertPair(NETWORK_SOURCE_MESSAGES, NETWORK_ENGLISH_MESSAGES, [
    "network.quick.rfkillBlocked",
  ]);
  const lock = read("system/surface/ui/local-session-lock.mjs");
  assert.match(lock, /t\("localSession\.lock\.recoveryHint"\)/);
  assert.doesNotMatch(lock, /Esqueceu o PIN/);
  const panel = read("system/surface/ui/network-quick-panel.mjs");
  assert.match(panel, /t\("network\.quick\.rfkillBlocked"\)/);
  assert.doesNotMatch(panel, /chave física do Wi-Fi/);
});

test("baseResolution texts live in the system catalog", () => {
  assertPair(SYSTEM_SOURCE_MESSAGES, SYSTEM_ENGLISH_MESSAGES, [
    "system.updates.fact.baseResolution",
    "system.updates.baseResolution.reason.exactCommitPublished",
    "system.updates.baseResolution.reason.exactCommitCached",
    "system.updates.baseResolution.reason.compatibleAncestor",
    "system.updates.baseResolution.reason.newerPublished",
    "system.updates.baseResolution.reason.latestPublished",
    "system.updates.baseResolution.reason.waiting",
    "system.updates.baseResolution.reason.resolved",
    "system.updates.baseResolution.waitingAge",
    "system.updates.baseResolution.age.underTwoMinutes",
    "system.updates.baseResolution.age.minutes",
    "system.updates.baseResolution.age.hours",
    "system.updates.baseResolution.age.days",
  ]);
  const overview = read("system/surface/ui/system-overview-controls.mjs");
  assert.match(overview, /t\(`system\.updates\.fact\.\$\{id\}`\)/);
  assert.match(overview, /baseResolution/);
  assert.doesNotMatch(overview, /Base do sistema|Pedido aguardando|há menos de/);
});

test("splash stages are catalogued and shell mirrors every locale", () => {
  const keys = [
    "surface.boot.splash.findingSystem",
    "surface.boot.splash.preparingSystem",
    "surface.boot.splash.checkingGraphics",
    "surface.boot.splash.openingDesktop",
  ];
  assertPair(SURFACE_BOOT_SOURCE_MESSAGES, SURFACE_BOOT_ENGLISH_MESSAGES, keys);
  // The boot shell (initramfs/ordax-run) cannot load the JS catalog; it
  // reads the persisted locale from state and mirrors the catalog strings
  // for all five locales exactly so the two never drift.
  const catalogs = [
    SURFACE_BOOT_SOURCE_MESSAGES,
    SURFACE_BOOT_ENGLISH_MESSAGES,
    SURFACE_BOOT_SPANISH_MESSAGES,
    SURFACE_BOOT_GERMAN_MESSAGES,
    SURFACE_BOOT_FRENCH_MESSAGES,
  ];
  const init = read("bootstrap/initramfs/root/init");
  const run = read("bootstrap/dev-base/ordax-run");
  assert.match(init, /regional\.locale/);
  assert.match(run, /native-state\/preferences\.json/);
  for (const catalog of catalogs) {
    for (const key of keys) {
      assert.ok(init.includes(`splash "${catalog[key]}"`), `${key} init`);
    }
    assert.ok(
      run.includes(`splash "${catalog["surface.boot.splash.openingDesktop"]}"`),
      "openingDesktop run",
    );
  }
});
