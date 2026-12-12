import test from "node:test";
import assert from "node:assert/strict";
import { readFile } from "node:fs/promises";

// Unavailable-feature rule: a control gated by a missing host capability or
// service stays disabled with the reason on the control itself (accessible
// name or described-by hint), never as a clickable promise.
// Reason may be literal copy or a localized message id naming the
// unavailable/not-connected state (web.shell.*Unavailable / *DisabledAria).
const REASON = /aria-label=(?:"[^"]*(?:indispon|não conect)|\{`[^`]*(?:indispon|não conect)|\{t\('[^']*(?:Unavailable|DisabledAria|notConnected)')|title="[^"]*(?:indispon|não conect)|aria-describedby/;

test("bare disabled workspace buttons carry the unavailable reason", async () => {
  const source = await readFile(
    new URL("../system/surface/workspace/components/web/app-content.tsx", import.meta.url),
    "utf8",
  );
  const tags = source.match(/<Button[^>]*\bdisabled\b[^>]*>/g) ?? [];
  assert.ok(tags.length >= 7, `expected the unavailable controls, found ${tags.length}`);
  for (const tag of tags) {
    assert.match(tag, REASON, `disabled control without reason: ${tag}`);
  }
});

test("unsupported sign-in explains itself like registration does", async () => {
  const source = await readFile(
    new URL("../system/surface/workspace/components/central/primitives.tsx", import.meta.url),
    "utf8",
  );
  assert.match(source, /web\.central\.account\.signInUnavailable/); // Sign-in unavailable until the service confirms.
  assert.match(source, /aria-describedby=\{!actions\.supportedActions\.includes\('sign-in'\) \? signInHint/);
  assert.match(source, /web\.central\.account\.registerUnavailable/); // Registration unavailable until the service confirms.
});
