import assert from "node:assert/strict";
import { readdir, readFile } from "node:fs/promises";
import test from "node:test";
import { resolveHomeScene } from "../system/services/surface/home-scene.mjs";
import { getFirstPartyAppDeliveryPolicy } from "../system/services/apps/delivery-policy.mjs";

// Calendar/agenda sweep: calendar copy may only appear where a real port
// backs it — the owner-direct calendarContacts port (local events/contacts
// in state) or the honest "no authorized agenda connected" state and
// labeled fictional examples. The store calendar app stays external
// on-demand; local owner controls are not that promise.

const ALLOWED = new Map([
  // Owner-direct local calendar/contacts controls, backed by the
  // calendarContacts port in owner-direct.mjs (verified below).
  ["system/surface/ui/calendar-contacts-controls.mjs", /calendar|agenda|compromisso|appointment/i],
  // Its page among the System tools.
  ["system/surface/ui/system-tools.mjs", /calendar/],
  // Fictional, opt-in Space presentation example (featured app id only).
  ["system/surface/ui/spaces/presentation/examples.mjs", /"calendar"/],
  // Honest unavailable state: no authorized agenda in this session.
  ["system/surface/workspace/components/central/meridian-home.tsx", /webHome\.horizon\.empty/],
  // Planned-feature preview dialog: no real commitment is changed.
  ["system/surface/workspace/components/central/central.tsx", /compromisso real é alterado/],
]);

async function* walk(dir) {
  for (const entry of await readdir(dir, { withFileTypes: true })) {
    const path = `${dir}/${entry.name}`;
    if (entry.isDirectory()) yield* walk(path);
    else if (/\.(mjs|tsx|ts|js)$/.test(entry.name)) yield path;
  }
}

test("no calendar/agenda promise without a port in ui+workspace", async () => {
  const ownerDirect = await readFile(
    new URL("../system/composition/native/owner-direct.mjs", import.meta.url), "utf8");
  assert.match(ownerDirect, /calendarContacts/, "calendar controls require the owner port");
  const offenders = [];
  for (const base of ["system/surface/ui", "system/surface/workspace"]) {
    for await (const path of walk(new URL(`../${base}`, import.meta.url).pathname)) {
      const rel = path.slice(path.indexOf("system/surface/"));
      const text = await readFile(path, "utf8");
      for (const line of text.split("\n")) {
        if (!/calendar|agenda|compromisso|appointment/i.test(line)) continue;
        const allowed = ALLOWED.get(rel);
        if (!allowed || !allowed.test(line)) offenders.push(`${rel}: ${line.trim().slice(0, 120)}`);
      }
    }
  }
  assert.deepEqual(offenders, [], "calendar/agenda copy appeared without an agenda port");
});

test("calendar app stays external on-demand, never a Surface promise", () => {
  const policy = getFirstPartyAppDeliveryPolicy("calendar");
  assert.equal(policy.deliveryClass, "on-demand");
  assert.equal(policy.discovery, "store-only");
  assert.equal(policy.removable, true);
});

test("today and greeting follow the regional time zone across midnight", async () => {
  const fmt = (timeZone) => new Intl.DateTimeFormat("pt-BR", {
    timeZone, weekday: "long", day: "numeric", month: "long", year: "numeric",
  });
  // 02:30Z is still the previous day in São Paulo/Rio Branco, already
  // morning of the next day in Tokyo: "today" must not be the UTC day.
  const instant = new Date("2026-12-11T02:30:00Z");
  assert.match(fmt("America/Sao_Paulo").format(instant), /10 de dezembro de 2026/);
  assert.match(fmt("America/Rio_Branco").format(instant), /10 de dezembro de 2026/);
  assert.match(fmt("Asia/Tokyo").format(instant), /11 de dezembro de 2026/);
  assert.equal(resolveHomeScene(instant, "America/Sao_Paulo").greetingId,
    "shell.home.greeting.evening");
  assert.equal(resolveHomeScene(instant, "Asia/Tokyo").greetingId,
    "shell.home.greeting.morning");
  // Leap day stays on the right calendar day.
  assert.match(fmt("America/Sao_Paulo").format(new Date("2024-02-29T12:00:00Z")),
    /29 de fevereiro de 2024/);

  // Both date owners must format with the regional time zone, never the
  // host/UTC default, so the displayed day cannot drift from the greeting.
  const home = await readFile(
    new URL("../system/surface/workspace/components/central/meridian-home.tsx", import.meta.url),
    "utf8",
  );
  assert.match(home, /DateTimeFormat\(locale,\{timeZone,weekday:'long'/);
  const shell = await readFile(
    new URL("../system/surface/ui/desktop-shell.mjs", import.meta.url),
    "utf8",
  );
  assert.match(shell, /dateFormatter = new Intl\.DateTimeFormat\(locale, \{\s*timeZone, weekday: "long"/);
  assert.match(shell, /homeDateFormatter = new Intl\.DateTimeFormat\(locale, \{\s*timeZone, weekday: "long"/);
});
