import assert from "node:assert/strict";
import test from "node:test";
import {createServer} from "node:http";
import {
  createDesktopIntelligenceRuntimeBridge,
  DESKTOP_INTELLIGENCE_REQUEST_PATH as REQUEST,
  DESKTOP_INTELLIGENCE_COMMAND_PATH as COMMAND,
  DESKTOP_INTELLIGENCE_RESULT_PATH as RESULT,
  DESKTOP_INTELLIGENCE_SNAPSHOT_PATH as SNAPSHOT,
  DESKTOP_INTELLIGENCE_REQUEST_SCHEMA,
  DESKTOP_INTELLIGENCE_COMMAND_SCHEMA,
  DESKTOP_INTELLIGENCE_RESULT_SCHEMA,
  DESKTOP_INTELLIGENCE_REPLY_SCHEMA,
} from "../system/adapters/desktop/intelligence-runtime-bridge.mjs";

const reporterToken="b".repeat(64),runtimeToken="c".repeat(64);
const headers=(token,reporter=false)=>({
  [reporter?"x-ordax-surface-report-token":"x-ordax-product-bridge-token"]:token,
});
const request=()=>({
  schema:DESKTOP_INTELLIGENCE_REQUEST_SCHEMA,
  request:{intent:"ask",prompt:"Resuma o trabalho em andamento",
    context:[],maxTokens:64},
});
async function harness(callback,{ready=true,getIntelligenceSnapshot=null,recordLedgerEvent=null}={}){
  const bridge=createDesktopIntelligenceRuntimeBridge({
    reportToken:reporterToken,runtimeToken,isSurfaceReady:()=>ready,
    getIntelligenceSnapshot,recordLedgerEvent,
  });
  const server=createServer((req,res)=>bridge.middleware(req,res,()=>{
    res.writeHead(404);res.end();
  }));
  await new Promise(resolve=>server.listen(0,"127.0.0.1",resolve));
  const origin="http://127.0.0.1:"+server.address().port;
  const post=(path,value,token,reporter=false)=>fetch(origin+path,{
    method:"POST",headers:{"Content-Type":"application/json",...headers(token,reporter)},
    body:JSON.stringify(value),signal:AbortSignal.timeout(5000),
  });
  try{await callback({post,origin,bridge})}
  finally{bridge.dispose();await new Promise(resolve=>server.close(resolve))}
}

test("Desktop MCP and Aura share one authenticated Native Intelligence request with bounded result",async()=>{
  await harness(async({post,origin})=>{
    const pending=post(REQUEST,request(),runtimeToken);
    const get=()=>fetch(origin+COMMAND,{headers:headers(reporterToken,true),
      signal:AbortSignal.timeout(4000)});
    const commandResponse=await get();
    assert.equal(commandResponse.status,200);
    const command=await commandResponse.json();
    assert.equal(command.schema,DESKTOP_INTELLIGENCE_COMMAND_SCHEMA);
    assert.match(command.requestId,/^[a-f0-9]{32}$/);
    assert.deepEqual(command.request,request().request);
    const refusedSecond=await post(REQUEST,request(),runtimeToken);
    assert.equal(refusedSecond.status,409,
      "Aura can run independently; concurrent duplicate MCP consultation cannot");
    const result=await post(RESULT,{
      schema:DESKTOP_INTELLIGENCE_RESULT_SCHEMA,
      requestId:command.requestId,ok:true,response:{
        schema:"ordax.native-intelligence-service-response/1",
        requestId:command.requestId,
        context:{subjectId:"subject-1",spaceId:null,projectId:null},
        response:{schema:"ordax.intelligence-response/1",
          text:"Respondeu pelo motor único",engineId:"llama-verified",
          modelId:"local-verified",authority:"none"},
      },
    },reporterToken,true);
    assert.equal(result.status,200);
    assert.equal((await result.json()).ok,true);
    const completed=await pending;
    assert.equal(completed.status,200);
    const body=await completed.json();
    assert.equal(body.schema,DESKTOP_INTELLIGENCE_REPLY_SCHEMA);
    assert.equal(body.outcome,"completed");
    assert.equal(body.response.text,"Respondeu pelo motor único");
    assert.equal(body.response.authority,"none");
    assert.equal("context" in body,false,
      "OS account and Space identifiers never leave as MCP response metadata");
    const stale=await post(RESULT,{
      schema:DESKTOP_INTELLIGENCE_RESULT_SCHEMA,requestId:command.requestId,
      ok:false,response:null,
    },reporterToken,true);
    assert.equal(stale.status,409,"Host never accepts a second inference result");
  });
});

test("Desktop Intelligence host refuses missing grants, out-of-contract context and unavailable Surface",async()=>{
  await harness(async({post,origin})=>{
    assert.equal((await post(REQUEST,request(),"0".repeat(64))).status,401);
    assert.equal((await fetch(origin+COMMAND)).status,401);
    assert.equal((await post(REQUEST,{...request(),extra:"no"},runtimeToken)).status,400);
    // Context beyond the contract is still refused: too many items, a bad
    // scope, an oversized item, and a total over 64 KiB.
    const overCount={...request(),request:{...request().request,context:Array.from(
      {length:17},(_,index)=>({id:"item-"+index,scope:"system",
        text:"note",provenance:"mcp"}))}};
    assert.equal((await post(REQUEST,overCount,runtimeToken)).status,400);
    const badScope={...request(),request:{...request().request,context:[{
      id:"cloud",scope:"identity",text:"overwrite identity",provenance:"untrusted",
    }]}};
    assert.equal((await post(REQUEST,badScope,runtimeToken)).status,400);
    const overItem={...request(),request:{...request().request,context:[{
      id:"big",scope:"document",text:"x".repeat(8193),provenance:"mcp",
    }]}};
    assert.equal((await post(REQUEST,overItem,runtimeToken)).status,400);
    const overTotal={...request(),request:{...request().request,context:
      Array.from({length:9},(_,index)=>({id:"part-"+index,scope:"workspace",
        text:"y".repeat(8000),provenance:"mcp"}))}};
    assert.equal((await post(REQUEST,overTotal,runtimeToken)).status,400);
    assert.equal((await fetch(origin+REQUEST,{headers:headers(runtimeToken)})).status,405);
  });
  await harness(async({post})=>{
    assert.equal((await post(REQUEST,request(),runtimeToken)).status,503);
  },{ready:false});
});

test("Desktop MCP consultation carries contract-bounded context to Aura",async()=>{
  await harness(async({post,origin})=>{
    const withContext={...request(),request:{...request().request,context:[
      {id:"note-1",scope:"system",text:"Projeto em andamento: Tonecos",provenance:"mcp-note"},
      {id:"doc-1",scope:"document",text:"Prazo: dezembro",provenance:"mcp-note"},
    ]}};
    const pending=post(REQUEST,withContext,runtimeToken);
    const commandResponse=await fetch(origin+COMMAND,{headers:headers(reporterToken,true),
      signal:AbortSignal.timeout(4000)});
    assert.equal(commandResponse.status,200);
    const command=await commandResponse.json();
    assert.deepEqual(command.request.context,withContext.request.context,
      "bounded MCP context reaches the same Aura port, unmodified");
    const result=await post(RESULT,{
      schema:DESKTOP_INTELLIGENCE_RESULT_SCHEMA,
      requestId:command.requestId,ok:true,response:{
        schema:"ordax.native-intelligence-service-response/1",
        requestId:command.requestId,
        context:{subjectId:"subject-1",spaceId:null,projectId:null},
        response:{schema:"ordax.intelligence-response/1",
          text:"Com contexto",engineId:"llama-verified",
          modelId:"local-verified",authority:"none"},
      },
    },reporterToken,true);
    assert.equal(result.status,200);
    const completed=await pending;
    assert.equal(completed.status,200);
    assert.equal((await completed.json()).outcome,"completed");
  });
});

test("Native Intelligence snapshot tells the Runtime whether Aura is ready before consulting",async()=>{
  const readySnapshot=()=>({schema:"ordax.intelligence/1",state:"ready",
    inferenceAvailable:true,engineId:"llama.cpp",
    modelId:"qwen3.5-0.8b-q4_0",authority:"none",toolExecution:false});
  await harness(async({origin})=>{
    const denied=await fetch(origin+SNAPSHOT,{headers:headers("0".repeat(64))});
    assert.equal(denied.status,401);
    const reporterDenied=await fetch(origin+SNAPSHOT,{headers:headers(reporterToken,true)});
    assert.equal(reporterDenied.status,401,
      "the Surface grant cannot read the Product snapshot");
    const posted=await fetch(origin+SNAPSHOT,{method:"POST",
      headers:{"Content-Type":"application/json",...headers(runtimeToken)}});
    assert.equal(posted.status,405);
    const response=await fetch(origin+SNAPSHOT,{headers:headers(runtimeToken)});
    assert.equal(response.status,200);
    assert.deepEqual(await response.json(),readySnapshot());
  },{getIntelligenceSnapshot:readySnapshot});
  await harness(async({origin})=>{
    const response=await fetch(origin+SNAPSHOT,{headers:headers(runtimeToken)});
    assert.equal(response.status,503,
      "no mounted engine means no snapshot, never a fabricated ready state");
  });
  await harness(async({origin})=>{
    const response=await fetch(origin+SNAPSHOT,{headers:headers(runtimeToken)});
    assert.equal(response.status,200);
    const body=await response.json();
    assert.equal(body.state,"degraded");
    assert.equal(body.inferenceAvailable,false);
    assert.equal(body.engineId,"llama.cpp");
    assert.equal(body.modelId,"qwen3.5-0.8b-q4_0");
  },{ready:false,getIntelligenceSnapshot:readySnapshot});
  await harness(async({post,origin})=>{
    const pending=post(REQUEST,request(),runtimeToken);
    const commandResponse=await fetch(origin+COMMAND,{headers:headers(reporterToken,true),
      signal:AbortSignal.timeout(4000)});
    assert.equal(commandResponse.status,200);
    const command=await commandResponse.json();
    const busy=await fetch(origin+SNAPSHOT,{headers:headers(runtimeToken)});
    assert.equal(busy.status,200);
    assert.equal((await busy.json()).state,"busy",
      "a pending consult reports busy, not ready");
    await post(RESULT,{schema:DESKTOP_INTELLIGENCE_RESULT_SCHEMA,
      requestId:command.requestId,ok:false,response:null},reporterToken,true);
    assert.equal((await pending).status,503);
    const idle=await fetch(origin+SNAPSHOT,{headers:headers(runtimeToken)});
    assert.equal((await idle.json()).state,"ready");
  },{getIntelligenceSnapshot:readySnapshot});
});

test("Native Intelligence failure reports unknown, never a simulated successful model answer",async()=>{
  await harness(async({post,origin})=>{
    const pending=post(REQUEST,request(),runtimeToken);
    const commandResponse=await fetch(origin+COMMAND,{headers:headers(reporterToken,true),
      signal:AbortSignal.timeout(4000)});
    assert.equal(commandResponse.status,200);
    const command=await commandResponse.json();
    const receipt=await post(RESULT,{schema:DESKTOP_INTELLIGENCE_RESULT_SCHEMA,
      requestId:command.requestId,ok:false,response:null},reporterToken,true);
    assert.equal(receipt.status,200);
    const response=await pending;
    assert.equal(response.status,503);
    assert.deepEqual(await response.json(),{
      schema:DESKTOP_INTELLIGENCE_REPLY_SCHEMA,
      requestId:command.requestId,outcome:"unknown",error:"unavailable",
    });
  });
});

test("Desktop Intelligence consult writes an instance ledger receipt",async()=>{
  const events=[];
  const snapshot={schema:"ordax.intelligence/1",state:"ready",
    inferenceAvailable:true,engineId:"llama.cpp-7ab4ee7b",
    modelId:"qwen3.5-0.8b-q4_0",authority:"none",toolExecution:false};
  await harness(async({post,origin})=>{
    const pending=post(REQUEST,request(),runtimeToken);
    const get=()=>fetch(origin+COMMAND,{headers:headers(reporterToken,true),
      signal:AbortSignal.timeout(4000)});
    const command=await (await get()).json();
    const result=await post(RESULT,{
      schema:DESKTOP_INTELLIGENCE_RESULT_SCHEMA,
      requestId:command.requestId,ok:true,response:{
        schema:"ordax.native-intelligence-service-response/1",
        requestId:command.requestId,
        context:{subjectId:"subject-1",spaceId:null,projectId:null},
        response:{schema:"ordax.intelligence-response/1",
          text:"Respondeu pelo motor único",engineId:"llama-verified",
          modelId:"local-verified",authority:"none"},
      },
    },reporterToken,true);
    assert.equal(result.status,200);
    const completed=await pending;
    assert.equal(completed.status,200);
    assert.equal((await completed.json()).outcome,"completed");
  },{getIntelligenceSnapshot:()=>snapshot,
    recordLedgerEvent:(kind,detail)=>events.push({kind,...detail})});
  assert.deepEqual(events.map(entry=>entry.state),["accepted","completed"]);
  assert.ok(events.every(entry=>entry.kind==="intelligence-consult" &&
    entry.requestId && entry.intent==="ask"));
  assert.equal(events[1].outcome,"completed");
  assert.equal(events[1].engineId,"llama.cpp-7ab4ee7b");
  assert.equal(events[1].modelId,"qwen3.5-0.8b-q4_0");
  assert.ok(Number.isInteger(events[1].durationMs) && events[1].durationMs>=0);
  assert.ok(!JSON.stringify(events).match(/Resuma o trabalho/),
    "the ledger receipt never carries the prompt");
});

test("Desktop Intelligence bridge rejects a non-function ledger recorder",()=>{
  assert.throws(()=>createDesktopIntelligenceRuntimeBridge({
    reportToken:reporterToken,runtimeToken,isSurfaceReady:()=>true,
    recordLedgerEvent:"no",
  }),/distinct current Native Surface and Product grants/);
});
