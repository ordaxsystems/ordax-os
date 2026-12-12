import assert from "node:assert/strict";
import test from "node:test";
import { readFile } from "node:fs/promises";

import { storeApp } from "../system/services/system-ui/store/app.mjs";
import { createStoreRequestSessionId, filterStoreEntries, lifecycleCandidateSignature, sortStoreEntries } from "../system/surface/ui/store-overview-controls.mjs";
import {
  APP_STORE_CATALOG_SCHEMA,
  createUnavailableAppStoreCatalogPort,
  validateAppStoreCatalogSnapshot,
} from "../system/contracts/app-store.mjs";

function entry(overrides = {}) {
  return {
    appId: "notes",
    title: "Notas",
    state: "available",
    installedVersion: null,
    availableVersion: "0.4.3",
    installable: true,
    updatable: false,
    removable: false,
    blockedReason: null,
    artifactIdentityVerified: true,
    provenanceVerified: true,
    ...overrides,
  };
}

function snapshot(value) {
  return {
    schema: APP_STORE_CATALOG_SCHEMA,
    state: "ready",
    entries: [value],
    reason: null,
    authority: "none",
  };
}

test("Store is a bundled structural presentation surface", () => {
  assert.equal(storeApp.id, "store");
  assert.equal(storeApp.component.id, "store");
  assert.equal(storeApp.component.releaseMode, "bundled");
  assert.equal(storeApp.component.owner, "system/services/system-ui/store");
  assert.equal(storeApp.panels[0].extensionId, "store-overview");
  assert.deepEqual(storeApp.requiredCapabilities, []);
});

test("Store catalog fails closed when signed catalog is unavailable", () => {
  const port = createUnavailableAppStoreCatalogPort();
  const value = port.getSnapshot();
  assert.equal(value.schema, APP_STORE_CATALOG_SCHEMA);
  assert.equal(value.state, "unavailable");
  assert.equal(value.reason, "signed-catalog-unavailable");
  assert.deepEqual(value.entries, []);
  assert.equal(value.authority, "none");
});

test("Store never marks an unverified candidate as installable or updatable", () => {
  assert.throws(
    () => validateAppStoreCatalogSnapshot(snapshot(entry({ provenanceVerified: false }))),
    /Installable App Store entry is semantically inconsistent/,
  );
  assert.throws(
    () => validateAppStoreCatalogSnapshot(snapshot(entry({
      state: "installed",
      installedVersion: "0.4.2",
      availableVersion: "0.4.3",
      installable: false,
      updatable: true,
      removable: true,
      provenanceVerified: false,
    }))),
    /Updatable App Store entry is semantically inconsistent/,
  );
});

test("Store models install, update and remove without granting lifecycle authority", () => {
  const install = validateAppStoreCatalogSnapshot(snapshot(entry())).entries[0];
  assert.equal(install.installable, true);

  const update = validateAppStoreCatalogSnapshot(snapshot(entry({
    state: "installed",
    installedVersion: "0.4.2",
    availableVersion: "0.4.3",
    installable: false,
    updatable: true,
    removable: true,
  }))).entries[0];
  assert.equal(update.updatable, true);
  assert.equal(update.removable, true);

  const removeOnly = validateAppStoreCatalogSnapshot(snapshot(entry({
    state: "installed",
    installedVersion: "0.4.3",
    availableVersion: null,
    installable: false,
    updatable: false,
    removable: true,
    artifactIdentityVerified: false,
    provenanceVerified: false,
  }))).entries[0];
  assert.equal(removeOnly.removable, true);
});

test("Store rejects downgrade/equal candidates and lifecycle contradictions", () => {
  assert.throws(
    () => validateAppStoreCatalogSnapshot(snapshot(entry({
      state: "installed",
      installedVersion: "0.4.3",
      availableVersion: "0.4.3",
      installable: false,
      updatable: true,
      removable: true,
    }))),
    /newer than installedVersion/,
  );
  assert.throws(
    () => validateAppStoreCatalogSnapshot(snapshot(entry({
      state: "updating",
      installedVersion: "0.4.2",
      installable: false,
      updatable: true,
      removable: false,
    }))),
    /In-flight App Store entry cannot expose/,
  );
  assert.throws(
    () => validateAppStoreCatalogSnapshot(snapshot(entry({
      state: "blocked",
      installable: false,
      artifactIdentityVerified: false,
      provenanceVerified: false,
    }))),
    /requires blockedReason/,
  );
  assert.throws(
    () => validateAppStoreCatalogSnapshot(snapshot(entry({
      state: "installing",
      availableVersion: null,
      installable: false,
      artifactIdentityVerified: false,
      provenanceVerified: false,
    }))),
    /requires a verified candidate/,
  );
  assert.throws(
    () => validateAppStoreCatalogSnapshot(snapshot(entry({
      state: "updating",
      installedVersion: "0.4.2",
      installable: false,
      updatable: false,
      removable: false,
      provenanceVerified: false,
    }))),
    /requires installed and verified candidate versions/,
  );
  assert.throws(
    () => validateAppStoreCatalogSnapshot(snapshot(entry({
      state: "staged",
      availableVersion: null,
      installable: false,
      artifactIdentityVerified: false,
      provenanceVerified: false,
    }))),
    /requires a verified candidate/,
  );
});

test("failed update retains installed version and may still be removable", () => {
  const retained = validateAppStoreCatalogSnapshot(snapshot(entry({
    state: "failed-retained",
    installedVersion: "0.4.2",
    availableVersion: null,
    installable: false,
    updatable: false,
    removable: true,
    artifactIdentityVerified: false,
    provenanceVerified: false,
  }))).entries[0];
  assert.equal(retained.installedVersion, "0.4.2");
  assert.equal(retained.removable, true);
});

test("Store controls request lifecycle operations but cannot import component lifecycle authority", async () => {
  const source = await readFile(
    new URL("../system/surface/ui/store-overview-controls.mjs", import.meta.url),
    "utf8",
  );
  assert.match(source, /app-lifecycle-request\.mjs/);
  assert.match(source, /APP_LIFECYCLE_REQUEST_SCHEMA/);
  assert.match(source, /requestLifecycle/);
  assert.match(source, /data-store-operation/);
  assert.match(source, /dataset\.storeAuthority/);
  assert.match(source, /reconcileAcceptedRequest/);
  assert.match(source, /phase: "accepted"/);
  assert.doesNotMatch(source, /services\/components/);
  assert.doesNotMatch(source, /runtime-component-channel/);
  assert.doesNotMatch(source, /promote\(/);
  assert.doesNotMatch(source, /rollback\(/);
  // Owner-local uninstall goes only through the injected owner port
  // (verified: false), never a lifecycle authority import/call.
  assert.doesNotMatch(source, /(?<!port\.)uninstall\(/);
});

test("Store catalog remains bounded and canonical", () => {
  assert.throws(
    () => validateAppStoreCatalogSnapshot(snapshot(entry({ title: "x".repeat(161) }))),
    /bounded canonical title/,
  );
  assert.throws(
    () => validateAppStoreCatalogSnapshot(snapshot(entry({ availableVersion: "latest" }))),
    /canonical component version/,
  );
  assert.throws(
    () => validateAppStoreCatalogSnapshot({
      schema: APP_STORE_CATALOG_SCHEMA,
      state: "ready",
      entries: Array.from({ length: 257 }, (_, index) => entry({
        appId: `app-${index}`,
        installable: false,
      })),
      reason: null,
      authority: "none",
    }),
    /bounded array/,
  );
});

test("Store discovery filters consume only canonical catalog entries", () => {
  const available = entry();
  const installed = entry({
    appId: "internet",
    title: "Internet",
    state: "installed",
    installedVersion: "0.3.0",
    availableVersion: null,
    installable: false,
    updatable: false,
    removable: true,
    artifactIdentityVerified: false,
    provenanceVerified: false,
  });
  const update = entry({
    appId: "studio",
    title: "OrdaX Studio",
    state: "installed",
    installedVersion: "0.5.0",
    availableVersion: "0.5.1",
    installable: false,
    updatable: true,
    removable: true,
  });
  const retained = entry({
    appId: "files",
    title: "Arquivos",
    state: "failed-retained",
    installedVersion: "0.2.0",
    availableVersion: null,
    installable: false,
    updatable: false,
    removable: true,
    artifactIdentityVerified: false,
    provenanceVerified: false,
  });
  const entries = validateAppStoreCatalogSnapshot({
    schema: APP_STORE_CATALOG_SCHEMA,
    state: "ready",
    entries: [available, installed, update, retained],
    reason: null,
    authority: "none",
  }).entries;

  assert.deepEqual(filterStoreEntries(entries).map((item) => item.appId), [
    "notes", "internet", "studio", "files",
  ]);
  assert.deepEqual(filterStoreEntries(entries, "installed").map((item) => item.appId), [
    "internet", "studio", "files",
  ]);
  assert.deepEqual(filterStoreEntries(entries, "updates").map((item) => item.appId), [
    "studio", "files",
  ]);
  assert.deepEqual(filterStoreEntries(entries, "discover", "  STUDIO ").map((item) => item.appId), [
    "studio",
  ]);
  assert.deepEqual(filterStoreEntries(entries, "installed", "notes"), []);
  // The versions printed on the card are searchable: installed and
  // available, alone or combined with the title, in any view.
  assert.deepEqual(filterStoreEntries(entries, "discover", "0.4.3").map((item) => item.appId), [
    "notes",
  ]);
  assert.deepEqual(filterStoreEntries(entries, "discover", "0.3.0").map((item) => item.appId), [
    "internet",
  ]);
  assert.deepEqual(filterStoreEntries(entries, "discover", "0.5.1").map((item) => item.appId), [
    "studio",
  ]);
  assert.deepEqual(filterStoreEntries(entries, "discover", "studio 0.5.1").map((item) => item.appId), [
    "studio",
  ]);
  assert.deepEqual(filterStoreEntries(entries, "installed", "0.2.0").map((item) => item.appId), [
    "files",
  ]);
  assert.deepEqual(filterStoreEntries(entries, "updates", "0.5.0").map((item) => item.appId), [
    "studio",
  ]);
  assert.deepEqual(filterStoreEntries(entries, "discover", "9.9.9"), []);
  assert.throws(() => filterStoreEntries(entries, "admin"), /Invalid Store presentation filter/);
});

test("Store discovery uses accessible interaction and localized metadata without granting authority", async () => {
  const source = await readFile(
    new URL("../system/surface/ui/store-overview-controls.mjs", import.meta.url), "utf8",
  );
  const styles = await readFile(
    new URL("../system/surface/ui/store.css", import.meta.url), "utf8",
  );
  const locale = await readFile(
    new URL("../system/services/i18n/catalog/store.mjs", import.meta.url), "utf8",
  );
  for (const marker of [
    "data-store-app-card", "data-store-search", "data-store-view",
    "data-store-details", "aria-label", "aria-pressed", "role",
    "filterStoreEntries", "entry.artifactIdentityVerified",
    "entry.provenanceVerified", "entry.blockedReason",
  ]) assert.ok(source.includes(marker), marker);
  assert.match(styles, /@container \(max-width: 800px\)/);
  assert.match(styles, /container-type: inline-size/);
  assert.match(styles, /ordax-store-removal-confirmation/);
  assert.match(styles, /var\(--ordax-accent/);
  assert.match(styles, /prefers-reduced-motion/);
  for (const key of [
    "store.navigation.discover", "store.navigation.installed",
    "store.navigation.updates", "store.search.placeholder",
    "store.details.permissionNote", "store.details.openFor",
    "store.details.notApplicable", "store.remove.confirmTitle",
    "store.remove.confirmDescription", "store.remove.confirmDescriptionOwnerLocal",
    "store.remove.confirmAction", "store.remove.cancel",
  ]) assert.equal(locale.split(`"${key}"`).length, 3, key + " must exist in both locales");
  assert.doesNotMatch(source, /fetch\(|localStorage|sessionStorage|innerHTML|new Worker/);
});


test("Store search normalizes accents without changing installability or catalog state", () => {
  const entries = validateAppStoreCatalogSnapshot({
    schema: APP_STORE_CATALOG_SCHEMA,
    state: "ready",
    entries: [
      entry({ appId: "audio", title: "Áudio" }),
      entry({ appId: "acoes", title: "Ações" }),
    ],
    reason: null,
    authority: "none",
  }).entries;
  assert.deepEqual(filterStoreEntries(entries, "discover", "audio").map((value) => value.appId), ["audio"]);
  assert.deepEqual(filterStoreEntries(entries, "discover", "AÇOES").map((value) => value.appId), ["acoes"]);
  assert.deepEqual(filterStoreEntries(entries, "updates", "audio"), []);
});

test("Store lifecycle controls confirm removal and survive synchronous as well as async delegate failures", async () => {
  const source = await readFile(
    new URL("../system/surface/ui/store-overview-controls.mjs", import.meta.url), "utf8",
  );
  assert.match(source, /removalConfirmationAppId = appId/);
  assert.match(source, /operation === "remove" && removalConfirmationAppId !== appId/);
  assert.match(source, /storeConfirmRemove/);
  assert.match(source, /storeCancelRemove/);
  // The delegate may only run while its request still belongs to the
  // exact signed catalog generation and the currently pending request.
  assert.match(source, /const isCurrentRequest = \(\) => !destroyed/);
  assert.match(source, /pendingRequest\?\.candidateSignature === candidateSignature/);
  assert.match(source, /sameLifecycleCandidate\(snapshot, appId, operation, candidateSignature\)/);
  assert.match(source, /pendingRequest\?\.requestId === request\.requestId/);
  assert.match(source, /Promise\.resolve\(\)\s*\.then\(\(\) => \{\s*if \(!isCurrentRequest\(\)\) return null;\s*return lifecycleRequests\.requestLifecycle\(request\);/);
  assert.match(source, /\.catch\(\(\) => \{\s*if \(!isCurrentRequest\(\)\) return;/);
  assert.match(source, /No authoritative outcome arrived; keep the pre-delegation receipt/);
  assert.match(source, /pendingRequest = null;\s*requestMessageId = "store\.request\."/);
  assert.match(source, /captureStoreControlFocus\(slot, slot\.ownerDocument\)/);
  assert.match(source, /restoreStoreControlFocus\(slot, previousControlFocus\)/);
  assert.match(source, /fallback\?\.focus\?\.\(\{ preventScroll: true \}\)/);
  assert.match(source, /root\.addEventListener\("keydown", onKeyDown\)/);
  assert.match(source, /root\.removeEventListener\("keydown", onKeyDown\)/);
  // Current Surface navigates details through the selected app identity
  // and revalidates it against the live Store snapshot before opening.
  // The retired previousAppId focus branch is not an authorization gate.
  assert.match(source, /const appId = detailButton\.dataset\.storeDetails/);
  assert.match(source, /snapshot\.entries\.some\(\(entry\) => entry\.appId === appId\)/);
  assert.match(source, /selectedAppId = appId/);
  assert.doesNotMatch(source, /Promise\.resolve\(lifecycleRequests\.requestLifecycle/);
});


test("Store lifecycle candidate signature binds the declared permissions", () => {
  const base = validateAppStoreCatalogSnapshot(snapshot(entry({
    permissions: ["network", "files.read"],
  }))).entries[0];
  const signature = lifecycleCandidateSignature(base, "install");
  // Same candidate, same permissions: the request stays valid.
  assert.equal(lifecycleCandidateSignature(base, "install"), signature);
  // Declaration order is presentation, not a different grant.
  const reordered = validateAppStoreCatalogSnapshot(snapshot(entry({
    permissions: ["files.read", "network"],
  }))).entries[0];
  assert.equal(lifecycleCandidateSignature(reordered, "install"), signature);
  // A refreshed catalog that expands the declared permissions for the
  // same version invalidates the pending/accepted request and its
  // retained retry identity: it must never proceed under the old list.
  const expanded = validateAppStoreCatalogSnapshot(snapshot(entry({
    permissions: ["network", "files.read", "camera"],
  }))).entries[0];
  assert.notEqual(lifecycleCandidateSignature(expanded, "install"), signature);
  const dropped = validateAppStoreCatalogSnapshot(snapshot(entry({
    permissions: ["network"],
  }))).entries[0];
  assert.notEqual(lifecycleCandidateSignature(dropped, "install"), signature);
  // No list declared (null) is a different statement from declaring none.
  const undeclared = validateAppStoreCatalogSnapshot(snapshot(entry())).entries[0];
  const declaredNone = validateAppStoreCatalogSnapshot(snapshot(entry({
    permissions: [],
  }))).entries[0];
  assert.notEqual(
    lifecycleCandidateSignature(undeclared, "install"),
    lifecycleCandidateSignature(declaredNone, "install"),
  );
  // Updates bind permissions too; removal never does — a permissions-only
  // refresh cannot strand taking an app away.
  const installed = validateAppStoreCatalogSnapshot(snapshot(entry({
    state: "installed",
    installedVersion: "0.4.3",
    availableVersion: "0.4.4",
    installable: false,
    updatable: true,
    removable: true,
    permissions: ["network"],
  }))).entries[0];
  const installedExpanded = validateAppStoreCatalogSnapshot(snapshot(entry({
    state: "installed",
    installedVersion: "0.4.3",
    availableVersion: "0.4.4",
    installable: false,
    updatable: true,
    removable: true,
    permissions: ["network", "camera"],
  }))).entries[0];
  assert.notEqual(
    lifecycleCandidateSignature(installed, "update"),
    lifecycleCandidateSignature(installedExpanded, "update"),
  );
  assert.equal(
    lifecycleCandidateSignature(installed, "remove"),
    lifecycleCandidateSignature(installedExpanded, "remove"),
  );
});

test("Store request identifiers never fall back to a collision-prone clock token", () => {
  assert.equal(createStoreRequestSessionId(null), null);
  assert.equal(createStoreRequestSessionId({}), null);
  assert.equal(createStoreRequestSessionId({ randomUUID() { return "not-a-uuid"; } }), null);
  const uuid = createStoreRequestSessionId({
    randomUUID() { return "550e8400-e29b-41d4-a716-446655440000"; },
  });
  assert.equal(uuid, "550e8400e29b41d4a716446655440000");
  const fallback = createStoreRequestSessionId({
    getRandomValues(value) {
      value.fill(0xab);
      return value;
    },
  });
  assert.equal(fallback, "ab".repeat(16));
  assert.equal(createStoreRequestSessionId({
    getRandomValues() { throw new Error("entropy-unavailable"); },
  }), null);
});

test("Store list sorting is deterministic, localized and does not mutate canonical inventory", () => {
  const records = [
    { title: "Notas 10", appId: "notes10" },
    { title: "Áudio", appId: "audio" },
    { title: "Notas 2", appId: "notes2" },
  ];
  const sorted = sortStoreEntries(records, "pt-BR");
  assert.deepEqual(sorted.map((item) => item.appId), ["audio", "notes2", "notes10"]);
  assert.deepEqual(records.map((item) => item.appId), ["notes10", "audio", "notes2"]);
});

test("Store presents validated platform rejection reason but cannot mint authority", async () => {
  const source = await readFile(
    new URL("../system/surface/ui/store-overview-controls.mjs", import.meta.url), "utf8",
  );
  const locales = await readFile(
    new URL("../system/services/i18n/catalog/store.mjs", import.meta.url), "utf8",
  );
  assert.match(source, /result\.state === "rejected" \? result\.reason : null/);
  assert.match(source, /t\("store.request.reason", \{ reason: requestReason \}\)/);
  assert.match(source, /requestSessionId === null/);
  assert.match(source, /sortStoreEntries\(snapshot\.entries, localization\.getLocale\(\)\)/);
  assert.equal(locales.split('"store.request.reason"').length, 3);
  assert.doesNotMatch(source, /Date\.now\(\)/);
  assert.doesNotMatch(source, /innerHTML/);
});


test("Store never reactivates a stale lifecycle request after catalog replacement or teardown", async () => {
  const source = await readFile(
    new URL("../system/surface/ui/store-overview-controls.mjs", import.meta.url),
    "utf8",
  );
  assert.match(source, /let catalogFingerprint = JSON\.stringify\(snapshot\)/);
  // The canonical Surface now fences the exact signed lifecycle candidate,
  // preserving requests when an unrelated catalog entry changes.
  assert.match(source, /const candidateSignature = lifecycleCandidateSignature\(entry, operation\)/);
  assert.match(source, /let pendingRequest = null;/);
  // Both catalog-change guards are equivalent: an inequality block and an
  // early return on equality. Keep the per-candidate cancellation checks below.
  assert.ok(
    source.includes("if (fingerprint !== catalogFingerprint) {")
      || source.includes("if (fingerprint === catalogFingerprint) return;"),
    "A catalog refresh must be guarded before reconciling lifecycle requests",
  );
  assert.match(source, /catalogFingerprint = fingerprint;/);
  assert.match(source, /pendingRequest !== null && !sameLifecycleCandidate\(verified/);
  assert.match(source, /pendingRequest = null;\s*requestMessageId = null;\s*requestReason = null;/);
  assert.match(source, /const isCurrentRequest = \(\) => !destroyed/);
  assert.match(source, /pendingRequest\?\.candidateSignature === candidateSignature/);
  assert.match(source, /sameLifecycleCandidate\(snapshot, appId, operation, candidateSignature\)/);
  assert.match(source, /pendingRequest\?\.requestId === request\.requestId/);
  assert.match(source, /if \(!isCurrentRequest\(\)\) return null;/);
  assert.match(source, /if \(!isCurrentRequest\(\)\) return;/);
  // An in-memory retry receipt is not another catalog or persisted grant.
  assert.match(source, /const uncertainRequestIds = new Map\(\)/);
  assert.match(source, /uncertainRequestIds\.set\(retryScope/);
  assert.match(source, /uncertainRequestIds\.delete\(scope\)/);
  assert.doesNotMatch(source, /localStorage|sessionStorage/);
});

test("Store Essentials is a view over existing verified entries, not a second catalog or installed claim", async () => {
  const items = validateAppStoreCatalogSnapshot({
    schema: APP_STORE_CATALOG_SCHEMA,
    state: "ready",
    entries: [
      entry({ appId: "notes", title: "Notas" }),
      entry({ appId: "calculator", title: "Calculadora", installable: false, state: "blocked", blockedReason: "runtime-module-read-unavailable" }),
      entry({ appId: "studio", title: "Studio" }),
    ],
    reason: null, authority: "none",
  }).entries;
  assert.deepEqual(filterStoreEntries(items, "essentials").map(item => item.appId), ["notes", "calculator"]);
  assert.deepEqual(filterStoreEntries(items, "essentials", "Calculadora").map(item => item.appId), ["calculator"]);
  const calculator = filterStoreEntries(items, "essentials").find(item => item.appId === "calculator");
  assert.equal(calculator.installable, false, "Essentials membership never bypasses Native lifecycle gates");
  const locale = await readFile(new URL("../system/services/i18n/catalog/store.mjs", import.meta.url), "utf8");
  for (const key of ["store.navigation.essentials", "store.section.essentials", "store.section.description.essentials"]) {
    assert.equal(locale.split('"' + key + '"').length, 3, key + " must exist in both locales");
  }
});

test("Store erase-data is explicit, confirmed, and reachable after uninstall", async () => {
  const { normalizeOwnerLocalInstallPort, ownerLocalStoreActionAvailable } =
    await import("../system/surface/ui/store-overview-controls.mjs");
  const port = normalizeOwnerLocalInstallPort({
    install: async () => {}, uninstall: async () => {}, eraseData: async () => {},
  });
  const gone = entry({ installedVersion: null });
  // Orphan partition after uninstall: erase stays available, remove does not.
  assert.equal(ownerLocalStoreActionAvailable(gone, "erase-data", port), true);
  assert.equal(ownerLocalStoreActionAvailable(gone, "remove", port), false);
  assert.throws(
    () => normalizeOwnerLocalInstallPort({ install: async () => {}, eraseData: "x" }),
    /erase app data port/);
  const source = await readFile(
    new URL("../system/surface/ui/store-overview-controls.mjs", import.meta.url), "utf8");
  for (const marker of [
    "data-store-erase-data", "data-store-confirm-erase-data",
    "data-store-cancel-erase-data", "store.eraseData.confirmDescription",
    'runOwnerLocal("erase-data"',
  ]) assert.ok(source.includes(marker), marker);
  const composition = await readFile(
    new URL("../system/composition/native/owner-direct.mjs", import.meta.url), "utf8");
  assert.ok(composition.includes("/__ordax/native/store-erase-app-data"));
  assert.ok(composition.includes("/__ordax/native/store-local-uninstall"));
});

test("Store details presentation metadata is optional and never invented", () => {
  const bare = validateAppStoreCatalogSnapshot(snapshot(entry())).entries[0];
  assert.equal(bare.description, null);
  assert.equal(bare.screenshots, null);
  assert.equal(bare.permissions, null);
  const rich = validateAppStoreCatalogSnapshot(snapshot(entry({
    description: "Notas locais.",
    screenshots: [{ url: "https://example.com/notas.png", alt: "Lista de notas" }],
    permissions: ["files.read", "notifications"],
  }))).entries[0];
  assert.equal(rich.description, "Notas locais.");
  assert.equal(rich.screenshots[0].alt, "Lista de notas");
  assert.deepEqual(rich.permissions, ["files.read", "notifications"]);
  const none = validateAppStoreCatalogSnapshot(snapshot(entry({ permissions: [] }))).entries[0];
  assert.deepEqual(none.permissions, []);
});

test("Store details metadata fails closed on unsafe or malformed values", () => {
  for (const bad of [
    { screenshots: [{ url: "http://example.com/a.png", alt: "A" }] },
    { screenshots: [{ url: "https://user:pass@example.com/a.png", alt: "A" }] },
    { screenshots: [{ url: "https://example.com/a.png", alt: "" }] },
    { screenshots: Array.from({ length: 9 }, () => ({ url: "https://e.com/a.png", alt: "A" })) },
    { permissions: ["Files.Read"] },
    { permissions: ["files.read", "files.read"] },
    { description: "x".repeat(1001) },
  ]) {
    assert.throws(() => validateAppStoreCatalogSnapshot(snapshot(entry(bad))));
  }
});

test("Store erase-data is explicit, confirmed, and reachable after uninstall", async () => {
  const { normalizeOwnerLocalInstallPort, ownerLocalStoreActionAvailable } =
    await import("../system/surface/ui/store-overview-controls.mjs");
  const port = normalizeOwnerLocalInstallPort({
    install: async () => {}, uninstall: async () => {}, eraseData: async () => {},
  });
  const gone = entry({ installedVersion: null });
  // Orphan partition after uninstall: erase stays available, remove does not.
  assert.equal(ownerLocalStoreActionAvailable(gone, "erase-data", port), true);
  assert.equal(ownerLocalStoreActionAvailable(gone, "remove", port), false);
  assert.throws(
    () => normalizeOwnerLocalInstallPort({ install: async () => {}, eraseData: "x" }),
    /erase app data port/);
  const source = await readFile(
    new URL("../system/surface/ui/store-overview-controls.mjs", import.meta.url), "utf8");
  for (const marker of [
    "data-store-erase-data", "data-store-confirm-erase-data",
    "data-store-cancel-erase-data", "store.eraseData.confirmDescription",
    'runOwnerLocal("erase-data"',
  ]) assert.ok(source.includes(marker), marker);
  const composition = await readFile(
    new URL("../system/composition/native/owner-direct.mjs", import.meta.url), "utf8");
  assert.ok(composition.includes("/__ordax/native/store-erase-app-data"));
  assert.ok(composition.includes("/__ordax/native/store-local-uninstall"));
});
