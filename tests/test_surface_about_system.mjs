import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import test from "node:test";

import { shortSha } from "../system/services/update/presentation.mjs";

const source = readFileSync(
  new URL("../system/surface/ui/system-overview-controls.mjs", import.meta.url),
  "utf8",
);

test("about shows the technical commit its copy promises", () => {
  // The delivery description states the SHA identifies the exact build;
  // the About section must render that commit, not only the number.
  assert.match(source, /const renderAbout[\s\S]*?deliveryLabel\(updateSnapshot\.deliveryNumber\)\} · \$\{shortSha\(updateSnapshot\.sourceSha\)\}/);
  assert.match(source, /t\("system\.updates\.fact\.commit"\)/);
  assert.equal(shortSha("557d0d9a5fd075232dad114c9597abfe5c6026a9"), "557d0d9a");
  assert.equal(shortSha("unavailable"), "—");
  assert.equal(shortSha(undefined), "—");
});

test("about unavailable only when neither delivery nor commit is reported", () => {
  assert.match(
    source,
    /detail: updateSnapshot \? [^\n]*: t\("system\.about\.delivery\.unavailable"\)/,
  );
  assert.match(source, /system\.overview\.delivery\.unnumbered/);
});

test("initial component snapshot is validated like subscribed updates", () => {
  assert.match(
    source,
    /validateComponentManagerSnapshot\(componentPort\.getSnapshot\(\)\)/,
  );
});
