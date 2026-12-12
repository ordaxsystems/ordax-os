import assert from "node:assert/strict";
import test from "node:test";
import { readFileSync } from "node:fs";
import { dirname, resolve } from "node:path";
import { fileURLToPath } from "node:url";

const root = resolve(dirname(fileURLToPath(import.meta.url)), "..");
const css = readFileSync(resolve(root, "system/surface/ui/terminal.css"), "utf8")
  .replace(/\/\*[\s\S]*?\*\//g, "");

function rule(selector) {
  const match = css.match(new RegExp(`${selector.replace(/\./g, "\\.")}\\s*\\{([^}]*)\\}`));
  assert.ok(match, `${selector} rule exists`);
  return match[1];
}

// A saída do terminal é um log fiel, não prosa: os comandos rápidos da
// própria UI (df -h, free -h, ls) emitem tabelas em colunas monoespaçadas.
// Dobrar linha longa (pre-wrap + overflow-wrap:anywhere) quebra a linha no
// meio de tokens, destrói o alinhamento das colunas e faz a continuação
// parecer uma linha nova que o comando nunca emitiu. Linha de terminal
// não dobra: rola horizontalmente dentro da própria caixa.
test("terminal output never folds lines: pre, no overflow-wrap, own scroll", () => {
  const output = rule(".ordax-terminal-output");
  assert.match(output, /white-space\s*:\s*pre\s*;/, "linhas não dobram (pre, não pre-wrap)");
  assert.doesNotMatch(output, /overflow-wrap\s*:/, "sem quebra no meio de token");
  assert.match(output, /overflow\s*:\s*auto\s*;/, "linha longa rola dentro da caixa");
  assert.match(output, /min-width\s*:\s*0\s*;/, "item do grid pode encolher p/ a rolagem ser da caixa");
});

test("no rule in terminal.css reintroduces line folding", () => {
  assert.doesNotMatch(css, /white-space\s*:\s*pre-wrap/, "nenhuma regra usa pre-wrap");
  assert.doesNotMatch(css, /overflow-wrap\s*:/, "nenhuma regra quebra token");
});
