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
    // Queue budget is separate from execution: a queued task is not
    // dropped at its execution timeout while waiting its turn.
    mock.timers.tick(120_000);
    assert.equal(stick.queue.length, 1, "still queued past 120s");
    mock.timers.tick(540_000);
    const outcome = await pending;
    assert.equal(outcome.ok, false);
    assert.match(
      outcome.error,
      /^relay_timeout: system_info did not answer in 660s \(task dropped before the agent picked it up\)$/,
    );
    assert.equal(stick.queue.length, 0, "stale task never executes later");
    assert.equal(stick.waiters.size, 0, "waiter is released");
    // A late agent result for the dropped id is named unknown (410),
    // never resurrecting the timed-out call nor masked as ok.
    const late = await stick.fetch(new Request("http://relay/agent/result", {
      method: "POST",
      body: JSON.stringify({ id: "gone", ok: true, result: "late" }),
    }));
    assert.equal(late.status, 410);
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
    stick.pollWaiters.push({ resolve: (task) => { pickedUp = task; }, timer: null });
    const pending = stick.callTool("terminal_exec", { command: "sleep 999" });
    assert.ok(pickedUp, "held long-poll receives the task immediately");
    assert.equal(stick.queue.length, 0);
    // No timeout_seconds: relay outlives the agent's 120s default by
    // the same +30s grace, so the named timeout fires at 150s.
    mock.timers.tick(150_000);
    const outcome = await pending;
    assert.equal(outcome.ok, false);
    assert.match(
      outcome.error,
      /^relay_timeout: terminal_exec did not answer in 150s \(task may still be running on the stick; use process_start for long work\)$/,
    );
    assert.equal(stick.waiters.size, 0);
  } finally {
    mock.timers.reset();
  }
});

test("relay wait follows the command timeout plus grace, bounded", () => {
  const stick = onlineStick();
  assert.equal(stick.timeoutMs("system_info", {}), 120_000);
  assert.equal(stick.timeoutMs("terminal_exec", {}), 150_000);
  assert.equal(stick.timeoutMs("host_exec", {}), 150_000);
  assert.equal(stick.timeoutMs("commit_and_push", {}), 360_000);
  assert.equal(stick.timeoutMs("terminal_exec", { timeout_seconds: 300 }), 330_000);
  assert.equal(stick.timeoutMs("commit_and_push", { timeout_seconds: 600 }), 630_000);
  assert.equal(stick.timeoutMs("terminal_exec", { timeout_seconds: 99_999 }), 660_000);
  assert.equal(stick.timeoutMs("restart_surface", { wait_seconds: 200 }), 150_000,
    "capped at the agent restart cap plus grace");
  assert.equal(stick.timeoutMs("file_watch", { wait_seconds: 999 }), 90_000);
  for (const asked of [0, -5, Number.NaN, "soon", undefined]) {
    assert.equal(
      stick.timeoutMs("terminal_exec", { timeout_seconds: asked }),
      150_000,
      `timeout_seconds=${String(asked)} keeps the agent-default floor`,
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

test("busy stick is not offline: concurrent call queues behind long task", async () => {
  const stick = onlineStick();
  let pickedUp = null;
  stick.pollWaiters.push({ resolve: (task) => { pickedUp = task; }, timer: null });
  const long = stick.callTool("terminal_exec",
    { command: "sleep 300", timeout_seconds: 300 });
  assert.ok(pickedUp, "long task handed to the agent");
  assert.equal(stick.inFlight.size, 1);
  // Agent executes sequentially and cannot poll meanwhile: lastSeen
  // ages past the offline window while the stick is alive and busy.
  stick.lastSeen = Date.now() - 100_000;
  const second = stick.callTool("system_info", {});
  assert.equal(stick.queue.length, 1,
    "second call queues instead of stick_offline");
  // Long task answers; agent polls again and picks the queued call up.
  await stick.fetch(new Request("http://relay/agent/result", {
    method: "POST",
    body: JSON.stringify({ id: pickedUp.id, ok: true, result: "done" }),
  }));
  assert.deepEqual(await long, { id: pickedUp.id, ok: true, result: "done" });
  assert.equal(stick.inFlight.size, 0);
  const poll = await stick.fetch(new Request("http://relay/agent/poll", {
    method: "POST", body: JSON.stringify({ info: {} }),
  }));
  const { task } = await poll.json();
  assert.equal(task.tool, "system_info");
  assert.equal(stick.inFlight.size, 1, "queued pickup is in flight too");
  await stick.fetch(new Request("http://relay/agent/result", {
    method: "POST",
    body: JSON.stringify({ id: task.id, ok: true, result: {} }),
  }));
  assert.equal((await second).ok, true);
  assert.equal(stick.inFlight.size, 0);
});

test("held polls stack: newest wins, older stays parked for next task", async () => {
  const stick = onlineStick();
  const poll = () => stick.fetch(new Request("http://relay/agent/poll", {
    method: "POST", body: JSON.stringify({ info: {} }),
  })).then((r) => r.json());
  const first = poll();
  const second = poll();
  await new Promise((r) => setTimeout(r, 20));
  assert.equal(stick.pollWaiters.length, 2, "no held poll is overwritten");
  const call1 = stick.callTool("system_info", {});
  const gotSecond = await second;
  assert.equal(gotSecond.task.tool, "system_info",
    "newest poll (fresh agent) receives first");
  const call2 = stick.callTool("git_status", {});
  const gotFirst = await first;
  assert.equal(gotFirst.task.tool, "git_status",
    "older held poll receives the next task, not starved");
  for (const [call, got] of [[call1, gotSecond], [call2, gotFirst]]) {
    await stick.fetch(new Request("http://relay/agent/result", {
      method: "POST",
      body: JSON.stringify({ id: got.task.id, ok: true, result: {} }),
    }));
    assert.equal((await call).ok, true);
  }
});

test("mcp wire: protocol negotiated, notifications unanswered, args typed", async () => {
  const stick = onlineStick();
  const rpc = (body) => stick.fetch(new Request("http://relay/mcp", {
    method: "POST", body: JSON.stringify(body),
  }));
  const init = await (await rpc({ jsonrpc: "2.0", id: 1, method: "initialize",
    params: { protocolVersion: "1999-01-01" } })).json();
  assert.equal(init.result.protocolVersion, "2025-03-26",
    "unsupported version is negotiated down, never echoed");
  const initOld = await (await rpc({ jsonrpc: "2.0", id: 2,
    method: "initialize",
    params: { protocolVersion: "2024-11-05" } })).json();
  assert.equal(initOld.result.protocolVersion, "2024-11-05");
  for (const method of ["notifications/initialized",
                        "notifications/cancelled"]) {
    const res = await rpc({ jsonrpc: "2.0", method, params: {} });
    assert.equal(res.status, 202, `${method} gets no JSON-RPC reply`);
    assert.equal(await res.text(), "");
  }
  const badArgs = await (await rpc({ jsonrpc: "2.0", id: 3,
    method: "tools/call",
    params: { name: "system_info", arguments: "bogus" } })).json();
  assert.equal(badArgs.result.isError, true);
  assert.match(badArgs.result.content[0].text,
    /invalid arguments for system_info: expected an object/);
  assert.equal(stick.queue.length, 0, "invalid call never queues");
  const list = await (await rpc({ jsonrpc: "2.0", id: 4,
    method: "tools/list" })).json();
  assert.equal(list.result.tools.length, 29);
});

test("chunked body without content-length is capped before the object", async () => {
  const { default: worker } = await import("../tools/mcp-relay/worker.mjs");
  const key = "k".repeat(64);
  let objectSaw = null;
  const env = {
    ORDAX_STICK_MCP_KEY: key,
    STICK: {
      idFromName: (hash) => hash,
      get: () => ({ fetch: async (req) => {
        objectSaw = await req.text();
        return new Response("{}", { status: 200 });
      } }),
    },
  };
  const stream = (chunks) => new ReadableStream({
    start(controller) {
      for (const chunk of chunks) controller.enqueue(chunk);
      controller.close();
    },
  });
  const post = (body) => worker.fetch(new Request("http://relay/mcp", {
    method: "POST",
    headers: { Authorization: `Bearer ${key}` },
    body, duplex: "half",
  }), env);
  const small = await post(stream([new TextEncoder().encode('{"ok":1}')]));
  assert.equal(small.status, 200);
  assert.equal(objectSaw, '{"ok":1}', "bounded body reaches the object intact");
  objectSaw = null;
  const big = new Uint8Array(9 * 1024 * 1024);
  const tooLarge = await post(stream([big, big])); // 18 MiB, no length claim
  assert.equal(tooLarge.status, 413);
  assert.equal(objectSaw, null, "oversized chunked body never reaches the object");
});

test("orphaned dispatch is redelivered on the next poll, result piggybacks", async () => {
  const stick = onlineStick();
  const poll = (body = {}) => stick.fetch(new Request(
    "http://relay/agent/poll",
    { method: "POST", body: JSON.stringify({ info: {}, ...body }) },
  )).then((r) => r.json());
  const held = poll();
  await new Promise((r) => setTimeout(r, 20));
  const call = stick.callTool("system_info", {});
  const first = await held;
  assert.equal(first.task.tool, "system_info");
  assert.equal(stick.inFlight.size, 1);
  // Poll response lost / agent restarted: it polls again without a
  // result. Serial agent => it is not executing; task is redelivered
  // instead of orphaned until the execution timeout.
  const second = await poll();
  assert.equal(second.task.id, first.task.id, "same task redelivered");
  assert.equal(stick.inFlight.size, 1);
  // Result POST lost too: the executed result rides the next poll
  // and is acked so the agent drops its pending copy.
  const third = poll({ result: { id: first.task.id, ok: true, result: { a: 1 } } });
  assert.deepEqual((await call).result, { a: 1 });
  assert.equal(stick.inFlight.size, 0);
  // Third poll is now held (queue empty); release it with a new call.
  const call2 = stick.callTool("git_status", {});
  const got = await third;
  assert.equal(got.result_ack, true);
  assert.equal(got.task.tool, "git_status");
  const res = await stick.fetch(new Request("http://relay/agent/result", {
    method: "POST",
    body: JSON.stringify({ id: got.task.id, ok: true, result: {} }),
  }));
  assert.equal(res.status, 200);
  assert.equal((await call2).ok, true);
  // Malformed and unknown results are named, never masked as ok.
  const malformed = await stick.fetch(new Request(
    "http://relay/agent/result",
    { method: "POST", body: JSON.stringify({ id: "x", ok: true }) }));
  assert.equal(malformed.status, 400);
});

test("queue byte budget refuses relay_busy before pinning memory", async () => {
  const stick = onlineStick();
  const big = "x".repeat(20 * 1024 * 1024);
  const first = stick.callTool("write_text_file",
    { path: "/tmp/a", content: big });
  assert.equal(stick.queue.length, 1);
  const second = await stick.callTool("write_text_file",
    { path: "/tmp/b", content: big });
  assert.equal(second.ok, false);
  assert.match(second.error, /relay_busy: queued task bytes/);
  assert.equal(stick.queue.length, 1);
  const [task] = stick.queue;
  await stick.fetch(new Request("http://relay/agent/result", {
    method: "POST",
    body: JSON.stringify({ id: task.id, ok: true, result: {} }),
  }));
  assert.equal((await first).ok, true);
});
