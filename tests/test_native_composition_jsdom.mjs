import assert from "node:assert/strict";
import { readFile } from "node:fs/promises";
import test from "node:test";

const read = (path) => readFile(new URL(`../${path}`, import.meta.url), "utf8");

function requiredNames(source) {
  const match = source.match(/const required = \[([\s\S]*?)\];/);
  assert.ok(match, "required assertion list exists");
  return [...match[1].matchAll(/'([A-Za-z]+)'/g)].map((entry) => entry[1]);
}

test("jsdom and Chromium native composition proofs assert the same contract", async () => {
  const [chromium, jsdom] = await Promise.all([
    read("tools/surface-native/native-composition-browser-smoke.mjs"),
    read("tools/surface-native/native-composition-jsdom.mjs"),
  ]);
  const chromiumRequired = requiredNames(chromium);
  // Chromium appends disposeWithoutError after the pagehide dispatch.
  assert.match(chromium, /required\.push\('disposeWithoutError'\)/);
  assert.deepEqual(requiredNames(jsdom), [...chromiumRequired, "disposeWithoutError"]);
});

test("both proofs run on the canonical loopback origin the composition requires", async () => {
  const [chromium, jsdom, origin] = await Promise.all([
    read("tools/surface-native/native-composition-browser-smoke.mjs"),
    read("tools/surface-native/native-composition-jsdom.mjs"),
    read("system/adapters/native/component-slot-origin.mjs"),
  ]);
  assert.match(origin, /location\.hostname !== "127\.0\.0\.1"/);
  assert.match(chromium, /originServer\.listen\(0, '127\.0\.0\.1'/);
  assert.match(chromium, /Page\.navigate/);
  assert.match(jsdom, /http:\/\/127\.0\.0\.1:\d+/);
  // Neither proof may fake the host bridge: USB path, no desktop host.
  assert.doesNotMatch(chromium, /data-ordax-native-host-bridge/);
  assert.doesNotMatch(jsdom, /data-ordax-native-host-bridge/);
});

test("both proofs find First Run on document.body and poll deferred mounts", async () => {
  const [chromium, jsdom, firstRun] = await Promise.all([
    read("tools/surface-native/native-composition-browser-smoke.mjs"),
    read("tools/surface-native/native-composition-jsdom.mjs"),
    read("system/surface/ui/first-run.mjs"),
  ]);
  assert.match(firstRun, /documentObject\.body\.append\(overlay\)/);
  for (const source of [chromium, jsdom]) {
    assert.match(source, /document\.querySelector\('\.ordax-first-run'\)/);
    assert.doesNotMatch(source, /root\.querySelector\('\.ordax-first-run'\)/);
    assert.match(source, /data-space-switcher-toggle/);
    assert.match(source, /while \(Date\.now\(\) < deadline && !mounted\(\)\)/);
  }
});
