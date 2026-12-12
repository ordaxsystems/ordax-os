import assert from "node:assert/strict";
import test from "node:test";
import { readFile } from "node:fs/promises";

// Copy/export fidelity: the Intelligence result content lives in one SSOT
// (lib/intelligence/demo.ts) consumed by both the result views and
// entryToText, so "Copiar resultado" can never drop what is on screen
// (gallery/report/document/project once copied only header + notice, and
// the mission copied its raw English phase).
const CONTENTS = ["recipeContent", "galleryCaptionIds", "reportContent", "documentContent", "projectContent", "missionContent"];

test("result views and copy/export consume the same content SSOT", async () => {
  const [demo, results, exporter] = await Promise.all([
    readFile(new URL("../system/surface/workspace/lib/intelligence/demo.ts", import.meta.url), "utf8"),
    readFile(new URL("../system/surface/workspace/components/intelligence/results.tsx", import.meta.url), "utf8"),
    readFile(new URL("../system/surface/workspace/lib/intelligence/export.ts", import.meta.url), "utf8"),
  ]);
  for (const name of CONTENTS) {
    assert.match(demo, new RegExp(`export const ${name}\\b`), `${name} defined in demo SSOT`);
    assert.ok(results.includes(name), `${name} rendered by result views`);
    assert.ok(exporter.includes(name), `${name} written by copy/export`);
  }
  assert.doesNotMatch(exporter, /Estado da missão: \$\{e\.mission\.phase\}/, "mission phase is labelled, never raw");
  assert.match(exporter, /missionContent\.phaseLabel\[e\.mission\.phase\]/);
});

test("no paste interception or rich-text injection surface in ui/workspace", async () => {
  const { execFile } = await import("node:child_process");
  const { promisify } = await import("node:util");
  const root = new URL("../system/surface/", import.meta.url).pathname;
  const out = await promisify(execFile)("grep", ["-rnE", "onPaste|clipboardData|contentEditable", `${root}ui`, `${root}workspace`]).catch((e) => e);
  assert.equal(out.stdout ?? "", "", "paste stays native text in input/textarea");
});
