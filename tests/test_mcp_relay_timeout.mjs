import assert from "node:assert/strict";
import test, { mock } from "node:test";

import { Stick } from "../tools/mcp-relay/worker.mjs";

// Behavioral proof for the named relay timeout: the contract test only
// greps worker.mjs for "relay_timeout:". Here the Stick actually runs
// with fake timers, so a regression that renames, drops or misroutes
// the timeout fails even if the string survives somewhere in the file.

function onlineStick() {
  const stick = new Stick();
  stick.lastSeen = Date.now();
  return stick;
}

test("relay timeout is named, drops a queued task, and frees the waiter", async () => {
  mock.timers.enable({ apis: ["setTimeout"] });
  try {
    const stick = onlineStick();
    const pending = stick.callTool("system_info", {});
    assert.equal(stick.queue.length, 1, "task waits for the agent poll");
    mock.timers.tick(120_000);
    const outcome = await pending;
    assert.equal(outcome.ok, false);
    assert.match(
      outcome.error,
      /^relay_timeout: system_info did not answer in 120s \(task dropped before the agent picked it up\)$/,
    );
    assert.equal(stick.queue.length, 0, "stale task never executes later");
    assert.equal(stick.waiters.size, 0, "waiter is released");
    // A late agent result for the dropped id is accepted and ignored,
    // never resurrecting the timed-out call.
    const late = await stick.fetch(new Request("http://relay/agent/result", {
      method: "POST",
      body: JSON.stringify({ id: "gone", ok: true, result: "late" }),
    }));
    assert.equal(late.status, 200);
    assert.equal(stick.waiters.size, 0);
  } finally {
    mock.timers.reset();
  }
});

test("relay timeout for a picked-up task says it may still be running", async () => {
  mock.timers.enable({ apis: ["setTimeout"] });
  try {
    const stick = onlineStick();
    let pickedUp = null;
    stick.pollWaiter = (task) => { pickedUp = task; };
    const pending = stick.callTool("terminal_exec", { command: "sleep 999" });
    assert.ok(pickedUp, "held long-poll receives the task immediately");
    assert.equal(stick.queue.length, 0);
    mock.timers.tick(120_000);
    const outcome = await pending;
    assert.equal(outcome.ok, false);
    assert.match(
      outcome.error,
      /^relay_timeout: terminal_exec did not answer in 120s \(task may still be running on the stick; use process_start for long work\)$/,
    );
    assert.equal(stick.waiters.size, 0);
  } finally {
    mock.timers.reset();
  }
});

test("relay wait follows the command timeout plus grace, bounded", () => {
  const stick = onlineStick();
  assert.equal(stick.timeoutMs("system_info", {}), 120_000);
  assert.equal(stick.timeoutMs("terminal_exec", { timeout_seconds: 300 }), 330_000);
  assert.equal(stick.timeoutMs("commit_and_push", { timeout_seconds: 600 }), 630_000);
  assert.equal(stick.timeoutMs("terminal_exec", { timeout_seconds: 99_999 }), 660_000);
  assert.equal(stick.timeoutMs("restart_surface", { wait_seconds: 200 }), 230_000);
  for (const asked of [0, -5, Number.NaN, "soon", undefined]) {
    assert.equal(
      stick.timeoutMs("terminal_exec", { timeout_seconds: asked }),
      120_000,
      `timeout_seconds=${String(asked)} keeps the named 120s floor`,
    );
  }
});

test("offline stick fails named before queueing anything", async () => {
  const stick = new Stick(); // lastSeen = 0: agent never polled
  const outcome = await stick.callTool("system_info", {});
  assert.deepEqual(outcome, { ok: false, error: "stick_offline: agent not polling" });
  assert.equal(stick.queue.length, 0);
  assert.equal(stick.waiters.size, 0);
});
