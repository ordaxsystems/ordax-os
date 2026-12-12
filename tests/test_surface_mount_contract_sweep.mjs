// Class guard for the G5 defect shape: a Surface mount/render control whose
// contract requires props (positional args or destructured keys without
// defaults) while a production caller omits one, throwing at mount time and
// leaving the section blank. The copy-object instance of the class
// (mountMemoryReviewControls/requireCopy) is guarded by
// test_memory_review_controls.mjs; this sweep covers every other exported
// mount*/render*/create* control in system/surface/ui plus any exported
// function with required destructured keys, against every production call
// site under system/ (Native composition, Surface UI and Web workspace).
import assert from "node:assert/strict";
import { readdirSync, readFileSync, statSync } from "node:fs";
import { join, relative } from "node:path";
import { fileURLToPath } from "node:url";

const root = fileURLToPath(new URL("..", import.meta.url));

function walk(dir, extensions) {
  const out = [];
  for (const entry of readdirSync(dir)) {
    const path = join(dir, entry);
    if (statSync(path).isDirectory()) out.push(...walk(path, extensions));
    else if (extensions.some((ext) => entry.endsWith(ext))) out.push(path);
  }
  return out;
}

// Extract the inside of the parenthesised group starting at src[open] === "(".
function extractGroup(src, open) {
  let depth = 0;
  let quote = null;
  for (let i = open; i < src.length; i += 1) {
    const c = src[i];
    if (quote) {
      if (c === quote && src[i - 1] !== "\\") quote = null;
      continue;
    }
    if (c === '"' || c === "'" || c === "`") quote = c;
    else if (c === "(") depth += 1;
    else if (c === ")") {
      depth -= 1;
      if (depth === 0) return src.slice(open + 1, i);
    }
  }
  return null;
}

// Split on top-level commas only.
function splitTop(src) {
  const parts = [];
  let depth = 0;
  let quote = null;
  let current = "";
  for (const c of src) {
    if (quote) {
      current += c;
      if (c === quote) quote = null;
      continue;
    }
    if (c === '"' || c === "'" || c === "`") { quote = c; current += c; continue; }
    if ("([{".includes(c)) depth += 1;
    if (")]}".includes(c)) depth -= 1;
    if (c === "," && depth === 0) { parts.push(current); current = ""; continue; }
    current += c;
  }
  if (current.trim()) parts.push(current);
  return parts.map((part) => part.trim()).filter(Boolean);
}

function hasTopLevelDefault(param) {
  let depth = 0;
  for (const c of param) {
    if ("([{".includes(c)) depth += 1;
    else if (")]}".includes(c)) depth -= 1;
    else if (c === "=" && depth === 0) return true;
  }
  return false;
}

// Required destructured keys of one parameter, e.g. "{ a, b: alias, c = 1 }".
function requiredKeys(param) {
  const trimmed = param.trim();
  if (!trimmed.startsWith("{")) return [];
  let depth = 0;
  let close = -1;
  for (let i = 0; i < trimmed.length; i += 1) {
    if (trimmed[i] === "{") depth += 1;
    else if (trimmed[i] === "}") { depth -= 1; if (depth === 0) { close = i; break; } }
  }
  if (close < 0) return [];
  return splitTop(trimmed.slice(1, close))
    .filter((key) => !hasTopLevelDefault(key) && !key.startsWith("..."))
    .map((key) => key.split(":")[0].trim());
}

// Keys present in an object-literal argument; null when not a literal or when
// a spread makes the key set unknowable statically.
function literalKeys(arg) {
  const trimmed = arg.trim();
  if (!trimmed.startsWith("{")) return null;
  const close = trimmed.lastIndexOf("}");
  if (close < 0) return null;
  const parts = splitTop(trimmed.slice(1, close));
  if (parts.some((part) => part.startsWith("..."))) return null;
  return new Set(parts.map((part) => {
    const match = part.match(/^([A-Za-z_$][\w$]*)\s*(?::|$)/);
    return match ? match[1] : part;
  }));
}

// Strip // and /* */ comments (preserving strings and newlines) so a control
// named in prose is not mistaken for a call site.
function stripComments(src) {
  let out = "";
  let quote = null;
  for (let i = 0; i < src.length; i += 1) {
    const c = src[i];
    const next = src[i + 1] ?? "";
    if (quote) {
      out += c;
      if (c === "\\") { out += next; i += 1; }
      else if (c === quote) quote = null;
      continue;
    }
    if (c === '"' || c === "'" || c === "`") { quote = c; out += c; continue; }
    if (c === "/" && next === "/") {
      while (i < src.length && src[i] !== "\n") { out += " "; i += 1; }
      i -= 1;
      continue;
    }
    if (c === "/" && next === "*") {
      out += "  ";
      i += 2;
      while (i < src.length && !(src[i] === "*" && src[i + 1] === "/")) {
        out += src[i] === "\n" ? "\n" : " ";
        i += 1;
      }
      out += "  ";
      i += 1;
      continue;
    }
    out += c;
  }
  return out;
}

const controls = new Map();
for (const file of walk(join(root, "system/surface/ui"), [".mjs"])) {
  const src = stripComments(readFileSync(file, "utf8"));
  for (const match of src.matchAll(/export (?:async )?function (\w+)\s*\(/g)) {
    const name = match[1];
    const signature = extractGroup(src, match.index + match[0].length - 1);
    assert.notEqual(signature, null, `${name}: unparseable signature`);
    const params = splitTop(signature);
    const keySets = params.map(requiredKeys);
    const isControl = /^(mount|render|create)/.test(name);
    if (!isControl && keySets.every((keys) => keys.length === 0)) continue;
    assert.ok(!controls.has(name), `duplicate exported control name ${name}`);
    controls.set(name, {
      file: relative(root, file),
      params,
      keySets,
      requiredArgs: params.filter((param) => !hasTopLevelDefault(param)).length,
    });
  }
}
assert.ok(controls.size >= 40, `sweep inventory shrank unexpectedly: ${controls.size}`);

const productionFiles = walk(join(root, "system"), [".mjs", ".js", ".tsx", ".ts"]);
let callSites = 0;
for (const [name, control] of controls) {
  const pattern = new RegExp(`\\b${name}\\s*\\(`, "g");
  for (const file of productionFiles) {
    const src = stripComments(readFileSync(file, "utf8"));
    for (const match of src.matchAll(pattern)) {
      const before = src.slice(Math.max(0, match.index - 20), match.index);
      if (/export (?:async )?function\s*$/.test(before)) continue;
      if (new RegExp(`function\\s+$`).test(before)) continue;
      const inner = extractGroup(src, match.index + match[0].length - 1);
      assert.notEqual(inner, null, `${name} call in ${relative(root, file)}: unparseable`);
      const args = inner.trim() ? splitTop(inner) : [];
      const where = `${relative(root, file)}:${src.slice(0, match.index).split("\n").length}`;
      callSites += 1;
      assert.ok(
        args.length >= control.requiredArgs,
        `${where}: ${name} requires ${control.requiredArgs} args (${control.file}), caller passes ${args.length}`,
      );
      control.keySets.forEach((keys, index) => {
        if (keys.length === 0 || index >= args.length) return;
        const present = literalKeys(args[index]);
        if (present === null) return; // non-literal: runtime contract still fail-closed
        for (const key of keys) {
          assert.ok(
            present.has(key),
            `${where}: ${name} requires prop "${key}" (${control.file}), caller omits it`,
          );
        }
      });
    }
  }
}
assert.ok(callSites >= 60, `sweep call-site inventory shrank unexpectedly: ${callSites}`);
console.log(`SURFACE_MOUNT_CONTRACT_SWEEP=PASS controls=${controls.size} callSites=${callSites}`);
