import assert from "node:assert/strict";
import test from "node:test";
import { readFileSync } from "node:fs";

// Exercise the real inline Account port body in isolation. Do not introduce
// a second copy of the validator just for tests.
const source = readFileSync(new URL("../public/assets/site.js", import.meta.url), "utf8").replace(/\r\n/g, "\n");
const start = source.indexOf("    async readMcpDevices(signal) {");
const end = source.indexOf("\n    },\n    subscribe(observer)", start);
const activationStart = source.indexOf("    async activateMcpDevice(input, signal) {");
const activationEnd = source.indexOf("\n    },\n    async revokeMcpDevice", activationStart);
assert.ok(start > 0 && end > start, "Account MCP device port missing");
assert.ok(activationStart > 0 && activationEnd > activationStart, "Account computer activation port missing");
const body = source.slice(start + "    async readMcpDevices(signal) {".length, end);
const activationBody = source.slice(activationStart + "    async activateMcpDevice(input, signal) {".length, activationEnd);

function harness(session, transport) {
  return new Function("loadJson", "initial", `let sessionView = initial;
    return { read: async function(signal) {${body}
    }, change(next) { sessionView = next; } };`)(transport, session);
}
// Execute the original path gate from site.js. Tests of the Account port
// alone would mock loadJson and miss a GET rejected before network dispatch.
const gateStart = source.indexOf('  function sameOriginPath(value, method = "GET") {');
const gateEnd = source.indexOf("\n  // Eligibility is shared", gateStart);
assert.ok(gateStart >= 0 && gateEnd > gateStart, "canonical same-origin gate missing");
const sameOriginPath = new Function(source.slice(gateStart,gateEnd) +
  "\nreturn sameOriginPath;")();

test("same-origin gate exposes only exact MCP computer console routes",()=>{
  const deviceId="14cef8f4-3c06-4b1b-9e3a-42c74ef7dec5";
  const authority="/account/mcp/authority?device_id="+deviceId;
  assert.equal(sameOriginPath("/account/mcp/devices","GET"),true);
  assert.equal(sameOriginPath("/account/mcp/devices","POST"),false);
  assert.equal(sameOriginPath(authority,"GET"),true);
  assert.equal(sameOriginPath(authority,"POST"),false);
  assert.equal(sameOriginPath("/account/mcp/revoke","POST"),true);
  assert.equal(sameOriginPath("/account/mcp/device-revoke","POST"),true);
  assert.equal(sameOriginPath("/account/mcp/device-activate","POST"),true);
  assert.equal(sameOriginPath("/account/mcp/device-activate","GET"),false);
  for(const route of [
    "/account/mcp/central-targets","/account/mcp/central-selections",
    "/account/mcp/project-onboarding","/account/mcp/project-onboarding/projects",
    "/account/mcp/project-onboarding/device-binding-intents","/account/mcp/project-grants",
    "/account/mcp/device-grants","/account/mcp/reauthorize","/account/mcp/github",
    "/account/mcp/github/authorization-challenges","/account/mcp/github/repository-candidates",
    "/account/mcp/github/repository-selections",
  ]) {
    assert.equal(sameOriginPath(route,"GET"),false,route);
    assert.equal(sameOriginPath(route,"POST"),false,route);
  }
  for(const bad of [
    "/account/mcp/authority","/account/mcp/authority?device_id=bad",
    authority+"&device_id="+deviceId,authority+"#fragment",
    "/account/mcp/device-revoke?device_id="+deviceId,
    "/account/mcp/device-revoke/extra","//evil.example/account/mcp/devices",
    "https://evil.example/account/mcp/devices",
  ]) assert.equal(sameOriginPath(bad),false,bad);
  assert.equal(sameOriginPath("/auth/session","GET"),true);
});

test("Account JSON transport exposes only app and computer revocation as MCP mutations",()=>{
  assert.match(source,/if \(!sameOriginPath\(path, method\)\) throw new Error\("api-path-invalid"\)/);
  for(const route of ["/account/mcp/revoke","/account/mcp/device-revoke","/account/mcp/device-activate"])
    assert.equal(source.includes('"'+route+'"'),true,route);
  for(const route of [
    "/account/mcp/project-grants","/account/mcp/device-grants","/account/mcp/reauthorize",
    "/account/mcp/central-selections","/account/mcp/project-onboarding/projects",
    "/account/mcp/project-onboarding/device-binding-intents",
    "/account/mcp/github/authorization-challenges","/account/mcp/github/repository-selections",
  ]) assert.equal(source.includes('"'+route+'"'),false,route);
});

const first = {
  device_id:"14cef8f4-3c06-4b1b-9e3a-42c74ef7dec5",
  name:"Windows OrdaX",kind:"desktop",channel:"development",
  state:"active",online:true,runtime_ready:true,last_seen_at:"2026-11-03T20:00:00Z",
};
const good = {ok:true,schema:"ordax.owner-mcp-devices/1",count:1,devices:[first]};

const activationReceipt={ok:true,schema:"ordax.owner-mcp-device-activation/1",\n  activated:true,device_id:first.device_id,client_count:2,granted_count:1,\n  already_active_count:1,capability_count:49};\n\ntest("signed-in Account activates one full computer grant through the exact route",async()=>{\n  const calls=[];\n  const h=harness({status:"authenticated"},async(...args)=>{calls.push(args);return activationReceipt;});\n  const input={device_id:first.device_id,confirm:"activate_computer"};\n  assert.deepEqual(await h.activate(input),activationReceipt);\n  assert.equal(calls.length,1);\n  assert.equal(calls[0][0],"/account/mcp/device-activate");\n  assert.equal(calls[0][2].method,"POST");\n  assert.deepEqual(calls[0][2].jsonBody,input);\n});\n\ntest("activation client rejects anonymous users, malformed inputs and incomplete receipts",async()=>{\n  const anonymous=harness({status:"anonymous"},async()=>{throw Error("must-not-fetch");});\n  await assert.rejects(anonymous.activate({device_id:first.device_id,confirm:"activate_computer"}),\n    /public-account-session-required/);\n  const signed=harness({status:"authenticated"},async()=>activationReceipt);\n  for(const input of [\n    {device_id:first.device_id,confirm:"yes"},\n    {device_id:first.device_id,confirm:"activate_computer",profile_key:"computer-observe"},\n    {device_id:"invalid",confirm:"activate_computer"},\n  ]) await assert.rejects(signed.activate(input),/mcp-owner-device-activation-invalid/);\n  for(const invalid of [\n    {...activationReceipt,capability_count:48},\n    {...activationReceipt,already_active_count:0},\n    {...activationReceipt,device_id:"another-device"},\n    {...activationReceipt,granted_count:2},\n    {...activationReceipt,activated:false},\n  ]) {\n    const bad=harness({status:"authenticated"},async()=>invalid);\n    await assert.rejects(bad.activate({device_id:first.device_id,confirm:"activate_computer"}),\n      /mcp-owner-device-activation-unconfirmed/);\n  }\n});\n\ntest("activation receipt from a superseded Account session is discarded",async()=>{\n  let finish;\n  const waiting=new Promise(resolve=>{finish=resolve;});\n  const h=harness({status:"authenticated"},()=>waiting);\n  const pending=h.activate({device_id:first.device_id,confirm:"activate_computer"});\n  h.change({status:"authenticated"});\n  finish(activationReceipt);\n  await assert.rejects(pending,/public-account-session-changed/);\n});\n\ntest("signed-in Account reads bounded same-origin device route without product tokens", async () => {
  let calls = [];
  const h = harness({status:"authenticated"},async (...args) => {calls.push(args);return good;});
  assert.deepEqual(await h.read(),good);
  assert.equal(calls.length,1);
  assert.equal(calls[0][0],"/account/mcp/devices");
  assert.deepEqual(calls[0][2],{maxBytes:65536});
});

test("anonymous Account cannot fetch device inventory",async () => {
  const h=harness({status:"anonymous"},async () => {throw Error("should not fetch");});
  await assert.rejects(h.read(),/public-account-session-required/);
});

test("malformed inventory, other schemas and duplicate device ids fail closed",async () => {
  for(const invalid of [
    {...good,schema:"unknown"},
    {...good,count:2},
    {...good,devices:[first,first],count:2},
    {...good,devices:[{...first,online:"true"}]},
    {...good,devices:[{...first,device_id:"wrong-id"}]},
    {...good,devices:[{...first,last_seen_at:"invalid-date"}]},
  ]) {
    const h=harness({status:"authenticated"},async()=>invalid);
    await assert.rejects(h.read(),/public-account-mcp-devices-invalid/);
  }
});

test("data from a superseded account session cannot be displayed",async () => {
  let finish;
  const waiting=new Promise(resolve=>{finish=resolve;});
  const h=harness({status:"authenticated"},()=>waiting);
  const read=h.read();
  h.change({status:"authenticated"});
  finish(good);
  await assert.rejects(read,/public-account-session-changed/);
});

test("an authenticated, verified empty list is distinct from an unavailable server",async () => {
  const empty={ok:true,schema:"ordax.owner-mcp-devices/1",count:0,devices:[]};
  assert.deepEqual(await harness({status:"authenticated"},async()=>empty).read(),empty);
  await assert.rejects(harness({status:"authenticated"},async()=>{throw Error("503");}).read(),/503/);
});

const deviceRevokeStart=source.indexOf("    async revokeMcpDevice(input, signal) {");
const deviceRevokeEnd=source.indexOf("\n    },\n    bindProfileMenu(",deviceRevokeStart);
assert.ok(deviceRevokeStart>0 && deviceRevokeEnd>deviceRevokeStart);
const deviceRevokeBody=source.slice(
  deviceRevokeStart+"    async revokeMcpDevice(input, signal) {".length,
  deviceRevokeEnd,
);
function deviceRevokeHarness(session,loadJson) {
  return new Function("loadJson","initial",[
    "let sessionView=initial;",
    "return {revoke:async function(input,signal) {"+deviceRevokeBody+"},change(next){sessionView=next;}};",
  ].join("\n"))(loadJson,session);
}

test("authenticated Account computer revoke sends one exact POST and validates its receipt",async()=>{
  const calls=[];
  const receipt={ok:true,schema:"ordax.owner-mcp-device-revocation/1",
    revoked:true,device_id:first.device_id,grants_revoked:3};
  const h=deviceRevokeHarness({status:"authenticated"},async(...args)=>{calls.push(args);return receipt;});
  assert.deepEqual(await h.revoke({device_id:first.device_id}),receipt);
  assert.equal(calls.length,1);
  assert.equal(calls[0][0],"/account/mcp/device-revoke");
  assert.equal(calls[0][2].method,"POST");
  assert.deepEqual(calls[0][2].jsonBody,{device_id:first.device_id});
  await assert.rejects(h.revoke({device_id:first.device_id,other:"x"}),/device-revoke-invalid/);
});

test("computer revoke rejects anonymous, malformed and superseded receipts",async()=>{
  await assert.rejects(
    deviceRevokeHarness({status:"anonymous"},async()=>{throw Error("unexpected");})
      .revoke({device_id:first.device_id}),
    /session-required/,
  );
  const malformed={ok:true,schema:"ordax.owner-mcp-device-revocation/1",
    revoked:true,device_id:first.device_id,grants_revoked:"3"};
  await assert.rejects(
    deviceRevokeHarness({status:"authenticated"},async()=>malformed)
      .revoke({device_id:first.device_id}),
    /device-revoke-unconfirmed/,
  );
  let resolve;
  const waiting=new Promise(r=>{resolve=r;});
  const h=deviceRevokeHarness({status:"authenticated"},()=>waiting);
  const pending=h.revoke({device_id:first.device_id});
  h.change({status:"authenticated"});
  resolve({ok:true,schema:"ordax.owner-mcp-device-revocation/1",
    revoked:true,device_id:first.device_id,grants_revoked:0});
  await assert.rejects(pending,/session-changed/);
});

const authorityStart = source.indexOf("    async readMcpAuthority(deviceId, signal) {");
const authorityEnd = source.indexOf("\n    },\n    async revokeMcpGrant(input, signal) {", authorityStart);
const revokeStart = source.indexOf("    async revokeMcpGrant(input, signal) {");
const revokeEnd = source.indexOf("\n    },\n    async readMcpDevices(signal) {", revokeStart);
assert.ok(authorityStart > 0 && authorityEnd > authorityStart);
assert.ok(revokeStart > 0 && revokeEnd > revokeStart);
function ownerHarness(session, loadJson) {
  const authorityBody = source.slice(authorityStart + "    async readMcpAuthority(deviceId, signal) {".length, authorityEnd);
  const revokeBody = source.slice(revokeStart + "    async revokeMcpGrant(input, signal) {".length, revokeEnd);
  const program = [
    "let sessionView=initial; return {",
    "authority: async function(deviceId,signal) {"+authorityBody+"},",
    "revoke: async function(input,signal) {"+revokeBody+"},",
    "change(next) {sessionView=next}",
    "};",
  ].join("\n");
  return new Function("loadJson", "initial", program)(loadJson, session);
}
const other = "44444444-4444-4444-8444-444444444444";
const client = "22222222-2222-4222-8222-222222222222";
const group = "33333333-3333-4333-8333-333333333333";
const space = "55555555-5555-4555-8555-555555555555";
const project = "66666666-6666-4666-8666-666666666666";
const groupItem = {grant_group_id:group,client_id:client,profile_key:"full-computer-control",
  scope_kind:"device",space_id:null,project_id:null,valid_until:null,client_consent_active:true};
const authority = {ok:true,schema:"ordax.owner-mcp-authority-view/1",device_id:first.device_id,
  clients:[{client_id:client,client_name:"ChatGPT"}],grant_groups:[groupItem]};

test("Account grant inspection is scoped to one UUID, rejects forgery and duplicate grants", async () => {
  const calls = [];
  const h = ownerHarness({status:"authenticated"},async (...args) => {calls.push(args);return authority;});
  assert.deepEqual(await h.authority(first.device_id),authority);
  assert.equal(calls[0][0],"/account/mcp/authority?device_id="+first.device_id);
  await assert.rejects(h.authority("evil-device"),/mcp-owner-device-invalid/);
  await assert.rejects(ownerHarness({status:"authenticated"},async()=>({...authority,device_id:other})).authority(first.device_id),/mcp-owner-authority-invalid/);
  await assert.rejects(ownerHarness({status:"authenticated"},async()=>({...authority,grant_groups:[groupItem,groupItem]})).authority(first.device_id),/mcp-owner-authority-invalid/);
  for(const invalid of [
    {...groupItem,scope_kind:"project",space_id:null,project_id:null},
    {...groupItem,scope_kind:"device",space_id:space,project_id:project},
    {...groupItem,scope_kind:"project",space_id:space,project_id:"bad"},
    {...groupItem,scope_kind:"other"},
  ]) {
    await assert.rejects(ownerHarness({status:"authenticated"},async()=>({
      ...authority,grant_groups:[invalid],
    })).authority(first.device_id),/mcp-owner-authority-invalid/);
  }
  const scoped={...groupItem,profile_key:"project-native-terminal",
    scope_kind:"project",space_id:space,project_id:project};
  assert.equal((await ownerHarness({status:"authenticated"},async()=>({
    ...authority,grant_groups:[scoped],
  })).authority(first.device_id)).grant_groups[0].scope_kind,"project");
  const rolloutDevice={grant_group_id:group,client_id:client,
    profile_key:"full-computer-control",valid_until:null,client_consent_active:true};
  const legacyView=await ownerHarness({status:"authenticated"},async()=>({
    ...authority,grant_groups:[rolloutDevice],
  })).authority(first.device_id);
  assert.equal(legacyView.grant_groups[0].scope_kind,undefined,
    "absent rollout scope is never inferred as Project authority");
});

test("Revocation is an explicit same-origin POST and rejects unconfirmed outcomes", async () => {
  const input={device_id:first.device_id,client_id:client,grant_group_id:group,confirm:"revogar"};
  let calls=[];
  const h=ownerHarness({status:"authenticated"},async (...args)=>{
    calls.push(args);
    return {ok:true,schema:"ordax.owner-mcp-revocation/1",revoked:true,
      device_id:first.device_id,client_id:client,grant_group_id:group};
  });
  assert.equal((await h.revoke(input)).revoked,true);
  assert.equal(calls.length,1);
  assert.equal(calls[0][0],"/account/mcp/revoke");
  assert.equal(calls[0][2].method,"POST");
  assert.deepEqual(calls[0][2].jsonBody,input);
  await assert.rejects(h.revoke({...input,confirm:"yes"}),/mcp-owner-revoke-invalid/);
  await assert.rejects(ownerHarness({status:"authenticated"},async()=>({ok:true})).revoke(input),/mcp-owner-revoke-unconfirmed/);
  await assert.rejects(ownerHarness({status:"anonymous"},async()=>{throw Error("unexpected");}).revoke(input),/public-account-session-required/);
});

test("Late grant/revocation responses cannot authorize a superseded Account session", async () => {
  let resolve;
  const waiting=new Promise(r=>{resolve=r});
  const h=ownerHarness({status:"authenticated"},()=>waiting);
  const pending=h.authority(first.device_id);
  h.change({status:"authenticated"});
  resolve(authority);
  await assert.rejects(pending,/public-account-session-changed/);
});


test("MCP app and computer revocations require exact confirmation and read-back",()=>{
  const portal=readFileSync(new URL("../public/assets/account-portal.js",import.meta.url),"utf8");
  const appStart=portal.indexOf("  async function revokeMcpApp(control) {");
  const computerStart=portal.indexOf("  async function revokeMcpComputer(control) {");
  const devicesStart=portal.indexOf("  async function loadMcpDevices() {");
  assert.ok(appStart>=0 && computerStart>appStart && devicesStart>computerStart);
  const app=portal.slice(appStart,computerStart),computer=portal.slice(computerStart,devicesStart);
  assert.match(app,/window\.confirm\(/);
  assert.match(app,/await account\.revokeMcpGrant\(/);
  assert.match(app,/await account\.readMcpAuthority\(deviceId\)/);
  assert.match(app,/mcp-owner-app-revoke-not-reflected/);
  assert.match(computer,/window\.confirm\(/);
  assert.match(computer,/await account\.revokeMcpDevice\(/);
  assert.ok(computer.indexOf("await account.revokeMcpDevice(")<computer.indexOf("mcpDevices=(mcpDevices||[]).filter"));
});

test("loading a device authority cannot replace it during revocation",async()=>{
  const portal=readFileSync(new URL("../public/assets/account-portal.js",import.meta.url),"utf8");
  const start=portal.indexOf("  async function loadMcpAuthority(deviceId) {");
  const end=portal.indexOf("\n  async function revokeMcpApp(control) {",start);
  assert.ok(start>=0 && end>start);
  const body=portal.slice(start,end);
  const run=new Function("deviceId","answer",[
    'let mcpRevoking=true,mcpAuthorityRevision=7,mcpAuthority=null;',
    'let mcpAuthorityDevice=null,mcpAuthorityStatus="unavailable";',
    'let mcpRevocationNotice="",mcpDevicesStatus="ready",mcpDevices=[{device_id:deviceId}];',
    'const state={section:"dispositivos"},signedIn=()=>true,renderContent=()=>{};let calls=0;',
    'const account={readMcpAuthority:async()=>{calls++;return answer}};',
    body,
    'return {run:loadMcpAuthority,revision:()=>mcpAuthorityRevision,calls:()=>calls,release:()=>{mcpRevoking=false}};',
  ].join("\n"))(first.device_id,authority);
  await run.run(first.device_id);
  assert.equal(run.revision(),7);
  assert.equal(run.calls(),0);
  run.release();
  await run.run(first.device_id);
  assert.equal(run.revision(),8);
  assert.equal(run.calls(),1);
});


test("MCP device view contains only name, Online/Offline and direct actions",()=>{
  const portal=readFileSync(new URL("../public/assets/account-portal.js",import.meta.url),"utf8");
  const a=portal.indexOf("  function mcpDeviceRecords() {");
  const b=portal.indexOf("\n  function mcpAuthorityPanel() {",a);
  assert.ok(a>=0 && b>a);
  const render=new Function("devices","busy",[
    'const mcpDevicesStatus="ready",mcpDevices=devices,mcpRevoking=busy,mcpRevocationNotice="";',
    'const tx=x=>String(x),esc=x=>String(x??""),icon=()=>"",pendingRecords=()=>"",empty=()=>"";',
    'const action=(label,icon,options)=>"<button"+(options.disabled?" disabled":"")+">"+label+"</button>";',
    portal.slice(a,b),"return mcpDeviceRecords();",
  ].join("\n"));
  const offline=render([{...first,online:false,runtime_ready:true}],false);
  assert.match(offline,/Offline/);
  assert.match(offline,/Aplicativos/);
  assert.match(offline,/Revogar computador/);
  assert.doesNotMatch(offline,/Runtime|Autorizações|20:00/);
  const online=render([{...first,online:true}],false);
  assert.match(online,/Online/);
  assert.match(online,/status-tag is-verified/);
  assert.match(render([first],true),/disabled/);
});

test("MCP app view groups by client and leaves expired consent revocable",()=>{
  const portal=readFileSync(new URL("../public/assets/account-portal.js",import.meta.url),"utf8");
  const a=portal.indexOf("  function mcpAuthorityPanel() {");
  const b=portal.indexOf("\n  function field(",a);
  assert.ok(a>=0 && b>a);
  const expiredClient="aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa";
  const render=new Function("device","authority",[
    'const mcpAuthorityDevice=device.device_id,mcpDevices=[device],mcpAuthorityStatus="ready",mcpAuthority=authority,mcpRevocationNotice="",mcpRevoking=false;',
    'const tx=x=>String(x),esc=x=>String(x??""),icon=()=>"",action=(label,i,o)=>"<button "+(o.data||"")+">"+label+"</button>";',
    portal.slice(a,b),"return mcpAuthorityPanel();",
  ].join("\n"));
  const html=render({device_id:first.device_id,name:"Windows OrdaX"},{clients:[
    {client_id:client,client_name:"ChatGPT"},{client_id:expiredClient,client_name:"Claude"},
  ],grant_groups:[
    {...groupItem,valid_until:null},
    {...groupItem,grant_group_id:other,valid_until:"2020-01-01T00:00:00Z"},
    {...groupItem,grant_group_id:"aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaab",
      client_id:expiredClient,valid_until:"2020-01-01T00:00:00Z"},
  ]});
  assert.equal((html.match(/ChatGPT/g)||[]).length,1);
  assert.equal((html.match(/Claude/g)||[]).length,1);
  assert.equal((html.match(/data-mcp-app-revoke/g)||[]).length,2);
  assert.match(html,/Conectado/);
  assert.match(html,/Expirado/);
  assert.doesNotMatch(html,/profile_key|valid_until|Validade/);
});
