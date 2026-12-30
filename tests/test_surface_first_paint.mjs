import assert from 'node:assert/strict';
import fs from 'node:fs';
import test from 'node:test';
const read=(p)=>fs.readFileSync(new URL('../'+p,import.meta.url),'utf8');
const native=read('system/composition/native/index.html');
const web=read('system/composition/web/index.html');
const tokens=read('system/surface/ui/meridian.tokens.css');
const bootSheet=read('system/surface/ui/boot-screen.css');
const bootTheme=read('system/composition/web/boot-theme.js');
test('critical canvas pinned to meridian tokens',()=>{
  assert.match(tokens,/--md-canvas:#eef3f1/); assert.match(tokens,/--md-canvas:#061a20/);
  // Native host: critical paint stays inline (no public CSP governs it).
  // It is the ring ground, the same in both themes, so nothing flashes.
  assert.match(read('system/surface/ui/tokens.css'),/--ordax-concept-bg: #04161f;/);
  assert.match(native,/<html[^>]*data-meridian[^>]*style="background:#04161f;color-scheme:dark"/);
  assert.match(native,/<body style="margin:0;background:inherit/);
  assert.match(native,/name="theme-color" content="#04161f"/);
  assert.doesNotMatch(native,/<style/);
  // Web host: the public CSP forbids style attributes, so the same critical
  // paint is delivered by the boot sheet and the classic boot-theme script.
  assert.doesNotMatch(web,/style=/);
  assert.match(web,/name="theme-color" content="#eef3f1"/);
  assert.doesNotMatch(web,/<style/);
  assert.match(web,/<script src="\.\/boot-theme\.js"><\/script>/);
  assert.match(bootSheet,/html \{\n  background: #eef3f1;\n  color-scheme: light;\n\}/);
  assert.match(bootSheet,/body \{\n  margin: 0;\n  background: inherit;/);
});
test('boot critical paint covers without overriding hidden',()=>{
  const boot=native.match(/id="ordax-boot-screen"[^>]*style="([^"]*)"/)[1];
  assert.match(boot,/position:fixed;inset:0/);
  assert.match(boot,/background:var\(--ordax-ring-ground,#04161f\);color:#f6f3e7/);
  assert.doesNotMatch(boot,/(^|;)display:/);
  // Web host: the boot screen carries no style attribute; the boot sheet
  // owns the cover, and its [hidden] rule keeps display authority.
  assert.match(web,/id="ordax-boot-screen" class="ordax-boot-screen" data-state="loading"/);
  assert.match(bootSheet,/\.ordax-boot-screen \{\n  position: fixed;\n  inset: 0;/);
  assert.match(bootSheet,/background: var\(--ordax-bg, #eef3f1\)/);
  assert.match(bootSheet,/\.ordax-boot-screen\[hidden\] \{\n  display: none;\n\}/);
});
test('web dark preference applied before first paint',()=>{
  assert.match(bootTheme,/localStorage\.getItem\("ordax\.preferences\.v1"\)/);
  assert.match(bootTheme,/p\["appearance\.theme"\]==="dark"/);
  assert.match(bootTheme,/e\.style\.background="#061a20"/);
  assert.ok(web.indexOf('boot-theme.js')<web.indexOf('<body'));
});
test('inventory: both hosts only',()=>{
  assert.equal((native.match(/ordax-boot-screen/g)||[]).length>=1,true);
  assert.match(read('system/surface/README.md'),/First paint rule/);
});
test('boot owner hands centering to the themed sheet grid',()=>{
  const boot=read('system/surface/ui/boot-screen.mjs');
  assert.match(boot,/getComputedStyle\(element\)\.display === "grid"/);
  assert.match(boot,/element\.style\.paddingTop = ""/);
  assert.match(boot,/element\.style\.textAlign = ""/);
});
