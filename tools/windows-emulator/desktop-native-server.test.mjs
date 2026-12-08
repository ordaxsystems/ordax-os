import test from "node:test";
import assert from "node:assert/strict";
import { createServer } from "node:http";
import { spawn } from "node:child_process";
import { createHmac } from "node:crypto";
import { mkdtempSync, mkdirSync, writeFileSync, rmSync, readFileSync } from "node:fs";
import { tmpdir } from "node:os";
import { join, resolve } from "node:path";
import { createDesktopNativeServer, createDesktopStaticMiddleware } from "./desktop-native-server.mjs";
import { createSystemTermsAcceptance } from "../../system/contracts/system-terms.mjs";

const tokens={
  ORDAX_DESKTOP_FILE_TOKEN:"a".repeat(64),
  ORDAX_DESKTOP_LOCAL_SESSION_TOKEN:"b".repeat(64),
  ORDAX_DESKTOP_NATIVE_SESSION_TOKEN:"c".repeat(64),
  ORDAX_DESKTOP_DIAGNOSTIC_TOKEN:"d".repeat(64),
  ORDAX_DESKTOP_DEVICE_PROFILE_TOKEN:"e".repeat(64),
  ORDAX_DESKTOP_STATE_TOKEN:"f".repeat(64),
  ORDAX_DESKTOP_NETWORK_TOKEN:"1".repeat(64),
  ORDAX_DESKTOP_OBSERVATION_TOKEN:"2".repeat(64),
  ORDAX_DESKTOP_SURFACE_REPORT_TOKEN:"5".repeat(64),
  ORDAX_DESKTOP_DISPLAY_TOKEN:"3".repeat(64),
  ORDAX_DESKTOP_LOCAL_AI_TOKEN:"4".repeat(64),
  ORDAX_DESKTOP_RENDERED_SOURCE_SHA:"a".repeat(40),
};

test("standalone installed Native host serves verified bundle and existing privileged routes",async t=>{
  const root=resolve(import.meta.dirname,"../..");
  const dir=mkdtempSync(join(tmpdir(),"ordax-no-vite-"));
  const built=join(dir,"built");
  mkdirSync(join(built,"system","composition","native"),{recursive:true});
  mkdirSync(join(built,"assets"));
  writeFileSync(join(built,"system","composition","native","index.html"),
    "<!doctype html><title>Verified compiled Native</title>");
  writeFileSync(join(built,"assets","index-aBc123.js"),"export const ready = true;");
  const previous={};
  for(const [k,v] of Object.entries({...tokens,
    ORDAX_DESKTOP_HOST:"1",ORDAX_DESKTOP_UPDATE_USER_DATA:dir,
    ORDAX_DESKTOP_ASSETS_ROOT:built,
    ORDAX_DESKTOP_COMPONENT_VERIFIER_ROOT:root,
    ORDAX_DESKTOP_LOCAL_AI_ROOT:join(dir,"missing-local-ai-runtime")})){
    previous[k]=process.env[k];process.env[k]=v;
  }
  t.after(()=>{
    for(const [key,value] of Object.entries(previous)){
      if(value===undefined)delete process.env[key];else process.env[key]=value;
    }
    rmSync(dir,{recursive:true,force:true});
  });
  const host=createDesktopNativeServer({root,stateDirectory:join(dir,"state"),
    accountGatewayOrigin:"https://example.invalid/api"});
  await new Promise(resolve=>host.listen(0,"127.0.0.1",resolve));
  t.after(()=>new Promise(resolve=>host.close(resolve)));
  const base="http://127.0.0.1:"+host.address().port;
  const nonce="d".repeat(64);
  const handshake=await fetch(base+"/__ordax/desktop-host-ready",{
    headers:{"x-ordax-desktop-ready-challenge":nonce},
  });
  assert.equal(handshake.status,200);
  assert.equal(handshake.headers.get("cache-control"),"no-store");
  assert.equal(handshake.headers.get("x-ordax-desktop-ready-proof"),
    createHmac("sha256",Buffer.from(tokens.ORDAX_DESKTOP_NATIVE_SESSION_TOKEN,"hex"))
      .update("ordax.desktop.native-ready/1:"+nonce).digest("hex"));
  assert.equal((await fetch(base+"/__ordax/desktop-host-ready")).status,404);
  assert.equal((await fetch(base+"/__ordax/desktop-host-ready?bypass=1",{
    headers:{"x-ordax-desktop-ready-challenge":nonce},
  })).status,404);
  assert.equal((await fetch(base+"/__ordax/desktop-host-ready",{
    method:"POST",headers:{"x-ordax-desktop-ready-challenge":nonce},
  })).status,404);
  const html=await fetch(base+"/system/composition/native/index.html");
  assert.equal(html.status,200);
  assert.match(await html.text(),/Verified compiled Native/);
  const js=await fetch(base+"/__ordax/desktop-assets/assets/index-aBc123.js");
  assert.equal(js.status,200);
  assert.match(await js.text(),/ready = true/);
  const contract=await fetch(base+"/system/contracts/network-status.mjs");
  assert.equal(contract.status,200);
  assert.match(await contract.text(),/validateNetworkStatusSnapshot/);
  assert.equal((await fetch(base+"/system/contracts/network-status.mjs",{method:"POST"})).status,405);
  assert.equal((await fetch(base+"/system/services/account/gateway-base-url")).status,404);
  assert.equal((await fetch(base+"/system/contracts/%2e%2e%2fsecret.mjs")).status,404);
  assert.equal((await fetch(base+"/__ordax/native/network-status")).status,401);
  assert.equal((await fetch(base+"/__ordax/native/product-runtime-status")).status,401);
  assert.equal((await fetch(base+"/__ordax/native/product-runtime-status?x=1",{
    headers:{"x-ordax-observation-token":tokens.ORDAX_DESKTOP_OBSERVATION_TOKEN}})).status,400);
  assert.equal((await fetch(base+"/__ordax/native/product-runtime-status",{
    method:"POST",headers:{"x-ordax-observation-token":tokens.ORDAX_DESKTOP_OBSERVATION_TOKEN}})).status,405);
  assert.equal((await fetch(base+"/__ordax/native/first-run")).status,401);
  const first=await fetch(base+"/__ordax/native/first-run",{
    headers:{"x-ordax-desktop-state-token":tokens.ORDAX_DESKTOP_STATE_TOKEN}});
  assert.equal(first.status,200);

  // A Windows first-use receipt must survive a fresh Native HTTP host and
  // remain immutable; a UI reload alone would not prove durable persistence.
  const firstReceipt=await first.json();
  assert.equal(firstReceipt.completed,false);
  const completedReceipt={...firstReceipt,completed:true,accountMode:"local-only",
    systemTerms:createSystemTermsAcceptance(true)};
  const stateHeaders={
    "x-ordax-desktop-state-token":tokens.ORDAX_DESKTOP_STATE_TOKEN,
  };
  const writeFirstRun=(url,snapshot)=>fetch(url+"/__ordax/native/first-run",{
    method:"POST",
    headers:{...stateHeaders,"Content-Type":"application/json",Origin:url},
    body:JSON.stringify(snapshot),
  });
  for(const invalidTerms of [
    {...completedReceipt.systemTerms,accepted:false},
    {...completedReceipt.systemTerms,documentId:"account-terms"},
    {...completedReceipt.systemTerms,status:"published"},
  ]){
    assert.equal((await writeFirstRun(base,{...completedReceipt,systemTerms:invalidTerms})).status,400,
      "untrusted system-terms acknowledgement must not complete First Run");
  }
  assert.equal((await writeFirstRun(base,completedReceipt)).status,200);
  assert.equal((await writeFirstRun(base,completedReceipt)).status,200,
    "same completed receipt must be idempotent");
  assert.equal((await writeFirstRun(base,{...completedReceipt,locale:"en-US"})).status,409,
    "completed receipt cannot be replaced");
  const firstRunReopened=createDesktopNativeServer({
    root,stateDirectory:join(dir,"state"),
    accountGatewayOrigin:"https://example.invalid/api",
  });
  await new Promise(resolve=>firstRunReopened.listen(0,"127.0.0.1",resolve));
  t.after(()=>new Promise(resolve=>firstRunReopened.close(resolve)));
  const reopenedBase="http://127.0.0.1:"+firstRunReopened.address().port;
  const reopened=await fetch(reopenedBase+"/__ordax/native/first-run",{
    headers:stateHeaders,
  });
  assert.equal(reopened.status,200);
  assert.deepEqual(await reopened.json(),completedReceipt,
    "independent installed Native host must load the exact completed receipt");
  assert.equal((await writeFirstRun(reopenedBase,{...completedReceipt,timeZone:"America/Manaus"})).status,409,
    "a fresh Native host must also reject mutation after completion");
  // The installed Windows host must expose exactly the same authenticated,
  // durable Native sync ports as Linux, not its 503 emulator fallback.
  const checkpointPath="/__ordax/native/sync-checkpoint";
  const statePath="/__ordax/native/sync-state";
  if(process.platform==="win32"){
    assert.equal((await fetch(base+checkpointPath)).status,401);
    const cp=await fetch(base+checkpointPath,{
      headers:{"x-ordax-desktop-state-token":tokens.ORDAX_DESKTOP_STATE_TOKEN},
    });
    assert.equal(cp.status,200);
    assert.deepEqual(await cp.json(),{checkpoint:null});
    const post=await fetch(base+checkpointPath,{
      method:"POST",
      headers:{"x-ordax-desktop-state-token":tokens.ORDAX_DESKTOP_STATE_TOKEN,
        "Content-Type":"application/json",Origin:base},
      body:JSON.stringify({checkpoint:{subjectId:"native-test",cursor:3,revisions:{}}}),
    });
    assert.equal(post.status,200);
    const loaded=await fetch(base+checkpointPath,{
      headers:{"x-ordax-desktop-state-token":tokens.ORDAX_DESKTOP_STATE_TOKEN},
    });
    assert.equal((await loaded.json()).checkpoint.cursor,3);
    assert.deepEqual(await (await fetch(base+statePath,{
      headers:{"x-ordax-desktop-state-token":tokens.ORDAX_DESKTOP_STATE_TOKEN},
    })).json(),{payload:null});
  }else{
    assert.equal((await fetch(base+checkpointPath)).status,503);
    assert.equal((await fetch(base+statePath)).status,503);
  }
  // A missing Linux service is not fabricated by the standalone host.
  assert.equal((await fetch(base+"/__ordax/native/keyboard-layout")).status,503);
  // Aura exists only behind the trusted Desktop Host and exact OS-pinned payload.
  assert.equal((await fetch(base+"/__ordax/native/local-ai/health")).status,401);
  assert.equal((await fetch(base+"/__ordax/native/local-ai/health",{
    headers:{"x-ordax-local-ai-token":tokens.ORDAX_DESKTOP_LOCAL_AI_TOKEN},
  })).status,503);
  const recovery=await fetch(base+"/__ordax/desktop/recovery",{
    headers:{"x-ordax-observation-token":tokens.ORDAX_DESKTOP_OBSERVATION_TOKEN}});
  assert.equal(recovery.status,200);
  assert.equal((await recovery.json()).platform,"windows");
  // MCP presence is not a substitute for signed Runtime, per-device
  // enrollment, a fresh capability digest or an attested client grant.
  const productRoute=base+"/__ordax/native/product-runtime-status";
  assert.equal((await fetch(productRoute)).status,401);
  assert.equal((await fetch(productRoute+"?probe=1",{
    headers:{"x-ordax-observation-token":tokens.ORDAX_DESKTOP_OBSERVATION_TOKEN},
  })).status,400);
  assert.equal((await fetch(productRoute,{
    method:"POST",headers:{"x-ordax-observation-token":tokens.ORDAX_DESKTOP_OBSERVATION_TOKEN},
  })).status,405);
  const productResponse=await fetch(productRoute,{
    headers:{"x-ordax-observation-token":tokens.ORDAX_DESKTOP_OBSERVATION_TOKEN},
  });
  assert.equal(productResponse.status,200);
  const product=await productResponse.json();
  assert.equal(product.schema,"ordax.product-runtime-supervisor-status/1");
  assert.equal(product.host,"ordax-desktop");
  assert.equal(product.mcpReady,false);
  assert.equal(product.capabilityDigest,null);
  assert.equal(product.enrolled,false);
  assert.equal(product.state,"blocked");
  assert.equal(product.reason,"device_not_enrolled");
});

test("source-only system middleware denies path escapes and unsupported files", async t=>{
  const temp=mkdtempSync(join(tmpdir(),"ordax-native-static-"));
  t.after(()=>rmSync(temp,{recursive:true,force:true}));
  mkdirSync(join(temp,"system","contracts"),{recursive:true});
  writeFileSync(join(temp,"system","contracts","proof.json"),'{"ok":true}');
  writeFileSync(join(temp,"system","contracts","private.key"),"DO_NOT_SERVE");
  const middleware=createDesktopStaticMiddleware(temp);
  const server=createServer((req,res)=>middleware(req,res,()=>{
    res.writeHead(418);res.end();
  }));
  await new Promise(resolve=>server.listen(0,"127.0.0.1",resolve));
  t.after(()=>new Promise(resolve=>server.close(resolve)));
  const base="http://127.0.0.1:"+server.address().port;
  assert.equal((await fetch(base+"/system/contracts/proof.json")).status,200);
  assert.equal((await fetch(base+"/system/contracts/private.key")).status,404);
  assert.equal((await fetch(base+"/system/contracts/.env")).status,404);
  assert.equal((await fetch(base+"/system/contracts/%5c..%5cproof.json")).status,404);
  assert.equal((await fetch(base+"/__ordax/native/update")).status,418);
});

test("installed Native host prints a cold-start heartbeat before the ready line", { timeout: 60000 }, async t => {
  // The 07/12/2026 boot failed with the child silent for 60 s. The heartbeat
  // stages are the only evidence of how far the child got before listen.
  const root = resolve(import.meta.dirname, "../..");
  const dir = mkdtempSync(join(tmpdir(), "ordax-native-heartbeat-"));
  const built = join(dir, "built");
  mkdirSync(join(built, "system", "composition", "native"), { recursive: true });
  mkdirSync(join(built, "assets"));
  writeFileSync(join(built, "system", "composition", "native", "index.html"),
    "<!doctype html><title>Verified compiled Native</title>");
  writeFileSync(join(built, "assets", "index-aBc123.js"), "export const ready = true;");
  const probe = createServer();
  await new Promise(resolve => probe.listen(0, "127.0.0.1", resolve));
  const port = probe.address().port;
  await new Promise(resolve => probe.close(resolve));
  const child = spawn(process.execPath, [
    join(root, "tools", "windows-emulator", "desktop-native-server.mjs"),
  ], {
    cwd: root,
    env: {
      ...process.env, ...tokens,
      ORDAX_DESKTOP_HOST: "1", ORDAX_DESKTOP_UPDATE_USER_DATA: dir,
      ORDAX_DESKTOP_ASSETS_ROOT: built,
      ORDAX_DESKTOP_COMPONENT_VERIFIER_ROOT: root,
      ORDAX_DESKTOP_LOCAL_AI_ROOT: join(dir, "missing-local-ai-runtime"),
      ORDAX_EMULATOR_PORT: String(port),
      ORDAX_EMULATOR_STATE_DIR: join(dir, "state"),
    },
    stdio: ["ignore", "pipe", "pipe"],
  });
  let stdout = "", stderr = "";
  child.stdout.on("data", b => { stdout += String(b); });
  child.stderr.on("data", b => { stderr += String(b); });
  t.after(() => {
    try { child.kill("SIGTERM"); } catch {}
    try { child.kill("SIGKILL"); } catch {}
    rmSync(dir, { recursive: true, force: true });
  });
  const ready = await new Promise(resolve => {
    const timer = setTimeout(() => resolve(false), 45000);
    const check = () => {
      if (stdout.includes("Desktop native host ready on loopback")) {
        clearTimeout(timer);
        resolve(true);
      } else {
        setTimeout(check, 100);
      }
    };
    child.once("exit", () => { clearTimeout(timer); resolve(false); });
    check();
  });
  assert.equal(ready, true, "child must reach ready; stderr: " + stderr.slice(0, 500));
  const lines = stdout.split(/\r?\n/).map(l => l.trim()).filter(Boolean);
  const stages = lines
    .filter(l => l.startsWith("Desktop native heartbeat: "))
    .map(l => l.replace(/^Desktop native heartbeat: (?:waiting )?/, "").replace(/ after \d+ms$/, ""));
  const expected = ["start", "gateway-url-read", "configure-server-start", "configure-server-done", "listen-start"];
  let at = 0;
  for (const stage of stages) {
    if (stage === expected[at]) at++;
  }
  assert.equal(at, expected.length,
    "heartbeat stages must fire in order, got: " + stages.join(","));
  assert.ok(lines.includes("Desktop native host ready on loopback"));
  child.kill("SIGTERM");
  await new Promise(resolve => {
    const timer = setTimeout(resolve, 5000);
    child.once("exit", () => { clearTimeout(timer); resolve(); });
  });
});
