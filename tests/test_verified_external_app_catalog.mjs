import assert from "node:assert/strict";
import test from "node:test";
import { discoverVerifiedExternalApplications, classifyLocalInstallSource } from "../system/services/apps/verified-external-app-catalog.mjs";
import { defineExternalFirstPartyApp } from "../system/apps/external-app-definition.mjs";

const SHA = "7".repeat(40);
const META = Object.freeze({
  componentId: "notes", state: "current", source: "slot",
  revision: 4, version: "0.5.0", sourceCommit: SHA,
  entrypoint: "system/apps/notes/src/runtime.mjs", pendingHealth: null,
});
const COMPONENT = Object.freeze({
  schema: "ordax.component-manifest/1", id: "notes", title: "Notas",
  kind: "app", version: "0.5.0", releaseMode: "component-slot",
  criticality: "optional", failureDomain: "app", restartScope: "component",
  healthMode: "runtime", owner: "ordaxsystems/ordax-apps", dependencies: [],
});
const PRESENTATION = Object.freeze({
  schema: "ordax.app-presentation-manifest/1",
  appId: "notes", appVersion: "0.5.0", authority: "none",
  sourceLocale: "pt-BR", description: "Notas verificadas",
  monogram: "NT", singleton: true,
  translations: { "en-US": { title: "Notes", description: "Verified notes" } },
});
const ASSOCIATIONS = Object.freeze({
  schema: "ordax.file-association-manifest/1",
  appId: "notes", appVersion: "0.5.0", authority: "none",
  role: "viewer", extensions: ["md", "txt"],
});

function fixture({ metadata = META, component = COMPONENT,
                   presentation = PRESENTATION, association = ASSOCIATIONS } = {}) {
  const calls = [];
  const source = Object.freeze({
    schema: "ordax.verified-component-package-source/1",
    metadataUrl(appId, state) {
      assert.equal(state, "current");
      return `http://127.0.0.1:4190/__ordax/native/component-runtime?component=${appId}&state=${state}`;
    },
    fileUrl({ componentId, state, resolution, path }) {
      assert.equal(componentId, "notes");
      assert.equal(state, "current");
      assert.equal(resolution.version, "0.5.0");
      return `http://127.0.0.1:4190/__ordax/native/component-module/notes/current/0.5.0/${SHA}/${path}`;
    },
  });
  const fetchImpl = async (url, options) => {
    calls.push({ url, options });
    if (url.includes("component-runtime?")) return reply(
      typeof metadata === "function" ? metadata() : metadata
    );
    if (url.endsWith("/app.json")) return reply(component);
    if (url.endsWith("/presentation/manifest.json")) return reply(presentation, presentation === null ? 404 : 200);
    if (url.endsWith("/associations/manifest.json")) return reply(association, association === null ? 404 : 200);
    throw new Error("Untrusted file request");
  };
  return { source, fetchImpl, calls };
}
function reply(value, status = 200) {
  return { status, ok: status === 200, async json() { return value; } };
}

test("verified current-slot presentation and association preserve exact owner and version", async () => {
  const t = fixture();
  const entries = await discoverVerifiedExternalApplications({
    source: t.source, fetchImpl: t.fetchImpl, appIds: ["notes"],
    onError(error) { throw error; },
  });
  assert.equal(entries.length, 1);
  const app = defineExternalFirstPartyApp(entries[0].component, entries[0].presentation);
  assert.equal(app.id, "notes");
  assert.equal(app.panels[0].kind, "extension");
  assert.equal(entries[0].component.owner, "ordaxsystems/ordax-apps");
  assert.deepEqual(entries[0].association.extensions, ["md", "txt"]);
  assert.ok(Object.isFrozen(entries));
  assert.equal(t.calls.length, 5);
  for (const call of t.calls) {
    assert.equal(call.options.method, "GET");
    assert.equal(call.options.cache, "no-store");
    assert.equal(call.options.credentials, "same-origin");
    assert.equal(call.options.redirect, "error");
  }
});

test("missing optional presentation disables discoverability and absent file associations do not grant Files", async () => {
  const absent = fixture({ presentation: null });
  assert.deepEqual(await discoverVerifiedExternalApplications({
    source: absent.source, fetchImpl: absent.fetchImpl, appIds: ["notes"],
  }), []);
  const noFiles = fixture({ association: null });
  const entries = await discoverVerifiedExternalApplications({
    source: noFiles.source, fetchImpl: noFiles.fetchImpl, appIds: ["notes"],
    onError(error) { throw error; },
  });
  assert.equal(entries.length, 1);
  assert.equal(entries[0].association, null);
});

test("identity, owner, manifest and metadata drift fail closed without runtime execution", async () => {
  for (const options of [
    { metadata: { ...META, version: "9.9.9" } },
    { metadata: { ...META, entrypoint: "system/apps/files/src/runtime.mjs" } },
    { component: { ...COMPONENT, owner: "attacker/repository" } },
    { component: { ...COMPONENT, version: "0.6.0" } },
    { presentation: { ...PRESENTATION, authority: "system" } },
    { association: { ...ASSOCIATIONS, appVersion: "9.9.9" } },
  ]) {
    const t = fixture(options);
    const errors = [];
    const entries = await discoverVerifiedExternalApplications({
      source: t.source, fetchImpl: t.fetchImpl, appIds: ["notes"],
      onError(error, id) { errors.push({ error, id }); },
    });
    assert.deepEqual(entries, []);
    assert.equal(errors.length, 1);
    assert.equal(errors[0].id, "notes");
  }
});

test("only canonical external IDs can be discovered and package-source is read-only", async () => {
  const t = fixture();
  await assert.rejects(() => discoverVerifiedExternalApplications({
    source: t.source, fetchImpl: t.fetchImpl, appIds: ["unknown-app"],
  }), /canonical package policy/);
  await assert.rejects(() => discoverVerifiedExternalApplications({
    source: { ...t.source, install() {} }, fetchImpl: t.fetchImpl, appIds: ["notes"],
  }), /must not expose install/);
  // Calendar is a known Store id but cannot be imported by the Native
  // component-module broker until the canonical module-read policy allows it.
  assert.deepEqual(await discoverVerifiedExternalApplications({
    source: t.source, fetchImpl: t.fetchImpl, appIds: ["calendar"],
  }), []);
  assert.equal(t.calls.length, 0);
  assert.equal(t.calls.length, 0);
});

test("moving the current activation while manifest files load hides stale external apps", async () => {
  let reads = 0;
  const t = fixture({ metadata: () => {
    reads += 1;
    return reads === 1 ? META : { ...META, revision: 5 };
  } });
  const errors = [];
  const apps = await discoverVerifiedExternalApplications({
    source: t.source, fetchImpl: t.fetchImpl, appIds: ["notes"],
    onError(error) { errors.push(error.message); },
  });
  assert.deepEqual(apps, []);
  assert.equal(reads, 2);
  assert.match(errors[0], /activation changed during discovery/);
});

test("a component that disappears during discovery cannot enter the Surface catalog", async () => {
  let reads = 0;
  const t = fixture({ metadata: () => {
    reads += 1;
    return reads === 1 ? META : {
      ...META, source: "absent", version: null, sourceCommit: null, entrypoint: null,
    };
  } });
  const entries = await discoverVerifiedExternalApplications({
    source: t.source, fetchImpl: t.fetchImpl, appIds: ["notes"],
  });
  assert.deepEqual(entries, []);
});

test("Native app discovery has a bounded deadline even if host fetch never resolves", async () => {
  const t = fixture();
  let aborted = false;
  const errors = [];
  const entries = await discoverVerifiedExternalApplications({
    source: t.source,
    fetchImpl: async (_, request) => {
      return new Promise(() => {
        request.signal.addEventListener("abort", () => { aborted = true; }, { once: true });
      });
    },
    appIds: ["notes"],
    deadlineMs: 100,
    onError(error, id) { errors.push({ error, id }); },
  });
  assert.deepEqual(entries, []);
  assert.equal(aborted, true);
  assert.equal(errors.length, 1);
  assert.equal(errors[0].id, "notes");
  assert.match(errors[0].error.message, /deadline exceeded/);
});

test("a hung slot does not discard the apps verified before the deadline", async () => {
  const SHARED = "7".repeat(40);
  const metaFor = (id) => ({
    componentId: id, state: "current", source: "slot",
    revision: 4, version: "0.5.0", sourceCommit: SHARED,
    entrypoint: `system/apps/${id}/src/runtime.mjs`, pendingHealth: null,
  });
  const componentFor = (id) => ({
    schema: "ordax.component-manifest/1", id, title: id,
    kind: "app", version: "0.5.0", releaseMode: "component-slot",
    criticality: "optional", failureDomain: "app", restartScope: "component",
    healthMode: "runtime", owner: "ordaxsystems/ordax-apps", dependencies: [],
  });
  const presentationFor = (id) => ({
    schema: "ordax.app-presentation-manifest/1",
    appId: id, appVersion: "0.5.0", authority: "none",
    sourceLocale: "pt-BR", description: "Verificado",
    monogram: "NT", singleton: true, translations: {},
  });
  const reply = (value, status = 200) => ({
    status, ok: status === 200, async json() { return value; },
  });
  const source = Object.freeze({
    schema: "ordax.verified-component-package-source/1",
    metadataUrl(appId, state) {
      return `http://127.0.0.1:4190/__ordax/native/component-runtime?component=${appId}&state=${state}`;
    },
    fileUrl({ path }) {
      return `http://127.0.0.1:4190/__ordax/native/component-module/${path}`;
    },
  });
  const fetchImpl = (url, options) => {
    if (url.includes("component=calculator")) {
      return new Promise((_, reject) => {
        options.signal.addEventListener(
          "abort", () => reject(new Error("fetch aborted")), { once: true },
        );
      });
    }
    const id = url.includes("/notes/") || url.includes("component=notes") ? "notes" : "calculator";
    if (url.includes("component-runtime?")) return Promise.resolve(reply(metaFor(id)));
    if (url.endsWith("/app.json")) return Promise.resolve(reply(componentFor(id)));
    if (url.endsWith("/presentation/manifest.json")) return Promise.resolve(reply(presentationFor(id)));
    if (url.endsWith("/associations/manifest.json")) return Promise.resolve(reply(null, 404));
    throw new Error("Untrusted file request");
  };
  const errors = [];
  const entries = await discoverVerifiedExternalApplications({
    source, fetchImpl, appIds: ["notes", "calculator"], deadlineMs: 200,
    onError(error, id) { errors.push({ error, id }); },
  });
  assert.deepEqual(entries.map((entry) => entry.component.id), ["notes"]);
  assert.equal(errors.length, 1);
  assert.equal(errors[0].id, "calculator");
  assert.match(errors[0].error.message, /deadline exceeded/);
});

test("invalid discovery deadline is rejected before any privileged read", async () => {
  const t = fixture();
  await assert.rejects(() => discoverVerifiedExternalApplications({
    source: t.source, fetchImpl: t.fetchImpl, appIds: ["notes"], deadlineMs: 0,
  }), /discovery deadline/);
  assert.equal(t.calls.length, 0);
});

test("verified catalog is a suggestion: local path/URL installs with warning", () => {
  assert.equal(classifyLocalInstallSource("/home/owner/app").kind, "local-path");
  const url = classifyLocalInstallSource("https://example.com/app.zip");
  assert.equal(url.kind, "local-url");
  assert.equal(url.verified, false);
  assert.match(url.warning, /sem verificação/);
  assert.throws(() => classifyLocalInstallSource("  "), /non-empty/);
});
