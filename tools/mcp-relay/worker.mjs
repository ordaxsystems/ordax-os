// OrdaX stick MCP relay: routes MCP calls to the stick agent by key hash.
// The same ORDAX_STICK_MCP_KEY secret is seeded into the stick image,
// configured here as a Worker secret, and held by Muse's connector.
// The owner types nothing anywhere.
// Mirror of TOOL_DEFS in system/services/mcp-agent/agent.py (29 tools).
// Keep names/descriptions/schemas identical; tests/test_mcp_relay_contract.py
// fails if the two lists drift apart.
const TOOLS = [
  ["system_info", "Stick system info: hostname, kernel, checkout HEAD, uptime", {}],
  ["terminal_exec", "Run a shell command on the stick (sh -c)",
    { command: { type: "string" }, timeout_seconds: { type: "number" } }, ["command"]],
  ["list_directory", "List a directory on the stick", { path: { type: "string" } }],
  ["read_text_file", "Read a text file (offset/limit in bytes)",
    { path: { type: "string" }, offset: { type: "number" },
      limit: { type: "number" } }, ["path"]],
  ["write_text_file", "Write or append a text file on the stick",
    { path: { type: "string" }, content: { type: "string" },
      append: { type: "boolean" } }, ["path", "content"]],
  ["process_list", "List processes on the stick", {}],
  ["git_status", "git status of the OrdaX checkout on the stick", {}],
  ["commit_and_push",
    "Commit edited files on the stick and push to main (never forced)",
    { message: { type: "string" },
      paths: { type: "array", items: { type: "string" } },
      timeout_seconds: { type: "number" } }, ["message"]],
  ["screenshot", "Screenshot PNG base64 via grim in the Wayland session", {}],
  ["process_start", "Start a background shell command, returns id",
    { command: { type: "string" }, cwd: { type: "string" } }, ["command"]],
  ["process_log", "Read background process log from offset",
    { id: { type: "string" }, offset: { type: "number" },
      limit: { type: "number" } }, ["id"]],
  ["process_kill", "Kill a background process (TERM or KILL)",
    { id: { type: "string" }, signal: { type: "string" } }, ["id"]],
  ["restart_surface", "Restart the Surface (supervisor relaunches it)",
    { wait_seconds: { type: "number" } }],
  ["update_now", "Ask the supervisor to check for updates now",
    { action: { type: "string" } }],
  ["network_status", "IP addresses, routes and Wi-Fi state (no secrets)", {}],
  ["logs", "Tail known logs: update, mcp_launcher, network_broker, host, http, time_sync",
    { name: { type: "string", enum: ["update", "mcp_launcher",
      "network_broker", "host", "http", "time_sync"] },
      lines: { type: "number" } }],
  ["click", "Click at absolute x,y in the Wayland session (wlrctl)",
    { x: { type: "number" }, y: { type: "number" },
      button: { type: "string" } }, ["x", "y"]],
  ["key", "Press one named key in the Wayland session (wtype)",
    { key: { type: "string" } }, ["key"]],
  ["type_text", "Type text into the focused Wayland client",
    { text: { type: "string" } }, ["text"]],
  ["host_exec", "Run a shell command on the host rootfs via chroot /proc/1/root",
    { command: { type: "string" }, timeout_seconds: { type: "number" },
      cwd: { type: "string" } }, ["command"]],
  ["read_binary_chunk", "Read a binary file chunk as base64 with sha256 (max 1 MiB)",
    { path: { type: "string" }, offset: { type: "number" },
      limit: { type: "number" } }, ["path"]],
  ["write_binary_chunk", "Write a base64 binary chunk at offset, sha256 verified",
    { path: { type: "string" }, data_base64: { type: "string" },
      offset: { type: "number" }, sha256: { type: "string" },
      truncate: { type: "boolean" } }, ["path", "data_base64"]],
  ["crash_bundle",
    "One-click crash bundle: redacted logs, state and boot timing (bounded JSON)",
    { lines: { type: "number" } }],
  ["file_watch",
    "Watch files/dirs for changes: start, poll (optional wait), stop, list",
    { action: { type: "string" },
      paths: { type: "array", items: { type: "string" } },
      id: { type: "string" }, recursive: { type: "boolean" },
      wait_seconds: { type: "number" } }],
  ["clipboard",
    "System clipboard text via wl-copy/wl-paste: status, get, set, clear",
    { action: { type: "string" }, text: { type: "string" } }],
  ["notify",
    "Post/list/dismiss/clear Surface notifications (persistent store)",
    { action: { type: "string" }, title: { type: "string" },
      message: { type: "string" }, level: { type: "string" },
      source_id: { type: "string" }, id: { type: "string" },
      limit: { type: "number" }, unread_only: { type: "boolean" } }],
  ["power",
    "Power status (suspend/hibernate capability, battery) or suspend/hibernate",
    { action: { type: "string" } }],
  ["wifi_connect",
    "Connect/reconnect/disconnect/forget Wi-Fi via the network broker (password never logged)",
    { action: { type: "string" }, ssid: { type: "string" },
      password: { type: "string" }, timeout_seconds: { type: "number" } }],
  ["update_status",
    "Detailed update status: state, SHAs, health, remote-check reason, history",
    { history_limit: { type: "number" } }],
].map(([name, description, props, required]) => ({
  name, description,
  inputSchema: { type: "object", properties: props, required: required || [] },
}));

async function keyHash(request) {
  const auth = request.headers.get("Authorization") || "";
  const key = auth.replace(/^Bearer\s+/i, "").trim();
  if (key.length < 32) return null;
  const digest = await crypto.subtle.digest("SHA-256", new TextEncoder().encode(key));
  return [...new Uint8Array(digest)].map((b) => b.toString(16).padStart(2, "0")).join("");
}

// Constant-time equality for the fixed-length hex key hashes: the
// comparison must not leak how many leading characters matched.
function timingSafeEqualHex(a, b) {
  if (typeof a !== "string" || typeof b !== "string" || a.length !== b.length)
    return false;
  let diff = 0;
  for (let i = 0; i < a.length; i++) diff |= a.charCodeAt(i) ^ b.charCodeAt(i);
  return diff === 0;
}

const json = (obj, status = 200) =>
  new Response(JSON.stringify(obj), { status, headers: { "Content-Type": "application/json" } });

const SUPPORTED_PROTOCOLS = ["2025-03-26", "2024-11-05"];

export class Stick {
  constructor() {
    this.queue = [];        // tasks waiting for the agent
    this.waiters = new Map(); // task id -> {resolve, timer, timeoutMs, name}
    this.pollWaiters = [];  // {resolve, timer} held long-polls, newest last
    this.inFlight = new Map(); // task id -> task handed to the agent
    this.lastSeen = 0;
    this.info = null;
  }

  // Two budgets per task: queue wait (behind a long task the agent is
  // serial) and execution (from dispatch). One timer from enqueue
  // used to burn the execution grace in the queue and drop tasks
  // that never ran.
  armTimer(task, phase) {
    const waiter = this.waiters.get(task.id);
    if (!waiter) return;
    clearTimeout(waiter.timer);
    const budget = phase === "queue" ? 660_000 : waiter.timeoutMs;
    waiter.timer = setTimeout(() => {
      if (!this.waiters.delete(task.id)) return;
      this.inFlight.delete(task.id);
      const queuedAt = this.queue.findIndex((t) => t.id === task.id);
      if (queuedAt >= 0) this.queue.splice(queuedAt, 1);
      waiter.resolve({ ok: false, error:
        `relay_timeout: ${waiter.name} did not answer in ` +
        `${budget / 1000}s` +
        (phase === "queue"
          ? " (task dropped before the agent picked it up)"
          : " (task may still be running on the stick; use process_start for long work)") });
    }, budget);
  }

  dispatch(task) {
    this.inFlight.set(task.id, task);
    this.armTimer(task, "exec");
    return task;
  }

  // Returns "delivered" | "unknown" | "malformed".
  deliverResult(body) {
    if (!body || typeof body.id !== "string" ||
        typeof body.ok !== "boolean" ||
        (body.ok && !("result" in body)) ||
        (!body.ok && typeof body.error !== "string"))
      return "malformed";
    this.inFlight.delete(body.id);
    const waiter = this.waiters.get(body.id);
    if (!waiter) return "unknown";
    this.waiters.delete(body.id);
    clearTimeout(waiter.timer);
    waiter.resolve(body);
    return "delivered";
  }

  async fetch(request) {
    const url = new URL(request.url);
    if (url.pathname === "/agent/poll") {
      const body = await request.json().catch(() => ({}));
      this.lastSeen = Date.now();
      this.info = body.info || this.info;
      // Piggybacked result from a previous round whose result POST
      // was lost; ack so the agent can drop its pending copy.
      let resultAck = false;
      if (body.result) {
        resultAck = this.deliverResult(body.result) !== "malformed";
      }
      // The agent is serial: a fresh poll proves it is not executing,
      // so anything still in flight was dispatched into a lost poll
      // response. Requeue it instead of orphaning the caller until
      // the execution timeout with a false "may still be running".
      if (this.inFlight.size) {
        const orphaned = [...this.inFlight.values()];
        this.inFlight.clear();
        for (const task of orphaned) this.armTimer(task, "queue");
        this.queue = [...orphaned, ...this.queue];
      }
      if (this.queue.length) {
        const task = this.dispatch(this.queue.shift());
        return json({ task, result_ack: resultAck });
      }
      const task = await new Promise((resolve) => {
        const waiter = { resolve, timer: null };
        waiter.timer = setTimeout(() => {
          const at = this.pollWaiters.indexOf(waiter);
          if (at >= 0) this.pollWaiters.splice(at, 1);
          resolve(null);
        }, 25000);
        this.pollWaiters.push(waiter);
      });
      this.lastSeen = Date.now();
      return json({ task, result_ack: resultAck });
    }
    if (url.pathname === "/agent/result") {
      const body = await request.json().catch(() => ({}));
      this.lastSeen = Date.now();
      const outcome = this.deliverResult(body);
      if (outcome === "malformed")
        return json({ ok: false, error: "malformed result" }, 400);
      if (outcome === "unknown")
        // Never mask a lost waiter (redeploy/eviction/timeout) as ok.
        return json({ ok: false, error: "unknown task id" }, 410);
      return json({ ok: true });
    }
    if (url.pathname === "/mcp") return this.mcp(request);
    return json({ error: "not found" }, 404);
  }

  // Concurrent calls are first-class: every call gets its own id and
  // waiter, results route by id. The agent executes one relay task at a
  // time, so long work belongs in process_start (returns immediately);
  // a long terminal_exec no longer gets cut at a flat 120s either: the
  // relay waits for the command's own timeout plus grace.
  timeoutMs(name, args) {
    const asked = Number(args?.timeout_seconds ?? args?.wait_seconds);
    if (Number.isFinite(asked) && asked > 0) {
      // Cap at the agent's own caps: waiting 660s for a file_watch
      // the agent caps at 55s only hangs the client on a dead agent.
      const cap = name === "file_watch" ? 90
        : name === "restart_surface" ? 150 : 660;
      return Math.min(Math.max(asked + 30, 120), cap) * 1000;
    }
    // Agent defaults the relay must outlive, or a default call gets a
    // relay_timeout while the work still runs on the stick:
    // commit_and_push pushes with a 300s default (agent.py), and
    // terminal_exec/host_exec default to 120s, needing the same +30s
    // grace the explicit path gets.
    if (name === "commit_and_push") return 360_000;
    if (name === "terminal_exec" || name === "host_exec") return 150_000;
    return 120000;
  }

  async callTool(name, args) {
    // The agent polls sequentially: while it executes a long task it
    // cannot poll, so lastSeen ages past 90s with the stick very much
    // alive. A task in flight (or already queued behind one) is proof
    // of life; only a silent agent with nothing outstanding is offline.
    const busy = this.inFlight.size > 0 || this.queue.length > 0;
    if (!busy && Date.now() - this.lastSeen > 90000)
      return { ok: false, error: "stick_offline: agent not polling" };
    if (this.queue.length >= 32)
      return { ok: false, error: "relay_busy: 32 tasks already queued for the stick" };
    const task = { id: crypto.randomUUID(), tool: name, arguments: args || {} };
    // Byte budget too: 32 queued write chunks at the 17 MiB body cap
    // would pin ~544 MiB in the Durable Object.
    task.bytes = JSON.stringify(task).length;
    const outstanding = [...this.queue, ...this.inFlight.values()]
      .reduce((sum, t) => sum + (t.bytes || 0), 0);
    if (outstanding + task.bytes > 32 * 1024 * 1024)
      return { ok: false,
        error: "relay_busy: queued task bytes exceed 32 MiB" };
    const result = new Promise((resolve) => {
      this.waiters.set(task.id, {
        resolve, timer: null, name,
        timeoutMs: this.timeoutMs(name, args),
      });
    });
    // Newest held poll wins: after an agent restart the fresh poll is
    // the live one, and older held polls stay parked for the next task
    // instead of being overwritten and starved until their timeout.
    const waiter = this.pollWaiters.pop();
    if (waiter) {
      clearTimeout(waiter.timer);
      waiter.resolve(this.dispatch(task));
    } else {
      this.queue.push(task);
      this.armTimer(task, "queue");
    }
    return result;
  }

  async mcp(request) {
    const rpc = await request.json().catch(() => null);
    if (!rpc || rpc.jsonrpc !== "2.0") return json({ error: "bad jsonrpc" }, 400);
    const reply = (result) => json({ jsonrpc: "2.0", id: rpc.id ?? null, result });
    if (rpc.method === "initialize") {
      // Negotiate, never echo: an unsupported client version gets the
      // newest version this server actually speaks.
      const asked = rpc.params?.protocolVersion;
      return reply({
        protocolVersion: SUPPORTED_PROTOCOLS.includes(asked)
          ? asked : SUPPORTED_PROTOCOLS[0],
        capabilities: { tools: {} },
        serverInfo: { name: "ordax-stick-mcp", version: "1.0.0" },
      });
    }
    // Notifications carry no id and must never be answered (JSON-RPC):
    // initialized, cancelled, progress, ... all just get the 202.
    if (typeof rpc.method === "string" &&
        rpc.method.startsWith("notifications/") && rpc.id === undefined)
      return new Response(null, { status: 202 });
    if (rpc.method === "ping") return reply({});
    if (rpc.method === "tools/list") return reply({ tools: TOOLS });
    if (rpc.method === "tools/call") {
      const { name, arguments: args } = rpc.params || {};
      if (!TOOLS.some((t) => t.name === name))
        return reply({ content: [{ type: "text", text: `unknown tool: ${name}` }], isError: true });
      if (args !== undefined &&
          (typeof args !== "object" || args === null || Array.isArray(args)))
        return reply({ content: [{ type: "text",
          text: `invalid arguments for ${name}: expected an object` }],
          isError: true });
      const outcome = await this.callTool(name, args);
      const text = outcome.ok
        ? (typeof outcome.result === "string" ? outcome.result : JSON.stringify(outcome.result, null, 2))
        : `error: ${outcome.error}`;
      return reply({ content: [{ type: "text", text }], isError: !outcome.ok });
    }
    return json({ jsonrpc: "2.0", id: rpc.id ?? null,
      error: { code: -32601, message: `method not found: ${rpc.method}` } });
  }
}

const MAX_BODY_BYTES = 17 * 1024 * 1024; // LAN cap (16 MiB) + JSON envelope

// Content-Length is only a claim: a chunked body declares nothing and
// request.json() in the Durable Object would buffer it unbounded. Read
// the body here with a hard cap and hand the object a fresh request.
async function readBounded(request) {
  if (!request.body) return { request, tooLarge: false };
  const reader = request.body.getReader();
  const chunks = [];
  let total = 0;
  for (;;) {
    const { done, value } = await reader.read();
    if (done) break;
    total += value.byteLength;
    if (total > MAX_BODY_BYTES) {
      await reader.cancel().catch(() => {});
      return { request: null, tooLarge: true };
    }
    chunks.push(value);
  }
  const body = new Uint8Array(total);
  let at = 0;
  for (const chunk of chunks) { body.set(chunk, at); at += chunk.byteLength; }
  return {
    request: new Request(request.url, {
      method: request.method, headers: request.headers, body,
    }),
    tooLarge: false,
  };
}

export default {
  async fetch(request, env) {
    const url = new URL(request.url);
    if (url.pathname === "/health")
      return json({ ok: true, service: "ordax-stick-mcp" });
    if (!["/mcp", "/agent/poll", "/agent/result"].includes(url.pathname))
      return json({ error: "not found" }, 404);
    if (request.method !== "POST")
      return json({ error: "method not allowed" }, 405);
    const declared = Number(request.headers.get("Content-Length") || 0);
    if (Number.isFinite(declared) && declared > MAX_BODY_BYTES)
      return json({ error: "request too large" }, 413);
    // Fail closed: without the configured secret there is no owner key to
    // match, so nothing is routed (never accept an arbitrary bearer).
    if (!env.ORDAX_STICK_MCP_KEY)
      return json({ error: "relay secret not configured" }, 503);
    const hash = await keyHash(request);
    if (!hash) return json({ error: "missing or short bearer key" }, 401);
    const expected = await keyHash(new Request(request.url, {
      headers: { Authorization: `Bearer ${env.ORDAX_STICK_MCP_KEY}` } }));
    if (!timingSafeEqualHex(hash, expected)) return json({ error: "unauthorized" }, 401);
    const bounded = await readBounded(request);
    if (bounded.tooLarge)
      return json({ error: "request too large" }, 413);
    const stub = env.STICK.get(env.STICK.idFromName(hash));
    return stub.fetch(bounded.request);
  },
};
