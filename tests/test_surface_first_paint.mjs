import assert from 'node:assert/strict';
import fs from 'node:fs';
import test from 'node:test';
const read=(p)=>fs.readFileSync(new URL('../'+p,import.meta.url),'utf8');
const native=read('system/composition/native/index.html');
const web=read('system/composition/web/index.html');
const tokens=read('system/surface/ui/meridian.tokens.css');
test('critical canvas pinned to meridian tokens',()=>{
  assert.match(tokens,/--md-canvas:#f4f2ed/); assert.match(tokens,/--md-canvas:#202824/);
  for(const html of [native,web]){
    assert.match(html,/<html[^>]*data-meridian[^>]*style="background:#f4f2ed;color-scheme:light"/);
    assert.match(html,/<body style="margin:0;background:inherit/);
    assert.match(html,/name="theme-color" content="#f4f2ed"/);
    assert.doesNotMatch(html,/<style/);
  }});
test('boot critical paint covers without overriding hidden',()=>{
  for(const html of [native,web]){
    const boot=html.match(/id="ordax-boot-screen"[^>]*style="([^"]*)"/)[1];
    assert.match(boot,/position:fixed;inset:0/);
    assert.match(boot,/background:var\(--ordax-bg,#f4f2ed\)/);
    assert.doesNotMatch(boot,/(^|;)display:/);
  }});
test('web dark preference applied before first paint',()=>{
  assert.match(web,/localStorage\.getItem\("ordax\.preferences\.v1"\)/);
  assert.match(web,/p\["appearance\.theme"\]==="dark"/);
  assert.match(web,/e\.style\.background="#202824"/);
  assert.ok(web.indexOf('appearance.theme')<web.indexOf('<body'));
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
