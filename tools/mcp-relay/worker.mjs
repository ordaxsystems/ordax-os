// OrdaX stick MCP relay: routes MCP calls to the stick agent by key hash.
// The same ORDAX_STICK_MCP_KEY secret is seeded into the stick image,
// configured here as a Worker secret, and held by Muse's connector.
// The owner types nothing anywhere.
const TOOLS = [
  ["system_info", "Stick system info: hostname, kernel, checkout HEAD, uptime", {}],
  ["terminal_exec", "Run a shell command on the stick (sh -c)",
    { command: { type: "string" }, timeout_seconds: { type: "number" } }, ["command"]],
  ["list_directory", "List a directory on the stick", { path: { type: "string" } }],
  ["read_text_file", "Read a text file on the stick",
    { path: { type: "string" } }, ["path"]],
  ["write_text_file", "Write a text file on the stick",
    { path: { type: "string" }, content: { type: "string" } }, ["path", "content"]],
  ["process_list", "List processes on the stick", {}],
  ["git_status", "git status of the OrdaX checkout on the stick", {}],
  ["screenshot", "Screenshot PNG base64 if grim exists on the host", {}],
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

  async callTool(name, args) {
    if (Date.now() - this.lastSeen > 90000)
      return { ok: false, error: "stick offline (agent not polling)" };
    const task = { id: crypto.randomUUID(), tool: name, arguments: args || {} };
    const result = new Promise((resolve) => {
      this.waiters.set(task.id, resolve);
      setTimeout(() => {
        if (this.waiters.delete(task.id))
          resolve({ ok: false, error: "stick did not answer in 120s" });
      }, 120000);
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

export default {
  async fetch(request, env) {
    const url = new URL(request.url);
    if (url.pathname === "/health")
      return json({ ok: true, service: "ordax-stick-mcp" });
    if (!["/mcp", "/agent/poll", "/agent/result"].includes(url.pathname))
      return json({ error: "not found" }, 404);
    const hash = await keyHash(request);
    if (!hash) return json({ error: "missing or short bearer key" }, 401);
    if (env.ORDAX_STICK_MCP_KEY) {
      const expected = await keyHash(new Request(request.url, {
        headers: { Authorization: `Bearer ${env.ORDAX_STICK_MCP_KEY}` } }));
      if (hash !== expected) return json({ error: "unauthorized" }, 401);
    }
    const stub = env.STICK.get(env.STICK.idFromName(hash));
    return stub.fetch(request);
  },
};
