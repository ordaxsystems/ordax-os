import assert from "node:assert/strict";
import test from "node:test";

import {
  IdentityActionTimeoutError,
  withIdentityActionTimeout,
} from "../system/surface/ui/identity-action-timeout.mjs";

test("AT4: a stalled sign-in rejects at the deadline instead of locking the footer forever", async () => {
  const never = new Promise(() => {});
  await assert.rejects(
    withIdentityActionTimeout(never, 20),
    (error) => error instanceof IdentityActionTimeoutError
      && error.code === "identity-action-timeout",
  );
});

test("a sign-in that finishes in time resolves with its result", async () => {
  assert.deepEqual(
    await withIdentityActionTimeout(Promise.resolve({ authenticated: true }), 1000),
    { authenticated: true },
  );
});

test("a fast failure keeps its original error, not a timeout", async () => {
  const failure = new Error("bad credentials");
  await assert.rejects(
    withIdentityActionTimeout(Promise.reject(failure), 1000),
    (error) => error === failure,
  );
});

test("the deadline timer is cleared after completion", async () => {
  let cleared = null;
  const timers = {
    setTimeout: (fn, ms) => ({ fn, ms, unref() {} }),
    clearTimeout: (timer) => { cleared = timer; },
  };
  await withIdentityActionTimeout(Promise.resolve(1), 5000, timers);
  assert.equal(cleared?.ms, 5000);
});
