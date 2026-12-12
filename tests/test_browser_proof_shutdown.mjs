import test from 'node:test';
import assert from 'node:assert/strict';
import {spawn} from 'node:child_process';
import {mkdtemp,readFile,rm} from 'node:fs/promises';
import {tmpdir} from 'node:os';
import {join} from 'node:path';
import {parseDevToolsActivePort,stopOwnedBrowser,runBrowser,CdpClient,CDP_COMMAND_TIMEOUT_MS} from '../tools/browser-proof/chromium.mjs';

function spawnOwnedNode(script) {
  const child=spawn(process.execPath,['-e',script],{
    windowsHide:true,stdio:'ignore',
  });
  let exitState=null;
  child.once('exit',(code,signal)=>{exitState={code,signal};});
  return {child,exited:()=>exitState};
}
async function waitForFile(path) {
  const deadline=Date.now()+7000;
  while(Date.now()<deadline){
    try{return await readFile(path,'utf8');}
    catch(error){if(error.code!=='ENOENT')throw error;}
    await new Promise(done=>setTimeout(done,35));
  }
  throw Error('Browser proof descendant did not initialize');
}

test('stops only the owned browser proof process',async()=>{
  const {child,exited}=spawnOwnedNode('setInterval(()=>{},1000)');
  try {
    await stopOwnedBrowser(child,exited);
    assert.ok(exited(),'test-owned process must exit before profile cleanup');
  } finally {
    if(!exited())child.kill('SIGKILL');
  }
});

test('Windows cleanup terminates child processes retaining the disposable profile',{
  skip:process.platform!=='win32',
},async()=>{
  const directory=await mkdtemp(join(tmpdir(),'ordax-browser-shutdown-test-'));
  const marker=join(directory,'descendant.pid');
  const descendantCode='require("node:fs").writeFileSync('+JSON.stringify(marker)+',String(process.pid));setInterval(()=>{},1000);';
  const parentCode='require("node:child_process").spawn(process.execPath,["-e",'+JSON.stringify(descendantCode)+'],{windowsHide:true,stdio:"ignore"});setInterval(()=>{},1000);';
  const {child,exited}=spawnOwnedNode(parentCode);
  let descendantPid=null;
  try{
    descendantPid=Number(await waitForFile(marker));
    assert.ok(Number.isSafeInteger(descendantPid) && descendantPid>0);
    await stopOwnedBrowser(child,exited);
    assert.ok(exited(),'test-owned parent should exit');
    await new Promise(done=>setTimeout(done,100));
    assert.throws(()=>process.kill(descendantPid,0),{code:'ESRCH'},
      'owned grandchild must not keep its temporary profile locked');
  } finally{
    if(!exited())child.kill('SIGKILL');
    // Do not clean up while a child might still be alive on a failed proof.
    if(descendantPid!==null){
      try{process.kill(descendantPid,0);}
      catch(error){if(error.code==='ESRCH')await rm(directory,{recursive:true,force:true});}
    }else await rm(directory,{recursive:true,force:true});
  }
});

test('Chrome-owned DevToolsActivePort is validated independently of launcher PID',()=>{
  assert.equal(parseDevToolsActivePort('53402\n/devtools/browser/uuid\n'),53402);
  for(const bad of ['', '0\n', '65536\n', 'not-a-port\n', '1.5\n']){
    assert.throws(()=>parseDevToolsActivePort(bad),/DevToolsActivePort/);
  }
});

test('Windows profile cleanup refuses paths not owned by this harness',async()=>{
  await assert.rejects(
    stopOwnedBrowser({pid:process.pid},()=>null,'win32','C:\\Windows\\Temp\\not-owned'),
    /disposable proof profile/,
  );
});

test('real Windows Chromium proof preserves its original failure and exits', {
  skip: process.platform !== 'win32' || !process.env.ORDAX_CHROME_BIN,
  timeout: 120000,
}, async () => {
  await assert.rejects(runBrowser(async client => {
    const result = await client.send('Runtime.evaluate', {
      expression: '1+2', returnByValue: true,
    });
    assert.equal(result.result.value, 3);
    throw new Error('intentional browser-proof failure');
  }), /intentional browser-proof failure/);
});

test('real Windows Chromium proof cleans up its disposable profile', {
  skip: process.platform !== 'win32' || !process.env.ORDAX_CHROME_BIN,
  timeout: 120000,
}, async () => {
  // A passing proof must exit cleanly: the profile-scoped cleanup runs
  // after every proof, and a lingering-but-exiting Chrome process must
  // not fail it once the grace window has passed.
  await runBrowser(async client => {
    const result = await client.send('Runtime.evaluate', {
      expression: '1+2', returnByValue: true,
    });
    assert.equal(result.result.value, 3);
  });
});

test('CDP command timeout is per-command with a 30s default',async()=>{
  assert.equal(CDP_COMMAND_TIMEOUT_MS,30000);
  const realWebSocket=globalThis.WebSocket;
  const sent=[];
  class FakeWebSocket {
    constructor(url){this.url=url;this.listeners=new Map();}
    addEventListener(type,listener){
      const list=this.listeners.get(type)??[];
      list.push(listener);this.listeners.set(type,list);
    }
    emit(type,event){for(const listener of this.listeners.get(type)??[])listener(event);}
    send(data){
      const message=JSON.parse(data);sent.push(message);
      if(message.method==='Runtime.evaluate' && message.params?.reply){
        queueMicrotask(()=>this.emit('message',{
          data:JSON.stringify({id:message.id,result:{result:{value:3}}}),
        }));
      }
    }
    close(){}
  }
  globalThis.WebSocket=FakeWebSocket;
  try {
    const client=new CdpClient('ws://127.0.0.1/devtools/page/test');
    const opening=client.open();
    client.socket.emit('open',{});
    await opening;
    // A short explicit budget times out and names method + budget.
    await assert.rejects(
      client.send('Runtime.evaluate',{expression:'never-replies'},{timeoutMs:20}),
      /DevTools command timed out after 20ms: Runtime\.evaluate/,
    );
    // A long-scenario evaluate can raise its own budget and still resolve.
    const reply=await client.send(
      'Runtime.evaluate',{expression:'1+2',reply:true},{timeoutMs:240000},
    );
    assert.equal(reply.result.value,3);
    // Invalid budgets are programmer errors, rejected before sending.
    for(const bad of [0,-1,Number.NaN,Number.POSITIVE_INFINITY]){
      assert.throws(
        ()=>client.send('Runtime.evaluate',{},{timeoutMs:bad}),
        /timeout must be a positive number/,
      );
    }
    assert.equal(sent.length,2,'invalid timeout must not reach the socket');
    client.close();
  } finally {
    globalThis.WebSocket=realWebSocket;
  }
});
