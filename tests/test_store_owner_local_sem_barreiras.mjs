import assert from "node:assert/strict";
import test from "node:test";
import { readFile } from "node:fs/promises";

import {
  filterStoreEntries,
  normalizeOwnerLocalInstallPort,
  ownerLocalStoreActionAvailable,
} from "../system/surface/ui/store-overview-controls.mjs";
import {
  VERIFIED_APP_STORE_CATALOG_PORT_SCHEMA,
  VERIFIED_APP_STORE_CATALOG_SCHEMA,
} from "../system/contracts/verified-app-store-catalog.mjs";
import { VERIFIED_COMPONENT_PACKAGE_SOURCE_SCHEMA } from "../system/contracts/verified-component-package-source.mjs";
import { createVerifiedAppStoreProjection } from "../system/services/apps/verified-store-projection.mjs";

const read = (path) => readFile(new URL(path, import.meta.url), "utf8");

function entry(overrides = {}) {
  return {
    appId: "calculator",
    title: "calculator",
    state: "blocked",
    installedVersion: null,
    availableVersion: null,
    installable: false,
    updatable: false,
    removable: false,
    blockedReason: "runtime-module-read-unavailable",
    artifactIdentityVerified: false,
    provenanceVerified: false,
    ...overrides,
  };
}

test("owner-local port accepts function or {install, uninstall} and rejects junk", () => {
  assert.equal(normalizeOwnerLocalInstallPort(null), null);
  const fn = () => {};
  assert.deepEqual(normalizeOwnerLocalInstallPort(fn), { install: fn, uninstall: null });
  const port = normalizeOwnerLocalInstallPort({ install: fn, uninstall: fn });
  assert.equal(typeof port.install, "function");
  assert.equal(typeof port.uninstall, "function");
  assert.throws(() => normalizeOwnerLocalInstallPort({}), /must be a function/);
  assert.throws(
    () => normalizeOwnerLocalInstallPort({ install: fn, uninstall: "x" }),
    /uninstall port must be a function/,
  );
});

test("blocked/offline entry installs owner-local; structural never; remove needs uninstall port", () => {
  const owner = normalizeOwnerLocalInstallPort({ install: () => {}, uninstall: () => {} });
  // Blocked by probation/module-read/catalog: catalog is suggestion, not gate.
  assert.equal(ownerLocalStoreActionAvailable(entry(), "install", owner), true);
  assert.equal(ownerLocalStoreActionAvailable(
    entry({ blockedReason: "verified-catalog-unavailable" }), "install", owner), true);
  // Already installed: no reinstall-as-install; remove is the clear action.
  const installed = entry({ state: "installed", installedVersion: "0.4.3", blockedReason: null });
  assert.equal(ownerLocalStoreActionAvailable(installed, "install", owner), false);
  assert.equal(ownerLocalStoreActionAvailable(installed, "remove", owner), true);
  // Without an uninstall port, remove is not invented.
  const installOnly = normalizeOwnerLocalInstallPort(() => {});
  assert.equal(ownerLocalStoreActionAvailable(installed, "remove", installOnly), false);
  // Structural apps brick the tool itself: the only exclusion.
  for (const appId of ["store", "system", "settings", "account"]) {
    assert.equal(ownerLocalStoreActionAvailable(
      entry({ appId, state: "installed", installedVersion: "0.1.0" }), "remove", owner), false);
    assert.equal(ownerLocalStoreActionAvailable(entry({ appId }), "install", owner), false);
  }
  // Public distribution (no owner port): nothing owner-local.
  assert.equal(ownerLocalStoreActionAvailable(entry(), "install", null), false);
});

test("store search/filter finds blocked and offline entries by state and reason", () => {
  const entries = [
    entry(),
    entry({ appId: "notes", title: "Notas", state: "installed", installedVersion: "0.4.3", blockedReason: null, removable: true }),
    entry({ appId: "clock", title: "clock", blockedReason: "verified-catalog-unavailable" }),
  ];
  assert.deepEqual(
    filterStoreEntries(entries, "discover", "verified-catalog").map((e) => e.appId),
    ["clock"],
  );
  assert.deepEqual(
    filterStoreEntries(entries, "discover", "blocked").map((e) => e.appId),
    ["calculator", "clock"],
  );
  assert.deepEqual(
    filterStoreEntries(entries, "installed", "").map((e) => e.appId),
    ["notes"],
  );
});

function unavailableCatalogPort() {
  const snapshot = {
    schema: VERIFIED_APP_STORE_CATALOG_SCHEMA,
    state: "unavailable",
    sequence: null,
    catalogSha256: null,
    source: null,
    trust: null,
    entries: [],
    reason: "catalog-offline",
    authority: "none",
  };
  return Object.freeze({
    schema: VERIFIED_APP_STORE_CATALOG_PORT_SCHEMA,
    authority: "none",
    getSnapshot: () => snapshot,
    subscribe: () => () => {},
  });
}

const source = Object.freeze({
  schema: VERIFIED_COMPONENT_PACKAGE_SOURCE_SCHEMA,
  metadataUrl: (appId, state) => `https://store.test/meta?component=${appId}&state=${state}`,
  fileUrl() { throw new Error("must not read package files"); },
});

function metadata(appId, slot) {
  return {
    componentId: appId,
    state: "current",
    source: slot ? "slot" : "absent",
    revision: 4,
    version: slot ? "0.4.3" : null,
    sourceCommit: slot ? "b".repeat(40) : null,
    entrypoint: slot ? `system/apps/${appId}/src/runtime.mjs` : null,
    pendingHealth: null,
  };
}

test("offline catalog: installed stays visible/removable, absent blocked unverified, nothing installable", async () => {
  const projection = createVerifiedAppStoreProjection({
    verifiedCatalogPort: unavailableCatalogPort(),
    componentSource: source,
    fetchImpl: async (url) => {
      const appId = new URL(url).searchParams.get("component");
      return { ok: true, status: 200, json: async () => metadata(appId, appId === "notes") };
    },
  });
  await projection.refresh();
  const snapshot = projection.port.getSnapshot();
  assert.equal(snapshot.state, "ready");
  assert.equal(snapshot.authority, "none");
  const notes = snapshot.entries.find((e) => e.appId === "notes");
  assert.equal(notes.state, "installed");
  assert.equal(notes.installedVersion, "0.4.3");
  assert.equal(notes.removable, true);
  assert.equal(notes.artifactIdentityVerified, false);
  assert.equal(notes.provenanceVerified, false);
  const calculator = snapshot.entries.find((e) => e.appId === "calculator");
  assert.equal(calculator.state, "blocked");
  assert.equal(calculator.blockedReason, "verified-catalog-unavailable");
  assert.equal(snapshot.entries.some((e) => e.installable || e.updatable), false);
  projection.destroy();
});

test("offline catalog with no local metadata at all stays honestly unavailable", async () => {
  const projection = createVerifiedAppStoreProjection({
    verifiedCatalogPort: unavailableCatalogPort(),
    componentSource: source,
    fetchImpl: async () => { throw new Error("host down"); },
  });
  await projection.refresh();
  assert.equal(projection.port.getSnapshot().state, "unavailable");
  assert.deepEqual(projection.port.getSnapshot().entries, []);
  projection.destroy();
});

test("store experience forwards owner-local port; owner actions are never silent", async () => {
  const experience = await read("../system/surface/ui/store-experience.mjs");
  assert.match(experience, /ownerLocalInstallPort = null/);
  assert.match(experience, /ownerLocalInstallPort\);/);
  const controls = await read("../system/surface/ui/store-overview-controls.mjs");
  // No silent owner install/uninstall: feedback carries verified: false.
  assert.doesNotMatch(controls, /ownerLocal\w*\(\{[^}]*\}\)\)\.catch\(\(\) => \{\}\)/s);
  assert.match(controls, /data-store-local-status|dataset\.storeLocalStatus/);
  // Labels live in the store catalog (all locales); pt-BR keeps the
  // explicit verified: false wording, never a silent owner action.
  assert.match(controls, /"store\.ownerLocal\.installAction"/);
  assert.match(controls, /"store\.ownerLocal\.removeAction"/);
  assert.match(controls, /"store\.ownerLocal\.unverifiedNote"/);
  const storeCatalog = await read("../system/services/i18n/catalog/store.mjs");
  assert.match(storeCatalog, /Instalar local \(verified: false\)/);
  assert.match(storeCatalog, /Desinstalar local \(verified: false\)/);
  assert.match(controls, /\["discover", "installed"\]\.includes\(activeView\)/);
});
