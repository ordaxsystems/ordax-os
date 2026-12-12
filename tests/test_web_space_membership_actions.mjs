import assert from "node:assert/strict";
import test from "node:test";

import {
  SPACE_MEMBERSHIP_ACTION_REQUEST_SCHEMA,
  SPACE_MEMBERSHIP_ACTION_RESULT_SCHEMA,
} from "../system/contracts/space-membership-actions.mjs";
import { createWebSpaceMembershipActions } from "../system/adapters/web/space-membership-actions.mjs";
import { WEB_JSON_READ_TIMEOUT_MS } from "../system/adapters/web/json-read.mjs";

const SPACE_ID = "11111111-1111-4111-8111-111111111111";
const USER_ID = "22222222-2222-4222-8222-222222222222";
const KEY = "33333333-3333-4333-8333-333333333333";

function response(body, status = 200) {
  return {
    ok: status >= 200 && status < 300,
    status,
    async json() { return body; },
  };
}

function result(extra = {}) {
  return {
    schema: SPACE_MEMBERSHIP_ACTION_RESULT_SCHEMA,
    spaceId: SPACE_ID,
    targetUserId: USER_ID,
    role: "member",
    state: "active",
    removed: false,
    changed: true,
    ...extra,
  };
}

test("web membership adapter sends only canonical POST action requests", async () => {
  let seen;
  const port = createWebSpaceMembershipActions({
    fetch: async (url, options) => {
      seen = { url, options };
      return response(result());
    },
  });

  const value = await port.changeMemberRole({
    schema: SPACE_MEMBERSHIP_ACTION_REQUEST_SCHEMA,
    action: "change-role",
    spaceId: SPACE_ID,
    targetUserId: USER_ID,
    idempotencyKey: KEY,
    role: "member",
  });

  assert.equal(seen.url, "/account/space-membership-actions");
  assert.equal(seen.options.method, "POST");
  assert.equal(seen.options.credentials, "same-origin");
  assert.equal(seen.options.cache, "no-store");
  assert.equal(seen.options.redirect, "manual");
  assert.equal(seen.options.headers["Content-Type"], "application/json");
  assert.deepEqual(JSON.parse(seen.options.body), {
    schema: SPACE_MEMBERSHIP_ACTION_REQUEST_SCHEMA,
    action: "change-role",
    spaceId: SPACE_ID,
    targetUserId: USER_ID,
    idempotencyKey: KEY,
    role: "member",
  });
  assert.deepEqual(value, result());
});

test("concurrent member submissions with the same idempotency key reuse one POST", async () => {
  let resolveReceipt;
  let postCount = 0;
  const port = createWebSpaceMembershipActions({
    fetch(path, options) {
      postCount++;
      assert.equal(path, "/account/space-membership-actions");
      assert.equal(JSON.parse(options.body).idempotencyKey, KEY);
      return new Promise(resolve => { resolveReceipt = resolve; });
    },
  });
  const request = {
    schema: SPACE_MEMBERSHIP_ACTION_REQUEST_SCHEMA,
    action: "remove", spaceId: SPACE_ID,
    targetUserId: USER_ID, idempotencyKey: KEY,
  };
  try {
    const first = port.removeMember(request);
    const duplicate = port.removeMember({ ...request });
    assert.equal(postCount, 1, "Identical requests must share the original POST");
    await assert.rejects(port.suspendMember({
      ...request, action: "suspend",
    }), /idempotency key is already in use/,
    "A conflicting action cannot reuse an in-flight idempotency key");
    assert.equal(postCount, 1);
    resolveReceipt(response(result({ removed: true })));
    const [left, right] = await Promise.all([first, duplicate]);
    assert.deepEqual(left, right);
    assert.equal(left.removed, true);
    assert.equal(postCount, 1);
    // A later explicit action can reuse the gateway key, but the adapter
    // never retries automatically or retains a response as a stale cache.
    const later = port.removeMember(request);
    assert.equal(postCount, 2);
    resolveReceipt(response(result({ removed: true, changed: false })));
    assert.equal((await later).changed, false);
  } finally {
    port.dispose();
  }
});

test("concurrent member commands with different keys remain independent", async () => {
  const responses = [];
  let postCount = 0;
  const port = createWebSpaceMembershipActions({
    fetch() {
      postCount++;
      return new Promise(resolve => responses.push(resolve));
    },
  });
  const request = {
    schema: SPACE_MEMBERSHIP_ACTION_REQUEST_SCHEMA,
    action: "suspend", spaceId: SPACE_ID,
    targetUserId: USER_ID, idempotencyKey: KEY,
  };
  try {
    const first = port.suspendMember(request);
    const second = port.suspendMember({
      ...request, idempotencyKey: "55555555-5555-4555-8555-555555555555",
    });
    assert.equal(postCount, 2);
    responses[1](response(result({ state: "suspended" })));
    responses[0](response(result({ state: "suspended" })));
    const [one, two] = await Promise.all([first, second]);
    assert.equal(one.state, "suspended");
    assert.equal(two.state, "suspended");
  } finally {
    port.dispose();
  }
});

test("failed member request releases its in-flight key without retrying", async () => {
  let resolveResponse, postCount = 0;
  const port = createWebSpaceMembershipActions({
    fetch() {
      postCount++;
      return new Promise(resolve => { resolveResponse = resolve; });
    },
  });
  const request = {
    schema: SPACE_MEMBERSHIP_ACTION_REQUEST_SCHEMA,
    action: "remove", spaceId: SPACE_ID,
    targetUserId: USER_ID, idempotencyKey: KEY,
  };
  try {
    const first = port.removeMember(request);
    const duplicate = port.removeMember(request);
    assert.equal(postCount, 1);
    resolveResponse(response({ error: "forbidden" }, 403));
    const results = await Promise.allSettled([first, duplicate]);
    assert.deepEqual(results.map(x => x.status), ["rejected", "rejected"]);
    assert.equal(postCount, 1);
    const later = port.removeMember(request);
    assert.equal(postCount, 2);
    resolveResponse(response(result({ removed: true })));
    await later;
  } finally {
    port.dispose();
  }
});

test("member mutation and JSON receipt share one deadline without replaying commands", async () => {
  for (const stalled of ["request", "receipt"]) {
    const timers = new Map();
    const requests = [];
    let timerId = 0, resolveLate;
    const port = createWebSpaceMembershipActions({
      setTimeout(callback, delay) {
        assert.equal(delay, WEB_JSON_READ_TIMEOUT_MS);
        const id = ++timerId; timers.set(id, callback); return id;
      },
      clearTimeout(id) { timers.delete(id); },
      fetch(path, options) {
        requests.push({path, options});
        if (stalled === "request") return new Promise(resolve => { resolveLate = resolve; });
        return Promise.resolve({
          ...response(result()),
          json: () => new Promise(resolve => { resolveLate = resolve; }),
        });
      },
    });
    try {
      const pending = port.removeMember({
        schema: SPACE_MEMBERSHIP_ACTION_REQUEST_SCHEMA, action: "remove",
        spaceId: SPACE_ID, targetUserId: USER_ID, idempotencyKey: KEY,
      });
      assert.equal(requests.length, 1);
      assert.equal(requests[0].options.method, "POST");
      assert.equal(requests[0].options.credentials, "same-origin");
      assert.equal(requests[0].options.signal instanceof AbortSignal, true);
      assert.equal(timers.size, 1);
      for (let i = 0; i < 6; i++) await Promise.resolve();
      [...timers.values()][0]();
      await assert.rejects(pending, {
        name: "TimeoutError", message: "Web Space membership action deadline exceeded",
      });
      assert.equal(requests[0].options.signal.aborted, true);
      assert.equal(timers.size, 0);
      resolveLate(stalled === "request" ? response(result()) : result());
      await Promise.resolve();
      assert.equal(requests.length, 1,
        "Uncertain server mutation must never be automatically resent");
    } finally {
      port.dispose();
    }
  }
});

test("disposed member action port cancels a pending receipt without publishing stale results", async () => {
  const timers = new Map(), requests = [];
  let timerId = 0, resolveLate;
  const port = createWebSpaceMembershipActions({
    setTimeout(callback, delay) {
      assert.equal(delay, WEB_JSON_READ_TIMEOUT_MS);
      const id = ++timerId; timers.set(id, callback); return id;
    },
    clearTimeout(id) { timers.delete(id); },
    fetch(path, options) {
      requests.push({path, options});
      return new Promise(resolve => { resolveLate = resolve; });
    },
  });
  const pending = port.suspendMember({
    schema: SPACE_MEMBERSHIP_ACTION_REQUEST_SCHEMA, action: "suspend",
    spaceId: SPACE_ID, targetUserId: USER_ID, idempotencyKey: KEY,
  });
  assert.equal(requests.length, 1);
  port.dispose();
  await assert.rejects(pending, /disposed/);
  assert.equal(requests[0].options.signal.aborted, true);
  assert.equal(timers.size, 0);
  resolveLate(response(result()));
  await Promise.resolve();
  assert.equal(requests.length, 1);
});

test("web membership adapter rejects client authority before transport", async () => {
  let calls = 0;
  const port = createWebSpaceMembershipActions({
    fetch: async () => { calls += 1; return response(result()); },
  });

  await assert.rejects(
    port.removeMember({
      schema: SPACE_MEMBERSHIP_ACTION_REQUEST_SCHEMA,
      action: "remove",
      spaceId: SPACE_ID,
      targetUserId: USER_ID,
      idempotencyKey: KEY,
      actorRole: "owner",
    }),
    /unsupported field actorRole/,
  );
  assert.equal(calls, 0);
});

test("web membership adapter validates server result identity", async () => {
  const port = createWebSpaceMembershipActions({
    fetch: async () => response(result({ targetUserId: "44444444-4444-4444-8444-444444444444", state: "suspended" })),
  });
  await assert.rejects(
    port.suspendMember({
      schema: SPACE_MEMBERSHIP_ACTION_REQUEST_SCHEMA,
      action: "suspend",
      spaceId: SPACE_ID,
      targetUserId: USER_ID,
      idempotencyKey: KEY,
    }),
    /does not confirm the requested end state/,
  );
});

test("web membership adapter exposes backend operation capability, not actor authority", async () => {
  const port = createWebSpaceMembershipActions({ fetch: async () => response(result()) });
  assert.deepEqual(port.getSnapshot().supportedActions, ["change-role", "suspend", "reactivate", "remove"]);
  const refreshed = await port.refresh();
  assert.deepEqual(refreshed, port.getSnapshot());
});

test("web membership methods cannot execute another canonical action", async () => {
  let calls = 0;
  const port = createWebSpaceMembershipActions({
    fetch: async () => { calls += 1; return response(result()); },
  });
  await assert.rejects(
    port.suspendMember({
      schema: SPACE_MEMBERSHIP_ACTION_REQUEST_SCHEMA,
      action: "remove",
      spaceId: SPACE_ID,
      targetUserId: USER_ID,
      idempotencyKey: KEY,
    }),
    /method\/action mismatch: suspend/,
  );
  assert.equal(calls, 0);
});
