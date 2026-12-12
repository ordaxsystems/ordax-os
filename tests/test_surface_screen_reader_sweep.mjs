import test from "node:test";
import assert from "node:assert/strict";
import { readdirSync, readFileSync, statSync } from "node:fs";
import { join } from "node:path";
import { fileURLToPath } from "node:url";

// Screen reader / magnifier sweep guard: the Surface ships no screen
// reader or magnifier of its own. Two integrated owners legitimately
// name the host capability because they implement against it:
// accessibility-controls announces through aria-live regions for the
// host screen reader (with a real on/off toggle), and aura-content
// falls back to speechSynthesis to read a voice answer aloud when no
// host TTS engine exists. Everywhere else, no copy may promise one. The real accessibility owners are the three
// preferences (contrast, motion, text scale -- text scale explicitly
// does not claim to change browser/system zoom), visible focus
// (:focus-visible rings, already swept by the motion-focus fix in
// the queue for the search containers), aria-live regions and
// sr-only text for assistive technology the host provides. The
// Intelligence lightbox/document zoom is content zoom with named
// controls, not a system magnifier. A real screen reader or
// magnifier may only land together with its host port, a named
// on/off state, a stop that actually stops, focus that stays
// visible under magnification, and honest copy in every locale;
// inventing a provider here would be a new feature in the wrong
// owner (host accessibility services).

const root = fileURLToPath(new URL("..", import.meta.url));

function walk(dir, out = []) {
  for (const entry of readdirSync(dir)) {
    const path = join(dir, entry);
    if (statSync(path).isDirectory()) walk(path, out);
    else out.push(path);
  }
  return out;
}

const surfaceFiles = [
  ...walk(join(root, "system/surface/ui")),
  ...walk(join(root, "system/surface/workspace")),
];
const surfaceCode = surfaceFiles.filter((path) =>
  /\.(mjs|tsx|ts|js)$/.test(path),
);
const surfaceCss = surfaceFiles.filter((path) => /\.css$/.test(path));

const readerMagnifierApi =
  /screenReader|screen-reader|screen reader|leitor de tela|lector de pantalla|Bildschirmleser|lecteur d'écran|magnifier|magnification|Bildschirmlupe|ampliador de tela|\blupa\b|speechSynthesis|SpeechSynthesisUtterance|textToSpeech|text-to-speech/i;

test("no screen reader or magnifier API or promise outside its real owners", () => {
  const owners = [
    "system/surface/ui/accessibility-controls.mjs",
    "system/surface/workspace/components/intelligence/aura-content.tsx",
  ];
  const offenders = surfaceCode
    .filter((path) => readerMagnifierApi.test(readFileSync(path, "utf8")))
    .map((path) => path.slice(root.length))
    .sort();
  assert.deepEqual(offenders, owners);
  // The named capability is implemented, not promised: the announcer
  // writes real aria-live regions gated by the toggle, and the voice
  // fallback actually speaks through speechSynthesis.
  const accessibility = readFileSync(join(root, owners[0]), "utf8");
  assert.match(accessibility, /createAnnouncer/);
  assert.match(accessibility, /aria-live/);
  assert.match(accessibility, /settings\.announce/);
  const aura = readFileSync(join(root, owners[1]), "utf8");
  assert.match(aura, /'speechSynthesis' in window/);
  assert.match(aura, /speechSynthesis\.speak/);
});

test("accessibility preferences are exactly contrast, motion and text scale", () => {
  const accessibility = readFileSync(
    join(root, "system/services/preferences/accessibility.mjs"),
    "utf8",
  );
  const ids = [...accessibility.matchAll(/"accessibility\.([a-z-]+)"/g)].map(
    (match) => match[1],
  );
  assert.deepEqual([...new Set(ids)].sort(), [
    "contrast",
    "motion",
    "text-scale",
  ]);
  // Text scale never claims to be a magnifier or system zoom.
  assert.match(
    accessibility,
    /sem alterar o zoom do navegador ou do sistema/,
  );
  // The Settings section subtitle names only the three real owners,
  // in the base catalog and the es/de/fr locale catalog.
  const settings = readFileSync(
    join(root, "system/services/i18n/catalog/settings.mjs"),
    "utf8",
  );
  assert.match(
    settings,
    /"settings\.section\.accessibility\.subtitle":\s*"Contraste, tamanho do texto e movimento/,
  );
  assert.match(
    settings,
    /"settings\.section\.accessibility\.subtitle":\s*"Surface contrast, text size, and motion/,
  );
  const locales = readFileSync(
    join(root, "system/services/i18n/catalog/settings-section-locales.mjs"),
    "utf8",
  );
  assert.doesNotMatch(locales, readerMagnifierApi);
  assert.doesNotMatch(settings, readerMagnifierApi);
});

test("visible focus and assistive hooks stay present for host AT", () => {
  const css = surfaceCss.map((path) => readFileSync(path, "utf8")).join("\n");
  const focusVisible = css.split(":focus-visible").length - 1;
  assert.ok(
    focusVisible >= 100,
    `expected >=100 :focus-visible rules, found ${focusVisible}`,
  );
  assert.match(css, /--ordax-focus/);
  const code = surfaceCode
    .map((path) => readFileSync(path, "utf8"))
    .join("\n");
  const liveRegions = code.split("aria-live").length - 1;
  assert.ok(
    liveRegions >= 20,
    `expected >=20 aria-live hooks, found ${liveRegions}`,
  );
  assert.match(code, /sr-only/);
});
