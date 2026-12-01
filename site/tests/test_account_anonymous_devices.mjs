import assert from "node:assert/strict";
import test from "node:test";
import { readFileSync } from "node:fs";

const source = readFileSync(new URL("../public/assets/account-portal.js", import.meta.url), "utf8").replace(/\r\n/g, "\n");
const start = source.indexOf("  function devices() {");
const end = source.indexOf("\n  async function downloadAccountData()", start);
assert.ok(start >= 0 && end > start, "canonical devices section renderer missing");
const devices = source.slice(start, end);

test("anonymous device page explains sign-in instead of reporting a false unavailable inventory", () => {
  assert.match(devices, /session\.status === "anonymous"/);
  assert.match(devices, /Entre na sua Conta OrdaX/);
  assert.match(devices, /A lista de computadores conectados ao OrdaX MCP aparece depois que você entrar/);
  assert.match(devices, /href="\/login\/"/);
});

test("authenticated device page retains the canonical Platform inventory and Owner controls", () => {
  assert.match(devices, /mcpDeviceRecords\(\)/);
  assert.match(devices, /mcpAuthorityPanel\(\)/);
  assert.doesNotMatch(devices, /mcpProjectPanel|mcpGithubPanel|mcpProjectOnboarding/);
  assert.doesNotMatch(source, /mcpProjectPanel|mcpGithubPanel|data-mcp-project|data-mcp-github/);
});
