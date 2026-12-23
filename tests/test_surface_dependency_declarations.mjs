import assert from "node:assert/strict";
import test from "node:test";
import { execFileSync } from "node:child_process";
import { readFileSync } from "node:fs";
import { dirname, resolve } from "node:path";
import { fileURLToPath } from "node:url";

// Every bare specifier imported by Surface sources must be declared in the
// root package.json that provides the hoisted workspace install. A package
// that only arrives as another package's transitive dependency is a phantom:
// it breaks silently when the intermediate package drops or nests it.
const root = resolve(dirname(fileURLToPath(import.meta.url)), "..");
const SOURCE_PREFIXES = [
  "system/surface/",
  "system/composition/",
  "tools/surface-web/",
  "site/scripts/",
  // jsdom is imported dynamically by the surface-native smoke runners;
  // scanning them proves the declaration instead of flagging a false orphan.
  "tools/surface-native/",
  // @vercel/oidc is imported dynamically by lib/account-proxy-core.mjs;
  // scanning lib/ proves the declaration, so no nominal exemption is needed.
  "lib/",
];
const CODE_FILE = /\.(mjs|cjs|js|jsx|ts|tsx|mts|cts|css)$/;
// Declared packages consumed without a source import: the typechecker binary
// and the ambient type packages named by tools/surface-web/tsconfig.json.
const NON_IMPORT_CONSUMERS = new Map([
  ["typescript", "tsc binary run by tools/surface-web typecheck script"],
  ["@types/react", "ambient JSX types for the workspace tsconfig"],
  ["@types/react-dom", "ambient types for react-dom in the workspace tsconfig"],
  ["@types/node", "named in tsconfig compilerOptions.types"],
]);
// Aliases resolved by tools/surface-web/vite.config.ts, not packages.
const ALIASES = ["@/", "@ordax-brand/"];
const SPECIFIER =
  /(?:import\s+(?:[^'"]*?\sfrom\s+)?|export\s+[^'"]*?\sfrom\s+|import\s*\(\s*|require\s*\(\s*|@import\s+(?:url\(\s*)?)['"]([^'"]+)['"]/g;

function packageOf(specifier) {
  if (
    specifier.startsWith(".") ||
    specifier.startsWith("/") ||
    specifier.startsWith("node:") ||
    specifier.startsWith("#") ||
    ALIASES.some((alias) => specifier.startsWith(alias))
  ) {
    return null;
  }
  const parts = specifier.split("/");
  return specifier.startsWith("@") ? parts.slice(0, 2).join("/") : parts[0];
}

function importedPackages() {
  const files = execFileSync("git", ["ls-files"], { cwd: root, encoding: "utf8" })
    .trim()
    .split("\n")
    .filter(
      (file) =>
        CODE_FILE.test(file) &&
        SOURCE_PREFIXES.some((prefix) => file.startsWith(prefix)),
    );
  const usage = new Map();
  for (const file of files) {
    const text = readFileSync(resolve(root, file), "utf8");
    for (const match of text.matchAll(SPECIFIER)) {
      const pkg = packageOf(match[1]);
      if (!pkg) continue;
      if (!usage.has(pkg)) usage.set(pkg, new Set());
      usage.get(pkg).add(file);
    }
  }
  return usage;
}

function declaredPackages() {
  const manifest = JSON.parse(readFileSync(resolve(root, "package.json"), "utf8"));
  return new Map([
    ...Object.entries(manifest.dependencies ?? {}),
    ...Object.entries(manifest.devDependencies ?? {}),
  ]);
}

test("every package imported by Surface sources is declared at the root", () => {
  const declared = declaredPackages();
  const phantom = [...importedPackages()]
    .filter(([pkg]) => !declared.has(pkg))
    .map(([pkg, files]) => `${pkg} imported by ${[...files].join(", ")}`);
  assert.deepEqual(phantom, []);
});

test("every declared root package has an importer or a named consumer", () => {
  const imported = importedPackages();
  const dead = [...declaredPackages().keys()].filter(
    (pkg) => !imported.has(pkg) && !NON_IMPORT_CONSUMERS.has(pkg),
  );
  assert.deepEqual(dead, []);
});

test("package-lock root entry mirrors the declared root packages", () => {
  const lock = JSON.parse(readFileSync(resolve(root, "package-lock.json"), "utf8"));
  const manifest = JSON.parse(readFileSync(resolve(root, "package.json"), "utf8"));
  assert.deepEqual(lock.packages[""].dependencies, manifest.dependencies);
  assert.deepEqual(lock.packages[""].devDependencies, manifest.devDependencies);
});
