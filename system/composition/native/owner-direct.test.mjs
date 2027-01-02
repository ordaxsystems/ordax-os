import test from "node:test";
import assert from "node:assert/strict";

import { createOwnerSystemPorts } from "./owner-direct.mjs";

// A porta do terminal fala com o host por fetch JSON: o teste grava
// os corpos enviados e confere o protocolo — a porta padrão tem que
// ser byte a byte o protocolo antigo (sem campo session), e a porta
// de sessão nomeia a sessão e dá namespace aos commandIds.
function makePorts() {
  const sent = [];
  const windowRef = {
    fetch: async (path, init) => {
      sent.push({ path, body: JSON.parse(init.body) });
      return { ok: true, json: async () => ({ ok: true }) };
    },
  };
  return { ports: createOwnerSystemPorts(windowRef), sent };
}

test("porta padrão fala o protocolo original, sem session", async () => {
  const { ports, sent } = makePorts();
  await ports.terminal.run("ls", "cmd-1");
  await ports.terminal.cancel("cmd-1");
  await ports.terminal.list("docs");
  await ports.terminal.cwd();
  assert.deepEqual(sent.map((item) => item.body), [
    { command: "ls", commandId: "cmd-1" },
    { action: "cancel", commandId: "cmd-1" },
    { action: "list", path: "docs" },
    { action: "cwd" },
  ]);
  assert.ok(sent.every((item) => item.path === "/__ordax/native/terminal"));
});

test("porta de sessão nomeia a sessão e dá namespace ao commandId", async () => {
  const { ports, sent } = makePorts();
  const session = ports.terminalSession("tab-2");
  await session.run("ls", "cmd-1");
  await session.cancel("cmd-1");
  await session.list("docs");
  await session.cwd();
  await session.close();
  assert.deepEqual(sent.map((item) => item.body), [
    { command: "ls", commandId: "tab-2--cmd-1", session: "tab-2" },
    { action: "cancel", commandId: "tab-2--cmd-1", session: "tab-2" },
    { action: "list", path: "docs", session: "tab-2" },
    { action: "cwd", session: "tab-2" },
    { action: "close", session: "tab-2" },
  ]);
});

test("sessões diferentes não colidem no commandId", async () => {
  const { ports, sent } = makePorts();
  await ports.terminalSession("tab-1").run("sleep 9", "cmd-1");
  await ports.terminalSession("tab-2").run("sleep 9", "cmd-1");
  const ids = sent.map((item) => item.body.commandId);
  assert.deepEqual(ids, ["tab-1--cmd-1", "tab-2--cmd-1"]);
  assert.equal(new Set(ids).size, 2);
});
