import test from "node:test";
import assert from "node:assert/strict";
import { readdirSync, readFileSync, statSync } from "node:fs";
import { join } from "node:path";
import { fileURLToPath } from "node:url";

// Visual-comfort sweep guard: the Surface has no night-light or physical
// brightness host port, preference or settings section today, and copy
// must not promise one. The one historical brightness promise
// (meridian.text.0874, the display journey detail) is owned by the
// display sweep fix in the queue; no other catalog key may promise
// brightness, and no key may promise a night light at all. Interface
// scale (display.scale) and text scale are the real comfort controls
// and are swept separately; appearance is light/dark only, with no
// automatic/system promise. A real night-light or brightness flow may
// only land together with its host port, a named state and an honest
// control that reaches the host.

const root = fileURLToPath(new URL("..", import.meta.url));

function walk(dir, out = []) {
  for (const entry of readdirSync(dir)) {
    const path = join(dir, entry);
    if (statSync(path).isDirectory()) walk(path, out);
    else out.push(path);
  }
  return out;
}

const surfaceCode = [
  ...walk(join(root, "system/surface/ui")),
  ...walk(join(root, "system/surface/workspace")),
].filter((path) => /\.(mjs|tsx|ts|js)$/.test(path));

test("no night-light or brightness port, API or control in Surface code", () => {
  const comfortApi =
    /nightLight|night-light|blueLight|blue-light|backlight|brightness|setBrightness|colorTemperature/i;
  const offenders = surfaceCode
    .filter((path) => comfortApi.test(readFileSync(path, "utf8")))
    .map((path) => path.slice(root.length));
  assert.deepEqual(offenders, []);
});

test("preference catalog has no comfort promise beyond scale and theme", async () => {
  const { listPreferenceDefinitions } = await import(
    "../system/services/preferences/catalog.mjs"
  );
  const ids = listPreferenceDefinitions().map((definition) => definition.id);
  assert.deepEqual(
    ids.filter((id) => /night|brightness|comfort|blue/i.test(id)),
    [],
  );
  const byId = new Map(
    listPreferenceDefinitions().map((definition) => [definition.id, definition]),
  );
  assert.deepEqual(
    byId.get("display.scale").options.map((option) => option.value),
    ["automatic", "compact", "standard", "comfortable", "large"],
  );
  // No automatic/system appearance is promised or offered.
  assert.deepEqual(
    byId.get("appearance.theme").options.map((option) => option.value),
    ["light", "dark"],
  );
});

test("catalog copy promises no night light and no new brightness", () => {
  const catalogFiles = walk(join(root, "system/services/i18n/catalog")).filter(
    (path) => path.endsWith(".mjs"),
  );
  const nightLight =
    /night light|luz noturna|luz nocturna|nachtlicht|veilleuse|luz azul|blue light/i;
  const brightness = /brilho|brightness|helligkeit|luminosité|brillo/i;
  const nightOffenders = [];
  const brightnessKeys = new Set();
  for (const path of catalogFiles) {
    for (const line of readFileSync(path, "utf8").split("\n")) {
      if (nightLight.test(line)) {
        nightOffenders.push(`${path.slice(root.length)}: ${line.trim()}`);
      }
      if (brightness.test(line)) {
        const key = line.match(/"([^"]+)":/)?.[1];
        brightnessKeys.add(key ?? line.trim());
      }
    }
  }
  assert.deepEqual(nightOffenders, []);
  // Only the known display-journey detail may mention brightness, and
  // the queued display fix removes even that; anything else is a new
  // promise without a port. The Web settings planned-body copy names
  // physical brightness only to say it stays a reference journey
  // without commands on the computer (explicit non-promise).
  assert.deepEqual(
    [...brightnessKeys].filter(
      (key) => key !== "meridian.text.0874"
        && key !== "web.settings.complete.plannedBody",
    ),
    [],
  );
});
