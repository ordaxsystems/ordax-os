import test from 'node:test';
import assert from 'node:assert/strict';
import fs from 'node:fs';
const read = p => fs.readFileSync(new URL('../' + p, import.meta.url), 'utf8');
const tpl = read('system/surface/workspace/components/store/presentation/template.html');
const app = read('system/surface/workspace/components/store/presentation/app.js');
const css = read('system/surface/workspace/components/store/presentation/styles.css');

test('breadcrumb is a labelled nav trail with aria-current and hidden separator', () => {
  assert.match(tpl, /<nav class="location" aria-label="Caminho"><ol id="breadcrumb-trail">/);
  assert.match(tpl, /id="breadcrumb" aria-current="page"/);
  assert.match(tpl, /location-slash" aria-hidden="true"/);
  assert.match(app, /aria-current="page">\$\{esc\(currentLabel\)\}/);
});
test('detail breadcrumb keeps the parent section instead of dropping it', () => {
  assert.match(app, /if\(i&&!searching\)\{const parent=returnDestination\(\);/);
  assert.match(app, /trail\.push\(parent\)/);
});
test('back label names the real return destination, never a fixed catalog', () => {
  assert.doesNotMatch(app, /Voltar ao catálogo/);
  assert.match(app, /Voltar para \$\{esc\(returnDestination\(\)\.label\)\}/);
  assert.match(app, /label:'Busca'/);
});
test('collection back honors its label and narrow keeps the current crumb', () => {
  assert.match(app, /const target=ui\.route==='collection'\?'#discover':/);
  assert.match(app, /routeHistory\.backDistance\(target\)/);
  assert.match(css, /\.location li:not\(:last-child\)\{\s*display:none/);
});
