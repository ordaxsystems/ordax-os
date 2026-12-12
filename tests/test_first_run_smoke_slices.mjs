import assert from 'node:assert/strict';
import test from 'node:test';
import {readFile} from 'node:fs/promises';

const smoke=await readFile(new URL('../tools/surface-native/first-run-browser-smoke.mjs',import.meta.url),'utf8');

// The first-run scenario used to run as ONE awaitPromise Runtime.evaluate
// with a 240s budget: when it died (hang or loaded runner), the driver got
// nothing back — zero of the 900+ checks were reported and the failure
// named no check. The scenario is now an async generator yielding a
// checks snapshot every 25 wizard blocks, and the driver advances it one
// slice per evaluate. These anchors pin that sliced shape.
test('first-run scenario is an async generator yielding checks snapshots',()=>{
 assert.match(smoke,/async function\* scenario\(/);
 const yields=[...smoke.matchAll(/^ yield \{\.\.\.checks\};$/gm)];
 assert.ok(yields.length>=25,'expected at least 25 slice yields, got '+yields.length);
});

test('first-run driver advances the scenario one slice per evaluate',()=>{
 assert.match(smoke,/const SLICE_MS=60_000;/);
 assert.match(smoke,/const SLICE_STEP_EXPRESSION=/);
 assert.match(smoke,/slices\.gen\.next\(\)/);
 assert.match(smoke,/ORDAX_FIRST_RUN_SLICE=/);
 assert.doesNotMatch(smoke,/timeoutMs:240_000/);
});

test('first-run driver names the stalled slice and the last completed check',()=>{
 assert.match(smoke,/First-run smoke stalled in slice/);
 assert.match(smoke,/checks already reported: /);
 assert.match(smoke,/last completed check: /);
 assert.match(smoke,/First-run slice '\+slice\+' failed/);
});

test('scenario source builds an async generator function without running its body',()=>{
 const start=smoke.indexOf('async function* scenario(');
 assert.notEqual(start,-1);
 // The driver sends scenario.toString() to the page; rebuilding that same
 // source here proves the conversion parses as an AsyncGeneratorFunction
 // and that merely calling it (the install step) executes nothing — the
 // body only advances when the driver asks for the next slice.
 const source=smoke.slice(start,smoke.indexOf('\nconst modules=await sources();',start));
 const scenario=new Function(source+';return scenario;')();
 assert.equal(scenario.constructor.name,'AsyncGeneratorFunction');
 const gen=scenario({},{},'http://127.0.0.1:1');
 assert.equal(typeof gen.next,'function');
 assert.equal(typeof gen.return,'function');
});

test('slice step expression advances one slice and surfaces snapshots, then the result',async()=>{
 const start=smoke.indexOf("const SLICE_STEP_EXPRESSION='");
 assert.notEqual(start,-1);
 const end=smoke.indexOf("';",start);
 const expression=new Function('return '+smoke.slice(start+'const SLICE_STEP_EXPRESSION='.length,end+1))();
 async function* fakeScenario(){
  yield {alpha:true};
  yield {alpha:true,beta:false};
  return {passed:false,assertions:2,failed:['beta'],checks:{alpha:true,beta:false}};
 }
 const window={__ordaxFirstRunSlices:{gen:fakeScenario(),checks:{}}};
 const runStep=new Function('window','return ('+expression+')');
 const first=await runStep(window);
 assert.deepEqual(first,{done:false,checks:{alpha:true}});
 const second=await runStep(window);
 assert.deepEqual(second,{done:false,checks:{alpha:true,beta:false}});
 assert.deepEqual(window.__ordaxFirstRunSlices.checks,{alpha:true,beta:false});
 const third=await runStep(window);
 assert.equal(third.done,true);
 assert.equal(third.result.passed,false);
 assert.deepEqual(third.result.failed,['beta']);
});
