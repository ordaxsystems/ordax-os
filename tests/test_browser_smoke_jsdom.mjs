import test from "node:test";
import assert from "node:assert/strict";
import { spawnSync } from "node:child_process";
import { readFileSync } from "node:fs";
import { nativeStylesheetPaths } from "../tools/browser-proof/native-stylesheets.mjs";

// The Chromium smoke is the layout proof, but it only runs in CI. This
// test runs the identical proof body (browser-smoke-proof.mjs, 91
// result fields / 86 required assertions) under jsdom against the real
// modules and the real index.html cascade, so shell regressions fail
// locally instead of first appearing in the Chromium job.
test("browser smoke proof passes under jsdom at every Chromium viewport", () => {
  const run = spawnSync(
    process.execPath,
    ["tools/surface-native/browser-smoke-jsdom.mjs"],
    { encoding: "utf8", timeout: 180_000 },
  );
  assert.equal(run.status, 0, `${run.stdout}\n${run.stderr}`);
  for (const viewport of ["1280x800", "390x844", "320x568", "844x390"]) {
    assert.match(run.stdout, new RegExp(`"viewport":"${viewport}","launcherApps":\\d+,"requiredPass":86,"requiredTotal":86,"failed":\\[\\]`));
  }
  assert.match(run.stdout, /NATIVE_SHARED_SHELL_JSDOM_PROOF=PASS/);
});

test("browser proofs derive stylesheets from the composition index, not a copy", async () => {
  const paths = await nativeStylesheetPaths(process.cwd(), {
    extra: [{ after: "system/surface/ui/boot-screen.css", path: "system/surface/ui/first-run.css" }],
  });
  const html = readFileSync("system/composition/native/index.html", "utf8");
  const hrefs = [...html.matchAll(/<link\b[^>]*\bhref="([^"]+\.css)"/g)].map((match) => match[1]);
  // Every shipped sheet (eager + deferred preload) is in the proof
  // cascade, in index order, plus the conditional first-run sheet
  // right after boot-screen. The hardcoded copies this replaced had
  // drifted to 16/23 of the shipped sheets.
  assert.equal(paths.length, hrefs.length + 1);
  assert.equal(paths[paths.indexOf("system/surface/ui/boot-screen.css") + 1],
    "system/surface/ui/first-run.css");
  for (const path of [
    "system/surface/ui/accessibility.css",
    "system/surface/ui/meridian.css",
    "system/surface/ui/central.css",
  ]) {
    assert.ok(paths.includes(path), `missing ${path}`);
  }
  assert.deepEqual(paths.slice(-2), ["system/surface/ui/central.css", "system/surface/ui/ring-look.css"]);
  for (const smoke of [
    "tools/surface-native/browser-smoke.mjs",
    "tools/surface-native/native-composition-browser-smoke.mjs",
  ]) {
    const source = readFileSync(smoke, "utf8");
    assert.match(source, /nativeStylesheetPaths\(bundleDir/);
    assert.doesNotMatch(source, /const CSS_FILES = \[/);
  }
});
