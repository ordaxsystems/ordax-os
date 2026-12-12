import assert from "node:assert/strict";
import test from "node:test";
import { readFileSync } from "node:fs";
import {
  EXTERNAL_FIRST_PARTY_COMPONENT_IDS,
  hasNativeExternalFirstPartyProbation,
} from "../system/services/apps/external-first-party-policy.mjs";

import {
  APP_LIFECYCLE_DELEGATE_SCHEMA,
} from "../system/services/apps/store-lifecycle-request-service.mjs";
import {
  createNativeAppLifecycleDelegate,
} from "../system/adapters/native/app-lifecycle-delegate.mjs";
import { createNativeHostWindow } from "./support/native-host-window.mjs";

const COMMIT = "a".repeat(40);

test("Native Store probation eligibility is generated from the canonical OS policy", () => {
  const policy = JSON.parse(readFileSync(
    new URL("../docs/contracts/runtime-component-package.json", import.meta.url),
    "utf8",
  ));
  const expected = new Set(policy.runtime_health_bridge_supported_components);
  for (const appId of EXTERNAL_FIRST_PARTY_COMPONENT_IDS) {
    assert.equal(
      hasNativeExternalFirstPartyProbation(appId),
      expected.has(appId),
      appId,
    );
  }
  assert.equal(hasNativeExternalFirstPartyProbation("network"), false);
  assert.equal(hasNativeExternalFirstPartyProbation("studio"), false);
});


function artifact(name, char) {
  return { name, sha256: char.repeat(64), size: 123 };
}

function plan(operation = "install") {
  return {
    schema: "ordax.app-lifecycle-plan/2",
    request: {
      schema: "ordax.app-lifecycle-request/1",
      requestId: `store:${operation}:notes:native-test`,
      appId: "notes",
      operation,
      source: "store",
      authority: "none",
    },
    catalogSequence: 9,
    catalogSha256: "f".repeat(64),
    catalogSourceCommit: COMMIT,
    expectedActivation: operation === "install"
      ? { source: "absent", revision: 0, version: null, sourceCommit: null }
      : { source: "slot", revision: 12, version: operation === "update" ? "0.4.2" : "0.4.3", sourceCommit: COMMIT },
    candidate: operation === "remove" ? null : {
      appId: "notes",
      version: "0.4.3",
      sourceCommit: COMMIT,
      artifacts: {
        package: artifact("notes.zip", "b"),
        release: artifact("notes.release.json", "c"),
        compatibility: artifact("notes.compatibility.json", "d"),
        componentEnvelope: artifact("notes.runtime-component-envelope.json", "e"),
      },
    },
    authority: "none",
  };
}

function acceptedFor(value) {
  return {
    schema: "ordax.app-lifecycle-request-result/1",
    requestId: value.request.requestId,
    appId: value.request.appId,
    operation: value.request.operation,
    source: value.request.source,
    state: "accepted",
    reason: null,
    authority: "none",
  };
}

function response(payload, { ok = true, status = 200 } = {}) {
  return {
    ok,
    status,
    async json() {
      return payload;
    },
  };
}

test("Native lifecycle delegate exposes only platform lifecycle authority", async () => {
  const calls = [];
  const value = plan();
  const delegate = createNativeAppLifecycleDelegate({
    async fetch(url, options) {
      calls.push({ url, options });
      return response(acceptedFor(value));
    },
  });

  assert.equal(delegate.schema, APP_LIFECYCLE_DELEGATE_SCHEMA);
  assert.equal(delegate.authority, "platform-component-lifecycle");
  assert.equal(typeof delegate.executeLifecycle, "function");
  for (const forbidden of [
    "install", "update", "remove", "stage", "promote", "rollback",
    "setTrustAnchor", "selectVersion", "selectArtifact",
  ]) {
    assert.equal(delegate[forbidden], undefined);
  }

  const result = await delegate.executeLifecycle(value);
  assert.equal(result.state, "accepted");
  assert.equal(calls.length, 1);
  assert.equal(calls[0].url, "/__ordax/native/store-lifecycle");
  assert.equal(calls[0].options.method, "POST");
  assert.equal(calls[0].options.cache, "no-store");
  assert.equal(calls[0].options.credentials, "same-origin");
  assert.equal(calls[0].options.redirect, "error");
  assert.deepEqual(JSON.parse(calls[0].options.body), value);
});

test("Native lifecycle delegate validates plan before transport", async () => {
  let calls = 0;
  const delegate = createNativeAppLifecycleDelegate({
    async fetch() {
      calls += 1;
      return response({});
    },
  });
  const value = plan();
  value.authority = "platform-component-lifecycle";
  await assert.rejects(
    () => delegate.executeLifecycle(value),
    /must remain authority:none/,
  );
  assert.equal(calls, 0);
});

test("Native lifecycle delegate fails closed on HTTP or identity drift", async () => {
  const value = plan();
  for (const fetchImpl of [
    async () => response({}, { ok: false, status: 503 }),
    async () => response({
      ...acceptedFor(value),
      appId: "studio",
    }),
  ]) {
    const delegate = createNativeAppLifecycleDelegate({ fetch: fetchImpl });
    await assert.rejects(() => delegate.executeLifecycle(value));
  }
});

test("remove plan carries no remote candidate or artifact identity", async () => {
  const calls = [];
  const value = plan("remove");
  const delegate = createNativeAppLifecycleDelegate({
    async fetch(_url, options) {
      calls.push(JSON.parse(options.body));
      return response(acceptedFor(value));
    },
  });
  await delegate.executeLifecycle(value);
  assert.equal(calls[0].candidate, null);
});


test("accepted install requests platform-owned probation for supported components", async () => {
  const value = plan("install");
  const messages = [];
  const delegate = createNativeAppLifecycleDelegate({
    async fetch() {
      return response(acceptedFor(value));
    },
    ...createNativeHostWindow({
      onPostMessage(message) {
        messages.push(JSON.parse(message));
      },
    }).windowRef,
  });

  const result = await delegate.executeLifecycle(value);
  assert.equal(result.state, "accepted");
  assert.deepEqual(messages, [{
    type: "component.probation.request",
    componentId: "notes",
  }]);
});

test("remove and unsupported apps never request probation", async () => {
  const unsupported = plan("install");
  unsupported.request = {
    ...unsupported.request,
    requestId: "store:install:studio:native-test",
    appId: "studio",
  };
  unsupported.candidate = {
    ...unsupported.candidate,
    appId: "studio",
    artifacts: {
      package: artifact("studio.zip", "b"),
      release: artifact("studio.release.json", "c"),
      compatibility: artifact("studio.compatibility.json", "d"),
      componentEnvelope: artifact("studio.runtime-component-envelope.json", "e"),
    },
  };

  for (const value of [plan("remove"), unsupported]) {
    const messages = [];
    const delegate = createNativeAppLifecycleDelegate({
      async fetch() {
        return response(acceptedFor(value));
      },
      ...createNativeHostWindow({
        onPostMessage(message) {
          messages.push(JSON.parse(message));
        },
      }).windowRef,
    });
    const result = await delegate.executeLifecycle(value);
    assert.equal(result.state, "accepted");
    assert.deepEqual(messages, []);
  }
});

test("missing probation bridge never rewrites an accepted staged result", async () => {
  const value = plan("update");
  const delegate = createNativeAppLifecycleDelegate({
    async fetch() {
      return response(acceptedFor(value));
    },
  });

  const result = await delegate.executeLifecycle(value);
  assert.equal(result.state, "accepted");
  assert.equal(result.operation, "update");
});


test("rejected or identity-drifted lifecycle replies never dispatch probation", async () => {
  const value = plan("install");
  const messages = [];
  const windowRef = {
    ...createNativeHostWindow({
      onPostMessage(message) { messages.push(message); },
    }).windowRef,
  };

  const denied = createNativeAppLifecycleDelegate({
    ...windowRef,
    async fetch() {
      return response({
        ...acceptedFor(value),
        state: "rejected",
        reason: "platform-policy-blocked",
      });
    },
  });
  const deniedResult = await denied.executeLifecycle(value);
  assert.equal(deniedResult.state, "rejected");
  assert.deepEqual(messages, []);

  const mismatched = createNativeAppLifecycleDelegate({
    ...windowRef,
    async fetch() {
      return response({ ...acceptedFor(value), appId: "studio" });
    },
  });
  await assert.rejects(() => mismatched.executeLifecycle(value), /identity mismatch/);
  assert.deepEqual(messages, []);
});

test("probation bridge exception cannot change a platform-accepted staging receipt", async () => {
  const value = plan("install");
  let warnings = 0;
  const originalWarn = console.warn;
  const delegate = createNativeAppLifecycleDelegate({
    async fetch() {
      return response(acceptedFor(value));
    },
    ...createNativeHostWindow({
      onPostMessage() { throw new Error("bridge is temporarily unavailable"); },
    }).windowRef,
  });
  try {
    console.warn = () => { warnings += 1; };
    const result = await delegate.executeLifecycle(value);
    assert.deepEqual(result, acceptedFor(value));
    assert.equal(warnings, 1);
  } finally {
    console.warn = originalWarn;
  }
});

test("Go-accepted install, update and removal trigger one read-only Store observation without granting activation", async () => {
  for (const operation of ["install", "update", "remove"]) {
    const value = plan(operation);
    const notifications = [];
    const lifecycle = createNativeAppLifecycleDelegate({
      async fetch() { return response(acceptedFor(value)); },
    }, {
      onAccepted(result) { notifications.push(result); },
    });
    const receipt = await lifecycle.executeLifecycle(value);
    assert.deepEqual(receipt, acceptedFor(value));
    assert.deepEqual(notifications, [receipt],
      "only the validated Go receipt can trigger one native Store refresh");
    assert.equal(lifecycle.authority, "platform-component-lifecycle");
    assert.equal("refresh" in lifecycle, false);
    assert.equal("activate" in lifecycle, false);
  }

  const value = plan("install");
  let refreshes = 0;
  const denied = createNativeAppLifecycleDelegate({
    async fetch() {
      return response({
        ...acceptedFor(value),
        state: "rejected", reason: "go-trust-unavailable",
      });
    },
  }, { onAccepted() { refreshes++; } });
  assert.equal((await denied.executeLifecycle(value)).state, "rejected");
  const drifted = createNativeAppLifecycleDelegate({
    async fetch() { return response({ ...acceptedFor(value), appId: "studio" }); },
  }, { onAccepted() { refreshes++; } });
  await assert.rejects(() => drifted.executeLifecycle(value), /identity mismatch/);
  assert.equal(refreshes, 0, "rejected or forged receipts must not trigger Store refresh");
  assert.throws(() => createNativeAppLifecycleDelegate({ fetch() {} }, {
    onAccepted: true,
  }), /must be a function/);
});

test("read-only Store refresh failure never changes a Go-accepted durable lifecycle receipt", async () => {
  const value = plan("remove");
  const initialWarn = console.warn;
  const warnings = [];
  try {
    console.warn = (...args) => warnings.push(args);
    const syncFailure = createNativeAppLifecycleDelegate({
      async fetch() { return response(acceptedFor(value)); },
    }, {
      onAccepted() { throw new Error("CURRENT refresh transport unavailable"); },
    });
    assert.deepEqual(await syncFailure.executeLifecycle(value), acceptedFor(value));

    const asyncFailure = createNativeAppLifecycleDelegate({
      async fetch() { return response(acceptedFor(value)); },
    }, {
      async onAccepted() { throw new Error("CURRENT read rejected"); },
    });
    assert.deepEqual(await asyncFailure.executeLifecycle(value), acceptedFor(value));
    await Promise.resolve();
    await Promise.resolve();
    assert.equal(warnings.length, 2,
      "both observation failures are reported without rewriting the signed Go receipt");
  } finally {
    console.warn = initialWarn;
  }
});

test("hung lifecycle host times out named and aborts instead of pending forever", async () => {
  const value = plan("update");
  let seenSignal = null;
  const delegate = createNativeAppLifecycleDelegate({
    fetch(_url, options) {
      seenSignal = options.signal;
      return new Promise(() => {});
    },
  }, { lifecycleTimeoutMs: 100 });
  await assert.rejects(
    () => delegate.executeLifecycle(value),
    /Native app lifecycle timed out after 100ms/,
  );
  assert.equal(seenSignal.aborted, true);
  assert.throws(
    () => createNativeAppLifecycleDelegate(
      { async fetch() { return response(acceptedFor(value)); } },
      { lifecycleTimeoutMs: 0 },
    ),
    /timeout is outside its bounds/,
  );
});
