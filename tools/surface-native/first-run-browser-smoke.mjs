#!/usr/bin/env node
// First-run DOM integration proof using real ESM modules in disposable Chromium.
import {readFile} from 'node:fs/promises';
import {createServer} from 'node:http';
import {dirname,isAbsolute,join,normalize,relative,resolve,sep} from 'node:path';
import {runBrowser} from '../browser-proof/chromium.mjs';
const ROOT=resolve('.');
const ENTRY='system/surface/ui/first-run.mjs';
const NATIVE_STATE_ADAPTER='system/adapters/native/first-run-state.mjs';
const RE=/\b(?:import|export)\s+(?:[^;]*?\s+from\s*)?["']([^"']+)["']/g;
const DYNAMIC=/\bimport\(\s*["']([^"']+)["']\s*\)/g;
const key=p=>'ordax-oobe/'+p.split('/').map(encodeURIComponent).join('/');
function dependency(path,sub) {
 if(!sub.startsWith('.'))throw Error('Non-local dependency: '+sub);
 const next=normalize(join(dirname(path),sub)).replaceAll('\\','/');
 const r=relative(ROOT,resolve(ROOT,next));
 if(r==='..'||r.startsWith('..'+sep)||isAbsolute(r))throw Error('Dependency escapes root');
 return next;
}
async function sources() {
 const waiting=[ENTRY,NATIVE_STATE_ADAPTER], found=new Map();
 while(waiting.length) {
  const p=waiting.pop();if(found.has(p))continue;
  const s=await readFile(join(ROOT,p),'utf8');found.set(p,s);
  for(const m of [...s.matchAll(RE),...s.matchAll(DYNAMIC)])waiting.push(dependency(p,m[1]));
 }
 return Object.fromEntries([...found].map(([p,s])=>[p,
   s.replace(RE,(all,sub)=>all.replace(sub,key(dependency(p,sub))))
    .replace(DYNAMIC,(all,sub)=>all.replace(sub,key(dependency(p,sub))))
 ]));
}

const SYMBOL_PATH='system/surface/ui/brand/ordax-symbol.png';

// Serve the exact checked-out ESM sources and canonical brand asset from one
// ephemeral loopback origin. A blob:null module cannot resolve import.meta.url
// relative assets; an actual Native/Web Surface has a hierarchical origin.
async function createProofSourceServer(modules) {
 const symbol=await readFile(join(ROOT,SYMBOL_PATH));
 const server=createServer((request,response)=>{
  let path;
  try { path=decodeURIComponent(new URL(request.url??'/', 'http://127.0.0.1').pathname.slice(1)); }
  catch { response.writeHead(400);response.end();return; }
  const isModule=Object.hasOwn(modules,path);
  if(!isModule && path!==SYMBOL_PATH){response.writeHead(404);response.end();return;}
  response.writeHead(200,{
   'Content-Type':isModule?'text/javascript; charset=utf-8':'image/png',
   'Access-Control-Allow-Origin':'*',
   'Cache-Control':'no-store',
   'X-Content-Type-Options':'nosniff',
  });
  response.end(isModule?modules[path]:symbol);
 });
 await new Promise((resolvePromise,reject)=>{
  server.once('error',reject);
  server.listen(0,'127.0.0.1',resolvePromise);
 });
 const address=server.address();
 if(!address || typeof address==='string')throw Error('Proof source server has no port');
 return {
  origin:'http://127.0.0.1:'+address.port,
  close:()=>new Promise(resolvePromise=>server.close(resolvePromise)),
 };
}

async function scenario(modules,css,origin) {
 document.open();
 document.write('<!doctype html><html lang="pt-BR"><head><meta charset="utf-8"></head><body><main id="proof-root"></main></body></html>');
 document.close();
 const style=document.createElement('style');style.textContent=css;document.head.append(style);
 const urls={},map={};
 for(const path of Object.keys(modules)) {
  urls[path]=origin+'/'+path.split('/').map(encodeURIComponent).join('/');
  map['ordax-oobe/'+path.split('/').map(encodeURIComponent).join('/')]=urls[path];
 }
 const script=document.createElement('script');script.type='importmap';
 script.textContent=JSON.stringify({imports:map});document.head.append(script);
 const {mountFirstRunExperience}=await import(urls['system/surface/ui/first-run.mjs']);
 const {createNativeFirstRunStateStore}=await import(urls['system/adapters/native/first-run-state.mjs']);
 const root=document.querySelector('#proof-root');
 const delay=()=>new Promise(done=>setTimeout(done,0));
 const get=kind=>document.querySelector('[data-first-run-action="'+kind+'"]');
 const click=async kind=>{
  if(kind==='finish'){
   const consent=document.querySelector('[data-first-run-system-terms-acceptance]');
   if(!consent)throw Error('Missing OS terms acknowledgement');
   if(!consent.checked){
    if(!get('finish')?.disabled)throw Error('OS entry must require acknowledgement');
    consent.checked=true;consent.dispatchEvent(new Event('change',{bubbles:true}));
   }
  }
  const b=get(kind);if(!b||b.disabled)throw Error('Missing/disabled '+kind);
  b.click();await delay();
 };
 const defaultState=()=>({schema:'ordax.first-run-state/1',completed:false,locale:'pt-BR',timeZone:'America/Bahia',accountMode:null});
 async function fixture({identity=false,signedOut=false,publicSignupEnabled=false,failSave=false,holdIdentityProbe=false,localSession=false,localSessionStartsConfigured=false,network=false,signOutKeepsSession=false,workingCredentials=false,registerAction=false,networkStatusFails=false,networkScanFails=false,holdNetworkScan=false,holdNetworkConnect=false,unconfirmedSignIn=false}={}) {
  let state=defaultState(),session=identity?{state:'signed-in',subjectId:'owner-A',displayName:'Proof User'}:signedOut?{state:'signed-out'}:{state:'unavailable'};
  let fail=failSave;let refreshSession=null;let releaseIdentityProbe=null;const writes=[],listeners=new Set(),actionListeners=new Set();let prefs={};
  let reads=0,posts=0;
  // Disposable HTTP semantics; the real native JS adapter owns GET/POST handling.
  // Actual disk durability and native host authorization are tested separately.
  const transport={
   async fetch(path,options) {
    if(path!=='/__ordax/native/first-run' || options.credentials!=='same-origin'
       || options.cache!=='no-store') throw Error('Unexpected Native state transport');
    if(options.method==='GET') {
     reads+=1;
     return new Response(JSON.stringify(state),{status:200,headers:{'Content-Type':'application/json'}});
    }
    if(options.method==='POST') {
     posts+=1;
     if(options.headers?.['Content-Type']!=='application/json')throw Error('Native JSON content-type missing');
     if(fail)return new Response(null,{status:503});
     const next=JSON.parse(options.body);
     if(state.completed && JSON.stringify(state)!==JSON.stringify(next))return new Response(null,{status:409});
     state=next;writes.push(next);
     return new Response(null,{status:204});
    }
    throw Error('Unexpected Native HTTP method');
   },
  };
  const stateStore=await createNativeFirstRunStateStore(transport);
  const preferences={schema:'ordax.preference-runtime/1',getSnapshot:()=>prefs,
   set(key,value){prefs={...prefs,[key]:value};},subscribe(){return ()=>{};}};
  const identitySession={schema:'ordax.identity-session/1',getSnapshot:()=>session,
   subscribe(listener){listeners.add(listener);listener(session);return ()=>listeners.delete(listener);},
   async refresh(){
    if(holdIdentityProbe)await new Promise(resolve=>{releaseIdentityProbe=resolve;});
    if(refreshSession)session=refreshSession;return session;
   }};
  const identityActions={schema:'ordax.identity-actions/1',getSnapshot:()=>({supportedActions:session.state==='signed-in'?['sign-out']:session.state==='signed-out'?['sign-in',...(registerAction?['register']:[])]:[]}),
   subscribe(listener){actionListeners.add(listener);listener(this.getSnapshot());return ()=>actionListeners.delete(listener);},async execute(action){
    if(action!=='sign-out')throw Error('unavailable proof identity');
    if(signOutKeepsSession)return;
    session={state:'signed-out'};refreshSession=null;
    for(const listener of listeners)listener(session);
    for(const listener of actionListeners)listener(identityActions.getSnapshot());
   }};
  // A disposable identity-credentials authority that accepts one proof
  // account: sign-in publishes the signed-in session through the shared
  // session closure (the wizard re-reads it via refresh()), a wrong
  // password is rejected, and direct Native registration stays denied
  // by policy — the production rule the hosted-signup proof already
  // relies on.
  let identitySignInCalls=0;
  const workingCredentialsPort={
   schema:'ordax.identity-credentials/1',
   async signIn({email,password}){
    identitySignInCalls+=1;
    if(email!=="prova@ordax.com.br"||password!=="senha-certa-1")throw Error('Invalid OrdaX credentials');
    // Variant: the credentials resolve authenticated, but the session
    // re-read still reports signed-out (the port never publishes it).
    if(unconfirmedSignIn)return {authenticated:true};
    session={state:'signed-in',subjectId:'owner-A',displayName:'Proof User',email:'prova@ordax.com.br'};
    for(const listener of listeners)listener(session);
    return {authenticated:true};
   },
   async register(){throw Error('Direct Native registration is denied by policy');},
   async registrationPolicy(){return {registrationEnabled:false,publicRegistrationEnabled:true};},
  };
  const identityCredentials=workingCredentials?workingCredentialsPort:signedOut?{
   schema:'ordax.identity-credentials/1',
   async signIn(){throw Error('Sign-in cannot run during hosted-registration proof');},
   async register(){throw Error('Direct Native registration must not run during hosted-registration proof');},
   async registrationPolicy(){return {
     registrationEnabled:false,publicRegistrationEnabled:publicSignupEnabled,
   };},
  }:null;
  // A disposable local-session authority: it validates the secret like the
  // real host must, then publishes the configured snapshot. The wizard
  // re-reads getSnapshot after configureCredential, so the port also
  // notifies its listeners on every change.
  let localSessionConfigured=localSessionStartsConfigured,localSessionConfigureCalls=0;
  const localSessionListeners=new Set();
  const localSessionSnapshot=()=>({schema:'ordax.local-session/1',state:'unlocked',credentialConfigured:localSessionConfigured,canLock:localSessionConfigured,protectionScope:'surface-session-not-storage-encryption'});
  let localSessionConfigureFails=false;
  const localSessionPort=localSession?{
   schema:'ordax.local-session/1',
   getSnapshot:localSessionSnapshot,
   subscribe(listener){localSessionListeners.add(listener);listener(localSessionSnapshot());return ()=>localSessionListeners.delete(listener);},
   async configureCredential(secret){
    localSessionConfigureCalls+=1;
    if(localSessionConfigureFails)throw Error('Local session authority rejected the credential');
    if(typeof secret!=='string'||secret.length<6||secret.length>128||!secret.trim())throw Error('Local session secret must contain 6-128 characters and not only whitespace');
    localSessionConfigured=true;
    const snapshot=localSessionSnapshot();
    for(const listener of localSessionListeners)listener(snapshot);
    return snapshot;
   },
   async removeCredential(){localSessionConfigured=false;const snapshot=localSessionSnapshot();for(const listener of localSessionListeners)listener(snapshot);return snapshot;},
   async lock(){return localSessionSnapshot();},
   async unlock(){return localSessionSnapshot();},
  }:null;
  // A disposable network-management authority: two networks with distinct
  // signal strength, one saved. connect() only accepts the right password
  // for the selected SSID, like the real host must; a wrong password is
  // rejected as a WPA authentication failure (409 + authentication-failed),
  // which the wizard renders as its authentication message. The wizard
  // re-renders from the snapshot each port call returns.
  let networkScanCalls=0,networkConnectCalls=0,networkCurrentSsid=null;
  let releaseNetworkScan=null,releaseNetworkConnect=null;
  const networkEntries=[
   {ssid:"Casa-5G",signalDbm:-42,security:"wpa-psk",connected:false,saved:true},
   {ssid:"Vizinho-2G",signalDbm:-71,security:"wpa-psk",connected:false,saved:false},
  ];
  const networkSnapshot=()=>({wifiInterface:"wlan0",currentSsid:networkCurrentSsid,savedSsid:"Casa-5G",
   networks:networkEntries.map((entry)=>({...entry,connected:entry.ssid===networkCurrentSsid}))});
  const networkPort=network?{
   schema:"ordax.network-management/1",
   async status(){if(networkStatusFails)throw new Error("Wi-Fi status read failed");return networkSnapshot();},
   async scan(){networkScanCalls+=1;if(holdNetworkScan)await new Promise((resolve)=>{releaseNetworkScan=resolve;});if(networkScanFails){const error=new Error("Wi-Fi scan failed");error.status=409;error.networkReason="scan-failed";throw error;}return networkSnapshot();},
   async connect({ssid,password}){
    networkConnectCalls+=1;
    if(holdNetworkConnect)await new Promise((resolve)=>{releaseNetworkConnect=resolve;});
    const entry=networkEntries.find((candidate)=>candidate.ssid===ssid);
    if(!entry||password!=="senha-correta-8"){
     const error=new Error("WPA authentication failed");
     error.status=409;error.networkReason="authentication-failed";
     throw error;
    }
    networkCurrentSsid=ssid;
    return networkSnapshot();
   },
   async disconnect(){networkCurrentSsid=null;return networkSnapshot();},
   async forget(){const entry=networkEntries.find((candidate)=>candidate.ssid==="Casa-5G");if(entry)entry.saved=false;return networkSnapshot();},
   async reconnect(){return networkSnapshot();},
  }:null;
  return {ports:{stateStore,preferences,identitySession,identityActions,identityCredentials,localSession:localSessionPort,networkManagement:networkPort},
   get state(){return state;},get writes(){return writes;},get prefs(){return prefs;},
   get reads(){return reads;},get posts(){return posts;},
   get localSessionConfigured(){return localSessionConfigured;},
   get localSessionConfigureCalls(){return localSessionConfigureCalls;},
   get networkScanCalls(){return networkScanCalls;},
   get networkConnectCalls(){return networkConnectCalls;},
   get networkCurrentSsid(){return networkCurrentSsid;},
   get identitySignInCalls(){return identitySignInCalls;},
   releaseIdentityProbe(){releaseIdentityProbe?.();releaseIdentityProbe=null;},
   releaseNetworkScan(){releaseNetworkScan?.();releaseNetworkScan=null;},
   releaseNetworkConnect(){releaseNetworkConnect?.();releaseNetworkConnect=null;},
   async freshStateStore(){return createNativeFirstRunStateStore(transport);},
   failSave(v){fail=v;},failConfigure(v){localSessionConfigureFails=v;},onRefresh(next){refreshSession=next;},session(next){session=next;for(const fn of listeners)fn(next);for(const fn of actionListeners)fn(identityActions.getSnapshot());}};
 }
 async function reachAccount(){
  if(!document.querySelector('[data-first-run-locale]'))throw Error('Missing welcome language selector');
  await click('next');
  await click('next');
  if(!get('account-local'))throw Error('Missing account step');
 }
 async function finishLocal(){
  await click('account-local');
  // The canonical journey (FIRST_RUN_JOURNEY) walks security -> spaces ->
  // aura -> ready; the optional spaces/aura steps are walked, not skipped.
  await click('next');
  await click('next');
  await click('next');
  if(document.querySelector('.ordax-first-run')?.dataset.firstRunStep!=='ready')
    throw Error('Security must lead to final review through spaces and aura');
  await click('finish');
 }
 const checks={};

 // A native Surface relaunch must reread the keyboard owner; First Run must
 // not invent an intermediate receipt or pretend the physical layout changed.
 const keyboardOwner=await fixture();
 let keyboardReads=0,keyboardMutations=0;
 let keyboardState={
  configuredLayoutId:'br-abnt2',appliedLayoutId:'br-abnt2',
  supportedLayoutIds:['br-abnt2','us'],restartRequired:false,
 };
 keyboardOwner.ports.keyboardLayout={
  schema:'ordax.keyboard-layout/1',
  async read(){keyboardReads+=1;return {...keyboardState};},
  async configure(){keyboardMutations+=1;throw Error('OOBE must stay read-only');},
 };
 const keyboardFirst=mountFirstRunExperience(root,keyboardOwner.ports);
 await delay();
 const firstStatus=document.querySelector('[data-first-run-keyboard-status]')?.textContent??'';
 checks.nativeKeyboardReadOnly=firstStatus.includes('ABNT2')
  && firstStatus.includes('Layout configurado:')
  && !document.querySelector('[data-first-run-keyboard-layout]')
  && keyboardMutations===0;
 keyboardFirst.destroy();
 checks.restartWithoutReceipt=!keyboardOwner.state.completed && keyboardOwner.writes.length===0;

 keyboardState={
  configuredLayoutId:'us',appliedLayoutId:'us',
  supportedLayoutIds:['br-abnt2','us'],restartRequired:false,
 };
 const keyboardSecond=mountFirstRunExperience(root,{
  ...keyboardOwner.ports,stateStore:await keyboardOwner.freshStateStore(),
 });
 await delay();
 const resumedStatus=document.querySelector('[data-first-run-keyboard-status]')?.textContent??'';
 checks.relaunchRefreshesNativeKeyboard=resumedStatus.includes('English (US)')
  && !resumedStatus.includes('ABNT2') && keyboardReads===2
  && keyboardMutations===0;
 checks.noKeyboardOwnerInReceipt=!Object.prototype.hasOwnProperty.call(keyboardOwner.state,'keyboardLayoutId')
  && keyboardOwner.writes.length===0;
 keyboardSecond.destroy();

 const cursorFixture=await fixture();
 let checkpoint={schema:'ordax.first-run-cursor/1',step:'security'};
 const savedCursorSteps=[];
 const cursorPort={
  schema:'ordax.first-run-cursor/1',
  load(){return checkpoint;},
  async save(step){checkpoint={...checkpoint,step};savedCursorSteps.push(step);return checkpoint;},
 };
 const resumedSecurity=mountFirstRunExperience(root,{
  ...cursorFixture.ports,resumeCursor:cursorPort,
 });
 checks.resumeReconfirmsAccount=!!get('account-local');
 await click('account-local');await delay();
 checks.laterStepsPersistAccountCursor=checkpoint.step==='account'
  && document.querySelector('.ordax-first-run')?.dataset.firstRunStep==='security' && savedCursorSteps.includes('account');
 resumedSecurity.destroy();
 const resumedAccount=mountFirstRunExperience(root,{
  ...cursorFixture.ports,
  stateStore:await cursorFixture.freshStateStore(),
  resumeCursor:cursorPort,
 });
 checks.resumesAccountWithoutIdentity=!!get('account-local')
  && cursorFixture.writes.length===0 && !cursorFixture.state.completed;
 resumedAccount.destroy();

 // A resumed First Run with a network cursor mounts directly on the
 // network step and issues the initial status read: safeFirstRunResumeStep
 // passes "network" through (only later steps map back to account).
 const resumeNetworkFixture=await fixture({network:true});
 let resumeNetworkCheckpoint={schema:'ordax.first-run-cursor/1',step:'network'};
 const resumeNetworkCursorPort={
  schema:'ordax.first-run-cursor/1',
  load(){return resumeNetworkCheckpoint;},
  async save(step){resumeNetworkCheckpoint={...resumeNetworkCheckpoint,step};return resumeNetworkCheckpoint;},
 };
 const resumedNetwork=mountFirstRunExperience(root,{
  ...resumeNetworkFixture.ports,resumeCursor:resumeNetworkCursorPort,
 });
 await delay();
 const resumeNetworkListOrder=()=>[...document.querySelectorAll('.ordax-first-run-network-list [data-first-run-action="network-select"]')].map((button)=>button.dataset.firstRunSsid).join(',');
 const resumeNetworkCurrent=()=>document.querySelector('.ordax-first-run-network-current')?.textContent??'';
 checks.resumeNetworkMountsOnNetworkStep=document.querySelector('.ordax-first-run')?.dataset.firstRunStep==='network'
  && resumeNetworkListOrder()==='Casa-5G,Vizinho-2G'
  && resumeNetworkCurrent().includes('Sem rede conectada')
  && resumeNetworkFixture.networkScanCalls===0;
 await click('next');
 checks.resumeNetworkFlowContinuesToAccount=document.querySelector('.ordax-first-run')?.dataset.firstRunStep==='account';
 resumedNetwork.destroy();

 // Resume sweep: a network cursor on Desktop (which has no network step)
 // resumes at the next journey step, never rewound to welcome.
 const desktopResumeFixture=await fixture({network:true});
 const desktopResumeCursor={schema:'ordax.first-run-cursor/1',
  load(){return {schema:'ordax.first-run-cursor/1',step:'network'};},
  async save(step){return {schema:'ordax.first-run-cursor/1',step};}};
 const desktopResumed=mountFirstRunExperience(root,{
  ...desktopResumeFixture.ports,productMode:'desktop',resumeCursor:desktopResumeCursor,
 });
 await delay();
 checks.desktopResumeNetworkCursorMountsOnAccount=
  document.querySelector('.ordax-first-run')?.dataset.firstRunStep==='account';
 desktopResumed.destroy();

 // Confirmed regional preferences survive interruption at welcome (after
 // going back) and a legacy regional cursor: no silent reset to defaults.
 const resumeLocaleFixture=await fixture({network:true});
 resumeLocaleFixture.ports.preferences.set('regional.locale','en-US');
 resumeLocaleFixture.ports.preferences.set('regional.time-zone','America/Manaus');
 const resumeWelcomeCursor={schema:'ordax.first-run-cursor/1',
  load(){return {schema:'ordax.first-run-cursor/1',step:'welcome'};},
  async save(step){return {schema:'ordax.first-run-cursor/1',step};}};
 const resumedWelcome=mountFirstRunExperience(root,{
  ...resumeLocaleFixture.ports,resumeCursor:resumeWelcomeCursor,
 });
 await delay();
 checks.resumeWelcomeKeepsConfirmedLocale=
  document.querySelector('.ordax-first-run')?.dataset.firstRunStep==='welcome'
  && document.documentElement.lang==='en-US'
  && document.querySelector('[data-first-run-locale]')?.value==='en-US';
 resumedWelcome.destroy();
 const resumeRegionalCursor={schema:'ordax.first-run-cursor/1',
  load(){return {schema:'ordax.first-run-cursor/1',step:'regional'};},
  async save(step){return {schema:'ordax.first-run-cursor/1',step};}};
 const resumedRegional=mountFirstRunExperience(root,{
  ...resumeLocaleFixture.ports,
  stateStore:await resumeLocaleFixture.freshStateStore(),
  resumeCursor:resumeRegionalCursor,
 });
 await delay();
 checks.resumeRegionalKeepsSavedLocale=
  document.querySelector('.ordax-first-run')?.dataset.firstRunStep==='welcome'
  && document.documentElement.lang==='en-US'
  && document.querySelector('[data-first-run-locale]')?.value==='en-US';
 resumedRegional.destroy();

 // A completed receipt wins over a stale/legacy cursor: remounting after
 // finishing never reopens the wizard and never throws on the cursor.
 const completedFixture=await fixture();
 const completedWizard=mountFirstRunExperience(root,completedFixture.ports);
 await reachAccount();await finishLocal();await delay();
 completedWizard.destroy();
 const staleCursor={schema:'ordax.first-run-cursor/1',
  load(){return {schema:'ordax.first-run-cursor/1',step:'ready'};},
  async save(step){return {schema:'ordax.first-run-cursor/1',step};}};
 const completedRemount=mountFirstRunExperience(root,{
  ...completedFixture.ports,
  stateStore:await completedFixture.freshStateStore(),
  resumeCursor:staleCursor,
 });
 await delay();
 checks.completedReceiptIgnoresStaleCursor=completedRemount.shown===false
  && !document.querySelector('.ordax-first-run');
 completedRemount.destroy();

 const gated=await fixture({signedOut:true,publicSignupEnabled:false});
 const gatedWizard=mountFirstRunExperience(root,gated.ports);
 await reachAccount();await delay();
 checks.hostedSignupDeniedWhenPublicRegistrationClosed=
  !document.querySelector('[data-first-run-hosted-signup]')
  && document.querySelector('.ordax-first-run-account-help')?.textContent.includes('Novos cadastros ainda não estão disponíveis')
  && !document.querySelector('[data-first-run-action="account-mode"]')
  && !!get('account-local');
 gatedWizard.destroy();

 // Server explicitly permits public Web registration but still denies Native.
 // The First Run must expose the canonical site, not activate direct registration.
 const webEnabled=await fixture({signedOut:true,publicSignupEnabled:true});
 const webEnabledWizard=mountFirstRunExperience(root,webEnabled.ports);
 await reachAccount();await delay();
 const hostedSignup=document.querySelector('[data-first-run-hosted-signup]');
 checks.hostedSignupShownOnlyWhenPublicAuthorized=
  hostedSignup?.getAttribute('href')==='https://ordax.com.br/cadastro/'
  && hostedSignup?.getAttribute('target')==='_blank'
  && hostedSignup?.getAttribute('rel')==='noopener noreferrer'
  && !document.querySelector('[data-first-run-action="account-mode"]')
  && !!get('account-local');
 webEnabledWizard.destroy();

 // A Native host bridge must receive the signup announcement instead of
 // navigating the privileged Surface: the link click posts one message
 // per click and the wizard stays on the account step.
 const bridgeCalls=[];
 const fakeBridge={isAvailable:()=>true,postMessage:(win,msg)=>{bridgeCalls.push(msg);}};
 const bridged=await fixture({signedOut:true,publicSignupEnabled:true});
 const bridgedWizard=mountFirstRunExperience(root,{...bridged.ports,hostedSignupBridge:fakeBridge});
 await reachAccount();await delay();
 const hostedSignupLink=()=>document.querySelector('[data-first-run-hosted-signup]');
 if(!hostedSignupLink())throw Error('Missing hosted signup link');
 hostedSignupLink().click();await delay();
 checks.hostedSignupBridgeAnnouncesSignup=bridgeCalls.length===1
  && bridgeCalls[0]?.type==='account.signup.open'
  && document.querySelector('.ordax-first-run')?.dataset.firstRunStep==='account';
 hostedSignupLink().click();await delay();
 checks.hostedSignupBridgeAnnouncesEveryClick=bridgeCalls.length===2
  && bridgeCalls[1]?.type==='account.signup.open'
  && document.querySelector('.ordax-first-run')?.dataset.firstRunStep==='account';
 bridgedWizard.destroy();

 // A bridge that throws on postMessage must not break the wizard: the
 // request returns false and the account step stays open.
 const throwingBridge={isAvailable:()=>true,postMessage:()=>{throw Error('Bridge rejected the signup command');}};
 const throwing=await fixture({signedOut:true,publicSignupEnabled:true});
 const throwingWizard=mountFirstRunExperience(root,{...throwing.ports,hostedSignupBridge:throwingBridge});
 await reachAccount();await delay();
 if(!hostedSignupLink())throw Error('Missing hosted signup link');
 hostedSignupLink().click();await delay();
 checks.hostedSignupBridgeThrowKeepsWizardOpen=document.querySelector('.ordax-first-run')?.dataset.firstRunStep==='account'
  && !!get('account-local') && !document.querySelector('.ordax-first-run-error');
 throwingWizard.destroy();

 // The optional device name is confirmed by the canonical owner before any
 // first-use completion receipt. A failed rename must leave setup retryable.
 const named=await fixture();
 let currentName='OrdaX inicial', renameCalls=0, rejectRename=true;
 const profile={
   schema:'ordax.device-profile-port/1',
   getSnapshot(){return {schema:'ordax.device-profile/1',devicePublicId:'ordax-12345678',displayName:currentName};},
   async rename(name){
     renameCalls++;
     if(rejectRename)throw Error('owner unavailable');
     currentName=name;return this.getSnapshot();
   },
 };
 mountFirstRunExperience(root,{...named.ports,deviceProfile:profile});
 await reachAccount();await click('account-local');await click('next');await click('next');await click('next');
 const nameField=document.querySelector('[data-first-run-device-name]');
 checks.optionalDeviceNameInFinalReview=!!nameField
   && document.querySelector('.ordax-first-run')?.dataset.firstRunStep==='ready';
 if(nameField){
   nameField.value='Meu   OrdaX';
   nameField.dispatchEvent(new Event('input',{bubbles:true}));
 }
 await click('finish');
 checks.deviceRenameFailureKeepsFirstRun=!named.state.completed
   && named.writes.length===0
   && document.querySelector('.ordax-first-run-error')?.textContent.includes('nome do dispositivo')
   && renameCalls===1;
 rejectRename=false;
 await click('finish');
 checks.deviceRenameConfirmedBeforeReceipt=named.state.completed
   && currentName==='Meu OrdaX' && renameCalls===2 && named.writes.length===1
   && !document.querySelector('.ordax-first-run');

 // Native Desktop reuses this wizard, but its review must never claim USB.
 const desktop=await fixture();
 mountFirstRunExperience(root,{...desktop.ports,productMode:'desktop'});
 await click('next');
 checks.desktopSkipsSystemNetworkSetup=
   document.querySelectorAll('.ordax-first-run-steps li').length===6
   && document.querySelector('.ordax-first-run')?.dataset.firstRunStep==='account'
   && !document.querySelector('[data-first-run-action="account-network"]')
   && ![...document.querySelectorAll('.ordax-first-run-steps li')].some((item) => item.textContent.trim()==='Rede')
   && [...document.querySelectorAll('.ordax-first-run-steps li[data-state="done"]')].map((item) => item.textContent.trim()).join(',')==='Idioma';
 await click('account-local');
 checks.desktopSecurityHasNoUSB=!document.querySelector('.ordax-first-run-body')?.textContent.includes('pendrive')
   && document.querySelector('.ordax-first-run-body')?.textContent.includes('OrdaX Desktop');
 await click('next');await click('next');await click('next');
 checks.desktopReviewHasNoUSB=!document.querySelector('.ordax-first-run-body')?.textContent.includes('pendrive')
   && document.querySelector('.ordax-first-run-body')?.textContent.includes('OrdaX Desktop');
 await click('finish');
 checks.desktopUsesSameDurableReceipt=desktop.state.completed && desktop.writes.length===1;

 // Switching the welcome language must re-render the whole wizard,
 // including the progress rail, in the chosen language. The catalog
 // audit only proves the strings exist; this proves the rail shows them.
 const localeRail=await fixture();
 const localeRailWizard=mountFirstRunExperience(root,localeRail.ports);
 const railLabels=()=>[...document.querySelectorAll('.ordax-first-run-steps li')].map((item)=>item.textContent.trim());
 checks.railStartsInPortuguese=railLabels().join(',')==='Idioma,Rede,Conta,Proteção,Espaços,Aura,Pronto'
  && document.documentElement.lang==='pt-BR';
 const localeSelect=document.querySelector('[data-first-run-locale]');
 if(!localeSelect)throw Error('Missing welcome language selector');
 localeSelect.value='en-US';
 localeSelect.dispatchEvent(new Event('change',{bubbles:true}));
 await delay();
 checks.localeSwitchTranslatesRail=railLabels().join(',')==='Language,Network,Account,Protection,Spaces,Aura,Ready'
  && document.documentElement.lang==='en-US'
  && document.querySelector('.ordax-first-run')?.dataset.firstRunStep==='welcome';
 localeRailWizard.destroy();

 // The Desktop rail was proven in Portuguese (#2711) and the native rail
 // was proven translated (#2712); the Desktop rail in English was not.
 // On Desktop the rail must stay at 6 items with no Network step, and the
 // done step must read Language once the account step is reached.
 const desktopLocale=await fixture();
 const desktopLocaleWizard=mountFirstRunExperience(root,{...desktopLocale.ports,productMode:'desktop'});
 checks.desktopRailStartsInPortuguese=railLabels().join(',')==='Idioma,Conta,Proteção,Espaços,Aura,Pronto'
  && document.documentElement.lang==='pt-BR';
 const desktopLocaleSelect=document.querySelector('[data-first-run-locale]');
 if(!desktopLocaleSelect)throw Error('Missing welcome language selector');
 desktopLocaleSelect.value='en-US';
 desktopLocaleSelect.dispatchEvent(new Event('change',{bubbles:true}));
 await delay();
 checks.desktopRailTranslatesOnLocaleSwitch=railLabels().join(',')==='Language,Account,Protection,Spaces,Aura,Ready'
  && document.documentElement.lang==='en-US'
  && document.querySelector('.ordax-first-run')?.dataset.firstRunStep==='welcome';
 await click('next');
 checks.desktopRailDoneStepTranslates=document.querySelector('.ordax-first-run')?.dataset.firstRunStep==='account'
  && [...document.querySelectorAll('.ordax-first-run-steps li[data-state="done"]')].map((item)=>item.textContent.trim()).join(',')==='Language';
 desktopLocaleWizard.destroy();

 // The smoke walks spaces and aura but never selects a space: the gallery
 // toggle and the receipt line for spaces were unproven. Selecting a space
 // must update the count and the final review; the shared selection is
 // restored afterwards so later scenarios start from the default three.
 const spaceSelection=await fixture();
 mountFirstRunExperience(root,spaceSelection.ports);
 await reachAccount();
 await click('account-local');
 await click('next');
 if(document.querySelector('.ordax-first-run')?.dataset.firstRunStep!=='spaces')throw Error('Missing spaces step');
 const spaceCount=()=>document.querySelector('.ordax-first-run-spaces-count')?.textContent.trim()??'';
 const studyCard=()=>document.querySelector('[data-space-id="study"]');
 checks.spaceSelectionStartsWithThree=spaceCount()==='3 escolhidos'
  && studyCard()?.getAttribute('aria-pressed')==='false';
 if(!studyCard())throw Error('Missing study space card');
 studyCard().click();await delay();
 checks.spaceSelectionTogglesCount=spaceCount()==='4 escolhidos'
  && studyCard()?.getAttribute('aria-pressed')==='true';
 // The voice/describe control is disabled by design: it must stay visibly
 // unavailable on the spaces step, with the help text explaining why.
 checks.voiceButtonDisabledByDesign=get('spaces-describe')!==null
  && get('spaces-describe').disabled
  && get('spaces-describe').title==='Entrada por voz ainda não está disponível';
 checks.voiceHelpTextVisible=document.querySelector('.ordax-first-run-spaces-prompt p')?.textContent.trim()==='Prefere descrever? A entrada por voz ainda não está disponível nesta jornada.';
 await click('next');await click('next');
 if(document.querySelector('.ordax-first-run')?.dataset.firstRunStep!=='ready')throw Error('Spaces must lead to final review through aura');
 const spacesTerm=[...document.querySelectorAll('.ordax-first-run-summary dt')].find((term)=>term.textContent.trim()==='Espaços');
 checks.spaceSelectionReachesReceipt=spacesTerm?.nextElementSibling?.textContent.trim()==='4 sugestões escolhidas; ainda não criadas'
  && [...document.querySelectorAll('.ordax-first-run-ready-space')].map((tile)=>tile.textContent.trim()).join(',')==='Trabalho,Pessoal,Criação,Estudo';
 await click('finish');
 checks.spaceSelectionCompletesWithFour=spaceSelection.state.completed && spaceSelection.writes.length===1;
 // The selection lives inside each mount, not in shared module state: a
 // fresh wizard starts from the default three, even after the previous one
 // finished with four selected.
 const spaceFresh=await fixture();
 const spaceFreshWizard=mountFirstRunExperience(root,spaceFresh.ports);
 await reachAccount();
 await click('account-local');
 await click('next');
 if(document.querySelector('.ordax-first-run')?.dataset.firstRunStep!=='spaces')throw Error('Missing spaces step');
 checks.spaceSelectionStartsFreshForNextWizard=spaceCount()==='3 escolhidos'
  && studyCard()?.getAttribute('aria-pressed')==='false';
 spaceFreshWizard.destroy();

 // The smoke only ever walked the wizard forward: nothing proved the back
 // button keeps the user's choices. Going back from aura to spaces must
 // keep the space selection, the rail must recompute its done steps, and
 // going forward again must still complete with a single durable write.
 const backFixture=await fixture();
 mountFirstRunExperience(root,backFixture.ports);
 await reachAccount();
 await click('account-local');
 await click('next');
 if(document.querySelector('.ordax-first-run')?.dataset.firstRunStep!=='spaces')throw Error('Missing spaces step');
 const backSpaceCount=()=>document.querySelector('.ordax-first-run-spaces-count')?.textContent.trim()??'';
 const backStudyCard=()=>document.querySelector('[data-space-id="study"]');
 const backDoneLabels=()=>[...document.querySelectorAll('.ordax-first-run-steps li[data-state="done"]')].map((item)=>item.textContent.trim()).join(',');
 if(!backStudyCard())throw Error('Missing study space card');
 backStudyCard().click();await delay();
 await click('next');
 if(document.querySelector('.ordax-first-run')?.dataset.firstRunStep!=='aura')throw Error('Missing aura step');
 checks.backButtonPresentOnAura=get('back')!==null && !get('back').disabled;
 await click('back');
 checks.backFromAuraKeepsSpaceSelection=document.querySelector('.ordax-first-run')?.dataset.firstRunStep==='spaces'
  && backSpaceCount()==='4 escolhidos'
  && backStudyCard()?.getAttribute('aria-pressed')==='true';
 await click('back');
 checks.backFromSpacesReturnsToSecurity=document.querySelector('.ordax-first-run')?.dataset.firstRunStep==='security'
  && backDoneLabels()==='Idioma,Rede,Conta';
 await click('next');
 await click('next');
 await click('next');
 if(document.querySelector('.ordax-first-run')?.dataset.firstRunStep!=='ready')throw Error('Back then forward must reach final review');
 const backSpacesTerm=[...document.querySelectorAll('.ordax-first-run-summary dt')].find((term)=>term.textContent.trim()==='Espaços');
 checks.backThenForwardKeepsReceipt=backSpacesTerm?.nextElementSibling?.textContent.trim()==='4 sugestões escolhidas; ainda não criadas';
 await click('finish');
 checks.backThenForwardCompletes=backFixture.state.completed && backFixture.writes.length===1;

 // The final review is the last place the user checks their choices
 // before finishing, but only two of its lines were ever read (Espaços
 // and Bloqueio). The other five — Idioma, Fuso, Conta, Aura and
 // Execução — must match the choices made in the flow, in the offline,
 // identity and Desktop variants.
 const receiptValue=(term)=>[...document.querySelectorAll('.ordax-first-run-summary dt')].find((item)=>item.textContent.trim()===term)?.nextElementSibling?.textContent.trim()??'';
 const receiptOffline=await fixture();
 mountFirstRunExperience(root,receiptOffline.ports);
 await reachAccount();
 await click('account-local');
 await click('next');await click('next');await click('next');
 if(document.querySelector('.ordax-first-run')?.dataset.firstRunStep!=='ready')throw Error('Missing ready step');
 // A fresh mount prefers the machine's detected IANA time zone (contract
 // system/contracts/first-run-state-store.mjs: platform zones plus UTC);
 // only an undetectable/invalid zone falls back to America/Bahia. The
 // receipt must show that same value, not a hardcoded zone — on this PC
 // America/Sao_Paulo, on a UTC runner UTC.
 const detectedTimeZone=Intl.DateTimeFormat().resolvedOptions().timeZone;
 const expectedTimeZone=detectedTimeZone||'America/Bahia';
 checks.receiptShowsLocale=receiptValue('Idioma')==='Português (Brasil)';
 checks.receiptShowsDetectedTimeZone=receiptValue('Fuso')===expectedTimeZone;
 checks.receiptShowsLocalAccount=receiptValue('Conta')==='Somente local';
 checks.receiptShowsAuraPreviewAndUsbExecution=receiptValue('Aura')==='Prévia de preferências; permissões inalteradas' && receiptValue('Execução')==='Pendrive USB';
 await click('finish');
 const receiptIdentity=await fixture({identity:true});
 mountFirstRunExperience(root,receiptIdentity.ports);
 await reachAccount();
 await click('account-identity');
 await click('next');await click('next');await click('next');
 if(document.querySelector('.ordax-first-run')?.dataset.firstRunStep!=='ready')throw Error('Missing ready step');
 checks.receiptShowsIdentityAccount=receiptValue('Conta')==='Proof User';
 await click('finish');
 const receiptDesktop=await fixture();
 mountFirstRunExperience(root,{...receiptDesktop.ports,productMode:'desktop'});
 await click('next');
 await click('account-local');
 await click('next');await click('next');await click('next');
 if(document.querySelector('.ordax-first-run')?.dataset.firstRunStep!=='ready')throw Error('Missing ready step');
 checks.receiptShowsDesktopExecution=receiptValue('Execução')==='OrdaX Desktop';
 await click('finish');

 // The welcome step has two selectors and only the language one was
 // ever proved. Changing the time zone must update the draft, reach the
 // receipt and be saved as a preference. Unlike the language switch,
 // the zone change does not re-render the wizard — the select keeps its
 // value in place.
 const timeZoneFixture=await fixture();
 mountFirstRunExperience(root,timeZoneFixture.ports);
 const timeZoneSelect=document.querySelector('[data-first-run-time-zone]');
 timeZoneSelect.value='America/Manaus';
 timeZoneSelect.dispatchEvent(new Event('change',{bubbles:true}));
 checks.timeZoneSelectionKeepsChoice=document.querySelector('[data-first-run-time-zone]')?.value==='America/Manaus';
 await reachAccount();
 await click('account-local');
 await click('next');await click('next');await click('next');
 if(document.querySelector('.ordax-first-run')?.dataset.firstRunStep!=='ready')throw Error('Missing ready step');
 checks.timeZoneSelectionReachesReceipt=receiptValue('Fuso')==='America/Manaus';
 await click('finish');
 checks.timeZoneSelectionPersists=timeZoneFixture.prefs['regional.time-zone']==='America/Manaus' && timeZoneFixture.prefs['regional.locale']==='pt-BR';
 checks.timeZoneSelectionCompletes=timeZoneFixture.state.completed && timeZoneFixture.writes.length===1;

 // The selector must offer the platform IANA zones plus UTC — not only
 // the five Brazilian zones — so a machine outside Brazil (UTC runner
 // included) keeps its detected zone instead of recording America/Bahia.
 const utcTimeZoneFixture=await fixture();
 const utcTimeZoneWizard=mountFirstRunExperience(root,utcTimeZoneFixture.ports);
 const utcTimeZoneSelect=document.querySelector('[data-first-run-time-zone]');
 const offeredTimeZones=[...utcTimeZoneSelect.options].map((option)=>option.value);
 checks.timeZoneOptionsIncludeUtcAndPlatformZones=offeredTimeZones.includes('UTC')
  && offeredTimeZones.includes('Europe/London') && offeredTimeZones.length>100;
 checks.timeZoneOptionsKeepBrazilianZones=['America/Bahia','America/Sao_Paulo','America/Manaus','America/Rio_Branco','America/Noronha']
  .every((zone)=>offeredTimeZones.includes(zone));
 checks.timeZoneDetectedOutsideBrazilPreserved=utcTimeZoneSelect.value===expectedTimeZone;
 utcTimeZoneSelect.value='UTC';
 utcTimeZoneSelect.dispatchEvent(new Event('change',{bubbles:true}));
 await reachAccount();
 await click('account-local');
 await click('next');await click('next');await click('next');
 if(document.querySelector('.ordax-first-run')?.dataset.firstRunStep!=='ready')throw Error('Missing ready step');
 checks.timeZoneUtcSelectionReachesReceipt=receiptValue('Fuso')==='UTC';
 await click('finish');
 checks.timeZoneUtcSelectionPersists=utcTimeZoneFixture.prefs['regional.time-zone']==='UTC'
  && utcTimeZoneFixture.state.timeZone==='UTC' && utcTimeZoneFixture.state.completed;
 utcTimeZoneWizard.destroy();

 // The Aura step was never interacted with. Its four switches are a
 // preview only: auraDraft never leaves the wizard, so flipping a
 // switch must change the switch, never the receipt line and never the
 // durable state.
 const auraFixture=await fixture();
 mountFirstRunExperience(root,auraFixture.ports);
 await reachAccount();
 await click('account-local');
 await click('next');await click('next');
 if(document.querySelector('.ordax-first-run')?.dataset.firstRunStep!=='aura')throw Error('Missing aura step');
 const auraSwitch=(id)=>document.querySelector(`[data-aura-setting="${id}"]`);
 checks.auraTogglesStartWithDefaults=auraSwitch('processOnDevice')?.getAttribute('aria-checked')==='true'
  && auraSwitch('readOpenedFiles')?.getAttribute('aria-checked')==='true'
  && auraSwitch('summarizeNotifications')?.getAttribute('aria-checked')==='true'
  && auraSwitch('useInternet')?.getAttribute('aria-checked')==='false'
  && [...document.querySelectorAll('.ordax-first-run-aura-fixed')].filter((item)=>item.textContent.includes('sempre')).length===2;
 auraSwitch('useInternet').click();
 checks.auraToggleFlipsState=auraSwitch('useInternet')?.getAttribute('aria-checked')==='true';
 await click('next');
 if(document.querySelector('.ordax-first-run')?.dataset.firstRunStep!=='ready')throw Error('Missing ready step');
 checks.auraToggleKeepsReceiptPreview=receiptValue('Aura')==='Prévia de preferências; permissões inalteradas';
 await click('finish');
 checks.auraDraftNeverPersists=auraFixture.state.completed && auraFixture.writes.length===1
  && !['processOnDevice','readOpenedFiles','summarizeNotifications','useInternet'].some((key)=>Object.prototype.hasOwnProperty.call(auraFixture.state,key));

 // Portuguese is the source language and its flow is already proved
 // step by step (76 assertions). English was only proved on the
 // progress rail: the step bodies, the footer buttons and the final
 // review in en-US were never read live. Switching the language must
 // translate the whole flow, not just the rail.
 const englishFlow=await fixture();
 mountFirstRunExperience(root,englishFlow.ports);
 const englishSelect=document.querySelector('[data-first-run-locale]');
 if(!englishSelect)throw Error('Missing welcome language selector');
 englishSelect.value='en-US';
 englishSelect.dispatchEvent(new Event('change',{bubbles:true}));
 await delay();
 checks.englishWelcomeTranslates=document.querySelector('.ordax-first-run-body')?.textContent.includes('Hello.')
  && document.querySelector('[data-first-run-action="next"]')?.textContent.trim()==='Get started'
  && document.querySelector('.ordax-first-run')?.dataset.firstRunStep==='welcome';
 await click('next');
 if(document.querySelector('.ordax-first-run')?.dataset.firstRunStep!=='network')throw Error('Missing network step');
 await click('next');
 if(document.querySelector('.ordax-first-run')?.dataset.firstRunStep!=='account')throw Error('Missing account step');
 checks.englishAccountTranslates=document.querySelector('[data-first-run-action="account-local"]')?.textContent.trim()==='Continue without an account';
 await click('account-local');
 if(document.querySelector('.ordax-first-run')?.dataset.firstRunStep!=='security')throw Error('Missing security step');
 await click('next');
 if(document.querySelector('.ordax-first-run')?.dataset.firstRunStep!=='spaces')throw Error('Missing spaces step');
 checks.englishSpacesTranslates=document.querySelector('.ordax-first-run-spaces-count')?.textContent.trim()==='3 selected'
  && document.querySelector('[data-first-run-action="next"]')?.textContent.trim()==='Create 3 Spaces';
 await click('next');
 if(document.querySelector('.ordax-first-run')?.dataset.firstRunStep!=='aura')throw Error('Missing aura step');
 checks.englishAuraTranslates=document.querySelector('.ordax-first-run-body')?.textContent.includes('What Aura can do');
 await click('next');
 if(document.querySelector('.ordax-first-run')?.dataset.firstRunStep!=='ready')throw Error('Missing ready step');
 checks.englishReceiptTranslates=receiptValue('Language')==='English (United States)'
  && receiptValue('Time zone')===expectedTimeZone
  && receiptValue('Lock')==='Not configured'
  && receiptValue('Account')==='Local only'
  && receiptValue('Spaces')==='3 suggestions selected; not created yet'
  && receiptValue('Aura')==='Preview of preferences; permissions unchanged'
  && receiptValue('Run mode')==='USB drive';
 await click('finish');
 checks.englishFlowCompletes=englishFlow.state.completed && englishFlow.writes.length===1;

 // Spanish, German and French have complete first-run catalogs (320/320
 // keys) and complete shared Surface catalogs, so the welcome selector
 // offers them like Portuguese and English. Each locale must translate
 // the whole flow and persist as the chosen locale, not just render.
 for(const [locale,prefix,hello,start,rail,accountLocal,spacesCount,createSpaces,aura,receipt] of [
  ['es-ES','spanish','Hola.','Empezar','Idioma,Red,Cuenta,Protección,Espacios,Aura,Listo','Continuar sin cuenta','3 elegidos','Crear 3 Espacios','Lo que Aura puede hacer',['Idioma','Español','Zona horaria','Bloqueo','No configurado','Cuenta','Solo local','Espacios','3 sugerencias seleccionadas; aún no creadas','Modo de ejecución','Memoria USB']],
  ['de-DE','german','Hallo.','Loslegen','Sprache,Netzwerk,Konto,Schutz,Bereiche,Aura,Fertig','Ohne Konto fortfahren','3 ausgewählt','3 Bereiche erstellen','Was Aura tun kann',['Sprache','Deutsch','Zeitzone','Sperre','Nicht eingerichtet','Konto','Nur lokal','Bereiche','3 Vorschläge ausgewählt; noch nicht erstellt','Ausführungsmodus','USB-Stick']],
  ['fr-FR','french','Bonjour.','Commencer','Langue,Réseau,Compte,Protection,Espaces,Aura,Prêt','Continuer sans compte','3 sélectionnés','Créer 3 Espaces',"Ce qu'Aura peut faire",['Langue','Français','Fuseau horaire','Verrouillage','Non configuré','Compte','Local uniquement','Espaces','3 suggestions sélectionnées ; pas encore créées',"Mode d'exécution",'Clé USB']],
 ]) {
  const flow=await fixture();
  const wizard=mountFirstRunExperience(root,flow.ports);
  const select=document.querySelector('[data-first-run-locale]');
  if(!select)throw Error('Missing welcome language selector');
  checks[prefix+'LocaleOffered']=[...select.options].map((option)=>option.value).join(',')==='pt-BR,en-US,es-ES,de-DE,fr-FR';
  select.value=locale;
  select.dispatchEvent(new Event('change',{bubbles:true}));
  await delay();
  checks[prefix+'WelcomeTranslates']=document.querySelector('.ordax-first-run-body')?.textContent.includes(hello)
   && get('next')?.textContent.trim()===start
   && railLabels().join(',')===rail
   && document.documentElement.lang===locale
   && document.querySelector('.ordax-first-run')?.dataset.firstRunStep==='welcome';
  await click('next');
  await click('next');
  checks[prefix+'AccountTranslates']=get('account-local')?.textContent.trim()===accountLocal;
  await click('account-local');
  await click('next');
  checks[prefix+'SpacesTranslates']=document.querySelector('.ordax-first-run-spaces-count')?.textContent.trim()===spacesCount
   && get('next')?.textContent.trim()===createSpaces;
  await click('next');
  checks[prefix+'AuraTranslates']=document.querySelector('.ordax-first-run-body')?.textContent.includes(aura);
  await click('next');
  checks[prefix+'ReceiptTranslates']=receiptValue(receipt[0])===receipt[1]
   && receiptValue(receipt[2])===expectedTimeZone
   && receiptValue(receipt[3])===receipt[4]
   && receiptValue(receipt[5])===receipt[6]
   && receiptValue(receipt[7])===receipt[8]
   && receiptValue(receipt[9])===receipt[10];
  await click('finish');
  checks[prefix+'FlowCompletesInLocale']=flow.state.completed && flow.state.locale===locale
   && flow.prefs['regional.locale']===locale && flow.writes.length===1;
  wizard.destroy();
 }

 // Resume must honor a saved es/de/fr locale the same way it honors
 // pt/en: a German preference with a later cursor mounts translated.
 const germanResume=await fixture();
 germanResume.ports.preferences.set('regional.locale','de-DE');
 const germanResumeWizard=mountFirstRunExperience(root,{...germanResume.ports,
  resumeCursor:{schema:'ordax.first-run-cursor/1',load:()=>({schema:'ordax.first-run-cursor/1',step:'security'}),async save(step){return {schema:'ordax.first-run-cursor/1',step};}}});
 checks.germanResumeKeepsLocale=document.documentElement.lang==='de-DE'
  && get('account-local')?.textContent.trim()==='Ohne Konto fortfahren';
 germanResumeWizard.destroy();

 // The smoke walks through the network step but never asserts it:
 // without a network-management port the step only shows the
 // unavailable panel, and the flow must still continue offline.
 const networkUnavailable=await fixture();
 const networkUnavailableFirst=mountFirstRunExperience(root,networkUnavailable.ports);
 await click('next');
 if(document.querySelector('.ordax-first-run')?.dataset.firstRunStep!=='network')throw Error('Missing network step');
 checks.networkUnavailablePanelShown=document.querySelector('.ordax-first-run-network-unavailable')?.textContent.includes('Wi-Fi indisponível')
  && document.querySelector('.ordax-first-run-network-unavailable')?.textContent.includes('Você pode continuar; nenhuma conexão será alterada.')
  && !document.querySelector('[data-first-run-action="network-scan"]');
 await click('next');
 checks.networkUnavailableContinuesOffline=document.querySelector('.ordax-first-run')?.dataset.firstRunStep==='account';
 networkUnavailableFirst.destroy();

 // The smoke walked the security step but never configured a credential:
 // without a local-session port the step only shows the unavailable panel.
 // With a port, setting a PIN must configure it through the port and the
 // final review must show the lock as configured, without ever persisting
 // the secret itself in the first-run state.
 const pinFixture=await fixture({localSession:true});
 mountFirstRunExperience(root,pinFixture.ports);
 await reachAccount();
 await click('account-local');
 if(document.querySelector('.ordax-first-run')?.dataset.firstRunStep!=='security')throw Error('Missing security step');
 const pinMethod=document.querySelector('[data-security-method="pin"]');
 const secretField=()=>document.querySelector('[data-first-run-local-session-secret]');
 const confirmField=()=>document.querySelector('[data-first-run-local-session-confirm]');
 checks.pinSetupOffered=pinMethod!==null && !pinMethod.disabled
  && pinMethod.getAttribute('aria-pressed')==='true'
  && secretField()!==null && confirmField()!==null
  && document.querySelector('[data-security-method="phone"]')?.disabled===true
  && !document.querySelector('.ordax-first-run-body')?.textContent.includes('não está disponível nesta sessão');
 const typeSecret=(field,value)=>{field.value=value;field.dispatchEvent(new Event('input',{bubbles:true}));};
 typeSecret(secretField(),'123456');
 typeSecret(confirmField(),'654321');
 await click('next');
 checks.pinMismatchStaysOnSecurity=document.querySelector('.ordax-first-run')?.dataset.firstRunStep==='security'
  && document.querySelector('#ordax-first-run-local-feedback')?.textContent.includes('Use exatamente 6 dígitos e repita o mesmo PIN.')
  && pinFixture.localSessionConfigureCalls===0;
 // A short or non-numeric PIN takes the invalidPin branch: same message as
 // a mismatch, but the focus goes to the secret field instead of confirm.
 typeSecret(secretField(),'123');
 typeSecret(confirmField(),'123');
 await click('next');
 checks.pinShortStaysOnSecurity=document.querySelector('.ordax-first-run')?.dataset.firstRunStep==='security'
  && document.querySelector('#ordax-first-run-local-feedback')?.textContent.includes('Use exatamente 6 dígitos e repita o mesmo PIN.')
  && document.activeElement===secretField() && pinFixture.localSessionConfigureCalls===0;
 typeSecret(secretField(),'abcdef');
 typeSecret(confirmField(),'abcdef');
 await click('next');
 checks.pinNonNumericStaysOnSecurity=document.querySelector('.ordax-first-run')?.dataset.firstRunStep==='security'
  && document.querySelector('#ordax-first-run-local-feedback')?.textContent.includes('Use exatamente 6 dígitos e repita o mesmo PIN.')
  && document.activeElement===secretField() && pinFixture.localSessionConfigureCalls===0;
 typeSecret(secretField(),'123456');
 typeSecret(confirmField(),'123456');
 await click('next');
 checks.pinSetupAdvancesToSpaces=document.querySelector('.ordax-first-run')?.dataset.firstRunStep==='spaces'
  && pinFixture.localSessionConfigureCalls===1 && pinFixture.localSessionConfigured===true;
 await click('next');await click('next');
 if(document.querySelector('.ordax-first-run')?.dataset.firstRunStep!=='ready')throw Error('Security must lead to final review through spaces and aura');
 const lockTerm=[...document.querySelectorAll('.ordax-first-run-summary dt')].find((term)=>term.textContent.trim()==='Bloqueio');
 checks.pinReceiptShowsConfiguredLock=lockTerm?.nextElementSibling?.textContent.trim()==='PIN/senha local';
 await click('finish');
 checks.pinCompletesWithoutPersistingSecret=pinFixture.state.completed && pinFixture.writes.length===1
  && !JSON.stringify(pinFixture.writes).includes('123456');

 // With a credential already configured, the security step shows the
 // configured panel instead of the form: the methods are disabled, no
 // secret fields exist, and continuing advances without calling
 // configureCredential at all.
 const configuredFixture=await fixture({localSession:true,localSessionStartsConfigured:true});
 mountFirstRunExperience(root,configuredFixture.ports);
 await reachAccount();
 await click('account-local');
 if(document.querySelector('.ordax-first-run')?.dataset.firstRunStep!=='security')throw Error('Missing configured security step');
 checks.configuredCredentialShowsPanel=document.querySelector('.ordax-first-run-body')?.textContent.includes('Bloqueio local configurado')
  && document.querySelector('.ordax-first-run-body')?.textContent.includes('Na próxima inicialização, use seu PIN ou senha local para desbloquear o OrdaX.');
 checks.configuredCredentialDisablesMethods=['pin','password','phone'].every((method)=>document.querySelector('[data-security-method="'+method+'"]')?.disabled===true)
  && document.querySelector('[data-first-run-local-session-secret]')===null
  && document.querySelector('[data-first-run-local-session-confirm]')===null;
 await click('next');
 checks.configuredCredentialAdvancesWithoutConfigure=document.querySelector('.ordax-first-run')?.dataset.firstRunStep==='spaces'
  && configuredFixture.localSessionConfigureCalls===0;
 await click('next');await click('next');
 if(document.querySelector('.ordax-first-run')?.dataset.firstRunStep!=='ready')throw Error('Configured security must lead to final review through spaces and aura');
 checks.configuredCredentialReceiptShowsLock=receiptValue('Bloqueio')==='PIN/senha local';
 await click('finish');
 checks.configuredCredentialCompletes=configuredFixture.state.completed && configuredFixture.writes.length===1;

 // configureCredential rejecting is the other unproved branch of
 // continueSecurity: the wizard must show the error, stay on the
 // security step and save nothing — and it must recover when the
 // fields are left empty afterwards.
 const failingFixture=await fixture({localSession:true});
 failingFixture.failConfigure(true);
 const failingWizard=mountFirstRunExperience(root,failingFixture.ports);
 await reachAccount();
 await click('account-local');
 if(document.querySelector('.ordax-first-run')?.dataset.firstRunStep!=='security')throw Error('Missing failing security step');
 typeSecret(secretField(),'123456');
 typeSecret(confirmField(),'123456');
 await click('next');await delay();
 checks.failedConfigureShowsError=document.querySelector('.ordax-first-run')?.dataset.firstRunStep==='security'
  && document.querySelector('#ordax-first-run-local-feedback')?.textContent.includes('Não foi possível criar a credencial local. Nenhuma senha foi salva no First Run.');
 checks.failedConfigureStaysOnSecurity=failingFixture.localSessionConfigureCalls===1
  && failingFixture.localSessionConfigured===false && failingFixture.writes.length===0;
 await click('next');
 checks.failedConfigureThenEmptyAdvances=document.querySelector('.ordax-first-run')?.dataset.firstRunStep==='spaces';
 failingWizard.destroy();

 // The PIN proof covered one security method; the password method is a
 // separate branch (length validation, no digit rule) and was never
 // exercised. Same fixture port, same receipt line.
 const passwordFixture=await fixture({localSession:true});
 mountFirstRunExperience(root,passwordFixture.ports);
 await reachAccount();
 await click('account-local');
 if(document.querySelector('.ordax-first-run')?.dataset.firstRunStep!=='security')throw Error('Missing security step');
 document.querySelector('[data-security-method="password"]').click();
 await delay();
 checks.passwordMethodSwitchesForm=document.querySelector('[data-security-method="password"]')?.getAttribute('aria-pressed')==='true'
  && document.querySelector('[data-security-method="pin"]')?.getAttribute('aria-pressed')==='false'
  && secretField()?.placeholder==='Mínimo de 6 caracteres'
  && confirmField()?.placeholder==='Repita a senha';
 typeSecret(secretField(),'abc');
 typeSecret(confirmField(),'abc');
 await click('next');
 checks.passwordTooShortStaysOnSecurity=document.querySelector('.ordax-first-run')?.dataset.firstRunStep==='security'
  && document.querySelector('#ordax-first-run-local-feedback')?.textContent.includes('Use pelo menos 6 caracteres e repita exatamente a mesma senha.')
  && passwordFixture.localSessionConfigureCalls===0;
 // Contract rule: a secret may not contain only whitespace. Six spaces
 // satisfy the length check, so the wizard must apply the contract
 // validator itself instead of calling configureCredential.
 typeSecret(secretField(),'      ');
 typeSecret(confirmField(),'      ');
 await click('next');
 checks.passwordWhitespaceOnlyStaysOnSecurity=document.querySelector('.ordax-first-run')?.dataset.firstRunStep==='security'
  && document.querySelector('#ordax-first-run-local-feedback')?.textContent.includes('Use pelo menos 6 caracteres e repita exatamente a mesma senha.')
  && document.activeElement===secretField()
  && secretField()?.getAttribute('aria-invalid')==='true'
  && passwordFixture.localSessionConfigureCalls===0
  && passwordFixture.localSessionConfigured===false;
 typeSecret(secretField(),'senha-forte-1');
 typeSecret(confirmField(),'senha-forte-1');
 await click('next');
 checks.passwordSetupAdvancesToSpaces=document.querySelector('.ordax-first-run')?.dataset.firstRunStep==='spaces'
  && passwordFixture.localSessionConfigureCalls===1 && passwordFixture.localSessionConfigured===true;
 await click('next');await click('next');
 if(document.querySelector('.ordax-first-run')?.dataset.firstRunStep!=='ready')throw Error('Security must lead to final review through spaces and aura');
 const passwordLockTerm=[...document.querySelectorAll('.ordax-first-run-summary dt')].find((term)=>term.textContent.trim()==='Bloqueio');
 checks.passwordReceiptShowsConfiguredLock=passwordLockTerm?.nextElementSibling?.textContent.trim()==='PIN/senha local';
 await click('finish');
 checks.passwordCompletesWithoutPersistingSecret=passwordFixture.state.completed && passwordFixture.writes.length===1
  && !JSON.stringify(passwordFixture.writes).includes('senha-forte-1');

 // PIN (#2715) and Spaces (#2714) were only proved in native/USB mode.
 // Desktop has its own security copy ("Opcional: configure a proteção
 // agora ou depois em Ajustes.") and skips the network step, so the
 // same two flows must be walked in productMode 'desktop'.
 const desktopPin=await fixture({localSession:true});
 mountFirstRunExperience(root,{...desktopPin.ports,productMode:'desktop'});
 await click('next');
 if(document.querySelector('.ordax-first-run')?.dataset.firstRunStep!=='account')throw Error('Missing desktop account step');
 await click('account-local');
 if(document.querySelector('.ordax-first-run')?.dataset.firstRunStep!=='security')throw Error('Missing desktop security step');
 checks.desktopPinShowsDesktopHelp=document.querySelector('.ordax-first-run-body')?.textContent.includes('Opcional: configure a proteção agora ou depois em Ajustes.')
  && document.querySelector('.ordax-first-run-body')?.textContent.includes('OrdaX Desktop');
 typeSecret(secretField(),'123456');
 typeSecret(confirmField(),'123456');
 await click('next');
 checks.desktopPinSetupAdvancesToSpaces=document.querySelector('.ordax-first-run')?.dataset.firstRunStep==='spaces'
  && desktopPin.localSessionConfigureCalls===1 && desktopPin.localSessionConfigured===true;
 await click('next');await click('next');
 if(document.querySelector('.ordax-first-run')?.dataset.firstRunStep!=='ready')throw Error('Desktop security must lead to final review through spaces and aura');
 checks.desktopPinReceiptShowsConfiguredLock=receiptValue('Bloqueio')==='PIN/senha local';
 await click('finish');
 checks.desktopPinCompletesWithoutPersistingSecret=desktopPin.state.completed && desktopPin.writes.length===1
  && !JSON.stringify(desktopPin.writes).includes('123456');

 // Desktop password method, whitespace-only: same contract rule, and
 // clearing both fields afterwards still advances without a credential
 // (the empty-fields design is unchanged).
 const desktopPassword=await fixture({localSession:true});
 const desktopPasswordWizard=mountFirstRunExperience(root,{...desktopPassword.ports,productMode:'desktop'});
 await click('next');
 await click('account-local');
 if(document.querySelector('.ordax-first-run')?.dataset.firstRunStep!=='security')throw Error('Missing desktop password security step');
 document.querySelector('[data-security-method="password"]').click();
 await delay();
 typeSecret(secretField(),'      ');
 typeSecret(confirmField(),'      ');
 await click('next');
 checks.desktopPasswordWhitespaceOnlyStaysOnSecurity=document.querySelector('.ordax-first-run')?.dataset.firstRunStep==='security'
  && document.querySelector('#ordax-first-run-local-feedback')?.textContent.includes('Use pelo menos 6 caracteres e repita exatamente a mesma senha.')
  && document.activeElement===secretField()
  && desktopPassword.localSessionConfigureCalls===0
  && desktopPassword.localSessionConfigured===false;
 typeSecret(secretField(),'');
 typeSecret(confirmField(),'');
 await click('next');
 checks.desktopPasswordWhitespaceThenEmptyAdvancesWithoutConfigure=document.querySelector('.ordax-first-run')?.dataset.firstRunStep==='spaces'
  && desktopPassword.localSessionConfigureCalls===0
  && desktopPassword.localSessionConfigured===false;
 desktopPasswordWizard.destroy();

 const desktopSpaces=await fixture();
 mountFirstRunExperience(root,{...desktopSpaces.ports,productMode:'desktop'});
 await click('next');
 await click('account-local');
 await click('next');
 if(document.querySelector('.ordax-first-run')?.dataset.firstRunStep!=='spaces')throw Error('Missing desktop spaces step');
 const desktopSpaceCount=()=>document.querySelector('.ordax-first-run-spaces-count')?.textContent.trim()??'';
 const desktopStudyCard=()=>document.querySelector('[data-space-id="study"]');
 if(!desktopStudyCard())throw Error('Missing desktop study space card');
 desktopStudyCard().click();await delay();
 checks.desktopSpacesTogglesCount=desktopSpaceCount()==='4 escolhidos'
  && desktopStudyCard()?.getAttribute('aria-pressed')==='true';
 await click('next');await click('next');
 if(document.querySelector('.ordax-first-run')?.dataset.firstRunStep!=='ready')throw Error('Desktop spaces must lead to final review through aura');
 checks.desktopSpacesReachesReceipt=receiptValue('Espaços')==='4 sugestões escolhidas; ainda não criadas'
  && [...document.querySelectorAll('.ordax-first-run-ready-space')].map((tile)=>tile.textContent.trim()).join(',')==='Trabalho,Pessoal,Criação,Estudo';
 await click('finish');
 checks.desktopSpacesCompletesWithFour=desktopSpaces.state.completed && desktopSpaces.writes.length===1;

 const offline=await fixture();
 const first=mountFirstRunExperience(root,offline.ports);
 checks.offlineWizardShown=first.shown===true && !!document.querySelector('.ordax-first-run');
 checks.sevenStepNativeJourney=document.querySelectorAll('.ordax-first-run-steps li').length===7;
 checks.modalAccessibility=document.querySelector('.ordax-first-run')?.getAttribute('aria-modal')==='true';
 await reachAccount();await finishLocal();
 checks.offlineReceipt=offline.state.completed && offline.state.accountMode==='local-only';
 checks.osTermsReceipt=offline.state.systemTerms?.accepted===true && offline.state.systemTerms?.status==='draft';
 checks.onlyClosesAfterSave=offline.writes.length===1 && !document.querySelector('.ordax-first-run');
 checks.regionalPreference=offline.prefs['regional.locale']==='pt-BR';
 checks.setupDoesNotChangeMemory=!Object.prototype.hasOwnProperty.call(offline.prefs,'memory.auto-capture');
 checks.restoredRoot=root.inert===false && root.getAttribute('aria-hidden')===null;
 checks.noOobeReplay=mountFirstRunExperience(root,{...offline.ports,
  stateStore:await offline.freshStateStore()}).shown===false;
 checks.adapterTransportRoundTrip=offline.reads===2 && offline.posts===1;

 // The smoke never completed a sign-in: the credentials port always
 // rejected. With a working port, signing in must publish the session,
 // show the connected account, and complete with accountMode identity.
 // Direct Native registration stays denied by policy (the register
 // button is present but disabled without a policy), so the toggle
 // only proves the forms switch.
 const signInFixture=await fixture({signedOut:true,workingCredentials:true,registerAction:true});
 mountFirstRunExperience(root,signInFixture.ports);
 await reachAccount();await delay();
 const identityEmailField=()=>document.querySelector('[data-first-run-identity-email]');
 const identityPasswordField=()=>document.querySelector('[data-first-run-identity-password]');
 const typeIdentity=(field,value)=>{field.value=value;field.dispatchEvent(new Event('input',{bubbles:true}));};
 const identityFeedback=()=>document.querySelector('#ordax-first-run-identity-feedback')?.textContent??'';
 checks.signInFormShown=identityEmailField()!==null && identityPasswordField()!==null
  && !!get('account-sign-in') && !!get('account-mode');
 get('account-password').click();await delay();
 checks.signInPasswordRevealTogglesType=identityPasswordField()?.type==='text'
  && document.querySelector('[data-first-run-action="account-password"]')?.getAttribute('aria-pressed')==='true';
 get('account-password').click();await delay();
 checks.signInPasswordRevealTogglesBack=identityPasswordField()?.type==='password'
  && document.querySelector('[data-first-run-action="account-password"]')?.getAttribute('aria-pressed')==='false';
 get('account-mode').click();await delay();
 checks.accountModeTogglesToRegister=document.querySelector('.ordax-first-run-panel-title')?.textContent==='Criar conta'
  && !!get('account-register') && get('account-register').disabled;
 get('account-mode').click();await delay();
 checks.accountModeTogglesBackToSignIn=document.querySelector('.ordax-first-run-panel-title')?.textContent==='Como deseja começar?'
  && !!get('account-sign-in');
 await click('account-sign-in');
 await delay();
 checks.signInEmptyFieldsDoNothing=document.querySelector('.ordax-first-run')?.dataset.firstRunStep==='account'
  && signInFixture.identitySignInCalls===0 && identityFeedback()==='';
 typeIdentity(identityEmailField(),'prova@ordax.com.br');
 typeIdentity(identityPasswordField(),'senha-errada');
 await click('account-sign-in');
 await delay();
 checks.signInWrongPasswordStaysOnAccount=document.querySelector('.ordax-first-run')?.dataset.firstRunStep==='account'
  && identityFeedback().includes('não pôde ser concluída')
  && signInFixture.identitySignInCalls===1;
 typeIdentity(identityPasswordField(),'senha-certa-1');
 await click('account-sign-in');
 await delay();
 checks.signInPublishesSession=document.querySelector('.ordax-first-run-account-identity')?.textContent.includes('Proof User')
  && signInFixture.identitySignInCalls===2;
 // AT4: the sign-in publishes the session in flight without republishing
 // identity actions; the footer must still offer sign-out paths instead
 // of rendering the stale signed-out actions snapshot.
 checks.signInFooterLocalEnabledAndSwitchShown=!!get('account-local') && !get('account-local').disabled
  && get('account-local').textContent==='Sair e continuar sem conta'
  && !!get('account-switch') && !get('account-switch').disabled;
 await click('account-identity');
 if(document.querySelector('.ordax-first-run')?.dataset.firstRunStep!=='security')throw Error('Signed-in account must lead to security');
 await click('back');
 checks.signInFooterSurvivesSecurityRoundTrip=document.querySelector('.ordax-first-run')?.dataset.firstRunStep==='account'
  && !!get('account-local') && !get('account-local').disabled
  && !!get('account-switch') && !get('account-switch').disabled;
 await click('account-identity');
 if(document.querySelector('.ordax-first-run')?.dataset.firstRunStep!=='security')throw Error('Signed-in account must lead to security');
 await click('next');await click('next');await click('next');
 if(document.querySelector('.ordax-first-run')?.dataset.firstRunStep!=='ready')throw Error('Signed-in account must lead to final review');
 checks.signInReceiptShowsAccount=receiptValue('Conta')==='Proof User';
 await click('finish');
 checks.signInCompletesAsIdentity=signInFixture.state.completed && signInFixture.state.accountMode==='identity' && signInFixture.writes.length===1;

 // A sign-in can resolve authenticated while the session re-read still
 // reports signed-out: the wizard must say the session could not be
 // confirmed, stay on the account step and keep local use available.
 const unconfirmedFixture=await fixture({signedOut:true,workingCredentials:true,unconfirmedSignIn:true});
 const unconfirmedFirst=mountFirstRunExperience(root,unconfirmedFixture.ports);
 await reachAccount();await delay();
 typeIdentity(identityEmailField(),'prova@ordax.com.br');
 typeIdentity(identityPasswordField(),'senha-certa-1');
 await click('account-sign-in');
 await delay();
 checks.signInAuthenticatedWithoutSessionStaysOnAccount=document.querySelector('.ordax-first-run')?.dataset.firstRunStep==='account'
  && identityFeedback().includes('Não foi possível confirmar a sessão')
  && unconfirmedFixture.identitySignInCalls===1
  && !!get('account-local') && !get('account-local').disabled;
 checks.signInAuthenticatedWithoutSessionToneIsAttention=document.querySelector('#ordax-first-run-identity-feedback')?.dataset.surfaceFeedbackTone==='attention';
 unconfirmedFirst.destroy();

 // Registration success was never proven on the main smoke: the fixture
 // register() stays denied by policy. With a credentials override (the
 // lane4-218 recipe, no fixture change) and a policy in force, the full
 // native submit must work in both locales: confirmation-required stays
 // on account with the information message, a published session
 // completes as identity, Enter during IME composition must not submit,
 // and unconfirmed/empty results stay on account with attention.
 const registerSuccessPolicy=()=>({schema:'prototype-ordax.registration-legal-policy/1',policyId:'11111111-1111-4111-8111-111111111111',registrationEnabled:true,publicRegistrationEnabled:true,terms:{version:'2026-01-01',effectiveDate:'2026-01-01',sha256:'a'.repeat(64),url:'https://ordax.example/termos'},privacy:{version:'2026-01-01',effectiveDate:'2026-01-01',sha256:'b'.repeat(64),url:'https://ordax.example/privacidade'}});
 const mountRegisterSuccess=async(mode,locale)=>{
  const registerFixture=await fixture({signedOut:true,workingCredentials:true,registerAction:true});
  const registerCalls=[];
  const registerCredentials={schema:'ordax.identity-credentials/1',
   async signIn(){throw Error('Register success proof does not sign in');},
   async register(input){registerCalls.push({...input});
    if(mode==='confirm')return {confirmationRequired:true};
    if(mode==='publish'){registerFixture.session({state:'signed-in',subjectId:'owner-A',displayName:'Proof User',email:input.email});return {authenticated:true};}
    if(mode==='unconfirmed')return {authenticated:true};
    return {};},
   async registrationPolicy(){return registerSuccessPolicy();}};
  const registerWizard=mountFirstRunExperience(root,{...registerFixture.ports,identityCredentials:registerCredentials});
  await delay();
  if(locale==='en-US'){const select=document.querySelector('[data-first-run-locale]');select.value='en-US';select.dispatchEvent(new Event('change',{bubbles:true}));await delay();}
  await reachAccount();await delay();await delay();
  await click('account-mode');await delay();await delay();
  const legal=document.querySelector('[data-first-run-registration-legal-acceptance]');
  if(!legal)throw Error('Missing registration legal acceptance');
  legal.click();await delay();
  typeIdentity(identityEmailField(),'prova@ordax.com.br');
  typeIdentity(identityPasswordField(),'senha-certa-1');
  return {registerFixture,registerWizard,registerCalls};
 };
 const englishConfirm=await mountRegisterSuccess('confirm','en-US');
 await click('account-register');await delay();await delay();
 checks.englishNativeRegisterConfirmationRequiredStaysOnAccount=document.querySelector('.ordax-first-run')?.dataset.firstRunStep==='account'
  && identityFeedback()==='Sign-up received. Confirm your email to sign in.'
  && document.querySelector('#ordax-first-run-identity-feedback')?.dataset.surfaceFeedbackTone==='information'
  && englishConfirm.registerCalls.length===1 && englishConfirm.registerCalls[0].legalAccepted===true
  && !!get('account-local') && !get('account-local').disabled
  && englishConfirm.registerFixture.writes.length===0;
 englishConfirm.registerWizard.destroy();

 const nativePublish=await mountRegisterSuccess('publish','pt-BR');
 await click('account-register');await delay();await delay();
 if(!document.querySelector('.ordax-first-run-account-identity')?.textContent.includes('Proof User'))
  throw Error('Registered account must show the identity panel');
 await click('account-identity');await delay();
 if(document.querySelector('.ordax-first-run')?.dataset.firstRunStep!=='security')throw Error('Registered account must lead to security');
 await click('next');await click('next');await click('next');await delay();
 if(document.querySelector('.ordax-first-run')?.dataset.firstRunStep!=='ready')throw Error('Registered account must lead to final review');
 await click('finish');await delay();
 checks.nativeRegisterFullSubmitCompletesAsIdentity=nativePublish.registerCalls.length===1
  && nativePublish.registerFixture.state.completed && nativePublish.registerFixture.state.accountMode==='identity'
  && nativePublish.registerFixture.writes.length===1;

 const imeRegister=await mountRegisterSuccess('confirm','pt-BR');
 identityPasswordField().dispatchEvent(new KeyboardEvent('keydown',{key:'Enter',bubbles:true,cancelable:true,isComposing:true}));
 await delay();await delay();
 const imeComposingCalls=imeRegister.registerCalls.length;
 identityPasswordField().dispatchEvent(new KeyboardEvent('keydown',{key:'Enter',bubbles:true,cancelable:true,keyCode:229}));
 await delay();await delay();
 const ime229Calls=imeRegister.registerCalls.length;
 identityPasswordField().dispatchEvent(new KeyboardEvent('keydown',{key:'Enter',bubbles:true,cancelable:true}));
 await delay();await delay();
 checks.enterNativeRegisterDuringImeCompositionDoesNotSubmit=imeComposingCalls===0 && ime229Calls===0
  && imeRegister.registerCalls.length===1
  && identityFeedback()==='Cadastro recebido. Confirme seu e-mail para entrar.';
 imeRegister.registerWizard.destroy();

 const unconfirmedRegister=await mountRegisterSuccess('unconfirmed','pt-BR');
 await click('account-register');await delay();await delay();
 checks.nativeRegisterUnconfirmedSessionShowsAttention=document.querySelector('.ordax-first-run')?.dataset.firstRunStep==='account'
  && identityFeedback()==='Não foi possível confirmar a sessão da Conta OrdaX. Verifique internet e horário e tente novamente.'
  && document.querySelector('#ordax-first-run-identity-feedback')?.dataset.surfaceFeedbackTone==='attention'
  && unconfirmedRegister.registerCalls.length===1
  && !!get('account-local') && !get('account-local').disabled;
 unconfirmedRegister.registerWizard.destroy();

 const emptyRegister=await mountRegisterSuccess('empty','en-US');
 await click('account-register');await delay();await delay();
 checks.englishNativeRegisterEmptyResultShowsAttention=document.querySelector('.ordax-first-run')?.dataset.firstRunStep==='account'
  && identityFeedback()==='Authentication was not confirmed. Local use remains available.'
  && document.querySelector('#ordax-first-run-identity-feedback')?.dataset.surfaceFeedbackTone==='attention'
  && emptyRegister.registerCalls.length===1
  && identityEmailField().value==='prova@ordax.com.br' && identityPasswordField().value==='';
 emptyRegister.registerWizard.destroy();

 // The sign-in was only proven in the native/USB mode. On Desktop the
 // same form renders inside a "sign-in" section and the account step
 // has its own "Usar sem conta" block; the flow must behave the same
 // without the network step.
 const desktopSignInFixture=await fixture({signedOut:true,workingCredentials:true,registerAction:true});
 mountFirstRunExperience(root,{...desktopSignInFixture.ports,productMode:'desktop'});
 await click('next');
 if(document.querySelector('.ordax-first-run')?.dataset.firstRunStep!=='account')throw Error('Desktop must reach the account step without network');
 const desktopLocalChoice=()=>document.querySelector('.ordax-first-run-local-choice');
 checks.desktopSignInHasLocalChoiceBlock=desktopLocalChoice()?.getAttribute('aria-label')==='Usar sem conta'
  && desktopLocalChoice()?.querySelector('strong')?.textContent==='Usar sem conta'
  && desktopLocalChoice()?.querySelector('p')?.textContent==='Comece agora. Conecte sua conta depois em Ajustes.'
  && !!desktopLocalChoice()?.querySelector('[data-first-run-action="account-local"]');
 checks.desktopSignInFormInSection=document.querySelector('.ordax-first-run-sign-in h2')?.textContent==='Entrar com a Conta OrdaX'
  && identityEmailField()!==null && identityPasswordField()!==null
  && !!get('account-sign-in');
 typeIdentity(identityEmailField(),'prova@ordax.com.br');
 typeIdentity(identityPasswordField(),'senha-errada');
 await click('account-sign-in');
 await delay();
 checks.desktopSignInWrongPasswordStaysOnAccount=document.querySelector('.ordax-first-run')?.dataset.firstRunStep==='account'
  && identityFeedback().includes('não pôde ser concluída')
  && desktopSignInFixture.identitySignInCalls===1;
 typeIdentity(identityPasswordField(),'senha-certa-1');
 await click('account-sign-in');
 await delay();
 checks.desktopSignInPublishesSession=document.querySelector('.ordax-first-run-account-identity')?.textContent.includes('Proof User')
  && desktopSignInFixture.identitySignInCalls===2;
 checks.desktopSignInFooterLocalEnabledAndSwitchShown=!!get('account-local') && !get('account-local').disabled
  && get('account-local').textContent==='Sair e continuar sem conta'
  && !!get('account-switch') && !get('account-switch').disabled;
 await click('account-identity');
 if(document.querySelector('.ordax-first-run')?.dataset.firstRunStep!=='security')throw Error('Desktop signed-in account must lead to security');
 await click('next');await click('next');await click('next');
 if(document.querySelector('.ordax-first-run')?.dataset.firstRunStep!=='ready')throw Error('Desktop signed-in account must lead to final review');
 checks.desktopSignInReceiptShowsAccount=receiptValue('Conta')==='Proof User'
  && receiptValue('Execução')==='OrdaX Desktop';
 await click('finish');
 checks.desktopSignInCompletesAsIdentity=desktopSignInFixture.state.completed && desktopSignInFixture.state.accountMode==='identity' && desktopSignInFixture.writes.length===1;

 const pendingAccountProbe=await fixture({holdIdentityProbe:true});
 const pendingAccountFirst=mountFirstRunExperience(root,pendingAccountProbe.ports);
 await click('next');await click('next');
 checks.localSetupAvailableDuringAccountProbe=!!get('account-local')&&!get('account-local').disabled;
 await click('account-local');
 checks.localSetupContinuesWithoutWaitingForAccount=pendingAccountFirst.shown
  && document.querySelector('.ordax-first-run')?.dataset.firstRunStep==='security';
 pendingAccountProbe.releaseIdentityProbe();
 pendingAccountFirst.destroy();

 const identity=await fixture({identity:true});
 mountFirstRunExperience(root,identity.ports);await reachAccount();
 await click('account-identity');await click('next');
 identity.session({state:'signed-out'});await delay();
 checks.revokedSessionReturnsToAccount=!!get('account-local') && !identity.state.completed && identity.writes.length===0;
 await finishLocal();
 checks.localModeStillWorks=identity.state.completed && identity.state.accountMode==='local-only';

 // The four secondary account controls were never clicked: switch away
 // from a signed-in account, refresh the availability probe, go back to
 // Network, and show/hide the sign-in password.
 const secondary=await fixture({identity:true});
 const secondaryWizard=mountFirstRunExperience(root,secondary.ports);await reachAccount();
 if(!get('account-switch'))throw Error('Missing account-switch control');
 await click('account-switch');await delay();
 checks.accountSwitchReturnsToLocalAccount=document.querySelector('.ordax-first-run')?.dataset.firstRunStep==='account'
  && !!get('account-local') && get('account-switch')===null && !secondary.state.completed && secondary.writes.length===0;
 if(!get('account-refresh'))throw Error('Missing account-refresh control');
 await click('account-refresh');await delay();
 checks.accountRefreshKeepsAccountStep=document.querySelector('.ordax-first-run')?.dataset.firstRunStep==='account'
  && !!get('account-refresh') && !!get('account-local');
 if(!get('account-network'))throw Error('Missing account-network control');
 await click('account-network');
 checks.accountNetworkReturnsToNetwork=document.querySelector('.ordax-first-run')?.dataset.firstRunStep==='network';
 await click('next');
 if(document.querySelector('.ordax-first-run')?.dataset.firstRunStep!=='account')throw Error('Network must lead back to account');
 secondaryWizard.destroy();

 const signinForm=await fixture({signedOut:true});
 const signinWizard=mountFirstRunExperience(root,signinForm.ports);await reachAccount();
 const passwordField=()=>document.querySelector('[data-first-run-identity-password]');
 if(!passwordField())throw Error('Missing identity password field');
 const passwordStartsHidden=passwordField().type==='password' && get('account-password')?.getAttribute('aria-pressed')==='false';
 await click('account-password');
 const passwordShown=passwordField().type==='text' && get('account-password')?.getAttribute('aria-pressed')==='true';
 await click('account-password');
 checks.accountPasswordTogglesVisibility=passwordStartsHidden && passwordShown
  && passwordField().type==='password' && get('account-password')?.getAttribute('aria-pressed')==='false';
 signinWizard.destroy();

 // A sign-out that resolves without clearing the session must surface the
 // failure and keep the wizard on the account step, never advance as local.
 const stuckSignOut=await fixture({identity:true,signOutKeepsSession:true});
 const stuckSignOutFirst=mountFirstRunExperience(root,stuckSignOut.ports);await reachAccount();
 const stuckSignOutFeedback=()=>document.querySelector('#ordax-first-run-identity-feedback')?.textContent??'';
 await click('account-switch');
 await delay();
 checks.signOutFailureStaysOnAccount=document.querySelector('.ordax-first-run')?.dataset.firstRunStep==='account'
  && stuckSignOutFeedback()==='Não foi possível sair da conta. Tente novamente.'
  && !!get('account-switch') && !stuckSignOut.state.completed && stuckSignOut.writes.length===0;
 await click('account-local');
 await delay();
 checks.localSignOutFailureStaysOnAccount=document.querySelector('.ordax-first-run')?.dataset.firstRunStep==='account'
  && stuckSignOutFeedback()==='Não foi possível sair da conta. Tente novamente.'
  && !stuckSignOut.state.completed && stuckSignOut.writes.length===0;
 stuckSignOutFirst.destroy();

 // A late online login must never silently turn a local-only choice
 // into a signed-in setup: the wizard returns to account instead.
 const lateLogin=await fixture();
 mountFirstRunExperience(root,lateLogin.ports);
 await reachAccount();
 await click('account-local');
 if(document.querySelector('.ordax-first-run')?.dataset.firstRunStep!=='security')throw Error('Missing security step after local-only choice');
 lateLogin.session({state:'signed-in',subjectId:'owner-B',displayName:'Late User'});
 await delay();
 checks.lateLoginReturnsToAccount=document.querySelector('.ordax-first-run')?.dataset.firstRunStep==='account'
  && !!get('account-local')
  && document.querySelector('#ordax-first-run-identity-feedback')?.textContent.trim()==='A sessão da Conta OrdaX mudou. Entre novamente ou continue sem conta.'
  && !lateLogin.state.completed && lateLogin.writes.length===0;
 await finishLocal();
 checks.lateLoginCompletesLocalOnly=lateLogin.state.completed && lateLogin.state.accountMode==='local-only' && lateLogin.writes.length===1;

 // Revocation is step-independent (stepIndexFor("account") is
 // unconditional), but it was only proved from security: the same
 // session change must return the wizard to account from spaces
 // and from ready, without completing or writing.
 const revokedIdentityFeedback=()=>document.querySelector('#ordax-first-run-identity-feedback')?.textContent??'';
 const revokedSpaces=await fixture({identity:true});
 mountFirstRunExperience(root,revokedSpaces.ports);await reachAccount();
 await click('account-identity');await click('next');
 if(document.querySelector('.ordax-first-run')?.dataset.firstRunStep!=='spaces')throw Error('Signed-in account must lead to spaces');
 revokedSpaces.session({state:'signed-out'});await delay();
 checks.revocationFromSpacesReturnsToAccount=!!get('account-local')
  && document.querySelector('.ordax-first-run')?.dataset.firstRunStep==='account'
  && revokedIdentityFeedback().includes('A sessão da Conta OrdaX mudou')
  && !revokedSpaces.state.completed && revokedSpaces.writes.length===0;
 await finishLocal();
 checks.revocationFromSpacesStillCompletesLocal=revokedSpaces.state.completed && revokedSpaces.state.accountMode==='local-only';

 const revokedReady=await fixture({identity:true});
 mountFirstRunExperience(root,revokedReady.ports);await reachAccount();
 await click('account-identity');await click('next');await click('next');await click('next');
 if(document.querySelector('.ordax-first-run')?.dataset.firstRunStep!=='ready')throw Error('Signed-in account must lead to final review');
 revokedReady.session({state:'signed-out'});await delay();
 checks.revocationFromReadyReturnsToAccount=!!get('account-local')
  && document.querySelector('.ordax-first-run')?.dataset.firstRunStep==='account'
  && revokedIdentityFeedback().includes('A sessão da Conta OrdaX mudou')
  && !revokedReady.state.completed && revokedReady.writes.length===0;
 await finishLocal();
 checks.revocationFromReadyStillCompletesLocal=revokedReady.state.completed && revokedReady.state.accountMode==='local-only';

 const current=await fixture({identity:true});
 mountFirstRunExperience(root,current.ports);await reachAccount();
 await click('account-identity');await click('next');await click('next');await click('next');await click('finish');
 checks.activeIdentityReceipt=current.state.completed && current.state.accountMode==='identity'
  && !Object.prototype.hasOwnProperty.call(current.state,'subjectId')
  && current.writes.length===1 && !document.querySelector('.ordax-first-run');

 const expired=await fixture({identity:true});
 mountFirstRunExperience(root,expired.ports);await reachAccount();
 await click('account-identity');await click('next');await click('next');await click('next');
 expired.onRefresh({state:'signed-in',subjectId:'owner-B',displayName:'Other Proof User'});
 await click('finish');
 checks.refreshChangedOwnerReturnsToAccount=!!get('account-local')
  && !expired.state.completed && expired.writes.length===0;
 await finishLocal();
 checks.refreshedIdentityAllowsLocalFallback=expired.state.completed
  && expired.state.accountMode==='local-only';

 const storage=await fixture({failSave:true});
 mountFirstRunExperience(root,storage.ports);await reachAccount();await finishLocal();
 checks.failedSaveKeepsWizard=!!document.querySelector('.ordax-first-run-error') && !!get('finish')
  && storage.writes.length===0 && !storage.state.completed;
 storage.failSave(false);await click('finish');
 checks.retryIsDurable=storage.state.completed && storage.writes.length===1 && !document.querySelector('.ordax-first-run');
 checks.failedWriteWasNotCached=storage.posts===2
  && (await storage.freshStateStore()).load().completed===true;

 // The network step was only walked through: with a port, nothing proved
 // the scan, the signal-ordered list, the password form, the reveal
 // toggle, or a connect with the right and the wrong password.
 const networkFixture=await fixture({network:true});
 const networkFirst=mountFirstRunExperience(root,{...networkFixture.ports});
 await click('next');
 if(document.querySelector('.ordax-first-run')?.dataset.firstRunStep!=='network')throw Error('Missing network step');
 await delay();
 const networkListOrder=()=>[...document.querySelectorAll('.ordax-first-run-network-list [data-first-run-action="network-select"]')].map((button)=>button.dataset.firstRunSsid).join(',');
 const networkCurrent=()=>document.querySelector('.ordax-first-run-network-current')?.textContent??'';
 const wifiPasswordField=()=>document.querySelector('[data-first-run-wifi-password]');
 const typeWifiPassword=(value)=>{const field=wifiPasswordField();field.value=value;field.dispatchEvent(new Event('input',{bubbles:true}));};
 const networkFeedback=()=>document.querySelector('#ordax-first-run-network-feedback')?.textContent??'';
 checks.networkStatusListsNetworksInSignalOrder=networkListOrder()==='Casa-5G,Vizinho-2G'
  && networkCurrent().includes('Sem rede conectada');
 await click('network-scan');
 await delay();
 checks.networkScanRefreshesList=networkFixture.networkScanCalls===1
  && networkFeedback()==='Redes Wi-Fi atualizadas.'
  && networkListOrder()==='Casa-5G,Vizinho-2G';
 document.querySelector('[data-first-run-ssid="Casa-5G"]').click();await delay();
 checks.networkSelectOpensPasswordForm=wifiPasswordField()!==null
  && document.querySelector('label[for="ordax-first-run-wifi-password"]')?.textContent==='Senha de Casa-5G'
  && document.querySelector('[data-first-run-action="network-password"]')?.getAttribute('aria-pressed')==='false';
 get('network-password').click();await delay();
 checks.networkPasswordRevealTogglesType=wifiPasswordField()?.type==='text'
  && document.querySelector('[data-first-run-action="network-password"]')?.getAttribute('aria-pressed')==='true';
 get('network-password').click();await delay();
 checks.networkPasswordRevealTogglesBack=wifiPasswordField()?.type==='password'
  && document.querySelector('[data-first-run-action="network-password"]')?.getAttribute('aria-pressed')==='false';
 await click('network-connect');
 await delay();
 checks.networkEmptyPasswordValidated=document.querySelector('.ordax-first-run')?.dataset.firstRunStep==='network'
  && networkFeedback()==='Digite a senha da rede Wi-Fi.'
  && wifiPasswordField()?.getAttribute('aria-invalid')==='true'
  && document.activeElement===wifiPasswordField()
  && networkFixture.networkConnectCalls===0;
 typeWifiPassword('curta');
 await click('network-connect');
 await delay();
 checks.networkShortPasswordValidated=document.querySelector('.ordax-first-run')?.dataset.firstRunStep==='network'
  && networkFeedback()==='A senha precisa ter de 8 a 63 bytes UTF-8 e não pode conter caracteres de controle.'
  && wifiPasswordField()?.getAttribute('aria-invalid')==='true'
  && document.activeElement===wifiPasswordField()
  && networkFixture.networkConnectCalls===0;
 typeWifiPassword('senha-errada');
 await click('network-connect');
 await delay();
 checks.networkConnectWrongPasswordStaysOnNetwork=document.querySelector('.ordax-first-run')?.dataset.firstRunStep==='network'
  && networkFeedback().includes('não concluiu a autenticação WPA')
  && networkFixture.networkCurrentSsid===null
  && networkFixture.networkConnectCalls===1;
 typeWifiPassword('senha-correta-8');
 await click('network-connect');
 await delay();
 checks.networkConnectCorrectPasswordConnects=document.querySelector('.ordax-first-run')?.dataset.firstRunStep==='network'
  && networkFeedback()==='Wi-Fi conectado.'
  && networkCurrent().includes('Conectado') && networkCurrent().includes('Casa-5G')
  && networkFixture.networkCurrentSsid==='Casa-5G'
  && networkFixture.networkConnectCalls===2
  && document.querySelector('[data-first-run-ssid="Casa-5G"]')?.disabled===true;
 await click('next');
 checks.networkConnectedFlowReachesAccount=document.querySelector('.ordax-first-run')?.dataset.firstRunStep==='account';
 await finishLocal();
 checks.wifiPasswordNeverPersists=networkFixture.state.completed && networkFixture.writes.length===1
  && !JSON.stringify(networkFixture.writes).includes('senha-correta-8');
 networkFirst.destroy();

 // Leaving a step clears its drafts, and switching networks clears the
 // typed password: go() wipes passwordDraft on leaving network and
 // identityPasswordDraft/passwordVisible on leaving account.
 const draftsNetwork=await fixture({network:true});
 const draftsNetworkFirst=mountFirstRunExperience(root,{...draftsNetwork.ports});
 await click('next');
 if(document.querySelector('.ordax-first-run')?.dataset.firstRunStep!=='network')throw Error('Missing network step for draft check');
 await delay();
 document.querySelector('[data-first-run-ssid="Casa-5G"]').click();await delay();
 typeWifiPassword('senha-teste');
 get('network-password').click();await delay();
 if(wifiPasswordField()?.type!=='text')throw Error('Reveal must turn the Wi-Fi password visible before the switch check');
 document.querySelector('[data-first-run-ssid="Vizinho-2G"]').click();await delay();
 checks.networkSwitchClearsPassword=wifiPasswordField()?.value===''
  && document.querySelector('label[for="ordax-first-run-wifi-password"]')?.textContent==='Senha de Vizinho-2G'
  && document.querySelector('[data-first-run-action="network-password"]')?.getAttribute('aria-pressed')==='false';
 document.querySelector('[data-first-run-ssid="Casa-5G"]').click();await delay();
 typeWifiPassword('senha-teste');
 await click('back');
 if(document.querySelector('.ordax-first-run')?.dataset.firstRunStep!=='welcome')throw Error('Back from network must return to welcome');
 await click('next');
 if(document.querySelector('.ordax-first-run')?.dataset.firstRunStep!=='network')throw Error('Forward from welcome must return to network');
 await delay();
 checks.networkDraftClearedOnLeave=wifiPasswordField()!==null
  && wifiPasswordField().value===''
  && document.querySelector('label[for="ordax-first-run-wifi-password"]')?.textContent==='Senha de Casa-5G';
 draftsNetworkFirst.destroy();

 const draftsAccount=await fixture({signedOut:true,workingCredentials:true});
 const draftsAccountFirst=mountFirstRunExperience(root,draftsAccount.ports);
 await reachAccount();await delay();
 typeIdentity(identityPasswordField(),'senha-teste-2');
 get('account-password').click();await delay();
 if(identityPasswordField()?.type!=='text')throw Error('Reveal must turn the account password visible before the draft check');
 await click('back');
 if(document.querySelector('.ordax-first-run')?.dataset.firstRunStep!=='network')throw Error('Back from account must return to network');
 await click('next');
 if(document.querySelector('.ordax-first-run')?.dataset.firstRunStep!=='account')throw Error('Forward from network must return to account');
 await delay();
 checks.accountDraftClearedOnLeave=identityPasswordField()?.value===''
  && document.querySelector('[data-first-run-action="account-password"]')?.getAttribute('aria-pressed')==='false';
 draftsAccountFirst.destroy();

 // While the account probe is held, the step shows "Verificando conta…"
 // and the footer is locked, while the local path stays available.
 // The probe only starts for an unavailable session (go() refreshes
 // availability on arrival at account only then), so the signed-out
 // form is reached by changing the session mid-probe: unavailable
 // opens the retry path, account-refresh starts the held probe, and
 // the return to signed-out renders the sign-in form with the probe
 // still pending.
 const probePending=await fixture({signedOut:true,holdIdentityProbe:true});
 const probePendingFirst=mountFirstRunExperience(root,probePending.ports);
 await click('next');await click('next');
 probePending.session({state:'unavailable'});await delay();
 if(!get('account-refresh'))throw Error('Missing account-refresh control');
 await click('account-refresh');await delay();
 probePending.session({state:'signed-out'});await delay();
 checks.accountProbeShowsVerifying=document.querySelector('.ordax-first-run')?.dataset.firstRunStep==='account'
  && document.querySelector('.ordax-first-run-status[role="status"]')?.textContent.trim()==='Verificando conta…'
  && get('back')?.disabled===true
  && get('account-sign-in')?.disabled===true
  && !!get('account-local') && !get('account-local').disabled;
 probePending.releaseIdentityProbe();
 await delay();
 probePendingFirst.destroy();

 // A network port that fails to read or scan must surface the failure and
 // keep the wizard usable: a status failure still lets the user continue
 // offline, and a scan failure keeps the wizard on the network step.
 const unreadableNetwork=await fixture({network:true,networkStatusFails:true});
 const unreadableNetworkFirst=mountFirstRunExperience(root,{...unreadableNetwork.ports});
 await click('next');
 await delay();
 checks.networkStatusFailureContinuesOffline=document.querySelector('.ordax-first-run')?.dataset.firstRunStep==='network'
  && networkFeedback()==='O Wi-Fi não pôde ser lido. Você pode continuar offline.';
 await click('next');
 checks.networkStatusFailureReachesAccount=document.querySelector('.ordax-first-run')?.dataset.firstRunStep==='account';
 unreadableNetworkFirst.destroy();
 const unscannableNetwork=await fixture({network:true,networkScanFails:true});
 const unscannableNetworkFirst=mountFirstRunExperience(root,{...unscannableNetwork.ports});
 await click('next');
 await delay();
 await click('network-scan');
 await delay();
 checks.networkScanFailureStaysOnNetwork=document.querySelector('.ordax-first-run')?.dataset.firstRunStep==='network'
  && networkFeedback()==='O adaptador Wi-Fi não conseguiu concluir a busca de redes.'
  && unscannableNetwork.networkScanCalls===1;
 unscannableNetworkFirst.destroy();

 // AV4: switching the security method while a configure is in flight must
 // not erase the pending feedback -- it belongs to the action, not to the
 // method selected while it resolves (first-run.mjs onClick security-method).
 const av4LocalFeedback=()=>document.querySelector('#ordax-first-run-local-feedback')?.textContent??'';
 const av4Held=await fixture({signedOut:true,workingCredentials:true,localSession:true});
 let av4Release=null;
 const av4Port={...av4Held.ports.localSession,
  async configureCredential(secret){
   await new Promise((resolve)=>{av4Release=resolve;});
   return av4Held.ports.localSession.configureCredential(secret);}};
 const av4Wizard=mountFirstRunExperience(root,{...av4Held.ports,localSession:av4Port});
 await reachAccount();
 await click('account-local');await delay();
 if(document.querySelector('.ordax-first-run')?.dataset.firstRunStep!=='security')throw Error('Missing security step AV4');
 typeSecret(secretField(),'123456');
 typeSecret(confirmField(),'123456');
 get('next').click();await delay();
 const av4PendingBefore=av4LocalFeedback()==='Criando credencial local…';
 document.querySelector('[data-security-method="password"]').click();await delay();
 const av4PendingAfterSwitch=av4LocalFeedback()==='Criando credencial local…'
  && document.querySelector('[data-security-method="password"]')?.getAttribute('aria-pressed')==='true'
  && secretField()?.disabled===true;
 av4Release?.();await delay();await delay();await delay();
 checks.methodSwitchDuringHeldConfigureKeepsPendingFeedback=av4PendingBefore
  && av4PendingAfterSwitch
  && document.querySelector('.ordax-first-run')?.dataset.firstRunStep==='spaces'
  && av4Held.localSessionConfigured===true
  && av4Held.localSessionConfigureCalls===1;
 av4Wizard.destroy();
 const av4Fail=await fixture({signedOut:true,workingCredentials:true,localSession:true});
 let av4FailRelease=null;
 const av4FailPort={...av4Fail.ports.localSession,
  async configureCredential(){
   await new Promise((resolve)=>{av4FailRelease=resolve;});
   throw Error('Local session authority rejected the credential');}};
 const av4FailWizard=mountFirstRunExperience(root,{...av4Fail.ports,localSession:av4FailPort});
 await reachAccount();
 await click('account-local');await delay();
 if(document.querySelector('.ordax-first-run')?.dataset.firstRunStep!=='security')throw Error('Missing security step AV4 failure');
 typeSecret(secretField(),'123456');
 typeSecret(confirmField(),'123456');
 get('next').click();await delay();
 document.querySelector('[data-security-method="password"]').click();await delay();
 const av4FailPendingAfterSwitch=av4LocalFeedback()==='Criando credencial local…';
 av4FailRelease?.();await delay();await delay();await delay();
 checks.methodSwitchDuringHeldConfigureKeepsFailureFeedback=av4FailPendingAfterSwitch
  && document.querySelector('.ordax-first-run')?.dataset.firstRunStep==='security'
  && av4LocalFeedback()==='Não foi possível criar a credencial local. Nenhuma senha foi salva no First Run.'
  && av4Fail.localSessionConfigured===false
  && secretField()?.disabled===false;
 av4FailWizard.destroy();
 // Control: with nothing in flight, a method switch still clears stale
 // validation feedback.
 const av4Control=await fixture({signedOut:true,workingCredentials:true,localSession:true});
 const av4ControlWizard=mountFirstRunExperience(root,av4Control.ports);
 await reachAccount();
 await click('account-local');await delay();
 typeSecret(secretField(),'123');
 typeSecret(confirmField(),'123');
 await click('next');await delay();
 const av4ValidationBefore=av4LocalFeedback()==='Use exatamente 6 dígitos e repita o mesmo PIN.';
 document.querySelector('[data-security-method="password"]').click();await delay();
 checks.methodSwitchWithoutPendingConfigureClearsValidationFeedback=av4ValidationBefore
  && av4LocalFeedback()===''
  && document.querySelector('[data-security-method="password"]')?.getAttribute('aria-pressed')==='true';
 av4ControlWizard.destroy();

 // While a scan or a connect is in flight the step shows "Aguarde…" and
 // the controls stay disabled; when it resolves the step returns to normal.
 const heldNetwork=await fixture({network:true,holdNetworkScan:true,holdNetworkConnect:true});
 const heldNetworkFirst=mountFirstRunExperience(root,{...heldNetwork.ports});
 await click('next');
 await delay();
 await click('network-scan');
 checks.networkScanShowsWaiting=get('network-scan')?.textContent.trim()==='Aguarde…'
  && get('network-scan')?.disabled===true
  && networkFeedback()==='Procurando redes Wi-Fi…'
  && document.querySelector('[data-first-run-ssid="Casa-5G"]')?.disabled===true;
 heldNetwork.releaseNetworkScan();
 await delay();
 checks.networkScanResolvesAfterWaiting=networkFeedback()==='Redes Wi-Fi atualizadas.'
  && get('network-scan')?.textContent.trim()==='Procurar redes'
  && get('network-scan')?.disabled===false
  && heldNetwork.networkScanCalls===1;
 document.querySelector('[data-first-run-ssid="Casa-5G"]').click();await delay();
 typeWifiPassword('senha-correta-8');
 const connectClick=click('network-connect');
 await delay();
 checks.networkConnectShowsWaiting=networkFeedback()==='Conectando ao Wi-Fi…'
  && wifiPasswordField()?.disabled===true
  && document.querySelector('[data-first-run-action="network-password"]')?.disabled===true
  && get('network-connect')?.disabled===true;
 heldNetwork.releaseNetworkConnect();
 await connectClick;
 await delay();
 checks.networkConnectResolvesAfterWaiting=networkFeedback()==='Wi-Fi conectado.'
  && networkCurrent().includes('Conectado') && networkCurrent().includes('Casa-5G')
  && heldNetwork.networkConnectCalls===1;
 heldNetworkFirst.destroy();

 // The failed save was only proved for local-only setup. With a signed-in
 // account the same finish path must verify the identity first, then show
 // the save error, keep the wizard open with the account still signed in,
 // and complete as identity once the save succeeds.
 const identityStorage=await fixture({identity:true,failSave:true});
 mountFirstRunExperience(root,identityStorage.ports);await reachAccount();
 await click('account-identity');await click('next');await click('next');await click('next');
 if(document.querySelector('.ordax-first-run')?.dataset.firstRunStep!=='ready')throw Error('Signed-in account must lead to final review');
 await click('finish');await delay();
 checks.failedSaveWithIdentityKeepsWizard=!!document.querySelector('.ordax-first-run-error') && !!get('finish')
  && identityStorage.writes.length===0 && !identityStorage.state.completed
  && document.querySelector('.ordax-first-run-error')?.textContent.includes('Não foi possível confirmar a gravação');
 checks.failedSaveWithIdentityKeepsAccount=receiptValue('Conta')==='Proof User'
  && document.querySelector('.ordax-first-run')?.dataset.firstRunStep==='ready';
 identityStorage.failSave(false);await click('finish');
 checks.identityRetryAfterFailedSaveCompletes=identityStorage.state.completed
  && identityStorage.state.accountMode==='identity' && identityStorage.writes.length===1
  && !document.querySelector('.ordax-first-run');

 // HTTP module URLs and the canonical image are disposed with the source server.
 const failed=Object.entries(checks).filter(([,pass])=>!pass).map(([name])=>name);
 return {passed:failed.length===0,assertions:Object.keys(checks).length,failed,checks};
}
const modules=await sources();
const css=(await Promise.all(['system/surface/ui/tokens.css','system/surface/ui/first-run.css'].map(p=>readFile(join(ROOT,p),'utf8')))).join('\n');
const server=await createProofSourceServer(modules);
const expression='('+scenario.toString()+')('+JSON.stringify(modules)+','+JSON.stringify(css)+','+JSON.stringify(server.origin)+')';
try {
 await runBrowser(async client=>{
  const response=await client.send('Runtime.evaluate',{expression,awaitPromise:true,returnByValue:true,userGesture:true});
  if(response.exceptionDetails)throw Error(response.exceptionDetails.exception?.description??response.exceptionDetails.text);
  const result=response.result?.value;
  if(!result?.passed)throw Error('OOBE browser assertions: '+JSON.stringify(result));
  console.log('ORDAX_FIRST_RUN_CHROMIUM_E2E=PASS');
  console.log('ORDAX_FIRST_RUN_ASSERTIONS='+result.assertions);
 });
} catch (error) {
 console.error(error);
 process.exitCode=1;
} finally {
 await server.close();
}
