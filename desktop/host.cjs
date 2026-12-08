'use strict';
const { fork } = require('node:child_process');
const { join, isAbsolute } = require('node:path');
const { existsSync } = require('node:fs');
const net = require('node:net');
const http = require('node:http');
const { createHmac, randomBytes, timingSafeEqual } = require('node:crypto');
const { DESKTOP_HEALTH_STAGES } = require('./desktop-health.cjs');
const { validateDesktopInstanceBinding } = require('./desktop-instance.cjs');
// Cold-start heartbeat, one owner for the line format and the failure text.
// On 07/12/2026 the installed Native child stayed silent for 60 s — no
// output, no exit, no error — and the parent could not tell a blocked event
// loop from an async stall. The child prints `Desktop native heartbeat:
// <stage> after <ms>ms` at every boot stage (and `waiting <stage>` every
// 5 s while a stage is still running); the parent parses the last stage
// here and reports it in the failure, the stage detail and the log.
const NATIVE_HEARTBEAT_LINE = /^Desktop native heartbeat: (?:waiting )?([A-Za-z0-9-]+) after \d+ms$/;
const CHILD_LAST_LINE_MAX_CHARS = 200;
// The failure text is the splash message and the BOOT_FAILED health detail
// (truncated to 300 chars there), so the facts that identify the failure
// come first and the canonical prefix never changes.
function formatColdStartFailure({mode, stage, probes, seconds, deadline, childSilentSeconds, lastHeartbeat}) {
  return 'Canonical Native server not ready within bounded cold start (' +
    mode + ' stage: ' + stage +
    '; probes=' + probes + '; elapsed=' + seconds + 's; deadline=' + deadline +
    '; child silent ' + childSilentSeconds + 's; last heartbeat: ' + (lastHeartbeat ?? 'none') + ')';
}
function freePort() {
  return new Promise((resolve,reject) => {
    const server=net.createServer();
    server.once('error',reject);
    server.listen(0,'127.0.0.1',() => {
      const port=server.address().port;
      server.close(err=>err?reject(err):resolve(port));
    });
  });
}
function isReady(port, nativeGrant=null,signal=null) {
  if(signal?.aborted)return Promise.resolve(false);
  const attested=nativeGrant!==null;
  if(attested && (typeof nativeGrant!=='string'||!/^[0-9a-f]{64}$/.test(nativeGrant)))
    return Promise.resolve(false);
  // Only the Vite development fallback retains its historical HTML probe.
  // An installed Native process must answer a fresh, grant-bound challenge.
  const challenge=attested?randomBytes(32).toString('hex'):null;
  return new Promise(resolve => {
    const request=http.get({
      hostname:'127.0.0.1',port,
      path:attested?'/__ordax/desktop-host-ready':'/system/composition/native/index.html',
      timeout:8000,signal,
      headers:attested?{'X-Ordax-Desktop-Ready-Challenge':challenge}:{},
    },r=>{
      r.resume();
      if(!attested) return resolve(r.statusCode===200);
      const proof=r.headers['x-ordax-desktop-ready-proof'];
      if(r.statusCode!==200||typeof proof!=='string'||!/^[0-9a-f]{64}$/.test(proof))
        return resolve(false);
      const expected=createHmac('sha256',Buffer.from(nativeGrant,'hex'))
        .update('ordax.desktop.native-ready/1:'+challenge).digest();
      resolve(timingSafeEqual(expected,Buffer.from(proof,'hex')));
    });
    request.on('timeout',()=>request.destroy());
    request.on('error',()=>resolve(false));
  });
}
// Node leaves exitCode null for processes killed by a signal. A failed
// fork may also emit 'error' before there is any PID to observe.
function hasHostExited(child) {
  return child.exitCode!==null || child.signalCode!==null;
}
async function startHost({root,template=root,stateDirectory,userData,log,builtAssetsRoot=null,
  fileToken,localSessionToken,nativeSessionToken,diagnosticToken,deviceProfileToken,stateToken,networkToken,observationToken,surfaceReportToken,displayToken,localAiToken,sourceSha="",powerHelperPath=null,signal=null,onStage=null,instanceBinding=null,coldStartWatchdogMs=15000}) {
  if(onStage!==null && typeof onStage!=='function')
    throw TypeError('Desktop Native host stage observer must be a function');
  if(!Number.isSafeInteger(coldStartWatchdogMs) || coldStartWatchdogMs<=0)
    throw TypeError('Desktop Native cold-start watchdog must be a positive number of milliseconds');
  // A health observer must never fail the boot. Stage names come from the
  // same desktop-health constants the recorder validates, so a bad name is
  // a programming error caught by tests, not a boot failure.
  const emitStage=(stage,detail)=>{
    if(typeof onStage!=='function')return;
    try{onStage(stage,detail);}
    catch(error){log('Desktop health stage failed: '+String(error?.message??error));}
  };
  // The instance binding crosses into the Native host child through the
  // environment, like the per-launch tokens: all three fields together or
  // none. A half binding is a programming error, not a degraded boot.
  let binding=null;
  if(instanceBinding!==null && instanceBinding!==undefined){
    try{binding=validateDesktopInstanceBinding(instanceBinding);}
    catch{throw TypeError('Desktop instance binding is invalid');}
  }
  if(typeof fileToken!=="string" || !/^[0-9a-f]{64}$/.test(fileToken))
    throw TypeError("OrdaX Desktop Files require per-launch authorization");
  if(typeof localSessionToken!=="string" || !/^[0-9a-f]{64}$/.test(localSessionToken) ||
     localSessionToken===fileToken)
    throw TypeError("OrdaX Desktop local session requires an independent per-launch authorization");
  if(!/^[0-9a-f]{64}$/.test(nativeSessionToken) ||
     !/^[0-9a-f]{64}$/.test(diagnosticToken) ||
     !/^[0-9a-f]{64}$/.test(deviceProfileToken) ||
     !/^[0-9a-f]{64}$/.test(stateToken) ||
     !/^[0-9a-f]{64}$/.test(networkToken) ||
     !/^[0-9a-f]{64}$/.test(observationToken) ||
     !/^[0-9a-f]{64}$/.test(surfaceReportToken) ||
     !/^[0-9a-f]{64}$/.test(displayToken) ||
     !/^[0-9a-f]{64}$/.test(localAiToken) ||
     new Set([fileToken,localSessionToken,nativeSessionToken,diagnosticToken,deviceProfileToken,stateToken,networkToken,observationToken,surfaceReportToken,displayToken,localAiToken]).size!==11)
    throw TypeError("Desktop Native sessions require independent per-launch tokens");
  if(sourceSha!=="" && !/^[0-9a-f]{40}$/.test(sourceSha))
    throw TypeError("Desktop diagnostic source SHA must be verified");
  if(powerHelperPath!==null &&
     (typeof powerHelperPath!=='string'||!isAbsolute(powerHelperPath)))
    throw TypeError('Installed Native power helper must be an absolute attested Desktop resource');
  if(signal?.aborted)throw Error('Desktop Native startup cancelled by shutdown');
  const port=await freePort();
  if(signal?.aborted)throw Error('Desktop Native startup cancelled by shutdown');
  const installedNative=join(root,'tools','windows-emulator','desktop-native-server.mjs');
  // Only the installer/transaction verifier selects builtAssetsRoot. An
  // older installed fallback without the Native runner still uses Vite;
  // no unverified candidate or development checkout gains a new boot path.
  const staticHost=Boolean(builtAssetsRoot && existsSync(installedNative));
  const mode=staticHost?'installed':'vite-fallback';
  // Old Git candidates may predate the compiled Native listener. Preserve
  // rollback by mounting the verified offline compiler only for those Vite
  // fallback versions, never for a normal compiled boot.
  if(!staticHost && root!==template){
    const {dependencies}=require('./checkout.cjs');
    dependencies(root,template,userData);
  }
  if(!staticHost && !existsSync(join(root,'node_modules','vite','bin','vite.js')))
    throw Error('Uncompiled Native fallback requires a verified offline Dev toolchain');
  const entry=staticHost?installedNative:
    join(root,'tools','windows-emulator','dev-supervisor.mjs');
  if(signal?.aborted)throw Error('Desktop Native startup cancelled by shutdown');
  const child=fork(entry,[],{
    cwd:root,execPath:process.execPath,windowsHide:true,
    stdio:['ignore','pipe','pipe','ipc'],
    env:{...process.env,ELECTRON_RUN_AS_NODE:'1',ORDAX_EMULATOR_NO_BROWSER:'1',
      ORDAX_DESKTOP_HOST:'1',
      ORDAX_DESKTOP_POWER_HELPER:powerHelperPath??'',
      ORDAX_DESKTOP_UPDATE_USER_DATA:userData,
      ORDAX_DESKTOP_FILE_TOKEN:fileToken,
      ORDAX_DESKTOP_LOCAL_SESSION_TOKEN:localSessionToken,
      ORDAX_DESKTOP_NATIVE_SESSION_TOKEN:nativeSessionToken,
      ORDAX_DESKTOP_DIAGNOSTIC_TOKEN:diagnosticToken,
      ORDAX_DESKTOP_DEVICE_PROFILE_TOKEN:deviceProfileToken,
      ORDAX_DESKTOP_STATE_TOKEN:stateToken,
      ORDAX_DESKTOP_NETWORK_TOKEN:networkToken,
      ORDAX_DESKTOP_OBSERVATION_TOKEN:observationToken,
      ORDAX_DESKTOP_SURFACE_REPORT_TOKEN:surfaceReportToken,
      ORDAX_DESKTOP_LOCAL_AI_TOKEN:localAiToken,
      ORDAX_DESKTOP_LOCAL_AI_ROOT:join(template,'local-ai-runtime'),
      // The signed component verifier is an installer resource. Git version
      // checkouts selected by ordax-pull never own this executable.
      ORDAX_DESKTOP_COMPONENT_VERIFIER_ROOT:template,
      ORDAX_DESKTOP_DISPLAY_TOKEN:displayToken,
      ORDAX_DESKTOP_RENDERED_SOURCE_SHA:sourceSha,
      ORDAX_DESKTOP_INSTANCE_ID:binding?.instanceId??'',
      ORDAX_DESKTOP_CATALOG_DIGEST:binding?.catalogDigest??'',
      ORDAX_DESKTOP_INSTANCE_CREATED_AT:binding?.createdAt??'',
      // Explicit child-only proof that this is unversioned source execution,
      // never a packaged/staged candidate. It authorizes only an ephemeral
      // Native session; diagnostics still cannot be persisted without a SHA.
      ORDAX_DESKTOP_UNVERSIONED_SOURCE_SESSION:
        sourceSha==="" && !staticHost ? "1" : "",
      ORDAX_EMULATOR_PORT:String(port),ORDAX_EMULATOR_STATE_DIR:stateDirectory,
      ORDAX_DESKTOP_ASSETS_ROOT:builtAssetsRoot??''},
  });
  // Before ready, the async host has not yet been assigned to Electron's
  // runtime owner. Stop its exact child synchronously if Electron quits now.
  // The existing OS-owned process-tree policy remains the sole stop mechanism.
  const cancelPending=()=>{stopHost(child,template);};
  signal?.addEventListener('abort',cancelPending,{once:true});
  if(signal?.aborted)cancelPending();
  const startedAt=Date.now();
  let runtimeReadyAt=null;
  // Child output is the only evidence of what the Native host did before a
  // cold-start failure. Count every line, remember the last one and the last
  // heartbeat stage, so the failure names the exact point the child reached.
  let childOutputLines=0;
  let lastChildOutputAt=startedAt;
  let lastChildLine=null;
  let lastHeartbeatStage=null;
  const splitChildChunk=(buffer,remainder)=>{
    const text=remainder.value+String(buffer);
    const lines=text.split(/\r?\n/);
    remainder.value=lines.pop();
    return lines;
  };
  const observeChildLine=(line,fromStdout)=>{
    const trimmed=line.trim();
    if(!trimmed)return;
    childOutputLines++;
    lastChildOutputAt=Date.now();
    lastChildLine=trimmed.slice(0,CHILD_LAST_LINE_MAX_CHARS);
    if(fromStdout){
      const heartbeat=NATIVE_HEARTBEAT_LINE.exec(trimmed);
      if(heartbeat)lastHeartbeatStage=heartbeat[1];
    }
    log('runtime: '+trimmed);
  };
  const stdoutRemainder={value:''};
  const stderrRemainder={value:''};
  const isReadyLine=(line)=>staticHost
    ? /Desktop native host ready on loopback/.test(line)
    : /ready in/i.test(line);
  const markListenerReady=()=>{
    runtimeReadyAt=Date.now();
    log((staticHost?'Installed Native':'Vite fallback')+
      ' listener-ready after '+Math.round((runtimeReadyAt-startedAt)/1000)+'s');
    emitStage(DESKTOP_HEALTH_STAGES.HOST_LISTENER_READY,{mode,
      seconds:Math.round((runtimeReadyAt-startedAt)/1000)});
  };
  child.stdout.on('data',b=>{
    for(const line of splitChildChunk(b,stdoutRemainder)){
      observeChildLine(line,true);
      if(runtimeReadyAt===null && isReadyLine(line))markListenerReady();
    }
    // A ready marker without a trailing newline is still a ready host;
    // the buffered fragment is logged when the line completes.
    if(runtimeReadyAt===null && isReadyLine(stdoutRemainder.value))markListenerReady();
  });
  child.stderr.on('data',b=>{
    for(const line of splitChildChunk(b,stderrRemainder))observeChildLine(line,false);
  });
  let launchError=null;
  child.on('error',e=>{
    launchError=e;
    log('Runtime error: '+e.message);
  });
  // The installed Native server uses already-verified compiled bytes and
  // no source transformation; keep Vite's larger cold-start grace only for
  // backwards-compatible old bundles and explicit emulator development.
  // In both modes the health proof remains an actual HTTP 200.
  const processDeadline=startedAt+(staticHost?45000:120000);
  const absoluteDeadline=startedAt+(staticHost?60000:150000);
  let probes=0;
  // The cold-start watchdog names the silence while it is happening: a
  // future hang leaves one line per interval in desktop.log instead of a
  // single failure 60 s later with no evidence in between. Deadlines are
  // unchanged: 45 s process / 60 s absolute for the installed host.
  let lastWatchdogLogAt=startedAt;
  const flushChildRemainders=()=>{
    for(const [remainder,fromStdout] of [[stdoutRemainder,true],[stderrRemainder,false]]){
      if(remainder.value.trim())observeChildLine(remainder.value,fromStdout);
      remainder.value='';
    }
  };
  const deadlineKind=()=>runtimeReadyAt!==null
    ? (Date.now()>=absoluteDeadline?'absolute':'ready-grace')
    : (Date.now()>=absoluteDeadline?'absolute':'process');
  const coldStartDetail=(reason,extra={})=>({
    mode,
    reached:runtimeReadyAt===null?'not reached':'ready',
    probes,
    reason,
    seconds:Math.round((Date.now()-startedAt)/1000),
    deadline:reason==='not-ready'?deadlineKind():null,
    childOutputLines,
    childSilentSeconds:Math.round((Date.now()-lastChildOutputAt)/1000),
    lastHeartbeat:lastHeartbeatStage,
    lastChildLine,
    ...extra,
  });
  try {
    while(!signal?.aborted && !hasHostExited(child) && launchError===null) {
      const deadline=runtimeReadyAt===null
        ? processDeadline
        : Math.min(absoluteDeadline,Math.max(processDeadline,
            runtimeReadyAt+(staticHost?10000:30000)));
      if(Date.now()>=deadline)break;
      probes++;
      if(await isReady(port,staticHost?nativeSessionToken:null,signal)){
        if(signal?.aborted)break;
        log((staticHost?'Installed Native':'Vite fallback')+
          ' http-ready after '+Math.round((Date.now()-startedAt)/1000)+'s; probes='+probes);
        emitStage(DESKTOP_HEALTH_STAGES.HOST_HTTP_READY,{mode,
          seconds:Math.round((Date.now()-startedAt)/1000),probes});
        return {child,url:'http://127.0.0.1:'+port,template,mode,instanceBinding:binding};
      }
      await new Promise(resolve=>setTimeout(resolve,350));
      const silenceMs=Date.now()-lastChildOutputAt;
      if(silenceMs>=coldStartWatchdogMs &&
         Date.now()-lastWatchdogLogAt>=coldStartWatchdogMs){
        lastWatchdogLogAt=Date.now();
        log((staticHost?'Installed Native':'Vite fallback')+
          ' cold start waiting: '+Math.round((Date.now()-startedAt)/1000)+
          's elapsed; probes='+probes+'; child silent '+
          Math.round(silenceMs/1000)+'s; last heartbeat: '+(lastHeartbeatStage??'none'));
      }
    }
  } catch(error) {
    flushChildRemainders();
    emitStage(DESKTOP_HEALTH_STAGES.HOST_FAILED,
      coldStartDetail('error',{error:String(error?.message??error).slice(0,300)}));
    stopHost(child,template);
    throw error;
  } finally {
    signal?.removeEventListener('abort',cancelPending);
  }
  const cancelled=signal?.aborted;
  const exited=hasHostExited(child);
  flushChildRemainders();
  const reason=cancelled?'cancelled':launchError?'launch-error':exited?'exited':'not-ready';
  emitStage(DESKTOP_HEALTH_STAGES.HOST_FAILED,
    coldStartDetail(reason,{
      code:exited?(child.signalCode??child.exitCode??null):null,
      launchCode:launchError?(launchError.code||'SPAWN_ERROR'):null}));
  stopHost(child,template);
  throw Error(cancelled
    ? 'Desktop Native startup cancelled by shutdown'
    : launchError
    ? 'Canonical Native server could not start: '+(launchError.code||'SPAWN_ERROR')
    : exited
      ? 'Canonical Native server exited before HTTP readiness: '+
          (child.signalCode||child.exitCode)
      : formatColdStartFailure({
          mode:staticHost?'installed-host':'vite-fallback',
          stage:runtimeReadyAt===null?'not reached':'ready',
          probes,
          seconds:Math.round((Date.now()-startedAt)/1000),
          deadline:deadlineKind(),
          childSilentSeconds:Math.round((Date.now()-lastChildOutputAt)/1000),
          lastHeartbeat:lastHeartbeatStage}));
}
// Detect a Native host that dies after successful boot. Only the current host
// can request recovery; deliberate shutdown, rollback and stale children cannot.
function watchHostAfterReady(child,{isCurrent,isStopping,onUnexpectedExit}={}) {
  if(!child || typeof child.once!=='function' ||
     typeof child.off!=='function' || typeof isCurrent!=='function' ||
     typeof isStopping!=='function' || typeof onUnexpectedExit!=='function')
    throw TypeError('Native host exit watcher requires a supervised child and guards');
  let active=true,delivered=false;
  const onExit=(code,signal)=>{
    if(!active || delivered || isStopping() || !isCurrent(child))return;
    delivered=true;
    onUnexpectedExit(Object.freeze({
      code:Number.isInteger(code)?code:null,
      signal:typeof signal==='string'?signal:null,
    }));
  };
  child.once('exit',onExit);
  // A process can exit between readiness and watcher registration.
  if(hasHostExited(child))queueMicrotask(()=>onExit(child.exitCode,child.signalCode));
  return ()=>{
    active=false;
    child.off('exit',onExit);
  };
}
// A Product Runtime may be an orphan if its Native parent crashed.
// Never auto-launch another Product Runtime until its owner can attest the
// previous process is gone. Unenrolled Desktop Dev can recover once.
function canAutoRelaunchHost({packaged,alreadyRetried,productIdentityPresent}={}) {
  return packaged===true && alreadyRetried===false &&
    productIdentityPresent===false;
}
function stopHost(child,template=null) {
  // Reuse the OS-owned synchronous Win32 process-tree policy. The old
  // asynchronous taskkill outlived Electron and could strand the supervised
  // Product Runtime when the parent disappeared. Never scan by process name.
  if(!child?.pid || hasHostExited(child)) return true;
  if(process.platform==='win32') {
    if(typeof template==='string') {
      try {
        const {stopOwnedWindowsProcessTree}=require(join(template,
          'system','adapters','desktop','owned-process-tree.cjs'));
        if(stopOwnedWindowsProcessTree(child.pid)) return true;
      } catch { /* No unverified or legacy process-tree authority. */ }
    }
    // Never kill only the Node Native host on Windows: it may own a
    // PyInstaller bootloader and a separately running Product Runtime child.
    // On policy failure retain the exact host PID for an owned retry; the
    // Electron before-quit gate must refuse exit until the tree is stopped.
    return false;
  }
  // Non-Windows development hosts do not launch this Windows Product child.
  try { child.kill('SIGTERM'); } catch {}
  return false;
}
module.exports={startHost,stopHost,freePort,isReady,watchHostAfterReady,canAutoRelaunchHost,formatColdStartFailure};
