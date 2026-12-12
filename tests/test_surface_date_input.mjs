// Date/time entry trap: apart from the one named allowlist entry below, the
// Surface has no free-form date, time or duration field, so an invalid date,
// an ambiguous day/month order, 24:00 or a leap day cannot be typed anywhere.
// The other date/time-adjacent controls are closed choice sets (regional
// time zone; journey expiry/duration), whose values are validated against
// the set. Adding a free-form date/time input must come with validation and
// an update to this inventory, not silently.
import assert from "node:assert/strict";
import { readdirSync, readFileSync } from "node:fs";
import { join } from "node:path";
import test from "node:test";
import { fileURLToPath } from "node:url";

import {
  REGIONAL_TIME_ZONE_OPTIONS,
  isSupportedRegionalTimeZone,
  regionalTimeZonePreference,
} from "../system/services/preferences/regional.mjs";

const root = fileURLToPath(new URL("..", import.meta.url));
const SOURCE_DIRS = ["system/surface/ui", "system/surface/workspace"];
const SOURCE_EXT = /\.(mjs|js|tsx|ts|jsx|html)$/;

function sourceFiles() {
  const files = [];
  for (const dir of SOURCE_DIRS) {
    const walk = (current) => {
      for (const entry of readdirSync(join(root, current), { withFileTypes: true })) {
        const rel = join(current, entry.name);
        if (entry.isDirectory()) walk(rel);
        else if (SOURCE_EXT.test(entry.name)) files.push(rel);
      }
    };
    walk(dir);
  }
  return files.sort();
}

const FREE_FORM_TYPES = ["date", "time", "datetime-local", "month", "week", "number"];

// Named allowlist, pinned to the exact single occurrence each entry excuses:
// a second occurrence in the same file, or the same kind anywhere else, is
// still an offender.
const ALLOWLIST = [
  {
    file: "system/surface/ui/owner-media-controls.mjs",
    kind: "contenteditable",
    // Focus guard only: the keyboard-shortcut handler ignores keystrokes
    // aimed at an editable element. It creates no contenteditable element;
    // the selector string is the file's sole mention of the word.
    pinned: /target\?\.closest\?\.\("input, textarea, select, \[contenteditable\]"\)/g,
    mentions: /contenteditable/gi,
  },
  {
    file: "system/surface/ui/owner-notes-controls.mjs",
    kind: "type=date",
    // Owner-local task due date (notes/tasks, no account): the native date
    // picker yields "" or a valid YYYY-MM-DD, never free-form text, so no
    // ambiguous day/month order reaches the port. The field is optional
    // (taskDue.value || null) and goes through the injected notesTasks
    // port, whose host is the authority and whose errors surface named in
    // the UI instead of as success. Not a system date/time setting.
    pinned: /taskDue\.type = "date";/g,
    mentions: /type\s*[:=]\s*["']date["']/g,
  },
];

test("no free-form date/time/duration input exists in ui or workspace", () => {
  const offenders = [];
  let inputs = 0;
  for (const file of sourceFiles()) {
    const text = readFileSync(join(root, file), "utf8");
    inputs += (text.match(/<input\b|createElement\(["']input["']\)|make\([^,]+,\s*["']input["']/g) ?? []).length;
    const found = [];
    for (const type of FREE_FORM_TYPES) {
      const patterns = [
        new RegExp(`<input[^>]*type=["']${type}["']`),
        new RegExp(`\\.type\\s*=\\s*["']${type}["']`),
        new RegExp(`type:\\s*["']${type}["']`),
      ];
      if (patterns.some((pattern) => pattern.test(text))) found.push(`type=${type}`);
    }
    if (/contentEditable|contenteditable/.test(text)) found.push("contenteditable");
    for (const kind of found) {
      const allowed = ALLOWLIST.find((entry) => entry.file === file && entry.kind === kind);
      const excused = allowed
        && (text.match(allowed.pinned) ?? []).length === 1
        && (text.match(allowed.mentions) ?? []).length === 1;
      if (!excused) offenders.push(`${file}: ${kind}`);
    }
  }
  assert.ok(inputs >= 30, `inventory should see the real inputs, saw ${inputs}`);
  assert.deepEqual(offenders, []);
});

test("allowlisted owner task due date stays optional and port-bound", () => {
  const notes = readFileSync(join(root, "system/surface/ui/owner-notes-controls.mjs"), "utf8");
  assert.match(notes, /port\.createTask\(title, taskDue\.value \|\| null, ""\)/);
  const media = readFileSync(join(root, "system/surface/ui/owner-media-controls.mjs"), "utf8");
  assert.doesNotMatch(media, /contentEditable\s*=|setAttribute\(["']contenteditable["']/);
});

test("journey expiry and duration are closed choice sets, never typed", () => {
  const scenarios = readFileSync(join(root, "system/surface/ui/journeys/scenarios.mjs"), "utf8");
  const segment = (id) => {
    const start = scenarios.indexOf(`choice('${id}'`);
    assert.ok(start >= 0, `${id} choice must exist`);
    return scenarios.slice(start, start + 320);
  };
  const values = (text) => [...text.matchAll(/\[\['([\w-]+)',|\], \['([\w-]+)',/g)]
    .map((item) => item[1] ?? item[2]);
  assert.deepEqual(values(segment("expiry")), ["session", "day"]);
  assert.deepEqual(values(segment("duration")), ["session"]);
});

test("regional time zone is a closed set and rejects anything outside it", () => {
  assert.ok(REGIONAL_TIME_ZONE_OPTIONS.length > 0);
  for (const option of REGIONAL_TIME_ZONE_OPTIONS) {
    assert.equal(isSupportedRegionalTimeZone(option.value), true);
    assert.equal(regionalTimeZonePreference.validate(option.value), option.value);
    // Every offered zone is a real IANA zone the platform can format with.
    assert.doesNotThrow(() => new Intl.DateTimeFormat("pt-BR", { timeZone: option.value }));
  }
  for (const invalid of ["24:00", "2026-02-29", "America/Nowhere", "", null, undefined, 0]) {
    assert.equal(isSupportedRegionalTimeZone(invalid), false, String(invalid));
    assert.throws(() => regionalTimeZonePreference.validate(invalid), TypeError, String(invalid));
  }
});