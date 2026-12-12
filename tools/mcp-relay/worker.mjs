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
  ["logs", "Tail known logs: update, mcp_launcher, network_broker, host",
    { name: { type: "string" }, lines: { type: "number" } }],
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

const json = (obj, status = 200) =>
  new Response(JSON.stringify(obj), { status, headers: { "Content-Type": "application/json" } });

export class Stick {
  constructor() {
    this.queue = [];        // tasks waiting for the agent
    this.waiters = new Map(); // task id -> resolve(result)
    this.pollWaiter = null; // resolve(task) for a held long-poll
    this.lastSeen = 0;
    this.info = null;
  }

  async fetch(request) {
    const url = new URL(request.url);
    if (url.pathname === "/agent/poll") {
      const body = await request.json().catch(() => ({}));
      this.lastSeen = Date.now();
      this.info = body.info || this.info;
      if (this.queue.length) return json({ task: this.queue.shift() });
      const task = await new Promise((resolve) => {
        this.pollWaiter = resolve;
        setTimeout(() => { if (this.pollWaiter === resolve) this.pollWaiter = null; resolve(null); }, 25000);
      });
      this.lastSeen = Date.now();
      return json({ task });
    }
    if (url.pathname === "/agent/result") {
      const body = await request.json().catch(() => ({}));
      this.lastSeen = Date.now();
      const resolve = this.waiters.get(body.id);
      if (resolve) { this.waiters.delete(body.id); resolve(body); }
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
    if (Number.isFinite(asked) && asked > 0)
      return Math.min(Math.max(asked + 30, 120), 660) * 1000;
    return 120000;
  }

  async callTool(name, args) {
    if (Date.now() - this.lastSeen > 90000)
      return { ok: false, error: "stick_offline: agent not polling" };
    if (this.queue.length >= 32)
      return { ok: false, error: "relay_busy: 32 tasks already queued for the stick" };
    const task = { id: crypto.randomUUID(), tool: name, arguments: args || {} };
    const timeoutMs = this.timeoutMs(name, args);
    const result = new Promise((resolve) => {
      this.waiters.set(task.id, resolve);
      setTimeout(() => {
        if (!this.waiters.delete(task.id)) return;
        // Drop the task if the agent never picked it up: executing a
        // stale command minutes later, with nobody listening, is worse
        // than not executing it. If it is already running on the stick
        // it finishes there; only the answer is lost, and we say so.
        const queuedAt = this.queue.findIndex((t) => t.id === task.id);
        const dropped = queuedAt >= 0;
        if (dropped) this.queue.splice(queuedAt, 1);
        resolve({ ok: false, error:
          `relay_timeout: ${name} did not answer in ${timeoutMs / 1000}s` +
          (dropped ? " (task dropped before the agent picked it up)"
                   : " (task may still be running on the stick; use process_start for long work)") });
      }, timeoutMs);
    });
    if (this.pollWaiter) { const wake = this.pollWaiter; this.pollWaiter = null; wake(task); }
    else this.queue.push(task);
    return result;
  }

  async mcp(request) {
    const rpc = await request.json().catch(() => null);
    if (!rpc || rpc.jsonrpc !== "2.0") return json({ error: "bad jsonrpc" }, 400);
    const reply = (result) => json({ jsonrpc: "2.0", id: rpc.id ?? null, result });
    if (rpc.method === "initialize")
      return reply({
        protocolVersion: rpc.params?.protocolVersion || "2025-03-26",
        capabilities: { tools: {} },
        serverInfo: { name: "ordax-stick-mcp", version: "1.0.0" },
      });
    if (rpc.method === "notifications/initialized") return new Response(null, { status: 202 });
    if (rpc.method === "ping") return reply({});
    if (rpc.method === "tools/list") return reply({ tools: TOOLS });
    if (rpc.method === "tools/call") {
      const { name, arguments: args } = rpc.params || {};
      if (!TOOLS.some((t) => t.name === name))
        return reply({ content: [{ type: "text", text: `unknown tool: ${name}` }], isError: true });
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
    if (hash !== expected) return json({ error: "unauthorized" }, 401);
    const stub = env.STICK.get(env.STICK.idFromName(hash));
    return stub.fetch(request);
  },
};
