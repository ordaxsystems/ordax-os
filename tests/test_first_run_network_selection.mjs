import test from "node:test";
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { resolveFirstRunNetworkSelection } from "../system/surface/ui/first-run-presentation-state.mjs";

const src = readFileSync(new URL("../system/surface/ui/first-run.mjs", import.meta.url), "utf8");

const entry = (ssid, extra = {}) => ({ ssid, signalDbm: -55, connected: false, saved: false, ...extra });
const snapshot = (networks) => ({ networks, currentSsid: null });

test("transient scan that omits the selected SSID keeps the retained entry", () => {
  const retained = entry("Casa João");
  // Empty sample and sample with only other networks: no evidence of removal.
  assert.equal(resolveFirstRunNetworkSelection("Casa João", retained, snapshot([])), retained);
  assert.equal(
    resolveFirstRunNetworkSelection("Casa João", retained, snapshot([entry("Vizinho")])),
    retained,
  );
});

test("a live entry wins over the retained one (fresh flags reach the form)", () => {
  const retained = entry("Casa João", { saved: false });
  const live = entry("Casa João", { saved: true, signalDbm: -40 });
  assert.equal(resolveFirstRunNetworkSelection("Casa João", retained, snapshot([live])), live);
});

test("no selection or mismatched retained entry resolves to nothing", () => {
  assert.equal(resolveFirstRunNetworkSelection(null, entry("Casa João"), snapshot([])), null);
  assert.equal(resolveFirstRunNetworkSelection("", entry("Casa João"), snapshot([])), null);
  assert.equal(resolveFirstRunNetworkSelection("Casa João", entry("Outra"), snapshot([])), null);
  assert.equal(resolveFirstRunNetworkSelection("Casa João", null, snapshot([])), null);
});

test("wizard never destroys selection/password on a refresh sample", () => {
  assert.doesNotMatch(src, /!networkSnapshot\.networks\.some\(\(entry\) => entry\.ssid === selectedSsid\)/);
  const refresh = src.slice(src.indexOf("const refreshNetwork"), src.indexOf("const connectNetwork"));
  assert.doesNotMatch(refresh, /selectedSsid = null/);
  assert.doesNotMatch(refresh, /passwordDraft = ""/);
  assert.match(refresh, /selectedNetworkEntry = live/);
});

test("render and selection go through the retained-entry resolver", () => {
  assert.match(src, /resolveFirstRunNetworkSelection\(selectedSsid, selectedNetworkEntry, networkSnapshot\)/);
  const select = src.slice(src.indexOf('kind === "network-select"'), src.indexOf('kind === "network-password"'));
  assert.match(select, /selectedNetworkEntry = networkSnapshot\?\.networks\.find/);
});

test("a confirmed connect clears selection and retained entry together", () => {
  const clears = src.match(/selectedSsid = null;\n\s+selectedNetworkEntry = null;/g) ?? [];
  assert.equal(clears.length, 2, "direct connect success and poll success");
});
