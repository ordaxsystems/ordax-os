import assert from "node:assert/strict";
import test from "node:test";
import { readFile } from "node:fs/promises";

// WCAG AA contrast guard for the semantic text/background token pairs that
// are reachable in the Surface themes. Ratios are computed from the live
// token files so a palette edit that drops a pair below AA fails here.

const files = {
  tokens: new URL("../system/surface/ui/tokens.css", import.meta.url),
  meridian: new URL("../system/surface/ui/meridian.tokens.css", import.meta.url),
  palettes: new URL("../system/surface/ui/color-palettes.css", import.meta.url),
  workspace: new URL("../system/surface/workspace/styles.css", import.meta.url),
};

function blocks(css) {
  const clean = css.replace(/\/\*.*?\*\//gs, "");
  const out = [];
  let i = 0;
  while (i < clean.length) {
    const j = clean.indexOf("{", i);
    if (j < 0) break;
    const selector = clean.slice(i, j).trim().replace(/\s+/g, " ");
    let depth = 1;
    let k = j + 1;
    while (k < clean.length && depth) {
      if (clean[k] === "{") depth += 1;
      else if (clean[k] === "}") depth -= 1;
      k += 1;
    }
    const body = clean.slice(j + 1, k - 1);
    if (!selector.startsWith("@")) out.push([selector, body]);
    i = k;
  }
  return out;
}

function varsIn(css, selectors) {
  const vars = {};
  for (const [selector, body] of blocks(css)) {
    const normalized = selector.replace(/,\s*/g, ",");
    if (!selectors.includes(normalized)) continue;
    for (const part of body.split(";")) {
      const at = part.indexOf(":");
      if (at < 0) continue;
      const name = part.slice(0, at).trim();
      if (name.startsWith("--")) vars[name] = part.slice(at + 1).trim();
    }
  }
  return vars;
}

function parseColor(value, vars, depth = 0) {
  if (!value || depth > 10) return null;
  const text = value.trim().toLowerCase();
  const varMatch = text.match(/^var\(\s*(--[\w-]+)\s*(?:,(.*))?\)$/s);
  if (varMatch) {
    if (vars[varMatch[1]]) return parseColor(vars[varMatch[1]], vars, depth + 1);
    if (varMatch[2]) return parseColor(varMatch[2], vars, depth + 1);
    return null;
  }
  if (text === "white") return [255, 255, 255, 1];
  if (text === "black") return [0, 0, 0, 1];
  const hex = text.match(/^#([0-9a-f]{3,8})$/);
  if (hex) {
    let h = hex[1];
    if (h.length === 3 || h.length === 4) h = [...h].map((c) => c + c).join("");
    return [
      parseInt(h.slice(0, 2), 16),
      parseInt(h.slice(2, 4), 16),
      parseInt(h.slice(4, 6), 16),
      h.length === 8 ? parseInt(h.slice(6, 8), 16) / 255 : 1,
    ];
  }
  const rgb = text.match(/^rgba?\(([^)]*)\)$/);
  if (rgb) {
    const parts = rgb[1].split(/[\s,/]+/).filter(Boolean).map(Number);
    return [parts[0], parts[1], parts[2], parts[3] ?? 1];
  }
  const oklch = text.match(/^oklch\(([^)]*)\)$/);
  if (oklch) {
    const parts = oklch[1].split(/[\s/]+/).filter(Boolean);
    const L = parseFloat(parts[0]) / (parts[0].endsWith("%") ? 100 : 1);
    const C = parseFloat(parts[1]);
    const H = (parseFloat(parts[2]) * Math.PI) / 180;
    const alpha = parts[3] ? parseFloat(parts[3]) / (parts[3].endsWith("%") ? 100 : 1) : 1;
    const a = C * Math.cos(H);
    const b = C * Math.sin(H);
    const l = (L + 0.3963377774 * a + 0.2158037573 * b) ** 3;
    const m = (L - 0.1055613458 * a - 0.0638541728 * b) ** 3;
    const s = (L - 0.0894841775 * a - 1.291485548 * b) ** 3;
    const linear = [
      4.0767416621 * l - 3.3077115913 * m + 0.2309699292 * s,
      -1.2684380046 * l + 2.6097574011 * m - 0.3413193965 * s,
      -0.0041960863 * l - 0.7034186147 * m + 1.707614701 * s,
    ];
    const encode = (c) => {
      const clamped = Math.max(0, Math.min(1, c));
      return 255 * (clamped <= 0.0031308 ? 12.92 * clamped : 1.055 * clamped ** (1 / 2.4) - 0.055);
    };
    return [...linear.map(encode), alpha];
  }
  return null;
}

function composite([r, g, b, a], base) {
  return [r * a + base[0] * (1 - a), g * a + base[1] * (1 - a), b * a + base[2] * (1 - a)];
}

function luminance([r, g, b]) {
  const f = (c) => {
    const v = c / 255;
    return v <= 0.03928 ? v / 12.92 : ((v + 0.055) / 1.055) ** 2.4;
  };
  return 0.2126 * f(r) + 0.7152 * f(g) + 0.0722 * f(b);
}

function ratio(foreground, background, vars, base) {
  const bg = composite(parseColor(background, vars), base);
  const fg = composite(parseColor(foreground, vars), bg);
  const [hi, lo] = [luminance(fg), luminance(bg)].sort((x, y) => y - x);
  return (hi + 0.05) / (lo + 0.05);
}

async function load() {
  const css = {};
  for (const [name, url] of Object.entries(files)) css[name] = await readFile(url, "utf8");
  return css;
}

test("OrdaX dark and light text tokens meet WCAG AA on their surfaces", async () => {
  const css = await load();
  const dark = ':root,[data-ordax-theme="dark"],[data-theme-preview="dark"]';
  const light = '[data-ordax-theme="light"],[data-theme-preview="light"]';
  for (const [name, selectors] of [["dark", [dark]], ["light", [dark, light]]]) {
    const vars = varsIn(css.tokens, selectors);
    for (const fg of ["--ordax-text", "--ordax-muted", "--ordax-faint", "--ordax-accent", "--ordax-danger", "--ordax-success", "--ordax-warning"]) {
      for (const bg of ["--ordax-bg", "--ordax-panel", "--ordax-surface", "--ordax-rail-bg"]) {
        const value = ratio(`var(${fg})`, `var(${bg})`, vars, [0, 0, 0]);
        assert.ok(value >= 4.5, `${name} ${fg} on ${bg} is ${value.toFixed(2)} < 4.5`);
      }
    }
    assert.ok(ratio("var(--ordax-button-text)", "var(--ordax-button-bg)", vars, [0, 0, 0]) >= 4.5, `${name} button text`);
  }
});

test("Meridian muted text meets WCAG AA on canvas, surface and subtle", async () => {
  const css = await load();
  const base = "[data-meridian],[data-meridian] [data-material-preview]";
  const dark = '[data-meridian][data-theme="dark"],[data-meridian][data-theme="native"],[data-meridian][data-ordax-theme="dark"],[data-meridian][data-material="ink"],[data-meridian] [data-material-preview="ink"]';
  for (const [name, selectors] of [["light", [base]], ["dark", [base, dark]]]) {
    const vars = varsIn(css.meridian, selectors);
    for (const bg of ["--md-canvas", "--md-surface", "--md-subtle"]) {
      const value = ratio("var(--md-muted)", `var(${bg})`, vars, [255, 255, 255]);
      assert.ok(value >= 4.5, `meridian ${name} --md-muted on ${bg} is ${value.toFixed(2)} < 4.5`);
    }
    assert.ok(ratio("var(--md-ink)", "var(--md-subtle)", vars, [255, 255, 255]) >= 4.5, `meridian ${name} kbd ink on subtle`);
  }
});

test("Workspace subtle text and selection meet WCAG AA", async () => {
  const css = await load();
  const vars = varsIn(css.workspace, [":root,.dark"]);
  for (const bg of ["--background", "--card", "--sidebar", "--secondary"]) {
    const value = ratio("var(--subtle)", `var(${bg})`, vars, [0, 0, 0]);
    assert.ok(value >= 4.5, `--subtle on ${bg} is ${value.toFixed(2)} < 4.5`);
  }
  assert.ok(css.workspace.includes("::selection{background:var(--primary);color:var(--background)}"));
  assert.ok(ratio("var(--background)", "var(--primary)", vars, [0, 0, 0]) >= 4.5, "selection text on primary");
});

test("Standard palette semantic colors meet WCAG AA as text on light surfaces", async () => {
  const css = await load();
  const light = ':root,[data-theme="light"],[data-palette-preview="standard-light"]';
  const vars = varsIn(css.palettes, [light]);
  for (const fg of ["--success", "--destructive", "--app-orange", "--app-violet", "--app-blue", "--app-red", "--app-green", "--app-lime"]) {
    for (const bg of ["--background", "--card"]) {
      const value = ratio(`var(${fg})`, `var(${bg})`, vars, [255, 255, 255]);
      assert.ok(value >= 4.5, `palette light ${fg} on ${bg} is ${value.toFixed(2)} < 4.5`);
    }
  }
  // Notification badge count sits on the destructive fill.
  assert.ok(ratio("var(--background)", "var(--destructive)", vars, [255, 255, 255]) >= 4.5, "badge count on destructive");
});
