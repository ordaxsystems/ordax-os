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

async function* scenario(modules,css,origin) {
 // Hoisted from the PIN block below: blocks anchored before that region
 // (e.g. back-from-security) reuse these helpers, and a use before the
 // declaration would throw a TDZ ReferenceError at scenario time.
 // Placed at the very top of scenario so fixture-signature patches,
 // which rewrite the lines below, still apply cleanly.
 const secretField=()=>document.querySelector('[data-first-run-local-session-secret]');
 const confirmField=()=>document.querySelector('[data-first-run-local-session-confirm]');
 const typeSecret=(field,value)=>{field.value=value;field.dispatchEvent(new Event('input',{bubbles:true}));};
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
 // Done rail items append an sr-only completed suffix for assistive tech;
 // the visible step label is the first text node.
 const railStepLabel=(item)=>item.childNodes[0]?.textContent.trim()??'';
 const click=async kind=>{
  if(kind==='finish'){
   const consent=document.querySelector('[data-first-run-system-terms-acceptance]');
   // Terms acknowledgement is optional (owner-direct): entry is never
   // gated on it. Tick it when present so the recorded state is complete.
   if(consent&&!consent.checked){
    consent.checked=true;consent.dispatchEvent(new Event('change',{bubbles:true}));
   }
  }
  const b=get(kind);if(!b||b.disabled)throw Error('Missing/disabled '+kind);
  b.click();await delay();
 };
 const defaultState=()=>({schema:'ordax.first-run-state/1',completed:false,locale:'pt-BR',timeZone:'America/Bahia',accountMode:null});
 async function fixture({identity=false,signedOut=false,publicSignupEnabled=false,failSave=false,holdIdentityProbe=false,localSession=false,localSessionStartsConfigured=false,localSessionConfigureStaleSnapshot=false,network=false,signOutKeepsSession=false,workingCredentials=false,registerAction=false,networkStatusFails=false,networkScanFails=false,holdNetworkScan=false,holdNetworkConnect=false,unconfirmedSignIn=false,signOutUnsupported=false,networkList=null}={}) {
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
  const identityActions={schema:'ordax.identity-actions/1',getSnapshot:()=>({supportedActions:signOutUnsupported?[]:session.state==='signed-in'?['sign-out']:session.state==='signed-out'?['sign-in',...(registerAction?['register']:[])]:[]}),
   subscribe(listener){actionListeners.add(listener);listener(this.getSnapshot());return ()=>actionListeners.delete(listener);},async execute(action){
    if(signOutUnsupported||action!=='sign-out')throw Error('unavailable proof identity');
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
  let localSessionConfigureFails=false,localSessionLastReceipt=null;
  const localSessionPort=localSession?{
   schema:'ordax.local-session/1',
   getSnapshot:localSessionSnapshot,
   subscribe(listener){localSessionListeners.add(listener);listener(localSessionSnapshot());return ()=>localSessionListeners.delete(listener);},
   async configureCredential(secret){
    localSessionConfigureCalls+=1;
    if(localSessionConfigureFails)throw Error('Local session authority rejected the credential');
    if(typeof secret!=='string'||secret.length<6||secret.length>128||!secret.trim())throw Error('Local session secret must contain 6-128 characters and not only whitespace');
    if(localSessionConfigureStaleSnapshot){
     // Receipt claims configured, but the published snapshot never moves:
     // the wizard must refuse to advance on an unconfirmed receipt.
     localSessionLastReceipt={...localSessionSnapshot(),credentialConfigured:true,canLock:true};
     return localSessionLastReceipt;
    }
    localSessionConfigured=true;
    const snapshot=localSessionSnapshot();
    localSessionLastReceipt=snapshot;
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
  const networkEntries=networkList??[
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
   get localSessionLastReceipt(){return localSessionLastReceipt;},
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
 // The keyboard <summary> label itself was never read: only its value span
 // (layout line / "Detectando…") is proved elsewhere (lane2-30/55).
 checks.keyboardSummaryReadsKeyboard=document.querySelector('.ordax-first-run-keyboard-summary')?.childNodes[0]?.textContent==='Teclado';

 // H5: the rail brand carries a globe svg (.ordax-first-run-brand-globe,
 // first-run.mjs:329-331) and the welcome footer carries eye/wifi svgs
 // (.ordax-first-run-welcome-meta span, first-run.mjs:352-358). The texts
 // ("OrdaX"/"Primeiro uso", "Acessibilidade"/"Wi-Fi") are proved elsewhere
 // (lane2-54/30, pending); the svgs never were: 0 occurrences of
 // brand-globe in the smoke or patches.
 const h5BrandGlobe=document.querySelector('.ordax-first-run-brand-globe');
 const h5MetaSpans=[...document.querySelectorAll('.ordax-first-run-welcome-meta span')];
 checks.brandGlobeRendersSvg=!!h5BrandGlobe
  && h5BrandGlobe.innerHTML.includes('<svg')
  && !h5BrandGlobe.innerHTML.includes('demo-salvador');
 checks.welcomeMetaIconsRenderSvg=new Set(h5MetaSpans.map((spanEl)=>spanEl.textContent.trim())).size===2
  && h5MetaSpans.every((spanEl)=>spanEl.innerHTML.includes('<svg'))
  && h5MetaSpans.every((spanEl)=>['Acessibilidade','Wi-Fi'].includes(spanEl.textContent.trim()));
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

 // The keyboard panel has three more branches the relaunch proof never
 // reaches: no port at all, a read that rejects, and a snapshot whose
 // configured layout differs from the applied one (restart pending).
 // The snapshot validator derives restartRequired from the mismatch,
 // so the restart case needs configured != applied, not just the flag.
 const noKeyboardOwner=await fixture();
 const noKeyboardWizard=mountFirstRunExperience(root,noKeyboardOwner.ports);
 await delay();
 const noKeyboardPanel=document.querySelector('.ordax-first-run-keyboard')?.textContent??'';
 checks.keyboardWithoutPortShowsUnavailable=noKeyboardPanel.includes('Não disponível')
  && document.querySelector('[data-first-run-keyboard-status]')===null;
 noKeyboardWizard.destroy();

 const failingKeyboardOwner=await fixture();
 failingKeyboardOwner.ports.keyboardLayout={
  schema:'ordax.keyboard-layout/1',
  async read(){throw Error('Proof keyboard read failure');},
  async configure(){throw Error('OOBE must stay read-only');},
 };
 const failingKeyboardWizard=mountFirstRunExperience(root,failingKeyboardOwner.ports);
 await delay();
 const failingKeyboardPanel=document.querySelector('[data-first-run-keyboard-status]')?.textContent??'';
 checks.keyboardReadFailureShowsMessage=failingKeyboardPanel.includes('Não disponível')
  && failingKeyboardPanel.includes('Não foi possível consultar o teclado nesta sessão.');
 failingKeyboardWizard.destroy();

 const restartKeyboardOwner=await fixture();
 restartKeyboardOwner.ports.keyboardLayout={
  schema:'ordax.keyboard-layout/1',
  async read(){return {configuredLayoutId:'us',appliedLayoutId:'br-abnt2',supportedLayoutIds:['br-abnt2','us'],restartRequired:true};},
  async configure(){throw Error('OOBE must stay read-only');},
 };
 const restartKeyboardWizard=mountFirstRunExperience(root,restartKeyboardOwner.ports);
 await delay();
 const restartKeyboardPanel=document.querySelector('[data-first-run-keyboard-status]')?.textContent??'';
 checks.keyboardRestartRequiredShowsNote=restartKeyboardPanel.includes('English (US)')
  && restartKeyboardPanel.includes('A nova configuração será usada no próximo início da Surface.');
 restartKeyboardWizard.destroy();

 // The keyboard panel has two more lines the relaunch proof never reads:
 // the "reading" detail shown while the first read is still pending, and
 // the fixed host note at the bottom of the status. Both render before
 // any snapshot exists, so the read must be held, not resolved.
 const pendingKeyboardOwner=await fixture();
 let releaseKeyboardRead=null;
 pendingKeyboardOwner.ports.keyboardLayout={
  schema:'ordax.keyboard-layout/1',
  async read(){return new Promise(resolve=>{releaseKeyboardRead=resolve;});},
  async configure(){throw Error('OOBE must stay read-only');},
 };
 const pendingKeyboardWizard=mountFirstRunExperience(root,pendingKeyboardOwner.ports);
 await delay();
 const pendingKeyboardPanel=document.querySelector('[data-first-run-keyboard-status]')?.textContent??'';
 checks.keyboardReadingShowsLoadingDetail=pendingKeyboardPanel.includes('Detectando…')
  && pendingKeyboardPanel.includes('Lendo configuração do teclado…');
 checks.keyboardReadingShowsHostNote=pendingKeyboardPanel.includes('Informação do host nativo. Este assistente ainda não altera o teclado.');
 releaseKeyboardRead({configuredLayoutId:'br-abnt2',appliedLayoutId:'br-abnt2',supportedLayoutIds:['br-abnt2','us'],restartRequired:false});
 await delay();
 const releasedKeyboardPanel=document.querySelector('[data-first-run-keyboard-status]')?.textContent??'';
 checks.keyboardReadingReleaseShowsLayout=releasedKeyboardPanel.includes('ABNT2')
  && !releasedKeyboardPanel.includes('Lendo configuração do teclado…');
 pendingKeyboardWizard.destroy();

 // Desktop mirror of lane2-76 (Z1): the keyboard <summary> label "Teclado"
 // was never read in Desktop mode either (only its value span is proved
 // elsewhere). Mounted after the native keyboard blocks so the read counter
 // asserted by relaunchRefreshesNativeKeyboard is not disturbed.
 const desktopKeyboard=mountFirstRunExperience(root,{
  ...keyboardOwner.ports,productMode:'desktop',stateStore:await keyboardOwner.freshStateStore(),
 });
 await delay();
 checks.desktopKeyboardSummaryReadsKeyboard=document.querySelector('.ordax-first-run-keyboard-summary')?.childNodes[0]?.textContent==='Teclado';
 desktopKeyboard.destroy();

 // The native keyboard summary reads the detected label with a snapshot
 // (lane2-30); on Desktop only the panel text was read (lane3-22), never
 // the exact summary value. Same snapshot shape as the native proof.
 const desktopDetectedKeyboardOwner=await fixture();
 desktopDetectedKeyboardOwner.ports.keyboardLayout={
  schema:'ordax.keyboard-layout/1',
  async read(){return {configuredLayoutId:'br-abnt2',appliedLayoutId:'br-abnt2',supportedLayoutIds:['br-abnt2','us'],restartRequired:false};},
  async configure(){throw Error('OOBE must stay read-only');},
 };
 const desktopDetectedKeyboardWizard=mountFirstRunExperience(root,{...desktopDetectedKeyboardOwner.ports,productMode:'desktop'});
 await delay();
 checks.desktopKeyboardDetectedSummaryReadsLabel=document.querySelector('.ordax-first-run-keyboard-value')?.textContent.trim()==='Português (Brasil) · ABNT2 · em uso nesta sessão';
 desktopDetectedKeyboardWizard.destroy();

 // Same summary value with the 'us' layout (mirror of the native relaunch
 // check, which only reads includes('English (US)')).
 const desktopDetectedUsKeyboardOwner=await fixture();
 desktopDetectedUsKeyboardOwner.ports.keyboardLayout={
  schema:'ordax.keyboard-layout/1',
  async read(){return {configuredLayoutId:'us',appliedLayoutId:'us',supportedLayoutIds:['br-abnt2','us'],restartRequired:false};},
  async configure(){throw Error('OOBE must stay read-only');},
 };
 const desktopDetectedUsKeyboardWizard=mountFirstRunExperience(root,{...desktopDetectedUsKeyboardOwner.ports,productMode:'desktop'});
 await delay();
 checks.desktopKeyboardDetectedSummaryReadsUsLabel=document.querySelector('.ordax-first-run-keyboard-value')?.textContent.trim()==='English (US) · em uso nesta sessão';
 desktopDetectedUsKeyboardWizard.destroy();

 // The Desktop welcome renders the same keyboard notice (no mode branch
 // in renderKeyboardStatus), but it was only ever mounted natively.
 // The Desktop relaunch must reread the owner the same way, stay
 // read-only, and keep the layout out of the completion receipt.
 const desktopKeyboardOwner=await fixture();
 let desktopKeyboardReads=0,desktopKeyboardMutations=0;
 let desktopKeyboardState={
  configuredLayoutId:'br-abnt2',appliedLayoutId:'br-abnt2',
  supportedLayoutIds:['br-abnt2','us'],restartRequired:false,
 };
 desktopKeyboardOwner.ports.keyboardLayout={
  schema:'ordax.keyboard-layout/1',
  async read(){desktopKeyboardReads+=1;return {...desktopKeyboardState};},
  async configure(){desktopKeyboardMutations+=1;throw Error('OOBE must stay read-only');},
 };
 const desktopKeyboardFirst=mountFirstRunExperience(root,{...desktopKeyboardOwner.ports,productMode:'desktop'});
 await delay();
 const desktopFirstStatus=document.querySelector('[data-first-run-keyboard-status]')?.textContent??'';
 checks.desktopKeyboardReadOnly=desktopFirstStatus.includes('ABNT2')
  && desktopFirstStatus.includes('Layout configurado:')
  && !document.querySelector('[data-first-run-keyboard-layout]')
  && desktopKeyboardMutations===0
  && document.querySelector('.ordax-first-run')?.dataset.firstRunStep==='welcome';
 desktopKeyboardFirst.destroy();
 checks.desktopRestartWithoutReceipt=!desktopKeyboardOwner.state.completed && desktopKeyboardOwner.writes.length===0;

 desktopKeyboardState={
  configuredLayoutId:'us',appliedLayoutId:'us',
  supportedLayoutIds:['br-abnt2','us'],restartRequired:false,
 };
 const desktopKeyboardSecond=mountFirstRunExperience(root,{
  ...desktopKeyboardOwner.ports,stateStore:await desktopKeyboardOwner.freshStateStore(),productMode:'desktop',
 });
 await delay();
 const desktopResumedStatus=document.querySelector('[data-first-run-keyboard-status]')?.textContent??'';
 checks.desktopRelaunchRefreshesKeyboard=desktopResumedStatus.includes('English (US)')
  && !desktopResumedStatus.includes('ABNT2') && desktopKeyboardReads===2
  && desktopKeyboardMutations===0;
 checks.desktopNoKeyboardOwnerInReceipt=!Object.prototype.hasOwnProperty.call(desktopKeyboardOwner.state,'keyboardLayoutId')
  && desktopKeyboardOwner.writes.length===0;
 desktopKeyboardSecond.destroy();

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
 // Legacy cursor steps outside the cursor schema are rejected at mount:
 // "privacy" and "name" belonged to an older journey and are not among
 // the seven FIRST_RUN_CURSOR_STEPS, so the port assertion throws before
 // any render (the same rule the bogus/ready rejection already proves).
 let resumePrivacyCursorThrew=false;
 const legacyPrivacyCursor={schema:'ordax.first-run-cursor/1',
  load(){return {schema:'ordax.first-run-cursor/1',step:'privacy'};},
  async save(next){return {schema:'ordax.first-run-cursor/1',step:next};}};
 try {
  mountFirstRunExperience(root,{...(await fixture()).ports,resumeCursor:legacyPrivacyCursor});
 } catch (error) { resumePrivacyCursorThrew=error instanceof TypeError; }
 checks.resumePrivacyCursorRejected=resumePrivacyCursorThrew
  && document.querySelectorAll('.ordax-first-run').length===0;
 let resumeNameCursorThrew=false;
 const legacyNameCursor={schema:'ordax.first-run-cursor/1',
  load(){return {schema:'ordax.first-run-cursor/1',step:'name'};},
  async save(next){return {schema:'ordax.first-run-cursor/1',step:next};}};
 try {
  mountFirstRunExperience(root,{...(await fixture()).ports,resumeCursor:legacyNameCursor});
 } catch (error) { resumeNameCursorThrew=error instanceof TypeError; }
 checks.resumeNameCursorRejected=resumeNameCursorThrew
  && document.querySelectorAll('.ordax-first-run').length===0;
 const resumedAccount=mountFirstRunExperience(root,{
  ...cursorFixture.ports,
  stateStore:await cursorFixture.freshStateStore(),
  resumeCursor:cursorPort,
 });
 checks.resumesAccountWithoutIdentity=!!get('account-local')
  && cursorFixture.writes.length===0 && !cursorFixture.state.completed;
 resumedAccount.destroy();

 // A spaces cursor resumes at the account step: safeFirstRunResumeStep
 // maps late steps back to account, and the flow continues from there.
 const spacesCursorFixture=await fixture();
 let spacesCursorCheckpoint={schema:'ordax.first-run-cursor/1',step:'spaces'};
 const spacesCursorSaved=[];
 const spacesCursorPort={
  schema:'ordax.first-run-cursor/1',
  load(){return spacesCursorCheckpoint;},
  async save(step){spacesCursorCheckpoint={...spacesCursorCheckpoint,step};spacesCursorSaved.push(step);return spacesCursorCheckpoint;},
 };
 const spacesCursorWizard=mountFirstRunExperience(root,{
  ...spacesCursorFixture.ports,resumeCursor:spacesCursorPort,
 });
 await delay();
 checks.resumeSpacesCursorMountsOnAccount=document.querySelector('.ordax-first-run')?.dataset.firstRunStep==='account'
  && !!get('account-local') && spacesCursorFixture.writes.length===0 && !spacesCursorFixture.state.completed
  && spacesCursorSaved.length===0;
 await click('account-local');await delay();
 checks.resumeSpacesCursorFlowContinuesToSecurity=document.querySelector('.ordax-first-run')?.dataset.firstRunStep==='security'
  && spacesCursorCheckpoint.step==='account' && spacesCursorSaved.includes('account');
 spacesCursorWizard.destroy();

 // An aura cursor resumes at the account step, like spaces: late steps
 // map back to account (safeFirstRunResumeStep), and the flow continues.
 yield {...checks};
 const auraCursorFixture=await fixture();
 let auraCursorCheckpoint={schema:'ordax.first-run-cursor/1',step:'aura'};
 const auraCursorSaved=[];
 const auraCursorPort={
  schema:'ordax.first-run-cursor/1',
  load(){return auraCursorCheckpoint;},
  async save(step){auraCursorCheckpoint={...auraCursorCheckpoint,step};auraCursorSaved.push(step);return auraCursorCheckpoint;},
 };
 const auraCursorWizard=mountFirstRunExperience(root,{
  ...auraCursorFixture.ports,resumeCursor:auraCursorPort,
 });
 await delay();
 checks.resumeAuraCursorMountsOnAccount=document.querySelector('.ordax-first-run')?.dataset.firstRunStep==='account'
  && !!get('account-local') && auraCursorFixture.writes.length===0 && !auraCursorFixture.state.completed
  && auraCursorSaved.length===0;
 await click('account-local');await delay();
 checks.resumeAuraCursorFlowContinuesToSecurity=document.querySelector('.ordax-first-run')?.dataset.firstRunStep==='security'
  && auraCursorCheckpoint.step==='account' && auraCursorSaved.includes('account');
 auraCursorWizard.destroy();

 // A legacy regional cursor resumes at welcome: the former regional page
 // is now part of welcome, and the flow continues from there.
 const regionalCursorFixture=await fixture();
 let regionalCursorCheckpoint={schema:'ordax.first-run-cursor/1',step:'regional'};
 const regionalCursorSaved=[];
 const regionalCursorPort={
  schema:'ordax.first-run-cursor/1',
  load(){return regionalCursorCheckpoint;},
  async save(step){regionalCursorCheckpoint={...regionalCursorCheckpoint,step};regionalCursorSaved.push(step);return regionalCursorCheckpoint;},
 };
 const regionalCursorWizard=mountFirstRunExperience(root,{
  ...regionalCursorFixture.ports,resumeCursor:regionalCursorPort,
 });
 await delay();
 checks.resumeRegionalCursorMountsOnWelcome=document.querySelector('.ordax-first-run')?.dataset.firstRunStep==='welcome'
  && !!document.querySelector('[data-first-run-locale]') && regionalCursorSaved.length===0;
 await click('next');await delay();
 checks.resumeRegionalCursorFlowContinuesToNetwork=document.querySelector('.ordax-first-run')?.dataset.firstRunStep==='network';
 regionalCursorWizard.destroy();

 // A welcome cursor resumes at welcome: the base case of
 // safeFirstRunResumeStep (the step passes through STEPS).
 const welcomeCursorFixture=await fixture();
 let welcomeCursorCheckpoint={schema:'ordax.first-run-cursor/1',step:'welcome'};
 const welcomeCursorSaved=[];
 const welcomeCursorPort={
  schema:'ordax.first-run-cursor/1',
  load(){return welcomeCursorCheckpoint;},
  async save(step){welcomeCursorCheckpoint={...welcomeCursorCheckpoint,step};welcomeCursorSaved.push(step);return welcomeCursorCheckpoint;},
 };
 const welcomeCursorWizard=mountFirstRunExperience(root,{
  ...welcomeCursorFixture.ports,resumeCursor:welcomeCursorPort,
 });
 await delay();
 checks.resumeWelcomeCursorMountsOnWelcome=document.querySelector('.ordax-first-run')?.dataset.firstRunStep==='welcome'
  && !!document.querySelector('[data-first-run-locale]') && welcomeCursorSaved.length===0;
 await click('next');await delay();
 checks.resumeWelcomeCursorFlowContinuesToNetwork=document.querySelector('.ordax-first-run')?.dataset.firstRunStep==='network';
 welcomeCursorWizard.destroy();

 // Navigating persists the cursor: go() saves the safe step of the
 // destination on every navigation, while the mount itself saves
 // nothing. Only the desktop mirror existed (desktopCursorSavedOnNavigate).
 const navigateCursorFixture=await fixture();
 let navigateCursorCheckpoint={schema:'ordax.first-run-cursor/1',step:'welcome'};
 const navigateCursorSaved=[];
 const navigateCursorPort={
  schema:'ordax.first-run-cursor/1',
  load(){return navigateCursorCheckpoint;},
  async save(step){navigateCursorCheckpoint={...navigateCursorCheckpoint,step};navigateCursorSaved.push(step);return navigateCursorCheckpoint;},
 };
 const navigateCursorWizard=mountFirstRunExperience(root,{
  ...navigateCursorFixture.ports,resumeCursor:navigateCursorPort,
 });
 await delay();
 await click('next');await delay();
 checks.cursorSavedOnNavigateToNetwork=document.querySelector('.ordax-first-run')?.dataset.firstRunStep==='network'
  && navigateCursorCheckpoint.step==='network' && navigateCursorSaved.includes('network');
 await click('next');await delay();
 checks.cursorSavedOnNavigateToAccount=document.querySelector('.ordax-first-run')?.dataset.firstRunStep==='account'
  && navigateCursorCheckpoint.step==='account' && navigateCursorSaved.join(',')==='network,account';
 navigateCursorWizard.destroy();

 // A saved es-ES locale is one of the five supported MVP locales, so a
 // relaunch honors it: the wizard mounts in Spanish and the receipt
 // reads Spanish.
 const savedSpanishLocale=await fixture();
 savedSpanishLocale.ports.preferences.set('regional.locale','es-ES');
 const savedSpanishCursor={schema:'ordax.first-run-cursor/1',
  load(){return {schema:'ordax.first-run-cursor/1',step:'account'};},
  async save(next){return {schema:'ordax.first-run-cursor/1',step:next};}};
 const savedSpanishLocaleWizard=mountFirstRunExperience(root,{
  ...savedSpanishLocale.ports,resumeCursor:savedSpanishCursor,
 });
 await delay();
 checks.resumeSavedSpanishLocaleHonored=document.querySelector('.ordax-first-run')?.dataset.firstRunStep==='account'
  && document.documentElement.lang==='es-ES'
  && [...document.querySelectorAll('.ordax-first-run-steps li')].map((item)=>railStepLabel(item)).join(',').startsWith('Idioma,Red,Cuenta,');
 await click('account-local');await click('next');await click('next');await click('next');
 if(document.querySelector('.ordax-first-run')?.dataset.firstRunStep!=='ready')throw Error('Missing ready step');
 const savedSpanishReceiptValue=(term)=>[...document.querySelectorAll('.ordax-first-run-summary dt')].find((item)=>item.textContent.trim()===term)?.nextElementSibling?.textContent.trim()??'';
 checks.resumeSavedSpanishLocaleReceiptReadsSpanish=savedSpanishReceiptValue('Idioma')==='Español';
 savedSpanishLocaleWizard.destroy();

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
 // The closed-registration warning was only pinned by prefix in the check
 // above. Pin the full text: the second sentence ("Entre em uma conta
 // existente ou continue sem conta.") was never read.
 checks.closedRegistrationWarningReadsExact=
  document.querySelector('.ordax-first-run-account-help')?.textContent
  ==='Novos cadastros ainda não estão disponíveis. Entre em uma conta existente ou continue sem conta.';
 gatedWizard.destroy();

 // The welcome settings have two field labels that were never read: the
 // locale select reads "Idioma" and the time-zone select reads
 // "Região e fuso". The words show up elsewhere (rail, receipt) but
 // never as the field labels themselves.
 const welcomeLabels=await fixture();
 const welcomeLabelsWizard=mountFirstRunExperience(root,welcomeLabels.ports);
 checks.welcomeLocaleFieldLabelReadsLanguage=
  document.querySelector('label.ordax-first-run-locale span')?.textContent==='Idioma';
 checks.welcomeTimeZoneFieldLabelReadsRegionAndZone=
  document.querySelector('[data-first-run-time-zone]')?.closest('label')?.querySelector('span')?.textContent==='Região e fuso';
 welcomeLabelsWizard.destroy();

 // The welcome primary is clicked on every mount, but its label was never
 // read: the first button of the journey must read "Começar".
 const welcomePrimary=await fixture();
 yield {...checks};
 const welcomePrimaryWizard=mountFirstRunExperience(root,welcomePrimary.ports);
 await delay();
 checks.welcomePrimaryReadsStart=get('next')?.textContent==='Começar';
 welcomePrimaryWizard.destroy();

 // The language field carries a decorative "✓" next to the selector; the
 // time-zone field has no equivalent. The ready emblem proves the same
 // pattern (lane2-57), but this check was never read.
 const localeCheckFixture=await fixture();
 const localeCheckWizard=mountFirstRunExperience(root,localeCheckFixture.ports);
 const localeFieldCheck=document.querySelector('.ordax-first-run-locale .ordax-first-run-field-check');
 checks.localeFieldCheckShowsCheck=localeFieldCheck?.textContent==='✓'
  && localeFieldCheck?.getAttribute('aria-hidden')==='true'
  && document.querySelectorAll('.ordax-first-run-field-check').length===1;
 localeCheckWizard.destroy();

 // P4: the language field carries a decorative "✓" next to the selector
 // (native mirror lane2-83, AA5). The time-zone field has no equivalent.
 // On Desktop the "Idioma" label was proven (N10, lane3-99), but the
 // check itself was never read there. No mode branch.
 const desktopLocaleCheckFixture=await fixture();
 const desktopLocaleCheckWizard=mountFirstRunExperience(root,{...desktopLocaleCheckFixture.ports,productMode:'desktop'});
 const desktopLocaleFieldCheck=document.querySelector('.ordax-first-run-locale .ordax-first-run-field-check');
 checks.desktopLocaleFieldCheckShowsCheck=desktopLocaleFieldCheck?.textContent==='✓'
  && desktopLocaleFieldCheck?.getAttribute('aria-hidden')==='true'
  && document.querySelectorAll('.ordax-first-run-field-check').length===1;
 desktopLocaleCheckWizard.destroy();

 // N10: the welcome field labels and the primary were never read on
 // Desktop either (the native mirrors are lane2-68, X1, and lane2-73,
 // Y1). The welcome step has no mode branch — this re-proves the same
 // shell in Desktop mode, the same case as M9.
 const desktopWelcomeLabels=await fixture();
 const desktopWelcomeLabelsWizard=mountFirstRunExperience(root,{...desktopWelcomeLabels.ports,productMode:'desktop'});
 checks.desktopWelcomeLocaleFieldLabelReadsLanguage=
  document.querySelector('label.ordax-first-run-locale span')?.textContent==='Idioma';
 checks.desktopWelcomeTimeZoneFieldLabelReadsRegionAndZone=
  document.querySelector('[data-first-run-time-zone]')?.closest('label')?.querySelector('span')?.textContent==='Região e fuso';
 await delay();
 checks.desktopWelcomePrimaryReadsStart=get('next')?.textContent==='Começar';
 desktopWelcomeLabelsWizard.destroy();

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
 // The signed-out fixture's credentials port always rejects, so a sign-in
 // attempt must fail loudly and leave the local path available.
 const signInEmail=document.querySelector('[data-first-run-identity-email]');
 const signInPassword=document.querySelector('[data-first-run-identity-password]');
 if(!signInEmail||!signInPassword)throw Error('Missing sign-in credentials form');
 signInEmail.value='prova@ordax.com.br';
 signInEmail.dispatchEvent(new Event('input',{bubbles:true}));
 signInPassword.value='senha-qualquer-1';
 signInPassword.dispatchEvent(new Event('input',{bubbles:true}));
 await click('account-sign-in');await delay();
 checks.signInFailureShowsFeedback=document.querySelector('#ordax-first-run-identity-feedback')?.textContent.trim()==='A ação de conta não pôde ser concluída. O uso local continua disponível.';
 checks.signInFailureStaysOnAccount=document.querySelector('.ordax-first-run')?.dataset.firstRunStep==='account'
  && !!get('account-local') && !get('account-local').disabled;
 webEnabledWizard.destroy();

 // The same hosted-signup states on Desktop: with a signed-out session
 // the local choice lives in the body, not the footer, and the hosted
 // link must stay a plain anchor — clicking it asks the host bridge
 // (absent here), so on loopback it must not navigate and the wizard
 // must stay on the account step. One next from welcome reaches
 // account on Desktop (no network step), so reachAccount() is not used.
 const desktopGated=await fixture({signedOut:true,publicSignupEnabled:false});
 const desktopGatedWizard=mountFirstRunExperience(root,{...desktopGated.ports,productMode:'desktop'});
 await click('next');await delay();
 checks.desktopHostedSignupDeniedWhenPublicRegistrationClosed=
  !document.querySelector('[data-first-run-hosted-signup]')
  && document.querySelector('.ordax-first-run-account-help')?.textContent.includes('Novos cadastros ainda não estão disponíveis')
  && !document.querySelector('[data-first-run-action="account-mode"]')
  && !!get('account-local')
  && !document.querySelector('.ordax-first-run-footer [data-first-run-action="account-local"]')
  && !!document.querySelector('.ordax-first-run-local-choice');
 desktopGatedWizard.destroy();

 const desktopWebEnabled=await fixture({signedOut:true,publicSignupEnabled:true});
 const desktopWebEnabledWizard=mountFirstRunExperience(root,{...desktopWebEnabled.ports,productMode:'desktop'});
 await click('next');await delay();
 const desktopHostedSignup=document.querySelector('[data-first-run-hosted-signup]');
 checks.desktopHostedSignupShownOnlyWhenPublicAuthorized=
  desktopHostedSignup?.getAttribute('href')==='https://ordax.com.br/cadastro/'
  && desktopHostedSignup?.getAttribute('target')==='_blank'
  && desktopHostedSignup?.getAttribute('rel')==='noopener noreferrer'
  && !document.querySelector('[data-first-run-action="account-mode"]')
  && !!get('account-local')
  && !document.querySelector('.ordax-first-run-footer [data-first-run-action="account-local"]');
 const desktopSignupLocation=window.location.href;
 desktopHostedSignup.click();await delay();
 checks.desktopHostedSignupClickStaysOnAccount=
  document.querySelector('.ordax-first-run')?.dataset.firstRunStep==='account'
  && window.location.href===desktopSignupLocation
  && !desktopWebEnabled.state.completed && desktopWebEnabled.writes.length===0;
 desktopWebEnabledWizard.destroy();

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

 // The device name draft is wizard state: typing a name in the final review,
 // going back to aura and forward again must keep the typed value. Nothing
 // in go() clears deviceNameDraft (only onInput clears deviceNameMessage,
 // which is dead state).
 const ah5Named=await fixture();
 let ah5CurrentName='OrdaX inicial';
 const ah5Profile={
   schema:'ordax.device-profile-port/1',
   getSnapshot(){return {schema:'ordax.device-profile/1',devicePublicId:'ordax-12345678',displayName:ah5CurrentName};},
   async rename(name){ah5CurrentName=name;return this.getSnapshot();},
 };
 mountFirstRunExperience(root,{...ah5Named.ports,deviceProfile:ah5Profile});
 await reachAccount();await click('account-local');await click('next');await click('next');await click('next');
 if(document.querySelector('.ordax-first-run')?.dataset.firstRunStep!=='ready')throw Error('Missing ready step');
 const ah5NameField=()=>document.querySelector('[data-first-run-device-name]');
 if(!ah5NameField())throw Error('Missing device name field');
 ah5NameField().value='Meu OrdaX';
 ah5NameField().dispatchEvent(new Event('input',{bubbles:true}));
 await click('back');
 if(document.querySelector('.ordax-first-run')?.dataset.firstRunStep!=='aura')throw Error('Missing aura step after back');
 await click('next');
 if(document.querySelector('.ordax-first-run')?.dataset.firstRunStep!=='ready')throw Error('Missing ready step after return');
 checks.deviceNameDraftSurvivesReadyRoundTrip=ah5NameField()?.value==='Meu OrdaX';
 await click('finish');
 checks.deviceNameRoundTripCompletes=ah5Named.state.completed && ah5Named.writes.length===1 && ah5CurrentName==='Meu OrdaX';

 // A whitespace-only device name and a name equal to the current one
 // must not trigger a rename: the wizard completes with zero calls.
 const blankName=await fixture();
 let blankCurrentName='OrdaX inicial',blankRenameCalls=0;
 const blankProfile={
  schema:'ordax.device-profile-port/1',
  getSnapshot(){return {schema:'ordax.device-profile/1',devicePublicId:'ordax-12345678',displayName:blankCurrentName};},
  async rename(name){blankRenameCalls++;blankCurrentName=name;return this.getSnapshot();},
 };
 mountFirstRunExperience(root,{...blankName.ports,deviceProfile:blankProfile});
 await reachAccount();await click('account-local');await click('next');await click('next');await click('next');
 const blankNameField=document.querySelector('[data-first-run-device-name]');
 if(!blankNameField)throw Error('Missing device name field');
 blankNameField.value='   ';
 blankNameField.dispatchEvent(new Event('input',{bubbles:true}));
 await click('finish');
 checks.blankDeviceNameSkipsRename=blankName.state.completed && blankRenameCalls===0 && blankName.writes.length===1
  && !document.querySelector('.ordax-first-run');

 const sameName=await fixture();
 let sameCurrentName='OrdaX inicial',sameRenameCalls=0;
 const sameProfile={
  schema:'ordax.device-profile-port/1',
  getSnapshot(){return {schema:'ordax.device-profile/1',devicePublicId:'ordax-12345678',displayName:sameCurrentName};},
  async rename(name){sameRenameCalls++;sameCurrentName=name;return this.getSnapshot();},
 };
 mountFirstRunExperience(root,{...sameName.ports,deviceProfile:sameProfile});
 await reachAccount();await click('account-local');await click('next');await click('next');await click('next');
 const sameNameField=document.querySelector('[data-first-run-device-name]');
 if(!sameNameField)throw Error('Missing device name field');
 sameNameField.value='OrdaX inicial';
 sameNameField.dispatchEvent(new Event('input',{bubbles:true}));
 await click('finish');
 checks.sameDeviceNameSkipsRename=sameName.state.completed && sameRenameCalls===0 && sameName.writes.length===1
  && !document.querySelector('.ordax-first-run');

 // The device-name field was only proved present and renameable; its own
 // attributes were never read. With a device-profile port, the ready step
 // shows the optional name field with its limits.
 yield {...checks};
 const deviceNameAttrFixture=await fixture();
 let deviceNameAttrCurrent='OrdaX inicial';
 const deviceNameAttrProfile={
  schema:'ordax.device-profile-port/1',
  getSnapshot(){return {schema:'ordax.device-profile/1',devicePublicId:'ordax-12345678',displayName:deviceNameAttrCurrent};},
  async rename(name){deviceNameAttrCurrent=name;return this.getSnapshot();},
 };
 const deviceNameAttrWizard=mountFirstRunExperience(root,{...deviceNameAttrFixture.ports,deviceProfile:deviceNameAttrProfile});
 await reachAccount();await click('account-local');await click('next');await click('next');await click('next');
 if(document.querySelector('.ordax-first-run')?.dataset.firstRunStep!=='ready')throw Error('Missing ready step');
 const deviceNameAttrField=document.querySelector('[data-first-run-device-name]');
 checks.deviceNameFieldAttributes=deviceNameAttrField?.type==='text'
  && deviceNameAttrField?.maxLength===120 && deviceNameAttrField?.autocomplete==='off';
 deviceNameAttrWizard.destroy();

 // The failure itself is proven above; what it never asserted is the exact
 // wording, the live-region role, and that the wizard stays on Ready.
 const renameExactFixture=await fixture();
 let renameExactName='OrdaX inicial', renameExactCalls=0;
 const renameExactProfile={
   schema:'ordax.device-profile-port/1',
   getSnapshot(){return {schema:'ordax.device-profile/1',devicePublicId:'ordax-12345678',displayName:renameExactName};},
   async rename(name){
     renameExactCalls++;
     throw Error('owner unavailable');
   },
 };
 const renameExactWizard=mountFirstRunExperience(root,{...renameExactFixture.ports,deviceProfile:renameExactProfile});
 await reachAccount();await click('account-local');await click('next');await click('next');await click('next');
 const renameExactField=document.querySelector('[data-first-run-device-name]');
 if(renameExactField){
   renameExactField.value='OrdaX renomeado';
   renameExactField.dispatchEvent(new Event('input',{bubbles:true}));
 }
 await click('finish');
 const renameExactError=document.querySelector('.ordax-first-run-error');
 checks.renameFailureShowsExactMessage=renameExactError?.textContent==='Não foi possível salvar o nome do dispositivo.';
 checks.renameFailureErrorIsAlert=renameExactError?.getAttribute('role')==='alert';
 checks.renameFailureStaysOnReady=document.querySelector('.ordax-first-run')?.dataset.firstRunStep==='ready'
   && !renameExactFixture.state.completed && renameExactFixture.writes.length===0 && renameExactCalls===1;
 renameExactWizard.destroy();

 // The ready review itself must name its device field, its terms document
 // and its emblem: the label, the summary and the check are static copy
 // no other block reads.
 const readyCopy=await fixture();
 const readyProfile={
   schema:'ordax.device-profile-port/1',
   getSnapshot(){return {schema:'ordax.device-profile/1',devicePublicId:'ordax-12345678',displayName:'OrdaX inicial'};},
   async rename(){return this.getSnapshot();},
 };
 const readyWizard=mountFirstRunExperience(root,{...readyCopy.ports,deviceProfile:readyProfile});
 await reachAccount();await click('account-local');await click('next');await click('next');await click('next');
 const readyNameField=document.querySelector('[data-first-run-device-name]');
 checks.readyDeviceNameLabelReadsOptional=
   document.querySelector('.ordax-first-run')?.dataset.firstRunStep==='ready'
   && readyNameField?.closest('label')?.querySelector('span')?.textContent==='Nome do dispositivo (opcional)';
 checks.readyTermsSummaryReadsReadTerms=
   document.querySelector('.ordax-first-run-terms-document summary')?.textContent==='Ler os termos do sistema';
 checks.readyEmblemShowsCheck=
   document.querySelector('.ordax-first-run-ready-emblem')?.textContent==='✓'
   && document.querySelector('.ordax-first-run-ready-emblem')?.getAttribute('aria-hidden')==='true';
 readyWizard.destroy();

 // The ready review's terms section must label itself and the dialog: the
 // section's aria-labelledby, its title, the document's section texts and
 // the overlay role are static copy/wiring no other block reads.
 const termsCopy=await fixture();
 const termsProfile={
   schema:'ordax.device-profile-port/1',
   getSnapshot(){return {schema:'ordax.device-profile/1',devicePublicId:'ordax-12345678',displayName:'OrdaX inicial'};},
   async rename(){return this.getSnapshot();},
 };
 const termsWizard=mountFirstRunExperience(root,{...termsCopy.ports,deviceProfile:termsProfile});
 await reachAccount();await click('account-local');await click('next');await click('next');await click('next');
 const termsSection=document.querySelector('.ordax-first-run-system-terms');
 checks.termsSectionLabelledBy=
   document.querySelector('.ordax-first-run')?.dataset.firstRunStep==='ready'
   && document.querySelector('.ordax-first-run')?.getAttribute('aria-labelledby')==='ordax-first-run-title'
   && termsSection?.getAttribute('aria-labelledby')==='ordax-system-terms-title'
   && document.querySelector('#ordax-system-terms-title')?.textContent==='Termos de Uso do OrdaX OS';
 checks.termsDocumentSectionTexts=
   [...document.querySelectorAll('.ordax-first-run-terms-document h2 + p')].map((item)=>item.textContent).join('|')==='Os Termos de Uso do OrdaX OS ainda estão sendo elaborados. Este texto provisório permite avaliar o fluxo de primeiro uso e será substituído pela versão definitiva.|Este aceite se refere ao OrdaX OS neste dispositivo e é separado dos documentos da Conta OrdaX. Você pode usar o sistema com ou sem conta.|As opções de Memória, privacidade e permissões continuam disponíveis em Ajustes e nos recursos correspondentes. Marcar esta caixa não altera essas opções nem ativa sincronização ou serviços pagos.';
 checks.overlayRoleIsDialog=
   document.querySelector('.ordax-first-run')?.getAttribute('role')==='dialog';
 termsWizard.destroy();


 // U7: deviceNameDraft is never cleared by go() (only close() clears it,
 // first-run.mjs:291-295) — but no check ever typed a name on ready, went
 // back to aura and returned re-reading the field. On Desktop, with the
 // lane3-21 profile-port pattern (own names, no dependency on its patch),
 // the draft must survive the round trip.
 const desktopU7Named=await fixture();
 let desktopU7CurrentName='OrdaX inicial', desktopU7RenameCalls=0;
 const desktopU7Profile={
  schema:'ordax.device-profile-port/1',
  getSnapshot(){return {schema:'ordax.device-profile/1',devicePublicId:'ordax-12345678',displayName:desktopU7CurrentName};},
  async rename(name){
   desktopU7RenameCalls++;
   desktopU7CurrentName=name;return this.getSnapshot();
  },
 };
 mountFirstRunExperience(root,{...desktopU7Named.ports,deviceProfile:desktopU7Profile,productMode:'desktop'});
 await click('next');await click('account-local');await click('next');await click('next');await click('next');
 if(document.querySelector('.ordax-first-run')?.dataset.firstRunStep!=='ready')throw Error('Missing desktop ready step');
 const desktopU7NameField=()=>document.querySelector('[data-first-run-device-name]');
 if(!desktopU7NameField())throw Error('Missing desktop device name field');
 desktopU7NameField().value='Meu OrdaX';
 desktopU7NameField().dispatchEvent(new Event('input',{bubbles:true}));
 await click('back');
 if(document.querySelector('.ordax-first-run')?.dataset.firstRunStep!=='aura')throw Error('Back from ready must return to aura');
 await click('next');
 if(document.querySelector('.ordax-first-run')?.dataset.firstRunStep!=='ready')throw Error('Forward from aura must return to ready');
 checks.desktopDeviceNameDraftSurvivesBackFromReady=desktopU7NameField()?.value==='Meu OrdaX';
 await click('finish');
 checks.desktopDeviceNameRoundTripCompletes=desktopU7Named.state.completed && desktopU7CurrentName==='Meu OrdaX'
  && desktopU7RenameCalls===1 && desktopU7Named.writes.length===1;

 // Typing in the device-name field after a rename failure does NOT clear
 // the completion error: onInput only clears the dead deviceNameMessage
 // (first-run.mjs:1801-1804); the error lives in completionError, cleared
 // only by the next finish() (:1569) or go() (:1295, lane2-31).
 // (J3 of lane4-175-reaudit.)
 const renameErrorStaysFixture=await fixture();
 let renameErrorStaysName='OrdaX', renameErrorStaysCalls=0, renameErrorStaysReject=true;
 const renameErrorStaysProfile={
   schema:'ordax.device-profile-port/1',
   getSnapshot(){return {schema:'ordax.device-profile/1',devicePublicId:'ordax-12345678',displayName:renameErrorStaysName};},
   async rename(name){
     renameErrorStaysCalls++;
     if(renameErrorStaysReject)throw Error('owner unavailable');
     renameErrorStaysName=name;return this.getSnapshot();
   }};
 mountFirstRunExperience(root,{...renameErrorStaysFixture.ports,deviceProfile:renameErrorStaysProfile});
 await reachAccount();
 await click('account-local');
 await click('next');await click('next');await click('next');
 if(document.querySelector('.ordax-first-run')?.dataset.firstRunStep!=='ready')throw Error('Missing ready step');
 const renameErrorStaysField=document.querySelector('[data-first-run-device-name]');
 renameErrorStaysField.value='Meu   OrdaX';
 renameErrorStaysField.dispatchEvent(new Event('input',{bubbles:true}));
 await click('finish');
 checks.renameFailureShowsError=document.querySelector('.ordax-first-run-error')?.textContent.includes('nome do dispositivo')===true
  && renameErrorStaysCalls===1 && renameErrorStaysFixture.state.completed===false;
 const renameErrorStaysFieldAgain=document.querySelector('[data-first-run-device-name]');
 renameErrorStaysFieldAgain.value='Meu   OrdaX 2';
 renameErrorStaysFieldAgain.dispatchEvent(new Event('input',{bubbles:true}));
 await delay();
 checks.typingKeepsRenameError=document.querySelector('.ordax-first-run-error')?.textContent.includes('nome do dispositivo')===true
  && renameErrorStaysCalls===1;
 renameErrorStaysReject=false;
 await click('finish');
 checks.renameRetryAfterTypingCompletes=renameErrorStaysFixture.state.completed===true
  && renameErrorStaysCalls===2 && renameErrorStaysName==='Meu OrdaX 2';

 // Native Desktop reuses this wizard, but its review must never claim USB.
 const desktop=await fixture();
 mountFirstRunExperience(root,{...desktop.ports,productMode:'desktop'});
 await click('next');
 checks.desktopSkipsSystemNetworkSetup=
   document.querySelectorAll('.ordax-first-run-steps li').length===6
   && document.querySelector('.ordax-first-run')?.dataset.firstRunStep==='account'
   && !document.querySelector('[data-first-run-action="account-network"]')
   && ![...document.querySelectorAll('.ordax-first-run-steps li')].some((item) => railStepLabel(item)==='Rede')
   && [...document.querySelectorAll('.ordax-first-run-steps li[data-state="done"]')].map((item) => railStepLabel(item)).join(',')==='Idioma';
 await click('account-local');
 checks.desktopSecurityHasNoUSB=!document.querySelector('.ordax-first-run-body')?.textContent.includes('pendrive')
   && document.querySelector('.ordax-first-run-body')?.textContent.includes('OrdaX Desktop');
 await click('next');await click('next');await click('next');
 checks.desktopReviewHasNoUSB=!document.querySelector('.ordax-first-run-body')?.textContent.includes('pendrive')
   && document.querySelector('.ordax-first-run-body')?.textContent.includes('OrdaX Desktop');
 await click('finish');
 checks.desktopUsesSameDurableReceipt=desktop.state.completed && desktop.writes.length===1;
  // AE1: spaces hero + gallery label in en-US on Desktop.
  const desktopAE1=await fixture();
  const desktopAE1Wizard=mountFirstRunExperience(root,{...desktopAE1.ports,productMode:'desktop'});
  const desktopAE1Select=document.querySelector('[data-first-run-locale]');
  if(!desktopAE1Select)throw Error('Missing desktop welcome language selector');
  desktopAE1Select.value='en-US';
  desktopAE1Select.dispatchEvent(new Event('change',{bubbles:true}));
  await delay();
  await click('next');
  if(document.querySelector('.ordax-first-run')?.dataset.firstRunStep!=='account')throw Error('Missing desktop account step');
  await click('account-local');
  await delay();
  await click('next');
  await delay();
  if(document.querySelector('.ordax-first-run')?.dataset.firstRunStep!=='spaces')throw Error('Missing desktop spaces step');
  checks.desktopEnglishSpacesHeroReadsTranslated=document.querySelector('.ordax-first-run-eyebrow')?.textContent.trim()==='Step 4 · Spaces'
    && document.querySelector('#ordax-first-run-title')?.textContent.trim()==='How will you use OrdaX?'
    && document.querySelector('.ordax-first-run-header p')?.textContent.trim()==='Each choice becomes a Space, with its own apps, files and separate Aura memory.';
  checks.desktopEnglishSpacesGalleryLabelReadsTranslated=document.querySelector('.ordax-first-run-spaces')?.getAttribute('aria-label')==='Choose your Spaces';
  desktopAE1Wizard.destroy();
  await delay();

  // AE2: spaces card titles + descriptions in en-US on Desktop.
  const desktopAE2=await fixture();
  const desktopAE2Wizard=mountFirstRunExperience(root,{...desktopAE2.ports,productMode:'desktop'});
  const desktopAE2Select=document.querySelector('[data-first-run-locale]');
  if(!desktopAE2Select)throw Error('Missing desktop welcome language selector');
  desktopAE2Select.value='en-US';
  desktopAE2Select.dispatchEvent(new Event('change',{bubbles:true}));
  await delay();
  await click('next');
  if(document.querySelector('.ordax-first-run')?.dataset.firstRunStep!=='account')throw Error('Missing desktop account step');
  await click('account-local');
  await delay();
  await click('next');
  await delay();
  if(document.querySelector('.ordax-first-run')?.dataset.firstRunStep!=='spaces')throw Error('Missing desktop spaces step');
  const desktopAE2Titles=[...document.querySelectorAll('.ordax-first-run-space-card strong')].map((node)=>node.textContent.trim());
  const desktopAE2Descriptions=[...document.querySelectorAll('.ordax-first-run-space-card span:not(.ordax-first-run-space-marker)')].map((node)=>node.textContent.trim());
  checks.desktopEnglishSpacesCardTitlesReadTranslated=desktopAE2Titles.join(',')==='Work,Personal,Creation,Study,Family';
  checks.desktopEnglishSpacesCardDescriptionsReadTranslated=desktopAE2Descriptions.join(' || ')==="Clients, projects and the Forge. || Photos, music and home. || Design, photography and sound. || Courses, reading and notes. || Shared with whoever you invite.";
  desktopAE2Wizard.destroy();
  await delay();

  // AE3: spaces voice prompt in en-US + describe button stays disabled on Desktop.
  // The button label and title stay in pt-BR in en-US (report-only, PF5 class);
  // only the translated prompt and the disabled state are asserted here.
  const desktopAE3=await fixture();
  const desktopAE3Wizard=mountFirstRunExperience(root,{...desktopAE3.ports,productMode:'desktop'});
  const desktopAE3Select=document.querySelector('[data-first-run-locale]');
  if(!desktopAE3Select)throw Error('Missing desktop welcome language selector');
  desktopAE3Select.value='en-US';
  desktopAE3Select.dispatchEvent(new Event('change',{bubbles:true}));
  await delay();
  await click('next');
  if(document.querySelector('.ordax-first-run')?.dataset.firstRunStep!=='account')throw Error('Missing desktop account step');
  await click('account-local');
  await delay();
  await click('next');
  await delay();
  if(document.querySelector('.ordax-first-run')?.dataset.firstRunStep!=='spaces')throw Error('Missing desktop spaces step');
  checks.desktopEnglishSpacesVoicePromptReadsTranslated=document.querySelector('.ordax-first-run-spaces-prompt p')?.textContent.trim()==='Prefer to describe it? Voice input is not available in this journey yet.';
  checks.desktopEnglishSpacesDescribeStaysDisabled=get('spaces-describe')!==null && get('spaces-describe').disabled===true;
  desktopAE3Wizard.destroy();
  await delay();

  // AE4: aura hero + example label in en-US on Desktop.
  // Only the "Try:" label is asserted; the example command itself stays in
  // pt-BR (PF4, report-only, already known from lane2-122).
  const desktopAE4=await fixture();
  const desktopAE4Wizard=mountFirstRunExperience(root,{...desktopAE4.ports,productMode:'desktop'});
  const desktopAE4Select=document.querySelector('[data-first-run-locale]');
  if(!desktopAE4Select)throw Error('Missing desktop welcome language selector');
  desktopAE4Select.value='en-US';
  desktopAE4Select.dispatchEvent(new Event('change',{bubbles:true}));
  await delay();
  await click('next');
  if(document.querySelector('.ordax-first-run')?.dataset.firstRunStep!=='account')throw Error('Missing desktop account step');
  await click('account-local');
  await delay();
  await click('next');
  await delay();
  if(document.querySelector('.ordax-first-run')?.dataset.firstRunStep!=='spaces')throw Error('Missing desktop spaces step');
  await click('next');
  await delay();
  if(document.querySelector('.ordax-first-run')?.dataset.firstRunStep!=='aura')throw Error('Missing desktop aura step');
  checks.desktopEnglishAuraHeroReadsTranslated=document.querySelector('.ordax-first-run-eyebrow')?.textContent.trim()==='Step 5 · Aura and privacy'
    && document.querySelector('#ordax-first-run-title')?.textContent.trim()==='This is Aura.'
    && document.querySelector('.ordax-first-run-header p')?.textContent.trim()==='She summarizes, searches, organizes and acts for you inside OrdaX. You decide how far she goes.';
  checks.desktopEnglishAuraExampleLabelReadsTranslated=document.querySelector('.ordax-first-run-aura-example')?.textContent.includes('Try:');
  desktopAE4Wizard.destroy();
  await delay();

  // AE5: aura rows in en-US on Desktop (titles, details, fixed rows, draft
  // note, toggle aria-labels).
  const desktopAE5=await fixture();
  const desktopAE5Wizard=mountFirstRunExperience(root,{...desktopAE5.ports,productMode:'desktop'});
  const desktopAE5Select=document.querySelector('[data-first-run-locale]');
  if(!desktopAE5Select)throw Error('Missing desktop welcome language selector');
  desktopAE5Select.value='en-US';
  desktopAE5Select.dispatchEvent(new Event('change',{bubbles:true}));
  await delay();
  await click('next');
  if(document.querySelector('.ordax-first-run')?.dataset.firstRunStep!=='account')throw Error('Missing desktop account step');
  await click('account-local');
  await delay();
  await click('next');
  await delay();
  if(document.querySelector('.ordax-first-run')?.dataset.firstRunStep!=='spaces')throw Error('Missing desktop spaces step');
  await click('next');
  await delay();
  if(document.querySelector('.ordax-first-run')?.dataset.firstRunStep!=='aura')throw Error('Missing desktop aura step');
  const desktopAE5Rows=[...document.querySelectorAll('.ordax-first-run-aura-row')];
  const desktopAE5Titles=desktopAE5Rows.map((row)=>row.querySelector('strong')?.textContent.trim());
  const desktopAE5Details=desktopAE5Rows.map((row)=>row.querySelector('p')?.textContent.trim());
  checks.desktopEnglishAuraRowTitlesReadTranslated=desktopAE5Titles.join(',')==='Process on this device,Separate memory per Space,Read files you open,Summarize notifications,Use the internet to answer,Send something outward';
  checks.desktopEnglishAuraRowDetailsReadTranslated=desktopAE5Details.join(' || ')==="Whenever possible, nothing leaves your machine. || What she learns in Work doesn't show up in Personal. || Other files always ask for permission. || Groups what can wait. || Shows the sources for each answer. || Messages, purchases and shipments always ask you first.";
  checks.desktopEnglishAuraFixedRowsReadAlways=[...document.querySelectorAll('.ordax-first-run-aura-fixed')].map((node)=>node.textContent.trim()).join(',')==='always,always';
  checks.desktopEnglishAuraDraftNoteReadsTranslated=document.querySelector('.ordax-first-run-aura-draft-note')?.textContent.trim()==='These options are a preview of this journey. They do not grant access or change system permissions.';
  checks.desktopEnglishAuraToggleLabelsMatchTitles=[...document.querySelectorAll('[data-aura-setting]')].map((toggle)=>toggle.getAttribute('aria-label')).join(',')==='Process on this device,Read files you open,Summarize notifications,Use the internet to answer';
  desktopAE5Wizard.destroy();
  await delay();

  // AE6: singular count + singular primary in en-US on Desktop.
  const desktopAE6=await fixture();
  const desktopAE6Wizard=mountFirstRunExperience(root,{...desktopAE6.ports,productMode:'desktop'});
  const desktopAE6Select=document.querySelector('[data-first-run-locale]');
  if(!desktopAE6Select)throw Error('Missing desktop welcome language selector');
  desktopAE6Select.value='en-US';
  desktopAE6Select.dispatchEvent(new Event('change',{bubbles:true}));
  await delay();
  await click('next');
  if(document.querySelector('.ordax-first-run')?.dataset.firstRunStep!=='account')throw Error('Missing desktop account step');
  await click('account-local');
  await delay();
  await click('next');
  await delay();
  if(document.querySelector('.ordax-first-run')?.dataset.firstRunStep!=='spaces')throw Error('Missing desktop spaces step');
  document.querySelector('[data-space-id="work"]').click();await delay();
  document.querySelector('[data-space-id="personal"]').click();await delay();
  checks.desktopEnglishSpacesSingularReadsOneSelected=document.querySelector('.ordax-first-run-spaces-count')?.textContent.trim()==='1 selected'
    && get('next')?.textContent.trim()==='Create 1 Space';
  desktopAE6Wizard.destroy();
  await delay();


 // The secondary account controls were only proved in native mode
 // (item 10). On Desktop the structure differs: with a signed-out
 // session the footer has no account-local (the local choice lives in
 // the body) and the sign-in form comes wrapped in a sign-in section.
 const desktopSignedOut=await fixture({signedOut:true});
 const desktopSignedOutWizard=mountFirstRunExperience(root,{...desktopSignedOut.ports,productMode:'desktop'});
 await click('next');
 if(document.querySelector('.ordax-first-run')?.dataset.firstRunStep!=='account')throw Error('Missing desktop account step');
 const desktopPasswordField=()=>document.querySelector('[data-first-run-identity-password]');
 checks.desktopSignedOutAccountHasBodyLocalChoice=document.querySelector('.ordax-first-run-footer [data-first-run-action="account-local"]')===null
  && document.querySelector('.ordax-first-run-local-choice [data-first-run-action="account-local"]')?.textContent.trim()==='Continuar sem conta'
  && document.querySelector('.ordax-first-run-sign-in-heading')?.textContent.trim()==='Entrar com a Conta OrdaX';
 if(!desktopPasswordField())throw Error('Missing desktop sign-in password field');
 checks.desktopAccountPasswordTogglesVisibility=desktopPasswordField().type==='password'
  && get('account-password')?.getAttribute('aria-pressed')==='false';
 await click('account-password');
 checks.desktopAccountPasswordTogglesVisibility=checks.desktopAccountPasswordTogglesVisibility
  && desktopPasswordField().type==='text'
  && get('account-password')?.getAttribute('aria-pressed')==='true';
 await click('account-password');
 checks.desktopAccountPasswordTogglesVisibility=checks.desktopAccountPasswordTogglesVisibility
  && desktopPasswordField().type==='password'
  && get('account-password')?.getAttribute('aria-pressed')==='false';
 desktopSignedOutWizard.destroy();

 const desktopAccountSwitch=await fixture({identity:true});
 const desktopAccountSwitchWizard=mountFirstRunExperience(root,{...desktopAccountSwitch.ports,productMode:'desktop'});
 await click('next');
 if(document.querySelector('.ordax-first-run')?.dataset.firstRunStep!=='account')throw Error('Missing desktop account step');
 checks.desktopSignedInFooterHasAccountLocal=document.querySelector('.ordax-first-run-footer [data-first-run-action="account-local"]')?.textContent.trim()==='Sair e continuar sem conta'
  && get('account-switch')?.textContent.trim()==='Usar outra conta';
 await click('account-switch');
 checks.desktopAccountSwitchReturnsToLocalAccount=document.querySelector('.ordax-first-run')?.dataset.firstRunStep==='account'
  && document.querySelector('.ordax-first-run-footer [data-first-run-action="account-local"]')===null
  && document.querySelector('.ordax-first-run-local-choice [data-first-run-action="account-local"]')?.textContent.trim()==='Continuar sem conta'
  && get('account-switch')===null
  && !desktopAccountSwitch.state.completed && desktopAccountSwitch.writes.length===0;
 if(!get('account-refresh'))throw Error('Missing desktop account refresh');
 await click('account-refresh');
 checks.desktopAccountRefreshKeepsAccountStep=document.querySelector('.ordax-first-run')?.dataset.firstRunStep==='account'
  && !!get('account-local') && !!get('account-refresh');
 desktopAccountSwitchWizard.destroy();

 // AA1: the Desktop journey filters the network step, so a
 // network-management port must never be touched — even when one is
 // provided. The main fixture never passes a port at all, so this block
 // mounts Desktop with a valid counting port (schema
 // ordax.network-management/1, all six methods, same snapshot shape as
 // lane4-90) and walks the whole journey. The mount itself validates
 // the port, so zero calls afterwards proves the journey never reaches
 // for it — not that the port was rejected.
 const desktopNoNetworkCalls={status:0,scan:0,connect:0,disconnect:0,forget:0,reconnect:0};
 const desktopNoNetworkSnapshot=()=>({wifiInterface:'wlan0',currentSsid:null,savedSsid:null,networks:[]});
 const desktopNoNetworkPort={
  schema:'ordax.network-management/1',
  async status(){desktopNoNetworkCalls.status+=1;return desktopNoNetworkSnapshot();},
  async scan(){desktopNoNetworkCalls.scan+=1;return desktopNoNetworkSnapshot();},
  async connect(){desktopNoNetworkCalls.connect+=1;return desktopNoNetworkSnapshot();},
  async disconnect(){desktopNoNetworkCalls.disconnect+=1;return desktopNoNetworkSnapshot();},
  async forget(){desktopNoNetworkCalls.forget+=1;return desktopNoNetworkSnapshot();},
  async reconnect(){desktopNoNetworkCalls.reconnect+=1;return desktopNoNetworkSnapshot();},
 };
 const desktopNoNetworkFixture=await fixture();
 const desktopNoNetworkWizard=mountFirstRunExperience(root,{...desktopNoNetworkFixture.ports,networkManagement:desktopNoNetworkPort,productMode:'desktop'});
 await click('next');
 if(document.querySelector('.ordax-first-run')?.dataset.firstRunStep!=='account')throw Error('Desktop network-port proof must reach the account step');
 await click('account-local');
 await click('next');await click('next');await click('next');
 if(document.querySelector('.ordax-first-run')?.dataset.firstRunStep!=='ready')throw Error('Desktop network-port proof must reach final review');
 const desktopNoNetworkCallsAreZero=desktopNoNetworkCalls.status===0
  && desktopNoNetworkCalls.scan===0 && desktopNoNetworkCalls.connect===0
  && desktopNoNetworkCalls.disconnect===0 && desktopNoNetworkCalls.forget===0
  && desktopNoNetworkCalls.reconnect===0;
 checks.desktopNetworkPortNeverCalled=desktopNoNetworkCallsAreZero;
 await click('finish');
 checks.desktopNetworkPortNeverCalledAfterFinish=desktopNoNetworkFixture.state.completed
  && desktopNoNetworkFixture.writes.length===1 && desktopNoNetworkCallsAreZero;

 // AA3: the "Continuar offline" primary label only exists on the network
 // step (first-run.mjs:1208), which Desktop never visits — but no Desktop
 // block asserts its absence along the journey. Walk the whole Desktop
 // journey and pin every primary label; none may read "Continuar offline".
 // (The account step has no footer 'next': its primary is the
 // "Continuar sem conta" body action.)
 const desktopAA3=await fixture();
 mountFirstRunExperience(root,{...desktopAA3.ports,productMode:'desktop'});
 const desktopAA3Primary=()=>get('next')?.textContent.trim()
  ?? get('finish')?.textContent.trim()
  ?? get('account-local')?.textContent.trim()
  ?? get('account-sign-in')?.textContent.trim()
  ?? '';
 const desktopAA3Primaries=[];
 const desktopAA3Record=()=>{desktopAA3Primaries.push(desktopAA3Primary());};
 desktopAA3Record();
 await click('next');desktopAA3Record();
 await click('account-local');desktopAA3Record();
 await click('next');desktopAA3Record();
 await click('next');desktopAA3Record();
 await click('next');desktopAA3Record();
 checks.desktopPrimaryNeverReadsContinueOffline=desktopAA3Primaries.join(',')==='Começar,Continuar sem conta,Continuar,Criar 3 Espaços,Continuar,Começar a usar o OrdaX'
  && !desktopAA3Primaries.includes('Continuar offline');
 await click('finish');
 checks.desktopPrimaryNeverReadsContinueOfflineCompletes=desktopAA3.state.completed && desktopAA3.writes.length===1;

 // AA4: renderNetwork only runs when step === "network"
 // (first-run.mjs:1161), which Desktop never visits — but no Desktop
 // block asserts the panel never renders, even with a network port
 // provided. Mount Desktop with a valid counting port (same shape as
 // AA1) and walk the whole journey, watching for the panel and its
 // "Etapa 2 · Rede" hero at every step.
 const desktopAA4Calls={status:0,scan:0,connect:0,disconnect:0,forget:0,reconnect:0};
 const desktopAA4Snapshot=()=>({wifiInterface:'wlan0',currentSsid:null,savedSsid:null,networks:[]});
 const desktopAA4Port={
  schema:'ordax.network-management/1',
  async status(){desktopAA4Calls.status+=1;return desktopAA4Snapshot();},
  async scan(){desktopAA4Calls.scan+=1;return desktopAA4Snapshot();},
  async connect(){desktopAA4Calls.connect+=1;return desktopAA4Snapshot();},
  async disconnect(){desktopAA4Calls.disconnect+=1;return desktopAA4Snapshot();},
  async forget(){desktopAA4Calls.forget+=1;return desktopAA4Snapshot();},
  async reconnect(){desktopAA4Calls.reconnect+=1;return desktopAA4Snapshot();},
 };
 const desktopAA4=await fixture();
 mountFirstRunExperience(root,{...desktopAA4.ports,networkManagement:desktopAA4Port,productMode:'desktop'});
 let desktopAA4PanelEver=!!document.querySelector('.ordax-first-run-network-panel');
 let desktopAA4HeadingEver=(document.querySelector('.ordax-first-run-body')?.textContent ?? '').includes('Etapa 2 · Rede');
 const desktopAA4Record=()=>{
  desktopAA4PanelEver=desktopAA4PanelEver || !!document.querySelector('.ordax-first-run-network-panel');
  desktopAA4HeadingEver=desktopAA4HeadingEver || (document.querySelector('.ordax-first-run-body')?.textContent ?? '').includes('Etapa 2 · Rede');
 };
 await click('next');desktopAA4Record();
 await click('account-local');desktopAA4Record();
 await click('next');desktopAA4Record();
 await click('next');desktopAA4Record();
 await click('next');desktopAA4Record();
 checks.desktopNetworkPanelNeverExists=!desktopAA4PanelEver && !desktopAA4HeadingEver;
 await click('finish');
 checks.desktopNetworkPanelNeverExistsCompletes=desktopAA4.state.completed && desktopAA4.writes.length===1;

 // AC1 (lane3-184): the avatar initial falls back to "O" when the
 // displayName is blank. The signed-in card only ever proved the 'P'
 // of "Proof User" (lane2-10, lane3-109); the `|| "O"` branch in
 // first-run.mjs:754 was never read. The session() publisher is the
 // same pattern lane2-10 uses to publish an e-mail: the subscription
 // re-renders the account step and no account mode has been chosen,
 // so no revoke branch fires.
 const desktopAC1=await fixture({identity:true});
 yield {...checks};
 const desktopAC1Wizard=mountFirstRunExperience(root,{...desktopAC1.ports,productMode:'desktop'});
 await click('next');
 if(document.querySelector('.ordax-first-run')?.dataset.firstRunStep!=='account')throw Error('Missing desktop account step');
 const desktopAC1Avatar=()=>document.querySelector('.ordax-first-run-avatar');
 if(desktopAC1Avatar()?.textContent.trim()!=='P')throw Error('Avatar must start as P for Proof User');
 desktopAC1.session({state:'signed-in',subjectId:'owner-A',displayName:'   '});
 await delay();await delay();
 checks.desktopBlankDisplayNameAvatarFallsBackToO=desktopAC1Avatar()?.textContent.trim()==='O';
 checks.desktopBlankDisplayNameAvatarHiddenFromAssistiveTech=desktopAC1Avatar()?.getAttribute('aria-hidden')==='true';
 desktopAC1Wizard.destroy();

 // AC2 (lane3-184): a failed sign-in clears the password draft and the
 // reveal state, but the e-mail draft survives. runIdentity zeroes
 // identityPasswordDraft and passwordVisible before calling the port
 // (first-run.mjs:1494-1495). On main the fixture signIn always throws
 // when signed-out, so any credentials fail with the catch message.
 // (Mode-switch clearing is lane3-63 and leave-step clearing is
 // lane3-129 — both different handlers; this is the runIdentity one.)
 const desktopAC2=await fixture({signedOut:true});
 const desktopAC2Wizard=mountFirstRunExperience(root,{...desktopAC2.ports,productMode:'desktop'});
 await click('next');
 if(document.querySelector('.ordax-first-run')?.dataset.firstRunStep!=='account')throw Error('Missing desktop account step');
 const desktopAC2EmailField=()=>document.querySelector('[data-first-run-identity-email]');
 const desktopAC2PasswordField=()=>document.querySelector('[data-first-run-identity-password]');
 const desktopAC2Type=(field,value)=>{field.value=value;field.dispatchEvent(new Event('input',{bubbles:true}));};
 const desktopAC2Feedback=()=>document.querySelector('#ordax-first-run-identity-feedback');
 if(!desktopAC2EmailField()||!desktopAC2PasswordField())throw Error('Missing desktop identity fields');
 desktopAC2Type(desktopAC2EmailField(),'prova@ordax.com.br');
 desktopAC2Type(desktopAC2PasswordField(),'senha-errada-1');
 await click('account-password');await delay();
 if(desktopAC2PasswordField().type!=='text'||get('account-password')?.getAttribute('aria-pressed')!=='true')throw Error('Reveal must be on before the failed sign-in');
 await click('account-sign-in');await delay();await delay();
 checks.desktopFailedSignInClearsPasswordDraftKeepsEmail=desktopAC2Feedback()?.textContent.includes('não pôde ser concluída')
  && desktopAC2PasswordField()?.value===''
  && desktopAC2EmailField()?.value==='prova@ordax.com.br'
  && document.querySelector('.ordax-first-run')?.dataset.firstRunStep==='account';
 checks.desktopFailedSignInResetsPasswordReveal=desktopAC2PasswordField()?.type==='password'
  && get('account-password')?.getAttribute('aria-pressed')==='false';
 desktopAC2Wizard.destroy();

 // AC3 (lane3-184): after a failed sign-out the focus moves to
 // "Continuar com esta conta". The runIdentity finally block focuses
 // account-identity while the session is still signed-in
 // (first-run.mjs:1545-1548). Focus after a failed sign-in is lane3-64;
 // focus after a failed sign-out was never proved. The per-mount
 // identityActions override is the lane3-82 pattern: on main the
 // fixture execute('sign-out') always succeeds, so the failure has to
 // come from the override.
 const desktopAC3=await fixture({identity:true});
 const desktopAC3Wizard=mountFirstRunExperience(root,{...desktopAC3.ports,productMode:'desktop',
  identityActions:{schema:'ordax.identity-actions/1',
   getSnapshot:()=>({supportedActions:['sign-out']}),
   subscribe(listener){listener(this.getSnapshot());return ()=>{};},
   async execute(){throw Error('Sign-out unavailable in proof');},
   async refresh(){}}});
 await click('next');
 if(document.querySelector('.ordax-first-run')?.dataset.firstRunStep!=='account')throw Error('Missing desktop account step');
 if(!get('account-switch'))throw Error('Missing desktop account switch');
 await click('account-switch');await delay();await delay();
 checks.desktopFailedSignOutFocusesAccountIdentity=document.activeElement===get('account-identity')
  && document.querySelector('#ordax-first-run-identity-feedback')?.textContent.includes('não pôde ser concluída')
  && document.querySelector('.ordax-first-run')?.dataset.firstRunStep==='account';
 desktopAC3Wizard.destroy();

 // AC4 (lane3-184): the signed-in card omits the e-mail line when the
 // session carries no e-mail (first-run.mjs:765-768). The default
 // fixture session has no e-mail; lane2-10 proves the line appears
 // when one is published — nobody proved its absence in the default
 // state. Same session() publication pattern as lane2-10.
 const desktopAC4=await fixture({identity:true});
 const desktopAC4Wizard=mountFirstRunExperience(root,{...desktopAC4.ports,productMode:'desktop'});
 await click('next');
 if(document.querySelector('.ordax-first-run')?.dataset.firstRunStep!=='account')throw Error('Missing desktop account step');
 const desktopAC4Identity=()=>document.querySelector('.ordax-first-run-account-identity');
 if(desktopAC4Identity()?.querySelector('strong')?.textContent.trim()!=='Proof User')throw Error('Signed-in card must show Proof User');
 checks.desktopSignedInCardOmitsEmailLineWithoutEmail=desktopAC4Identity()?.querySelector('p')===null;
 desktopAC4.session({state:'signed-in',subjectId:'owner-A',displayName:'Proof User',email:'proof@ordax.com.br'});
 await delay();await delay();
 checks.desktopSignedInCardShowsEmailLineWithEmail=[...desktopAC4Identity().querySelectorAll('p')].some((line)=>line.textContent.trim()==='proof@ordax.com.br');
 desktopAC4Wizard.destroy();

 // AD1 (lane3-189): the device name field on ready renders with its
 // editing attributes. The field's disabled state while finishing
 // (lane3-122) and the draft survival (lane3-142) were proved, but
 // type/maxLength/autocomplete (first-run.mjs:1087-1091) were never read.
 const desktopAD1=await fixture();
 let desktopAD1Name='OrdaX inicial';
 const desktopAD1Profile={
  schema:'ordax.device-profile-port/1',
  getSnapshot(){return {schema:'ordax.device-profile/1',devicePublicId:'ordax-12345678',displayName:desktopAD1Name};},
  async rename(name){desktopAD1Name=name;return this.getSnapshot();},
 };
 const desktopAD1Wizard=mountFirstRunExperience(root,{...desktopAD1.ports,deviceProfile:desktopAD1Profile,productMode:'desktop'});
 await click('next');
 await click('account-local');
 await click('next');await click('next');await click('next');
 if(document.querySelector('.ordax-first-run')?.dataset.firstRunStep!=='ready')throw Error('Desktop must reach ready');
 const desktopAD1Field=document.querySelector('[data-first-run-device-name]');
 checks.desktopReadyDeviceNameFieldAttributes=!!desktopAD1Field
  && desktopAD1Field.type==='text'
  && desktopAD1Field.maxLength===120
  && desktopAD1Field.autocomplete==='off'
  && desktopAD1Field.value==='OrdaX inicial';
 await click('finish');
 checks.desktopReadyDeviceNameFieldFlowCompletes=desktopAD1.state.completed && desktopAD1.writes.length===1;
 desktopAD1Wizard.destroy();

 // AD2 (lane3-189): Desktop mirror of lane4-139 (O1) — finish() verifies
 // the identity AFTER all prior awaited work; a subject change that
 // arrives via refresh() only is invisible until that guard. The native
 // branch was proved by lane4-139; no lane 3 patch covers it on Desktop
 // (lane3-52 covers the local-only race, another branch).
 const desktopAD2=await fixture({identity:true});
 let desktopAD2Name='OrdaX inicial', desktopAD2RenameCalls=0;
 const desktopAD2Profile={
  schema:'ordax.device-profile-port/1',
  getSnapshot(){return {schema:'ordax.device-profile/1',devicePublicId:'ordax-12345678',displayName:desktopAD2Name};},
  async rename(name){desktopAD2RenameCalls++;desktopAD2Name=name;return this.getSnapshot();},
 };
 const desktopAD2Wizard=mountFirstRunExperience(root,{...desktopAD2.ports,deviceProfile:desktopAD2Profile,productMode:'desktop'});
 await click('next');
 if(document.querySelector('.ordax-first-run')?.dataset.firstRunStep!=='account')throw Error('Missing desktop account step');
 await click('account-identity');await click('next');await click('next');await click('next');
 if(document.querySelector('.ordax-first-run')?.dataset.firstRunStep!=='ready')throw Error('Desktop must reach ready');
 const desktopAD2Field=document.querySelector('[data-first-run-device-name]');
 if(desktopAD2Field){desktopAD2Field.value='Meu   OrdaX';desktopAD2Field.dispatchEvent(new Event('input',{bubbles:true}));}
 desktopAD2.onRefresh({state:'signed-in',subjectId:'owner-B',displayName:'Other Proof User'});
 await click('finish');await delay();await delay();
 checks.desktopFinishSubjectChangeRevokesToAccount=document.querySelector('.ordax-first-run')?.dataset.firstRunStep==='account'
  && !!get('account-local') && desktopAD2.writes.length===0 && !desktopAD2.state.completed;
 checks.desktopFinishSubjectChangeShowsSessionMessage=document.querySelector('#ordax-first-run-identity-feedback')?.textContent.trim()==='A sessão da Conta OrdaX mudou. Entre novamente ou continue sem conta.';
 checks.desktopFinishSubjectChangeRenameAppliedBeforeRevoke=desktopAD2RenameCalls===1 && desktopAD2Name==='Meu OrdaX';
 desktopAD2Wizard.destroy();

 // AD3 (lane3-189): the ready hero in en-US on Desktop. Lane3-8 proved
 // the subtitle, the receipt rows and the finish label, but never the
 // hero eyebrow/title ("All set" / "All set."). Values from the live
 // render (probe-lane3-189-base.mjs), not from the table alone.
 const desktopAD3=await fixture();
 const desktopAD3Wizard=mountFirstRunExperience(root,{...desktopAD3.ports,productMode:'desktop'});
 const desktopAD3Select=document.querySelector('[data-first-run-locale]');
 if(!desktopAD3Select)throw Error('Missing desktop welcome language selector');
 desktopAD3Select.value='en-US';
 desktopAD3Select.dispatchEvent(new Event('change',{bubbles:true}));
 await delay();
 await click('next');await click('account-local');await click('next');await click('next');await click('next');
 if(document.querySelector('.ordax-first-run')?.dataset.firstRunStep!=='ready')throw Error('Desktop must reach ready');
 checks.desktopEnglishReadyHeroReadsAllSet=document.querySelector('.ordax-first-run-eyebrow')?.textContent.trim()==='All set'
  && document.querySelector('#ordax-first-run-title')?.textContent.trim()==='All set.';
 await click('finish');
 checks.desktopEnglishReadyHeroFlowCompletes=desktopAD3.state.completed && desktopAD3.writes.length===1;
 desktopAD3Wizard.destroy();

 // AD4 (lane3-189): the terms section in en-US on Desktop. Lane3-8
 // covers welcome/account/security/spaces/aura/receipt in English on
 // Desktop, but has no terms check; lanes 3-29/154 pin the version and
 // section texts only in pt-BR. Values from the live render
 // (probe-lane3-189-base.mjs), not from the table alone.
 const desktopAD4=await fixture();
 const desktopAD4Wizard=mountFirstRunExperience(root,{...desktopAD4.ports,productMode:'desktop'});
 const desktopAD4Select=document.querySelector('[data-first-run-locale]');
 if(!desktopAD4Select)throw Error('Missing desktop welcome language selector');
 desktopAD4Select.value='en-US';
 desktopAD4Select.dispatchEvent(new Event('change',{bubbles:true}));
 await delay();
 await click('next');await click('account-local');await click('next');await click('next');await click('next');
 if(document.querySelector('.ordax-first-run')?.dataset.firstRunStep!=='ready')throw Error('Desktop must reach ready');
 checks.desktopEnglishTermsSectionReadsTranslated=document.querySelector('.ordax-first-run-system-terms strong')?.textContent.trim()==='OrdaX OS Terms of Use'
  && document.querySelector('.ordax-first-run-terms-document summary')?.textContent.trim()==='Read the system terms'
  && document.querySelector('.ordax-first-run-terms-version')?.textContent.trim()==='Draft version · document in preparation'
  && document.querySelector('.ordax-first-run-system-terms small')?.textContent.trim()==='draft-2026-10-20';
 checks.desktopEnglishTermsAcceptanceReadsTranslated=document.querySelector('.ordax-first-run-system-terms-choice span')?.textContent.trim()==='I have read and accept the OrdaX OS Terms of Use in this provisional version (optional; it does not block entry).';
 await click('finish');
 checks.desktopEnglishTermsFlowCompletes=desktopAD4.state.completed && desktopAD4.writes.length===1;
 desktopAD4Wizard.destroy();

 // AD5 (lane3-189): the Spaces selection survives a ready round-trip
 // on Desktop. Lane2-121 proved the round-trip only in native mode; on
 // Desktop, lane3-162 selects all five and reads the receipt but never
 // navigates back (0 occurrences of click('back') in its patch). Lanes
 // 3-138/142 proved the ready round-trip for aura toggles and the device
 // name draft — not for the Spaces selection.
 const desktopAD5=await fixture();
 const desktopAD5Wizard=mountFirstRunExperience(root,{...desktopAD5.ports,productMode:'desktop'});
 await click('next');await click('account-local');await click('next');
 if(document.querySelector('.ordax-first-run')?.dataset.firstRunStep!=='spaces')throw Error('Missing desktop spaces step');
 const desktopAD5Count=()=>document.querySelector('.ordax-first-run-spaces-count')?.textContent.trim()??'';
 const desktopAD5Study=()=>document.querySelector('[data-space-id="study"]');
 if(!desktopAD5Study())throw Error('Missing desktop study space card');
 desktopAD5Study().click();await delay();
 if(desktopAD5Count()!=='4 escolhidos')throw Error('Desktop must read 4 chosen spaces');
 await click('next');await click('next');
 if(document.querySelector('.ordax-first-run')?.dataset.firstRunStep!=='ready')throw Error('Desktop must reach ready');
 const desktopAD5Receipt=(term)=>[...document.querySelectorAll('.ordax-first-run-summary dt')].find((item)=>item.textContent.trim()===term)?.nextElementSibling?.textContent.trim()??'';
 const desktopAD5Tiles=()=>[...document.querySelectorAll('.ordax-first-run-ready-space')].map((tile)=>tile.textContent.trim()).join(',');
 checks.desktopSpacesSurviveBackFromReady=desktopAD5Receipt('Espaços')==='4 sugestões escolhidas; ainda não criadas'
  && desktopAD5Tiles()==='Trabalho,Pessoal,Criação,Estudo';
 await click('back');
 if(document.querySelector('.ordax-first-run')?.dataset.firstRunStep!=='aura')throw Error('Back from ready must land on aura');
 await click('back');
 if(document.querySelector('.ordax-first-run')?.dataset.firstRunStep!=='spaces')throw Error('Back from aura must land on spaces');
 checks.desktopSpacesSelectionKeptAfterReadyRoundTrip=desktopAD5Count()==='4 escolhidos'
  && desktopAD5Study()?.getAttribute('aria-pressed')==='true';
 await click('next');await click('next');
 if(document.querySelector('.ordax-first-run')?.dataset.firstRunStep!=='ready')throw Error('Desktop must reach ready again');
 checks.desktopSpacesReceiptKeptAfterReadyRoundTrip=desktopAD5Receipt('Espaços')==='4 sugestões escolhidas; ainda não criadas'
  && desktopAD5Tiles()==='Trabalho,Pessoal,Criação,Estudo';
 await click('finish');
 checks.desktopSpacesRoundTripFlowCompletes=desktopAD5.state.completed && desktopAD5.writes.length===1;
 desktopAD5Wizard.destroy();

 // AF1 (lane3-202): the signed-out account form in en-US on Desktop.
 // Lane3-8 proved the hero detail only coarsely (one includes); the hero
 // eyebrow/title, the sign-in heading, the field labels, the reveal, the
 // mode toggle and the footer primary were never read in English on
 // Desktop (native mirror: lane2-140, pending). Values probed live
 // (probe-lane3-202): heading "Sign in with OrdaX Account" (no "your"),
 // toggle back "I have an account" (no "already").
 const desktopAF1=await fixture({signedOut:true,workingCredentials:true,registerAction:true,localSession:true});
 const desktopAF1Wizard=mountFirstRunExperience(root,{...desktopAF1.ports,productMode:'desktop'});
 const desktopAF1Locale=document.querySelector('[data-first-run-locale]');
 if(!desktopAF1Locale)throw Error('Missing welcome language selector');
 desktopAF1Locale.value='en-US';
 desktopAF1Locale.dispatchEvent(new Event('change',{bubbles:true}));
 await delay();
 await click('next');
 if(document.querySelector('.ordax-first-run')?.dataset.firstRunStep!=='account')throw Error('Desktop must reach account');
 const desktopAF1Email=document.querySelector('[data-first-run-identity-email]');
 const desktopAF1Password=document.querySelector('[data-first-run-identity-password]');
 const desktopAF1Reveal=document.querySelector('[data-first-run-action="account-password"]');
 checks.desktopEnglishAccountFormReadsTranslated=!!desktopAF1Email && !!desktopAF1Password
  && document.querySelector('.ordax-first-run-eyebrow')?.textContent.trim()==='Step 2 · Account'
  && document.querySelector('#ordax-first-run-title')?.textContent.trim()==='Your OrdaX, everywhere.'
  && document.querySelector('.ordax-first-run-sign-in-heading')?.textContent.trim()==='Sign in with OrdaX Account'
  && desktopAF1Email.closest('label')?.querySelector('span')?.textContent.trim()==='Email'
  && document.querySelector('.ordax-first-run-credentials label[for="ordax-first-run-password"]')?.textContent.trim()==='Password'
  && desktopAF1Reveal?.textContent.trim()==='Show'
  && desktopAF1Reveal?.getAttribute('aria-label')==='Show password'
  && get('account-mode')?.textContent.trim()==='Create account'
  && get('account-sign-in')?.textContent.trim()==='Sign in';
 await click('account-mode');await delay();
 checks.desktopEnglishAccountModeTogglesBack=get('account-mode')?.textContent.trim()==='I have an account'
  && document.querySelector('.ordax-first-run-sign-in-heading')?.textContent.trim()==='Create account'
  && get('account-register')?.textContent.trim()==='Create account'
  && get('account-register')?.disabled===true;
 await click('account-local');
 await click('next');await click('next');await click('next');
 await click('finish');
 checks.desktopEnglishAccountFormFlowCompletes=desktopAF1.state.completed && desktopAF1.writes.length===1;
 desktopAF1Wizard.destroy();

 // AF2 (lane3-202): the local-use choice and the terms details in en-US
 // on Desktop. The local button ("Continue without an account") was
 // already pinned by lane3-8, but the section aria-label, the strong
 // label, the paragraph and the documents details were never read in
 // English on Desktop. Values probed live (probe-lane3-202).
 const desktopAF2=await fixture({signedOut:true,workingCredentials:true,registerAction:true,localSession:true});
 const desktopAF2Wizard=mountFirstRunExperience(root,{...desktopAF2.ports,productMode:'desktop'});
 const desktopAF2Locale=document.querySelector('[data-first-run-locale]');
 if(!desktopAF2Locale)throw Error('Missing welcome language selector');
 desktopAF2Locale.value='en-US';
 desktopAF2Locale.dispatchEvent(new Event('change',{bubbles:true}));
 await delay();
 await click('next');
 if(document.querySelector('.ordax-first-run')?.dataset.firstRunStep!=='account')throw Error('Desktop must reach account');
 checks.desktopEnglishAccountLocalChoiceReadsTranslated=document.querySelector('.ordax-first-run-local-choice')?.getAttribute('aria-label')==='Use without an account'
  && document.querySelector('.ordax-first-run-local-copy strong')?.textContent.trim()==='Use without an account'
  && document.querySelector('.ordax-first-run-local-copy p')?.textContent.trim()==='Start now. Connect your account later in Settings.';
 checks.desktopEnglishAccountTermsReadsTranslated=document.querySelector('.ordax-first-run-account-documents summary')?.textContent.trim()==='Terms and privacy'
  && [...document.querySelectorAll('.ordax-first-run-account-documents a')].map((link)=>link.textContent.trim()).join(',')==='Terms,Privacy';
 await click('account-local');
 await click('next');await click('next');await click('next');
 await click('finish');
 checks.desktopEnglishAccountLocalChoiceFlowCompletes=desktopAF2.state.completed && desktopAF2.writes.length===1;
 desktopAF2Wizard.destroy();

 // AF3 (lane3-202): the signed-in account card in en-US on Desktop.
 // Lane3-8 proved the account step in English only coarsely (one
 // includes of the signed-out hero detail); the connected card, the
 // management link, the help text and the actions were never read in
 // English on Desktop (native mirror: lane2-141, pending). Values
 // probed live (probe-lane3-202). The email line was proved in pt-BR
 // by lane3-188; this task is the English copy only.
 const desktopAF3=await fixture({identity:true,localSession:true});
 const desktopAF3Wizard=mountFirstRunExperience(root,{...desktopAF3.ports,productMode:'desktop'});
 const desktopAF3Locale=document.querySelector('[data-first-run-locale]');
 if(!desktopAF3Locale)throw Error('Missing welcome language selector');
 desktopAF3Locale.value='en-US';
 desktopAF3Locale.dispatchEvent(new Event('change',{bubbles:true}));
 await delay();
 await click('next');
 if(document.querySelector('.ordax-first-run')?.dataset.firstRunStep!=='account')throw Error('Desktop must reach account');
 checks.desktopEnglishAccountCardReadsTranslated=document.querySelector('.ordax-first-run-account-panel h2')?.textContent.trim()==='Account connected'
  && document.querySelector('.ordax-first-run-connected')?.textContent.trim()==='Account connected'
  && document.querySelector('.ordax-first-run-account-link')?.textContent.trim()==='Open My Account on the Web'
  && document.querySelector('.ordax-first-run-account-link')?.getAttribute('href')==='https://ordax.com.br/conta/'
  && document.querySelector('.ordax-first-run-account-help')?.textContent.trim()==='Your account has been identified. You can now set up local protection and review your choices.'
  && document.querySelector('.ordax-first-run-avatar')?.textContent.trim()==='P';
 checks.desktopEnglishAccountCardActionsTranslate=get('account-switch')?.textContent.trim()==='Use another account'
  && get('account-identity')?.textContent.trim()==='Continue with this account';
 await click('account-identity');
 await click('next');await click('next');await click('next');
 await click('finish');
 checks.desktopEnglishAccountCardFlowCompletes=desktopAF3.state.completed && desktopAF3.writes.length===1;
 desktopAF3Wizard.destroy();

 // AF4 (lane3-202): the security hero and form in en-US on Desktop.
 // AB6 proved the panel title and the notes; the hero (eyebrow/title/
 // detail), the field labels/placeholders and the Desktop-only help were
 // never read in English on Desktop (native mirror: lane2-134, pending).
 // The PIN labels ("Crie o PIN"/"Confirme o PIN") do NOT translate in
 // any locale — no catalog entries (probe-lane3-202) — so this task
 // pins the password-method labels (which translate) and the
 // placeholders of both methods (which translate), and reports the PIN
 // labels as PF5, not pinned.
 // Local readers: the scenario's secretField/confirmField/typeSecret are
 // declared after this anchor (TDZ — lane1-27 class), so this block uses
 // its own desktopAF4* readers.
 const desktopAF4SecretField=()=>document.querySelector('[data-first-run-local-session-secret]');
 const desktopAF4ConfirmField=()=>document.querySelector('[data-first-run-local-session-confirm]');
 const desktopAF4TypeSecret=(field,value)=>{field.value=value;field.dispatchEvent(new Event('input',{bubbles:true}));};
 const desktopAF4=await fixture({localSession:true});
 const desktopAF4Wizard=mountFirstRunExperience(root,{...desktopAF4.ports,productMode:'desktop'});
 const desktopAF4Locale=document.querySelector('[data-first-run-locale]');
 if(!desktopAF4Locale)throw Error('Missing welcome language selector');
 desktopAF4Locale.value='en-US';
 desktopAF4Locale.dispatchEvent(new Event('change',{bubbles:true}));
 await delay();
 await click('next');
 await click('account-local');
 if(document.querySelector('.ordax-first-run')?.dataset.firstRunStep!=='security')throw Error('Desktop must reach security');
 checks.desktopEnglishSecurityHeroReadsTranslated=document.querySelector('.ordax-first-run-eyebrow')?.textContent.trim()==='Step 3 · Protection'
  && document.querySelector('#ordax-first-run-title')?.textContent.trim()==='Only you can get in.'
  && document.querySelector('.ordax-first-run-header p')?.textContent.trim()==="Use a local PIN or password to protect access to OrdaX Desktop. This does not encrypt the computer's files.";
 checks.desktopEnglishSecurityPinFormReadsTranslated=desktopAF4SecretField()?.getAttribute('placeholder')==='6 digits'
  && desktopAF4ConfirmField()?.getAttribute('placeholder')==='Repeat the 6 digits'
  && document.querySelector('.ordax-first-run-security-help')?.textContent.trim()==='Optional: set up protection now or later in Settings.'
  && get('next')?.textContent.trim()==='Continue';
 desktopAF4TypeSecret(desktopAF4SecretField(),'123456');
 desktopAF4TypeSecret(desktopAF4ConfirmField(),'123456');
 await click('next');await click('next');await click('next');
 await click('finish');
 checks.desktopEnglishSecurityFormFlowCompletes=desktopAF4.state.completed && desktopAF4.writes.length===1;
 desktopAF4Wizard.destroy();
 // Second mount, password method: the form re-renders on method switch,
 // so every node is re-queried after the click (stale-node trap, PF1 class).
 yield {...checks};
 const desktopAF4Pass=await fixture({localSession:true});
 const desktopAF4PassWizard=mountFirstRunExperience(root,{...desktopAF4Pass.ports,productMode:'desktop'});
 const desktopAF4PassLocale=document.querySelector('[data-first-run-locale]');
 desktopAF4PassLocale.value='en-US';
 desktopAF4PassLocale.dispatchEvent(new Event('change',{bubbles:true}));
 await delay();
 await click('next');
 await click('account-local');
 document.querySelector('[data-security-method="password"]').click();
 await delay();
 checks.desktopEnglishSecurityPasswordFormReadsTranslated=desktopAF4SecretField()?.closest('label')?.querySelector('span')?.textContent.trim()==='Create the password'
  && desktopAF4ConfirmField()?.closest('label')?.querySelector('span')?.textContent.trim()==='Confirm the password'
  && desktopAF4SecretField()?.getAttribute('placeholder')==='Minimum of 6 characters'
  && desktopAF4ConfirmField()?.getAttribute('placeholder')==='Repeat the password';
 desktopAF4PassWizard.destroy();

 // AF5 (lane3-202): the security panels in en-US on Desktop — the
 // unavailable panel (no local-session port) and the configured panel
 // (credential already configured). Both were proved only in the native
 // mode (lane2-136, pending); on Desktop only the form panels were
 // covered (AB6). Values probed live (probe-lane3-202).
 const desktopAF5NoPort=await fixture();
 const desktopAF5NoPortWizard=mountFirstRunExperience(root,{...desktopAF5NoPort.ports,productMode:'desktop'});
 const desktopAF5NoPortLocale=document.querySelector('[data-first-run-locale]');
 if(!desktopAF5NoPortLocale)throw Error('Missing welcome language selector');
 desktopAF5NoPortLocale.value='en-US';
 desktopAF5NoPortLocale.dispatchEvent(new Event('change',{bubbles:true}));
 await delay();
 await click('next');
 await click('account-local');
 if(document.querySelector('.ordax-first-run')?.dataset.firstRunStep!=='security')throw Error('Desktop must reach security');
 checks.desktopEnglishSecurityUnavailableReadsTranslated=document.querySelector('.ordax-first-run-availability strong')?.textContent.trim()==='Local security'
  && document.querySelector('.ordax-first-run-availability p')?.textContent.trim()==='Local lock is unavailable in this session. Continuing will not create a PIN or password.';
 await click('next');await click('next');await click('next');
 await click('finish');
 checks.desktopEnglishSecurityUnavailableFlowCompletes=desktopAF5NoPort.state.completed && desktopAF5NoPort.writes.length===1;
 desktopAF5NoPortWizard.destroy();
 const desktopAF5Configured=await fixture({localSession:true,localSessionStartsConfigured:true});
 const desktopAF5ConfiguredWizard=mountFirstRunExperience(root,{...desktopAF5Configured.ports,productMode:'desktop'});
 const desktopAF5ConfiguredLocale=document.querySelector('[data-first-run-locale]');
 desktopAF5ConfiguredLocale.value='en-US';
 desktopAF5ConfiguredLocale.dispatchEvent(new Event('change',{bubbles:true}));
 await delay();
 await click('next');
 await click('account-local');
 if(document.querySelector('.ordax-first-run')?.dataset.firstRunStep!=='security')throw Error('Desktop must reach security');
 checks.desktopEnglishSecurityConfiguredReadsTranslated=document.querySelector('.ordax-first-run-account strong')?.textContent.trim()==='Local lock configured'
  && document.querySelector('.ordax-first-run-account p')?.textContent.trim()==='On the next start, use your local PIN or password to unlock OrdaX.'
  && ['pin','password','phone'].every((method)=>document.querySelector('[data-security-method="'+method+'"]')?.disabled===true)
  && !document.querySelector('[data-first-run-local-session-secret]');
 desktopAF5ConfiguredWizard.destroy();

 // AF6 (lane3-202): the ready receipt, preview, device-name label and
 // primary in en-US on Desktop. Lane3-8 pinned only the Language value
 // of the receipt; the other six values, the "Your Spaces" preview
 // title, the device-name label and the Desktop primary ("Start using
 // OrdaX" — not "Enter OrdaX", which is the USB label) were never read
 // in English on Desktop (native mirrors: lane2-138, lane2-142,
 // pending). Values probed live (probe-lane3-202). The device-name
 // field only renders with a deviceProfile port (pattern of the `named`
 // block); without it the label check would read null.
 // Local receipt reader: the scenario's receiptValue is declared after
 // this anchor (TDZ — lane1-27 class), so this block uses its own.
 const desktopAF6Receipt=(term)=>[...document.querySelectorAll('.ordax-first-run-summary dt')].find((item)=>item.textContent.trim()===term)?.nextElementSibling?.textContent.trim()??'';
 const desktopAF6=await fixture({localSession:true});
 let desktopAF6Name='OrdaX inicial';
 const desktopAF6Profile={
  schema:'ordax.device-profile-port/1',
  getSnapshot(){return {schema:'ordax.device-profile/1',devicePublicId:'ordax-12345678',displayName:desktopAF6Name};},
  async rename(name){desktopAF6Name=name;return this.getSnapshot();},
 };
 const desktopAF6Wizard=mountFirstRunExperience(root,{...desktopAF6.ports,deviceProfile:desktopAF6Profile,productMode:'desktop'});
 const desktopAF6Locale=document.querySelector('[data-first-run-locale]');
 if(!desktopAF6Locale)throw Error('Missing welcome language selector');
 desktopAF6Locale.value='en-US';
 desktopAF6Locale.dispatchEvent(new Event('change',{bubbles:true}));
 await delay();
 await click('next');
 await click('account-local');
 await click('next');await click('next');await click('next');
 if(document.querySelector('.ordax-first-run')?.dataset.firstRunStep!=='ready')throw Error('Desktop must reach ready');
 checks.desktopEnglishReadyReceiptReadsTranslated=desktopAF6Receipt('Language')==='English (United States)'
  && desktopAF6Receipt('Time zone')===Intl.DateTimeFormat().resolvedOptions().timeZone
  && desktopAF6Receipt('Lock')==='Not configured'
  && desktopAF6Receipt('Account')==='Local only'
  && desktopAF6Receipt('Spaces')==='3 suggestions selected; not created yet'
  && desktopAF6Receipt('Aura')==='Preview of preferences; permissions unchanged'
  && desktopAF6Receipt('Run mode')==='OrdaX Desktop';
 checks.desktopEnglishReadyPreviewReadsTranslated=document.querySelector('.ordax-first-run-ready-spaces-title')?.textContent.trim()==='Your Spaces'
  && document.querySelector('[data-first-run-device-name]')?.closest('label')?.querySelector('span')?.textContent.trim()==='Device name (optional)'
  && get('finish')?.textContent.trim()==='Start using OrdaX'
  && get('back')?.textContent.trim()==='Back';
 await click('finish');
 checks.desktopEnglishReadyFlowCompletes=desktopAF6.state.completed && desktopAF6.writes.length===1;
 desktopAF6Wizard.destroy();

 // AG1a (lane3-209): rail states on Desktop at welcome. Only security
 // (lane3-180) and ready (lane3-174) had state coverage on Desktop; the
 // account step only marks the current item (main). Native mirror: lane4-144 (Q1).
 const desktopAG1a=await fixture();
 const desktopAG1aWizard=mountFirstRunExperience(root,{...desktopAG1a.ports,productMode:'desktop'});
 const desktopAG1aRailStates=()=>[...document.querySelectorAll('.ordax-first-run-steps li')].map((item)=>railStepLabel(item)+':'+item.dataset.state).join(',');
 const desktopAG1aRailCurrent=()=>document.querySelector('.ordax-first-run-steps li[aria-current="step"]')?.textContent.trim() ?? '';
 checks.desktopRailStatesAtWelcome=desktopAG1aRailStates()==='Idioma:current,Conta:pending,Proteção:pending,Espaços:pending,Aura:pending,Pronto:pending'
  && desktopAG1aRailCurrent()==='Idioma'
  && document.querySelectorAll('.ordax-first-run-steps li[data-state="done"]').length===0;
 desktopAG1aWizard.destroy();

 // AG1b (lane3-209): rail states on Desktop at spaces. Only security
 // (lane3-180) and ready (lane3-174) had state coverage on Desktop; the
 // account step only marks the current item (main). Native mirror: lane4-147 (Q4).
 const desktopAG1b=await fixture();
 const desktopAG1bWizard=mountFirstRunExperience(root,{...desktopAG1b.ports,productMode:'desktop'});
 await click('next');await click('account-local');await click('next');
 if(document.querySelector('.ordax-first-run')?.dataset.firstRunStep!=='spaces')throw Error('Missing desktop spaces step');
 const desktopAG1bRailStates=()=>[...document.querySelectorAll('.ordax-first-run-steps li')].map((item)=>railStepLabel(item)+':'+item.dataset.state).join(',');
 const desktopAG1bRailCurrent=()=>document.querySelector('.ordax-first-run-steps li[aria-current="step"]')?.textContent.trim() ?? '';
 checks.desktopRailStatesAtSpaces=desktopAG1bRailStates()==='Idioma:done,Conta:done,Proteção:done,Espaços:current,Aura:pending,Pronto:pending'
  && document.querySelector('.ordax-first-run-steps li[data-state="done"] .ordax-first-run-sr-only')?.textContent===' — Concluído'
  && desktopAG1bRailCurrent()==='Espaços'
  && document.querySelectorAll('.ordax-first-run-steps li[data-state="done"]').length===3;
 desktopAG1bWizard.destroy();

 // AG1c (lane3-209): rail states on Desktop at aura. Only security
 // (lane3-180) and ready (lane3-174) had state coverage on Desktop; the
 // account step only marks the current item (main). Native mirror: lane4-148 (Q5).
 const desktopAG1c=await fixture();
 const desktopAG1cWizard=mountFirstRunExperience(root,{...desktopAG1c.ports,productMode:'desktop'});
 await click('next');await click('account-local');await click('next');await click('next');
 if(document.querySelector('.ordax-first-run')?.dataset.firstRunStep!=='aura')throw Error('Missing desktop aura step');
 const desktopAG1cRailStates=()=>[...document.querySelectorAll('.ordax-first-run-steps li')].map((item)=>railStepLabel(item)+':'+item.dataset.state).join(',');
 const desktopAG1cRailCurrent=()=>document.querySelector('.ordax-first-run-steps li[aria-current="step"]')?.textContent.trim() ?? '';
 checks.desktopRailStatesAtAura=desktopAG1cRailStates()==='Idioma:done,Conta:done,Proteção:done,Espaços:done,Aura:current,Pronto:pending'
  && desktopAG1cRailCurrent()==='Aura'
  && document.querySelectorAll('.ordax-first-run-steps li[data-state="done"]').length===4;
 desktopAG1cWizard.destroy();

 // AG2a (lane3-209): primary "Continuar" on Desktop at security and aura
 // (pt-BR). The primary label was pinned only in native mode (Q1 main)
 // and, in the fixture, for the welcome/aura/ready steps (pt-BR); the
 // Desktop security and aura steps never proved the button text.
 const desktopAG2a=await fixture();
 const desktopAG2aWizard=mountFirstRunExperience(root,{...desktopAG2a.ports,productMode:'desktop'});
 const desktopAG2aPrimary=()=>get('next')?.textContent.trim() ?? '';
 await click('next');await click('account-local');
 if(document.querySelector('.ordax-first-run')?.dataset.firstRunStep!=='security')throw Error('Missing desktop security step');
 checks.desktopSecurityPrimaryReadsContinue=desktopAG2aPrimary()==='Continuar';
 await click('next');
 if(document.querySelector('.ordax-first-run')?.dataset.firstRunStep!=='spaces')throw Error('Missing desktop spaces step');
 await click('next');
 if(document.querySelector('.ordax-first-run')?.dataset.firstRunStep!=='aura')throw Error('Missing desktop aura step');
 checks.desktopAuraPrimaryReadsContinue=desktopAG2aPrimary()==='Continuar';
 await click('next');
 if(document.querySelector('.ordax-first-run')?.dataset.firstRunStep!=='ready')throw Error('Desktop must reach ready');
 await click('finish');
 checks.desktopContinueLabelsFlowCompletes=desktopAG2a.state.completed && desktopAG2a.writes.length===1;
 desktopAG2aWizard.destroy();

 // AG2b (lane3-209): primary "Continue" on Desktop at security and aura
 // (en-US). The pt-BR labels were pinned by lane3-213; the en-US labels
 // were never read live on Desktop. Values come from the live render, not
 // from the first en-US catalog entry (the table has 63 duplicated keys,
 // the second occurrence wins).
 const desktopAG2b=await fixture();
 const desktopAG2bWizard=mountFirstRunExperience(root,{...desktopAG2b.ports,productMode:'desktop'});
 const desktopAG2bLocaleSelect=document.querySelector('[data-first-run-locale]');
 if(!desktopAG2bLocaleSelect)throw Error('Missing welcome language selector');
 desktopAG2bLocaleSelect.value='en-US';
 desktopAG2bLocaleSelect.dispatchEvent(new Event('change',{bubbles:true}));
 await delay();
 if(document.documentElement.lang!=='en-US')throw Error('Desktop must switch to en-US');
 const desktopAG2bPrimary=()=>get('next')?.textContent.trim() ?? '';
 await click('next');await click('account-local');
 if(document.querySelector('.ordax-first-run')?.dataset.firstRunStep!=='security')throw Error('Missing desktop security step');
 checks.desktopEnglishSecurityPrimaryReadsContinue=desktopAG2bPrimary()==='Continue';
 await click('next');
 if(document.querySelector('.ordax-first-run')?.dataset.firstRunStep!=='spaces')throw Error('Missing desktop spaces step');
 await click('next');
 if(document.querySelector('.ordax-first-run')?.dataset.firstRunStep!=='aura')throw Error('Missing desktop aura step');
 checks.desktopEnglishAuraPrimaryReadsContinue=desktopAG2bPrimary()==='Continue';
 await click('next');
 if(document.querySelector('.ordax-first-run')?.dataset.firstRunStep!=='ready')throw Error('Desktop must reach ready');
 await click('finish');
 checks.desktopEnglishContinueLabelsFlowCompletes=desktopAG2b.state.completed && desktopAG2b.writes.length===1;
 desktopAG2bWizard.destroy();

 // AG3 (lane3-209): after a failed sign-in on Desktop, the identity
 // message must describe both credential fields for assistive technology
 // (first-run.mjs:795,810). Native mirror: lane4-62 (M6). The Desktop
 // account step is reached with one click (no network step), so
 // reachAccount() (two clicks) must not be used here.
 const desktopAG3=await fixture({signedOut:true});
 const desktopAG3Wizard=mountFirstRunExperience(root,{...desktopAG3.ports,productMode:'desktop'});
 await click('next');
 if(document.querySelector('.ordax-first-run')?.dataset.firstRunStep!=='account')throw Error('Missing desktop account step');
 const desktopAG3Email=()=>document.querySelector('[data-first-run-identity-email]');
 const desktopAG3Password=()=>document.querySelector('[data-first-run-identity-password]');
 if(!desktopAG3Email()||!desktopAG3Password())throw Error('Missing sign-in credentials form');
 desktopAG3Email().value='prova@ordax.com.br';
 desktopAG3Email().dispatchEvent(new Event('input',{bubbles:true}));
 desktopAG3Password().value='senha-qualquer-1';
 desktopAG3Password().dispatchEvent(new Event('input',{bubbles:true}));
 await click('account-sign-in');await delay();
 checks.desktopSignInFailureDescribesEmailField=desktopAG3Email()?.getAttribute('aria-describedby')==='ordax-first-run-identity-feedback';
 checks.desktopSignInFailureDescribesPasswordField=desktopAG3Password()?.getAttribute('aria-describedby')==='ordax-first-run-identity-feedback';
 desktopAG3Wizard.destroy();

 // AG4a/S3 (lane3-209): go() leaving account clears the password draft
 // and the reveal, but not the email draft — on Desktop. Native mirror:
 // lane4-153. Desktop has no network step, so account is one click from
 // welcome and one back returns there (native needs two each way).
 const desktopAG4aEmailField=()=>document.querySelector('[data-first-run-identity-email]');
 const desktopAG4aPassField=()=>document.querySelector('[data-first-run-identity-password]');
 const desktopAG4aTypeIdentity=(field,value)=>{field.value=value;field.dispatchEvent(new Event('input',{bubbles:true}));};
 const desktopAG4aReveal=()=>document.querySelector('[data-first-run-action="account-password"]');
 const desktopAG4a=await fixture({signedOut:true});
 const desktopAG4aWizard=mountFirstRunExperience(root,{...desktopAG4a.ports,productMode:'desktop'});
 await click('next');await delay();
 if(document.querySelector('.ordax-first-run')?.dataset.firstRunStep!=='account')throw Error('Missing desktop account step');
 desktopAG4aTypeIdentity(desktopAG4aEmailField(),'prova@ordax.com.br');
 desktopAG4aTypeIdentity(desktopAG4aPassField(),'senha-rascunho');
 desktopAG4aReveal().click();await delay();
 await click('back');await delay();
 if(document.querySelector('.ordax-first-run')?.dataset.firstRunStep!=='welcome')throw Error('Desktop S3 must return to welcome');
 await click('next');await delay();
 if(document.querySelector('.ordax-first-run')?.dataset.firstRunStep!=='account')throw Error('Desktop S3 must return to account');
 checks.desktopEmailDraftSurvivesWelcomeRoundTrip=desktopAG4aEmailField()?.value==='prova@ordax.com.br'
  && desktopAG4aPassField()?.value==='' && desktopAG4aPassField()?.type==='password';
 checks.desktopWelcomeRoundTripResetsPasswordReveal=desktopAG4aReveal()?.getAttribute('aria-pressed')==='false';
 desktopAG4aWizard.destroy();

 // AG4b/S4 (lane3-209): selectedSpaces is never touched by go() — on
 // Desktop. Marking a fourth space and walking all the way back to
 // welcome and forward again must keep the selection and the counter.
 // Native mirror: lane4-154. Desktop has no network step: three backs
 // from spaces reach welcome (native needs four), and the return is
 // next, account-local, next (native: two nexts, account-local, next).
 const desktopAG4bCount=()=>document.querySelector('.ordax-first-run-spaces-count')?.textContent;
 const desktopAG4bStudy=()=>document.querySelector('[data-space-id="study"]');
 const desktopAG4b=await fixture();
 const desktopAG4bWizard=mountFirstRunExperience(root,{...desktopAG4b.ports,productMode:'desktop'});
 await click('next');await delay();
 await click('account-local');await delay();
 await click('next');await delay();
 if(document.querySelector('.ordax-first-run')?.dataset.firstRunStep!=='spaces')throw Error('Desktop S4 must reach spaces');
 desktopAG4bStudy().click();await delay();
 await click('back');await delay();
 await click('back');await delay();
 await click('back');await delay();
 if(document.querySelector('.ordax-first-run')?.dataset.firstRunStep!=='welcome')throw Error('Desktop S4 must return to welcome');
 await click('next');await delay();
 await click('account-local');await delay();
 await click('next');await delay();
 if(document.querySelector('.ordax-first-run')?.dataset.firstRunStep!=='spaces')throw Error('Desktop S4 must return to spaces');
 checks.desktopSpacesSelectionSurvivesWelcomeRoundTrip=desktopAG4bCount()==='4 escolhidos'
  && desktopAG4bStudy()?.dataset.selected==='true' && desktopAG4bStudy()?.getAttribute('aria-pressed')==='true';
 desktopAG4bWizard.destroy();

 // AG4c/S5 (lane3-209): auraDraft is never touched by go() — on Desktop.
 // Flipping a toggle and walking all the way back to welcome and forward
 // again must keep it. Native mirror: lane4-155. Desktop has no network
 // step: four backs from aura reach welcome (native needs five), and the
 // return is next, account-local, next, next (native: two nexts,
 // account-local, next, next).
 const desktopAG4cToggle=()=>document.querySelector('[data-aura-setting="useInternet"]');
 const desktopAG4c=await fixture();
 yield {...checks};
 const desktopAG4cWizard=mountFirstRunExperience(root,{...desktopAG4c.ports,productMode:'desktop'});
 await click('next');await delay();
 await click('account-local');await delay();
 await click('next');await delay();
 await click('next');await delay();
 if(document.querySelector('.ordax-first-run')?.dataset.firstRunStep!=='aura')throw Error('Desktop S5 must reach aura');
 desktopAG4cToggle().click();await delay();
 await click('back');await delay();
 await click('back');await delay();
 await click('back');await delay();
 await click('back');await delay();
 if(document.querySelector('.ordax-first-run')?.dataset.firstRunStep!=='welcome')throw Error('Desktop S5 must return to welcome');
 await click('next');await delay();
 await click('account-local');await delay();
 await click('next');await delay();
 await click('next');await delay();
 if(document.querySelector('.ordax-first-run')?.dataset.firstRunStep!=='aura')throw Error('Desktop S5 must return to aura');
 checks.desktopAuraTogglesSurviveWelcomeRoundTrip=desktopAG4cToggle()?.dataset.enabled==='true'
  && desktopAG4cToggle()?.getAttribute('aria-checked')==='true';
 desktopAG4cWizard.destroy();

 // AG4d/S6 (lane3-209): securityMethod is only assigned on init and on
 // click — go() never resets it — while go() leaving security clears both
 // drafts, the message and the validation. On Desktop. Native mirror:
 // lane4-156. Desktop has no network step: two backs from security reach
 // welcome (native needs three), and the return is next, account-local
 // (native: two nexts, account-local).
 const desktopAG4dMethod=(id)=>document.querySelector('[data-security-method="'+id+'"]');
 const desktopAG4dSecret=()=>document.querySelector('[data-first-run-local-session-secret]');
 const desktopAG4dConfirm=()=>document.querySelector('[data-first-run-local-session-confirm]');
 const desktopAG4dTypeSecret=(field,value)=>{field.value=value;field.dispatchEvent(new Event('input',{bubbles:true}));};
 const desktopAG4d=await fixture({localSession:true});
 const desktopAG4dWizard=mountFirstRunExperience(root,{...desktopAG4d.ports,productMode:'desktop'});
 await click('next');await delay();
 await click('account-local');await delay();
 if(document.querySelector('.ordax-first-run')?.dataset.firstRunStep!=='security')throw Error('Desktop S6 must reach security');
 desktopAG4dMethod('password').click();await delay();
 desktopAG4dTypeSecret(desktopAG4dSecret(),'senha-forte-1');
 desktopAG4dTypeSecret(desktopAG4dConfirm(),'senha-forte-1');
 await click('back');await delay();
 await click('back');await delay();
 if(document.querySelector('.ordax-first-run')?.dataset.firstRunStep!=='welcome')throw Error('Desktop S6 must return to welcome');
 await click('next');await delay();
 await click('account-local');await delay();
 if(document.querySelector('.ordax-first-run')?.dataset.firstRunStep!=='security')throw Error('Desktop S6 must return to security');
 checks.desktopSecurityMethodSurvivesWelcomeRoundTrip=desktopAG4dMethod('password')?.dataset.selected==='true'
  && desktopAG4dMethod('password')?.getAttribute('aria-pressed')==='true'
  && desktopAG4dMethod('pin')?.dataset.selected==='false';
 checks.desktopWelcomeRoundTripClearsSecurityDrafts=desktopAG4dSecret()!==null && desktopAG4dSecret()?.value===''
  && desktopAG4dConfirm()?.value==='';
 desktopAG4dWizard.destroy();

 // AG7 (lane3-209): "Continuar com esta conta" re-reads the LIVE session
 // port, not the rendered snapshot (first-run.mjs:1751). A session lost
 // through a refresh without a notification leaves the stale button on
 // screen; the click must refuse to proceed as identity. On Desktop.
 // Native mirror: lane4-142 (O4). Distinct from the subscribe-driven
 // revocation (main: refreshChangedOwnerReturnsToAccount), which only
 // fires on notification. Desktop reaches account with one click (no
 // network step); reachAccount() (two clicks) must not be used here.
 const desktopAG7Fixture=await fixture({identity:true});
 const desktopAG7Wizard=mountFirstRunExperience(root,{...desktopAG7Fixture.ports,productMode:'desktop'});
 await click('next');
 if(document.querySelector('.ordax-first-run')?.dataset.firstRunStep!=='account')throw Error('Missing desktop account step');
 if(!get('account-identity'))throw Error('Missing continue-with-account action');
 desktopAG7Fixture.onRefresh({state:'signed-out'});
 await desktopAG7Fixture.ports.identitySession.refresh();
 await click('account-identity');await delay();await delay();
 checks.desktopStaleContinueWithAccountShowsSessionMessage=document.querySelector('#ordax-first-run-identity-feedback')?.textContent.trim()==='A sessão da Conta OrdaX mudou. Entre novamente ou continue sem conta.';
 checks.desktopStaleContinueWithAccountStaysOnAccount=document.querySelector('.ordax-first-run')?.dataset.firstRunStep==='account'
  && !!get('account-identity') && !desktopAG7Fixture.state.completed && desktopAG7Fixture.writes.length===0;
 desktopAG7Wizard.destroy();

 // AI1 (lane3-221): each space card renders its own backdrop image on
 // Desktop. Native mirror: lane4-162. Titles and descriptions are proved
 // elsewhere on Desktop (lane3-158/197); the image never was.
 const desktopAI1=await fixture({localSession:true});
 const desktopAI1Wizard=mountFirstRunExperience(root,{...desktopAI1.ports,productMode:'desktop'});
 await click('next'); // account
 await click('account-local'); // security
 await click('next'); // empty security fields advance -> spaces
 await delay();
 const desktopAI1Cards=[...document.querySelectorAll('.ordax-first-run-space-card')];
 const desktopAI1Expected={work:'ordax-web-wallpaper.jpg',personal:'demo-salvador-3.jpg',creation:'demo-salvador-2.jpg',study:'ordax-landscape.jpg',family:'demo-salvador-1.jpg'};
 checks.desktopSpaceCardImagesMatchExpectedFile=desktopAI1Cards.length===5
   && desktopAI1Cards.every((card)=>(card.style.backgroundImage??'').includes(desktopAI1Expected[card.dataset.spaceId]));
 checks.desktopSpaceCardImagesAreDistinct=new Set(desktopAI1Cards.map((card)=>card.style.backgroundImage)).size===5;
 desktopAI1Wizard.destroy();

 // AI2 (lane3-221): each security method renders its own icon on Desktop.
 // Native mirror: lane4-163. Titles/details are proved on Desktop
 // (lane3-86); data-selected/aria-pressed too (lane3-178); the icons
 // never were.
 const desktopAI2=await fixture({localSession:true});
 const desktopAI2Wizard=mountFirstRunExperience(root,{...desktopAI2.ports,productMode:'desktop'});
 await click('next'); // account
 await click('account-local'); // security
 await delay();
 const desktopAI2MethodIcons=[...document.querySelectorAll('.ordax-first-run-security-method-icon')];
 checks.desktopSecurityMethodIconsRenderSvg=desktopAI2MethodIcons.length===3
   && desktopAI2MethodIcons.every((icon)=>icon.innerHTML.includes('<svg'));
 checks.desktopSecurityMethodIconsAreDistinct=new Set(desktopAI2MethodIcons.map((icon)=>icon.innerHTML)).size===3;
 desktopAI2Wizard.destroy();

 // AI3 (lane3-221): each aura row renders its own icon on Desktop, and the
 // aura emblem renders an SVG. Native mirror: lane4-164. Row titles and
 // details are proved on Desktop (lane3-163-167, 200); the lock icons too
 // (desktopAuraLockIcons); the row icons and the emblem never were.
 const desktopAI3=await fixture({localSession:true});
 const desktopAI3Wizard=mountFirstRunExperience(root,{...desktopAI3.ports,productMode:'desktop'});
 await click('next'); // account
 await click('account-local'); // security
 await click('next'); // empty security fields advance -> spaces
 await click('next'); // aura
 await delay();
 const desktopAI3RowIcons=[...document.querySelectorAll('.ordax-first-run-aura-row-icon')];
 checks.desktopAuraRowIconsRenderSvg=desktopAI3RowIcons.length===6
   && desktopAI3RowIcons.every((icon)=>icon.innerHTML.includes('<svg'));
 checks.desktopAuraRowIconsAreDistinct=new Set(desktopAI3RowIcons.map((icon)=>icon.innerHTML)).size===6;
 checks.desktopAuraEmblemRendersSvg=document.querySelector('.ordax-first-run-aura-emblem')?.innerHTML.includes('<svg') ?? false;
 desktopAI3Wizard.destroy();

 // AI4 (lane3-221): the spaces voice prompt renders its icon on Desktop.
 // Half of the native lane4-165 (the other half, the "Wi-Fi unavailable"
 // icon, has no Desktop mirror: the network step never renders on
 // Desktop). The prompt text is proved on Desktop (lane3-101 pt-BR,
 // lane3-198 en-US); the icon never was.
 const desktopAI4=await fixture({localSession:true});
 const desktopAI4Wizard=mountFirstRunExperience(root,{...desktopAI4.ports,productMode:'desktop'});
 await click('next'); // account
 await click('account-local'); // security
 await click('next'); // empty security fields advance -> spaces
 await delay();
 checks.desktopSpacesPromptIconRendersSvg=document.querySelector('.ordax-first-run-spaces-aura-icon')?.innerHTML.includes('<svg') ?? false;
 desktopAI4Wizard.destroy();

 // AI5 (lane3-221): the brand globe renders an SVG on Desktop, and the two
 // welcome meta spans render their own icons. Native mirror: lane4-166.
 // The texts are proved on Desktop (lane3-132); the icons never were.
 // Read right after mount, before any re-render (PF1 duplicates the meta
 // nodes on re-render, so the text set is compared as a distinct set).
 const desktopAI5=await fixture();
 const desktopAI5Wizard=mountFirstRunExperience(root,{...desktopAI5.ports,productMode:'desktop'});
 await delay();
 const desktopAI5Globe=document.querySelector('.ordax-first-run-brand-globe');
 checks.desktopBrandGlobeRendersSvg=(desktopAI5Globe?.innerHTML.includes('<svg') ?? false)
   && !(desktopAI5Globe?.innerHTML.includes('demo-salvador') ?? true);
 const desktopAI5MetaSpans=[...document.querySelectorAll('.ordax-first-run-welcome-meta span')];
 checks.desktopWelcomeMetaIconsRenderSvg=desktopAI5MetaSpans.length===2
   && desktopAI5MetaSpans.every((span)=>span.innerHTML.includes('<svg'))
   && new Set(desktopAI5MetaSpans.map((span)=>span.textContent.trim())).size===2
   && [...new Set(desktopAI5MetaSpans.map((span)=>span.textContent.trim()))].sort().join(',')==='Acessibilidade,Wi-Fi';
 desktopAI5Wizard.destroy();

 // AI6 (lane3-221): the account hero lists the three devices with their
 // own icons on Desktop. Native mirror: lane4-167 (icons) + lane2-10
 // (labels). On Desktop, neither the labels nor the icons were proved:
 // 0 occurrences of account-device in any lane3 patch.
 const desktopAI6=await fixture({identity:true});
 const desktopAI6Wizard=mountFirstRunExperience(root,{...desktopAI6.ports,productMode:'desktop'});
 await click('next'); // account (Desktop has no network step)
 await delay();
 const desktopAI6Devices=[...document.querySelectorAll('.ordax-first-run-account-device')];
 checks.desktopAccountDeviceLabelsReadExpected=desktopAI6Devices.length===3
   && desktopAI6Devices.map((device)=>device.textContent.trim()).join(',')==='Notebook,Celular,Web';
 checks.desktopAccountDeviceIconsRenderSvg=desktopAI6Devices.length===3
   && desktopAI6Devices.every((device)=>device.innerHTML.includes('<svg'));
 checks.desktopAccountDeviceIconsAreDistinct=new Set(desktopAI6Devices.map((device)=>device.innerHTML)).size===3;
 desktopAI6Wizard.destroy();

 // AK1 (lane3-228): identity field attributes on Desktop. Native mirror:
 // lane2-40 (pending). The Desktop sign-in form was never pinned for the
 // same attributes: email maxLength/inputMode/autocomplete/spellcheck and
 // password maxLength/autocomplete. Email is type=email, required,
 // maxLength 320; password is type=password, required, maxLength 1024
 // (first-run.mjs ~:790, :803-810). Negative control: the password field
 // is not type=text before reveal.
 const desktopAK1=await fixture({signedOut:true});
 const desktopAK1Wizard=mountFirstRunExperience(root,{...desktopAK1.ports,productMode:'desktop'});
 await click('next'); // account (Desktop has no network step)
 await delay();
 const desktopAK1Email=document.querySelector('[data-first-run-identity-email]');
 const desktopAK1Password=document.querySelector('[data-first-run-identity-password]');
 checks.desktopIdentityEmailFieldAttributes=!!desktopAK1Email
  && desktopAK1Email.type==='email'
  && desktopAK1Email.maxLength===320
  && desktopAK1Email.autocomplete==='username'
  && desktopAK1Email.inputMode==='email'
  && desktopAK1Email.spellcheck===false
  && desktopAK1Email.required===true;
 checks.desktopIdentityPasswordFieldAttributes=!!desktopAK1Password
  && desktopAK1Password.type==='password'
  && desktopAK1Password.type!=='text'
  && desktopAK1Password.maxLength===1024
  && desktopAK1Password.autocomplete==='current-password'
  && desktopAK1Password.required===true;
 desktopAK1Wizard.destroy();

 // AK2 (lane3-228): the device-name field in ready must be absent on
 // Desktop without a deviceProfile port (first-run.mjs:1083 gates the
 // field on capabilitySnapshot.deviceProfile && deviceProfilePort &&
 // deviceProfileSnapshot). No patch pins the absence; every existing
 // name block mounts the port. Negative control: the same walk with the
 // port renders the field with the profile display name.
 const desktopAK2NoProfile=await fixture();
 const desktopAK2NoProfileWizard=mountFirstRunExperience(root,{...desktopAK2NoProfile.ports,productMode:'desktop'});
 await click('next'); // account
 await click('account-local'); // security
 await click('next'); // spaces
 await click('next'); // aura
 await click('next'); // ready
 await delay();
 checks.desktopReadyDeviceNameFieldAbsentWithoutProfile=document.querySelector('.ordax-first-run')?.dataset.firstRunStep==='ready'
  && document.querySelector('[data-first-run-device-name]')===null;
 desktopAK2NoProfileWizard.destroy();
 const desktopAK2Profile={schema:'ordax.device-profile-port/1',getSnapshot(){return {schema:'ordax.device-profile/1',devicePublicId:'ordax-12345678',displayName:'OrdaX inicial'};},async rename(name){return this.getSnapshot();}};
 const desktopAK2WithProfile=await fixture();
 const desktopAK2WithProfileWizard=mountFirstRunExperience(root,{...desktopAK2WithProfile.ports,deviceProfile:desktopAK2Profile,productMode:'desktop'});
 await click('next'); // account
 await click('account-local'); // security
 await click('next'); // spaces
 await click('next'); // aura
 await click('next'); // ready
 await delay();
 const desktopAK2Field=document.querySelector('[data-first-run-device-name]');
 checks.desktopReadyDeviceNameFieldPresentWithProfile=document.querySelector('.ordax-first-run')?.dataset.firstRunStep==='ready'
  && !!desktopAK2Field
  && desktopAK2Field.value==='OrdaX inicial';
 desktopAK2WithProfileWizard.destroy();

 // AK3 (lane3-228): locale + timezone survive the welcome round-trip on
 // Desktop. Native mirror: lane4-151/S1. The Desktop series lane3-216/
 // 217/218/219 proves email, Spaces, Aura and the security method survive
 // a return to welcome — but never the locale/timezone pair. The outward
 // switch is a guard: without it the survival check would pass trivially
 // if the change silently failed. The locale change re-renders the
 // wizard, so the timezone select must be re-queried (PF1 class).
 const desktopAK3=await fixture();
 const desktopAK3Wizard=mountFirstRunExperience(root,{...desktopAK3.ports,productMode:'desktop'});
 const desktopAK3LocaleSelect=document.querySelector('[data-first-run-locale]');
 if(!desktopAK3LocaleSelect)throw Error('Missing welcome language selector');
 desktopAK3LocaleSelect.value='en-US';
 desktopAK3LocaleSelect.dispatchEvent(new Event('change',{bubbles:true}));
 await delay();
 const desktopAK3ZoneSelect=document.querySelector('[data-first-run-time-zone]');
 if(!desktopAK3ZoneSelect)throw Error('Missing welcome time-zone selector');
 desktopAK3ZoneSelect.value='America/Manaus';
 desktopAK3ZoneSelect.dispatchEvent(new Event('change',{bubbles:true}));
 await delay();
 await click('next'); // account
 await delay();
 await click('back'); // welcome
 await delay();
 const desktopAK3LocaleBack=document.querySelector('[data-first-run-locale]');
 const desktopAK3ZoneBack=document.querySelector('[data-first-run-time-zone]');
 checks.desktopLocaleAndZoneSurviveWelcomeRoundTrip=document.querySelector('.ordax-first-run')?.dataset.firstRunStep==='welcome'
  && desktopAK3LocaleBack?.value==='en-US'
  && desktopAK3ZoneBack?.value==='America/Manaus'
  && document.documentElement.lang==='en-US';
 await click('next'); // account again
 await delay();
 checks.desktopWelcomeRoundTripReachesAccountAgain=document.querySelector('.ordax-first-run')?.dataset.firstRunStep==='account';
 desktopAK3Wizard.destroy();

 // AK4 (lane3-228): terms acceptance survives the trip back from ready on
 // Desktop. systemTermsAccepted is a mount-local variable (first-run.mjs
 // :274), only initialised false and never reset by go(); the ready
 // checkbox renders checked=systemTermsAccepted (:1114) and the finish
 // button is disabled without it (:1210). No check pins the survival.
 // Negative control: a fresh ready has the box unchecked and finish
 // disabled.
 yield {...checks};
 const desktopAK4=await fixture();
 const desktopAK4Wizard=mountFirstRunExperience(root,{...desktopAK4.ports,productMode:'desktop'});
 await click('next'); // account
 await click('account-local'); // security
 await click('next'); // spaces
 await click('next'); // aura
 await click('next'); // ready
 await delay();
 const desktopAK4TermsBox=()=>document.querySelector('[data-first-run-system-terms-acceptance]');
 checks.desktopTermsAcceptanceOptionalDoesNotBlockFinish=document.querySelector('.ordax-first-run')?.dataset.firstRunStep==='ready'
  && desktopAK4TermsBox()?.checked===false
  && desktopAK4TermsBox()?.required===false
  && get('finish')?.disabled===false;
 desktopAK4TermsBox()?.click();
 await delay();
 await click('back'); // aura
 await delay();
 await click('next'); // ready again
 await delay();
 checks.desktopTermsAcceptanceSurvivesBackFromReady=document.querySelector('.ordax-first-run')?.dataset.firstRunStep==='ready'
  && desktopAK4TermsBox()?.checked===true
  && get('finish')?.disabled===false;
 desktopAK4Wizard.destroy();

 // AL1 (lane3-233): the sign-out failure tone on Desktop. The native
 // mirror is signOutFailureToneIsAttention; the Desktop steps were proved
 // (desktopSignOutFailureStaysOnAccount, desktopLocalSignOutFailureStaysOnAccount)
 // but never the tone. The failure message sets identityFeedbackTone to
 // "attention" (first-run.mjs:1518, :1766-1767), mode-independent.
 // Negative control: no identity feedback node exists before the failure.
 const desktopToneStuck=await fixture({identity:true,signOutKeepsSession:true});
 const desktopToneStuckWizard=mountFirstRunExperience(root,{...desktopToneStuck.ports,productMode:'desktop'});
 await click('next');
 if(document.querySelector('#ordax-first-run-identity-feedback')!==null)throw Error('Identity feedback must not exist before the sign-out failure');
 await click('account-switch');
 await delay();
 checks.desktopSignOutFailureToneIsAttention=document.querySelector('.ordax-first-run')?.dataset.firstRunStep==='account'
  && document.querySelector('#ordax-first-run-identity-feedback')?.dataset.surfaceFeedbackTone==='attention'
  && document.querySelector('#ordax-first-run-identity-feedback')?.textContent==='Não foi possível sair da conta. Tente novamente.';
 await click('account-local');
 await delay();
 checks.desktopLocalSignOutFailureToneIsAttention=document.querySelector('.ordax-first-run')?.dataset.firstRunStep==='account'
  && document.querySelector('#ordax-first-run-identity-feedback')?.dataset.surfaceFeedbackTone==='attention'
  && document.querySelector('#ordax-first-run-identity-feedback')?.textContent==='Não foi possível sair da conta. Tente novamente.';
 desktopToneStuckWizard.destroy();

 // AL2 (lane3-233): the late login tone on Desktop. The native mirror is
 // lateLoginToneIsAttention; the Desktop return was proved
 // (desktopLateLoginReturnsToAccount) but never the tone. The session-change
 // message sets identityFeedbackTone to "attention"
 // (first-run.mjs:1562-1563), mode-independent. Negative control: no
 // identity feedback node exists before the session change.
 const desktopToneLate=await fixture();
 const desktopToneLateWizard=mountFirstRunExperience(root,{...desktopToneLate.ports,productMode:'desktop'});
 await click('next');
 await click('account-local');
 if(document.querySelector('.ordax-first-run')?.dataset.firstRunStep!=='security')throw Error('Missing desktop security step');
 if(document.querySelector('#ordax-first-run-identity-feedback')!==null)throw Error('Identity feedback must not exist before the late login');
 desktopToneLate.session({state:'signed-in',subjectId:'owner-B',displayName:'Late User'});
 await delay();
 checks.desktopLateLoginToneIsAttention=document.querySelector('.ordax-first-run')?.dataset.firstRunStep==='account'
  && document.querySelector('#ordax-first-run-identity-feedback')?.dataset.surfaceFeedbackTone==='attention'
  && document.querySelector('#ordax-first-run-identity-feedback')?.textContent.trim()==='A sessão da Conta OrdaX mudou. Entre novamente ou continue sem conta.';
 desktopToneLateWizard.destroy();

 // AL3 (lane3-233): the failed configureCredential tone on Desktop. The
 // native mirror is failedConfigureToneIsAttention; the Desktop error was
 // proved (desktopFailedConfigureShowsError) but never the tone. The catch
 // sets localSessionFeedbackTone to "attention" (first-run.mjs:1419-1420),
 // mode-independent. Negative control: no local feedback node exists
 // before the submit.
 const desktopToneFailing=await fixture({localSession:true});
 desktopToneFailing.failConfigure(true);
 const desktopToneFailingWizard=mountFirstRunExperience(root,{...desktopToneFailing.ports,productMode:'desktop'});
 await click('next');
 await click('account-local');
 if(document.querySelector('.ordax-first-run')?.dataset.firstRunStep!=='security')throw Error('Missing desktop security step');
 const desktopToneFailingSecret=()=>document.querySelector('[data-first-run-local-session-secret]');
 const desktopToneFailingConfirm=()=>document.querySelector('[data-first-run-local-session-confirm]');
 const desktopToneFailingType=(field,value)=>{field.value=value;field.dispatchEvent(new Event('input',{bubbles:true}));};
 if(document.querySelector('#ordax-first-run-local-feedback')!==null)throw Error('Local feedback must not exist before the configure attempt');
 desktopToneFailingType(desktopToneFailingSecret(),'123456');
 desktopToneFailingType(desktopToneFailingConfirm(),'123456');
 await click('next');
 await delay();
 checks.desktopFailedConfigureToneIsAttention=document.querySelector('.ordax-first-run')?.dataset.firstRunStep==='security'
  && document.querySelector('#ordax-first-run-local-feedback')?.dataset.surfaceFeedbackTone==='attention'
  && document.querySelector('#ordax-first-run-local-feedback')?.textContent.includes('Não foi possível criar a credencial local. Nenhuma senha foi salva no First Run.');
 desktopToneFailingWizard.destroy();

 // AL4 (lane3-233): the finish-time subject-change tone on Desktop. The
 // native mirror is finishSubjectChangeToneIsAttention (lane2-162, which
 // carries lane4-139 verbatim); the Desktop revoke was proved
 // (desktopFinishSubjectChangeRevokesToAccount/ShowsSessionMessage) but
 // never the tone. The finish() revocation sets identityFeedbackTone to
 // "attention" (first-run.mjs:1912-1913), mode-independent. Negative
 // control: no identity feedback node exists on the ready step before
 // the finish click.
 const desktopToneSubject=await fixture({identity:true});
 let desktopToneSubjectName='OrdaX inicial', desktopToneSubjectRenameCalls=0;
 const desktopToneSubjectProfile={
  schema:'ordax.device-profile-port/1',
  getSnapshot(){return {schema:'ordax.device-profile/1',devicePublicId:'ordax-12345678',displayName:desktopToneSubjectName};},
  async rename(name){desktopToneSubjectRenameCalls++;desktopToneSubjectName=name;return this.getSnapshot();},
 };
 const desktopToneSubjectWizard=mountFirstRunExperience(root,{...desktopToneSubject.ports,deviceProfile:desktopToneSubjectProfile,productMode:'desktop'});
 await click('next');
 await click('account-identity');await click('next');await click('next');await click('next');
 if(document.querySelector('.ordax-first-run')?.dataset.firstRunStep!=='ready')throw Error('Desktop identity flow must lead to final review');
 if(document.querySelector('#ordax-first-run-identity-feedback')!==null)throw Error('Identity feedback must not exist on ready before finish');
 const desktopToneSubjectNameField=document.querySelector('[data-first-run-device-name]');
 if(desktopToneSubjectNameField){desktopToneSubjectNameField.value='Meu   OrdaX';desktopToneSubjectNameField.dispatchEvent(new Event('input',{bubbles:true}));}
 desktopToneSubject.onRefresh({state:'signed-in',subjectId:'owner-B',displayName:'Other Proof User'});
 await click('finish');await delay();await delay();
 checks.desktopFinishSubjectChangeToneIsAttention=document.querySelector('.ordax-first-run')?.dataset.firstRunStep==='account'
  && document.querySelector('#ordax-first-run-identity-feedback')?.dataset.surfaceFeedbackTone==='attention'
  && document.querySelector('#ordax-first-run-identity-feedback')?.textContent.trim()==='A sessão da Conta OrdaX mudou. Entre novamente ou continue sem conta.'
  && !desktopToneSubject.state.completed && desktopToneSubject.writes.length===0
  && desktopToneSubjectRenameCalls===1 && desktopToneSubjectName==='Meu OrdaX';
 desktopToneSubjectWizard.destroy();

 // AL5 (lane3-233): the wrong-password sign-in tone on Desktop. There is
 // no native twin: signInWrongPasswordToneIsAttention is unpinned
 // everywhere (the native twin belongs to lane 2). The Desktop stay was
 // proved (desktopSignInWrongPasswordStaysOnAccount) but never the tone.
 // A sign-in failure sets identityFeedbackTone to "attention"
 // (first-run.mjs:1526-1530), mode-independent. Negative control: no
 // identity feedback node exists before the submit. Local readers with
 // their own prefix: the scenario's typeIdentity/identityEmailField/
 // identityPasswordField helpers are only declared after this anchor
 // (same TDZ trap fixed in lane3-236).
 const desktopToneWrong=await fixture({signedOut:true,workingCredentials:true,registerAction:true});
 const desktopToneWrongWizard=mountFirstRunExperience(root,{...desktopToneWrong.ports,productMode:'desktop'});
 await click('next');
 await delay();
 const desktopToneWrongEmail=()=>document.querySelector('[data-first-run-identity-email]');
 const desktopToneWrongPassword=()=>document.querySelector('[data-first-run-identity-password]');
 const desktopToneWrongType=(field,value)=>{field.value=value;field.dispatchEvent(new Event('input',{bubbles:true}));};
 if(document.querySelector('#ordax-first-run-identity-feedback')!==null)throw Error('Identity feedback must not exist before the sign-in attempt');
 desktopToneWrongType(desktopToneWrongEmail(),'prova@ordax.com.br');
 desktopToneWrongType(desktopToneWrongPassword(),'senha-errada');
 await click('account-sign-in');
 await delay();
 checks.desktopSignInWrongPasswordToneIsAttention=document.querySelector('.ordax-first-run')?.dataset.firstRunStep==='account'
  && document.querySelector('#ordax-first-run-identity-feedback')?.dataset.surfaceFeedbackTone==='attention'
  && document.querySelector('#ordax-first-run-identity-feedback')?.textContent.includes('não pôde ser concluída')
  && desktopToneWrong.identitySignInCalls===1;
 desktopToneWrongWizard.destroy();

 // AL7 (lane3-233): no "Revisar conexão" button on Desktop. The button
 // only renders when STEPS includes network (first-run.mjs:886-890), and
 // the Desktop journey filters network out (:125); its handler also only
 // fires with STEPS.includes("network") (:1727). The native side pins
 // presence, label and return (accountNetworkLabelReadsReviewConnection,
 // accountNetworkReturnsToNetwork, lane2-50); the Desktop absence was
 // never pinned. Negative control: the same fixture in native mode has
 // the button with the exact label.
 const desktopToneUnavail=await fixture();
 const desktopToneUnavailWizard=mountFirstRunExperience(root,{...desktopToneUnavail.ports,productMode:'desktop'});
 await click('next');
 await delay();
 checks.desktopAccountNetworkAbsentWhenIdentityUnavailable=document.querySelector('.ordax-first-run')?.dataset.firstRunStep==='account'
  && get('account-refresh')!==null && get('account-network')===null;
 checks.desktopAccountRecoveryHasOnlyRefresh=document.querySelectorAll('.ordax-first-run-account-actions [data-first-run-action]').length===1
  && document.querySelector('.ordax-first-run-account-actions [data-first-run-action="account-refresh"]')!==null;
 desktopToneUnavailWizard.destroy();
 const desktopToneUnavailNative=await fixture();
 const desktopToneUnavailNativeWizard=mountFirstRunExperience(root,desktopToneUnavailNative.ports);
 await click('next');
 await click('next');
 await delay();
 if(get('account-network')?.textContent.trim()!=='Revisar conexão')throw Error('Native control must show the Revisar conexão button');
 desktopToneUnavailNativeWizard.destroy();

 // The Desktop overlay is a dialog, but only its role and aria-modal were
 // pinned (lane3-135): the labelledby target and the -1 tab stops were
 // never proved. Mirror of lane4-172 (native).
 const o241=await fixture();
 const o241Wizard=mountFirstRunExperience(root,{...o241.ports,productMode:'desktop'});
 await delay();
 const o241Node=document.querySelector('.ordax-first-run');
 checks.desktopOverlayDialogSemantics=o241Node?.getAttribute('role')==='dialog'
  && o241Node?.getAttribute('aria-modal')==='true'
  && o241Node?.getAttribute('aria-labelledby')==='ordax-first-run-title'
  && document.querySelector('#ordax-first-run-title')!==null;
 checks.desktopOverlayTabIndexMinusOne=o241Node?.tabIndex===-1
  && document.querySelector('#ordax-first-run-title')?.tabIndex===-1;
 o241Wizard.destroy();

 // Changing the regional selects persists immediately, so an
 // interruption on welcome resumes in the picked language/zone;
 // leaving welcome re-persists the same values before any save.
 // On Desktop the next step is account, not network.
 const w242=await fixture();
 const w242Wizard=mountFirstRunExperience(root,{...w242.ports,productMode:'desktop'});
 const w242LocaleSelect=document.querySelector('[data-first-run-locale]');
 w242LocaleSelect.value='en-US';
 w242LocaleSelect.dispatchEvent(new Event('change',{bubbles:true}));
 await delay();
 const w242ZoneSelect=document.querySelector('[data-first-run-time-zone]');
 w242ZoneSelect.value='America/Manaus';
 w242ZoneSelect.dispatchEvent(new Event('change',{bubbles:true}));
 await delay();
 checks.desktopLeavingWelcomeWritesNothingYet=w242.prefs['regional.locale']==='en-US'
  && w242.prefs['regional.time-zone']==='America/Manaus' && w242.writes.length===0;
 await click('next');
 checks.desktopLeavingWelcomeWritesLocale=w242.prefs['regional.locale']==='en-US';
 checks.desktopLeavingWelcomeWritesZone=w242.prefs['regional.time-zone']==='America/Manaus';
 checks.desktopLeavingWelcomeWritesBeforeSave=w242.writes.length===0
  && document.querySelector('.ordax-first-run')?.dataset.firstRunStep==='account';
 w242Wizard.destroy();

 // Typing in the local secret after a validation failure clears the local
 // feedback: onInput drops the message, the feedback node and
 // aria-invalid/aria-describedby on both fields (first-run.mjs:1806-1816).
 // (AM3 of lane3-240-reaudit; mirror of lane4-177.) The Desktop
 // typing-clears checks only cover the identity fields (lane3-59).
 const s243=await fixture({localSession:true});
 const s243Wizard=mountFirstRunExperience(root,{...s243.ports,productMode:'desktop'});
 await click('next');
 await click('account-local');
 if(document.querySelector('.ordax-first-run')?.dataset.firstRunStep!=='security')throw Error('Missing security step');
 document.querySelector('[data-security-method="password"]').click();
 await delay();
 const s243SecretField=()=>document.querySelector('[data-first-run-local-session-secret]');
 const s243ConfirmField=()=>document.querySelector('[data-first-run-local-session-confirm]');
 const s243TypeSecret=(field,value)=>{field.value=value;field.dispatchEvent(new Event('input',{bubbles:true}));};
 s243TypeSecret(s243SecretField(),'senha-forte-1');
 s243TypeSecret(s243ConfirmField(),'senha-forte-2');
 await click('next');
 checks.desktopLocalMismatchMarksBothFieldsInvalid=document.querySelector('#ordax-first-run-local-feedback')?.textContent.includes('Use pelo menos 6 caracteres e repita exatamente a mesma senha.')===true
  && s243SecretField()?.getAttribute('aria-invalid')==='true'
  && s243SecretField()?.getAttribute('aria-describedby')==='ordax-first-run-local-feedback'
  && s243ConfirmField()?.getAttribute('aria-invalid')==='true'
  && s243ConfirmField()?.getAttribute('aria-describedby')==='ordax-first-run-local-feedback';
 s243TypeSecret(s243SecretField(),'senha-forte-9');
 await delay();
 checks.desktopTypingClearsLocalFeedback=document.querySelector('#ordax-first-run-local-feedback')===null;
 checks.desktopTypingClearsLocalSecretAttrs=s243SecretField()?.getAttribute('aria-invalid')===null
  && s243SecretField()?.getAttribute('aria-describedby')===null;
 checks.desktopTypingClearsLocalConfirmAttrs=s243ConfirmField()?.getAttribute('aria-invalid')===null
  && s243ConfirmField()?.getAttribute('aria-describedby')===null
  && document.querySelector('.ordax-first-run')?.dataset.firstRunStep==='security';
 s243Wizard.destroy();

 // Typing in the device name after a rename failure keeps the error
 // visible: the name input handler does not clear .ordax-first-run-error,
 // and retrying after typing completes the rename. (AM4 of
 // lane3-240-reaudit; mirror of lane4-178.) The failure itself is already
 // pinned (lane3-73); only the typing and the retry are new. The profile
 // port fails once, then accepts the retry.
 const r244=await fixture();
 let r244Name='OrdaX inicial', r244Calls=0, r244Reject=true;
 const r244Profile={schema:'ordax.device-profile-port/1',
  getSnapshot(){return {schema:'ordax.device-profile/1',devicePublicId:'ordax-12345678',displayName:r244Name};},
  async rename(name){r244Calls++;if(r244Reject)throw Error('owner unavailable');r244Name=name;return this.getSnapshot();}};
 const r244Wizard=mountFirstRunExperience(root,{...r244.ports,deviceProfile:r244Profile,productMode:'desktop'});
 await click('next');await click('account-local');await click('next');await click('next');await click('next');
 if(document.querySelector('.ordax-first-run')?.dataset.firstRunStep!=='ready')throw Error('Missing ready step');
 const r244Field=document.querySelector('[data-first-run-device-name]');
 r244Field.value='Meu   OrdaX';
 r244Field.dispatchEvent(new Event('input',{bubbles:true}));
 await click('finish');
 if(document.querySelector('.ordax-first-run-error')?.textContent.includes('nome do dispositivo')!==true)throw Error('Missing rename error');
 const r244FieldAgain=document.querySelector('[data-first-run-device-name]');
 r244FieldAgain.value='Meu   OrdaX 2';
 r244FieldAgain.dispatchEvent(new Event('input',{bubbles:true}));
 await delay();
 checks.desktopTypingKeepsRenameError=document.querySelector('.ordax-first-run-error')?.textContent.includes('nome do dispositivo')===true
  && r244Calls===1;
 r244Reject=false;
 await click('finish');
 checks.desktopRenameRetryAfterTypingCompletes=r244.state.completed===true
  && r244Calls===2 && r244Name==='Meu OrdaX 2';
 r244Wizard.destroy();

 // Escape does nothing: there is no Escape branch in onKeyDown
 // (first-run.mjs:1844-1871), and the wizard is not dismissible, so
 // Escape neither closes nor navigates it. (AM5 of lane3-240-reaudit;
 // mirror of lane4-179.)
 const e245=await fixture();
 yield {...checks};
 const e245Wizard=mountFirstRunExperience(root,{...e245.ports,productMode:'desktop'});
 const e245PressEscape=(el)=>{el.dispatchEvent(new KeyboardEvent('keydown',{key:'Escape',bubbles:true,cancelable:true}));};
 e245PressEscape(document.querySelector('.ordax-first-run'));
 await delay();
 checks.desktopEscapeOnWelcomeDoesNothing=document.querySelector('.ordax-first-run')?.dataset.firstRunStep==='welcome'
  && !!document.querySelector('.ordax-first-run')
  && e245.writes.length===0;
 await click('next');
 await click('account-local');
 await click('next');await click('next');await click('next');
 if(document.querySelector('.ordax-first-run')?.dataset.firstRunStep!=='ready')throw Error('Missing ready step');
 e245PressEscape(document.querySelector('.ordax-first-run'));
 await delay();
 checks.desktopEscapeOnReadyDoesNothing=document.querySelector('.ordax-first-run')?.dataset.firstRunStep==='ready'
  && !!document.querySelector('.ordax-first-run')
  && e245.writes.length===0;
 await click('finish');
 checks.desktopStillResponsiveAfterEscape=e245.state.completed===true
  && e245.writes.length===1;
 e245Wizard.destroy();

 // Enter on the device-name field does nothing: no onKeyDown branch
 // matches the field, so it neither submits nor renames; finish after
 // it still works. (AM6 of lane3-240-reaudit; mirror of lane4-180.)
 // The field only renders with a deviceProfile port (lane3-230).
 const n246=await fixture();
 let n246Name='OrdaX inicial', n246Calls=0;
 const n246Profile={schema:'ordax.device-profile-port/1',
  getSnapshot(){return {schema:'ordax.device-profile/1',devicePublicId:'ordax-12345678',displayName:n246Name};},
  async rename(name){n246Calls++;n246Name=name;return this.getSnapshot();}};
 const n246Wizard=mountFirstRunExperience(root,{...n246.ports,deviceProfile:n246Profile,productMode:'desktop'});
 await click('next');await click('account-local');await click('next');await click('next');await click('next');
 if(document.querySelector('.ordax-first-run')?.dataset.firstRunStep!=='ready')throw Error('Missing ready step');
 const n246Field=document.querySelector('[data-first-run-device-name]');
 n246Field.value='Meu   OrdaX';
 n246Field.dispatchEvent(new Event('input',{bubbles:true}));
 n246Field.dispatchEvent(new KeyboardEvent('keydown',{key:'Enter',bubbles:true,cancelable:true}));
 await delay();
 checks.desktopEnterOnDeviceNameDoesNothing=document.querySelector('.ordax-first-run')?.dataset.firstRunStep==='ready'
  && n246.writes.length===0 && n246Calls===0;
 await click('finish');
 checks.desktopFinishAfterEnterOnDeviceNameWorks=n246.state.completed===true
  && n246Calls===1 && n246Name==='Meu OrdaX';
 n246Wizard.destroy();

 // A saved es-ES locale is supported, so a Desktop relaunch honors it
 // and the receipt reads Spanish. (AM7 of lane3-240-reaudit; mirror of
 // the native resume proof.)
 const l247=await fixture();
 l247.ports.preferences.set('regional.locale','es-ES');
 const l247Cursor={schema:'ordax.first-run-cursor/1',
  load(){return {schema:'ordax.first-run-cursor/1',step:'account'};},
  async save(next){return {schema:'ordax.first-run-cursor/1',step:next};}};
 const l247Wizard=mountFirstRunExperience(root,{
  ...l247.ports,resumeCursor:l247Cursor,productMode:'desktop',
 });
 await delay();
 const l247RailLabels=()=>[...document.querySelectorAll('.ordax-first-run-steps li')].map((item)=>railStepLabel(item));
 checks.desktopResumeSavedSpanishLocaleHonored=document.querySelector('.ordax-first-run')?.dataset.firstRunStep==='account'
  && document.documentElement.lang==='es-ES'
  && l247RailLabels().join(',').startsWith('Idioma,Cuenta,');
 await click('account-local');await click('next');await click('next');await click('next');
 if(document.querySelector('.ordax-first-run')?.dataset.firstRunStep!=='ready')throw Error('Missing ready step');
 const l247ReceiptValue=(term)=>[...document.querySelectorAll('.ordax-first-run-summary dt')].find((item)=>item.textContent.trim()===term)?.nextElementSibling?.textContent.trim()??'';
 checks.desktopResumeSavedSpanishLocaleReceiptReadsSpanish=l247ReceiptValue('Idioma')==='Español';
 l247Wizard.destroy();

 // A saved time zone that is not a real IANA zone is ignored: on resume
 // the draft falls back to the detected zone, and a fresh mount
 // preselects the same fallback in the welcome selector. Real zones
 // outside Brazil (America/New_York) are supported now. (AM8 of
 // lane3-240-reaudit; mirror of lane4-170.)
 const z248=await fixture();
 z248.ports.preferences.set('regional.time-zone','Mars/Olympus');
 const z248Cursor={schema:'ordax.first-run-cursor/1',
  load(){return {schema:'ordax.first-run-cursor/1',step:'account'};},
  async save(next){return {schema:'ordax.first-run-cursor/1',step:next};}};
 const z248Wizard=mountFirstRunExperience(root,{
  ...z248.ports,resumeCursor:z248Cursor,productMode:'desktop',
 });
 await delay();
 await click('account-local');await click('next');await click('next');await click('next');
 if(document.querySelector('.ordax-first-run')?.dataset.firstRunStep!=='ready')throw Error('Missing ready step');
 const z248ReceiptValue=(term)=>[...document.querySelectorAll('.ordax-first-run-summary dt')].find((item)=>item.textContent.trim()===term)?.nextElementSibling?.textContent.trim()??'';
 checks.desktopResumeUnsupportedSavedTimeZoneFallsBackToDetected=z248ReceiptValue('Fuso')===Intl.DateTimeFormat().resolvedOptions().timeZone;
 z248Wizard.destroy();
 const z248Fresh=await fixture();
 z248Fresh.ports.preferences.set('regional.time-zone','Mars/Olympus');
 const z248FreshWizard=mountFirstRunExperience(root,{...z248Fresh.ports,productMode:'desktop'});
 await delay();
 checks.desktopFreshMountUnsupportedSavedTimeZoneSelectsDetected=document.querySelector('[data-first-run-time-zone]')?.value===Intl.DateTimeFormat().resolvedOptions().timeZone;
 z248FreshWizard.destroy();

 // Legacy "privacy"/"name" cursors are rejected at mount: validateFirstRunCursor
 // only accepts live journey steps, so the mount throws TypeError and
 // renders no overlay. (AM9 of lane3-240-reaudit; mirror of lane4-171.)
 // Desktop already pins bogus/ready (lane3-54); only privacy/name were
 // missing. In Chromium the smoke uses instanceof TypeError; jsdom
 // cross-realm instanceof is false, so the probe used error.name.
 let c249PrivacyThrew=false;
 const c249PrivacyCursor={schema:'ordax.first-run-cursor/1',
  load(){return {schema:'ordax.first-run-cursor/1',step:'privacy'};},
  async save(next){return {schema:'ordax.first-run-cursor/1',step:next};}};
 try {
  mountFirstRunExperience(root,{...(await fixture()).ports,resumeCursor:c249PrivacyCursor,productMode:'desktop'});
 } catch (error) { c249PrivacyThrew=error instanceof TypeError; }
 checks.desktopResumePrivacyCursorRejected=c249PrivacyThrew
  && document.querySelectorAll('.ordax-first-run').length===0;
 let c249NameThrew=false;
 const c249NameCursor={schema:'ordax.first-run-cursor/1',
  load(){return {schema:'ordax.first-run-cursor/1',step:'name'};},
  async save(next){return {schema:'ordax.first-run-cursor/1',step:next};}};
 try {
  mountFirstRunExperience(root,{...(await fixture()).ports,resumeCursor:c249NameCursor,productMode:'desktop'});
 } catch (error) { c249NameThrew=error instanceof TypeError; }
 checks.desktopResumeNameCursorRejected=c249NameThrew
  && document.querySelectorAll('.ordax-first-run').length===0;

 // Deselecting a default Space on Desktop drops the count and the primary
 // label, and the receipt tile; reselecting restores the three. Mirror of
 // lane2-117 (native): no desktopSpacesDeselect* check existed.
 const o251=await fixture();
 mountFirstRunExperience(root,{...o251.ports,productMode:'desktop'});
 await click('next');
 await click('account-local');
 await click('next');
 if(document.querySelector('.ordax-first-run')?.dataset.firstRunStep!=='spaces')throw Error('Missing desktop spaces step');
 const d251Count=()=>document.querySelector('.ordax-first-run-spaces-count')?.textContent.trim()??'';
 const d251Card=(id)=>document.querySelector('[data-space-id="'+id+'"]');
 const d251NextLabel=()=>get('next')?.textContent.trim()??'';
 const d251ReceiptValue=(term)=>[...document.querySelectorAll('.ordax-first-run-summary dt')].find((item)=>item.textContent.trim()===term)?.nextElementSibling?.textContent.trim()??'';
 const d251ReadyTiles=()=>[...document.querySelectorAll('.ordax-first-run-ready-space')].map((tile)=>tile.textContent.trim()).join(',');
 d251Card('work').click();await delay();
 checks.desktopSpacesDeselectDropsCountAndPrimary=d251Count()==='2 escolhidos' && d251NextLabel()==='Criar 2 Espaços'
  && d251Card('work')?.getAttribute('aria-pressed')==='false';
 d251Card('work').click();await delay();
 checks.desktopSpacesDeselectRestoresThree=d251Count()==='3 escolhidos' && d251NextLabel()==='Criar 3 Espaços'
  && d251Card('work')?.getAttribute('aria-pressed')==='true';
 d251Card('work').click();await delay();
 await click('next');await click('next');
 if(document.querySelector('.ordax-first-run')?.dataset.firstRunStep!=='ready')throw Error('Desktop spaces must lead to final review through aura');
 checks.desktopSpacesDeselectDropsReceiptTile=d251ReceiptValue('Espaços')==='2 sugestões escolhidas; ainda não criadas'
  && d251ReadyTiles()==='Pessoal,Criação';
 await click('finish');
 checks.desktopSpacesDeselectCompletes=o251.state.completed && o251.writes.length===1;

 // The ready primary label is mode-based: Desktop reads "Começar a usar o
 // OrdaX", native/USB reads "Entrar no OrdaX". Only the native label was
 // pinned; no desktopReadyPrimary* check existed. The label does not
 // depend on the account: it is the same with a signed-in session.
 const o252=await fixture();
 mountFirstRunExperience(root,{...o252.ports,productMode:'desktop'});
 await click('next');
 await click('account-local');
 await click('next');await click('next');await click('next');
 if(document.querySelector('.ordax-first-run')?.dataset.firstRunStep!=='ready')throw Error('Missing desktop ready step');
 const d252LocalLabel=get('finish')?.textContent.trim()==='Começar a usar o OrdaX';
 await click('finish');
 checks.desktopReadyPrimaryReadsStartUsing=d252LocalLabel && o252.state.completed && o252.writes.length===1;
 const o252s=await fixture({identity:true});
 const o252sWizard=mountFirstRunExperience(root,{...o252s.ports,productMode:'desktop'});
 await click('next');
 if(document.querySelector('.ordax-first-run')?.dataset.firstRunStep!=='account')throw Error('Missing desktop account step');
 await click('account-identity');
 await click('next');await click('next');await click('next');
 if(document.querySelector('.ordax-first-run')?.dataset.firstRunStep!=='ready')throw Error('Missing desktop ready step with account');
 checks.desktopSignedInReadyPrimaryReadsStartUsing=get('finish')?.textContent.trim()==='Começar a usar o OrdaX';
 o252sWizard.destroy();

 // The two fixed Aura rows render their value as a badge: "sempre" in
 // pt-BR ("always" in en-US, already pinned by
 // desktopEnglishAuraFixedRowsReadAlways). No desktopAuraFixedRows*
 // check existed for the pt-BR text.
 const o253=await fixture();
 const o253Wizard=mountFirstRunExperience(root,{...o253.ports,productMode:'desktop'});
 await click('next');
 await click('account-local');
 await click('next');await click('next');
 if(document.querySelector('.ordax-first-run')?.dataset.firstRunStep!=='aura')throw Error('Missing desktop aura step');
 checks.desktopAuraFixedRowsReadSempre=[...document.querySelectorAll('.ordax-first-run-aura-fixed')].map((node)=>node.textContent.trim()).join(',')==='sempre,sempre';
 checks.desktopAuraFixedRowsAreTwo=document.querySelectorAll('.ordax-first-run-aura-fixed').length===2;
 o253Wizard.destroy();

 // The back button renders when stepIndex > 0 and the wizard is not
 // finishing — on Desktop that is account, security, spaces, aura and
 // ready; never on welcome. Only desktopBackButtonPresentOnAura pinned
 // one step.
 const o254=await fixture();
 const o254Wizard=mountFirstRunExperience(root,{...o254.ports,productMode:'desktop'});
 const d254Step=()=>document.querySelector('.ordax-first-run')?.dataset.firstRunStep??'';
 const d254BackReady=()=>get('back')!==null && get('back')?.disabled===false;
 const d254NoBackAtStart=get('back')===null && d254Step()==='welcome';
 await click('next');
 const d254BackOnAccount=d254BackReady() && d254Step()==='account';
 await click('account-local');
 const d254BackOnSecurity=d254BackReady() && d254Step()==='security';
 await click('next');
 const d254BackOnSpaces=d254BackReady() && d254Step()==='spaces';
 await click('next');
 const d254BackOnAura=d254BackReady() && d254Step()==='aura';
 await click('next');
 if(d254Step()!=='ready')throw Error('Missing desktop ready step');
 const d254BackOnReady=d254BackReady();
 checks.desktopBackPresentOnMiddleSteps=d254BackOnAccount && d254BackOnSecurity && d254BackOnSpaces && d254BackOnAura;
 await click('back');
 checks.desktopBackPresentOnReadyAndReturns=d254BackOnReady && d254Step()==='aura' && d254BackReady();
 await click('back');await click('back');await click('back');await click('back');
 checks.desktopBackAbsentOnWelcome=d254NoBackAtStart && d254Step()==='welcome' && get('back')===null;
 o254Wizard.destroy();

 // The welcome language select offers the five MVP locales. No
 // desktopWelcomeLocaleOptions* check existed. (Labels are read from
 // LOCALE_LABELS, not assumed.)
 const o255=await fixture();
 const o255Wizard=mountFirstRunExperience(root,{...o255.ports,productMode:'desktop'});
 checks.desktopWelcomeLocaleOptionsAreMvpFive=[...document.querySelector('[data-first-run-locale]').options].map((option)=>option.value+'='+option.textContent.trim()).join('|')==='pt-BR=Português (Brasil)|en-US=English (United States)|es-ES=Español|de-DE=Deutsch|fr-FR=Français';
 checks.desktopWelcomeLocaleStartsPtBR=document.querySelector('[data-first-run-locale]').value==='pt-BR';
 o255Wizard.destroy();

 // A successful finish closes the wizard: close() removes the overlay
 // after the save is confirmed, and a fresh mount afterwards has exactly
 // one overlay. Only destroy-based removal was pinned
 // (desktopDestroyRemovesOverlayAndRestoresRoot); no desktopFinish*
 // overlay check existed. (Root restoration via `inert` is NOT pinned
 // here — jsdom has no IDL `inert`.)
 const o256=await fixture();
 mountFirstRunExperience(root,{...o256.ports,productMode:'desktop'});
 await click('next');
 await click('account-local');
 await click('next');await click('next');await click('next');
 if(document.querySelector('.ordax-first-run')?.dataset.firstRunStep!=='ready')throw Error('Missing desktop ready step');
 const d256OverlayBeforeFinish=document.querySelector('.ordax-first-run')!==null;
 await click('finish');
 checks.desktopFinishRemovesOverlay=d256OverlayBeforeFinish && o256.state.completed && o256.writes.length===1
  && document.querySelector('.ordax-first-run')===null;
 const o256Again=await fixture();
 const o256AgainWizard=mountFirstRunExperience(root,{...o256Again.ports,productMode:'desktop'});
 await delay();
 checks.desktopFreshMountAfterFinishHasOneOverlay=document.querySelectorAll('.ordax-first-run').length===1
  && document.querySelector('.ordax-first-run')?.dataset.firstRunStep==='welcome';
 o256AgainWizard.destroy();

 // The Desktop English flow was only proved on the rail and the shown
 // review: the persisted receipt must keep the English locale, the
 // detected zone and the local-only mode, like the native flow.
 yield {...checks};
 const ao258English=await fixture();
 mountFirstRunExperience(root,{...ao258English.ports,productMode:'desktop'});
 const ao258Locale=document.querySelector('[data-first-run-locale]');
 if(!ao258Locale)throw Error('Missing welcome language selector');
 ao258Locale.value='en-US';
 ao258Locale.dispatchEvent(new Event('change',{bubbles:true}));
 await delay();
 const ao258Zone=(()=>{const z=Intl.DateTimeFormat().resolvedOptions().timeZone;return z;})();
 await click('next');await click('account-local');await click('next');await click('next');await click('next');
 if(document.querySelector('.ordax-first-run')?.dataset.firstRunStep!=='ready')throw Error('Missing desktop ready step');
 await click('finish');
 checks.desktopFinishReceiptPersistsEnglishLocale=ao258English.state.completed===true && ao258English.state.locale==='en-US' && ao258English.writes.length===1;
 checks.desktopFinishReceiptPersistsEnglishModeAndZone=ao258English.state.schema==='ordax.first-run-state/1' && ao258English.state.timeZone===ao258Zone && ao258English.state.accountMode==='local-only';

 // Changing the time zone on the Desktop welcome must reach the
 // persisted receipt: the saved state keeps the selected zone, like
 // the native flow.
 const ao259Zone=await fixture();
 mountFirstRunExperience(root,{...ao259Zone.ports,productMode:'desktop'});
 const ao259Select=document.querySelector('[data-first-run-time-zone]');
 if(!ao259Select)throw Error('Missing welcome time-zone selector');
 ao259Select.value='America/Manaus';
 ao259Select.dispatchEvent(new Event('change',{bubbles:true}));
 await delay();
 await click('next');await click('account-local');await click('next');await click('next');await click('next');
 if(document.querySelector('.ordax-first-run')?.dataset.firstRunStep!=='ready')throw Error('Missing desktop ready step');
 await click('finish');
 checks.desktopFinishReceiptPersistsSelectedTimeZone=ao259Zone.state.timeZone==='America/Manaus' && ao259Zone.state.completed===true && ao259Zone.writes.length===1;

 // The Desktop flow only asserts completion and one write: the persisted
 // receipt must carry the terms identity (document, draft version,
 // status, acceptance) with exactly four keys, like the native flow.
 const ao260Terms=await fixture();
 mountFirstRunExperience(root,{...ao260Terms.ports,productMode:'desktop'});
 await click('next');await click('account-local');await click('next');await click('next');await click('next');
 if(document.querySelector('.ordax-first-run')?.dataset.firstRunStep!=='ready')throw Error('Missing desktop ready step');
 await click('finish');
 checks.desktopFinishReceiptPersistsTermsIdentity=ao260Terms.state.systemTerms?.documentId==='ordax-os-terms' && ao260Terms.state.systemTerms?.version==='draft-2026-10-20' && ao260Terms.state.systemTerms?.status==='draft' && ao260Terms.state.systemTerms?.accepted===true;
 checks.desktopFinishReceiptTermsKeysAreExact=Object.keys(ao260Terms.state.systemTerms||{}).sort().join(',')==='accepted,documentId,status,version';

 // The English Desktop flow must write the regional preferences in
 // English too, not only the persisted receipt: locale en-US and the
 // detected zone.
 const ao261English=await fixture();
 mountFirstRunExperience(root,{...ao261English.ports,productMode:'desktop'});
 const ao261Locale=document.querySelector('[data-first-run-locale]');
 if(!ao261Locale)throw Error('Missing welcome language selector');
 ao261Locale.value='en-US';
 ao261Locale.dispatchEvent(new Event('change',{bubbles:true}));
 await delay();
 const ao261Zone=(()=>{const z=Intl.DateTimeFormat().resolvedOptions().timeZone;return z;})();
 await click('next');await click('account-local');await click('next');await click('next');await click('next');
 if(document.querySelector('.ordax-first-run')?.dataset.firstRunStep!=='ready')throw Error('Missing desktop ready step');
 await click('finish');
 checks.desktopFinishWritesEnglishRegionalPrefs=ao261English.prefs['regional.locale']==='en-US' && ao261English.prefs['regional.time-zone']===ao261Zone;

 // The Desktop sign-in flow only asserts identity mode and one write:
 // the persisted receipt must keep identity mode with the pt-BR locale,
 // the detected zone and the terms identity.
 const ao262Identity=await fixture({identity:true});
 mountFirstRunExperience(root,{...ao262Identity.ports,productMode:'desktop'});
 await click('next');await click('account-identity');await click('next');await click('next');await click('next');
 if(document.querySelector('.ordax-first-run')?.dataset.firstRunStep!=='ready')throw Error('Missing desktop ready step with account');
 const ao262Zone=(()=>{const z=Intl.DateTimeFormat().resolvedOptions().timeZone;return z;})();
 await click('finish');
 checks.desktopFinishReceiptPersistsIdentityMode=ao262Identity.state.completed===true && ao262Identity.state.accountMode==='identity' && ao262Identity.writes.length===1;
 checks.desktopFinishReceiptPersistsIdentityLocaleZoneTerms=ao262Identity.state.locale==='pt-BR' && ao262Identity.state.timeZone===ao262Zone && ao262Identity.state.systemTerms?.documentId==='ordax-os-terms' && ao262Identity.state.systemTerms?.version==='draft-2026-10-20';

 // The Desktop manage link was only proved as text: with a signed-in
 // session it must point at the account page and open in a new tab
 // without an opener, like the native link.
 const aq264Identity=await fixture({identity:true});
 const aq264Wizard=mountFirstRunExperience(root,{...aq264Identity.ports,productMode:'desktop'});
 await click('next');
 const aq264Link=document.querySelector('.ordax-first-run-account-link');
 if(!aq264Link)throw Error('Missing desktop manage link');
 checks.desktopManageLinkHrefReadsAccount=aq264Link.getAttribute('href')==='https://ordax.com.br/conta/';
 checks.desktopManageLinkOpensBlankWithNoopener=aq264Link.target==='_blank' && aq264Link.rel==='noopener noreferrer';
 aq264Wizard.destroy();

 // The Desktop documents links were only proved as a summary: in the
 // signed-out sign-in mode both links must point at their documents and
 // open in a new tab without an opener, like the native links.
 const aq265SignedOut=await fixture({signedOut:true});
 const aq265Wizard=mountFirstRunExperience(root,{...aq265SignedOut.ports,productMode:'desktop'});
 await click('next');
 const aq265Docs=document.querySelector('.ordax-first-run-account-documents');
 if(!aq265Docs)throw Error('Missing desktop account documents');
 const aq265Links=[...aq265Docs.querySelectorAll('a')];
 if(aq265Links.length!==2)throw Error('Missing desktop documents links');
 checks.desktopDocumentsTermsLinkOpensBlank=aq265Links[0].textContent.trim()==='Termos' && aq265Links[0].getAttribute('href')==='https://ordax.com.br/termos/' && aq265Links[0].target==='_blank' && aq265Links[0].rel==='noopener noreferrer';
 checks.desktopDocumentsPrivacyLinkOpensBlank=aq265Links[1].textContent.trim()==='Privacidade' && aq265Links[1].getAttribute('href')==='https://ordax.com.br/privacidade/' && aq265Links[1].target==='_blank' && aq265Links[1].rel==='noopener noreferrer';
 aq265Wizard.destroy();

 // The Desktop hosted signup link was only proved as text: with public
 // registration authorized it must point at the signup page and open in
 // a new tab without an opener, like the native link.
 const aq266SignedOut=await fixture({signedOut:true,publicSignupEnabled:true});
 const aq266Wizard=mountFirstRunExperience(root,{...aq266SignedOut.ports,productMode:'desktop'});
 await click('next');
 const aq266Link=document.querySelector('[data-first-run-hosted-signup]');
 if(!aq266Link)throw Error('Missing desktop hosted signup link');
 checks.desktopHostedSignupLinkHrefReadsCadastro=aq266Link.getAttribute('href')==='https://ordax.com.br/cadastro/';
 checks.desktopHostedSignupLinkOpensBlankWithNoopener=aq266Link.target==='_blank' && aq266Link.rel==='noopener noreferrer';
 aq266Wizard.destroy();

 // The Desktop footer parent was proved for welcome, spaces, aura, ready
 // and security — never for account: on the account step the footer must
 // live in the step panel, like the native footer.
 const aq267SignedOut=await fixture({signedOut:true});
 const aq267Wizard=mountFirstRunExperience(root,{...aq267SignedOut.ports,productMode:'desktop'});
 await click('next');
 const aq267Footer=document.querySelector('.ordax-first-run-footer');
 if(!aq267Footer)throw Error('Missing desktop footer on account step');
 checks.desktopAccountFooterParentIsStepPanel=aq267Footer.parentElement?.classList.contains('ordax-first-run-step-panel')===true && aq267Footer.parentElement?.classList.contains('ordax-first-run-card')===false;
 aq267Wizard.destroy();

 // The Desktop documents links were only proved in pt-BR: in en-US the
 // summary and both links must read in English and keep opening in a new
 // tab, like the native documents.
 const aq268SignedOut=await fixture({signedOut:true});
 const aq268Wizard=mountFirstRunExperience(root,{...aq268SignedOut.ports,productMode:'desktop'});
 const aq268Locale=document.querySelector('[data-first-run-locale]');
 if(!aq268Locale)throw Error('Missing welcome language selector');
 aq268Locale.value='en-US';
 aq268Locale.dispatchEvent(new Event('change',{bubbles:true}));
 await delay();
 await click('next');
 const aq268Docs=document.querySelector('.ordax-first-run-account-documents');
 if(!aq268Docs)throw Error('Missing desktop account documents in en-US');
 const aq268Links=[...aq268Docs.querySelectorAll('a')];
 if(aq268Links.length!==2)throw Error('Missing desktop documents links in en-US');
 checks.desktopDocumentsSummaryReadsEnglish=aq268Docs.querySelector('summary')?.textContent.trim()==='Terms and privacy';
 checks.desktopDocumentsLinksReadEnglish=aq268Links[0].textContent.trim()==='Terms' && aq268Links[1].textContent.trim()==='Privacy' && aq268Links[0].target==='_blank' && aq268Links[1].target==='_blank';
 aq268Wizard.destroy();

 // Enter must not submit the Desktop sign-in while an IME composition is
 // in flight: shouldSubmitTextInputOnEnter returns false while
 // isComposing is true or keyCode is 229 (keyboard-submit.mjs). The
 // native mirror (lane4-201) pins the guard only for the Wi-Fi password.
 const desktopImeSignInPressEnter=(field,init)=>{field.dispatchEvent(new KeyboardEvent('keydown',Object.assign({key:'Enter',bubbles:true},init||{})));};
 const desktopImeSignInFixture=await fixture({signedOut:true,workingCredentials:true,registerAction:true});
 const desktopImeSignInWizard=mountFirstRunExperience(root,{...desktopImeSignInFixture.ports,productMode:'desktop'});
 await click('next');await delay();
 // identityEmailField/identityPasswordField are only declared later in
 // this scenario; use local readers to stay out of TDZ.
 const desktopImeSignInEmailField=()=>document.querySelector('[data-first-run-identity-email]');
 const desktopImeSignInPasswordField=()=>document.querySelector('[data-first-run-identity-password]');
 const desktopImeSignInTypeIdentity=(field,value)=>{field.value=value;field.dispatchEvent(new Event('input',{bubbles:true}));};
 if(desktopImeSignInEmailField()===null)throw Error('Missing desktop sign-in form');
 desktopImeSignInTypeIdentity(desktopImeSignInEmailField(),'prova@ordax.com.br');
 desktopImeSignInTypeIdentity(desktopImeSignInPasswordField(),'senha-certa-1');
 desktopImeSignInPressEnter(desktopImeSignInPasswordField(),{keyCode:229});
 await delay();
 checks.desktopEnterDuringImeKeyCode229DoesNotSignIn=desktopImeSignInFixture.identitySignInCalls===0
  && document.querySelector('.ordax-first-run')?.dataset.firstRunStep==='account';
 desktopImeSignInPressEnter(desktopImeSignInPasswordField(),{isComposing:true});
 await delay();
 checks.desktopEnterDuringImeIsComposingDoesNotSignIn=desktopImeSignInFixture.identitySignInCalls===0
  && document.querySelector('.ordax-first-run')?.dataset.firstRunStep==='account';
 desktopImeSignInWizard.destroy();

 // Enter must not advance the Desktop PIN setup while an IME composition
 // is in flight: shouldSubmitTextInputOnEnter returns false while
 // isComposing is true or keyCode is 229 (keyboard-submit.mjs). Same
 // guard as AR1, on the security step (onKeyDown dispatches `next` in
 // first-run.mjs:1862-1867).
 const desktopImePinPressEnter=(field,init)=>{field.dispatchEvent(new KeyboardEvent('keydown',Object.assign({key:'Enter',bubbles:true},init||{})));};
 const desktopImePinFixture=await fixture({localSession:true});
 const desktopImePinWizard=mountFirstRunExperience(root,{...desktopImePinFixture.ports,productMode:'desktop'});
 await click('next');await click('account-local');
 if(document.querySelector('.ordax-first-run')?.dataset.firstRunStep!=='security')throw Error('Missing desktop security step');
 // secretField/confirmField are only declared later in this scenario;
 // use local readers to stay out of TDZ.
 const desktopImePinSecretField=()=>document.querySelector('[data-first-run-local-session-secret]');
 const desktopImePinConfirmField=()=>document.querySelector('[data-first-run-local-session-confirm]');
 const desktopImePinTypeSecret=(field,value)=>{field.value=value;field.dispatchEvent(new Event('input',{bubbles:true}));};
 desktopImePinTypeSecret(desktopImePinSecretField(),'123456');
 desktopImePinTypeSecret(desktopImePinConfirmField(),'123456');
 desktopImePinPressEnter(desktopImePinSecretField(),{keyCode:229});
 await delay();
 checks.desktopEnterDuringImeKeyCode229DoesNotAdvancePin=desktopImePinFixture.localSessionConfigureCalls===0
  && document.querySelector('.ordax-first-run')?.dataset.firstRunStep==='security';
 desktopImePinPressEnter(desktopImePinSecretField(),{isComposing:true});
 await delay();
 checks.desktopEnterDuringImeIsComposingDoesNotAdvancePin=desktopImePinFixture.localSessionConfigureCalls===0
  && document.querySelector('.ordax-first-run')?.dataset.firstRunStep==='security';
 desktopImePinWizard.destroy();

 // Enter on the PIN confirm field with a mismatch must show validation,
 // not configure: lane3-57 pins confirm+valid and secret+mismatch, but
 // confirm+mismatch via Enter was never pressed (continueSecurity
 // validates secret===confirm in first-run.mjs:1382).
 const desktopEnterMismatchPressEnter=(field)=>{field.dispatchEvent(new KeyboardEvent('keydown',{key:'Enter',bubbles:true}));};
 const desktopEnterMismatchFixture=await fixture({localSession:true});
 yield {...checks};
 const desktopEnterMismatchWizard=mountFirstRunExperience(root,{...desktopEnterMismatchFixture.ports,productMode:'desktop'});
 await click('next');await click('account-local');
 if(document.querySelector('.ordax-first-run')?.dataset.firstRunStep!=='security')throw Error('Missing desktop security step');
 // secretField/confirmField are only declared later in this scenario;
 // use local readers to stay out of TDZ.
 const desktopEnterMismatchSecretField=()=>document.querySelector('[data-first-run-local-session-secret]');
 const desktopEnterMismatchConfirmField=()=>document.querySelector('[data-first-run-local-session-confirm]');
 const desktopEnterMismatchTypeSecret=(field,value)=>{field.value=value;field.dispatchEvent(new Event('input',{bubbles:true}));};
 desktopEnterMismatchTypeSecret(desktopEnterMismatchSecretField(),'123456');
 desktopEnterMismatchTypeSecret(desktopEnterMismatchConfirmField(),'654321');
 desktopEnterMismatchPressEnter(desktopEnterMismatchConfirmField());
 await delay();
 checks.desktopEnterConfirmMismatchStaysOnSecurity=document.querySelector('.ordax-first-run')?.dataset.firstRunStep==='security'
  && desktopEnterMismatchFixture.localSessionConfigureCalls===0;
 checks.desktopEnterConfirmMismatchShowsFeedback=document.querySelector('#ordax-first-run-local-feedback')?.textContent.includes('Use exatamente 6 dígitos e repita o mesmo PIN.');
 checks.desktopEnterConfirmMismatchFocusesConfirm=document.activeElement===desktopEnterMismatchConfirmField();
 desktopEnterMismatchWizard.destroy();

 // Tab must never leave the Desktop wizard overlay: trapFirstRunKeyboardFocus
 // (first-run-keyboard-focus.mjs, called in first-run.mjs:1845-1848) wraps
 // focus between the overlay's tabbable controls. No Tab/trap check exists
 // anywhere in the inventory. The assertion is only "focus stays inside
 // the overlay": in jsdom the candidate list is empty (no layout rects) so
 // the trap focuses the overlay; in Chromium it wraps between real
 // candidates. Either way the focus never leaves the overlay, so no wrap
 // target and no defaultPrevented are asserted here.
 const desktopTabTrapPressTab=(field,shift)=>{field.dispatchEvent(new KeyboardEvent('keydown',{key:'Tab',shiftKey:!!shift,bubbles:true}));};
 const desktopTabTrapFixture=await fixture();
 const desktopTabTrapWizard=mountFirstRunExperience(root,{...desktopTabTrapFixture.ports,productMode:'desktop'});
 const desktopTabTrapLocale=()=>document.querySelector('[data-first-run-locale]');
 if(desktopTabTrapLocale()===null)throw Error('Missing welcome language selector');
 desktopTabTrapLocale().focus();
 desktopTabTrapPressTab(desktopTabTrapLocale(),false);
 await delay();
 checks.desktopTabStaysInsideOverlay=(()=>{const overlay=document.querySelector('.ordax-first-run');return !!overlay && overlay.contains(document.activeElement);})();
 desktopTabTrapPressTab(document.activeElement,true);
 await delay();
 checks.desktopShiftTabStaysInsideOverlay=(()=>{const overlay=document.querySelector('.ordax-first-run');return !!overlay && overlay.contains(document.activeElement);})();
 desktopTabTrapWizard.destroy();

 // Desktop mirror of the lane3-127 register Enter: the onKeyDown selector
 // covers both the email and the password field (first-run.mjs:1857),
 // but lane3-127 only ever pressed Enter on the password field, and
 // lane3-57 only ever pressed it on the email field in sign-in mode.
 // With legal acceptance checked, Enter on the register email field must
 // call register once and keep the local-only choice available.
 let desktopEnterEmailRegisterCalls=0;
 const desktopEnterEmailRegisterCredentials={
  schema:'ordax.identity-credentials/1',
  async signIn(){throw Error('Sign-in not used in this proof');},
  async register(){
   desktopEnterEmailRegisterCalls+=1;
   return {confirmationRequired:true};
  },
  async registrationPolicy(){return {
   $schema:'prototype-ordax.registration-legal-policy/1',active:true,registrationEnabled:true,publicRegistrationEnabled:true,
   policyId:'11111111-1111-4111-8111-111111111111',
   terms:{version:'2026-01-01',effectiveDate:'2026-01-01',sha256:'a'.repeat(64),url:'https://ordax.example/termos'},
   privacy:{version:'2026-01-01',effectiveDate:'2026-01-01',sha256:'b'.repeat(64),url:'https://ordax.example/privacidade'},
  };},
 };
 const desktopEnterEmailRegisterActions={
  schema:'ordax.identity-actions/1',
  getSnapshot:()=>({supportedActions:['sign-in','register']}),
  subscribe(listener){listener(this.getSnapshot());return ()=>{};},
  async execute(action){if(action!=='sign-out')throw Error('unavailable proof identity');},
 };
 const desktopEnterEmailRegisterFixture=await fixture({signedOut:true});
 const desktopEnterEmailRegisterWizard=mountFirstRunExperience(root,{...desktopEnterEmailRegisterFixture.ports,identityCredentials:desktopEnterEmailRegisterCredentials,identityActions:desktopEnterEmailRegisterActions,productMode:'desktop'});
 await click('next');
 get('account-mode').click();await delay();
 const desktopEnterEmailRegisterType=(selector,value)=>{const field=document.querySelector(selector);field.value=value;field.dispatchEvent(new Event('input',{bubbles:true}));};
 desktopEnterEmailRegisterType('[data-first-run-identity-email]','proof@ordax.example');
 desktopEnterEmailRegisterType('[data-first-run-identity-password]','proof-password');
 const desktopEnterEmailRegisterLegal=()=>document.querySelector('[data-first-run-registration-legal-acceptance]');
 desktopEnterEmailRegisterLegal().checked=true;desktopEnterEmailRegisterLegal().dispatchEvent(new Event('change',{bubbles:true}));await delay();
 // The acceptance change re-renders the panel: re-query the email field.
 document.querySelector('[data-first-run-identity-email]').dispatchEvent(new KeyboardEvent('keydown',{key:'Enter',bubbles:true}));
 await delay();
 checks.desktopEnterEmailSubmitsRegistration=desktopEnterEmailRegisterCalls===1
  && document.querySelector('.ordax-first-run')?.dataset.firstRunStep==='account'
  && document.querySelector('#ordax-first-run-identity-feedback')?.textContent?.includes('Cadastro recebido. Confirme seu e-mail para entrar.')
  && desktopEnterEmailRegisterFixture.writes.length===0;
 checks.desktopEnterEmailRegistrationKeepsLocalAvailable=!!get('account-local')&&!get('account-local').disabled;
 desktopEnterEmailRegisterWizard.destroy();

 // The security step subscribes to the local-session authority, but the
 // smoke only proved a mount that starts configured (lane3-2) and the
 // native step reacting to an external change (lane4-197/M3): nothing
 // proved the Desktop step reacts when the credential is configured or
 // removed outside the wizard, with the wizard standing on the step.
 const as276LocalSession=await fixture({localSession:true});
 const as276LocalSessionFirst=mountFirstRunExperience(root,{...as276LocalSession.ports,productMode:'desktop'});
 await click('next');await click('account-local');
 if(document.querySelector('.ordax-first-run')?.dataset.firstRunStep!=='security')throw Error('Missing desktop security step');
 await as276LocalSession.ports.localSession.configureCredential('123456');await delay();
 checks.desktopExternalLocalSessionConfigureShowsPanel=document.querySelector('.ordax-first-run-account strong')?.textContent.trim()==='Bloqueio local configurado'
  && !document.querySelector('[data-first-run-local-session-secret]')
  && as276LocalSession.writes.length===0;
 await as276LocalSession.ports.localSession.removeCredential();await delay();
 checks.desktopExternalLocalSessionRemoveRestoresForm=!!document.querySelector('[data-first-run-local-session-secret]')
  && !document.querySelector('.ordax-first-run-account strong')
  && as276LocalSession.writes.length===0;
 as276LocalSessionFirst.destroy();

 // AU1 (lane3-282): the Desktop space cards must read their own state —
 // the full five-card pressed/selected map at mount, the ✓ marker only on
 // the selected cards, and a toggle-back that restores the initial map.
 // lane3-133 reads only work=true/study=false by default plus study=true
 // after one toggle; the other three cards, the marker and the return were
 // never read.
 const au283=await fixture({});
 const au283Wizard=mountFirstRunExperience(root,{...au283.ports,productMode:'desktop'});
 await click('next');await click('account-local');await click('next');
 if(document.querySelector('.ordax-first-run')?.dataset.firstRunStep!=='spaces')throw Error('Missing desktop spaces step');
 const au283Card=(id)=>document.querySelector('[data-space-id="'+id+'"]');
 const au283Map=()=>['work','personal','creation','study','family'].map((id)=>id+':'+au283Card(id)?.getAttribute('aria-pressed')+':'+au283Card(id)?.dataset.selected).join(',');
 const au283Markers=()=>['work','personal','creation','study','family'].map((id)=>au283Card(id)?.querySelector('.ordax-first-run-space-marker')?.textContent??'').join(',');
 const au283Count=()=>document.querySelector('.ordax-first-run-spaces-count')?.textContent.trim()??'';
 checks.desktopSpaceCardsFullMapAtMount=au283Map()==='work:true:true,personal:true:true,creation:true:true,study:false:false,family:false:false'
  && au283Markers()==='✓,✓,✓,,'
  && au283Count()==='3 escolhidos';
 au283Card('study').click();await delay();
 const au283Toggled=au283Map()==='work:true:true,personal:true:true,creation:true:true,study:true:true,family:false:false'
  && au283Count()==='4 escolhidos' && au283Card('study')?.querySelector('.ordax-first-run-space-marker')?.textContent==='✓';
 au283Card('study').click();await delay();
 checks.desktopSpaceCardsToggleBackRestores=au283Toggled
  && au283Map()==='work:true:true,personal:true:true,creation:true:true,study:false:false,family:false:false'
  && au283Markers()==='✓,✓,✓,,'
  && au283Count()==='3 escolhidos';
 au283Wizard.destroy();

 // With no spaces selected, the Desktop review still shows the "Seus
 // Espaços" title but no preview tiles; re-selecting one space shows
 // exactly that tile. The receipt line alone is pinned by lane3-28.
 const av289=await fixture({});
 const av289Wizard=mountFirstRunExperience(root,{...av289.ports,productMode:'desktop'});
 await click('next');await click('account-local');
 if(document.querySelector('.ordax-first-run')?.dataset.firstRunStep!=='security')throw Error('Missing desktop security step');
 await click('next');
 if(document.querySelector('.ordax-first-run')?.dataset.firstRunStep!=='spaces')throw Error('Missing desktop spaces step');
 const av289Card=(id)=>document.querySelector('[data-space-id="'+id+'"]');
 const av289Tiles=()=>[...document.querySelectorAll('.ordax-first-run-ready-space')];
 av289Card('work').click();await delay();
 av289Card('personal').click();await delay();
 av289Card('creation').click();await delay();
 av289Card('work').click();await delay();
 await click('next');await click('next');
 if(document.querySelector('.ordax-first-run')?.dataset.firstRunStep!=='ready')throw Error('Missing desktop ready step');
 checks.desktopOneSpacePreviewHasOneTile=av289Tiles().length===1 && av289Tiles()[0]?.textContent.trim()==='Trabalho';
 await click('back');await delay();
 await click('back');await delay();
 if(document.querySelector('.ordax-first-run')?.dataset.firstRunStep!=='spaces')throw Error('Back from desktop ready must return to spaces');
 av289Card('work').click();await delay();
 await click('next');await click('next');
 if(document.querySelector('.ordax-first-run')?.dataset.firstRunStep!=='ready')throw Error('Missing desktop ready step after toggle-back');
 const av289ReceiptValue=(term)=>[...document.querySelectorAll('.ordax-first-run-summary dt')].find((item)=>item.textContent.trim()===term)?.nextElementSibling?.textContent.trim()??'';
 checks.desktopZeroSpacesPreviewHasTitleNoTiles=document.querySelector('.ordax-first-run-ready-spaces-title')?.textContent.trim()==='Seus Espaços'
  && av289Tiles().length===0
  && av289ReceiptValue('Espaços')==='0 sugestões escolhidas; ainda não criadas';
 av289Wizard.destroy();

 // Signing in and then configuring a PIN must show BOTH the configured
 // lock and the signed-in account on the Desktop ready receipt: the PIN
 // receipt (lane3-13) pins Bloqueio with a local-only account and the
 // sign-in receipt (lane4-14) pins Conta with Bloqueio unconfigured.
 const aw294EmailField=()=>document.querySelector('[data-first-run-identity-email]');
 const aw294PasswordField=()=>document.querySelector('[data-first-run-identity-password]');
 const aw294TypeIdentity=(field,value)=>{field.value=value;field.dispatchEvent(new Event('input',{bubbles:true}));};
 const aw294SecretField=()=>document.querySelector('[data-first-run-local-session-secret]');
 const aw294ConfirmField=()=>document.querySelector('[data-first-run-local-session-confirm]');
 const aw294TypeSecret=(field,value)=>{field.value=value;field.dispatchEvent(new Event('input',{bubbles:true}));};
 const aw294ReceiptValue=(term)=>[...document.querySelectorAll('.ordax-first-run-summary dt')].find((item)=>item.textContent.trim()===term)?.nextElementSibling?.textContent.trim()??'';
 const aw294SignIn=async()=>{
  await click('next');
  if(document.querySelector('.ordax-first-run')?.dataset.firstRunStep!=='account')throw Error('Missing desktop account step');
  aw294TypeIdentity(aw294EmailField(),'prova@ordax.com.br');
  aw294TypeIdentity(aw294PasswordField(),'senha-certa-1');
  await click('account-sign-in');await delay();
  if(!document.querySelector('.ordax-first-run-account-identity')?.textContent.includes('Proof User'))throw Error('Desktop sign-in must publish session');
  await click('account-identity');
  if(document.querySelector('.ordax-first-run')?.dataset.firstRunStep!=='security')throw Error('Missing desktop security step');
 };
 const aw294=await fixture({signedOut:true,workingCredentials:true,registerAction:true,localSession:true});
 const aw294Wizard=mountFirstRunExperience(root,{...aw294.ports,productMode:'desktop'});
 await aw294SignIn();
 aw294TypeSecret(aw294SecretField(),'123456');
 aw294TypeSecret(aw294ConfirmField(),'123456');
 await click('next');
 if(document.querySelector('.ordax-first-run')?.dataset.firstRunStep!=='spaces')throw Error('Missing desktop spaces step');
 await click('next');await click('next');
 if(document.querySelector('.ordax-first-run')?.dataset.firstRunStep!=='ready')throw Error('Missing desktop ready step');
 checks.desktopSignInPinReceiptShowsLockAndAccount=aw294ReceiptValue('Bloqueio')==='PIN/senha local'
  && aw294ReceiptValue('Conta')==='Proof User'
  && aw294ReceiptValue('Execução')==='OrdaX Desktop';
 await click('finish');
 checks.desktopSignInPinCompletesAsIdentity=aw294.state.completed && aw294.state.accountMode==='identity' && aw294.writes.length===1;
 aw294Wizard.destroy();

 // The Desktop review reuses the same ready step, so the optional device
 // name field must carry the same attributes as on native: a text input,
 // 120 characters max, no autocomplete (lane2-41, T2, proves the native
 // side; lane3-21 proves the field renders on Desktop).
 const desktopNameAttr=await fixture();
 let desktopNameAttrCurrent='OrdaX inicial';
 const desktopNameAttrProfile={
   schema:'ordax.device-profile-port/1',
   getSnapshot(){return {schema:'ordax.device-profile/1',devicePublicId:'ordax-12345678',displayName:desktopNameAttrCurrent};},
   async rename(name){desktopNameAttrCurrent=name;return this.getSnapshot();},
 };
 const desktopNameAttrWizard=mountFirstRunExperience(root,{...desktopNameAttr.ports,deviceProfile:desktopNameAttrProfile,productMode:'desktop'});
 await click('next');await click('account-local');await click('next');await click('next');await click('next');
 if(document.querySelector('.ordax-first-run')?.dataset.firstRunStep!=='ready')throw Error('Missing ready step');
 const desktopNameAttrField=document.querySelector('[data-first-run-device-name]');
 checks.desktopDeviceNameFieldAttributes=desktopNameAttrField?.type==='text'
  && desktopNameAttrField?.maxLength===120 && desktopNameAttrField?.autocomplete==='off';
 desktopNameAttrWizard.destroy();

 // The rename failure is proved on Desktop only up to "keeps the wizard"
 // (lane3-21): what it never asserted there is the exact wording, the
 // live-region role, and that the wizard stays on Ready — the native
 // mirror is lane2-49 (U4).
 const renameExactDesktopFixture=await fixture();
 let renameExactDesktopName='OrdaX inicial', renameExactDesktopCalls=0;
 const renameExactDesktopProfile={
  schema:'ordax.device-profile-port/1',
  getSnapshot(){return {schema:'ordax.device-profile/1',devicePublicId:'ordax-12345678',displayName:renameExactDesktopName};},
  async rename(name){
   renameExactDesktopCalls++;
   throw Error('owner unavailable');
  },
 };
 const renameExactDesktopWizard=mountFirstRunExperience(root,{...renameExactDesktopFixture.ports,deviceProfile:renameExactDesktopProfile,productMode:'desktop'});
 await click('next');await click('account-local');await click('next');await click('next');await click('next');
 const renameExactDesktopField=document.querySelector('[data-first-run-device-name]');
 if(renameExactDesktopField){
  renameExactDesktopField.value='OrdaX renomeado';
  renameExactDesktopField.dispatchEvent(new Event('input',{bubbles:true}));
 }
 await click('finish');
 const renameExactDesktopError=document.querySelector('.ordax-first-run-error');
 checks.desktopRenameFailureShowsExactMessage=renameExactDesktopError?.textContent==='Não foi possível salvar o nome do dispositivo.';
 checks.desktopRenameFailureErrorIsAlert=renameExactDesktopError?.getAttribute('role')==='alert';
 checks.desktopRenameFailureStaysOnReady=document.querySelector('.ordax-first-run')?.dataset.firstRunStep==='ready'
  && !renameExactDesktopFixture.state.completed && renameExactDesktopFixture.writes.length===0 && renameExactDesktopCalls===1;
 renameExactDesktopWizard.destroy();

 // The ready review copy was only proven in the native mode (lane2-57,
 // V7): the device field label, the terms summary and the emblem are
 // static copy no Desktop block reads. Same mount as the native proof,
 // with productMode 'desktop' — one click from welcome lands on account
 // (network is filtered out of the Desktop journey), and account-local
 // advances to security, so three more clicks reach ready.
 const desktopReadyCopy=await fixture();
 const desktopReadyProfile={
  schema:'ordax.device-profile-port/1',
  getSnapshot(){return {schema:'ordax.device-profile/1',devicePublicId:'ordax-12345678',displayName:'OrdaX inicial'};},
  async rename(){return this.getSnapshot();},
 };
 const desktopReadyWizard=mountFirstRunExperience(root,{...desktopReadyCopy.ports,deviceProfile:desktopReadyProfile,productMode:'desktop'});
 await click('next');await click('account-local');await click('next');await click('next');await click('next');
 const desktopReadyNameField=document.querySelector('[data-first-run-device-name]');
 checks.desktopReadyDeviceNameLabelReadsOptional=
  document.querySelector('.ordax-first-run')?.dataset.firstRunStep==='ready'
  && desktopReadyNameField?.closest('label')?.querySelector('span')?.textContent==='Nome do dispositivo (opcional)';
 checks.desktopReadyTermsSummaryReadsReadTerms=
  document.querySelector('.ordax-first-run-terms-document summary')?.textContent==='Ler os termos do sistema';
 checks.desktopReadyEmblemShowsCheck=
  document.querySelector('.ordax-first-run-ready-emblem')?.textContent==='✓'
  && document.querySelector('.ordax-first-run-ready-emblem')?.getAttribute('aria-hidden')==='true';
 desktopReadyWizard.destroy();

 // Escape does nothing: onKeyDown only handles Tab (focus trap) and Enter
 // (text-field submit) — there is no Escape branch (first-run.mjs:1844-1871).
 // The wizard is not dismissible, so Escape neither closes nor navigates it.
 // (J4 of lane4-175-reaudit.)
 const escapeDoesNothingFixture=await fixture();
 const escapeDoesNothingWizard=mountFirstRunExperience(root,escapeDoesNothingFixture.ports);
 const pressEscapeJ=(el)=>{el.dispatchEvent(new KeyboardEvent('keydown',{key:'Escape',bubbles:true,cancelable:true}));};
 pressEscapeJ(document.querySelector('.ordax-first-run'));
 await delay();
 checks.escapeOnWelcomeDoesNothing=document.querySelector('.ordax-first-run')?.dataset.firstRunStep==='welcome'
  && !!document.querySelector('.ordax-first-run')
  && escapeDoesNothingFixture.writes.length===0;
 await reachAccount();
 await click('account-local');
 await click('next');await click('next');await click('next');
 if(document.querySelector('.ordax-first-run')?.dataset.firstRunStep!=='ready')throw Error('Missing ready step');
 pressEscapeJ(document.querySelector('.ordax-first-run'));
 await delay();
 checks.escapeOnReadyDoesNothing=document.querySelector('.ordax-first-run')?.dataset.firstRunStep==='ready'
  && !!document.querySelector('.ordax-first-run')
  && escapeDoesNothingFixture.writes.length===0;
 await click('finish');
 checks.stillResponsiveAfterEscape=escapeDoesNothingFixture.state.completed===true
  && escapeDoesNothingFixture.writes.length===1;

 // Switching the welcome language must re-render the whole wizard,
 // including the progress rail, in the chosen language. The catalog
 // audit only proves the strings exist; this proves the rail shows them.
 const localeRail=await fixture();
 const localeRailWizard=mountFirstRunExperience(root,localeRail.ports);
 const railLabels=()=>[...document.querySelectorAll('.ordax-first-run-steps li')].map((item)=>railStepLabel(item));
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

 // PF1: guidance and the bottom meta are shell chrome outside the rail
 // renderProgress rebuilds. Re-renders (locale switches, navigation)
 // must keep exactly one of each, in the current language — the meta
 // used to stay in Portuguese and both nodes duplicated per render.
 const progressChrome=await fixture();
 const progressChromeWizard=mountFirstRunExperience(root,progressChrome.ports);
 const chromeCounts=()=>document.querySelectorAll('.ordax-first-run-guidance').length+'/'+document.querySelectorAll('.ordax-first-run-welcome-meta').length;
 const chromeLocale=async value=>{
  const select=document.querySelector('[data-first-run-locale]');
  if(!select)throw Error('Missing welcome language selector');
  select.value=value;
  select.dispatchEvent(new Event('change',{bubbles:true}));
  await delay();
 };
 await chromeLocale('en-US');
 await chromeLocale('pt-BR');
 await chromeLocale('en-US');
 checks.progressChromeStaysSingleAfterLocaleSwitches=chromeCounts()==='1/1'
  && document.querySelector('.ordax-first-run-guidance')?.textContent.trim()==='You can change all of this later in Settings.';
 checks.welcomeMetaTranslatesOnLocaleSwitch=document.querySelector('.ordax-first-run-welcome-meta')?.textContent.includes('Accessibility')
  && !document.querySelector('.ordax-first-run-welcome-meta')?.textContent.includes('Acessibilidade');
 await click('next');
 checks.progressChromeStaysSingleAfterNavigation=chromeCounts()==='1/1'
  && document.querySelector('.ordax-first-run')?.dataset.firstRunStep==='network';
 progressChromeWizard.destroy();

 // The Desktop rail was proven in Portuguese (#2711) and the native rail
 // was proven translated (#2712); the Desktop rail in English was not.
 // On Desktop the rail must stay at 6 items with no Network step, and the
 // done step must read Language once the account step is reached.
 yield {...checks};
 const desktopLocale=await fixture();
 const desktopLocaleWizard=mountFirstRunExperience(root,{...desktopLocale.ports,productMode:'desktop'});
 checks.desktopRootHiddenWhileMounted=root.getAttribute('aria-hidden')==='true';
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
  && [...document.querySelectorAll('.ordax-first-run-steps li[data-state="done"]')].map((item)=>railStepLabel(item)).join(',')==='Language';
 desktopLocaleWizard.destroy();

 // The native rail marks the current step with aria-current (lane2-16);
 // on Desktop the done set differs by design — there is no Network item —
 // so the check reads Idioma done, Conta current, the rest pending.
 const desktopRailCurrent=await fixture();
 const desktopRailCurrentWizard=mountFirstRunExperience(root,{...desktopRailCurrent.ports,productMode:'desktop'});
 await click('next');
 if(document.querySelector('.ordax-first-run')?.dataset.firstRunStep!=='account')throw Error('Missing desktop account step');
 const desktopRailItem=(label)=>[...document.querySelectorAll('.ordax-first-run-steps li')].find((item)=>railStepLabel(item)===label);
 checks.desktopRailMarksCurrentAccountStep=desktopRailItem('Conta')?.dataset.state==='current'
  && desktopRailItem('Conta')?.getAttribute('aria-current')==='step'
  && desktopRailItem('Idioma')?.dataset.state==='done'
  && !desktopRailItem('Rede')
  && desktopRailItem('Proteção')?.dataset.state==='pending' && desktopRailItem('Espaços')?.dataset.state==='pending'
  && desktopRailItem('Aura')?.dataset.state==='pending' && desktopRailItem('Pronto')?.dataset.state==='pending';
 desktopRailCurrentWizard.destroy();

 // The hero audit (U1) read the eyebrow, title and detail of every step
 // on the native journey (lane2-46) and the three Desktop-only details
 // (lane3-62) — but no Desktop patch ever read the eyebrow or the title.
 // One Desktop wizard walks the whole journey reading eyebrow|title.
 const desktopHero=await fixture();
 const desktopHeroWizard=mountFirstRunExperience(root,{...desktopHero.ports,productMode:'desktop'});
 const desktopHeroHead=()=>[
  document.querySelector('.ordax-first-run-eyebrow')?.textContent.trim(),
  document.querySelector('#ordax-first-run-title')?.textContent.trim(),
 ].join('|');
 checks.desktopHeroWelcome=desktopHeroHead()==='Boas-vindas|Olá.';
 await click('next');
 if(document.querySelector('.ordax-first-run')?.dataset.firstRunStep!=='account')throw Error('Missing desktop account step');
 checks.desktopHeroAccount=desktopHeroHead()==='Etapa 2 · Conta|Seu OrdaX, em todo lugar.';
 await click('account-local');
 if(document.querySelector('.ordax-first-run')?.dataset.firstRunStep!=='security')throw Error('Missing desktop security step');
 checks.desktopHeroSecurity=desktopHeroHead()==='Etapa 3 · Proteção|Só você entra aqui.';
 await click('next');
 if(document.querySelector('.ordax-first-run')?.dataset.firstRunStep!=='spaces')throw Error('Missing spaces step');
 checks.desktopHeroSpaces=desktopHeroHead()==='Etapa 4 · Espaços|Como você vai usar o OrdaX?';
 await click('next');
 if(document.querySelector('.ordax-first-run')?.dataset.firstRunStep!=='aura')throw Error('Missing aura step');
 checks.desktopHeroAura=desktopHeroHead()==='Etapa 5 · Aura e privacidade|Esta é a Aura.';
 await click('next');
 if(document.querySelector('.ordax-first-run')?.dataset.firstRunStep!=='ready')throw Error('Missing ready step');
 checks.desktopHeroReady=desktopHeroHead()==='Tudo pronto|Tudo pronto.';
 desktopHeroWizard.destroy();

 // The welcome static copy was never read on Desktop: the rail guidance,
 // the voice hint, the "Idioma e região" settings title and the two
 // welcome-meta spans. Mirror of lane2-16 (guidance + voice hint) and
 // lane2-30 (meta + settings title) in productMode 'desktop' — none of
 // the four nodes has a mode branch.
 const desktopWelcomeCopy=await fixture();
 const desktopWelcomeCopyWizard=mountFirstRunExperience(root,{...desktopWelcomeCopy.ports,productMode:'desktop'});
 await delay();
 checks.desktopWelcomeStaticCopy=document.querySelector('.ordax-first-run-guidance')?.textContent.trim()==='Você pode mudar tudo isso depois em Ajustes.'
  && document.querySelector('.ordax-first-run-voice-hint')===null
  && document.querySelector('.ordax-first-run-settings-title')?.textContent.trim()==='Idioma e região';
 checks.desktopWelcomeMetaSpans=[...document.querySelectorAll('.ordax-first-run-welcome-meta span')].map((item)=>item.textContent.trim()).join('|')==='Acessibilidade|Wi-Fi';
 desktopWelcomeCopyWizard.destroy();

 // T6: the native terms block (lane2-81) reads the overlay role and the
 // native root block (lane2-85) reads aria-modal only on native mounts.
 // On Desktop only aria-labelledby (lane3-110) was read — role and
 // aria-modal never were. Any Desktop mount proves both.
 const desktopOverlayDialog=await fixture();
 const desktopOverlayDialogWizard=mountFirstRunExperience(root,{...desktopOverlayDialog.ports,productMode:'desktop'});
 checks.desktopOverlayRoleIsDialogAndModal=document.querySelector('.ordax-first-run')?.getAttribute('role')==='dialog'
  && document.querySelector('.ordax-first-run')?.getAttribute('aria-modal')==='true';
 desktopOverlayDialogWizard.destroy();

 // U4: draft.locale/draft.timeZone are never cleared by go() — but the only
 // persistence proof of the select is after a re-render in the same step
 // (lane2-84 native, lane3-116 Desktop). On Desktop, switching to en-US /
 // America/Manaus, walking to account and back to welcome must keep the
 // recreated selects on the chosen values and the document language on en-US.
 const desktopLocaleBack=await fixture();
 mountFirstRunExperience(root,{...desktopLocaleBack.ports,productMode:'desktop'});
 const desktopLocaleBackSelect=()=>document.querySelector('[data-first-run-locale]');
 const desktopLocaleBackZoneSelect=()=>document.querySelector('[data-first-run-time-zone]');
 if(!desktopLocaleBackSelect())throw Error('Missing welcome language selector');
 desktopLocaleBackSelect().value='en-US';
 desktopLocaleBackSelect().dispatchEvent(new Event('change',{bubbles:true}));
 await delay();
 desktopLocaleBackZoneSelect().value='America/Manaus';
 desktopLocaleBackZoneSelect().dispatchEvent(new Event('change',{bubbles:true}));
 await click('next');
 if(document.querySelector('.ordax-first-run')?.dataset.firstRunStep!=='account')throw Error('Missing desktop account step');
 await click('back');
 if(document.querySelector('.ordax-first-run')?.dataset.firstRunStep!=='welcome')throw Error('Back from account must return to welcome');
 checks.desktopLocaleSurvivesBackToWelcome=desktopLocaleBackSelect()?.value==='en-US'
  && desktopLocaleBackZoneSelect()?.value==='America/Manaus'
  && document.documentElement.lang==='en-US';
 await click('next');
 if(document.querySelector('.ordax-first-run')?.dataset.firstRunStep!=='account')throw Error('Back then forward must return to account');
 await click('account-local');
 await click('next');await click('next');await click('next');
 if(document.querySelector('.ordax-first-run')?.dataset.firstRunStep!=='ready')throw Error('Missing desktop ready step');
 await click('finish');
 checks.desktopLocaleBackFlowCompletes=desktopLocaleBack.state.completed && desktopLocaleBack.writes.length===1;

 // U6: the footer only renders the back button with stepIndex > 0
 // (first-run.mjs:1173-1176) — lane3-87 proves the "Voltar" label after a
 // next; the absence on welcome was never asserted in any mode.
 const desktopU6=await fixture();
 const desktopU6Wizard=mountFirstRunExperience(root,{...desktopU6.ports,productMode:'desktop'});
 checks.desktopNoBackButtonOnWelcome=get('back')===null
  && document.querySelector('.ordax-first-run')?.dataset.firstRunStep==='welcome';
 desktopU6Wizard.destroy();

 // Y1: the aura hero detail was never read on Desktop: lane3-131 reads
 // eyebrow|title only, and the native lane2-46 reads all three.
 // One Desktop wizard walks to aura and reads the full hero line.
 const desktopAuraHeroDetailFixture=await fixture();
 const desktopAuraHeroDetailWizard=mountFirstRunExperience(root,{...desktopAuraHeroDetailFixture.ports,productMode:'desktop'});
 const desktopAuraHeroDetailHead=()=>[
  document.querySelector('.ordax-first-run-eyebrow')?.textContent.trim(),
  document.querySelector('#ordax-first-run-title')?.textContent.trim(),
  document.querySelector('.ordax-first-run-header p')?.textContent.trim(),
 ].join('|');
 await click('next');
 if(document.querySelector('.ordax-first-run')?.dataset.firstRunStep!=='account')throw Error('Missing desktop aura hero account step');
 await click('account-local');
 if(document.querySelector('.ordax-first-run')?.dataset.firstRunStep!=='security')throw Error('Missing desktop aura hero security step');
 await click('next');
 if(document.querySelector('.ordax-first-run')?.dataset.firstRunStep!=='spaces')throw Error('Missing desktop aura hero spaces step');
 await click('next');
 if(document.querySelector('.ordax-first-run')?.dataset.firstRunStep!=='aura')throw Error('Missing desktop aura hero step');
 checks.desktopAuraHeroDetail=desktopAuraHeroDetailHead()==='Etapa 5 · Aura e privacidade|Esta é a Aura.|Ela resume, procura, organiza e faz por você dentro do OrdaX. Você decide até onde ela vai.';
 await click('next');
 if(document.querySelector('.ordax-first-run')?.dataset.firstRunStep!=='ready')throw Error('Missing desktop aura hero ready step');
 await click('finish');
 checks.desktopAuraHeroDetailFlowCompletes=desktopAuraHeroDetailFixture.state.completed && desktopAuraHeroDetailFixture.writes.length===1;
 desktopAuraHeroDetailWizard.destroy();

 // Y2: the Aura row details were never read on Desktop: lane3-85 reads
 // only the six titles, and the native lane2-30 reads titles+details.
 // One Desktop wizard walks to aura and reads the six detail lines.
 const desktopAuraRowDetailsFixture=await fixture();
 const desktopAuraRowDetailsWizard=mountFirstRunExperience(root,{...desktopAuraRowDetailsFixture.ports,productMode:'desktop'});
 await click('next');
 if(document.querySelector('.ordax-first-run')?.dataset.firstRunStep!=='account')throw Error('Missing desktop aura details account step');
 await click('account-local');
 if(document.querySelector('.ordax-first-run')?.dataset.firstRunStep!=='security')throw Error('Missing desktop aura details security step');
 await click('next');
 if(document.querySelector('.ordax-first-run')?.dataset.firstRunStep!=='spaces')throw Error('Missing desktop aura details spaces step');
 await click('next');
 if(document.querySelector('.ordax-first-run')?.dataset.firstRunStep!=='aura')throw Error('Missing desktop aura details step');
 checks.desktopAuraRowDetails=[...document.querySelectorAll('.ordax-first-run-aura-row-copy p')].map((item)=>item.textContent.trim()).join('|')==='Quando possível, nada sai da sua máquina.|O que ela aprende no Trabalho não aparece no Pessoal.|Outros arquivos sempre pedem permissão.|Agrupa o que pode esperar.|Mostra as fontes de cada resposta.|Mensagens, compras e envios sempre pedem você.';
 await click('next');
 if(document.querySelector('.ordax-first-run')?.dataset.firstRunStep!=='ready')throw Error('Missing desktop aura details ready step');
 await click('finish');
 checks.desktopAuraRowDetailsFlowCompletes=desktopAuraRowDetailsFixture.state.completed && desktopAuraRowDetailsFixture.writes.length===1;
 desktopAuraRowDetailsWizard.destroy();

 // Y3: the footer parent on aura was never asserted in any mode: the AG3
 // (lane2-98) and W3 (lane3-153) proofs cover welcome/network/ready only,
 // and X1 (lane3-157) covers spaces. On aura the footer falls in the
 // render() branch for network/account/security/aura, whose only
 // candidate is the aura panel.
 const desktopAuraFooterFixture=await fixture();
 const desktopAuraFooterWizard=mountFirstRunExperience(root,{...desktopAuraFooterFixture.ports,productMode:'desktop'});
 await click('next');
 if(document.querySelector('.ordax-first-run')?.dataset.firstRunStep!=='account')throw Error('Missing desktop aura footer account step');
 await click('account-local');
 if(document.querySelector('.ordax-first-run')?.dataset.firstRunStep!=='security')throw Error('Missing desktop aura footer security step');
 await click('next');
 if(document.querySelector('.ordax-first-run')?.dataset.firstRunStep!=='spaces')throw Error('Missing desktop aura footer spaces step');
 await click('next');
 if(document.querySelector('.ordax-first-run')?.dataset.firstRunStep!=='aura')throw Error('Missing desktop aura footer step');
 checks.desktopFooterParentIsAuraPanel=document.querySelector('.ordax-first-run')?.dataset.firstRunStep==='aura'
  && document.querySelector('.ordax-first-run-footer')?.parentElement?.classList.contains('ordax-first-run-aura-panel')===true;
 desktopAuraFooterWizard.destroy();

 // Y4: only useInternet was ever flipped on Desktop (lane3-16/124); the
 // other three toggles were never clicked there. The native lane2-8 proves
 // they flip and flip back. One Desktop wizard walks to aura and flips
 // the other three. Local reader: the main auraSwitch is declared later
 // in the scenario (TDZ), so this block reads through its own helper.
 const desktopAuraY4Fixture=await fixture();
 const desktopAuraY4Wizard=mountFirstRunExperience(root,{...desktopAuraY4Fixture.ports,productMode:'desktop'});
 const desktopAuraY4Switch=(id)=>document.querySelector(`[data-aura-setting="${id}"]`);
 await click('next');
 if(document.querySelector('.ordax-first-run')?.dataset.firstRunStep!=='account')throw Error('Missing desktop aura toggles account step');
 await click('account-local');
 if(document.querySelector('.ordax-first-run')?.dataset.firstRunStep!=='security')throw Error('Missing desktop aura toggles security step');
 await click('next');
 if(document.querySelector('.ordax-first-run')?.dataset.firstRunStep!=='spaces')throw Error('Missing desktop aura toggles spaces step');
 await click('next');
 if(document.querySelector('.ordax-first-run')?.dataset.firstRunStep!=='aura')throw Error('Missing desktop aura toggles step');
 const desktopAuraY4OtherIds=['processOnDevice','readOpenedFiles','summarizeNotifications'];
 for(const desktopAuraY4Id of desktopAuraY4OtherIds)desktopAuraY4Switch(desktopAuraY4Id).click();
 checks.desktopAuraOtherTogglesFlipState=desktopAuraY4OtherIds.every((desktopAuraY4Id)=>desktopAuraY4Switch(desktopAuraY4Id)?.getAttribute('aria-checked')==='false')
  && desktopAuraY4OtherIds.every((desktopAuraY4Id)=>desktopAuraY4Switch(desktopAuraY4Id)?.getAttribute('data-enabled')==='false');
 for(const desktopAuraY4Id of desktopAuraY4OtherIds)desktopAuraY4Switch(desktopAuraY4Id).click();
 checks.desktopAuraOtherTogglesRestoreState=desktopAuraY4OtherIds.every((desktopAuraY4Id)=>desktopAuraY4Switch(desktopAuraY4Id)?.getAttribute('aria-checked')==='true')
  && desktopAuraY4OtherIds.every((desktopAuraY4Id)=>desktopAuraY4Switch(desktopAuraY4Id)?.getAttribute('data-enabled')==='true');
 await click('next');
 if(document.querySelector('.ordax-first-run')?.dataset.firstRunStep!=='ready')throw Error('Missing desktop aura toggles ready step');
 await click('finish');
 checks.desktopAuraOtherTogglesFlowCompletes=desktopAuraY4Fixture.state.completed && desktopAuraY4Fixture.writes.length===1;
 desktopAuraY4Wizard.destroy();

 // Y5: the two fixed Aura rows render a lock icon each, but no mode ever
 // read them: grep for aura-lock-icon returns zero in the main smoke and
 // in every patch. Presence only — the icons carry no text or attribute.
 // One Desktop wizard walks to aura and counts them.
 const desktopAuraLockIconsFixture=await fixture();
 const desktopAuraLockIconsWizard=mountFirstRunExperience(root,{...desktopAuraLockIconsFixture.ports,productMode:'desktop'});
 await click('next');
 if(document.querySelector('.ordax-first-run')?.dataset.firstRunStep!=='account')throw Error('Missing desktop aura lock icons account step');
 await click('account-local');
 if(document.querySelector('.ordax-first-run')?.dataset.firstRunStep!=='security')throw Error('Missing desktop aura lock icons security step');
 await click('next');
 if(document.querySelector('.ordax-first-run')?.dataset.firstRunStep!=='spaces')throw Error('Missing desktop aura lock icons spaces step');
 await click('next');
 if(document.querySelector('.ordax-first-run')?.dataset.firstRunStep!=='aura')throw Error('Missing desktop aura lock icons step');
 checks.desktopAuraLockIcons=[...document.querySelectorAll('.ordax-first-run-aura-lock-icon')].length===2
  && [...document.querySelectorAll('.ordax-first-run-aura-lock-icon')].every((item)=>item.parentElement?.classList.contains('ordax-first-run-aura-fixed')===true);
 await click('next');
 if(document.querySelector('.ordax-first-run')?.dataset.firstRunStep!=='ready')throw Error('Missing desktop aura lock icons ready step');
 await click('finish');
 checks.desktopAuraLockIconsFlowCompletes=desktopAuraLockIconsFixture.state.completed && desktopAuraLockIconsFixture.writes.length===1;
 desktopAuraLockIconsWizard.destroy();

 // Z2: the outward trip was proven (desktopRailTranslatesOnLocaleSwitch)
 // but the return trip was never walked on Desktop: switching back to
 // pt-BR must re-render the same wizard with the rail in Portuguese
 // again. The outward check in this block is a guard — without it the
 // return check would pass trivially if the first switch silently
 // failed. The first switch re-rendered the wizard, so the select must
 // be re-queried — the old node is detached (same class as lane2-35).
 const desktopLocaleReturn=await fixture();
 yield {...checks};
 const desktopLocaleBackWizard=mountFirstRunExperience(root,{...desktopLocaleReturn.ports,productMode:'desktop'});
 const desktopLocaleReturnSelect=document.querySelector('[data-first-run-locale]');
 if(!desktopLocaleReturnSelect)throw Error('Missing welcome language selector');
 desktopLocaleReturnSelect.value='en-US';
 desktopLocaleReturnSelect.dispatchEvent(new Event('change',{bubbles:true}));
 await delay();
 checks.desktopLocaleSwitchToEnglish=railLabels().join(',')==='Language,Account,Protection,Spaces,Aura,Ready'
  && document.documentElement.lang==='en-US'
  && document.querySelector('.ordax-first-run')?.dataset.firstRunStep==='welcome';
 const desktopLocaleBackSelectPt=document.querySelector('[data-first-run-locale]');
 if(!desktopLocaleBackSelectPt)throw Error('Missing welcome language selector');
 desktopLocaleBackSelectPt.value='pt-BR';
 desktopLocaleBackSelectPt.dispatchEvent(new Event('change',{bubbles:true}));
 await delay();
 checks.desktopLocaleSwitchBackRestoresPortugueseRail=railLabels().join(',')==='Idioma,Conta,Proteção,Espaços,Aura,Pronto'
  && document.documentElement.lang==='pt-BR'
  && document.querySelector('.ordax-first-run')?.dataset.firstRunStep==='welcome';
 desktopLocaleBackWizard.destroy();

 // Z5: the main smoke proves documentElement.lang is pt-BR on a fresh
 // Desktop mount (desktopRailStartsInPortuguese) and lane3-139 proves the
 // locale survives a round trip, but no mode ever asserted the SELECT's
 // own initial value: the draft starts as pt-BR on a fresh mount
 // (first-run.mjs:182-183) and the select marks selected on the draft.
 // lane3-116 only proves the select keeps 'en-US' after a re-render.
 // One fresh Desktop mount on welcome reads it.
 const desktopInitialLocale=await fixture();
 const desktopInitialLocaleWizard=mountFirstRunExperience(root,{...desktopInitialLocale.ports,productMode:'desktop'});
 checks.desktopLocaleSelectStartsWithPtBR=document.querySelector('[data-first-run-locale]')?.value==='pt-BR';
 desktopInitialLocaleWizard.destroy();

 // AA2: the Desktop rail filters the network step, but the main only
 // proves its states at the account step (desktopSkipsSystemNetworkSetup
 // + lane3-108). At ready the five visited steps must read done and
 // Pronto current, with no Rede anywhere in the rail.
 const desktopAA2=await fixture();
 mountFirstRunExperience(root,{...desktopAA2.ports,productMode:'desktop'});
 await click('next');
 await click('account-local');
 await click('next');await click('next');await click('next');
 if(document.querySelector('.ordax-first-run')?.dataset.firstRunStep!=='ready')throw Error('Desktop rail-at-ready proof must reach final review');
 const desktopAA2RailStates=()=>[...document.querySelectorAll('.ordax-first-run-steps li')].map((item)=>`${railStepLabel(item)}:${item.dataset.state}`);
 checks.desktopRailAtReadyReadsFiveDoneAndReadyCurrent=document.querySelector('.ordax-first-run')?.dataset.firstRunStep==='ready'
  && railLabels().join(',')==='Idioma,Conta,Proteção,Espaços,Aura,Pronto'
  && desktopAA2RailStates().join(',')==='Idioma:done,Conta:done,Proteção:done,Espaços:done,Aura:done,Pronto:current';
 await click('finish');
 checks.desktopRailAtReadyFlowCompletes=desktopAA2.state.completed && desktopAA2.writes.length===1;

 // AB1: the render appends the footer to the first step panel in the body
 // for network/account/security/aura. In security that panel is the
 // security panel itself — never proven in any mode (welcome/ready/spaces/
 // aura already have footer-parent checks).
 const desktopAB1=await fixture({localSession:true});
 mountFirstRunExperience(root,{...desktopAB1.ports,productMode:'desktop'});
 await click('next');
 if(document.querySelector('.ordax-first-run')?.dataset.firstRunStep!=='account')throw Error('Desktop security footer proof must reach account');
 await click('account-local');
 if(document.querySelector('.ordax-first-run')?.dataset.firstRunStep!=='security')throw Error('Desktop security footer proof must reach security');
 checks.desktopSecurityFooterParentIsSecurityPanel=document.querySelector('.ordax-first-run')?.dataset.firstRunStep==='security'
  && document.querySelector('.ordax-first-run-footer')?.parentElement?.classList.contains('ordax-first-run-security-panel')===true
  && document.querySelector('.ordax-first-run-footer')?.parentElement?.classList.contains('ordax-first-run-step-panel')===true;
 await click('next');await click('next');await click('next');
 if(document.querySelector('.ordax-first-run')?.dataset.firstRunStep!=='ready')throw Error('Desktop security footer proof must reach final review');
 await click('finish');
 checks.desktopSecurityFooterParentFlowCompletes=desktopAB1.state.completed && desktopAB1.writes.length===1;

 // AB2: renderSecurity marks dataset.selected and aria-pressed per method.
 // Native (lane2-115/AK9) proves data-selected initial and after switch;
 // Desktop only proved aria-pressed after switching to password (lane3-5).
 // The initial state (pin:true, others false) was never asserted on Desktop.
 const desktopAB2=await fixture({localSession:true});
 mountFirstRunExperience(root,{...desktopAB2.ports,productMode:'desktop'});
 await click('next');
 await click('account-local');
 if(document.querySelector('.ordax-first-run')?.dataset.firstRunStep!=='security')throw Error('Desktop method data-selected proof must reach security');
 const desktopAB2Method=(id)=>document.querySelector('[data-security-method="'+id+'"]');
 checks.desktopMethodDataSelectedInitial=desktopAB2Method('pin')?.dataset.selected==='true'
  && desktopAB2Method('pin')?.getAttribute('aria-pressed')==='true'
  && desktopAB2Method('pin')?.disabled===false
  && desktopAB2Method('password')?.dataset.selected==='false'
  && desktopAB2Method('password')?.getAttribute('aria-pressed')==='false'
  && desktopAB2Method('password')?.disabled===false
  && desktopAB2Method('phone')?.dataset.selected==='false'
  && desktopAB2Method('phone')?.getAttribute('aria-pressed')==='false'
  && desktopAB2Method('phone')?.disabled===true;
 desktopAB2Method('password').click();
 await delay();
 checks.desktopMethodDataSelectedAfterSwitch=desktopAB2Method('password')?.dataset.selected==='true'
  && desktopAB2Method('password')?.getAttribute('aria-pressed')==='true'
  && desktopAB2Method('pin')?.dataset.selected==='false'
  && desktopAB2Method('pin')?.getAttribute('aria-pressed')==='false'
  && desktopAB2Method('phone')?.dataset.selected==='false'
  && desktopAB2Method('phone')?.disabled===true;
 await click('next');await click('next');await click('next');
 if(document.querySelector('.ordax-first-run')?.dataset.firstRunStep!=='ready')throw Error('Desktop method data-selected proof must reach final review');
 await click('finish');
 checks.desktopMethodDataSelectedFlowCompletes=desktopAB2.state.completed && desktopAB2.writes.length===1;

 // AB3: with a credential configured, renderSecurity renders the
 // "Bloqueio local configurado" article instead of the form, with all
 // methods disabled. Native (lane2-113/AK7) proves returning to security
 // after configuring; Desktop only proved the configured panel on mount
 // (lane3-16 / main #2728) — never configure, advance, and come back.
 const desktopAB3=await fixture({localSession:true});
 mountFirstRunExperience(root,{...desktopAB3.ports,productMode:'desktop'});
 await click('next');
 await click('account-local');
 if(document.querySelector('.ordax-first-run')?.dataset.firstRunStep!=='security')throw Error('Desktop back-to-security proof must reach security');
 const desktopAB3Secret=()=>document.querySelector('[data-first-run-local-session-secret]');
 const desktopAB3Confirm=()=>document.querySelector('[data-first-run-local-session-confirm]');
 const desktopAB3Type=(field,value)=>{field.value=value;field.dispatchEvent(new Event('input',{bubbles:true}));};
 desktopAB3Type(desktopAB3Secret(),'123456');
 desktopAB3Type(desktopAB3Confirm(),'123456');
 await click('next');
 if(document.querySelector('.ordax-first-run')?.dataset.firstRunStep!=='spaces')throw Error('Desktop back-to-security proof must reach spaces after configure');
 if(desktopAB3.localSessionConfigureCalls!==1)throw Error('Desktop back-to-security proof must configure exactly once');
 await click('back');
 if(document.querySelector('.ordax-first-run')?.dataset.firstRunStep!=='security')throw Error('Desktop back-to-security proof must return to security');
 checks.desktopBackToSecurityShowsConfiguredPanel=document.querySelector('.ordax-first-run-body')?.textContent.includes('Bloqueio local configurado')===true
  && desktopAB3Secret()===null
  && desktopAB3Confirm()===null;
 checks.desktopBackToSecurityDisablesMethods=['pin','password','phone'].every((method)=>document.querySelector('[data-security-method="'+method+'"]')?.disabled===true
  && document.querySelector('[data-security-method="'+method+'"]')?.dataset.selected==='false');
 await click('next');await click('next');await click('next');
 if(document.querySelector('.ordax-first-run')?.dataset.firstRunStep!=='ready')throw Error('Desktop back-to-security proof must reach final review');
 await click('finish');
 checks.desktopBackToSecurityFlowCompletes=desktopAB3.state.completed && desktopAB3.writes.length===1 && desktopAB3.localSessionConfigureCalls===1;

 // AB4: the rail marks done steps with journey.slice(0, stepIndex) and
 // the current step with stepIndex. In security on Desktop (stepIndex=2):
 // Idioma and Conta done, Proteção current, the rest pending. Main and
 // lane3-108 prove the states in account, AA2 (task 174) in ready; no
 // patch asserts the rail states in security (nor spaces/aura) on Desktop.
 const desktopAB4=await fixture({localSession:true});
 mountFirstRunExperience(root,{...desktopAB4.ports,productMode:'desktop'});
 await click('next');
 await click('account-local');
 if(document.querySelector('.ordax-first-run')?.dataset.firstRunStep!=='security')throw Error('Desktop rail-at-security proof must reach security');
 const desktopAB4RailStates=()=>[...document.querySelectorAll('.ordax-first-run-steps li')].map((item)=>railStepLabel(item)+':'+item.dataset.state).join(',');
 checks.desktopRailStatesAtSecurity=desktopAB4RailStates()==='Idioma:done,Conta:done,Proteção:current,Espaços:pending,Aura:pending,Pronto:pending';
 await click('next');await click('next');await click('next');
 if(document.querySelector('.ordax-first-run')?.dataset.firstRunStep!=='ready')throw Error('Desktop rail-at-security proof must reach final review');
 await click('finish');
 checks.desktopRailStatesAtSecurityFlowCompletes=desktopAB4.state.completed && desktopAB4.writes.length===1;

 // AB5: continueSecurity advances with empty secret and confirmation
 // without calling configureCredential. Lane3-12 proves the branch only
 // on the default mount (USB); no Desktop patch asserts advancing with
 // both fields empty and configureCalls=0.
 const desktopAB5=await fixture({localSession:true});
 mountFirstRunExperience(root,{...desktopAB5.ports,productMode:'desktop'});
 await click('next');
 await click('account-local');
 if(document.querySelector('.ordax-first-run')?.dataset.firstRunStep!=='security')throw Error('Desktop empty-fields proof must reach security');
 const desktopAB5Secret=()=>document.querySelector('[data-first-run-local-session-secret]');
 const desktopAB5Confirm=()=>document.querySelector('[data-first-run-local-session-confirm]');
 if(desktopAB5Secret()?.value!==''||desktopAB5Confirm()?.value!=='')throw Error('Desktop empty-fields proof must start with empty fields');
 await click('next');
 checks.desktopEmptyFieldsAdvanceWithoutConfiguring=document.querySelector('.ordax-first-run')?.dataset.firstRunStep==='spaces'
  && desktopAB5.localSessionConfigureCalls===0;
 await click('next');await click('next');
 if(document.querySelector('.ordax-first-run')?.dataset.firstRunStep!=='ready')throw Error('Desktop empty-fields proof must reach final review');
 await click('finish');
 checks.desktopEmptyFieldsAdvanceFlowCompletes=desktopAB5.state.completed && desktopAB5.writes.length===1 && desktopAB5.localSessionConfigureCalls===0;

 // AB6: the panel title ("Como desbloquear") and the security notes
 // translate via el()/translateFirstRunText. Lane3-8 only proves the
 // hero detail and the Desktop help in English; no patch asserts the
 // panel title or the notes in English. Method titles/details are NOT
 // asserted here (PF5, report-only: they stay pt-BR in en-US).
 const desktopAB6=await fixture({localSession:true});
 mountFirstRunExperience(root,{...desktopAB6.ports,productMode:'desktop'});
 const desktopAB6Locale=()=>document.querySelector('[data-first-run-locale]');
 if(!desktopAB6Locale())throw Error('Desktop English security proof needs the welcome language selector');
 desktopAB6Locale().value='en-US';
 desktopAB6Locale().dispatchEvent(new Event('change',{bubbles:true}));
 await delay();
 if(document.documentElement.lang!=='en-US')throw Error('Desktop English security proof must switch to en-US');
 await click('next');
 await click('account-local');
 if(document.querySelector('.ordax-first-run')?.dataset.firstRunStep!=='security')throw Error('Desktop English security proof must reach security');
 checks.desktopEnglishSecurityPanelTitleTranslates=document.querySelector('.ordax-first-run-panel-title')?.textContent.trim()==='How to unlock';
 checks.desktopEnglishSecurityNotesTranslate=[...document.querySelectorAll('.ordax-first-run-note')].map((note)=>note.textContent.trim()).join('|')==='Use 6 digits and repeat exactly the same PIN.|Leave both fields empty to continue without authenticated lock. You can configure it later in Settings.';
 await click('next');await click('next');await click('next');
 if(document.querySelector('.ordax-first-run')?.dataset.firstRunStep!=='ready')throw Error('Desktop English security proof must reach final review');
 await click('finish');
 checks.desktopEnglishSecurityFlowCompletes=desktopAB6.state.completed && desktopAB6.writes.length===1;

 // AB7: unlike the network password (network-password reveal) and the
 // identity password (account-password reveal), the local secret and
 // confirmation fields have no reveal control — both stay
 // type="password" (renderSecurity never appends a reveal button and the
 // inputs carry no id for aria-controls to point at). Weak absence
 // proof, but it pins that nothing leaks from the other steps' pattern.
 const desktopAB7=await fixture({localSession:true});
 mountFirstRunExperience(root,{...desktopAB7.ports,productMode:'desktop'});
 await click('next');
 await click('account-local');
 if(document.querySelector('.ordax-first-run')?.dataset.firstRunStep!=='security')throw Error('Desktop no-reveal proof must reach security');
 const desktopAB7Panel=()=>document.querySelector('.ordax-first-run-security-panel');
 const desktopAB7NoReveal=()=>desktopAB7Panel()
  && document.querySelector('[data-first-run-local-session-secret]')?.type==='password'
  && document.querySelector('[data-first-run-local-session-confirm]')?.type==='password'
  && !document.querySelector('[data-first-run-action="network-password"]')
  && !document.querySelector('[data-first-run-action="account-password"]')
  && ![...desktopAB7Panel().querySelectorAll('[aria-label]')].some((el)=>el.getAttribute('aria-label')==='Mostrar senha'||el.getAttribute('aria-label')==='Ocultar senha')
  && desktopAB7Panel().querySelectorAll('[aria-controls]').length===0;
 checks.desktopNoRevealOnLocalSecretFields=desktopAB7NoReveal()===true;
 document.querySelector('[data-security-method="password"]').click();
 await delay();
 checks.desktopNoRevealOnLocalPasswordFields=desktopAB7NoReveal()===true
  && document.querySelector('[data-first-run-local-session-secret]')?.placeholder==='Mínimo de 6 caracteres';
 await click('next');await click('next');await click('next');
 if(document.querySelector('.ordax-first-run')?.dataset.firstRunStep!=='ready')throw Error('Desktop no-reveal proof must reach final review');
 await click('finish');
 checks.desktopNoRevealFlowCompletes=desktopAB7.state.completed && desktopAB7.writes.length===1;

 // Three hero subtitles exist ONLY on Desktop and were never read exact:
 // account "Use o Desktop sem conta ou entre na sua Conta OrdaX."
 // (first-run.mjs:724), security "Use um PIN ou senha local para
 // proteger o acesso ao OrdaX Desktop. ..." (:596) and ready "Confira
 // suas escolhas para começar a usar o OrdaX Desktop." (:1044). The
 // subtitle is the <p> inside .ordax-first-run-header. The native
 // wizard must not contain any of the three.
 const desktopCopy=await fixture();
 const desktopCopyWizard=mountFirstRunExperience(root,{...desktopCopy.ports,productMode:'desktop'});
 const desktopHeroDetail=()=>document.querySelector('.ordax-first-run-header p')?.textContent??'';
 await click('next');
 if(document.querySelector('.ordax-first-run')?.dataset.firstRunStep!=='account')throw Error('Missing desktop account step');
 checks.desktopAccountSubtitle=desktopHeroDetail()==='Use o Desktop sem conta ou entre na sua Conta OrdaX.';
 await click('account-local');
 if(document.querySelector('.ordax-first-run')?.dataset.firstRunStep!=='security')throw Error('Missing desktop security step');
 checks.desktopSecuritySubtitle=desktopHeroDetail()==='Use um PIN ou senha local para proteger o acesso ao OrdaX Desktop. Isso não criptografa os arquivos do computador.';
 await click('next');await click('next');await click('next');
 if(document.querySelector('.ordax-first-run')?.dataset.firstRunStep!=='ready')throw Error('Missing desktop ready step');
 checks.desktopReadySubtitle=desktopHeroDetail()==='Confira suas escolhas para começar a usar o OrdaX Desktop.';
 desktopCopyWizard.destroy();

 const nativeCopy=await fixture();
 const nativeCopyWizard=mountFirstRunExperience(root,nativeCopy.ports);
 await reachAccount();
 const nativeCopyBodyText=()=>document.querySelector('.ordax-first-run-body')?.textContent??'';
 checks.nativeAccountHasNoDesktopSubtitle=!nativeCopyBodyText().includes('Use o Desktop sem conta ou entre na sua Conta OrdaX.');
 await click('account-local');
 if(document.querySelector('.ordax-first-run')?.dataset.firstRunStep!=='security')throw Error('Missing native security step');
 checks.nativeSecurityHasNoDesktopSubtitle=!nativeCopyBodyText().includes('Use um PIN ou senha local para proteger o acesso ao OrdaX Desktop.');
 await click('next');await click('next');await click('next');
 if(document.querySelector('.ordax-first-run')?.dataset.firstRunStep!=='ready')throw Error('Missing native ready step');
 checks.nativeReadyHasNoDesktopSubtitle=!nativeCopyBodyText().includes('Confira suas escolhas para começar a usar o OrdaX Desktop.');
 nativeCopyWizard.destroy();

 // The Desktop rail and footer were only walked, never read: the rail
 // brand ("OrdaX" + "Primeiro uso"), the back button label, and the
 // focus the mount itself gives the wizard (the locale select on
 // welcome). Mirror of lane2-54 (V4) in productMode 'desktop' — one
 // click from welcome lands on account (network is filtered out of
 // the Desktop journey), and the welcome has no mode branch.
 const desktopShellFixture=await fixture();
 const desktopShellWizard=mountFirstRunExperience(root,{...desktopShellFixture.ports,productMode:'desktop'});
 await delay();
 const desktopShellBrand=document.querySelector('.ordax-first-run-brand');
 checks.desktopShellBrandShowsFirstUse=desktopShellBrand?.querySelector('strong')?.textContent==='OrdaX'
  && desktopShellBrand?.textContent.includes('Primeiro uso');
 checks.desktopShellInitialFocusIsLocale=document.activeElement===document.querySelector('[data-first-run-locale]');
 await click('next');
 if(document.querySelector('.ordax-first-run')?.dataset.firstRunStep!=='account')throw Error('Missing desktop account step');
 checks.desktopShellBackReadsVoltar=get('back')?.textContent.trim()==='Voltar';
 desktopShellWizard.destroy();

 // W2 (Fase 19): the native welcome proves the settings section aria-label
 // (staticCopyWelcomeMetaAndSettings, lane2-30) but Desktop never reads the
 // attribute — lane3-132 only reads the h2 title. No mode branch in the
 // product. Fresh Desktop mount on welcome (1 render; PF1 duplication only
 // bites after a re-render, and this block reads nothing duplicated).
 yield {...checks};
 const desktopWelcomeSettings=await fixture();
 const desktopWelcomeSettingsWizard=mountFirstRunExperience(root,{...desktopWelcomeSettings.ports,productMode:'desktop'});
 await delay();
 checks.desktopWelcomeSettingsAriaLabel=document.querySelector('.ordax-first-run-welcome-settings')?.getAttribute('aria-label')==='Idioma e região';
 desktopWelcomeSettingsWizard.destroy();

 // W3 (Fase 19): the native welcome proves eyebrow|title|detail
 // (staticCopyHeroWelcome, lane2-46) but Desktop only reads eyebrow|title
 // (desktopHeroWelcome, lane3-131). The detail has no mode branch. Fresh
 // Desktop mount on welcome (1 render; PF1 duplication only bites after a
 // re-render, and this block reads nothing duplicated).
 const desktopHeroDetailFixture=await fixture();
 const desktopHeroDetailFixtureWizard=mountFirstRunExperience(root,{...desktopHeroDetailFixture.ports,productMode:'desktop'});
 await delay();
 checks.desktopHeroWelcomeDetail=document.querySelector('.ordax-first-run-header p')?.textContent.trim()==='Este é o seu OrdaX. Em alguns minutos ele fica com a sua cara, o seu idioma e os seus mundos.';
 desktopHeroDetailFixtureWizard.destroy();

 // W4 (Fase 19): the native welcome proves the greetings node verbatim
 // (welcomeShowsGreetingsAndVoiceHint, lane2-16) but Desktop never reads
 // it — lane3-132 does not include it. No mode branch in the product.
 // Fresh Desktop mount on welcome (1 render; PF1 duplication only bites
 // after a re-render, and this block reads nothing duplicated).
 const desktopWelcomeGreetings=await fixture();
 const desktopWelcomeGreetingsWizard=mountFirstRunExperience(root,{...desktopWelcomeGreetings.ports,productMode:'desktop'});
 await delay();
 checks.desktopWelcomeGreetings=document.querySelector('.ordax-first-run-greetings')?.textContent==='Hello\u3000Hola\u3000Bonjour\u3000Ciao';
 desktopWelcomeGreetingsWizard.destroy();

 // W5 (Fase 19): the native welcome proves the locale option labels
 // verbatim (welcomeShowsLocaleAndTimeZoneOptions, lane2-16) but Desktop
 // only proves the field label "Idioma" (lane3-99). No mode branch in the
 // product. Fresh Desktop mount on welcome (1 render; PF1 duplication only
 // bites after a re-render, and this block reads nothing duplicated).
 const desktopLocaleOptions=await fixture();
 const desktopLocaleOptionsWizard=mountFirstRunExperience(root,{...desktopLocaleOptions.ports,productMode:'desktop'});
 await delay();
 checks.desktopLocaleOptionLabels=[...document.querySelector('[data-first-run-locale]').options].map((option)=>option.textContent).join(',')==='Português (Brasil),English (United States),Español,Deutsch,Français';
 desktopLocaleOptionsWizard.destroy();

 // W6 (Fase 19): the native welcome proves the time-zone option values and
 // labels verbatim (staticCopyTimeZoneOptions, lane2-30) but Desktop only
 // proves the value America/Manaus after the switch
 // (desktopTimeZoneSelectionKeepsChoice). No mode branch in the product.
 // Fresh Desktop mount on welcome (1 render; PF1 duplication only bites
 // after a re-render, and this block reads nothing duplicated). Own label
 // reader (desktopW6ZoneLabel): staticZoneLabel lives in the lane2-30
 // block, which sits later in the scenario, so reusing it would be TDZ.
 const desktopW6ZoneLabel=(value,region)=>{
  const part=new Intl.DateTimeFormat('en',{timeZone:value,timeZoneName:'shortOffset'}).formatToParts(new Date()).find((item)=>item.type==='timeZoneName')?.value??'';
  const offset=part.replace(/^GMT$/,'UTC').replace(/^GMT([+-])/,'UTC$1').replace('-','\u2212');
  return `${region}${offset?` \u00b7 ${offset}`:''}`;
 };
 const desktopTimeZoneOptions=await fixture();
 const desktopTimeZoneOptionsWizard=mountFirstRunExperience(root,{...desktopTimeZoneOptions.ports,productMode:'desktop'});
 await delay();
 checks.desktopTimeZoneOptions=(()=>{const options=[...document.querySelectorAll('[data-first-run-time-zone] option')];const values=options.map((item)=>item.value);return values.slice(0,6).join(',')==='America/Bahia,America/Sao_Paulo,America/Manaus,America/Rio_Branco,America/Noronha,UTC'
  && values.includes('America/New_York') && values.includes('Europe/London')
  && new Set(values).size===values.length && values.length>300
  && options.slice(0,5).map((item)=>item.textContent.trim()).join('|')===[
    desktopW6ZoneLabel('America/Bahia','Salvador, Bahia'),
    desktopW6ZoneLabel('America/Sao_Paulo','Bras\u00edlia / S\u00e3o Paulo'),
    desktopW6ZoneLabel('America/Manaus','Manaus'),
    desktopW6ZoneLabel('America/Rio_Branco','Rio Branco'),
    desktopW6ZoneLabel('America/Noronha','Fernando de Noronha'),
  ].join('|');})();
 desktopTimeZoneOptionsWizard.destroy();

 // W7 (Fase 19): the native welcome proves the footer parent is the
 // settings section (footerParentIsWelcomeSettings, lane2-98) but Desktop
 // never reads the footer parent on welcome (only on ready, lane3-153,
 // and on spaces, lane3-157). No mode branch in the product. Fresh Desktop
 // mount on welcome (1 render). Own reader (desktopW7FooterParent):
 // footerParent lives in the lane2-98 block, which sits later in the
 // scenario, so reusing it would be TDZ.
 const desktopW7FooterParent=()=>document.querySelector('.ordax-first-run-footer')?.parentElement;
 const desktopWelcomeFooterParent=await fixture();
 const desktopWelcomeFooterParentWizard=mountFirstRunExperience(root,{...desktopWelcomeFooterParent.ports,productMode:'desktop'});
 await delay();
 checks.desktopFooterParentIsWelcomeSettings=document.querySelector('.ordax-first-run')?.dataset.firstRunStep==='welcome'
  && desktopW7FooterParent()?.classList.contains('ordax-first-run-welcome-settings')===true;
 desktopWelcomeFooterParentWizard.destroy();

 // W8 (Fase 19): Desktop proves the welcome settings h2 text
 // (desktopWelcomeStaticCopy, lane3-132) but the native mount only proves
 // the section aria-label (staticCopyWelcomeMetaAndSettings, lane2-30),
 // never the h2 text itself. No mode branch in the product. Fresh default
 // mount on welcome (1 render; PF1 duplication only bites after a
 // re-render, and this block reads neither guidance nor meta).
 const nativeWelcomeTitle=await fixture();
 const nativeWelcomeTitleWizard=mountFirstRunExperience(root,nativeWelcomeTitle.ports);
 await delay();
 checks.nativeWelcomeSettingsTitleReadsLanguageAndRegion=document.querySelector('.ordax-first-run-settings-title')?.textContent.trim()==='Idioma e regi\u00e3o';
 nativeWelcomeTitleWizard.destroy();

 // W9 (Fase 19): English welcome copy on Desktop, mirror of W1 (task
 // 124). desktopEnglishWelcomeTranslates (lane3-8) only proves 'Hello.'.
 // Nobody reads, in en-US on Desktop: the voice hint, the 'Language and
 // region' h2, the section aria-label and the hero detail. Values come
 // from the live render (the en-US table has 63 duplicated keys, 25 with
 // different values — the second wins; never copy from the first table
 // entry). The voice hint is .ordax-first-run-voice-hint, not guidance
 // or meta, so PF1 duplication does not touch it.
 const desktopEnglishWelcome=await fixture();
 const desktopEnglishWelcomeWizard=mountFirstRunExperience(root,{...desktopEnglishWelcome.ports,productMode:'desktop'});
 const desktopEnglishWelcomeSelect=document.querySelector('[data-first-run-locale]');
 if(!desktopEnglishWelcomeSelect)throw Error('Missing desktop welcome language selector');
 desktopEnglishWelcomeSelect.value='en-US';
 desktopEnglishWelcomeSelect.dispatchEvent(new Event('change',{bubbles:true}));
 await delay();
 checks.desktopEnglishWelcomeVoiceHintAbsent=document.querySelector('.ordax-first-run-voice-hint')===null
  && document.querySelector('.ordax-first-run')?.dataset.firstRunStep==='welcome';
 checks.desktopEnglishWelcomeSettingsTranslate=document.querySelector('.ordax-first-run-settings-title')?.textContent.trim()==='Language and region'
  && document.querySelector('.ordax-first-run-welcome-settings')?.getAttribute('aria-label')==='Language and region';
 checks.desktopEnglishWelcomeHeroDetailTranslates=document.querySelector('.ordax-first-run-header p')?.textContent.trim()==='This is your OrdaX. In a few minutes it will have your look, your language and your worlds.';
 desktopEnglishWelcomeWizard.destroy();

 // W10 (Fase 19, fraco): the time-zone branch of onChange only writes the
 // draft, without render() (first-run.mjs:1834-1835) — the locale select
 // node survives a time-zone switch. No check asserts node identity
 // (lane2-84 only proves the locale select keeps its *value* after a
 // re-render, the opposite branch). Fresh default mount on welcome
 // (1 render; PF1 duplication only bites after a re-render).
 const timeZoneNoRerender=await fixture();
 const timeZoneNoRerenderWizard=mountFirstRunExperience(root,timeZoneNoRerender.ports);
 await delay();
 const w10LocaleBefore=document.querySelector('[data-first-run-locale]');
 const w10TimeZoneSelect=document.querySelector('[data-first-run-time-zone]');
 if(!w10LocaleBefore||!w10TimeZoneSelect)throw Error('Missing welcome selectors');
 w10TimeZoneSelect.value='America/Manaus';
 w10TimeZoneSelect.dispatchEvent(new Event('change',{bubbles:true}));
 await delay();
 checks.timeZoneSwitchDoesNotRerender=document.querySelector('[data-first-run-locale]')===w10LocaleBefore
  && document.querySelector('[data-first-run-time-zone]')?.value==='America/Manaus'
  && w10LocaleBefore.value==='pt-BR';
 timeZoneNoRerenderWizard.destroy();

 // Q1: on welcome the rail marks only Idioma current (stepIndex 0, no
 // completed steps) and the rest pending, with aria-current on Idioma.
 // The main only proves the rail labels here (railStartsInPortuguese);
 // no patch asserts the states (grep for 'Idioma:current': 0).
 const q1RailStates=()=>[...document.querySelectorAll('.ordax-first-run-steps li')].map((item)=>railStepLabel(item)+':'+item.dataset.state).join(',');
 const q1RailCurrent=()=>document.querySelector('.ordax-first-run-steps li[aria-current="step"]')?.textContent.trim() ?? '';
 const q1RailFixture=await fixture();
 const q1RailWizard=mountFirstRunExperience(root,q1RailFixture.ports);
 checks.nativeRailStatesAtWelcome=q1RailStates()==='Idioma:current,Rede:pending,Conta:pending,Proteção:pending,Espaços:pending,Aura:pending,Pronto:pending'
  && q1RailCurrent()==='Idioma'
  && document.querySelectorAll('.ordax-first-run-steps li[data-state="done"]').length===0;
 q1RailWizard.destroy();

 // Q2: on network the rail marks Idioma done, Rede current, the rest
 // pending, with aria-current on Rede. No patch contains 'Rede:current'
 // (grep: 0 in the whole corpus).
 const q2RailStates=()=>[...document.querySelectorAll('.ordax-first-run-steps li')].map((item)=>railStepLabel(item)+':'+item.dataset.state).join(',');
 const q2RailCurrent=()=>document.querySelector('.ordax-first-run-steps li[aria-current="step"]')?.textContent.trim() ?? '';
 const q2RailFixture=await fixture();
 const q2RailWizard=mountFirstRunExperience(root,q2RailFixture.ports);
 await click('next');
 if(document.querySelector('.ordax-first-run')?.dataset.firstRunStep!=='network')throw Error('Rail-at-network proof must reach network');
 checks.nativeRailStatesAtNetwork=q2RailStates()==='Idioma:done,Rede:current,Conta:pending,Proteção:pending,Espaços:pending,Aura:pending,Pronto:pending'
  && q2RailCurrent()==='Rede';
 q2RailWizard.destroy();

 // Q3: on security the rail marks Idioma, Rede and Conta done, Proteção
 // current, the rest pending, with aria-current on Proteção. The main
 // only proves the done labels via back-navigation
 // (backFromSpacesReturnsToSecurity); the only 'Proteção:current' in the
 // corpus is lane3-180, Desktop (no Network step).
 const q3RailStates=()=>[...document.querySelectorAll('.ordax-first-run-steps li')].map((item)=>railStepLabel(item)+':'+item.dataset.state).join(',');
 const q3RailCurrent=()=>document.querySelector('.ordax-first-run-steps li[aria-current="step"]')?.textContent.trim() ?? '';
 const q3RailFixture=await fixture();
 const q3RailWizard=mountFirstRunExperience(root,q3RailFixture.ports);
 await reachAccount();
 await click('account-local');
 if(document.querySelector('.ordax-first-run')?.dataset.firstRunStep!=='security')throw Error('Rail-at-security proof must reach security');
 checks.nativeRailStatesAtSecurity=q3RailStates()==='Idioma:done,Rede:done,Conta:done,Proteção:current,Espaços:pending,Aura:pending,Pronto:pending'
  && q3RailCurrent()==='Proteção';
 q3RailWizard.destroy();

 // Q4: on spaces the rail marks Idioma, Rede, Conta and Proteção done,
 // Espaços current, Aura and Pronto pending, with aria-current on
 // Espaços. No patch contains 'Espaços:current' (grep: 0 in the whole
 // corpus); the main proves selection/count/receipt, never the rail
 // states on this step.
 const q4RailStates=()=>[...document.querySelectorAll('.ordax-first-run-steps li')].map((item)=>railStepLabel(item)+':'+item.dataset.state).join(',');
 const q4RailCurrent=()=>document.querySelector('.ordax-first-run-steps li[aria-current="step"]')?.textContent.trim() ?? '';
 const q4RailFixture=await fixture();
 yield {...checks};
 const q4RailWizard=mountFirstRunExperience(root,q4RailFixture.ports);
 await reachAccount();
 await click('account-local');
 await click('next');
 if(document.querySelector('.ordax-first-run')?.dataset.firstRunStep!=='spaces')throw Error('Rail-at-spaces proof must reach spaces');
 checks.nativeRailStatesAtSpaces=q4RailStates()==='Idioma:done,Rede:done,Conta:done,Proteção:done,Espaços:current,Aura:pending,Pronto:pending'
  && q4RailCurrent()==='Espaços';
 q4RailWizard.destroy();

 // Q5: on aura the rail marks Idioma, Rede, Conta, Proteção and Espaços
 // done, Aura current, Pronto pending, with aria-current on Aura. No
 // patch contains 'Aura:current' (grep: 0 in the whole corpus); the main
 // proves the back button and the selection surviving the return, never
 // the rail states on this step.
 const q5RailStates=()=>[...document.querySelectorAll('.ordax-first-run-steps li')].map((item)=>railStepLabel(item)+':'+item.dataset.state).join(',');
 const q5RailCurrent=()=>document.querySelector('.ordax-first-run-steps li[aria-current="step"]')?.textContent.trim() ?? '';
 const q5RailFixture=await fixture();
 const q5RailWizard=mountFirstRunExperience(root,q5RailFixture.ports);
 await reachAccount();
 await click('account-local');
 await click('next');
 await click('next');
 if(document.querySelector('.ordax-first-run')?.dataset.firstRunStep!=='aura')throw Error('Rail-at-aura proof must reach aura');
 checks.nativeRailStatesAtAura=q5RailStates()==='Idioma:done,Rede:done,Conta:done,Proteção:done,Espaços:done,Aura:current,Pronto:pending'
  && q5RailCurrent()==='Aura';
 q5RailWizard.destroy();

 // Q6: on ready the rail marks the first six steps done and Pronto
 // current, with aria-current on Pronto. The only 'Pronto:current' in
 // the corpus is lane3-174, Desktop (five done, no Network step); the
 // main proves receipt values and completion, never the rail states on
 // the native review.
 const q6RailStates=()=>[...document.querySelectorAll('.ordax-first-run-steps li')].map((item)=>railStepLabel(item)+':'+item.dataset.state).join(',');
 const q6RailCurrent=()=>document.querySelector('.ordax-first-run-steps li[aria-current="step"]')?.textContent.trim() ?? '';
 const q6RailFixture=await fixture();
 const q6RailWizard=mountFirstRunExperience(root,q6RailFixture.ports);
 await reachAccount();
 await click('account-local');
 await click('next');
 await click('next');
 await click('next');
 if(document.querySelector('.ordax-first-run')?.dataset.firstRunStep!=='ready')throw Error('Rail-at-ready proof must reach final review');
 checks.nativeRailStatesAtReady=q6RailStates()==='Idioma:done,Rede:done,Conta:done,Proteção:done,Espaços:done,Aura:done,Pronto:current'
  && q6RailCurrent()==='Pronto';
 await click('finish');
 checks.nativeRailStatesAtReadyFlowCompletes=q6RailFixture.state.completed && q6RailFixture.writes.length===1;

 // Leaving welcome writes the locale/timezone draft, but go() never
 // clears it: switching to en-US + America/Manaus, walking to network
 // and back must show the same two selects (and documentElement.lang).
 const s1LocaleSelect=()=>document.querySelector('[data-first-run-locale]');
 const s1ZoneSelect=()=>document.querySelector('[data-first-run-time-zone]');
 const s1Change=(select,value)=>{select.value=value;select.dispatchEvent(new Event('change',{bubbles:true}));};
 const s1Fixture=await fixture();
 const s1Wizard=mountFirstRunExperience(root,s1Fixture.ports);
 s1Change(s1LocaleSelect(),'en-US');await delay();
 s1Change(s1ZoneSelect(),'America/Manaus');await delay();
 await click('next');await delay();
 if(document.querySelector('.ordax-first-run')?.dataset.firstRunStep!=='network')throw Error('S1 must reach network');
 await click('back');await delay();
 if(document.querySelector('.ordax-first-run')?.dataset.firstRunStep!=='welcome')throw Error('S1 must return to welcome');
 checks.welcomeRoundTripKeepsLocaleAndZone=s1LocaleSelect()?.value==='en-US'
  && s1ZoneSelect()?.value==='America/Manaus'
  && document.documentElement.lang==='en-US' && get('back')===null;
 s1Wizard.destroy();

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
 const spaceMarkers=()=>[...document.querySelectorAll('.ordax-first-run-space-card .ordax-first-run-space-marker')].map((marker)=>marker.textContent.trim()).join(',');
 checks.spaceSelectionStartsWithThree=spaceCount()==='3 escolhidos'
  && studyCard()?.getAttribute('aria-pressed')==='false';
 // The selected cards carry a visible "✓" marker; the unselected ones
 // carry an empty marker (work, personal, creation selected by default).
 checks.spaceMarkersShowSelectedByDefault=spaceMarkers()==='✓,✓,✓,,'
  && [...document.querySelectorAll('.ordax-first-run-space-marker')].every((marker)=>marker.getAttribute('aria-hidden')==='true');
 checks.spacesPrimaryReadsCreateThreeSpaces=get('next')?.textContent.trim()==='Criar 3 Espaços';
 if(!studyCard())throw Error('Missing study space card');
 studyCard().click();await delay();
 checks.spaceSelectionTogglesCount=spaceCount()==='4 escolhidos'
  && studyCard()?.getAttribute('aria-pressed')==='true';
 checks.spaceMarkerAppearsAfterToggle=spaceMarkers()==='✓,✓,✓,✓,';
 checks.spacesPrimaryReadsCreateFourSpaces=get('next')?.textContent.trim()==='Criar 4 Espaços';
 // The voice/describe control is disabled by design: it must stay visibly
 // unavailable on the spaces step, with the help text explaining why.
 checks.voiceButtonDisabledByDesign=get('spaces-describe')!==null
  && get('spaces-describe').disabled
  && get('spaces-describe').title==='Entrada por voz ainda não está disponível';
 checks.voiceHelpTextVisible=document.querySelector('.ordax-first-run-spaces-prompt p')?.textContent.trim()==='Prefere descrever? A entrada por voz ainda não está disponível nesta jornada.';
 checks.spacesDescribeButtonReadsLabel=get('spaces-describe')?.textContent.trim()==='Descrever minha rotina';

 // H1: each space card carries its own backdrop image (first-run.mjs:957).
 // The gradient is shared; only the file distinguishes the cards. Titles
 // and descriptions are proved elsewhere (lane2-30/71, pending), the image
 // never was: 0 occurrences of any card image file in the smoke or patches.
 const spaceCardImage={work:'ordax-web-wallpaper.jpg',personal:'demo-salvador-3.jpg',creation:'demo-salvador-2.jpg',study:'ordax-landscape.jpg',family:'demo-salvador-1.jpg'};
 const spaceCards=[...document.querySelectorAll('.ordax-first-run-space-card')];
 checks.spaceCardImagesMatchExpectedFile=spaceCards.length===5
  && spaceCards.every((card)=>(card.style.backgroundImage??'').includes(spaceCardImage[card.dataset.spaceId]));
 checks.spaceCardImagesAreDistinct=new Set(spaceCards.map((card)=>card.style.backgroundImage)).size===5;
 await click('next');await click('next');
 if(document.querySelector('.ordax-first-run')?.dataset.firstRunStep!=='ready')throw Error('Spaces must lead to final review through aura');
 const spacesTerm=[...document.querySelectorAll('.ordax-first-run-summary dt')].find((term)=>term.textContent.trim()==='Espaços');
 checks.spaceSelectionReachesReceipt=spacesTerm?.nextElementSibling?.textContent.trim()==='4 sugestões escolhidas; ainda não criadas'
  && [...document.querySelectorAll('.ordax-first-run-ready-space')].map((tile)=>tile.textContent.trim()).join(',')==='Trabalho,Pessoal,Criação,Estudo';
 await click('finish');
 checks.spaceSelectionCompletesWithFour=spaceSelection.state.completed && spaceSelection.writes.length===1;
 // Deselecting a default space must drop the count, the primary label and
 // the receipt tile: the only count value the smoke never read was 2
 // (0 and 1 are lane2-9; 3 and 4 are main). Toggling back restores 3.
 const deselectFixture=await fixture();
 mountFirstRunExperience(root,deselectFixture.ports);
 await reachAccount();
 await click('account-local');
 await click('next');
 if(document.querySelector('.ordax-first-run')?.dataset.firstRunStep!=='spaces')throw Error('Missing spaces step');
 const deselectSpaceCount=()=>document.querySelector('.ordax-first-run-spaces-count')?.textContent.trim()??'';
 const deselectSpaceCard=(id)=>document.querySelector('[data-space-id="'+id+'"]');
 const deselectNextLabel=()=>get('next')?.textContent.trim()??'';
 if(!deselectSpaceCard('work'))throw Error('Missing work space card');
 deselectSpaceCard('work').click();await delay();
 checks.spacesDeselectDefaultDropsCountAndPrimary=deselectSpaceCount()==='2 escolhidos'
  && deselectNextLabel()==='Criar 2 Espaços'
  && deselectSpaceCard('work')?.getAttribute('aria-pressed')==='false';
 deselectSpaceCard('work').click();await delay();
 checks.spacesDeselectRestoresThree=deselectSpaceCount()==='3 escolhidos'
  && deselectNextLabel()==='Criar 3 Espaços';
 deselectSpaceCard('work').click();await delay();
 await click('next');await click('next');
 if(document.querySelector('.ordax-first-run')?.dataset.firstRunStep!=='ready')throw Error('Spaces must lead to final review through aura');
 const deselectSpacesTerm=[...document.querySelectorAll('.ordax-first-run-summary dt')].find((term)=>term.textContent.trim()==='Espaços');
 checks.spacesDeselectDefaultDropsReceiptTile=deselectSpacesTerm?.nextElementSibling?.textContent.trim()==='2 sugestões escolhidas; ainda não criadas'
  && [...document.querySelectorAll('.ordax-first-run-ready-space')].map((tile)=>tile.textContent.trim()).join(',')==='Pessoal,Criação';
 await click('finish');
 checks.spacesDeselectDefaultCompletes=deselectFixture.state.completed && deselectFixture.writes.length===1;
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

 // Five is the only count the smoke never read (0 and 1 are lane2-9;
 // 2 is lane2-117; 3 and 4 are main): selecting the two unselected
 // spaces must read "5 escolhidos" / "Criar 5 Espaços" and list all
 // five tiles in the final review, in DOM order.
 const selectAllFixture=await fixture();
 mountFirstRunExperience(root,selectAllFixture.ports);
 await reachAccount();
 await click('account-local');
 await click('next');
 if(document.querySelector('.ordax-first-run')?.dataset.firstRunStep!=='spaces')throw Error('Missing spaces step');
 const allFiveCount=()=>document.querySelector('.ordax-first-run-spaces-count')?.textContent.trim()??'';
 const allFiveCard=(id)=>document.querySelector('[data-space-id="'+id+'"]');
 const allFiveNext=()=>get('next')?.textContent.trim()??'';
 if(!allFiveCard('family'))throw Error('Missing family space card');
 allFiveCard('study').click();await delay();
 allFiveCard('family').click();await delay();
 checks.spacesSelectAllFiveReadsCountAndPrimary=allFiveCount()==='5 escolhidos'
  && allFiveNext()==='Criar 5 Espaços'
  && allFiveCard('study')?.getAttribute('aria-pressed')==='true'
  && allFiveCard('family')?.getAttribute('aria-pressed')==='true';
 await click('next');await click('next');
 if(document.querySelector('.ordax-first-run')?.dataset.firstRunStep!=='ready')throw Error('Spaces must lead to final review through aura');
 const allFiveTerm=[...document.querySelectorAll('.ordax-first-run-summary dt')].find((term)=>term.textContent.trim()==='Espaços');
 checks.spacesSelectAllFiveReadsReceipt=allFiveTerm?.nextElementSibling?.textContent.trim()==='5 sugestões escolhidas; ainda não criadas'
  && [...document.querySelectorAll('.ordax-first-run-ready-space')].map((tile)=>tile.textContent.trim()).join(',')==='Trabalho,Pessoal,Criação,Estudo,Família';
 await click('finish');
 checks.spacesSelectAllFiveCompletes=selectAllFixture.state.completed && selectAllFixture.writes.length===1;

 // The space card titles were never read: the gallery proves only the
 // descriptions, and the ready tiles prove only the four default spaces.
 // "Família" sits outside the default selection, so its title stays
 // unproven until it is selected and shown as a ready tile.
 const familyFixture=await fixture();
 mountFirstRunExperience(root,familyFixture.ports);
 await reachAccount();
 await click('account-local');
 await click('next');
 if(document.querySelector('.ordax-first-run')?.dataset.firstRunStep!=='spaces')throw Error('Missing spaces step');
 checks.spaceCardTitlesReadInDomOrder=[...document.querySelectorAll('.ordax-first-run-space-card strong')].map((title)=>title.textContent.trim()).join(',')==='Trabalho,Pessoal,Criação,Estudo,Família';
 const familyCard=()=>document.querySelector('[data-space-id="family"]');
 if(!familyCard())throw Error('Missing family space card');
 familyCard().click();await delay();
 checks.familySelectionUpdatesCount=spaceCount()==='4 escolhidos'
  && familyCard()?.getAttribute('aria-pressed')==='true';
 await click('next');await click('next');
 if(document.querySelector('.ordax-first-run')?.dataset.firstRunStep!=='ready')throw Error('Spaces must lead to final review through aura');
 checks.familyTileShowsInReady=[...document.querySelectorAll('.ordax-first-run-ready-space')].map((tile)=>tile.textContent.trim()).join(',')==='Trabalho,Pessoal,Criação,Família';
 await click('finish');
 checks.familySelectionCompletesWithFour=familyFixture.state.completed && familyFixture.writes.length===1;

 // The space cards carry their own selection marker: a "✓" on the selected
 // card and nothing on the others. Titles, aria-pressed, the counter and
 // the ready tiles are all proven, but the marker itself — the visual
 // confirmation of the selection on the card — was never read directly.
 const markerFixture=await fixture();
 const markerWizard=mountFirstRunExperience(root,markerFixture.ports);
 await reachAccount();
 await click('account-local');
 await click('next');
 if(document.querySelector('.ordax-first-run')?.dataset.firstRunStep!=='spaces')throw Error('Missing spaces step');
 const spaceMarker=(card)=>card?.querySelector('.ordax-first-run-space-marker');
 checks.spaceMarkerShowsCheckOnSelected=spaceMarker(document.querySelector('[data-space-id="work"]'))?.textContent==='✓'
  && spaceMarker(document.querySelector('[data-space-id="work"]'))?.getAttribute('aria-hidden')==='true'
  && spaceMarker(studyCard())?.textContent==='';
 studyCard().click();await delay();
 checks.spaceMarkerShowsCheckAfterSelecting=spaceMarker(studyCard())?.textContent==='✓'
  && spaceMarker(studyCard())?.getAttribute('aria-hidden')==='true'
  && spaceMarker(document.querySelector('[data-space-id="family"]'))?.textContent==='';
 markerWizard.destroy();

 // The spaces count is only proved at 3 and 4, and several primary-button
 // labels are never read. Deselecting down to one and zero must update
 // the count, the button and the receipt; the network step without an
 // SSID and the ready step must label the primary button for the mode,
 // and the account step must label its primary action with a session.
 // ("Sair e continuar sem conta" is proved by lane2-5-r6, in
 // integration — not re-asserted here.)
 const edgeSpaces=await fixture();
 mountFirstRunExperience(root,edgeSpaces.ports);
 await reachAccount();
 await click('account-local');
 await click('next');
 if(document.querySelector('.ordax-first-run')?.dataset.firstRunStep!=='spaces')throw Error('Missing spaces step');
 const edgeSpaceCount=()=>document.querySelector('.ordax-first-run-spaces-count')?.textContent.trim()??'';
 const edgeSpaceCard=(id)=>document.querySelector(`[data-space-id="${id}"]`);
 const edgeNextLabel=()=>get('next')?.textContent.trim()??'';
 const edgeSpacesTerm=()=>[...document.querySelectorAll('.ordax-first-run-summary dt')].find((term)=>term.textContent.trim()==='Espaços')?.nextElementSibling?.textContent.trim()??'';
 if(!edgeSpaceCard('work')||!edgeSpaceCard('personal'))throw Error('Missing default space cards');
 edgeSpaceCard('work').click();await delay();
 edgeSpaceCard('personal').click();await delay();
 checks.oneSpaceSingularButton=edgeSpaceCount()==='1 escolhido'
  && edgeNextLabel()==='Criar 1 Espaço';
 await click('next');await click('next');
 if(document.querySelector('.ordax-first-run')?.dataset.firstRunStep!=='ready')throw Error('Spaces must lead to final review through aura');
 checks.oneSpaceReceiptSingular=edgeSpacesTerm()==='1 sugestão escolhida; ainda não criada';
 await click('finish');
 checks.oneSpaceCompletes=edgeSpaces.state.completed && edgeSpaces.writes.length===1;
 const zeroSpaces=await fixture();
 mountFirstRunExperience(root,zeroSpaces.ports);
 await reachAccount();
 await click('account-local');
 await click('next');
 if(document.querySelector('.ordax-first-run')?.dataset.firstRunStep!=='spaces')throw Error('Missing spaces step');
 for(const id of ['work','personal','creation']){edgeSpaceCard(id).click();await delay();}
 checks.zeroSpacesButton=edgeSpaceCount()==='0 escolhidos'
  && edgeNextLabel()==='Criar 0 Espaços';
 await click('next');await click('next');
 if(document.querySelector('.ordax-first-run')?.dataset.firstRunStep!=='ready')throw Error('Spaces must lead to final review through aura');
 checks.zeroSpacesReceipt=edgeSpacesTerm()==='0 sugestões escolhidas; ainda não criadas';
 await click('finish');
 checks.zeroSpacesCompletes=zeroSpaces.state.completed && zeroSpaces.writes.length===1;
 const offlineLabel=await fixture();
 const offlineLabelWizard=mountFirstRunExperience(root,offlineLabel.ports);
 await click('next');
 if(document.querySelector('.ordax-first-run')?.dataset.firstRunStep!=='network')throw Error('Missing network step');
 checks.networkButtonReadsContinueOffline=get('next')?.textContent.trim()==='Continuar offline';
 offlineLabelWizard.destroy();
 yield {...checks};
 const readyLabel=await fixture();
 mountFirstRunExperience(root,readyLabel.ports);
 await reachAccount();
 await click('account-local');
 await click('next');await click('next');await click('next');
 if(document.querySelector('.ordax-first-run')?.dataset.firstRunStep!=='ready')throw Error('Missing ready step');
 checks.readyButtonReadsEnter=get('finish')?.textContent.trim()==='Entrar no OrdaX';
 await click('finish');
 const readyDesktop=await fixture();
 mountFirstRunExperience(root,{...readyDesktop.ports,productMode:'desktop'});
 await click('next');
 await click('account-local');
 await click('next');await click('next');await click('next');
 if(document.querySelector('.ordax-first-run')?.dataset.firstRunStep!=='ready')throw Error('Missing ready step');
 checks.readyButtonReadsStartDesktop=get('finish')?.textContent.trim()==='Começar a usar o OrdaX';
 await click('finish');
 const accountLabels=await fixture({identity:true});
 const accountLabelsWizard=mountFirstRunExperience(root,accountLabels.ports);
 await reachAccount();
 checks.accountPrimaryReadsContinueWithAccount=get('account-identity')?.textContent.trim()==='Continuar com esta conta';
 accountLabelsWizard.destroy();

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
 const backDoneLabels=()=>[...document.querySelectorAll('.ordax-first-run-steps li[data-state="done"]')].map((item)=>railStepLabel(item)).join(',');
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

 // `aria-pressed` is proved on the default mount by main, but
 // `dataset.selected` was never read there (only lane3-133 proves it on
 // Desktop): the selected state of the cards must match the default
 // three and flip with a toggle.
 const nativeSelectedFixture=await fixture();
 mountFirstRunExperience(root,nativeSelectedFixture.ports);
 await reachAccount();
 await click('account-local');
 await click('next');
 if(document.querySelector('.ordax-first-run')?.dataset.firstRunStep!=='spaces')throw Error('Missing spaces step');
 const nativeSelectedCard=(id)=>document.querySelector('[data-space-id="'+id+'"]');
 const nativeSelectedMap=()=>['work','personal','creation','study','family'].map((id)=>nativeSelectedCard(id)?.dataset.selected).join(',');
 if(!nativeSelectedCard('study'))throw Error('Missing study space card');
 checks.nativeSpaceCardsSelectedByDefault=nativeSelectedMap()==='true,true,true,false,false';
 nativeSelectedCard('study').click();await delay();
 checks.nativeSpaceCardsSelectedAfterToggle=nativeSelectedMap()==='true,true,true,true,false'
  && nativeSelectedCard('study')?.getAttribute('aria-pressed')==='true';
 await click('next');await click('next');
 if(document.querySelector('.ordax-first-run')?.dataset.firstRunStep!=='ready')throw Error('Spaces must lead to final review through aura');
 await click('finish');
 checks.nativeSpaceCardsSelectedCompletes=nativeSelectedFixture.state.completed && nativeSelectedFixture.writes.length===1;

 // AQ1 (lane2-143): the footer belongs to the step panel on account and
 // security, and to the card on spaces. The welcome/network/aura/ready
 // parents are proved by lane2-98 (pending) and the Desktop security/spaces
 // parents by lane3-177/157; the native account/security/spaces parents
 // were never asserted.
 const aq144FooterParent=()=>document.querySelector('.ordax-first-run-footer')?.parentElement?.className ?? '';
 const aq144Step=()=>document.querySelector('.ordax-first-run')?.dataset.firstRunStep;
 const aq144Footer=await fixture();
 const aq144Wizard=mountFirstRunExperience(root,aq144Footer.ports);
 await reachAccount();
 checks.nativeAccountFooterParentIsStepPanel=aq144Step()==='account'
  && aq144FooterParent().split(' ').includes('ordax-first-run-step-panel');
 await click('account-local');
 checks.nativeSecurityFooterParentIsStepPanel=aq144Step()==='security'
  && aq144FooterParent().split(' ').includes('ordax-first-run-step-panel');
 await click('next');
 checks.nativeSpacesFooterParentIsCard=aq144Step()==='spaces'
  && aq144FooterParent().split(' ').includes('ordax-first-run-card');
 aq144Wizard.destroy();

 // The back button was proved from aura, spaces, account, security and
 // network — but never from the final review. Going back from ready
 // must return to aura, keep the terms acceptance, and clear a failed
 // save error (go() resets completionError).
 const readyBack=await fixture();
 mountFirstRunExperience(root,readyBack.ports);
 await reachAccount();
 await click('account-local');
 await click('next');await click('next');await click('next');
 if(document.querySelector('.ordax-first-run')?.dataset.firstRunStep!=='ready')throw Error('Missing ready step');
 const readyBackDoneLabels=()=>[...document.querySelectorAll('.ordax-first-run-steps li[data-state="done"]')].map((item)=>railStepLabel(item)).join(',');
 const readyConsent=document.querySelector('[data-first-run-system-terms-acceptance]');
 if(!readyConsent)throw Error('Missing terms acceptance');
 readyConsent.checked=true;
 readyConsent.dispatchEvent(new Event('change',{bubbles:true}));
 await delay();
 const readyBackButtonReady=get('back')!==null && !get('back').disabled
  && get('finish')!==null && !get('finish').disabled;
 await click('back');
 checks.backFromReadyReturnsToAura=readyBackButtonReady
  && document.querySelector('.ordax-first-run')?.dataset.firstRunStep==='aura'
  && readyBackDoneLabels()==='Idioma,Rede,Conta,Proteção,Espaços';
 await click('next');
 if(document.querySelector('.ordax-first-run')?.dataset.firstRunStep!=='ready')throw Error('Back then forward must return to final review');
 const readyBackTermsKept=document.querySelector('[data-first-run-system-terms-acceptance]')?.checked===true
  && get('finish')!==null && !get('finish').disabled;
 await click('finish');
 checks.backFromReadyKeepsTermsAcceptance=readyBackTermsKept
  && readyBack.state.completed && readyBack.writes.length===1;

 const readyBackFailed=await fixture({failSave:true});
 mountFirstRunExperience(root,readyBackFailed.ports);
 await reachAccount();
 await click('account-local');
 await click('next');await click('next');await click('next');
 if(document.querySelector('.ordax-first-run')?.dataset.firstRunStep!=='ready')throw Error('Missing ready step');
 await click('finish');
 const failedSaveErrorShown=!!document.querySelector('.ordax-first-run-error')
  && !readyBackFailed.state.completed && readyBackFailed.writes.length===0;
 await click('back');
 const failedSaveErrorClearedOnBack=document.querySelector('.ordax-first-run')?.dataset.firstRunStep==='aura'
  && document.querySelector('.ordax-first-run-error')===null;
 await click('next');
 if(document.querySelector('.ordax-first-run')?.dataset.firstRunStep!=='ready')throw Error('Back then forward must return to final review');
 const failedSaveErrorClearedOnReturn=document.querySelector('.ordax-first-run-error')===null
  && get('finish')!==null && !get('finish').disabled;
 readyBackFailed.failSave(false);
 await click('finish');
 checks.backFromReadyClearsFailedSaveError=failedSaveErrorShown && failedSaveErrorClearedOnBack
  && failedSaveErrorClearedOnReturn
  && readyBackFailed.state.completed && readyBackFailed.writes.length===1;

 // The back button was proved from aura, spaces, account and security on
 // Desktop — but never from the final review. Going back from ready must
 // return to aura, keep the terms acceptance, and clear a failed save
 // error with the Desktop message (go() resets completionError).
 const desktopReadyBack=await fixture();
 mountFirstRunExperience(root,{...desktopReadyBack.ports,productMode:'desktop'});
 await click('next');
 if(document.querySelector('.ordax-first-run')?.dataset.firstRunStep!=='account')throw Error('Desktop welcome must lead to account');
 await click('account-local');
 await click('next');await click('next');await click('next');
 if(document.querySelector('.ordax-first-run')?.dataset.firstRunStep!=='ready')throw Error('Missing ready step');
 const desktopReadyBackDoneLabels=()=>[...document.querySelectorAll('.ordax-first-run-steps li[data-state="done"]')].map((item)=>railStepLabel(item)).join(',');
 const desktopReadyConsent=document.querySelector('[data-first-run-system-terms-acceptance]');
 if(!desktopReadyConsent)throw Error('Missing terms acceptance');
 desktopReadyConsent.checked=true;
 desktopReadyConsent.dispatchEvent(new Event('change',{bubbles:true}));
 await delay();
 const desktopReadyBackButtonReady=get('back')!==null && !get('back').disabled
  && get('finish')!==null && !get('finish').disabled;
 await click('back');
 checks.desktopBackFromReadyReturnsToAura=desktopReadyBackButtonReady
  && document.querySelector('.ordax-first-run')?.dataset.firstRunStep==='aura'
  && desktopReadyBackDoneLabels()==='Idioma,Conta,Proteção,Espaços';
 await click('next');
 if(document.querySelector('.ordax-first-run')?.dataset.firstRunStep!=='ready')throw Error('Back then forward must return to final review');
 const desktopReadyBackTermsKept=document.querySelector('[data-first-run-system-terms-acceptance]')?.checked===true
  && get('finish')!==null && !get('finish').disabled;
 await click('finish');
 checks.desktopBackFromReadyKeepsTermsAcceptance=desktopReadyBackTermsKept
  && desktopReadyBack.state.completed && desktopReadyBack.writes.length===1;

 const desktopReadyBackFailed=await fixture({failSave:true});
 mountFirstRunExperience(root,{...desktopReadyBackFailed.ports,productMode:'desktop'});
 await click('next');
 if(document.querySelector('.ordax-first-run')?.dataset.firstRunStep!=='account')throw Error('Desktop welcome must lead to account');
 await click('account-local');
 await click('next');await click('next');await click('next');
 if(document.querySelector('.ordax-first-run')?.dataset.firstRunStep!=='ready')throw Error('Missing ready step');
 await click('finish');
 const desktopFailedSaveErrorShown=document.querySelector('.ordax-first-run-error')?.textContent.trim()==='Não foi possível salvar a configuração inicial. O assistente continua aberto para tentar novamente.'
  && !desktopReadyBackFailed.state.completed && desktopReadyBackFailed.writes.length===0;
 await click('back');
 const desktopFailedSaveErrorClearedOnBack=document.querySelector('.ordax-first-run')?.dataset.firstRunStep==='aura'
  && document.querySelector('.ordax-first-run-error')===null;
 await click('next');
 if(document.querySelector('.ordax-first-run')?.dataset.firstRunStep!=='ready')throw Error('Back then forward must return to final review');
 const desktopFailedSaveErrorClearedOnReturn=document.querySelector('.ordax-first-run-error')===null
  && get('finish')!==null && !get('finish').disabled;
 desktopReadyBackFailed.failSave(false);
 await click('finish');
 checks.desktopBackFromReadyClearsFailedSaveError=desktopFailedSaveErrorShown && desktopFailedSaveErrorClearedOnBack
  && desktopFailedSaveErrorClearedOnReturn
  && desktopReadyBackFailed.state.completed && desktopReadyBackFailed.writes.length===1;

 // Going back was only proved in native/USB mode. On Desktop the rail
 // has no network step, so going back from security must recompute done
 // as exactly "Idioma,Conta" — with no "Rede" in it.
 const desktopBackFixture=await fixture();
 mountFirstRunExperience(root,{...desktopBackFixture.ports,productMode:'desktop'});
 await click('next');
 await click('account-local');
 await click('next');
 if(document.querySelector('.ordax-first-run')?.dataset.firstRunStep!=='spaces')throw Error('Missing desktop spaces step');
 const desktopBackSpaceCount=()=>document.querySelector('.ordax-first-run-spaces-count')?.textContent.trim()??'';
 const desktopBackStudyCard=()=>document.querySelector('[data-space-id="study"]');
 const desktopBackDoneLabels=()=>[...document.querySelectorAll('.ordax-first-run-steps li[data-state="done"]')].map((item)=>railStepLabel(item)).join(',');
 if(!desktopBackStudyCard())throw Error('Missing desktop study space card');
 desktopBackStudyCard().click();await delay();
 await click('next');
 if(document.querySelector('.ordax-first-run')?.dataset.firstRunStep!=='aura')throw Error('Missing desktop aura step');
 checks.desktopBackButtonPresentOnAura=get('back')!==null && !get('back').disabled;
 await click('back');
 checks.desktopBackFromAuraKeepsSpaceSelection=document.querySelector('.ordax-first-run')?.dataset.firstRunStep==='spaces'
  && desktopBackSpaceCount()==='4 escolhidos'
  && desktopBackStudyCard()?.getAttribute('aria-pressed')==='true';
 await click('back');
 checks.desktopBackFromSpacesReturnsToSecurity=document.querySelector('.ordax-first-run')?.dataset.firstRunStep==='security'
  && desktopBackDoneLabels()==='Idioma,Conta';
 await click('next');
 await click('next');
 await click('next');
 if(document.querySelector('.ordax-first-run')?.dataset.firstRunStep!=='ready')throw Error('Desktop back then forward must reach final review');
 const desktopBackSpacesTerm=[...document.querySelectorAll('.ordax-first-run-summary dt')].find((term)=>term.textContent.trim()==='Espaços');
 checks.desktopBackThenForwardKeepsReceipt=desktopBackSpacesTerm?.nextElementSibling?.textContent.trim()==='4 sugestões escolhidas; ainda não criadas';
 await click('finish');
 checks.desktopBackThenForwardCompletes=desktopBackFixture.state.completed && desktopBackFixture.writes.length===1;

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

 // AT2 (lane2-164): on the ready step the footer is a direct child of the
 // card, appended after the body — the only native step whose footer does
 // not live inside a panel or the welcome settings (only the Desktop
 // ready parent was pinned).
 const at2Fixture=await fixture();
 yield {...checks};
 const at2Wizard=mountFirstRunExperience(root,at2Fixture.ports);
 await reachAccount();
 await click('account-local');await click('next');await click('next');await click('next');
 if(document.querySelector('.ordax-first-run')?.dataset.firstRunStep!=='ready')throw Error('Missing AT2 ready step');
 const at2Footer=get('finish')?.closest('footer');
 checks.readyFooterParentIsCard=at2Footer?.parentElement?.classList.contains('ordax-first-run-card')===true
  && at2Footer?.previousElementSibling?.classList.contains('ordax-first-run-body')===true
  && at2Footer?.parentElement?.lastElementChild===at2Footer;
 at2Wizard.destroy();
 const receiptIdentity=await fixture({identity:true});
 mountFirstRunExperience(root,receiptIdentity.ports);
 await reachAccount();
 await click('account-identity');
 await click('next');await click('next');await click('next');
 if(document.querySelector('.ordax-first-run')?.dataset.firstRunStep!=='ready')throw Error('Missing ready step');
 checks.receiptShowsIdentityAccount=receiptValue('Conta')==='Proof User';
 await click('finish');
 // The overlay is a modal dialog: role dialog, aria-modal true,
 // labelled by the step title, and programmatically focusable (tabIndex
 // -1) so the mount can move focus into it. Only the role was ever
 // proved, and only in pending patches (lane2-81 terms section, lane3-135
 // desktop) — never aria-modal, aria-labelledby or tabIndex in native mode.
 const overlayDialogSemantics=await fixture();
 const overlayDialogSemanticsWizard=mountFirstRunExperience(root,overlayDialogSemantics.ports);
 await delay();
 const overlayDialogNode=document.querySelector('.ordax-first-run');
 checks.nativeOverlayDialogSemantics=overlayDialogNode?.getAttribute('role')==='dialog'
  && overlayDialogNode?.getAttribute('aria-modal')==='true'
  && overlayDialogNode?.getAttribute('aria-labelledby')==='ordax-first-run-title'
  && document.querySelector('#ordax-first-run-title')!==null;
 checks.nativeOverlayTabIndexMinusOne=overlayDialogNode?.tabIndex===-1
  && document.querySelector('#ordax-first-run-title')?.tabIndex===-1;
 overlayDialogSemanticsWizard.destroy();
 const receiptDesktop=await fixture();
 mountFirstRunExperience(root,{...receiptDesktop.ports,productMode:'desktop'});
 await click('next');
 await click('account-local');
 await click('next');await click('next');await click('next');
 if(document.querySelector('.ordax-first-run')?.dataset.firstRunStep!=='ready')throw Error('Missing ready step');
 checks.receiptShowsDesktopExecution=receiptValue('Execução')==='OrdaX Desktop';
 await click('finish');

 // The third product mode is never mounted: native-disk keeps the full
 // 7-step journey (unlike Desktop, which skips network) and its receipt
 // reads "OrdaX instalado".
 const nativeDisk=await fixture();
 mountFirstRunExperience(root,{...nativeDisk.ports,productMode:'native-disk'});
 await click('next');
 if(document.querySelector('.ordax-first-run')?.dataset.firstRunStep!=='network')throw Error('Native-disk must keep the network step');
 await click('next');
 if(document.querySelector('.ordax-first-run')?.dataset.firstRunStep!=='account')throw Error('Missing native-disk account step');
 await click('account-local');
 if(document.querySelector('.ordax-first-run')?.dataset.firstRunStep!=='security')throw Error('Missing native-disk security step');
 checks.nativeDiskSecurityHasNoDesktopCopy=!document.querySelector('.ordax-first-run-body')?.textContent.includes('OrdaX Desktop');
 checks.nativeDiskHasFullJourney=document.querySelectorAll('.ordax-first-run-steps li').length===7;
 await click('next');await click('next');await click('next');
 if(document.querySelector('.ordax-first-run')?.dataset.firstRunStep!=='ready')throw Error('Native-disk must lead to final review');
 checks.nativeDiskReceiptShowsInstalled=receiptValue('Execução')==='OrdaX instalado';
 await click('finish');
 checks.nativeDiskCompletes=nativeDisk.state.completed && nativeDisk.writes.length===1;

 // With an active session the Desktop footer must read its two exact
 // labels: "Sair e continuar sem conta" for the local action and
 // "Continuar com esta conta" for the identity primary. Their presence
 // was proved (3-44, lane4-14); the exact texts were not — only a
 // comment in the 3-44 patch. The native primary label has its own
 // proof (lane2-9, accountPrimaryReadsContinueWithAccount).
 const desktopActiveSession=await fixture({identity:true});
 const desktopActiveSessionWizard=mountFirstRunExperience(root,{...desktopActiveSession.ports,productMode:'desktop'});
 await click('next');
 if(document.querySelector('.ordax-first-run')?.dataset.firstRunStep!=='account')throw Error('Missing account step');
 checks.desktopActiveSessionLocalReadsSignOutAndContinue=get('account-local')?.textContent.trim()==='Sair e continuar sem conta';
 checks.desktopActiveSessionPrimaryReadsContinueWithAccount=get('account-identity')?.textContent.trim()==='Continuar com esta conta';
 desktopActiveSessionWizard.destroy();

 // The connected-account copy was only proven in the native mode
 // (lane2-59, V1): the help paragraph and the email line are static
 // copy no Desktop block reads. Same mounts as the native proof, with
 // productMode 'desktop' — one click from welcome lands on account
 // (network is filtered out of the Desktop journey), and the email is
 // injected via fixture.session() before the mount.
 const desktopConnectedEmail=await fixture({identity:true});
 desktopConnectedEmail.session({state:'signed-in',subjectId:'owner-A',displayName:'Proof User',email:'prova@ordax.com.br'});
 const desktopConnectedEmailWizard=mountFirstRunExperience(root,{...desktopConnectedEmail.ports,productMode:'desktop'});
 await click('next');
 if(document.querySelector('.ordax-first-run')?.dataset.firstRunStep!=='account')throw Error('Missing account step');
 checks.desktopConnectedAccountHelpReadsIdentified=
  document.querySelector('.ordax-first-run-account-help')?.textContent
  ==='Sua conta está identificada. Agora você pode configurar a proteção local e revisar suas escolhas.';
 checks.desktopConnectedAccountShowsEmailLine=
  document.querySelector('.ordax-first-run-account-identity p')?.textContent==='prova@ordax.com.br';
 desktopConnectedEmailWizard.destroy();

 const desktopConnectedNoEmail=await fixture({identity:true});
 const desktopConnectedNoEmailWizard=mountFirstRunExperience(root,{...desktopConnectedNoEmail.ports,productMode:'desktop'});
 await click('next');
 if(document.querySelector('.ordax-first-run')?.dataset.firstRunStep!=='account')throw Error('Missing account step');
 checks.desktopConnectedAccountWithoutEmailHidesEmailLine=
  document.querySelector('.ordax-first-run-account-identity p')===null;
 desktopConnectedNoEmailWizard.destroy();

 // F24-1: the ready <dl> renders its rows in a fixed order in the native
 // mount too (Idioma, Fuso, Bloqueio, Conta, Espaços, Aura, Execução —
 // first-run.mjs:1054-1068). Values were proved one by one, but no check
 // ever asserted the order of the <dt> elements in native; the Desktop
 // order is proved by lane3-156 (pending). The exact 7-element join also
 // proves the receipt never carries a Dispositivo row: the "name" step is
 // not in FIRST_RUN_JOURNEY, so STEPS.includes("name") is always false.
 const t1ReceiptFixture=await fixture();
 mountFirstRunExperience(root,t1ReceiptFixture.ports);
 await reachAccount();
 await click('account-local');
 await click('next');await click('next');await click('next');
 if(document.querySelector('.ordax-first-run')?.dataset.firstRunStep!=='ready')throw Error('Native receipt order must be read on ready');
 checks.nativeReceiptRowOrder=document.querySelector('.ordax-first-run')?.dataset.firstRunStep==='ready'
  && [...document.querySelectorAll('.ordax-first-run-summary dt')].map((term)=>term.textContent.trim()).join(',')==='Idioma,Fuso,Bloqueio,Conta,Espaços,Aura,Execução';
 await click('finish');
 checks.nativeReceiptRowOrderFlowCompletes=t1ReceiptFixture.state.completed && t1ReceiptFixture.writes.length===1;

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
 // The switch also mirrors its state in data-enabled, the attribute
 // the visual styling reads — but only aria-checked was ever asserted.
 checks.auraDataEnabledStartsWithDefaults=auraSwitch('processOnDevice')?.dataset.enabled==='true'
  && auraSwitch('readOpenedFiles')?.dataset.enabled==='true'
  && auraSwitch('summarizeNotifications')?.dataset.enabled==='true'
  && auraSwitch('useInternet')?.dataset.enabled==='false';
 // Only useInternet was ever flipped. The other three switches must flip
 // too, and flipping them back restores the defaults for the rest of the flow.
 const otherAuraIds=['processOnDevice','readOpenedFiles','summarizeNotifications'];
 for(const auraId of otherAuraIds)auraSwitch(auraId).click();
 checks.auraOtherTogglesFlipState=otherAuraIds.every((auraId)=>auraSwitch(auraId)?.getAttribute('aria-checked')==='false');
 for(const auraId of otherAuraIds)auraSwitch(auraId).click();
 checks.auraOtherTogglesRestoreState=otherAuraIds.every((auraId)=>auraSwitch(auraId)?.getAttribute('aria-checked')==='true');

 // H3: each Aura row carries its own icon (first-run.mjs:1011-1013), and
 // the hero emblem is an svg (first-run.mjs:988). Row titles/details are
 // proved elsewhere; the row icons never were: 0 occurrences of
 // aura-row-icon in the smoke or patches. The emblem's aria-hidden is
 // proved by lane2-86 (pending); only its svg content is pinned here.
 // icon() falls back to `central` for unknown names, so the row icons
 // must also be pairwise distinct.
 const auraRowIcons=[...document.querySelectorAll('.ordax-first-run-aura-row-icon')];
 checks.auraRowIconsRenderSvg=auraRowIcons.length===6
  && auraRowIcons.every((iconEl)=>iconEl.innerHTML.includes('<svg'));
 checks.auraRowIconsAreDistinct=new Set(auraRowIcons.map((iconEl)=>iconEl.innerHTML)).size===6;
 checks.auraEmblemRendersSvg=document.querySelector('.ordax-first-run-aura-emblem')?.innerHTML.includes('<svg');
 auraSwitch('useInternet').click();
 checks.auraToggleFlipsState=auraSwitch('useInternet')?.getAttribute('aria-checked')==='true';
 checks.auraDataEnabledFlipsWithToggle=auraSwitch('useInternet')?.dataset.enabled==='true'
  && auraSwitch('useInternet')?.getAttribute('aria-checked')==='true';
 // data-enabled must mirror the flip for the other three switches too —
 // lane2-92 only ever flipped useInternet, and useInternet was never
 // flipped back off. Restore useInternet at the end so the rest of the
 // flow (receipt preview, finish with 1 write) is unchanged.
 const am1AuraIds=['processOnDevice','readOpenedFiles','summarizeNotifications'];
 for(const am1AuraId of am1AuraIds)auraSwitch(am1AuraId).click();
 checks.auraOtherTogglesFlipDataEnabled=am1AuraIds.every((am1AuraId)=>auraSwitch(am1AuraId)?.dataset.enabled==='false' && auraSwitch(am1AuraId)?.getAttribute('aria-checked')==='false')
  && auraSwitch('useInternet')?.dataset.enabled==='true' && auraSwitch('useInternet')?.getAttribute('aria-checked')==='true';
 for(const am1AuraId of am1AuraIds)auraSwitch(am1AuraId).click();
 auraSwitch('useInternet').click();
 checks.auraOtherTogglesRestoreDataEnabled=am1AuraIds.every((am1AuraId)=>auraSwitch(am1AuraId)?.dataset.enabled==='true' && auraSwitch(am1AuraId)?.getAttribute('aria-checked')==='true')
  && auraSwitch('useInternet')?.dataset.enabled==='false' && auraSwitch('useInternet')?.getAttribute('aria-checked')==='false';
 auraSwitch('useInternet').click();
 checks.auraSwitchLabelsMatchTitles=auraSwitch('processOnDevice')?.getAttribute('aria-label')==='Processar neste dispositivo'
  && auraSwitch('readOpenedFiles')?.getAttribute('aria-label')==='Ler arquivos que você abrir'
  && auraSwitch('summarizeNotifications')?.getAttribute('aria-label')==='Resumir notificações'
  && auraSwitch('useInternet')?.getAttribute('aria-label')==='Usar a internet para responder';
 await click('next');
 if(document.querySelector('.ordax-first-run')?.dataset.firstRunStep!=='ready')throw Error('Missing ready step');
 checks.auraToggleKeepsReceiptPreview=receiptValue('Aura')==='Prévia de preferências; permissões inalteradas';
 await click('finish');
 checks.auraDraftNeverPersists=auraFixture.state.completed && auraFixture.writes.length===1
  && !['processOnDevice','readOpenedFiles','summarizeNotifications','useInternet'].some((key)=>Object.prototype.hasOwnProperty.call(auraFixture.state,key));

 // The Aura toggles are a preview only, but they are wizard state: flipping
 // a switch, going forward to the final review and coming back must keep the
 // toggles as the user left them. Nothing in go() clears the Aura draft.
 const ah3AuraFixture=await fixture();
 mountFirstRunExperience(root,ah3AuraFixture.ports);
 await reachAccount();
 await click('account-local');
 await click('next');await click('next');
 if(document.querySelector('.ordax-first-run')?.dataset.firstRunStep!=='aura')throw Error('Missing aura step');
 const ah3AuraSwitch=(id)=>document.querySelector(`[data-aura-setting="${id}"]`);
 ah3AuraSwitch('useInternet').click();
 await click('next');
 if(document.querySelector('.ordax-first-run')?.dataset.firstRunStep!=='ready')throw Error('Missing ready step');
 await click('back');
 if(document.querySelector('.ordax-first-run')?.dataset.firstRunStep!=='aura')throw Error('Missing aura step after back');
 checks.auraTogglesSurviveReadyRoundTrip=ah3AuraSwitch('processOnDevice')?.getAttribute('aria-checked')==='true'
  && ah3AuraSwitch('readOpenedFiles')?.getAttribute('aria-checked')==='true'
  && ah3AuraSwitch('summarizeNotifications')?.getAttribute('aria-checked')==='true'
  && ah3AuraSwitch('useInternet')?.getAttribute('aria-checked')==='true';
 await click('next');
 if(document.querySelector('.ordax-first-run')?.dataset.firstRunStep!=='ready')throw Error('Missing ready step after return');
 await click('finish');
 checks.auraTogglesRoundTripCompletes=ah3AuraFixture.state.completed && ah3AuraFixture.writes.length===1;

 // The smoke proves aura→spaces and ready→aura separately, but nothing
 // crosses ready→aura→spaces with the selection: deselecting a space,
 // going to the ready step and coming back twice must keep the count
 // and the deselected card, and going forward again must still complete
 // with a single durable write.
 yield {...checks};
 const roundTripFixture=await fixture();
 mountFirstRunExperience(root,roundTripFixture.ports);
 await reachAccount();
 await click('account-local');
 await click('next');
 if(document.querySelector('.ordax-first-run')?.dataset.firstRunStep!=='spaces')throw Error('Missing spaces step');
 const roundTripCount=()=>document.querySelector('.ordax-first-run-spaces-count')?.textContent.trim()??'';
 const roundTripCard=(id)=>document.querySelector('[data-space-id="'+id+'"]');
 if(!roundTripCard('work'))throw Error('Missing work space card');
 roundTripCard('work').click();await delay();
 if(roundTripCount()!=='2 escolhidos')throw Error('Deselect must read 2 escolhidos');
 await click('next');await click('next');
 if(document.querySelector('.ordax-first-run')?.dataset.firstRunStep!=='ready')throw Error('Spaces must lead to final review through aura');
 await click('back');
 if(document.querySelector('.ordax-first-run')?.dataset.firstRunStep!=='aura')throw Error('Missing aura step');
 await click('back');
 checks.spacesSelectionSurvivesReadyRoundTrip=document.querySelector('.ordax-first-run')?.dataset.firstRunStep==='spaces'
  && roundTripCount()==='2 escolhidos'
  && roundTripCard('work')?.getAttribute('aria-pressed')==='false';
 await click('next');await click('next');
 if(document.querySelector('.ordax-first-run')?.dataset.firstRunStep!=='ready')throw Error('Spaces must lead to final review through aura');
 await click('finish');
 checks.spacesSelectionRoundTripCompletes=roundTripFixture.state.completed && roundTripFixture.writes.length===1;

 // The static-copy audit (R33) found strings the smoke never read: the
 // welcome meta and settings label, all five time-zone options, the
 // keyboard "detected" suffix, the phone method label, the space card
 // descriptions, the Aura row details and switch roles, the account
 // hero per session state, and the USB ready hero. One block reads them
 // all from the real renderers; nothing here changes a flow.
 const staticWelcome=await fixture();
 const staticWelcomeWizard=mountFirstRunExperience(root,staticWelcome.ports);
 checks.staticCopyWelcomeMetaAndSettings=document.querySelector('.ordax-first-run-welcome-meta')?.textContent.includes('Acessibilidade')
  && document.querySelector('.ordax-first-run-welcome-meta')?.textContent.includes('Wi-Fi')
  && document.querySelector('.ordax-first-run-welcome-settings')?.getAttribute('aria-label')==='Idioma e região';
 const staticZoneLabel=(value,region)=>{
  const part=new Intl.DateTimeFormat('en',{timeZone:value,timeZoneName:'shortOffset'}).formatToParts(new Date()).find((item)=>item.type==='timeZoneName')?.value??'';
  const offset=part.replace(/^GMT$/,'UTC').replace(/^GMT([+-])/,'UTC$1').replace('-','−');
  return `${region}${offset?` · ${offset}`:''}`;
 };
 checks.staticCopyTimeZoneOptions=(()=>{const options=[...document.querySelectorAll('[data-first-run-time-zone] option')];const values=options.map((item)=>item.value);return values.slice(0,6).join(',')==='America/Bahia,America/Sao_Paulo,America/Manaus,America/Rio_Branco,America/Noronha,UTC'
  && values.includes('America/New_York') && values.includes('Europe/London')
  && new Set(values).size===values.length && values.length>300
  && options.slice(0,5).map((item)=>item.textContent.trim()).join('|')===[
   staticZoneLabel('America/Bahia','Salvador, Bahia'),
   staticZoneLabel('America/Sao_Paulo','Brasília / São Paulo'),
   staticZoneLabel('America/Manaus','Manaus'),
   staticZoneLabel('America/Rio_Branco','Rio Branco'),
   staticZoneLabel('America/Noronha','Fernando de Noronha'),
  ].join('|');})();
 staticWelcomeWizard.destroy();

 const staticKeyboard=await fixture();
 let staticKeyboardState={configuredLayoutId:'br-abnt2',appliedLayoutId:'br-abnt2',supportedLayoutIds:['br-abnt2','us'],restartRequired:false};
 staticKeyboard.ports.keyboardLayout={schema:'ordax.keyboard-layout/1',async read(){return {...staticKeyboardState};},async configure(){throw Error('OOBE must stay read-only');}};
 const staticKeyboardWizard=mountFirstRunExperience(root,staticKeyboard.ports);
 await delay();
 checks.staticCopyKeyboardDetectedSuffix=document.querySelector('.ordax-first-run-keyboard-value')?.textContent.trim()==='Português (Brasil) · ABNT2 · em uso nesta sessão';
 staticKeyboardWizard.destroy();

 const staticSecurity=await fixture({localSession:true});
 const staticSecurityWizard=mountFirstRunExperience(root,staticSecurity.ports);
 await reachAccount();
 await click('account-local');
 if(document.querySelector('.ordax-first-run')?.dataset.firstRunStep!=='security')throw Error('Missing security step');
 checks.staticCopyPhoneMethodLabel=document.querySelector('[data-security-method="phone"]')?.getAttribute('aria-label')==='Celular, indisponível nesta versão'
  && document.querySelector('[data-security-method="phone"]')?.disabled===true;
 staticSecurityWizard.destroy();

 const staticSpaces=await fixture();
 const staticSpacesWizard=mountFirstRunExperience(root,staticSpaces.ports);
 await reachAccount();
 await click('account-local');
 await click('next');
 if(document.querySelector('.ordax-first-run')?.dataset.firstRunStep!=='spaces')throw Error('Missing spaces step');
 checks.staticCopySpaceDescriptions=[...document.querySelectorAll('.ordax-first-run-space-card span:not(.ordax-first-run-space-marker)')].map((item)=>item.textContent.trim()).join('|')==='Clientes, projetos e o Forge.|Fotos, música e a casa.|Design, fotografia e som.|Cursos, leituras e anotações.|Compartilhado com quem você convidar.';
 await click('next');
 if(document.querySelector('.ordax-first-run')?.dataset.firstRunStep!=='aura')throw Error('Missing aura step');
 checks.staticCopyAuraDetailsAndSwitchRoles=[...document.querySelectorAll('.ordax-first-run-aura-row-copy p')].map((item)=>item.textContent.trim()).join('|')==='Quando possível, nada sai da sua máquina.|O que ela aprende no Trabalho não aparece no Pessoal.|Outros arquivos sempre pedem permissão.|Agrupa o que pode esperar.|Mostra as fontes de cada resposta.|Mensagens, compras e envios sempre pedem você.'
  && [...document.querySelectorAll('[data-aura-setting]')].length===4
  && [...document.querySelectorAll('[data-aura-setting]')].every((item)=>item.getAttribute('role')==='switch');
 staticSpacesWizard.destroy();

 const staticAccount=await fixture({identity:true});
 const staticAccountWizard=mountFirstRunExperience(root,staticAccount.ports);
 await reachAccount();
 checks.staticCopyAccountHeroSignedIn=document.querySelector('.ordax-first-run-panel-title')?.textContent.trim()==='Conta conectada'
  && document.querySelector('.ordax-first-run-header p')?.textContent.trim()==='Confira a conta que será usada neste OrdaX e continue a configuração.';
 staticAccountWizard.destroy();
 const staticAccountOut=await fixture({signedOut:true});
 const staticAccountOutWizard=mountFirstRunExperience(root,staticAccountOut.ports);
 await reachAccount();
 checks.staticCopyAccountHeroSignedOut=document.querySelector('.ordax-first-run-header p')?.textContent.trim()==='Entre com a mesma conta que você usa na Web. Se preferir, configure agora e entre depois.';
 staticAccountOutWizard.destroy();

 const staticReady=await fixture();
 const staticReadyWizard=mountFirstRunExperience(root,staticReady.ports);
 await reachAccount();
 await click('account-local');
 await click('next');await click('next');await click('next');
 if(document.querySelector('.ordax-first-run')?.dataset.firstRunStep!=='ready')throw Error('Missing ready step');
 checks.staticCopyReadyUsbHeroAndNoDeviceName=document.querySelector('.ordax-first-run-header p')?.textContent.trim()==='Confira suas escolhas. Ao concluir, o OrdaX registra a configuração neste pendrive.'
  && document.querySelector('[data-first-run-device-name]')===null;
 staticReadyWizard.destroy();

 // The static-copy sweep (lane2-30) never read the remaining panel
 // titles: security, the spaces gallery label, aura and the ready panel.
 // One walk reads all five in place, since each render replaces the last.
 const panelTitlesFixture=await fixture();
 mountFirstRunExperience(root,panelTitlesFixture.ports);
 await reachAccount();
 await click('account-local');
 if(document.querySelector('.ordax-first-run')?.dataset.firstRunStep!=='security')throw Error('Missing security step');
 const securityPanelTitle=document.querySelector('.ordax-first-run-panel-title')?.textContent.trim();
 await click('next');
 if(document.querySelector('.ordax-first-run')?.dataset.firstRunStep!=='spaces')throw Error('Missing spaces step');
 const spacesGalleryLabel=document.querySelector('.ordax-first-run-spaces')?.getAttribute('aria-label');
 await click('next');
 if(document.querySelector('.ordax-first-run')?.dataset.firstRunStep!=='aura')throw Error('Missing aura step');
 const auraPanelTitle=document.querySelector('.ordax-first-run-aura-panel h2')?.textContent.trim();
 await click('next');
 if(document.querySelector('.ordax-first-run')?.dataset.firstRunStep!=='ready')throw Error('Missing ready step');
 const readyPanelTitle=document.querySelector('.ordax-first-run-panel-title')?.textContent.trim();
 const readySpacesTitle=document.querySelector('.ordax-first-run-ready-spaces-title')?.textContent.trim();
 checks.panelTitlesBeforeReady=securityPanelTitle==='Como desbloquear'
  && spacesGalleryLabel==='Escolha seus Espaços'
  && auraPanelTitle==='O que a Aura pode fazer';
 checks.panelTitlesOnReady=readyPanelTitle==='Seu OrdaX' && readySpacesTitle==='Seus Espaços';
 await click('finish');
 checks.panelTitlesFlowCompletes=panelTitlesFixture.state.completed && panelTitlesFixture.writes.length===1;

 // The hero audit (U1) found the step headers the smoke never read: the
 // eyebrow, title and detail of every step. The account and ready details
 // are already proved (lane2-30); this block reads the remaining heroes
 // from one offline wizard walking the whole journey.
 const heroWizard=await fixture();
 const heroMount=mountFirstRunExperience(root,heroWizard.ports);
 const heroCopy=()=>[
  document.querySelector('.ordax-first-run-eyebrow')?.textContent.trim(),
  document.querySelector('#ordax-first-run-title')?.textContent.trim(),
  document.querySelector('.ordax-first-run-header p')?.textContent.trim(),
 ].join('|');
 checks.staticCopyHeroWelcome=heroCopy()==='Boas-vindas|Olá.|Este é o seu OrdaX. Em alguns minutos ele fica com a sua cara, o seu idioma e os seus mundos.';
 await click('next');
 if(document.querySelector('.ordax-first-run')?.dataset.firstRunStep!=='network')throw Error('Missing network step');
 checks.staticCopyHeroNetwork=heroCopy()==='Etapa 2 · Rede|Conecte seu OrdaX.|Com internet, o sistema confere atualizações e você pode entrar na sua conta. Sem rede também funciona: dá para conectar depois.';
 await click('next');
 if(document.querySelector('.ordax-first-run')?.dataset.firstRunStep!=='account')throw Error('Missing account step');
 checks.staticCopyHeroAccount=heroCopy()==='Etapa 3 · Conta|Seu OrdaX, em todo lugar.|Entre com a mesma conta que você usa na Web. Se preferir, configure agora e entre depois.';
 await click('account-local');
 if(document.querySelector('.ordax-first-run')?.dataset.firstRunStep!=='security')throw Error('Missing security step');
 checks.staticCopyHeroSecurityUsb=heroCopy()==='Etapa 4 · Proteção|Só você entra aqui.|Use um PIN ou senha local para proteger a sessão do OrdaX. A credencial fica neste dispositivo e não criptografa os arquivos do pendrive.';
 await click('next');
 if(document.querySelector('.ordax-first-run')?.dataset.firstRunStep!=='spaces')throw Error('Missing spaces step');
 checks.staticCopyHeroSpaces=heroCopy()==='Etapa 5 · Espaços|Como você vai usar o OrdaX?|Cada escolha vira um Espaço, com seus apps, arquivos e memória da Aura separados.';
 await click('next');
 if(document.querySelector('.ordax-first-run')?.dataset.firstRunStep!=='aura')throw Error('Missing aura step');
 checks.staticCopyHeroAura=heroCopy()==='Etapa 6 · Aura e privacidade|Esta é a Aura.|Ela resume, procura, organiza e faz por você dentro do OrdaX. Você decide até onde ela vai.';
 await click('next');
 if(document.querySelector('.ordax-first-run')?.dataset.firstRunStep!=='ready')throw Error('Missing ready step');
 checks.staticCopyHeroReadyUsb=heroCopy().startsWith('Tudo pronto|Tudo pronto.');
 heroMount.destroy();

 // The Aura details and switch roles are proved (lane2-30), but the six
 // row titles were never read: they are the labels the user actually
 // scans before flipping a switch.
 const auraTitlesFixture=await fixture();
 const auraTitlesWizard=mountFirstRunExperience(root,auraTitlesFixture.ports);
 await reachAccount();
 await click('account-local');
 await click('next');await click('next');
 if(document.querySelector('.ordax-first-run')?.dataset.firstRunStep!=='aura')throw Error('Missing aura step');
 checks.auraRowTitles=[...document.querySelectorAll('.ordax-first-run-aura-row-copy strong')].map((item)=>item.textContent.trim()).join('|')==='Processar neste dispositivo|Memória separada por Espaço|Ler arquivos que você abrir|Resumir notificações|Usar a internet para responder|Enviar algo para fora';
 auraTitlesWizard.destroy();

 // O2: the native panel-titles walk (lane2-42) never read the three titles
 // on Desktop. Same walk, Desktop mount: security -> spaces -> aura, each
 // title read in the step where it renders, since each render replaces the
 // last. No mode branch on any of the three literals.
 const desktopPanelTitles=await fixture();
 mountFirstRunExperience(root,{...desktopPanelTitles.ports,productMode:'desktop'});
 await click('next');
 if(document.querySelector('.ordax-first-run')?.dataset.firstRunStep!=='account')throw Error('Missing desktop account step');
 await click('account-local');
 if(document.querySelector('.ordax-first-run')?.dataset.firstRunStep!=='security')throw Error('Missing desktop security step');
 const desktopSecurityPanelTitle=document.querySelector('.ordax-first-run-panel-title')?.textContent.trim();
 await click('next');
 if(document.querySelector('.ordax-first-run')?.dataset.firstRunStep!=='spaces')throw Error('Missing desktop spaces step');
 const desktopSpacesGalleryLabel=document.querySelector('.ordax-first-run-spaces')?.getAttribute('aria-label');
 await click('next');
 if(document.querySelector('.ordax-first-run')?.dataset.firstRunStep!=='aura')throw Error('Missing desktop aura step');
 const desktopAuraPanelTitle=document.querySelector('.ordax-first-run-aura-panel h2')?.textContent.trim();
 checks.desktopPanelTitlesBeforeReady=desktopSecurityPanelTitle==='Como desbloquear'
  && desktopSpacesGalleryLabel==='Escolha seus Espaços'
  && desktopAuraPanelTitle==='O que a Aura pode fazer';
 await click('next');
 if(document.querySelector('.ordax-first-run')?.dataset.firstRunStep!=='ready')throw Error('Missing desktop ready step');
 await click('finish');
 checks.desktopPanelTitlesFlowCompletes=desktopPanelTitles.state.completed && desktopPanelTitles.writes.length===1;

 // O8: the native terms-section proof (lane2-81) never read the section
 // title and its aria-labelledby wiring on Desktop. Same mount, Desktop
 // mode: account-local, then security -> spaces -> aura -> ready. No mode
 // branch on any of the three literals.
 const desktopTerms=await fixture();
 yield {...checks};
 const desktopTermsWizard=mountFirstRunExperience(root,{...desktopTerms.ports,productMode:'desktop'});
 await click('next');
 if(document.querySelector('.ordax-first-run')?.dataset.firstRunStep!=='account')throw Error('Missing desktop account step');
 await click('account-local');
 if(document.querySelector('.ordax-first-run')?.dataset.firstRunStep!=='security')throw Error('Missing desktop security step');
 await click('next');await click('next');await click('next');
 if(document.querySelector('.ordax-first-run')?.dataset.firstRunStep!=='ready')throw Error('Missing desktop ready step');
 const desktopTermsSection=document.querySelector('.ordax-first-run-system-terms');
 checks.desktopTermsSectionLabelledBy=
   document.querySelector('.ordax-first-run')?.getAttribute('aria-labelledby')==='ordax-first-run-title'
   && desktopTermsSection?.getAttribute('aria-labelledby')==='ordax-system-terms-title'
   && document.querySelector('#ordax-system-terms-title')?.textContent==='Termos de Uso do OrdaX OS';
 desktopTermsWizard.destroy();

 // O9: the "Dispositivo" receipt row only exists when the journey has the
 // "name" step, which Desktop filters out (first-run.mjs:125, :1064). The
 // 6-item rail already proves the filter in main; this proves it in the
 // receipt itself: no "Dispositivo" row on Desktop. receiptValue returns ''
 // for a missing term, so the absence reads as an empty string.
 const desktopNoDeviceRow=await fixture();
 const desktopNoDeviceRowWizard=mountFirstRunExperience(root,{...desktopNoDeviceRow.ports,productMode:'desktop'});
 await click('next');
 if(document.querySelector('.ordax-first-run')?.dataset.firstRunStep!=='account')throw Error('Missing desktop account step');
 await click('account-local');
 await click('next');await click('next');await click('next');
 if(document.querySelector('.ordax-first-run')?.dataset.firstRunStep!=='ready')throw Error('Missing desktop ready step');
 checks.desktopReceiptHasNoDeviceRow=receiptValue('Dispositivo')==='';
 desktopNoDeviceRowWizard.destroy();

 // R1: the native Aura data-enabled check (lane2-92, AD3) never read the
 // attribute on Desktop. Same walk as lane3-107 (O5), Desktop mount to
 // aura: data-enabled is what the visual styling reads
 // (first-run.mjs:1027), while only aria-checked (main) and aria-label
 // (O5) were proved on Desktop. No mode branch.
 const desktopAuraDataEnabled=await fixture();
 const desktopAuraDataEnabledWizard=mountFirstRunExperience(root,{...desktopAuraDataEnabled.ports,productMode:'desktop'});
 await click('next');
 if(document.querySelector('.ordax-first-run')?.dataset.firstRunStep!=='account')throw Error('Missing desktop account step');
 await click('account-local');
 await click('next');await click('next');
 if(document.querySelector('.ordax-first-run')?.dataset.firstRunStep!=='aura')throw Error('Missing desktop aura step');
 const desktopAuraDataSwitch=(id)=>document.querySelector(`[data-aura-setting="${id}"]`);
 checks.desktopAuraDataEnabledStartsWithDefaults=desktopAuraDataSwitch('processOnDevice')?.dataset.enabled==='true'
  && desktopAuraDataSwitch('readOpenedFiles')?.dataset.enabled==='true'
  && desktopAuraDataSwitch('summarizeNotifications')?.dataset.enabled==='true'
  && desktopAuraDataSwitch('useInternet')?.dataset.enabled==='false';
 desktopAuraDataSwitch('useInternet').click();
 checks.desktopAuraDataEnabledFlipsWithToggle=desktopAuraDataSwitch('useInternet')?.dataset.enabled==='true'
  && desktopAuraDataSwitch('useInternet')?.getAttribute('aria-checked')==='true';
 await click('next');
 if(document.querySelector('.ordax-first-run')?.dataset.firstRunStep!=='ready')throw Error('Missing desktop ready step');
 await click('finish');
 checks.desktopAuraDataEnabledFlowCompletes=desktopAuraDataEnabled.state.completed && desktopAuraDataEnabled.writes.length===1;
 desktopAuraDataEnabledWizard.destroy();

 // T5: the native static-copy block (lane2-30) reads role="switch" on the
 // Aura toggles only on the native mount. On Desktop aria-checked (lane3-16),
 // aria-label (lane3-107) and data-enabled (lane3-124) are proved, but role
 // was never read there. Same walk as lane3-107 (O5), fresh mount.
 const desktopAuraSwitchRole=await fixture();
 mountFirstRunExperience(root,{...desktopAuraSwitchRole.ports,productMode:'desktop'});
 await click('next');
 if(document.querySelector('.ordax-first-run')?.dataset.firstRunStep!=='account')throw Error('Missing desktop account step');
 await click('account-local');
 await click('next');await click('next');
 if(document.querySelector('.ordax-first-run')?.dataset.firstRunStep!=='aura')throw Error('Missing desktop aura step');
 checks.desktopAuraSwitchRolesAreSwitch=[...document.querySelectorAll('[data-aura-setting]')].length===4
  && [...document.querySelectorAll('[data-aura-setting]')].every((item)=>item.getAttribute('role')==='switch');
 await click('next');
 if(document.querySelector('.ordax-first-run')?.dataset.firstRunStep!=='ready')throw Error('Missing desktop ready step');
 await click('finish');
 checks.desktopAuraSwitchRolesFlowCompletes=desktopAuraSwitchRole.state.completed && desktopAuraSwitchRole.writes.length===1;

 // U3: auraDraft is module state, never cleared by go() — but no check ever
 // walked aura -> ready -> aura re-reading a toggle. Desktop mount, flip
 // useInternet, go to ready, come back: the toggle must still be on.
 const desktopAuraRoundTrip=await fixture();
 mountFirstRunExperience(root,{...desktopAuraRoundTrip.ports,productMode:'desktop'});
 await click('next');
 if(document.querySelector('.ordax-first-run')?.dataset.firstRunStep!=='account')throw Error('Missing desktop account step');
 await click('account-local');
 await click('next');await click('next');
 if(document.querySelector('.ordax-first-run')?.dataset.firstRunStep!=='aura')throw Error('Missing desktop aura step');
 const desktopAuraRoundTripSwitch=()=>document.querySelector('[data-aura-setting="useInternet"]');
 desktopAuraRoundTripSwitch().click();await delay();
 const desktopAuraRoundTripOnBefore=desktopAuraRoundTripSwitch()?.getAttribute('aria-checked')==='true'
  && desktopAuraRoundTripSwitch()?.getAttribute('data-enabled')==='true';
 await click('next');
 if(document.querySelector('.ordax-first-run')?.dataset.firstRunStep!=='ready')throw Error('Missing desktop ready step');
 await click('back');
 if(document.querySelector('.ordax-first-run')?.dataset.firstRunStep!=='aura')throw Error('Back from ready must return to aura');
 checks.desktopAuraTogglesSurviveBackFromReady=desktopAuraRoundTripOnBefore
  && desktopAuraRoundTripSwitch()?.getAttribute('aria-checked')==='true'
  && desktopAuraRoundTripSwitch()?.getAttribute('data-enabled')==='true';
 await click('next');
 if(document.querySelector('.ordax-first-run')?.dataset.firstRunStep!=='ready')throw Error('Back then forward must return to final review');
 await click('finish');
 checks.desktopAuraRoundTripCompletes=desktopAuraRoundTrip.state.completed && desktopAuraRoundTrip.writes.length===1;

 // The Aura details and switch roles are proved (lane2-30), but the six
 // row titles were never read on Desktop either: they are the labels the
 // user actually scans before flipping a switch. One next from welcome
 // reaches account on Desktop (no network step), so reachAccount() is
 // not used here.
 const desktopAuraTitlesFixture=await fixture();
 const desktopAuraTitlesWizard=mountFirstRunExperience(root,{...desktopAuraTitlesFixture.ports,productMode:'desktop'});
 await click('next');
 if(document.querySelector('.ordax-first-run')?.dataset.firstRunStep!=='account')throw Error('Missing desktop account step');
 await click('account-local');
 await click('next');await click('next');
 if(document.querySelector('.ordax-first-run')?.dataset.firstRunStep!=='aura')throw Error('Missing desktop aura step');
 checks.desktopAuraRowTitles=[...document.querySelectorAll('.ordax-first-run-aura-row-copy strong')].map((item)=>item.textContent.trim()).join('|')==='Processar neste dispositivo|Memória separada por Espaço|Ler arquivos que você abrir|Resumir notificações|Usar a internet para responder|Enviar algo para fora';
 desktopAuraTitlesWizard.destroy();

 // Enter in the device-name field does nothing: shouldSubmitTextInputOnEnter
 // accepts the Enter, but no onKeyDown branch matches the field
 // (first-run.mjs:1851-1869 — only wifi, identity and local-secret submit).
 // No preventDefault, no click, no navigation, no rename attempt.
 // (J5 of lane4-175-reaudit.)
 const enterDeviceNameFixture=await fixture();
 let enterDeviceNameCurrent='OrdaX', enterDeviceNameCalls=0;
 const enterDeviceNameProfile={
   schema:'ordax.device-profile-port/1',
   getSnapshot(){return {schema:'ordax.device-profile/1',devicePublicId:'ordax-12345678',displayName:enterDeviceNameCurrent};},
   async rename(name){
     enterDeviceNameCalls++;
     enterDeviceNameCurrent=name;return this.getSnapshot();
   }};
 mountFirstRunExperience(root,{...enterDeviceNameFixture.ports,deviceProfile:enterDeviceNameProfile});
 await reachAccount();
 await click('account-local');
 await click('next');await click('next');await click('next');
 if(document.querySelector('.ordax-first-run')?.dataset.firstRunStep!=='ready')throw Error('Missing ready step');
 const enterDeviceNameField=document.querySelector('[data-first-run-device-name]');
 enterDeviceNameField.value='Meu   OrdaX';
 enterDeviceNameField.dispatchEvent(new Event('input',{bubbles:true}));
 enterDeviceNameField.dispatchEvent(new KeyboardEvent('keydown',{key:'Enter',bubbles:true,cancelable:true}));
 await delay();
 checks.enterOnDeviceNameDoesNothing=document.querySelector('.ordax-first-run')?.dataset.firstRunStep==='ready'
  && enterDeviceNameFixture.writes.length===0 && enterDeviceNameCalls===0;
 await click('finish');
 checks.finishAfterEnterOnDeviceNameWorks=enterDeviceNameFixture.state.completed===true
  && enterDeviceNameCalls===1 && enterDeviceNameCurrent==='Meu OrdaX';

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

 // W1 (Fase 19): the English flow only proved the body contains 'Hello.'
 // (main :555). The welcome copy that el() translates on the locale
 // switch was never read live in en-US: the voice hint, the settings
 // title, the settings aria-label and the hero detail. Values below are
 // the LIVE ones (probe-lane4-124.mjs): the en-US table has 63 duplicate
 // keys, 25 with differing values — the later occurrence wins, so the
 // voice hint is '...set it up by voice: say “Aura, start”.'
 // (not '...set things up by voice: say “Aura, get started.”')
 // and the hero detail is '...it will have your look, your language and
 // your worlds.' (not '...it will speak your language and feel like
 // your own.'). Reuses the already-mounted English wizard (still on
 // welcome); no new mount.
 // The guidance is deliberately NOT asserted here: renderProgress appends
 // a fresh guidance/meta to the shell on every render without clearing
 // the previous ones (PF1, first-run.mjs:360), so querySelector still
 // returns the stale pt-BR node after the switch.
 checks.englishWelcomeVoiceHintAbsent=document.querySelector('.ordax-first-run-voice-hint')===null
  && document.querySelector('.ordax-first-run')?.dataset.firstRunStep==='welcome';
 checks.englishWelcomeSettingsTranslate=document.querySelector('.ordax-first-run-settings-title')?.textContent.trim()==='Language and region'
  && document.querySelector('.ordax-first-run-welcome-settings')?.getAttribute('aria-label')==='Language and region';
 checks.englishWelcomeHeroDetailTranslates=document.querySelector('.ordax-first-run-header p')?.textContent.trim()==='This is your OrdaX. In a few minutes it will have your look, your language and your worlds.';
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
 checks.networkUnavailablePanelReadsFirstSentence=document.querySelector('.ordax-first-run-network-unavailable')?.textContent.includes('Não é possível configurar o Wi-Fi nesta sessão.');
 checks.networkPanelTitleReadsWifi=document.querySelector('.ordax-first-run-network-panel .ordax-first-run-panel-title')?.textContent.trim()==='Redes Wi-Fi';
 await click('next');
 checks.networkUnavailableContinuesOffline=document.querySelector('.ordax-first-run')?.dataset.firstRunStep==='account';
 networkUnavailableFirst.destroy();

 // The network step was only ever read in Portuguese: the hero, the
 // unavailable panel and the primary in English were never read. The
 // unavailable panel needs no network port, so this block proves the
 // English copy of the step on the main-only fixture.
 const englishNetwork=await fixture();
 const englishNetworkWizard=mountFirstRunExperience(root,englishNetwork.ports);
 const englishNetworkLocale=document.querySelector('[data-first-run-locale]');
 if(!englishNetworkLocale)throw Error('Missing welcome language selector');
 englishNetworkLocale.value='en-US';
 englishNetworkLocale.dispatchEvent(new Event('change',{bubbles:true}));
 await delay();
 await click('next');
 if(document.querySelector('.ordax-first-run')?.dataset.firstRunStep!=='network')throw Error('Missing network step');
 const englishNetworkHero=()=>[
  document.querySelector('.ordax-first-run-eyebrow')?.textContent.trim(),
  document.querySelector('#ordax-first-run-title')?.textContent.trim(),
  document.querySelector('.ordax-first-run-header p')?.textContent.trim(),
 ].join('|');
 checks.englishNetworkHeroReadsEnglish=englishNetworkHero()==='Step 2 · Network|Connect your OrdaX.|With internet, the system checks for updates and you can sign in to your account. It also works without a network: you can connect later.'
  && document.documentElement.lang==='en-US';
 checks.englishNetworkUnavailablePanelReadsEnglish=document.querySelector('.ordax-first-run-network-unavailable')?.textContent.includes('Wi-Fi unavailable')
  && document.querySelector('.ordax-first-run-network-unavailable')?.textContent.includes('You can continue; no connection will be changed.')
  && document.querySelector('.ordax-first-run-panel-title')?.textContent.trim()==='Wi-Fi networks'
  && !document.querySelector('[data-first-run-action="network-scan"]');
 checks.englishNetworkPrimaryReadsEnglish=get('next')?.textContent.trim()==='Continue offline';
 await click('next');
 checks.englishNetworkContinuesOfflineInEnglish=document.querySelector('.ordax-first-run')?.dataset.firstRunStep==='account';
 englishNetworkWizard.destroy();

 // The rail and the footer were only walked, never read: the rail brand
 // ("OrdaX" + "Primeiro uso"), the back button label, and the focus the
 // mount itself gives the wizard (the locale select on welcome).
 const shellFixture=await fixture();
 const shellWizard=mountFirstRunExperience(root,shellFixture.ports);
 await delay();
 const shellBrand=document.querySelector('.ordax-first-run-brand');
 checks.shellBrandShowsFirstUse=shellBrand?.querySelector('strong')?.textContent==='OrdaX'
  && shellBrand?.textContent.includes('Primeiro uso');
 checks.shellInitialFocusIsLocale=document.activeElement===document.querySelector('[data-first-run-locale]');
 await click('next');
 if(document.querySelector('.ordax-first-run')?.dataset.firstRunStep!=='network')throw Error('Missing network step');
 checks.shellBackReadsVoltar=get('back')?.textContent.trim()==='Voltar';
 shellWizard.destroy();

 // A session that turns signed-in DURING finish() must not silently
 // become an identity setup — native mirror of lane3-52 (Desktop). The
 // subscribe handler only revokes the local-only choice while !finishing,
 // so the re-check inside finish() — after the awaited rename,
 // immediately before the receipt — is the guard. Without an await
 // between the start of finish and the re-check the window only exists
 // with a held rename.
 const raceNativeFinish=await fixture();
 let raceNativeRenameCurrentName='OrdaX inicial', raceNativeRenameCalls=0;
 let raceNativeRenameHeld=true, releaseRaceNativeRename=null;
 const raceNativeRenameProfile={
  schema:'ordax.device-profile-port/1',
  getSnapshot(){return {schema:'ordax.device-profile/1',devicePublicId:'ordax-12345678',displayName:raceNativeRenameCurrentName};},
  async rename(name){
   raceNativeRenameCalls++;
   if(raceNativeRenameHeld)await new Promise(resolve=>{releaseRaceNativeRename=resolve;});
   raceNativeRenameCurrentName=name;return this.getSnapshot();
  },
 };
 mountFirstRunExperience(root,{...raceNativeFinish.ports,deviceProfile:raceNativeRenameProfile});
 await reachAccount();
 await click('account-local');
 await click('next');await click('next');await click('next');
 if(document.querySelector('.ordax-first-run')?.dataset.firstRunStep!=='ready')throw Error('Missing ready step');
 const raceNativeNameField=document.querySelector('[data-first-run-device-name]');
 if(!raceNativeNameField)throw Error('Missing native device name field');
 raceNativeNameField.value='Meu   OrdaX';
 raceNativeNameField.dispatchEvent(new Event('input',{bubbles:true}));
 await click('finish');
 // finish() is suspended inside the held rename; flip the session now.
 // The subscribe handler must NOT revoke while finishing, so the wizard
 // is still on ready and nothing is written yet.
 raceNativeFinish.session({state:'signed-in',subjectId:'owner-A',displayName:'Proof User'});
 await delay();
 checks.nativeFinishRaceSessionFlipDoesNotRevokeWhileFinishing=
  document.querySelector('.ordax-first-run')?.dataset.firstRunStep==='ready'
  && raceNativeFinish.writes.length===0 && !raceNativeFinish.state.completed;
 releaseRaceNativeRename?.();releaseRaceNativeRename=null;
 for(let raceNativeWait=0;raceNativeWait<5 && document.querySelector('.ordax-first-run')?.dataset.firstRunStep!=='account';raceNativeWait++)await delay();
 checks.nativeFinishRaceReturnsToAccountAfterRelease=
  document.querySelector('.ordax-first-run')?.dataset.firstRunStep==='account'
  && document.querySelector('#ordax-first-run-identity-feedback')?.textContent.trim()==='A sessão da Conta OrdaX mudou. Entre novamente ou continue sem conta.'
  && !!get('account-local')
  && raceNativeFinish.writes.length===0 && !raceNativeFinish.state.completed
  && raceNativeRenameCalls===1 && raceNativeRenameCurrentName==='Meu OrdaX';
 // Once the session signs out again, the same wizard still completes
 // local-only with a single write — the revoked choice is not sticky.
 raceNativeFinish.session({state:'signed-out'});
 await delay();
 await finishLocal();
 checks.nativeFinishRaceRecoversToLocalOnly=raceNativeFinish.state.completed && raceNativeFinish.state.accountMode==='local-only' && raceNativeFinish.writes.length===1;

 // A session that turns signed-in DURING finish() must not silently
 // become an identity setup. The subscribe handler only revokes the
 // local-only choice while !finishing, so the re-check inside finish()
 // — after the awaited rename, immediately before the receipt — is the
 // guard. Without an await between the start of finish and the re-check
 // the window only exists with a held rename.
 yield {...checks};
 const raceFinish=await fixture();
 let raceRenameCurrentName='OrdaX inicial', raceRenameCalls=0;
 let raceRenameHeld=true, releaseRaceRename=null;
 const raceRenameProfile={
   schema:'ordax.device-profile-port/1',
   getSnapshot(){return {schema:'ordax.device-profile/1',devicePublicId:'ordax-12345678',displayName:raceRenameCurrentName};},
   async rename(name){
     raceRenameCalls++;
     if(raceRenameHeld)await new Promise(resolve=>{releaseRaceRename=resolve;});
     raceRenameCurrentName=name;return this.getSnapshot();
   },
 };
 mountFirstRunExperience(root,{...raceFinish.ports,deviceProfile:raceRenameProfile,productMode:'desktop'});
 await click('next');
 await click('account-local');
 await click('next');await click('next');await click('next');
 if(document.querySelector('.ordax-first-run')?.dataset.firstRunStep!=='ready')throw Error('Missing ready step');
 const raceNameField=document.querySelector('[data-first-run-device-name]');
 if(!raceNameField)throw Error('Missing desktop device name field');
 raceNameField.value='Meu   OrdaX';
 raceNameField.dispatchEvent(new Event('input',{bubbles:true}));
 await click('finish');
 // finish() is suspended inside the held rename; flip the session now.
 // The subscribe handler must NOT revoke while finishing, so the wizard
 // is still on ready and nothing is written yet.
 raceFinish.session({state:'signed-in',subjectId:'owner-A',displayName:'Proof User'});
 await delay();
 checks.finishRaceSessionFlipDoesNotRevokeWhileFinishing=
   document.querySelector('.ordax-first-run')?.dataset.firstRunStep==='ready'
   && raceFinish.writes.length===0 && !raceFinish.state.completed;
 releaseRaceRename?.();releaseRaceRename=null;
 for(let raceWait=0;raceWait<5 && document.querySelector('.ordax-first-run')?.dataset.firstRunStep!=='account';raceWait++)await delay();
 checks.finishRaceReturnsToAccountAfterRelease=
   document.querySelector('.ordax-first-run')?.dataset.firstRunStep==='account'
   && document.querySelector('#ordax-first-run-identity-feedback')?.textContent.trim()==='A sessão da Conta OrdaX mudou. Entre novamente ou continue sem conta.'
   && !!get('account-local')
   && raceFinish.writes.length===0 && !raceFinish.state.completed
   && raceRenameCalls===1 && raceRenameCurrentName==='Meu OrdaX';
 // Once the session signs out again, the same wizard still completes
 // local-only with a single write — the revoked choice is not sticky.
 raceFinish.session({state:'signed-out'});
 await delay();
 await finishLocal();
 checks.finishRaceRecoversToLocalOnly=raceFinish.state.completed && raceFinish.state.accountMode==='local-only' && raceFinish.writes.length===1;

 // U1: the session-unavailable failure message is exact (management-runtime.mjs:101).
 // Only the WPA authentication message (lane4-2/41, lane2-47, lane4-84
 // exact), the DHCP message (lane4-85 exact), the supplicant message
 // (lane4-94 exact), the owner-unavailable message (lane4-95 exact), the
 // connect-failure message (lane4-96 exact), the connect-conflict message
 // (lane4-97 exact), the DHCP-runtime message (lane4-98 exact), the
 // scan-failure message (lane4-8/40/54) and the generic message (lane2-32
 // exact) were proved with exact text; no patch contains the
 // session-unavailable message. The port override throws network-session-unavailable on connect
 // (a nativeFailureKinds reason, so
 // no status is needed), so this block needs no stack.
 const u1sessionNetworkEntries=[
  {ssid:"Casa-5G",signalDbm:-42,security:"wpa-psk",connected:false,saved:true},
  {ssid:"Vizinho-2G",signalDbm:-71,security:"wpa-psk",connected:false,saved:false},
 ];
 const u1sessionNetworkSnapshot=()=>({wifiInterface:"wlan0",currentSsid:null,savedSsid:"Casa-5G",
  networks:u1sessionNetworkEntries.map((entry)=>({...entry}))});
 const u1sessionNetworkPort={
  schema:"ordax.network-management/1",
  async status(){return u1sessionNetworkSnapshot();},
  async scan(){return u1sessionNetworkSnapshot();},
  async connect(){
   const error=new Error("Native Wi-Fi session unavailable");
   error.networkReason="network-session-unavailable";
   throw error;
  },
  async disconnect(){return u1sessionNetworkSnapshot();},
  async forget(){return u1sessionNetworkSnapshot();},
  async reconnect(){return u1sessionNetworkSnapshot();},
 };
 const u1sessionFixture=await fixture();
 const u1sessionWizard=mountFirstRunExperience(root,{...u1sessionFixture.ports,networkManagement:u1sessionNetworkPort});
 await click('next');
 if(document.querySelector('.ordax-first-run')?.dataset.firstRunStep!=='network')throw Error('Missing network step');
 await delay();
 document.querySelector('[data-first-run-ssid="Casa-5G"]').click();await delay();
 const u1sessionWifiPasswordField=()=>document.querySelector('[data-first-run-wifi-password]');
 if(!u1sessionWifiPasswordField())throw Error('Missing Wi-Fi password field');
 u1sessionWifiPasswordField().value='senha-correta-8';u1sessionWifiPasswordField().dispatchEvent(new Event('input',{bubbles:true}));
 await click('network-connect');await delay();
 checks.networkConnectSessionUnavailableFailureReadsExactMessage=document.querySelector('#ordax-first-run-network-feedback')?.textContent==='A sessão nativa de Wi-Fi não está disponível. A solicitação não foi confirmada; tente novamente após reiniciar a etapa de Rede.'
  && document.querySelector('#ordax-first-run-network-feedback')?.dataset.surfaceFeedbackTone==='attention'
  && document.querySelector('.ordax-first-run')?.dataset.firstRunStep==='network';
 u1sessionWizard.destroy();

 // U1: the host-unreachable failure message is exact (management-runtime.mjs:102).
 // Only the WPA authentication message (lane4-2/41, lane2-47, lane4-84
 // exact), the DHCP message (lane4-85 exact), the supplicant message
 // (lane4-94 exact), the owner-unavailable message (lane4-95 exact), the
 // connect-failure message (lane4-96 exact), the connect-conflict message
 // (lane4-97 exact), the DHCP-runtime message (lane4-98 exact), the
 // session-unavailable message (lane4-100 exact), the
 // scan-failure message (lane4-8/40/54) and the generic message (lane2-32
 // exact) were proved with exact text; no patch contains the
 // host-unreachable message. The port override throws network-host-unreachable on connect
 // (a nativeFailureKinds reason, so
 // no status is needed), so this block needs no stack.
 const u1hostNetworkEntries=[
  {ssid:"Casa-5G",signalDbm:-42,security:"wpa-psk",connected:false,saved:true},
  {ssid:"Vizinho-2G",signalDbm:-71,security:"wpa-psk",connected:false,saved:false},
 ];
 const u1hostNetworkSnapshot=()=>({wifiInterface:"wlan0",currentSsid:null,savedSsid:"Casa-5G",
  networks:u1hostNetworkEntries.map((entry)=>({...entry}))});
 const u1hostNetworkPort={
  schema:"ordax.network-management/1",
  async status(){return u1hostNetworkSnapshot();},
  async scan(){return u1hostNetworkSnapshot();},
  async connect(){
   const error=new Error("Native Wi-Fi host unreachable");
   error.networkReason="network-host-unreachable";
   throw error;
  },
  async disconnect(){return u1hostNetworkSnapshot();},
  async forget(){return u1hostNetworkSnapshot();},
  async reconnect(){return u1hostNetworkSnapshot();},
 };
 const u1hostFixture=await fixture();
 const u1hostWizard=mountFirstRunExperience(root,{...u1hostFixture.ports,networkManagement:u1hostNetworkPort});
 await click('next');
 if(document.querySelector('.ordax-first-run')?.dataset.firstRunStep!=='network')throw Error('Missing network step');
 await delay();
 document.querySelector('[data-first-run-ssid="Casa-5G"]').click();await delay();
 const u1hostWifiPasswordField=()=>document.querySelector('[data-first-run-wifi-password]');
 if(!u1hostWifiPasswordField())throw Error('Missing Wi-Fi password field');
 u1hostWifiPasswordField().value='senha-correta-8';u1hostWifiPasswordField().dispatchEvent(new Event('input',{bubbles:true}));
 await click('network-connect');await delay();
 checks.networkConnectHostUnreachableFailureReadsExactMessage=document.querySelector('#ordax-first-run-network-feedback')?.textContent==='O Wi-Fi não respondeu. Aguarde um momento e tente novamente.'
  && document.querySelector('#ordax-first-run-network-feedback')?.dataset.surfaceFeedbackTone==='attention'
  && document.querySelector('.ordax-first-run')?.dataset.firstRunStep==='network';
 u1hostWizard.destroy();

 // U1: the endpoint-unavailable failure message is exact (management-runtime.mjs:103).
 // Only the WPA authentication message (lane4-2/41, lane2-47, lane4-84
 // exact), the DHCP message (lane4-85 exact), the supplicant message
 // (lane4-94 exact), the owner-unavailable message (lane4-95 exact), the
 // connect-failure message (lane4-96 exact), the connect-conflict message
 // (lane4-97 exact), the DHCP-runtime message (lane4-98 exact), the
 // session-unavailable message (lane4-100 exact), the host-unreachable
 // message (lane4-101 exact), the
 // scan-failure message (lane4-8/40/54) and the generic message (lane2-32
 // exact) were proved with exact text; no patch contains the
 // endpoint-unavailable message. The port override throws network-endpoint-unavailable on connect
 // (a nativeFailureKinds reason, so
 // no status is needed), so this block needs no stack.
 const u1endpointNetworkEntries=[
  {ssid:"Casa-5G",signalDbm:-42,security:"wpa-psk",connected:false,saved:true},
  {ssid:"Vizinho-2G",signalDbm:-71,security:"wpa-psk",connected:false,saved:false},
 ];
 const u1endpointNetworkSnapshot=()=>({wifiInterface:"wlan0",currentSsid:null,savedSsid:"Casa-5G",
  networks:u1endpointNetworkEntries.map((entry)=>({...entry}))});
 const u1endpointNetworkPort={
  schema:"ordax.network-management/1",
  async status(){return u1endpointNetworkSnapshot();},
  async scan(){return u1endpointNetworkSnapshot();},
  async connect(){
   const error=new Error("Native Wi-Fi endpoint unavailable");
   error.networkReason="network-endpoint-unavailable";
   throw error;
  },
  async disconnect(){return u1endpointNetworkSnapshot();},
  async forget(){return u1endpointNetworkSnapshot();},
  async reconnect(){return u1endpointNetworkSnapshot();},
 };
 const u1endpointFixture=await fixture();
 const u1endpointWizard=mountFirstRunExperience(root,{...u1endpointFixture.ports,networkManagement:u1endpointNetworkPort});
 await click('next');
 if(document.querySelector('.ordax-first-run')?.dataset.firstRunStep!=='network')throw Error('Missing network step');
 await delay();
 document.querySelector('[data-first-run-ssid="Casa-5G"]').click();await delay();
 const u1endpointWifiPasswordField=()=>document.querySelector('[data-first-run-wifi-password]');
 if(!u1endpointWifiPasswordField())throw Error('Missing Wi-Fi password field');
 u1endpointWifiPasswordField().value='senha-correta-8';u1endpointWifiPasswordField().dispatchEvent(new Event('input',{bubbles:true}));
 await click('network-connect');await delay();
 checks.networkConnectEndpointUnavailableFailureReadsExactMessage=document.querySelector('#ordax-first-run-network-feedback')?.textContent==='O serviço nativo de gerenciamento Wi-Fi não oferece esta operação. A conexão não foi confirmada.'
  && document.querySelector('#ordax-first-run-network-feedback')?.dataset.surfaceFeedbackTone==='attention'
  && document.querySelector('.ordax-first-run')?.dataset.firstRunStep==='network';
 u1endpointWizard.destroy();

 // U1: the native-failure failure message is exact (management-runtime.mjs:104).
 // Only the WPA authentication message (lane4-2/41, lane2-47, lane4-84
 // exact), the DHCP message (lane4-85 exact), the supplicant message
 // (lane4-94 exact), the owner-unavailable message (lane4-95 exact), the
 // connect-failure message (lane4-96 exact), the connect-conflict message
 // (lane4-97 exact), the DHCP-runtime message (lane4-98 exact), the
 // session-unavailable message (lane4-100 exact), the host-unreachable
 // message (lane4-101 exact), the endpoint-unavailable message
 // (lane4-102 exact), the
 // scan-failure message (lane4-8/40/54) and the generic message (lane2-32
 // exact) were proved with exact text; no patch contains the
 // native-failure message. The port override throws network-native-failure on connect
 // (a nativeFailureKinds reason, so
 // no status is needed), so this block needs no stack.
 const u1nativeNetworkEntries=[
  {ssid:"Casa-5G",signalDbm:-42,security:"wpa-psk",connected:false,saved:true},
  {ssid:"Vizinho-2G",signalDbm:-71,security:"wpa-psk",connected:false,saved:false},
 ];
 const u1nativeNetworkSnapshot=()=>({wifiInterface:"wlan0",currentSsid:null,savedSsid:"Casa-5G",
  networks:u1nativeNetworkEntries.map((entry)=>({...entry}))});
 const u1nativeNetworkPort={
  schema:"ordax.network-management/1",
  async status(){return u1nativeNetworkSnapshot();},
  async scan(){return u1nativeNetworkSnapshot();},
  async connect(){
   const error=new Error("Native Wi-Fi failure");
   error.networkReason="network-native-failure";
   throw error;
  },
  async disconnect(){return u1nativeNetworkSnapshot();},
  async forget(){return u1nativeNetworkSnapshot();},
  async reconnect(){return u1nativeNetworkSnapshot();},
 };
 const u1nativeFixture=await fixture();
 const u1nativeWizard=mountFirstRunExperience(root,{...u1nativeFixture.ports,networkManagement:u1nativeNetworkPort});
 await click('next');
 if(document.querySelector('.ordax-first-run')?.dataset.firstRunStep!=='network')throw Error('Missing network step');
 await delay();
 document.querySelector('[data-first-run-ssid="Casa-5G"]').click();await delay();
 const u1nativeWifiPasswordField=()=>document.querySelector('[data-first-run-wifi-password]');
 if(!u1nativeWifiPasswordField())throw Error('Missing Wi-Fi password field');
 u1nativeWifiPasswordField().value='senha-correta-8';u1nativeWifiPasswordField().dispatchEvent(new Event('input',{bubbles:true}));
 await click('network-connect');await delay();
 checks.networkConnectNativeFailureReadsExactMessage=document.querySelector('#ordax-first-run-network-feedback')?.textContent==='O serviço nativo de Wi-Fi falhou sem informar a etapa. Não é possível afirmar que a senha esteja incorreta.'
  && document.querySelector('#ordax-first-run-network-feedback')?.dataset.surfaceFeedbackTone==='attention'
  && document.querySelector('.ordax-first-run')?.dataset.firstRunStep==='network';
 u1nativeWizard.destroy();

 // U1: the snapshot-invalid failure message is exact (management-runtime.mjs:105).
 // Only the WPA authentication message (lane4-2/41, lane2-47, lane4-84
 // exact), the DHCP message (lane4-85 exact), the supplicant message
 // (lane4-94 exact), the owner-unavailable message (lane4-95 exact), the
 // connect-failure message (lane4-96 exact), the connect-conflict message
 // (lane4-97 exact), the DHCP-runtime message (lane4-98 exact), the
 // session-unavailable message (lane4-100 exact), the host-unreachable
 // message (lane4-101 exact), the endpoint-unavailable message
 // (lane4-102 exact), the native-failure message (lane4-103 exact), the
 // scan-failure message (lane4-8/40/54) and the generic message (lane2-32
 // exact) were proved with exact text; no patch contains the
 // snapshot-invalid message. The port override throws network-snapshot-invalid on connect
 // (a nativeFailureKinds reason, so
 // no status is needed), so this block needs no stack.
 const u1snapshotNetworkEntries=[
  {ssid:"Casa-5G",signalDbm:-42,security:"wpa-psk",connected:false,saved:true},
  {ssid:"Vizinho-2G",signalDbm:-71,security:"wpa-psk",connected:false,saved:false},
 ];
 const u1snapshotNetworkSnapshot=()=>({wifiInterface:"wlan0",currentSsid:null,savedSsid:"Casa-5G",
  networks:u1snapshotNetworkEntries.map((entry)=>({...entry}))});
 const u1snapshotNetworkPort={
  schema:"ordax.network-management/1",
  async status(){return u1snapshotNetworkSnapshot();},
  async scan(){return u1snapshotNetworkSnapshot();},
  async connect(){
   const error=new Error("Native Wi-Fi snapshot invalid");
   error.networkReason="network-snapshot-invalid";
   throw error;
  },
  async disconnect(){return u1snapshotNetworkSnapshot();},
  async forget(){return u1snapshotNetworkSnapshot();},
  async reconnect(){return u1snapshotNetworkSnapshot();},
 };
 const u1snapshotFixture=await fixture();
 const u1snapshotWizard=mountFirstRunExperience(root,{...u1snapshotFixture.ports,networkManagement:u1snapshotNetworkPort});
 await click('next');
 if(document.querySelector('.ordax-first-run')?.dataset.firstRunStep!=='network')throw Error('Missing network step');
 await delay();
 document.querySelector('[data-first-run-ssid="Casa-5G"]').click();await delay();
 const u1snapshotWifiPasswordField=()=>document.querySelector('[data-first-run-wifi-password]');
 if(!u1snapshotWifiPasswordField())throw Error('Missing Wi-Fi password field');
 u1snapshotWifiPasswordField().value='senha-correta-8';u1snapshotWifiPasswordField().dispatchEvent(new Event('input',{bubbles:true}));
 await click('network-connect');await delay();
 checks.networkConnectSnapshotInvalidFailureReadsExactMessage=document.querySelector('#ordax-first-run-network-feedback')?.textContent==='O serviço nativo retornou um estado Wi-Fi inválido. A conexão pode ter ocorrido, mas não pôde ser confirmada.'
  && document.querySelector('#ordax-first-run-network-feedback')?.dataset.surfaceFeedbackTone==='attention'
  && document.querySelector('.ordax-first-run')?.dataset.firstRunStep==='network';
 u1snapshotWizard.destroy();

 // U1: the broker-unavailable failure message is exact (management-runtime.mjs:106).
 // Only the WPA authentication message (lane4-2/41, lane2-47, lane4-84
 // exact), the DHCP message (lane4-85 exact), the supplicant message
 // (lane4-94 exact), the owner-unavailable message (lane4-95 exact), the
 // connect-failure message (lane4-96 exact), the connect-conflict message
 // (lane4-97 exact), the DHCP-runtime message (lane4-98 exact), the
 // session-unavailable message (lane4-100 exact), the host-unreachable
 // message (lane4-101 exact), the endpoint-unavailable message
 // (lane4-102 exact), the native-failure message (lane4-103 exact), the
 // snapshot-invalid message (lane4-104 exact), the
 // scan-failure message (lane4-8/40/54) and the generic message (lane2-32
 // exact) were proved with exact text; no patch contains the
 // broker-unavailable message. The port override throws 503 + network-broker-unavailable on connect
 // (a 409/503-gated reason, so
 // status 503 is required), so this block needs no stack.
 const u1brokerNetworkEntries=[
  {ssid:"Casa-5G",signalDbm:-42,security:"wpa-psk",connected:false,saved:true},
  {ssid:"Vizinho-2G",signalDbm:-71,security:"wpa-psk",connected:false,saved:false},
 ];
 const u1brokerNetworkSnapshot=()=>({wifiInterface:"wlan0",currentSsid:null,savedSsid:"Casa-5G",
  networks:u1brokerNetworkEntries.map((entry)=>({...entry}))});
 const u1brokerNetworkPort={
  schema:"ordax.network-management/1",
  async status(){return u1brokerNetworkSnapshot();},
  async scan(){return u1brokerNetworkSnapshot();},
  async connect(){
   const error=new Error("Native Wi-Fi broker unavailable");
   error.status=503;
   error.networkReason="network-broker-unavailable";
   throw error;
  },
  async disconnect(){return u1brokerNetworkSnapshot();},
  async forget(){return u1brokerNetworkSnapshot();},
  async reconnect(){return u1brokerNetworkSnapshot();},
 };
 const u1brokerFixture=await fixture();
 const u1brokerWizard=mountFirstRunExperience(root,{...u1brokerFixture.ports,networkManagement:u1brokerNetworkPort});
 await click('next');
 if(document.querySelector('.ordax-first-run')?.dataset.firstRunStep!=='network')throw Error('Missing network step');
 await delay();
 document.querySelector('[data-first-run-ssid="Casa-5G"]').click();await delay();
 const u1brokerWifiPasswordField=()=>document.querySelector('[data-first-run-wifi-password]');
 if(!u1brokerWifiPasswordField())throw Error('Missing Wi-Fi password field');
 u1brokerWifiPasswordField().value='senha-correta-8';u1brokerWifiPasswordField().dispatchEvent(new Event('input',{bubbles:true}));
 await click('network-connect');await delay();
 checks.networkConnectBrokerUnavailableFailureReadsExactMessage=document.querySelector('#ordax-first-run-network-feedback')?.textContent==='O Wi-Fi está indisponível no momento. Aguarde um momento e tente novamente.'
  && document.querySelector('#ordax-first-run-network-feedback')?.dataset.surfaceFeedbackTone==='attention'
  && document.querySelector('.ordax-first-run')?.dataset.firstRunStep==='network';
 u1brokerWizard.destroy();

 // U1: the broker-timeout failure message is exact (management-runtime.mjs:107).
 // Only the WPA authentication message (lane4-2/41, lane2-47, lane4-84
 // exact), the DHCP message (lane4-85 exact), the supplicant message
 // (lane4-94 exact), the owner-unavailable message (lane4-95 exact), the
 // connect-failure message (lane4-96 exact), the connect-conflict message
 // (lane4-97 exact), the DHCP-runtime message (lane4-98 exact), the
 // session-unavailable message (lane4-100 exact), the host-unreachable
 // message (lane4-101 exact), the endpoint-unavailable message
 // (lane4-102 exact), the native-failure message (lane4-103 exact), the
 // snapshot-invalid message (lane4-104 exact), the broker-unavailable
 // message (lane4-105 exact), the
 // scan-failure message (lane4-8/40/54) and the generic message (lane2-32
 // exact) were proved with exact text; no patch contains the
 // broker-timeout message. The port override throws 503 + network-broker-timeout on connect
 // (a 409/503-gated reason, so
 // status 503 is required), so this block needs no stack.
 const u1btimeoutNetworkEntries=[
  {ssid:"Casa-5G",signalDbm:-42,security:"wpa-psk",connected:false,saved:true},
  {ssid:"Vizinho-2G",signalDbm:-71,security:"wpa-psk",connected:false,saved:false},
 ];
 const u1btimeoutNetworkSnapshot=()=>({wifiInterface:"wlan0",currentSsid:null,savedSsid:"Casa-5G",
  networks:u1btimeoutNetworkEntries.map((entry)=>({...entry}))});
 const u1btimeoutNetworkPort={
  schema:"ordax.network-management/1",
  async status(){return u1btimeoutNetworkSnapshot();},
  async scan(){return u1btimeoutNetworkSnapshot();},
  async connect(){
   const error=new Error("Native Wi-Fi broker timeout");
   error.status=503;
   error.networkReason="network-broker-timeout";
   throw error;
  },
  async disconnect(){return u1btimeoutNetworkSnapshot();},
  async forget(){return u1btimeoutNetworkSnapshot();},
  async reconnect(){return u1btimeoutNetworkSnapshot();},
 };
 const u1btimeoutFixture=await fixture();
 const u1btimeoutWizard=mountFirstRunExperience(root,{...u1btimeoutFixture.ports,networkManagement:u1btimeoutNetworkPort});
 await click('next');
 if(document.querySelector('.ordax-first-run')?.dataset.firstRunStep!=='network')throw Error('Missing network step');
 await delay();
 document.querySelector('[data-first-run-ssid="Casa-5G"]').click();await delay();
 const u1btimeoutWifiPasswordField=()=>document.querySelector('[data-first-run-wifi-password]');
 if(!u1btimeoutWifiPasswordField())throw Error('Missing Wi-Fi password field');
 u1btimeoutWifiPasswordField().value='senha-correta-8';u1btimeoutWifiPasswordField().dispatchEvent(new Event('input',{bubbles:true}));
 await click('network-connect');await delay();
 checks.networkConnectBrokerTimeoutFailureReadsExactMessage=document.querySelector('#ordax-first-run-network-feedback')?.textContent==='O serviço nativo de Wi-Fi demorou demais para responder. A conexão não foi confirmada.'
  && document.querySelector('#ordax-first-run-network-feedback')?.dataset.surfaceFeedbackTone==='attention'
  && document.querySelector('.ordax-first-run')?.dataset.firstRunStep==='network';
 u1btimeoutWizard.destroy();

 // U1: the broker-io failure message is exact (management-runtime.mjs:108).
 // Only the WPA authentication message (lane4-2/41, lane2-47, lane4-84
 // exact), the DHCP message (lane4-85 exact), the supplicant message
 // (lane4-94 exact), the owner-unavailable message (lane4-95 exact), the
 // connect-failure message (lane4-96 exact), the connect-conflict message
 // (lane4-97 exact), the DHCP-runtime message (lane4-98 exact), the
 // session-unavailable message (lane4-100 exact), the host-unreachable
 // message (lane4-101 exact), the endpoint-unavailable message
 // (lane4-102 exact), the native-failure message (lane4-103 exact), the
 // snapshot-invalid message (lane4-104 exact), the broker-unavailable
 // message (lane4-105 exact), the broker-timeout message (lane4-106
 // exact), the
 // scan-failure message (lane4-8/40/54) and the generic message (lane2-32
 // exact) were proved with exact text; no patch contains the
 // broker-io message. The port override throws 503 + network-broker-io-failed on connect
 // (a 409/503-gated reason, so
 // status 503 is required), so this block needs no stack.
 const u1bioNetworkEntries=[
  {ssid:"Casa-5G",signalDbm:-42,security:"wpa-psk",connected:false,saved:true},
  {ssid:"Vizinho-2G",signalDbm:-71,security:"wpa-psk",connected:false,saved:false},
 ];
 const u1bioNetworkSnapshot=()=>({wifiInterface:"wlan0",currentSsid:null,savedSsid:"Casa-5G",
  networks:u1bioNetworkEntries.map((entry)=>({...entry}))});
 const u1bioNetworkPort={
  schema:"ordax.network-management/1",
  async status(){return u1bioNetworkSnapshot();},
  async scan(){return u1bioNetworkSnapshot();},
  async connect(){
   const error=new Error("Native Wi-Fi broker I/O failed");
   error.status=503;
   error.networkReason="network-broker-io-failed";
   throw error;
  },
  async disconnect(){return u1bioNetworkSnapshot();},
  async forget(){return u1bioNetworkSnapshot();},
  async reconnect(){return u1bioNetworkSnapshot();},
 };
 const u1bioFixture=await fixture();
 const u1bioWizard=mountFirstRunExperience(root,{...u1bioFixture.ports,networkManagement:u1bioNetworkPort});
 await click('next');
 if(document.querySelector('.ordax-first-run')?.dataset.firstRunStep!=='network')throw Error('Missing network step');
 await delay();
 document.querySelector('[data-first-run-ssid="Casa-5G"]').click();await delay();
 const u1bioWifiPasswordField=()=>document.querySelector('[data-first-run-wifi-password]');
 if(!u1bioWifiPasswordField())throw Error('Missing Wi-Fi password field');
 u1bioWifiPasswordField().value='senha-correta-8';u1bioWifiPasswordField().dispatchEvent(new Event('input',{bubbles:true}));
 await click('network-connect');await delay();
 checks.networkConnectBrokerIoFailureReadsExactMessage=document.querySelector('#ordax-first-run-network-feedback')?.textContent==='O serviço nativo de Wi-Fi falhou ao acessar o controlador. Nenhuma conexão foi confirmada.'
  && document.querySelector('#ordax-first-run-network-feedback')?.dataset.surfaceFeedbackTone==='attention'
  && document.querySelector('.ordax-first-run')?.dataset.firstRunStep==='network';
 u1bioWizard.destroy();

 // U1: the key-derivation-unavailable failure message is exact (management-runtime.mjs:109).
 // Only the WPA authentication message (lane4-2/41, lane2-47, lane4-84
 // exact), the DHCP message (lane4-85 exact), the supplicant message
 // (lane4-94 exact), the owner-unavailable message (lane4-95 exact), the
 // connect-failure message (lane4-96 exact), the connect-conflict message
 // (lane4-97 exact), the DHCP-runtime message (lane4-98 exact), the
 // session-unavailable message (lane4-100 exact), the host-unreachable
 // message (lane4-101 exact), the endpoint-unavailable message
 // (lane4-102 exact), the native-failure message (lane4-103 exact), the
 // snapshot-invalid message (lane4-104 exact), the broker-unavailable
 // message (lane4-105 exact), the broker-timeout message (lane4-106
 // exact), the broker-io message (lane4-107 exact), the
 // scan-failure message (lane4-8/40/54) and the generic message (lane2-32
 // exact) were proved with exact text; no patch contains the
 // key-derivation-unavailable message. The port override throws 503 + wifi-key-derivation-unavailable on connect
 // (a 409/503-gated reason, so
 // status 503 is required), so this block needs no stack.
 const u1keyderivNetworkEntries=[
  {ssid:"Casa-5G",signalDbm:-42,security:"wpa-psk",connected:false,saved:true},
  {ssid:"Vizinho-2G",signalDbm:-71,security:"wpa-psk",connected:false,saved:false},
 ];
 const u1keyderivNetworkSnapshot=()=>({wifiInterface:"wlan0",currentSsid:null,savedSsid:"Casa-5G",
  networks:u1keyderivNetworkEntries.map((entry)=>({...entry}))});
 const u1keyderivNetworkPort={
  schema:"ordax.network-management/1",
  async status(){return u1keyderivNetworkSnapshot();},
  async scan(){return u1keyderivNetworkSnapshot();},
  async connect(){
   const error=new Error("Native Wi-Fi key derivation unavailable");
   error.status=503;
   error.networkReason="wifi-key-derivation-unavailable";
   throw error;
  },
  async disconnect(){return u1keyderivNetworkSnapshot();},
  async forget(){return u1keyderivNetworkSnapshot();},
  async reconnect(){return u1keyderivNetworkSnapshot();},
 };
 const u1keyderivFixture=await fixture();
 const u1keyderivWizard=mountFirstRunExperience(root,{...u1keyderivFixture.ports,networkManagement:u1keyderivNetworkPort});
 await click('next');
 if(document.querySelector('.ordax-first-run')?.dataset.firstRunStep!=='network')throw Error('Missing network step');
 await delay();
 document.querySelector('[data-first-run-ssid="Casa-5G"]').click();await delay();
 const u1keyderivWifiPasswordField=()=>document.querySelector('[data-first-run-wifi-password]');
 if(!u1keyderivWifiPasswordField())throw Error('Missing Wi-Fi password field');
 u1keyderivWifiPasswordField().value='senha-correta-8';u1keyderivWifiPasswordField().dispatchEvent(new Event('input',{bubbles:true}));
 await click('network-connect');await delay();
 checks.networkConnectKeyDerivationUnavailableFailureReadsExactMessage=document.querySelector('#ordax-first-run-network-feedback')?.textContent==='Atualize o OrdaX para conectar a esta rede Wi-Fi. Falta um componente nesta instalação.'
  && document.querySelector('#ordax-first-run-network-feedback')?.dataset.surfaceFeedbackTone==='attention'
  && document.querySelector('.ordax-first-run')?.dataset.firstRunStep==='network';
 u1keyderivWizard.destroy();

 // U1: the wifi-tools failure message is exact (management-runtime.mjs:110).
 // Only the WPA authentication message (lane4-2/41, lane2-47, lane4-84
 // exact), the DHCP message (lane4-85 exact), the supplicant message
 // (lane4-94 exact), the owner-unavailable message (lane4-95 exact), the
 // connect-failure message (lane4-96 exact), the connect-conflict message
 // (lane4-97 exact), the DHCP-runtime message (lane4-98 exact), the
 // session-unavailable message (lane4-100 exact), the host-unreachable
 // message (lane4-101 exact), the endpoint-unavailable message
 // (lane4-102 exact), the native-failure message (lane4-103 exact), the
 // snapshot-invalid message (lane4-104 exact), the broker-unavailable
 // message (lane4-105 exact), the broker-timeout message (lane4-106
 // exact), the broker-io message (lane4-107 exact), the
 // key-derivation-unavailable message (lane4-108 exact), the
 // scan-failure message (lane4-8/40/54) and the generic message (lane2-32
 // exact) were proved with exact text; no patch contains the
 // wifi-tools message. The port override throws 503 + wifi-tools-unavailable on connect
 // (a 409/503-gated reason, so
 // status 503 is required), so this block needs no stack.
 const u1wifitoolsNetworkEntries=[
  {ssid:"Casa-5G",signalDbm:-42,security:"wpa-psk",connected:false,saved:true},
  {ssid:"Vizinho-2G",signalDbm:-71,security:"wpa-psk",connected:false,saved:false},
 ];
 const u1wifitoolsNetworkSnapshot=()=>({wifiInterface:"wlan0",currentSsid:null,savedSsid:"Casa-5G",
  networks:u1wifitoolsNetworkEntries.map((entry)=>({...entry}))});
 const u1wifitoolsNetworkPort={
  schema:"ordax.network-management/1",
  async status(){return u1wifitoolsNetworkSnapshot();},
  async scan(){return u1wifitoolsNetworkSnapshot();},
  async connect(){
   const error=new Error("Native Wi-Fi tools unavailable");
   error.status=503;
   error.networkReason="wifi-tools-unavailable";
   throw error;
  },
  async disconnect(){return u1wifitoolsNetworkSnapshot();},
  async forget(){return u1wifitoolsNetworkSnapshot();},
  async reconnect(){return u1wifitoolsNetworkSnapshot();},
 };
 const u1wifitoolsFixture=await fixture();
 const u1wifitoolsWizard=mountFirstRunExperience(root,{...u1wifitoolsFixture.ports,networkManagement:u1wifitoolsNetworkPort});
 await click('next');
 if(document.querySelector('.ordax-first-run')?.dataset.firstRunStep!=='network')throw Error('Missing network step');
 await delay();
 document.querySelector('[data-first-run-ssid="Casa-5G"]').click();await delay();
 const u1wifitoolsWifiPasswordField=()=>document.querySelector('[data-first-run-wifi-password]');
 if(!u1wifitoolsWifiPasswordField())throw Error('Missing Wi-Fi password field');
 u1wifitoolsWifiPasswordField().value='senha-correta-8';u1wifitoolsWifiPasswordField().dispatchEvent(new Event('input',{bubbles:true}));
 await click('network-connect');await delay();
 checks.networkConnectWifiToolsFailureReadsExactMessage=document.querySelector('#ordax-first-run-network-feedback')?.textContent==='As ferramentas Wi-Fi necessárias não estão disponíveis no sistema.'
  && document.querySelector('#ordax-first-run-network-feedback')?.dataset.surfaceFeedbackTone==='attention'
  && document.querySelector('.ordax-first-run')?.dataset.firstRunStep==='network';
 u1wifitoolsWizard.destroy();

 // U1: the no-interface failure message is exact (management-runtime.mjs:111).
 // Only the WPA authentication message (lane4-2/41, lane2-47, lane4-84
 // exact), the DHCP message (lane4-85 exact), the supplicant message
 // (lane4-94 exact), the owner-unavailable message (lane4-95 exact), the
 // connect-failure message (lane4-96 exact), the connect-conflict message
 // (lane4-97 exact), the DHCP-runtime message (lane4-98 exact), the
 // session-unavailable message (lane4-100 exact), the host-unreachable
 // message (lane4-101 exact), the endpoint-unavailable message
 // (lane4-102 exact), the native-failure message (lane4-103 exact), the
 // snapshot-invalid message (lane4-104 exact), the broker-unavailable
 // message (lane4-105 exact), the broker-timeout message (lane4-106
 // exact), the broker-io message (lane4-107 exact), the
 // key-derivation-unavailable message (lane4-108 exact), the wifi-tools
 // message (lane4-109 exact), the
 // scan-failure message (lane4-8/40/54) and the generic message (lane2-32
 // exact) were proved with exact text; no patch contains the
 // no-interface message. The port override throws 503 + no-wifi-interface on connect
 // (a 409/503-gated reason, so
 // status 503 is required), so this block needs no stack.
 const u1noifaceNetworkEntries=[
  {ssid:"Casa-5G",signalDbm:-42,security:"wpa-psk",connected:false,saved:true},
  {ssid:"Vizinho-2G",signalDbm:-71,security:"wpa-psk",connected:false,saved:false},
 ];
 const u1noifaceNetworkSnapshot=()=>({wifiInterface:"wlan0",currentSsid:null,savedSsid:"Casa-5G",
  networks:u1noifaceNetworkEntries.map((entry)=>({...entry}))});
 const u1noifaceNetworkPort={
  schema:"ordax.network-management/1",
  async status(){return u1noifaceNetworkSnapshot();},
  async scan(){return u1noifaceNetworkSnapshot();},
  async connect(){
   const error=new Error("No Wi-Fi interface detected");
   error.status=503;
   error.networkReason="no-wifi-interface";
   throw error;
  },
  async disconnect(){return u1noifaceNetworkSnapshot();},
  async forget(){return u1noifaceNetworkSnapshot();},
  async reconnect(){return u1noifaceNetworkSnapshot();},
 };
 const u1noifaceFixture=await fixture();
 const u1noifaceWizard=mountFirstRunExperience(root,{...u1noifaceFixture.ports,networkManagement:u1noifaceNetworkPort});
 await click('next');
 if(document.querySelector('.ordax-first-run')?.dataset.firstRunStep!=='network')throw Error('Missing network step');
 await delay();
 document.querySelector('[data-first-run-ssid="Casa-5G"]').click();await delay();
 const u1noifaceWifiPasswordField=()=>document.querySelector('[data-first-run-wifi-password]');
 if(!u1noifaceWifiPasswordField())throw Error('Missing Wi-Fi password field');
 u1noifaceWifiPasswordField().value='senha-correta-8';u1noifaceWifiPasswordField().dispatchEvent(new Event('input',{bubbles:true}));
 await click('network-connect');await delay();
 checks.networkConnectNoInterfaceFailureReadsExactMessage=document.querySelector('#ordax-first-run-network-feedback')?.textContent==='Nenhuma interface Wi-Fi foi detectada pelo sistema. Verifique o adaptador sem fio.'
  && document.querySelector('#ordax-first-run-network-feedback')?.dataset.surfaceFeedbackTone==='attention'
  && document.querySelector('.ordax-first-run')?.dataset.firstRunStep==='network';
 u1noifaceWizard.destroy();

 // U1: the credential-save failure message is exact (management-runtime.mjs:112).
 // Only the WPA authentication message (lane4-2/41, lane2-47, lane4-84
 // exact), the DHCP message (lane4-85 exact), the supplicant message
 // (lane4-94 exact), the owner-unavailable message (lane4-95 exact), the
 // connect-failure message (lane4-96 exact), the connect-conflict message
 // (lane4-97 exact), the DHCP-runtime message (lane4-98 exact), the
 // session-unavailable message (lane4-100 exact), the host-unreachable
 // message (lane4-101 exact), the endpoint-unavailable message
 // (lane4-102 exact), the native-failure message (lane4-103 exact), the
 // snapshot-invalid message (lane4-104 exact), the broker-unavailable
 // message (lane4-105 exact), the broker-timeout message (lane4-106
 // exact), the broker-io message (lane4-107 exact), the
 // key-derivation-unavailable message (lane4-108 exact), the wifi-tools
 // message (lane4-109 exact), the no-interface message (lane4-110
 // exact), the
 // scan-failure message (lane4-8/40/54) and the generic message (lane2-32
 // exact) were proved with exact text; no patch contains the
 // credential-save message. The port override throws 503 + credential-save-failed on connect
 // (a 409/503-gated reason, so
 // status 503 is required), so this block needs no stack.
 const u1credsaveNetworkEntries=[
  {ssid:"Casa-5G",signalDbm:-42,security:"wpa-psk",connected:false,saved:true},
  {ssid:"Vizinho-2G",signalDbm:-71,security:"wpa-psk",connected:false,saved:false},
 ];
 const u1credsaveNetworkSnapshot=()=>({wifiInterface:"wlan0",currentSsid:null,savedSsid:"Casa-5G",
  networks:u1credsaveNetworkEntries.map((entry)=>({...entry}))});
 const u1credsaveNetworkPort={
  schema:"ordax.network-management/1",
  async status(){return u1credsaveNetworkSnapshot();},
  async scan(){return u1credsaveNetworkSnapshot();},
  async connect(){
   const error=new Error("Wi-Fi credential save failed");
   error.status=503;
   error.networkReason="credential-save-failed";
   throw error;
  },
  async disconnect(){return u1credsaveNetworkSnapshot();},
  async forget(){return u1credsaveNetworkSnapshot();},
  async reconnect(){return u1credsaveNetworkSnapshot();},
 };
 const u1credsaveFixture=await fixture();
 yield {...checks};
 const u1credsaveWizard=mountFirstRunExperience(root,{...u1credsaveFixture.ports,networkManagement:u1credsaveNetworkPort});
 await click('next');
 if(document.querySelector('.ordax-first-run')?.dataset.firstRunStep!=='network')throw Error('Missing network step');
 await delay();
 document.querySelector('[data-first-run-ssid="Casa-5G"]').click();await delay();
 const u1credsaveWifiPasswordField=()=>document.querySelector('[data-first-run-wifi-password]');
 if(!u1credsaveWifiPasswordField())throw Error('Missing Wi-Fi password field');
 u1credsaveWifiPasswordField().value='senha-correta-8';u1credsaveWifiPasswordField().dispatchEvent(new Event('input',{bubbles:true}));
 await click('network-connect');await delay();
 checks.networkConnectCredentialSaveFailureReadsExactMessage=document.querySelector('#ordax-first-run-network-feedback')?.textContent==='A conexão Wi-Fi foi iniciada, mas a configuração não pôde ser salva.'
  && document.querySelector('#ordax-first-run-network-feedback')?.dataset.surfaceFeedbackTone==='attention'
  && document.querySelector('.ordax-first-run')?.dataset.firstRunStep==='network';
 u1credsaveWizard.destroy();

 // U1: the request-invalid failure message is exact (management-runtime.mjs:99).
 // Only the WPA authentication message (lane4-2/41, lane2-47, lane4-84
 // exact), the DHCP message (lane4-85 exact), the supplicant message
 // (lane4-94 exact), the owner-unavailable message (lane4-95 exact), the
 // connect-failure message (lane4-96 exact), the connect-conflict message
 // (lane4-97 exact), the DHCP-runtime message (lane4-98 exact), the
 // session-unavailable message (lane4-100 exact), the host-unreachable
 // message (lane4-101 exact), the endpoint-unavailable message
 // (lane4-102 exact), the native-failure message (lane4-103 exact), the
 // snapshot-invalid message (lane4-104 exact), the broker-unavailable
 // message (lane4-105 exact), the broker-timeout message (lane4-106
 // exact), the broker-io message (lane4-107 exact), the
 // key-derivation-unavailable message (lane4-108 exact), the wifi-tools
 // message (lane4-109 exact), the no-interface message (lane4-110
 // exact), the credential-save message (lane4-111 exact), the
 // scan-failure message (lane4-8/40/54) and the generic message (lane2-32
 // exact) were proved with exact text; no patch contains the
 // request-invalid message. The port override throws network-request-invalid on connect
 // (a nativeFailureKinds reason, so
 // no status is needed), so this block needs no stack.
 const u1reqinvalidNetworkEntries=[
  {ssid:"Casa-5G",signalDbm:-42,security:"wpa-psk",connected:false,saved:true},
  {ssid:"Vizinho-2G",signalDbm:-71,security:"wpa-psk",connected:false,saved:false},
 ];
 const u1reqinvalidNetworkSnapshot=()=>({wifiInterface:"wlan0",currentSsid:null,savedSsid:"Casa-5G",
  networks:u1reqinvalidNetworkEntries.map((entry)=>({...entry}))});
 const u1reqinvalidNetworkPort={
  schema:"ordax.network-management/1",
  async status(){return u1reqinvalidNetworkSnapshot();},
  async scan(){return u1reqinvalidNetworkSnapshot();},
  async connect(){
   const error=new Error("Native Wi-Fi request invalid");
   error.networkReason="network-request-invalid";
   throw error;
  },
  async disconnect(){return u1reqinvalidNetworkSnapshot();},
  async forget(){return u1reqinvalidNetworkSnapshot();},
  async reconnect(){return u1reqinvalidNetworkSnapshot();},
 };
 const u1reqinvalidFixture=await fixture();
 const u1reqinvalidWizard=mountFirstRunExperience(root,{...u1reqinvalidFixture.ports,networkManagement:u1reqinvalidNetworkPort});
 await click('next');
 if(document.querySelector('.ordax-first-run')?.dataset.firstRunStep!=='network')throw Error('Missing network step');
 await delay();
 document.querySelector('[data-first-run-ssid="Casa-5G"]').click();await delay();
 const u1reqinvalidWifiPasswordField=()=>document.querySelector('[data-first-run-wifi-password]');
 if(!u1reqinvalidWifiPasswordField())throw Error('Missing Wi-Fi password field');
 u1reqinvalidWifiPasswordField().value='senha-correta-8';u1reqinvalidWifiPasswordField().dispatchEvent(new Event('input',{bubbles:true}));
 await click('network-connect');await delay();
 checks.networkConnectRequestInvalidFailureReadsExactMessage=document.querySelector('#ordax-first-run-network-feedback')?.textContent==='O serviço nativo rejeitou a solicitação de conexão antes de acessar o Wi-Fi. Não é uma falha de autenticação WPA.'
  && document.querySelector('#ordax-first-run-network-feedback')?.dataset.surfaceFeedbackTone==='attention'
  && document.querySelector('.ordax-first-run')?.dataset.firstRunStep==='network';
 u1reqinvalidWizard.destroy();

 // U1: the invalid-credentials failure message is exact (management-runtime.mjs:100).
 // Only the WPA authentication message (lane4-2/41, lane2-47, lane4-84
 // exact), the DHCP message (lane4-85 exact), the supplicant message
 // (lane4-94 exact), the owner-unavailable message (lane4-95 exact), the
 // connect-failure message (lane4-96 exact), the connect-conflict message
 // (lane4-97 exact), the DHCP-runtime message (lane4-98 exact), the
 // session-unavailable message (lane4-100 exact), the host-unreachable
 // message (lane4-101 exact), the endpoint-unavailable message
 // (lane4-102 exact), the native-failure message (lane4-103 exact), the
 // snapshot-invalid message (lane4-104 exact), the broker-unavailable
 // message (lane4-105 exact), the broker-timeout message (lane4-106
 // exact), the broker-io message (lane4-107 exact), the
 // key-derivation-unavailable message (lane4-108 exact), the wifi-tools
 // message (lane4-109 exact), the no-interface message (lane4-110
 // exact), the credential-save message (lane4-111 exact), the
 // request-invalid message (lane4-112 exact), the
 // scan-failure message (lane4-8/40/54) and the generic message (lane2-32
 // exact) were proved with exact text; no patch contains the
 // invalid-credentials message. The port override throws invalid-credentials on connect
 // (a nativeFailureKinds reason, so
 // no status is needed), so this block needs no stack.
 const u1invcredNetworkEntries=[
  {ssid:"Casa-5G",signalDbm:-42,security:"wpa-psk",connected:false,saved:true},
  {ssid:"Vizinho-2G",signalDbm:-71,security:"wpa-psk",connected:false,saved:false},
 ];
 const u1invcredNetworkSnapshot=()=>({wifiInterface:"wlan0",currentSsid:null,savedSsid:"Casa-5G",
  networks:u1invcredNetworkEntries.map((entry)=>({...entry}))});
 const u1invcredNetworkPort={
  schema:"ordax.network-management/1",
  async status(){return u1invcredNetworkSnapshot();},
  async scan(){return u1invcredNetworkSnapshot();},
  async connect(){
   const error=new Error("Native Wi-Fi invalid credentials");
   error.networkReason="invalid-credentials";
   throw error;
  },
  async disconnect(){return u1invcredNetworkSnapshot();},
  async forget(){return u1invcredNetworkSnapshot();},
  async reconnect(){return u1invcredNetworkSnapshot();},
 };
 const u1invcredFixture=await fixture();
 const u1invcredWizard=mountFirstRunExperience(root,{...u1invcredFixture.ports,networkManagement:u1invcredNetworkPort});
 await click('next');
 if(document.querySelector('.ordax-first-run')?.dataset.firstRunStep!=='network')throw Error('Missing network step');
 await delay();
 document.querySelector('[data-first-run-ssid="Casa-5G"]').click();await delay();
 const u1invcredWifiPasswordField=()=>document.querySelector('[data-first-run-wifi-password]');
 if(!u1invcredWifiPasswordField())throw Error('Missing Wi-Fi password field');
 u1invcredWifiPasswordField().value='senha-correta-8';u1invcredWifiPasswordField().dispatchEvent(new Event('input',{bubbles:true}));
 await click('network-connect');await delay();
 checks.networkConnectInvalidCredentialsFailureReadsExactMessage=document.querySelector('#ordax-first-run-network-feedback')?.textContent==='O serviço nativo rejeitou os dados da rede antes de tentar conectar. Verifique SSID e tamanho da senha.'
  && document.querySelector('#ordax-first-run-network-feedback')?.dataset.surfaceFeedbackTone==='attention'
  && document.querySelector('.ordax-first-run')?.dataset.firstRunStep==='network';
 u1invcredWizard.destroy();

 // U1: the validation failure message is exact (management-runtime.mjs:117).
 // Only the WPA authentication message (lane4-2/41, lane2-47, lane4-84
 // exact), the DHCP message (lane4-85 exact), the supplicant message
 // (lane4-94 exact), the owner-unavailable message (lane4-95 exact), the
 // connect-failure message (lane4-96 exact), the connect-conflict message
 // (lane4-97 exact), the DHCP-runtime message (lane4-98 exact), the
 // session-unavailable message (lane4-100 exact), the host-unreachable
 // message (lane4-101 exact), the endpoint-unavailable message
 // (lane4-102 exact), the native-failure message (lane4-103 exact), the
 // snapshot-invalid message (lane4-104 exact), the broker-unavailable
 // message (lane4-105 exact), the broker-timeout message (lane4-106
 // exact), the broker-io message (lane4-107 exact), the
 // key-derivation-unavailable message (lane4-108 exact), the wifi-tools
 // message (lane4-109 exact), the no-interface message (lane4-110
 // exact), the credential-save message (lane4-111 exact), the
 // request-invalid message (lane4-112 exact), the invalid-credentials
 // message (lane4-113 exact), the
 // scan-failure message (lane4-8/40/54) and the generic message (lane2-32
 // exact) were proved with exact text; no patch contains the
 // validation message. The port override throws a WifiCredentialsValidationError on connect
 // (an instanceof WifiCredentialsValidationError, so
 // no status or networkReason is consulted), so this block needs no stack.
 const {WifiCredentialsValidationError}=await import(urls['system/contracts/network-management.mjs']);
 const u1validationNetworkEntries=[
  {ssid:"Casa-5G",signalDbm:-42,security:"wpa-psk",connected:false,saved:true},
  {ssid:"Vizinho-2G",signalDbm:-71,security:"wpa-psk",connected:false,saved:false},
 ];
 const u1validationNetworkSnapshot=()=>({wifiInterface:"wlan0",currentSsid:null,savedSsid:"Casa-5G",
  networks:u1validationNetworkEntries.map((entry)=>({...entry}))});
 const u1validationNetworkPort={
  schema:"ordax.network-management/1",
  async status(){return u1validationNetworkSnapshot();},
  async scan(){return u1validationNetworkSnapshot();},
  async connect(){
   throw new WifiCredentialsValidationError("SSID ou senha fora dos limites aceitos para esta rede Wi-Fi.");
  },
  async disconnect(){return u1validationNetworkSnapshot();},
  async forget(){return u1validationNetworkSnapshot();},
  async reconnect(){return u1validationNetworkSnapshot();},
 };
 const u1validationFixture=await fixture();
 const u1validationWizard=mountFirstRunExperience(root,{...u1validationFixture.ports,networkManagement:u1validationNetworkPort});
 await click('next');
 if(document.querySelector('.ordax-first-run')?.dataset.firstRunStep!=='network')throw Error('Missing network step');
 await delay();
 document.querySelector('[data-first-run-ssid="Casa-5G"]').click();await delay();
 const u1validationWifiPasswordField=()=>document.querySelector('[data-first-run-wifi-password]');
 if(!u1validationWifiPasswordField())throw Error('Missing Wi-Fi password field');
 u1validationWifiPasswordField().value='senha-correta-8';u1validationWifiPasswordField().dispatchEvent(new Event('input',{bubbles:true}));
 await click('network-connect');await delay();
 checks.networkConnectValidationFailureReadsExactMessage=document.querySelector('#ordax-first-run-network-feedback')?.textContent==='SSID ou senha fora dos limites aceitos para esta rede Wi-Fi.'
  && document.querySelector('#ordax-first-run-network-feedback')?.dataset.surfaceFeedbackTone==='attention'
  && document.querySelector('.ordax-first-run')?.dataset.firstRunStep==='network';
 u1validationWizard.destroy();

 // U3: selecting another network resets the Wi-Fi password reveal
 // (first-run.mjs:1683-1687 zeroes wifiPasswordVisible on network-select
 // with a different SSID). Lane2-47 proves the Mostrar->Ocultar flip on
 // the SAME network and lane4-41 proves that selecting another network
 // after a failure clears the message and the password draft, but no
 // patch reveals the password before switching networks, so the reset of
 // the reveal (aria-label back to "Mostrar senha", type back to
 // "password", aria-pressed "false") was never read.
 // Correction to the reaudit sequence: failing the connect first would
 // NOT prove this reset, because connectNetwork zeroes wifiPasswordVisible
 // before awaiting the connect (first-run.mjs:1348) — after any failed
 // connect the reveal is already reset. The block reveals and then
 // switches networks directly, with no connect in between.
 const u3revealNetworkEntries=[
  {ssid:"Casa-5G",signalDbm:-42,security:"wpa-psk",connected:false,saved:true},
  {ssid:"Vizinho-2G",signalDbm:-71,security:"wpa-psk",connected:false,saved:false},
 ];
 const u3revealNetworkSnapshot=()=>({wifiInterface:"wlan0",currentSsid:null,savedSsid:"Casa-5G",
  networks:u3revealNetworkEntries.map((entry)=>({...entry}))});
 const u3revealNetworkPort={
  schema:"ordax.network-management/1",
  async status(){return u3revealNetworkSnapshot();},
  async scan(){return u3revealNetworkSnapshot();},
  async connect(){return u3revealNetworkSnapshot();},
  async disconnect(){return u3revealNetworkSnapshot();},
  async forget(){return u3revealNetworkSnapshot();},
  async reconnect(){return u3revealNetworkSnapshot();},
 };
 const u3revealFixture=await fixture();
 const u3revealWizard=mountFirstRunExperience(root,{...u3revealFixture.ports,networkManagement:u3revealNetworkPort});
 await click('next');
 if(document.querySelector('.ordax-first-run')?.dataset.firstRunStep!=='network')throw Error('Missing network step');
 await delay();
 document.querySelector('[data-first-run-ssid="Casa-5G"]').click();await delay();
 const u3revealWifiPasswordField=()=>document.querySelector('[data-first-run-wifi-password]');
 if(!u3revealWifiPasswordField())throw Error('Missing Wi-Fi password field');
 u3revealWifiPasswordField().value='senha-correta-8';u3revealWifiPasswordField().dispatchEvent(new Event('input',{bubbles:true}));
 const u3revealButton=()=>document.querySelector('[data-first-run-action="network-password"]');
 if(!u3revealButton())throw Error('Missing Wi-Fi password reveal');
 u3revealButton().click();await delay();
 if(u3revealWifiPasswordField()?.type!=='text'||u3revealButton()?.getAttribute('aria-label')!=='Ocultar senha')throw Error('Reveal did not turn on');
 document.querySelector('[data-first-run-ssid="Vizinho-2G"]').click();await delay();
 checks.networkSelectResetsWifiReveal=document.querySelector('.ordax-first-run')?.dataset.firstRunStep==='network'
  && u3revealButton()?.getAttribute('aria-label')==='Mostrar senha'
  && u3revealButton()?.getAttribute('aria-pressed')==='false'
  && u3revealWifiPasswordField()?.type==='password'
  && u3revealWifiPasswordField()?.value==='';
 u3revealWizard.destroy();

 // U4: the network-connect click clears the Wi-Fi password field
 // synchronously (first-run.mjs:1701-1704 zeroes input.value and
 // passwordDraft before connectNetwork runs). No patch reads the field
 // DURING a pending connect: lane4-9 proves only the "Conectando ao
 // Wi-Fi…" message, and the value==='' reads in the corpus are all
 // post-selection/reselection (lane4-31/41) or post-failure — never
 // during the pendency. The port holds the connect promise open, so the
 // read happens while the connect is pending.
 let u4connectCalls=0;
 const u4connectNetworkEntries=[
  {ssid:"Casa-5G",signalDbm:-42,security:"wpa-psk",connected:false,saved:true},
  {ssid:"Vizinho-2G",signalDbm:-71,security:"wpa-psk",connected:false,saved:false},
 ];
 const u4connectNetworkSnapshot=()=>({wifiInterface:"wlan0",currentSsid:null,savedSsid:"Casa-5G",
  networks:u4connectNetworkEntries.map((entry)=>({...entry}))});
 const u4connectNetworkPort={
  schema:"ordax.network-management/1",
  async status(){return u4connectNetworkSnapshot();},
  async scan(){return u4connectNetworkSnapshot();},
  async connect(){u4connectCalls+=1;return new Promise(()=>{});},
  async disconnect(){return u4connectNetworkSnapshot();},
  async forget(){return u4connectNetworkSnapshot();},
  async reconnect(){return u4connectNetworkSnapshot();},
 };
 const u4connectFixture=await fixture();
 const u4connectWizard=mountFirstRunExperience(root,{...u4connectFixture.ports,networkManagement:u4connectNetworkPort});
 await click('next');
 if(document.querySelector('.ordax-first-run')?.dataset.firstRunStep!=='network')throw Error('Missing network step');
 await delay();
 document.querySelector('[data-first-run-ssid="Casa-5G"]').click();await delay();
 const u4connectWifiPasswordField=()=>document.querySelector('[data-first-run-wifi-password]');
 if(!u4connectWifiPasswordField())throw Error('Missing Wi-Fi password field');
 u4connectWifiPasswordField().value='senha-correta-8';u4connectWifiPasswordField().dispatchEvent(new Event('input',{bubbles:true}));
 await click('network-connect');await delay();
 checks.networkConnectClickClearsWifiPasswordField=document.querySelector('.ordax-first-run')?.dataset.firstRunStep==='network'
  && u4connectWifiPasswordField()?.value===''
  && document.querySelector('#ordax-first-run-network-feedback')?.textContent==='Conectando ao Wi-Fi…'
  && u4connectCalls===1;
 u4connectWizard.destroy();

 // V1 (Fase 18): a hosted-signup link shown after successful policy reads
 // must disappear when a later re-read rejects — the catch in
 // refreshRegistrationPolicy() resets hostedSignupAllowed to false
 // (first-run.mjs:1462-1466). The first-read rejection is proved by
 // lane4-34; this proves the re-read rejection after prior success.
 let v1PolicyCalls=0;
 const v1Credentials={
  schema:'ordax.identity-credentials/1',
  async signIn(){throw Error('V1 proof does not sign in');},
  async register(){throw Error('V1 proof does not register');},
  async registrationPolicy(){
   v1PolicyCalls+=1;
   if(v1PolicyCalls<=2)return {registrationEnabled:false,publicRegistrationEnabled:true};
   throw Error('Policy re-read rejected');
  },
 };
 const v1Fixture=await fixture({signedOut:true});
 const v1Wizard=mountFirstRunExperience(root,{...v1Fixture.ports,identityCredentials:v1Credentials});
 await reachAccount();await delay();
 checks.hostedSignupShownAfterPolicyReread=document.querySelector('[data-first-run-hosted-signup]')?.textContent.trim()==='Criar conta no site OrdaX'
  && v1PolicyCalls===2
  && document.querySelector('.ordax-first-run')?.dataset.firstRunStep==='account';
 await click('back');await delay();
 await click('next');await delay();await delay();
 checks.hostedSignupGoneAfterPolicyRejection=document.querySelector('[data-first-run-hosted-signup]')===null
  && document.querySelector('.ordax-first-run-account-panel')?.textContent.includes('Novos cadastros ainda não estão disponíveis')
  && v1PolicyCalls===3
  && document.querySelector('.ordax-first-run')?.dataset.firstRunStep==='account'
  && !!get('account-local') && !get('account-local').disabled && !v1Fixture.state.completed && v1Fixture.writes.length===0;
 v1Wizard.destroy();

 // V2 (Fase 18): entering account re-reads the registration policy on
 // Desktop too (mirror of the native AH2, lane2-99). The go() into
 // account calls refreshRegistrationPolicy() (first-run.mjs:1304-1306);
 // the policy is already read once at mount, so a single next from
 // welcome must take the call count to 2. Port override at the mount
 // (same pattern lane3-125 uses), so this block needs no fixture
 // option and no stack. Desktop navigation uses a single next from
 // welcome to account (the network step is filtered).
 let v2PolicyCalls=0;
 const v2Credentials={
  schema:'ordax.identity-credentials/1',
  async signIn(){throw Error('V2 proof does not sign in');},
  async register(){throw Error('V2 proof does not register');},
  async registrationPolicy(){v2PolicyCalls+=1;return {registrationEnabled:false,publicRegistrationEnabled:true};},
 };
 const v2Fixture=await fixture({signedOut:true});
 const v2Wizard=mountFirstRunExperience(root,{...v2Fixture.ports,identityCredentials:v2Credentials,productMode:'desktop'});
 await delay();
 checks.desktopPolicyReadOnceAtMount=v2PolicyCalls===1
  && document.querySelector('.ordax-first-run')?.dataset.firstRunStep==='welcome';
 await click('next');
 await delay();
 checks.desktopEnteringAccountRereadsRegistrationPolicy=v2PolicyCalls===2
  && document.querySelector('.ordax-first-run')?.dataset.firstRunStep==='account'
  && document.querySelector('[data-first-run-hosted-signup]')?.textContent.trim()==='Criar conta no site OrdaX'
  && !!get('account-local') && !get('account-local').disabled && !v2Fixture.state.completed && v2Fixture.writes.length===0;
 v2Wizard.destroy();

 // V3 (Fase 18): during a held identity probe the retry button reads
 // "Verificando conta…" and is disabled, but account-network only
 // disables while identityPending !== null (first-run.mjs:886-888) —
 // so it stays enabled during the probe and must navigate to network.
 // No patch ever clicked account-network with the probe held (lane2-3
 // clicks after the probe completes; lane3-37 proves the button does
 // not exist on Desktop). Self-contained (fixture({holdIdentityProbe:true}),
 // an option of main).
 const v3Probe=await fixture({holdIdentityProbe:true});
 const v3Wizard=mountFirstRunExperience(root,v3Probe.ports);
 await click('next');await click('next');
 await delay();
 checks.reviewConnectionEnabledDuringHeldProbe=document.querySelector('.ordax-first-run')?.dataset.firstRunStep==='account'
  && get('account-network')!==null && !get('account-network').disabled
  && get('account-refresh')?.disabled===true
  && document.querySelector('.ordax-first-run-status')?.textContent.trim()==='Verificando conta…';
 await click('account-network');
 checks.reviewConnectionNavigatesToNetwork=document.querySelector('.ordax-first-run')?.dataset.firstRunStep==='network';
 v3Probe.releaseIdentityProbe();
 v3Wizard.destroy();

 // V4 (Fase 18): the probe status node carries role="status" AND
 // aria-live="polite" (first-run.mjs:918-922). Lane4-7 proves the role
 // + text + disabled controls, but no patch in the corpus ever reads
 // aria-live on this node. Self-contained (same mount as lane4-7).
 const v4Probe=await fixture({holdIdentityProbe:true});
 const v4Wizard=mountFirstRunExperience(root,v4Probe.ports);
 await click('next');await click('next');
 await delay();
 checks.probeStatusHasAriaLivePolite=document.querySelector('.ordax-first-run-status[role="status"]')?.getAttribute('aria-live')==='polite'
  && document.querySelector('.ordax-first-run-status')?.textContent.trim()==='Verificando conta…';
 v4Probe.releaseIdentityProbe();
 v4Wizard.destroy();

 // V5 (Fase 18): the mount-time probe must recover the sign-in form
 // without any click. Mounting directly on account (resumed cursor)
 // with an unavailable session triggers refreshIdentityAvailability
 // at mount (first-run.mjs:1958-1960) — a trigger distinct from the
 // go() entry probe (lane4-39) and from the retry (lane4-39).
 // CORRECTION to the re-audit: on main pure this is NOT provable with
 // onRefresh alone — proved by control probe (probe-lane4-121-naive.py):
 // the main fixture's refresh() never publishes through subscribe, and
 // the wizard never re-reads getSnapshot() after refresh (lane4-39's
 // own comment), so the recovered session would never reach the wizard;
 // and the main fixture only provides an identityCredentials port when
 // signedOut:true, so the form could not render at all. Both ports are
 // overridden here in the scenario (same pattern V1/lane4-82/lane3-125
 // use): the session port models a host that publishes on refresh —
 // the exact semantics lane4-39 added to the fixture — and the
 // credentials port supplies the registrationPolicy capability. No
 // fixture change, no stack.
 let v5Session={state:'unavailable'};
 let v5RefreshSession=null;
 const v5SessionListeners=new Set();
 const v5IdentitySession={
  schema:'ordax.identity-session/1',
  getSnapshot:()=>v5Session,
  subscribe(listener){v5SessionListeners.add(listener);listener(v5Session);return ()=>v5SessionListeners.delete(listener);},
  async refresh(){
   if(v5RefreshSession){
    v5Session=v5RefreshSession;
    for(const fn of v5SessionListeners)fn(v5Session);
   }
   return v5Session;
  },
 };
 const v5Credentials={
  schema:'ordax.identity-credentials/1',
  async signIn(){throw Error('V5 proof does not sign in');},
  async register(){throw Error('V5 proof does not register');},
  async registrationPolicy(){return {registrationEnabled:false,publicRegistrationEnabled:false};},
 };
 const v5ResumePort=(step)=>{
  let saved=step;
  return {schema:'ordax.first-run-cursor/1',
   load(){return {schema:'ordax.first-run-cursor/1',step:saved};},
   async save(next){saved=next;return {schema:'ordax.first-run-cursor/1',step:next};}};
 };
 const v5Probe=await fixture();
 v5RefreshSession={state:'signed-out'};
 const v5Wizard=mountFirstRunExperience(root,{...v5Probe.ports,identitySession:v5IdentitySession,identityCredentials:v5Credentials,resumeCursor:v5ResumePort('account')});
 await delay();await delay();
 checks.probeOnDirectAccountMountRecoversForm=document.querySelector('.ordax-first-run')?.dataset.firstRunStep==='account'
  && document.querySelector('[data-first-run-identity-email]')!==null
  && document.querySelector('[data-first-run-identity-password]')!==null
  && get('account-refresh')===null
  && !!get('account-local') && !get('account-local').disabled && !v5Probe.state.completed && v5Probe.writes.length===0;
 v5Wizard.destroy();

 // V6 (Fase 18): the register-mode legal block renders the "Termos" /
 // "Privacidade" links with href = doc.url from the registration
 // policy (first-run.mjs:837-844). Title and paragraph are proved
 // (lane2-56, lane3-77), but no patch ever reads href/target/rel of
 // these two links. The proof uses the policy's own URLs, so it proves
 // the wiring (render uses the policy, not hardcoded URLs), not product
 // copy. Self-contained with two port overrides (credentials + actions,
 // for the identityRegister capability) — the stack option does NOT
 // work: lane4-3's workingCredentials port returns
 // registrationEnabled:false, so the policy is dropped and the legal
 // block never renders its links.
 const v6Policy={
  $schema:'prototype-ordax.registration-legal-policy/1',
  active:true,
  registrationEnabled:true,
  publicRegistrationEnabled:false,
  policyId:'123e4567-e89b-12d3-a456-426614174000',
  terms:{version:'2026-01-01',effectiveDate:'2026-01-01',sha256:'a'.repeat(64),url:'https://ordax.com.br/termos/v6-prova'},
  privacy:{version:'2026-01-01',effectiveDate:'2026-01-01',sha256:'b'.repeat(64),url:'https://ordax.com.br/privacidade/v6-prova'},
 };
 const v6Credentials={
  schema:'ordax.identity-credentials/1',
  async signIn(){throw Error('V6 proof does not sign in');},
  async register(){throw Error('V6 proof does not register');},
  async registrationPolicy(){return v6Policy;},
 };
 const v6Actions={
  schema:'ordax.identity-actions/1',
  getSnapshot:()=>({supportedActions:['sign-in','register']}),
  subscribe(listener){listener(this.getSnapshot());return ()=>{};},
  async execute(){throw Error('V6 proof does not execute identity actions');},
 };
 const v6Fixture=await fixture({signedOut:true});
 const v6Wizard=mountFirstRunExperience(root,{...v6Fixture.ports,identityCredentials:v6Credentials,identityActions:v6Actions});
 await reachAccount();await delay();
 get('account-mode').click();await delay();
 const v6LegalLinks=()=>[...document.querySelectorAll('.ordax-first-run-legal-links a')];
 checks.legalLinksUsePolicyUrls=document.querySelector('.ordax-first-run-legal strong')?.textContent==='Antes de criar sua conta'
  && v6LegalLinks().length===2
  && v6LegalLinks()[0]?.textContent==='Termos' && v6LegalLinks()[0]?.getAttribute('href')==='https://ordax.com.br/termos/v6-prova'
  && v6LegalLinks()[1]?.textContent==='Privacidade' && v6LegalLinks()[1]?.getAttribute('href')==='https://ordax.com.br/privacidade/v6-prova'
  && v6LegalLinks().every((link)=>link.getAttribute('target')==='_blank' && link.getAttribute('rel')==='noopener noreferrer')
  && !v6Fixture.state.completed && v6Fixture.writes.length===0;
 v6Wizard.destroy();

 // V7 (Fase 18): after a successful registration the form is in
 // register mode; signing out must reset identityFormMode to "sign-in"
 // (runIdentity finally, first-run.mjs:1536-1537). Only observable when
 // the session was created in register mode — no patch in the corpus
 // combines register → sign-out → mode label (lane3-53 proves a full
 // register submit but finishes the wizard; it never signs out).
 // Self-contained with two port overrides (credentials + actions, for
 // the identityRegister capability). The register publishes the
 // signed-in session through subscribe during the await — the same
 // mechanism as lane3-53's registerPublishesSession variant — which
 // revokes the in-flight action (C8 mechanism); the wizard still shows
 // the signed-in panel via the session handler, and the sign-out then
 // runs the reset in the finally.
 let v7SessionState='signed-out';
 let v7RegisterCalls=0;
 const v7Policy={
  $schema:'prototype-ordax.registration-legal-policy/1',
  active:true,
  registrationEnabled:true,
  publicRegistrationEnabled:false,
  policyId:'123e4567-e89b-12d3-a456-426614174001',
  terms:{version:'2026-01-01',effectiveDate:'2026-01-01',sha256:'c'.repeat(64),url:'https://ordax.com.br/termos/v7-prova'},
  privacy:{version:'2026-01-01',effectiveDate:'2026-01-01',sha256:'d'.repeat(64),url:'https://ordax.com.br/privacidade/v7-prova'},
 };
 const v7ActionListeners=new Set();
 const v7Actions={
  schema:'ordax.identity-actions/1',
  getSnapshot:()=>({supportedActions:v7SessionState==='signed-in'?['sign-out']:['sign-in','register']}),
  subscribe(listener){v7ActionListeners.add(listener);listener(this.getSnapshot());return ()=>v7ActionListeners.delete(listener);},
  async execute(action){
   if(action!=='sign-out')throw Error('V7 proof does not execute '+action);
   v7SessionState='signed-out';
   v7Fixture.session({state:'signed-out'});
   for(const fn of v7ActionListeners)fn(this.getSnapshot());
  },
 };
 const v7Credentials={
  schema:'ordax.identity-credentials/1',
  async signIn(){throw Error('V7 proof does not sign in');},
  async register({email}){
   v7RegisterCalls+=1;
   v7SessionState='signed-in';
   v7Fixture.session({state:'signed-in',subjectId:'owner-A',displayName:'Proof User',email});
   for(const fn of v7ActionListeners)fn(v7Actions.getSnapshot());
   return {authenticated:true};
  },
  async registrationPolicy(){return v7Policy;},
 };
 const v7Fixture=await fixture({signedOut:true});
 const v7Wizard=mountFirstRunExperience(root,{...v7Fixture.ports,identityCredentials:v7Credentials,identityActions:v7Actions});
 await reachAccount();await delay();
 get('account-mode').click();await delay();
 const v7LegalAcceptance=()=>document.querySelector('[data-first-run-registration-legal-acceptance]');
 if(!v7LegalAcceptance())throw Error('Missing registration legal acceptance');
 v7LegalAcceptance().checked=true;v7LegalAcceptance().dispatchEvent(new Event('change',{bubbles:true}));await delay();
 if(get('account-register')?.disabled)throw Error('Register must enable after legal acceptance');
 const v7EmailField=()=>document.querySelector('[data-first-run-identity-email]');
 const v7PasswordField=()=>document.querySelector('[data-first-run-identity-password]');
 const v7TypeIdentity=(field,value)=>{field.value=value;field.dispatchEvent(new Event('input',{bubbles:true}));};
 v7TypeIdentity(v7EmailField(),'prova@ordax.com.br');
 v7TypeIdentity(v7PasswordField(),'senha-certa-1');
 await click('account-register');await delay();await delay();
 checks.registerPublishesSessionBeforeSignOut=document.querySelector('.ordax-first-run-account-identity')?.textContent.includes('Proof User')
  && !!get('account-switch') && v7RegisterCalls===1;
 await click('account-switch');await delay();await delay();
 checks.signOutAfterRegisterReturnsFormToSignIn=document.querySelector('.ordax-first-run')?.dataset.firstRunStep==='account'
  && document.querySelector('.ordax-first-run-panel-title')?.textContent==='Como deseja começar?'
  && get('account-mode')?.textContent.trim()==='Criar conta'
  && !!get('account-sign-in') && get('account-register')===null
  && v7EmailField()?.value==='' && !!get('account-local') && !v7Fixture.state.completed && v7Fixture.writes.length===0;
 v7Wizard.destroy();

 // H4: two more icons whose svg content was never pinned. (a) The
 // unavailable-network panel carries a wifi icon
 // (.ordax-first-run-network-unavailable-icon, first-run.mjs:505-507);
 // the panel text is proved above (lane4-20/#2730) and the icon's
 // aria-hidden by lane2-86 (pending) — only the svg itself was never
 // asserted. (b) The spaces voice prompt carries an aura icon
 // (.ordax-first-run-spaces-aura-icon, first-run.mjs:965-966); the prompt
 // text and the disabled describe button are proved elsewhere.
 yield {...checks};
 const h4IconsFixture=await fixture();
 const h4IconsWizard=mountFirstRunExperience(root,h4IconsFixture.ports);
 await click('next');
 if(document.querySelector('.ordax-first-run')?.dataset.firstRunStep!=='network')throw Error('Missing network step');
 const h4UnavailIcon=document.querySelector('.ordax-first-run-network-unavailable-icon');
 checks.networkUnavailableIconRendersSvg=!!h4UnavailIcon
  && h4UnavailIcon.innerHTML.includes('<svg')
  && h4UnavailIcon.getAttribute('aria-hidden')==='true'
  && h4UnavailIcon.innerHTML.length>50;
 await click('next');
 await click('account-local');
 await click('next');
 if(document.querySelector('.ordax-first-run')?.dataset.firstRunStep!=='spaces')throw Error('Missing spaces step');
 checks.spacesPromptIconRendersSvg=document.querySelector('.ordax-first-run-spaces-aura-icon')?.innerHTML.includes('<svg');
 h4IconsWizard.destroy();

 // R2: the DHCP failure message is exact (management-runtime.mjs:91).
 // Only the WPA authentication message (lane4-2/41, lane2-47) and the
 // scan-failure message (lane4-8/40/54) were proved with exact text;
 // no patch contains the DHCP message. The port override throws
 // 503 + dhcp-failed on connect (same error shape the lane4-2 fixture
 // uses for WPA), so this block needs no stack.
 const r2NetworkEntries=[
  {ssid:"Casa-5G",signalDbm:-42,security:"wpa-psk",connected:false,saved:true},
  {ssid:"Vizinho-2G",signalDbm:-71,security:"wpa-psk",connected:false,saved:false},
 ];
 const r2NetworkSnapshot=()=>({wifiInterface:"wlan0",currentSsid:null,savedSsid:"Casa-5G",
  networks:r2NetworkEntries.map((entry)=>({...entry}))});
 const r2NetworkPort={
  schema:"ordax.network-management/1",
  async status(){return r2NetworkSnapshot();},
  async scan(){return r2NetworkSnapshot();},
  async connect(){
   const error=new Error("DHCP failed");
   error.status=503;error.networkReason="dhcp-failed";
   throw error;
  },
  async disconnect(){return r2NetworkSnapshot();},
  async forget(){return r2NetworkSnapshot();},
  async reconnect(){return r2NetworkSnapshot();},
 };
 const r2Fixture=await fixture();
 const r2Wizard=mountFirstRunExperience(root,{...r2Fixture.ports,networkManagement:r2NetworkPort});
 await click('next');
 if(document.querySelector('.ordax-first-run')?.dataset.firstRunStep!=='network')throw Error('Missing network step');
 await delay();
 document.querySelector('[data-first-run-ssid="Casa-5G"]').click();await delay();
 const r2WifiPasswordField=()=>document.querySelector('[data-first-run-wifi-password]');
 if(!r2WifiPasswordField())throw Error('Missing Wi-Fi password field');
 r2WifiPasswordField().value='senha-correta-8';r2WifiPasswordField().dispatchEvent(new Event('input',{bubbles:true}));
 await click('network-connect');await delay();
 checks.networkConnectDhcpFailureReadsExactMessage=document.querySelector('#ordax-first-run-network-feedback')?.textContent==='O Wi-Fi autenticou, mas o roteador não forneceu um endereço IP (DHCP).'
  && document.querySelector('#ordax-first-run-network-feedback')?.dataset.surfaceFeedbackTone==='attention'
  && document.querySelector('.ordax-first-run')?.dataset.firstRunStep==='network';
 r2Wizard.destroy();

 // U1: the supplicant failure message is exact (management-runtime.mjs:92).
 // Only the WPA authentication message (lane4-2/41, lane2-47, lane4-84
 // exact), the DHCP message (lane4-85 exact), the scan-failure message
 // (lane4-8/40/54) and the generic message (lane2-32 exact) were proved
 // with exact text; no patch contains the supplicant message. The port
 // override throws 503 + supplicant-start-failed on connect (same error
 // shape the lane4-85 fixture uses for DHCP), so this block needs no stack.
 const u1NetworkEntries=[
  {ssid:"Casa-5G",signalDbm:-42,security:"wpa-psk",connected:false,saved:true},
  {ssid:"Vizinho-2G",signalDbm:-71,security:"wpa-psk",connected:false,saved:false},
 ];
 const u1NetworkSnapshot=()=>({wifiInterface:"wlan0",currentSsid:null,savedSsid:"Casa-5G",
  networks:u1NetworkEntries.map((entry)=>({...entry}))});
 const u1NetworkPort={
  schema:"ordax.network-management/1",
  async status(){return u1NetworkSnapshot();},
  async scan(){return u1NetworkSnapshot();},
  async connect(){
   const error=new Error("Supplicant failed to start");
   error.status=503;error.networkReason="supplicant-start-failed";
   throw error;
  },
  async disconnect(){return u1NetworkSnapshot();},
  async forget(){return u1NetworkSnapshot();},
  async reconnect(){return u1NetworkSnapshot();},
 };
 const u1Fixture=await fixture();
 const u1Wizard=mountFirstRunExperience(root,{...u1Fixture.ports,networkManagement:u1NetworkPort});
 await click('next');
 if(document.querySelector('.ordax-first-run')?.dataset.firstRunStep!=='network')throw Error('Missing network step');
 await delay();
 document.querySelector('[data-first-run-ssid="Casa-5G"]').click();await delay();
 const u1WifiPasswordField=()=>document.querySelector('[data-first-run-wifi-password]');
 if(!u1WifiPasswordField())throw Error('Missing Wi-Fi password field');
 u1WifiPasswordField().value='senha-correta-8';u1WifiPasswordField().dispatchEvent(new Event('input',{bubbles:true}));
 await click('network-connect');await delay();
 checks.networkConnectSupplicantFailureReadsExactMessage=document.querySelector('#ordax-first-run-network-feedback')?.textContent==='O serviço de autenticação Wi-Fi não conseguiu iniciar neste dispositivo.'
  && document.querySelector('#ordax-first-run-network-feedback')?.dataset.surfaceFeedbackTone==='attention'
  && document.querySelector('.ordax-first-run')?.dataset.firstRunStep==='network';
 u1Wizard.destroy();

 // U1: the owner-unavailable failure message is exact (management-runtime.mjs:93).
 // Only the WPA authentication message (lane4-2/41, lane2-47, lane4-84
 // exact), the DHCP message (lane4-85 exact), the supplicant message
 // (lane4-94 exact), the scan-failure message (lane4-8/40/54) and the
 // generic message (lane2-32 exact) were proved with exact text; no patch
 // contains the owner-unavailable message. The port override throws 503 +
 // network-owner-unavailable on connect (same error shape the lane4-85
 // fixture uses for DHCP), so this block needs no stack.
 const u1ownerNetworkEntries=[
  {ssid:"Casa-5G",signalDbm:-42,security:"wpa-psk",connected:false,saved:true},
  {ssid:"Vizinho-2G",signalDbm:-71,security:"wpa-psk",connected:false,saved:false},
 ];
 const u1ownerNetworkSnapshot=()=>({wifiInterface:"wlan0",currentSsid:null,savedSsid:"Casa-5G",
  networks:u1ownerNetworkEntries.map((entry)=>({...entry}))});
 const u1ownerNetworkPort={
  schema:"ordax.network-management/1",
  async status(){return u1ownerNetworkSnapshot();},
  async scan(){return u1ownerNetworkSnapshot();},
  async connect(){
   const error=new Error("Network owner unavailable");
   error.status=503;error.networkReason="network-owner-unavailable";
   throw error;
  },
  async disconnect(){return u1ownerNetworkSnapshot();},
  async forget(){return u1ownerNetworkSnapshot();},
  async reconnect(){return u1ownerNetworkSnapshot();},
 };
 const u1ownerFixture=await fixture();
 const u1ownerWizard=mountFirstRunExperience(root,{...u1ownerFixture.ports,networkManagement:u1ownerNetworkPort});
 await click('next');
 if(document.querySelector('.ordax-first-run')?.dataset.firstRunStep!=='network')throw Error('Missing network step');
 await delay();
 document.querySelector('[data-first-run-ssid="Casa-5G"]').click();await delay();
 const u1ownerWifiPasswordField=()=>document.querySelector('[data-first-run-wifi-password]');
 if(!u1ownerWifiPasswordField())throw Error('Missing Wi-Fi password field');
 u1ownerWifiPasswordField().value='senha-correta-8';u1ownerWifiPasswordField().dispatchEvent(new Event('input',{bubbles:true}));
 await click('network-connect');await delay();
 checks.networkConnectOwnerUnavailableFailureReadsExactMessage=document.querySelector('#ordax-first-run-network-feedback')?.textContent==='O controlador Wi-Fi não respondeu. A conexão anterior foi preservada.'
  && document.querySelector('#ordax-first-run-network-feedback')?.dataset.surfaceFeedbackTone==='attention'
  && document.querySelector('.ordax-first-run')?.dataset.firstRunStep==='network';
 u1ownerWizard.destroy();

 // U1: the connect-failure message is exact (management-runtime.mjs:96).
 // Only the WPA authentication message (lane4-2/41, lane2-47, lane4-84
 // exact), the DHCP message (lane4-85 exact), the supplicant message
 // (lane4-94 exact), the owner-unavailable message (lane4-95 exact), the
 // scan-failure message (lane4-8/40/54) and the generic message (lane2-32
 // exact) were proved with exact text; no patch contains the
 // connect-failure message. The port override throws 503 + connect-failed
 // on connect (same error shape the lane4-85 fixture uses for DHCP), so
 // this block needs no stack.
 const u1cfailNetworkEntries=[
  {ssid:"Casa-5G",signalDbm:-42,security:"wpa-psk",connected:false,saved:true},
  {ssid:"Vizinho-2G",signalDbm:-71,security:"wpa-psk",connected:false,saved:false},
 ];
 const u1cfailNetworkSnapshot=()=>({wifiInterface:"wlan0",currentSsid:null,savedSsid:"Casa-5G",
  networks:u1cfailNetworkEntries.map((entry)=>({...entry}))});
 const u1cfailNetworkPort={
  schema:"ordax.network-management/1",
  async status(){return u1cfailNetworkSnapshot();},
  async scan(){return u1cfailNetworkSnapshot();},
  async connect(){
   const error=new Error("Connect failed");
   error.status=503;error.networkReason="connect-failed";
   throw error;
  },
  async disconnect(){return u1cfailNetworkSnapshot();},
  async forget(){return u1cfailNetworkSnapshot();},
  async reconnect(){return u1cfailNetworkSnapshot();},
 };
 const u1cfailFixture=await fixture();
 const u1cfailWizard=mountFirstRunExperience(root,{...u1cfailFixture.ports,networkManagement:u1cfailNetworkPort});
 await click('next');
 if(document.querySelector('.ordax-first-run')?.dataset.firstRunStep!=='network')throw Error('Missing network step');
 await delay();
 document.querySelector('[data-first-run-ssid="Casa-5G"]').click();await delay();
 const u1cfailWifiPasswordField=()=>document.querySelector('[data-first-run-wifi-password]');
 if(!u1cfailWifiPasswordField())throw Error('Missing Wi-Fi password field');
 u1cfailWifiPasswordField().value='senha-correta-8';u1cfailWifiPasswordField().dispatchEvent(new Event('input',{bubbles:true}));
 await click('network-connect');await delay();
 checks.networkConnectFailureReadsExactMessage=document.querySelector('#ordax-first-run-network-feedback')?.textContent==='O controlador Wi-Fi não confirmou a nova conexão. O motivo específico ainda não foi identificado.'
  && document.querySelector('#ordax-first-run-network-feedback')?.dataset.surfaceFeedbackTone==='attention'
  && document.querySelector('.ordax-first-run')?.dataset.firstRunStep==='network';
 u1cfailWizard.destroy();

 // U1: the connect-conflict message is exact (management-runtime.mjs:89).
 // Only the WPA authentication message (lane4-2/41, lane2-47, lane4-84
 // exact), the DHCP message (lane4-85 exact), the supplicant message
 // (lane4-94 exact), the owner-unavailable message (lane4-95 exact), the
 // connect-failure message (lane4-96 exact), the scan-failure message
 // (lane4-8/40/54) and the generic message (lane2-32 exact) were proved
 // with exact text; no patch contains the connect-conflict message. The
 // port override throws 409 + connect on connect (status 409 with action
 // "connect" maps to connectConflict in failureKind, whatever the reason),
 // so this block needs no stack.
 const u1conflictNetworkEntries=[
  {ssid:"Casa-5G",signalDbm:-42,security:"wpa-psk",connected:false,saved:true},
  {ssid:"Vizinho-2G",signalDbm:-71,security:"wpa-psk",connected:false,saved:false},
 ];
 const u1conflictNetworkSnapshot=()=>({wifiInterface:"wlan0",currentSsid:null,savedSsid:"Casa-5G",
  networks:u1conflictNetworkEntries.map((entry)=>({...entry}))});
 const u1conflictNetworkPort={
  schema:"ordax.network-management/1",
  async status(){return u1conflictNetworkSnapshot();},
  async scan(){return u1conflictNetworkSnapshot();},
  async connect(){
   const error=new Error("Connect conflict");
   error.status=409;error.networkReason="connect";
   throw error;
  },
  async disconnect(){return u1conflictNetworkSnapshot();},
  async forget(){return u1conflictNetworkSnapshot();},
  async reconnect(){return u1conflictNetworkSnapshot();},
 };
 const u1conflictFixture=await fixture();
 const u1conflictWizard=mountFirstRunExperience(root,{...u1conflictFixture.ports,networkManagement:u1conflictNetworkPort});
 await click('next');
 if(document.querySelector('.ordax-first-run')?.dataset.firstRunStep!=='network')throw Error('Missing network step');
 await delay();
 document.querySelector('[data-first-run-ssid="Casa-5G"]').click();await delay();
 const u1conflictWifiPasswordField=()=>document.querySelector('[data-first-run-wifi-password]');
 if(!u1conflictWifiPasswordField())throw Error('Missing Wi-Fi password field');
 u1conflictWifiPasswordField().value='senha-correta-8';u1conflictWifiPasswordField().dispatchEvent(new Event('input',{bubbles:true}));
 await click('network-connect');await delay();
 checks.networkConnectConflictFailureReadsExactMessage=document.querySelector('#ordax-first-run-network-feedback')?.textContent==='Não foi possível conectar. Confira a senha e se a rede ainda está disponível.'
  && document.querySelector('#ordax-first-run-network-feedback')?.dataset.surfaceFeedbackTone==='attention'
  && document.querySelector('.ordax-first-run')?.dataset.firstRunStep==='network';
 u1conflictWizard.destroy();

 // U1: the DHCP-runtime failure message is exact (management-runtime.mjs:94).
 // Only the WPA authentication message (lane4-2/41, lane2-47, lane4-84
 // exact), the DHCP message (lane4-85 exact), the supplicant message
 // (lane4-94 exact), the owner-unavailable message (lane4-95 exact), the
 // connect-failure message (lane4-96 exact), the connect-conflict message
 // (lane4-97 exact), the scan-failure message (lane4-8/40/54) and the
 // generic message (lane2-32 exact) were proved with exact text; no patch
 // contains the DHCP-runtime message. The port override throws 503 +
 // dhcp-runtime-unavailable on connect (same error shape the lane4-85
 // fixture uses for DHCP), so this block needs no stack.
 const u1dhcpNetworkEntries=[
  {ssid:"Casa-5G",signalDbm:-42,security:"wpa-psk",connected:false,saved:true},
  {ssid:"Vizinho-2G",signalDbm:-71,security:"wpa-psk",connected:false,saved:false},
 ];
 const u1dhcpNetworkSnapshot=()=>({wifiInterface:"wlan0",currentSsid:null,savedSsid:"Casa-5G",
  networks:u1dhcpNetworkEntries.map((entry)=>({...entry}))});
 const u1dhcpNetworkPort={
  schema:"ordax.network-management/1",
  async status(){return u1dhcpNetworkSnapshot();},
  async scan(){return u1dhcpNetworkSnapshot();},
  async connect(){
   const error=new Error("DHCP runtime unavailable");
   error.status=503;error.networkReason="dhcp-runtime-unavailable";
   throw error;
  },
  async disconnect(){return u1dhcpNetworkSnapshot();},
  async forget(){return u1dhcpNetworkSnapshot();},
  async reconnect(){return u1dhcpNetworkSnapshot();},
 };
 const u1dhcpFixture=await fixture();
 const u1dhcpWizard=mountFirstRunExperience(root,{...u1dhcpFixture.ports,networkManagement:u1dhcpNetworkPort});
 await click('next');
 if(document.querySelector('.ordax-first-run')?.dataset.firstRunStep!=='network')throw Error('Missing network step');
 await delay();
 document.querySelector('[data-first-run-ssid="Casa-5G"]').click();await delay();
 const u1dhcpWifiPasswordField=()=>document.querySelector('[data-first-run-wifi-password]');
 if(!u1dhcpWifiPasswordField())throw Error('Missing Wi-Fi password field');
 u1dhcpWifiPasswordField().value='senha-correta-8';u1dhcpWifiPasswordField().dispatchEvent(new Event('input',{bubbles:true}));
 await click('network-connect');await delay();
 checks.networkConnectDhcpRuntimeFailureReadsExactMessage=document.querySelector('#ordax-first-run-network-feedback')?.textContent==='Componentes nativos de DHCP ausentes nesta instalação. A conexão Wi-Fi existente foi preservada.'
  && document.querySelector('#ordax-first-run-network-feedback')?.dataset.surfaceFeedbackTone==='attention'
  && document.querySelector('.ordax-first-run')?.dataset.firstRunStep==='network';
 u1dhcpWizard.destroy();

 // The smoke walked the security step but never configured a credential:
 // without a local-session port the step only shows the unavailable panel.
 // With a port, setting a PIN must configure it through the port and the
 // final review must show the lock as configured, without ever persisting
 // the secret itself in the first-run state.
 // AD1 (lane2-90): the native mirror of lane3-68 — the unavailable panel
 // was only ever read on Desktop. The native flow walked past it without
 // ever reading it.
 const noPortFixture=await fixture();
 const noPortWizard=mountFirstRunExperience(root,noPortFixture.ports);
 await reachAccount();
 await click('account-local');
 if(document.querySelector('.ordax-first-run')?.dataset.firstRunStep!=='security')throw Error('Missing security step');
 const noPortPanel=document.querySelector('.ordax-first-run-availability');
 checks.nativeNoPortShowsSecurityUnavailablePanel=noPortPanel?.querySelector('strong')?.textContent==='Segurança local'
  && noPortPanel?.querySelector('p')?.textContent==='O bloqueio local não está disponível nesta sessão. Nenhum PIN ou senha será criado ao continuar.';
 checks.nativeNoPortDisablesSecurityMethods=['pin','password','phone'].every((method)=>document.querySelector('[data-security-method="'+method+'"]')?.disabled===true)
  && document.querySelector('[data-first-run-local-session-secret]')===null
  && document.querySelector('[data-first-run-local-session-confirm]')===null;
 await click('next');
 checks.nativeNoPortAdvancesWithoutConfigure=document.querySelector('.ordax-first-run')?.dataset.firstRunStep==='spaces'
  && noPortFixture.localSessionConfigureCalls===0;
 await click('next');await click('next');
 if(document.querySelector('.ordax-first-run')?.dataset.firstRunStep!=='ready')throw Error('Security without a port must lead to final review');
 checks.nativeNoPortReceiptShowsUnconfigured=receiptValue('Bloqueio')==='Não configurado';
 await click('finish');
 checks.nativeNoPortCompletes=noPortFixture.state.completed && noPortFixture.writes.length===1;
 noPortWizard.destroy();

 const pinFixture=await fixture({localSession:true});
 mountFirstRunExperience(root,pinFixture.ports);
 await reachAccount();
 await click('account-local');
 if(document.querySelector('.ordax-first-run')?.dataset.firstRunStep!=='security')throw Error('Missing security step');
 const pinMethod=document.querySelector('[data-security-method="pin"]');
 checks.pinSetupOffered=pinMethod!==null && !pinMethod.disabled
  && pinMethod.getAttribute('aria-pressed')==='true'
  && secretField()!==null && confirmField()!==null
  && document.querySelector('[data-security-method="phone"]')?.disabled===true
  && !document.querySelector('.ordax-first-run-body')?.textContent.includes('não está disponível nesta sessão');
 // The placeholders were proved (lane2-29/33/7); the field labels were
 // never read. PIN labels: "Crie o PIN" / "Confirme o PIN".
 checks.securityPinLabelsReadCreateAndConfirm=secretField().closest('label')?.querySelector('span')?.textContent==='Crie o PIN'
  && confirmField().closest('label')?.querySelector('span')?.textContent==='Confirme o PIN';
 // The security step carries two notes that were never read: the USB
 // strong-password note and the leave-empty-to-continue note.
 checks.securityNotesShown=[...document.querySelectorAll('.ordax-first-run-note')].some((note)=>note.textContent.includes('pelo menos 16 caracteres'))
  && [...document.querySelectorAll('.ordax-first-run-note')].some((note)=>note.textContent.includes('Deixe os dois campos vazios para continuar sem bloqueio autenticado'));

 // H2: each security method carries its own icon (first-run.mjs:620-622):
 // PIN lock, Senha shield, Celular phone. Labels/details are proved
 // elsewhere (lane2-30, pending); the icon never was: 0 occurrences of
 // security-method-icon in the smoke or patches. icon() always emits
 // aria-hidden svg, falling back to `central` for unknown names — so the
 // icons must also be pairwise distinct, or a typo'd name would render
 // the same fallback everywhere.
 const securityMethodIcons=[...document.querySelectorAll('.ordax-first-run-security-method-icon')];
 checks.securityMethodIconsRenderSvg=securityMethodIcons.length===3
  && securityMethodIcons.every((iconEl)=>iconEl.innerHTML.includes('<svg'));
 checks.securityMethodIconsAreDistinct=new Set(securityMethodIcons.map((iconEl)=>iconEl.innerHTML)).size===3;
 typeSecret(secretField(),'123456');
 typeSecret(confirmField(),'654321');
 await click('next');
 checks.pinMismatchStaysOnSecurity=document.querySelector('.ordax-first-run')?.dataset.firstRunStep==='security'
  && document.querySelector('#ordax-first-run-local-feedback')?.textContent.includes('Use exatamente 6 dígitos e repita o mesmo PIN.')
  && pinFixture.localSessionConfigureCalls===0;
 // Switching methods clears the validation message: after a mismatch,
 // picking Password drops the feedback node and shows the password form.
 // Switch back to PIN so the short/non-numeric checks below still run.
 document.querySelector('[data-security-method="password"]').click();
 await delay();
 checks.methodSwitchClearsValidationFeedback=document.querySelector('#ordax-first-run-local-feedback')===null
  && document.querySelector('.ordax-first-run')?.dataset.firstRunStep==='security'
  && document.querySelector('[data-security-method="password"]')?.getAttribute('aria-pressed')==='true'
  && secretField()?.placeholder==='Mínimo de 6 caracteres' && pinFixture.localSessionConfigureCalls===0;
 document.querySelector('[data-security-method="pin"]').click();
 await delay();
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

 // The PIN proof reads type, placeholder, maxLength and inputMode of the
 // secret fields (lane2-29), but never their minLength, and the password
 // method's limits were never read at all. Both fields share the same
 // limits in each method: 6..6 for PIN, 6..128 for password.
 const secretLimitsFixture=await fixture({localSession:true});
 const secretLimitsWizard=mountFirstRunExperience(root,secretLimitsFixture.ports);
 await reachAccount();
 await click('account-local');
 if(document.querySelector('.ordax-first-run')?.dataset.firstRunStep!=='security')throw Error('Missing security step');
 checks.pinSecretMinLength=secretField()?.minLength===6 && confirmField()?.minLength===6
  && secretField()?.autocomplete==='new-password' && confirmField()?.autocomplete==='new-password';
 document.querySelector('[data-security-method="password"]').click();
 await delay();
 checks.passwordSecretLengthLimits=secretField()?.maxLength===128 && secretField()?.minLength===6
  && confirmField()?.maxLength===128 && confirmField()?.minLength===6;
 secretLimitsWizard.destroy();

 // The PIN proof never read the security methods' own copy: each method
 // card carries a detail line under its title, and none of the three was
 // asserted anywhere.
 const methodFixture=await fixture({localSession:true});
 const methodWizard=mountFirstRunExperience(root,methodFixture.ports);
 await reachAccount();
 await click('account-local');
 if(document.querySelector('.ordax-first-run')?.dataset.firstRunStep!=='security')throw Error('Missing security step');
 const methodDetails=[...document.querySelectorAll('.ordax-first-run-security-method')].map((method)=>method.lastElementChild?.textContent.trim()??'');
 checks.securityMethodDetails=methodDetails.join('|')==='6 dígitos, rápido no dia a dia.|Mais longa, mais forte.|Aprova pelo celular.';
 methodWizard.destroy();

 // W7 — exact text of the "leave both fields empty" note. lane2-7 proved
 // only the prefix (up to "autenticado", no period) and lane3-32 only up
 // to "autenticado."; the second sentence was never read.
 const w7Fixture=await fixture({localSession:true});
 const w7Wizard=mountFirstRunExperience(root,w7Fixture.ports);
 await reachAccount();
 await click('account-local');
 if(document.querySelector('.ordax-first-run')?.dataset.firstRunStep!=='security')throw Error('Missing security step');
 const w7EmptyNote=[...document.querySelectorAll('.ordax-first-run-note')].find((note)=>note.textContent.startsWith('Deixe os dois campos vazios'));
 checks.emptyFieldsNoteReadsExact=w7EmptyNote?.textContent==='Deixe os dois campos vazios para continuar sem bloqueio autenticado. Você poderá configurar depois em Ajustes.';
 w7Wizard.destroy();

 // Leaving the security step must clear the typed drafts on the
 // native flow too: go() wipes the secret/confirm drafts, the
 // message and the validation flag when the step is left — coming
 // back must show empty fields, never the typed PIN or the stale
 // mismatch error. The Desktop proof (lane3-24) only covers
 // productMode desktop.
 const nativeBackDraftFixture=await fixture({localSession:true});
 yield {...checks};
 const nativeBackDraftWizard=mountFirstRunExperience(root,nativeBackDraftFixture.ports);
 await reachAccount();
 await click('account-local');
 if(document.querySelector('.ordax-first-run')?.dataset.firstRunStep!=='security')throw Error('Missing security step for native back draft');
 typeSecret(secretField(),'123456');
 typeSecret(confirmField(),'654321');
 await click('next');
 if(!document.querySelector('#ordax-first-run-local-feedback')?.textContent.includes('Use exatamente 6 dígitos e repita o mesmo PIN.'))throw Error('Missing mismatch feedback');
 await click('back');
 if(document.querySelector('.ordax-first-run')?.dataset.firstRunStep!=='account')throw Error('Back from security must return to account');
 await click('account-local');
 checks.nativeBackFromSecurityClearsPinDraft=document.querySelector('.ordax-first-run')?.dataset.firstRunStep==='security'
  && secretField()?.value==='' && confirmField()?.value===''
  && document.querySelector('#ordax-first-run-local-feedback')===null
  && nativeBackDraftFixture.localSessionConfigureCalls===0;
 nativeBackDraftWizard.destroy();

 // S2: switching the security method clears the validation message on
 // Desktop too: after a PIN mismatch, picking Password drops the feedback
 // node and shows the password form; switching back restores the PIN form.
 const desktopMethodClearFixture=await fixture({localSession:true});
 const desktopMethodClearWizard=mountFirstRunExperience(root,{...desktopMethodClearFixture.ports,productMode:'desktop'});
 await click('next');
 await click('account-local');
 if(document.querySelector('.ordax-first-run')?.dataset.firstRunStep!=='security')throw Error('Missing desktop security step');
 typeSecret(secretField(),'123456');
 typeSecret(confirmField(),'654321');
 await click('next');
 if(document.querySelector('#ordax-first-run-local-feedback')===null)throw Error('Missing PIN mismatch feedback');
 document.querySelector('[data-security-method="password"]').click();
 await delay();
 checks.desktopMethodSwitchClearsValidationFeedback=document.querySelector('#ordax-first-run-local-feedback')===null
  && document.querySelector('.ordax-first-run')?.dataset.firstRunStep==='security'
  && document.querySelector('[data-security-method="password"]')?.getAttribute('aria-pressed')==='true'
  && secretField()?.placeholder==='Mínimo de 6 caracteres' && desktopMethodClearFixture.localSessionConfigureCalls===0;
 document.querySelector('[data-security-method="pin"]').click();
 await delay();
 checks.desktopMethodSwitchBackRestoresPinForm=document.querySelector('#ordax-first-run-local-feedback')===null
  && document.querySelector('[data-security-method="pin"]')?.getAttribute('aria-pressed')==='true'
  && secretField()?.placeholder==='6 dígitos' && confirmField()?.placeholder==='Repita os 6 dígitos';
 desktopMethodClearWizard.destroy();

 // The password method was only proved in native/USB mode. Desktop has
 // its own security copy and no USB 16+ note, so the same flow must be
 // walked in productMode 'desktop'.
 const desktopPasswordFixture=await fixture({localSession:true});
 mountFirstRunExperience(root,{...desktopPasswordFixture.ports,productMode:'desktop'});
 await click('next');
 if(document.querySelector('.ordax-first-run')?.dataset.firstRunStep!=='account')throw Error('Missing desktop account step');
 await click('account-local');
 if(document.querySelector('.ordax-first-run')?.dataset.firstRunStep!=='security')throw Error('Missing desktop security step');
 checks.desktopPasswordShowsDesktopHelp=document.querySelector('.ordax-first-run-body')?.textContent.includes('Opcional: configure a proteção agora ou depois em Ajustes.')
  && document.querySelector('.ordax-first-run-body')?.textContent.includes('Use um PIN ou senha local para proteger o acesso ao OrdaX Desktop.')
  && !document.querySelector('.ordax-first-run-body')?.textContent.includes('pelo menos 16 caracteres');
 document.querySelector('[data-security-method="password"]').click();
 await delay();
 checks.desktopPasswordMethodSwitchesForm=document.querySelector('[data-security-method="password"]')?.getAttribute('aria-pressed')==='true'
  && document.querySelector('[data-security-method="pin"]')?.getAttribute('aria-pressed')==='false'
  && secretField()?.placeholder==='Mínimo de 6 caracteres'
  && confirmField()?.placeholder==='Repita a senha';
 typeSecret(secretField(),'abc');
 typeSecret(confirmField(),'abc');
 await click('next');
 checks.desktopPasswordTooShortStaysOnSecurity=document.querySelector('.ordax-first-run')?.dataset.firstRunStep==='security'
  && document.querySelector('#ordax-first-run-local-feedback')?.textContent.includes('Use pelo menos 6 caracteres e repita exatamente a mesma senha.')
  && desktopPasswordFixture.localSessionConfigureCalls===0;
 typeSecret(secretField(),'senha-forte-1');
 typeSecret(confirmField(),'senha-forte-1');
 await click('next');
 checks.desktopPasswordSetupAdvancesToSpaces=document.querySelector('.ordax-first-run')?.dataset.firstRunStep==='spaces'
  && desktopPasswordFixture.localSessionConfigureCalls===1 && desktopPasswordFixture.localSessionConfigured===true;
 await click('next');await click('next');
 if(document.querySelector('.ordax-first-run')?.dataset.firstRunStep!=='ready')throw Error('Desktop password must lead to final review through spaces and aura');
 const desktopPasswordLockTerm=[...document.querySelectorAll('.ordax-first-run-summary dt')].find((term)=>term.textContent.trim()==='Bloqueio');
 checks.desktopPasswordReceiptShowsConfiguredLock=desktopPasswordLockTerm?.nextElementSibling?.textContent.trim()==='PIN/senha local';
 await click('finish');
 checks.desktopPasswordCompletesWithoutPersistingSecret=desktopPasswordFixture.state.completed && desktopPasswordFixture.writes.length===1
  && !JSON.stringify(desktopPasswordFixture.writes).includes('senha-forte-1');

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

 // On Desktop the configured panel renders together with the Desktop
 // help line ("Opcional: configure a proteção agora ou depois em
 // Ajustes."), which is appended before the configured branch.
 const desktopConfigured=await fixture({localSession:true,localSessionStartsConfigured:true});
 mountFirstRunExperience(root,{...desktopConfigured.ports,productMode:'desktop'});
 await click('next');
 if(document.querySelector('.ordax-first-run')?.dataset.firstRunStep!=='account')throw Error('Missing desktop configured account step');
 await click('account-local');
 if(document.querySelector('.ordax-first-run')?.dataset.firstRunStep!=='security')throw Error('Missing desktop configured security step');
 checks.desktopConfiguredShowsHelpAndPanel=document.querySelector('.ordax-first-run-body')?.textContent.includes('Opcional: configure a proteção agora ou depois em Ajustes.')
  && document.querySelector('.ordax-first-run-body')?.textContent.includes('Bloqueio local configurado')
  && document.querySelector('.ordax-first-run-body')?.textContent.includes('Na próxima inicialização, use seu PIN ou senha local para desbloquear o OrdaX.');
 checks.desktopConfiguredDisablesMethods=['pin','password','phone'].every((method)=>document.querySelector('[data-security-method="'+method+'"]')?.disabled===true)
  && document.querySelector('[data-first-run-local-session-secret]')===null
  && document.querySelector('[data-first-run-local-session-confirm]')===null;
 await click('next');
 checks.desktopConfiguredAdvancesWithoutConfigure=document.querySelector('.ordax-first-run')?.dataset.firstRunStep==='spaces'
  && desktopConfigured.localSessionConfigureCalls===0;
 await click('next');await click('next');
 if(document.querySelector('.ordax-first-run')?.dataset.firstRunStep!=='ready')throw Error('Desktop configured security must lead to final review through spaces and aura');
 checks.desktopConfiguredReceiptShowsLock=receiptValue('Bloqueio')==='PIN/senha local';
 await click('finish');
 checks.desktopConfiguredCompletes=desktopConfigured.state.completed && desktopConfigured.writes.length===1;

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

 // AS4 (lane2-155): the configureCredential failure branch sets the local
 // feedback tone to "attention" (first-run.mjs:1419). Lane3-3 proved the
 // step, the text and 1 configure call, never the tone; lane2-110 proved
 // the tones of the validation and of the pending branch, not of the
 // failure branch.
 checks.failedConfigureToneIsAttention=document.querySelector('#ordax-first-run-local-feedback')?.dataset.surfaceFeedbackTone==='attention'
  && document.querySelector('#ordax-first-run-local-feedback')?.textContent.includes('Não foi possível criar a credencial local. Nenhuma senha foi salva no First Run.');
 checks.failedConfigureStaysOnSecurity=failingFixture.localSessionConfigureCalls===1
  && failingFixture.localSessionConfigured===false && failingFixture.writes.length===0;
 await click('next');
 checks.failedConfigureThenEmptyAdvances=document.querySelector('.ordax-first-run')?.dataset.firstRunStep==='spaces';
 failingWizard.destroy();

 // AF1 (lane2-94-reaudit): native mirror of lane3-39 — while configure is
 // in flight the back button is disabled too (busy=true), not just next
 // (lane2-28) and the fields (lane3-12). Self-contained: the local-session
 // port override holds configureCredential on a promise and delegates to
 // the fixture port after release, so this needs no lane3-12 stack.
 const backPendingFixture=await fixture({localSession:true});
 let backPendingReleaseConfigure=null;
 const backPendingConfigureHeld=new Promise((resolve)=>{backPendingReleaseConfigure=resolve;});
 const backPendingLocalSession={
  ...backPendingFixture.ports.localSession,
  async configureCredential(secret){
   await backPendingConfigureHeld;
   return backPendingFixture.ports.localSession.configureCredential(secret);
  },
 };
 const backPendingWizard=mountFirstRunExperience(root,{...backPendingFixture.ports,localSession:backPendingLocalSession});
 await reachAccount();
 await click('account-local');
 if(document.querySelector('.ordax-first-run')?.dataset.firstRunStep!=='security')throw Error('Missing security step');
 typeSecret(secretField(),'123456');
 typeSecret(confirmField(),'123456');
 await click('next');
 const backDisabledWhileConfigurePending=get('back')!==null && get('back').disabled===true
  && document.querySelector('.ordax-first-run')?.dataset.firstRunStep==='security';
 backPendingReleaseConfigure();
 await delay();
 checks.nativeBackDisabledWhileConfigurePending=backDisabledWhileConfigurePending;
 checks.nativeBackEnabledAfterConfigureRelease=get('back')!==null && get('back').disabled===false
  && document.querySelector('.ordax-first-run')?.dataset.firstRunStep==='spaces'
  && backPendingFixture.localSessionConfigureCalls===1 && backPendingFixture.localSessionConfigured===true;
 backPendingWizard.destroy();

 // The same configure rejection on Desktop: the error branch has no
 // mode split, but the Desktop security copy differs, so the failure
 // is mirrored here with productMode 'desktop' (one next from welcome
 // reaches account — Desktop has no network step, so reachAccount()
 // would overshoot into security).
 const desktopFailingFixture=await fixture({localSession:true});
 desktopFailingFixture.failConfigure(true);
 const desktopFailingWizard=mountFirstRunExperience(root,{...desktopFailingFixture.ports,productMode:'desktop'});
 await click('next');
 await click('account-local');
 if(document.querySelector('.ordax-first-run')?.dataset.firstRunStep!=='security')throw Error('Missing Desktop failing security step');
 typeSecret(secretField(),'123456');
 typeSecret(confirmField(),'123456');
 await click('next');await delay();
 checks.desktopFailedConfigureShowsError=document.querySelector('.ordax-first-run')?.dataset.firstRunStep==='security'
  && document.querySelector('#ordax-first-run-local-feedback')?.textContent.includes('Não foi possível criar a credencial local. Nenhuma senha foi salva no First Run.')
  && document.querySelector('.ordax-first-run-body')?.textContent.includes('OrdaX Desktop');
 checks.desktopFailedConfigureStaysOnSecurity=desktopFailingFixture.localSessionConfigureCalls===1
  && desktopFailingFixture.localSessionConfigured===false && desktopFailingFixture.writes.length===0;
 await click('next');
 checks.desktopFailedConfigureThenEmptyAdvances=document.querySelector('.ordax-first-run')?.dataset.firstRunStep==='spaces';
 desktopFailingWizard.destroy();

 // Typing in the local secret after a validation failure clears the local
 // feedback: onInput drops the message, the feedback node and
 // aria-invalid/aria-describedby on both fields (first-run.mjs:1806-1816).
 // (J2 of lane4-175-reaudit.)
 const typingClearsLocalFixture=await fixture({localSession:true});
 const typingClearsLocalWizard=mountFirstRunExperience(root,typingClearsLocalFixture.ports);
 await reachAccount();
 await click('account-local');
 if(document.querySelector('.ordax-first-run')?.dataset.firstRunStep!=='security')throw Error('Missing security step');
 document.querySelector('[data-security-method="password"]').click();
 await delay();
 typeSecret(secretField(),'senha-forte-1');
 typeSecret(confirmField(),'senha-forte-2');
 await click('next');
 checks.localMismatchMarksBothFieldsInvalid=document.querySelector('#ordax-first-run-local-feedback')?.textContent.includes('Use pelo menos 6 caracteres e repita exatamente a mesma senha.')===true
  && secretField()?.getAttribute('aria-invalid')==='true'
  && secretField()?.getAttribute('aria-describedby')==='ordax-first-run-local-feedback'
  && confirmField()?.getAttribute('aria-invalid')==='true'
  && confirmField()?.getAttribute('aria-describedby')==='ordax-first-run-local-feedback';
 typeSecret(secretField(),'senha-forte-9');
 await delay();
 checks.typingClearsLocalFeedback=document.querySelector('#ordax-first-run-local-feedback')===null;
 checks.typingClearsLocalSecretAttrs=secretField()?.getAttribute('aria-invalid')===null
  && secretField()?.getAttribute('aria-describedby')===null;
 checks.typingClearsLocalConfirmAttrs=confirmField()?.getAttribute('aria-invalid')===null
  && confirmField()?.getAttribute('aria-describedby')===null
  && document.querySelector('.ordax-first-run')?.dataset.firstRunStep==='security';
 typingClearsLocalWizard.destroy();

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
 // Password labels switch with the method: "Crie a senha" / "Confirme a senha".
 checks.securityPasswordLabelsReadCreateAndConfirm=secretField().closest('label')?.querySelector('span')?.textContent==='Crie a senha'
  && confirmField().closest('label')?.querySelector('span')?.textContent==='Confirme a senha';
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

 // AK1 (lane2-107-reaudit): invalid security validation was only proved by
 // its message and focus in native mode. The fields themselves are also
 // marked invalid and linked to the feedback node — neither attribute was
 // ever asserted natively (Desktop mirror: lane3-145).
 const nativeInvalidFixture=await fixture({localSession:true});
 const nativeInvalidWizard=mountFirstRunExperience(root,nativeInvalidFixture.ports);
 await reachAccount();
 await click('account-local');
 if(document.querySelector('.ordax-first-run')?.dataset.firstRunStep!=='security')throw Error('Missing security step');
 typeSecret(secretField(),'123456');
 typeSecret(confirmField(),'654321');
 await click('next');
 checks.nativePinMismatchMarksFieldsInvalid=document.querySelector('.ordax-first-run')?.dataset.firstRunStep==='security'
  && document.querySelector('#ordax-first-run-local-feedback')?.textContent.includes('Use exatamente 6 dígitos e repita o mesmo PIN.')
  && secretField()?.getAttribute('aria-invalid')==='true'
  && confirmField()?.getAttribute('aria-invalid')==='true'
  && secretField()?.getAttribute('aria-describedby')==='ordax-first-run-local-feedback'
  && confirmField()?.getAttribute('aria-describedby')==='ordax-first-run-local-feedback'
  && nativeInvalidFixture.localSessionConfigureCalls===0;
 document.querySelector('[data-security-method="password"]').click();
 await delay();
 typeSecret(secretField(),'abc');
 typeSecret(confirmField(),'abc');
 await click('next');
 checks.nativePasswordTooShortMarksFieldsInvalid=document.querySelector('.ordax-first-run')?.dataset.firstRunStep==='security'
  && document.querySelector('#ordax-first-run-local-feedback')?.textContent.includes('Use pelo menos 6 caracteres e repita exatamente a mesma senha.')
  && secretField()?.getAttribute('aria-invalid')==='true'
  && confirmField()?.getAttribute('aria-invalid')==='true'
  && secretField()?.getAttribute('aria-describedby')==='ordax-first-run-local-feedback'
  && confirmField()?.getAttribute('aria-describedby')==='ordax-first-run-local-feedback'
  && nativeInvalidFixture.localSessionConfigureCalls===0;
 nativeInvalidWizard.destroy();

 // AK2 (lane2-107-reaudit): password mismatch was never walked in any mode:
 // the main and lane3-5 only prove a short password and a valid one. The
 // message literal is the same as the short case, but the branch is another
 // (localSessionSecretDraft !== localSessionConfirmDraft, :1378) and the focus
 // goes to the confirm field (:1385-1387).
 const nativeMismatchFixture=await fixture({localSession:true});
 const nativeMismatchWizard=mountFirstRunExperience(root,nativeMismatchFixture.ports);
 await reachAccount();
 await click('account-local');
 if(document.querySelector('.ordax-first-run')?.dataset.firstRunStep!=='security')throw Error('Missing security step');
 document.querySelector('[data-security-method="password"]').click();
 await delay();
 typeSecret(secretField(),'senha-forte-1');
 typeSecret(confirmField(),'senha-forte-2');
 await click('next');
 checks.nativePasswordMismatchMessageAndFocus=document.querySelector('.ordax-first-run')?.dataset.firstRunStep==='security'
  && document.querySelector('#ordax-first-run-local-feedback')?.textContent.includes('Use pelo menos 6 caracteres e repita exatamente a mesma senha.')
  && document.activeElement===confirmField()
  && nativeMismatchFixture.localSessionConfigureCalls===0;
 nativeMismatchWizard.destroy();

 // AK3 (lane2-107-reaudit): a short password focuses the secret field
 // (first-run.mjs:1385-1386). The main and lane3-5 prove the message and
 // 0 configure, but neither asserts the focus.
 const nativeShortFixture=await fixture({localSession:true});
 const nativeShortWizard=mountFirstRunExperience(root,nativeShortFixture.ports);
 await reachAccount();
 await click('account-local');
 if(document.querySelector('.ordax-first-run')?.dataset.firstRunStep!=='security')throw Error('Missing security step');
 document.querySelector('[data-security-method="password"]').click();
 await delay();
 typeSecret(secretField(),'abc');
 typeSecret(confirmField(),'abc');
 await click('next');
 checks.nativePasswordTooShortFocusesSecret=document.querySelector('.ordax-first-run')?.dataset.firstRunStep==='security'
  && document.querySelector('#ordax-first-run-local-feedback')?.textContent.includes('Use pelo menos 6 caracteres e repita exatamente a mesma senha.')
  && document.activeElement===secretField()
  && nativeShortFixture.localSessionConfigureCalls===0;
 nativeShortWizard.destroy();

 // AK4 (lane2-107-reaudit): announcement attributes of the local feedback
 // node in native mode — mirror of lane3-146 (V3). The node is produced by
 // markSurfaceFeedback (surface-feedback.mjs): role="status",
 // aria-live="polite", aria-atomic="true" and data-surface-feedback-tone
 // ("attention" on validation/failure, "information" while pending). No
 // check asserted these attributes on this node natively.
 yield {...checks};
 const nativeFeedbackFixture=await fixture({localSession:true});
 const nativeFeedbackWizard=mountFirstRunExperience(root,nativeFeedbackFixture.ports);
 await reachAccount();
 await click('account-local');
 if(document.querySelector('.ordax-first-run')?.dataset.firstRunStep!=='security')throw Error('Missing security step');
 typeSecret(secretField(),'123456');
 typeSecret(confirmField(),'654321');
 await click('next');
 const nativeFeedbackNode=document.querySelector('#ordax-first-run-local-feedback');
 checks.nativeLocalFeedbackAnnouncesAttention=nativeFeedbackNode?.getAttribute('role')==='alert'
  && nativeFeedbackNode?.getAttribute('aria-live')==='assertive'
  && nativeFeedbackNode?.getAttribute('aria-atomic')==='true'
  && nativeFeedbackNode?.dataset.surfaceFeedbackTone==='attention'
  && nativeFeedbackNode?.textContent.includes('Use exatamente 6 dígitos e repita o mesmo PIN.')
  && nativeFeedbackFixture.localSessionConfigureCalls===0;
 nativeFeedbackWizard.destroy();
 // Pending: self-contained port override holding configureCredential on a
 // promise (lane2-94 pattern) — no lane3-12 stack needed.
 const nativePendingFeedbackFixture=await fixture({localSession:true});
 let nativePendingReleaseConfigure=null;
 const nativePendingConfigureHeld=new Promise((resolve)=>{nativePendingReleaseConfigure=resolve;});
 const nativePendingLocalSession={
  ...nativePendingFeedbackFixture.ports.localSession,
  async configureCredential(secret){
   await nativePendingConfigureHeld;
   return nativePendingFeedbackFixture.ports.localSession.configureCredential(secret);
  },
 };
 const nativePendingFeedbackWizard=mountFirstRunExperience(root,{...nativePendingFeedbackFixture.ports,localSession:nativePendingLocalSession});
 await reachAccount();
 await click('account-local');
 if(document.querySelector('.ordax-first-run')?.dataset.firstRunStep!=='security')throw Error('Missing security step');
 typeSecret(secretField(),'123456');
 typeSecret(confirmField(),'123456');
 await click('next');
 const nativePendingFeedbackNode=document.querySelector('#ordax-first-run-local-feedback');
 checks.nativeLocalFeedbackAnnouncesInformationWhilePending=nativePendingFeedbackNode?.getAttribute('role')==='status'
  && nativePendingFeedbackNode?.getAttribute('aria-live')==='polite'
  && nativePendingFeedbackNode?.getAttribute('aria-atomic')==='true'
  && nativePendingFeedbackNode?.dataset.surfaceFeedbackTone==='information'
  && nativePendingFeedbackNode?.textContent.includes('Criando credencial local…')
  && nativePendingFeedbackFixture.localSessionConfigureCalls===0;
 nativePendingReleaseConfigure();
 await delay();
 checks.nativeLocalFeedbackPendingCompletes=document.querySelector('.ordax-first-run')?.dataset.firstRunStep==='spaces'
  && nativePendingFeedbackFixture.localSessionConfigureCalls===1 && nativePendingFeedbackFixture.localSessionConfigured===true;
 nativePendingFeedbackWizard.destroy();

 // AK5 (lane2-107-reaudit): continueSecurity zeroes the secret/confirm
 // drafts before awaiting configureCredential (:1390-1392), so during the
 // pending the fields are empty and disabled — and they stay empty after a
 // failure re-render. The native proof so far only covers disabled fields
 // (lane3-12 (24)) and empty fields on the go() path back (lane2-91, lane3-24),
 // a different branch.
 const nativeEmptyPendingFixture=await fixture({localSession:true});
 let nativeEmptyReleaseConfigure=null;
 const nativeEmptyConfigureHeld=new Promise((resolve)=>{nativeEmptyReleaseConfigure=resolve;});
 const nativeEmptyLocalSession={
  ...nativeEmptyPendingFixture.ports.localSession,
  async configureCredential(secret){
   await nativeEmptyConfigureHeld;
   return nativeEmptyPendingFixture.ports.localSession.configureCredential(secret);
  },
 };
 const nativeEmptyPendingWizard=mountFirstRunExperience(root,{...nativeEmptyPendingFixture.ports,localSession:nativeEmptyLocalSession});
 await reachAccount();
 await click('account-local');
 if(document.querySelector('.ordax-first-run')?.dataset.firstRunStep!=='security')throw Error('Missing security step');
 typeSecret(secretField(),'123456');
 typeSecret(confirmField(),'123456');
 await click('next');
 checks.nativeDraftsEmptyWhileConfigurePending=document.querySelector('.ordax-first-run')?.dataset.firstRunStep==='security'
  && secretField()?.value==='' && confirmField()?.value===''
  && secretField()?.disabled===true && confirmField()?.disabled===true
  && document.querySelector('#ordax-first-run-local-feedback')?.textContent.includes('Criando credencial local…');
 nativeEmptyReleaseConfigure();
 await delay();
 checks.nativeDraftsEmptyPendingCompletes=document.querySelector('.ordax-first-run')?.dataset.firstRunStep==='spaces'
  && nativeEmptyPendingFixture.localSessionConfigureCalls===1 && nativeEmptyPendingFixture.localSessionConfigured===true;
 nativeEmptyPendingWizard.destroy();
 // After a rejected configure the re-rendered fields are still empty: the
 // drafts were zeroed before the await, not restored on failure.
 const nativeEmptyFailFixture=await fixture({localSession:true});
 nativeEmptyFailFixture.failConfigure(true);
 const nativeEmptyFailWizard=mountFirstRunExperience(root,nativeEmptyFailFixture.ports);
 await reachAccount();
 await click('account-local');
 if(document.querySelector('.ordax-first-run')?.dataset.firstRunStep!=='security')throw Error('Missing security step');
 typeSecret(secretField(),'123456');
 typeSecret(confirmField(),'123456');
 await click('next');await delay();
 checks.nativeFieldsStayEmptyAfterFailedConfigure=document.querySelector('.ordax-first-run')?.dataset.firstRunStep==='security'
  && secretField()?.value==='' && confirmField()?.value===''
  && document.querySelector('#ordax-first-run-local-feedback')?.textContent.includes('Não foi possível criar a credencial local. Nenhuma senha foi salva no First Run.')
  && nativeEmptyFailFixture.localSessionConfigureCalls===1 && nativeEmptyFailFixture.localSessionConfigured===false;
 nativeEmptyFailWizard.destroy();

 // AK6 (lane2-107-reaudit): securityMethod is only assigned at init ("pin")
 // and on a method click; go() leaving security clears the drafts, message
 // and validation but never the method. No check ever went back from
 // security to account and re-entered confirming the chosen method is
 // still selected in native mode (Desktop mirror: lane3-147).
 const nativeMethodFixture=await fixture({localSession:true});
 const nativeMethodWizard=mountFirstRunExperience(root,nativeMethodFixture.ports);
 await reachAccount();
 await click('account-local');
 if(document.querySelector('.ordax-first-run')?.dataset.firstRunStep!=='security')throw Error('Missing native security step');
 document.querySelector('[data-security-method="password"]').click();
 await delay();
 const nativeMethodPasswordSelected=()=>document.querySelector('[data-security-method="password"]')?.getAttribute('aria-pressed')==='true'
  && document.querySelector('[data-security-method="pin"]')?.getAttribute('aria-pressed')==='false'
  && secretField()?.placeholder==='Mínimo de 6 caracteres'
  && confirmField()?.placeholder==='Repita a senha';
 if(!nativeMethodPasswordSelected())throw Error('Password method was not selected');
 await click('back');
 if(document.querySelector('.ordax-first-run')?.dataset.firstRunStep!=='account')throw Error('Back from native security must return to account');
 await click('account-local');
 checks.nativePasswordMethodSurvivesBackAndForth=document.querySelector('.ordax-first-run')?.dataset.firstRunStep==='security'
  && nativeMethodPasswordSelected();
 typeSecret(secretField(),'senha-forte-1');
 typeSecret(confirmField(),'senha-forte-1');
 await click('next');
 checks.nativeMethodRoundTripCompletes=document.querySelector('.ordax-first-run')?.dataset.firstRunStep==='spaces'
  && nativeMethodFixture.localSessionConfigureCalls===1 && nativeMethodFixture.localSessionConfigured===true;
 nativeMethodWizard.destroy();

 // AK7 (lane2-107-reaudit): after configuring a PIN and advancing to
 // spaces, going back to security must show the configured panel — the
 // snapshot was updated by the continueSecurity verification (:1409-1414).
 // The panel is only proved by a fresh mount with localSessionStartsConfigured
 // (main) and by external publication (lane3-10), never by going back
 // after configuring in the same wizard.
 const nativeBackConfiguredFixture=await fixture({localSession:true});
 const nativeBackConfiguredWizard=mountFirstRunExperience(root,nativeBackConfiguredFixture.ports);
 await reachAccount();
 await click('account-local');
 if(document.querySelector('.ordax-first-run')?.dataset.firstRunStep!=='security')throw Error('Missing native security step');
 typeSecret(secretField(),'123456');
 typeSecret(confirmField(),'123456');
 await click('next');
 if(document.querySelector('.ordax-first-run')?.dataset.firstRunStep!=='spaces')throw Error('PIN configure must advance to spaces');
 await click('back');
 checks.nativeBackToSecurityShowsConfiguredPanel=document.querySelector('.ordax-first-run')?.dataset.firstRunStep==='security'
  && document.querySelector('.ordax-first-run-body')?.textContent.includes('Bloqueio local configurado')
  && document.querySelector('.ordax-first-run-body')?.textContent.includes('Na próxima inicialização, use seu PIN ou senha local para desbloquear o OrdaX.');
 checks.nativeBackToSecurityDisablesMethods=['pin','password','phone'].every((method)=>document.querySelector('[data-security-method="'+method+'"]')?.disabled===true)
  && document.querySelector('[data-first-run-local-session-secret]')===null
  && document.querySelector('[data-first-run-local-session-confirm]')===null;
 nativeBackConfiguredWizard.destroy();

 // AK8 (lane2-107-reaudit): in the password method the secret/confirm
 // fields were never proved to read type==='password',
 // autocomplete==='new-password' and inputMode==='' — lane2-29 proves
 // those attributes only for PIN, lane2-41 only maxLength/minLength for
 // password. The password method's initial aria-pressed==='false' was
 // also never asserted (main passwordMethodSwitchesForm only proves it
 // post-switch).
 const nativePasswordAttrFixture=await fixture({localSession:true});
 const nativePasswordAttrWizard=mountFirstRunExperience(root,nativePasswordAttrFixture.ports);
 await reachAccount();
 await click('account-local');
 if(document.querySelector('.ordax-first-run')?.dataset.firstRunStep!=='security')throw Error('Missing native security step');
 checks.nativePasswordMethodInitiallyUnpressed=document.querySelector('[data-security-method="password"]')?.getAttribute('aria-pressed')==='false'
  && document.querySelector('[data-security-method="pin"]')?.getAttribute('aria-pressed')==='true';
 document.querySelector('[data-security-method="password"]').click();
 await delay();
 checks.nativePasswordFieldAttributes=secretField()?.type==='password' && confirmField()?.type==='password'
  && secretField()?.autocomplete==='new-password' && confirmField()?.autocomplete==='new-password'
  && secretField()?.inputMode==='' && confirmField()?.inputMode==='';
 nativePasswordAttrWizard.destroy();

 // AK9 (lane2-107-reaudit): pinSetupOffered and passwordMethodSwitchesForm
 // assert aria-pressed, but no check — in any mode — ever reads
 // dataset.selected of the security method buttons (first-run.mjs:616).
 // Initial: PIN true, password/phone false; after the switch: password
 // true, PIN false.
 const nativeMethodSelectedFixture=await fixture({localSession:true});
 const nativeMethodSelectedWizard=mountFirstRunExperience(root,nativeMethodSelectedFixture.ports);
 await reachAccount();
 await click('account-local');
 if(document.querySelector('.ordax-first-run')?.dataset.firstRunStep!=='security')throw Error('Missing native security step');
 const nativeMethodSelected=(id)=>document.querySelector('[data-security-method="'+id+'"]')?.dataset.selected;
 checks.nativeMethodDataSelectedInitial=nativeMethodSelected('pin')==='true'
  && nativeMethodSelected('password')==='false' && nativeMethodSelected('phone')==='false';
 document.querySelector('[data-security-method="password"]').click();
 await delay();
 checks.nativeMethodDataSelectedAfterSwitch=nativeMethodSelected('password')==='true'
  && nativeMethodSelected('pin')==='false' && nativeMethodSelected('phone')==='false';
 nativeMethodSelectedWizard.destroy();

 // AK10 (lane2-107-reaudit): continueSecurity requires the receipt AND the
 // re-read getSnapshot() to confirm the credential. Lane3-9/41 proved the
 // unconfirmed receipt; this is the other sub-branch — the receipt claims
 // configured, but the published snapshot disagrees. It needs the
 // localSessionConfigureStaleSnapshot fixture option (lane3-149; the stock
 // fixture always publishes the configured snapshot). Native mirror of
 // lane3-149 (V6).
 const nativeStaleFixture=await fixture({localSession:true,localSessionConfigureStaleSnapshot:true});
 const nativeStaleWizard=mountFirstRunExperience(root,nativeStaleFixture.ports);
 await reachAccount();
 await click('account-local');
 if(document.querySelector('.ordax-first-run')?.dataset.firstRunStep!=='security')throw Error('Missing native security step');
 typeSecret(secretField(),'123456');
 typeSecret(confirmField(),'123456');
 await click('next');
 checks.nativeStaleSnapshotStaysOnSecurity=document.querySelector('.ordax-first-run')?.dataset.firstRunStep==='security'
  && document.querySelector('#ordax-first-run-local-feedback')?.textContent.includes('Não foi possível criar a credencial local. Nenhuma senha foi salva no First Run.')
  && nativeStaleFixture.localSessionConfigureCalls===1
  && nativeStaleFixture.localSessionLastReceipt?.credentialConfigured===true
  && nativeStaleFixture.localSessionConfigured===false;
 nativeStaleWizard.destroy();
 const nativeStaleFreshFixture=await fixture({localSession:true});
 const nativeStaleFreshWizard=mountFirstRunExperience(root,nativeStaleFreshFixture.ports);
 await reachAccount();
 await click('account-local');
 typeSecret(secretField(),'123456');
 typeSecret(confirmField(),'123456');
 await click('next');
 checks.nativeStaleSnapshotFreshFixtureCompletes=document.querySelector('.ordax-first-run')?.dataset.firstRunStep==='spaces'
  && nativeStaleFreshFixture.localSessionConfigureCalls===1 && nativeStaleFreshFixture.localSessionConfigured===true;
 nativeStaleFreshWizard.destroy();

 // Focus was never asserted: Tab must stay inside the modal dialog,
 // navigation must land focus on the step title, and a PIN mismatch
 // must focus the confirm field (the invalid-PIN branch already proves
 // the secret field gets focus instead).
 const focusFixture=await fixture();
 const focusWizard=mountFirstRunExperience(root,focusFixture.ports);
 await delay();
 const focusOverlay=document.querySelector('.ordax-first-run');
 const focusTabbables=[...focusOverlay.querySelectorAll('a[href], button, input, select, textarea, summary, [tabindex]')]
  .filter((node)=>node.tabIndex>=0 && !node.disabled && !node.closest('[hidden], [inert]') && node.getClientRects().length>0);
 const focusFirstTabbable=focusTabbables[0];
 const focusLastTabbable=focusTabbables[focusTabbables.length-1];
 focusLastTabbable.focus();
 focusLastTabbable.dispatchEvent(new KeyboardEvent('keydown',{key:'Tab',bubbles:true}));
 checks.tabWrapsToFirstControl=focusTabbables.length>=3
  && focusFirstTabbable?.dataset.firstRunLocale!==undefined
  && focusLastTabbable===get('next')
  && document.activeElement===focusFirstTabbable;
 focusFirstTabbable.focus();
 focusFirstTabbable.dispatchEvent(new KeyboardEvent('keydown',{key:'Tab',shiftKey:true,bubbles:true}));
 checks.shiftTabWrapsToLastControl=document.activeElement===focusLastTabbable;
 await click('next');
 checks.navigationFocusesStepTitle=document.activeElement?.id==='ordax-first-run-title'
  && document.querySelector('.ordax-first-run')?.dataset.firstRunStep==='network';
 focusWizard.destroy();

 const mismatchFocusFixture=await fixture({localSession:true});
 const mismatchFocusWizard=mountFirstRunExperience(root,mismatchFocusFixture.ports);
 await reachAccount();
 await click('account-local');
 typeSecret(secretField(),'123456');
 typeSecret(confirmField(),'654321');
 await click('next');
 checks.pinMismatchFocusesConfirm=document.querySelector('.ordax-first-run')?.dataset.firstRunStep==='security'
  && document.activeElement===confirmField() && mismatchFocusFixture.localSessionConfigureCalls===0;
 mismatchFocusWizard.destroy();

 // AQ5 (lane2-143): the primary reads "Continuar" on security and aura
 // in pt-BR. render() (first-run.mjs:1202-1211) labels the primary
 // "Criar N Espaços" on spaces, "Salvando…"/"Entrar no OrdaX" on ready,
 // "Começar" on welcome and "Continuar offline" on network without an
 // SSID; every other step falls through to "Continuar". The en-US
 // security primary is proved by englishSecurityPrimaryReadsContinue;
 // the pt-BR labels on security and aura were never asserted.
 const aq148Walk=await fixture();
 yield {...checks};
 const aq148Wizard=mountFirstRunExperience(root,aq148Walk.ports);
 await reachAccount();
 await click('account-local');
 checks.nativeSecurityPrimaryReadsContinue=document.querySelector('.ordax-first-run')?.dataset.firstRunStep==='security'
  && get('next')?.textContent.trim()==='Continuar';
 await click('next');
 await click('next');
 checks.nativeAuraPrimaryReadsContinue=document.querySelector('.ordax-first-run')?.dataset.firstRunStep==='aura'
  && get('next')?.textContent.trim()==='Continuar';
 aq148Wizard.destroy();

 // The USB strong-password note only exists when productMode is 'usb'
 // (the mount default). Desktop proves its absence (lane3-32); its
 // presence here was never read. The Desktop-only help must be absent
 // in the same mount, pinning the mode branch both ways.
 const usbNoteFixture=await fixture({localSession:true});
 const usbNoteWizard=mountFirstRunExperience(root,usbNoteFixture.ports);
 await reachAccount();
 await click('account-local');
 if(document.querySelector('.ordax-first-run')?.dataset.firstRunStep!=='security')throw Error('Missing security step');
 const usbSecurityNotes=[...document.querySelectorAll('.ordax-first-run-security-panel .ordax-first-run-note')].map((note)=>note.textContent);
 checks.usbSecurityNoteReadsStrongPassword=usbSecurityNotes.includes('Para manter a Conta OrdaX conectada após reiniciar o USB, use uma senha local forte com pelo menos 16 caracteres. PIN curto desbloqueia apenas a tela.');
 checks.usbSecurityNoteHasNoDesktopHelp=!document.querySelector('.ordax-first-run-body')?.textContent.includes('Opcional: configure a proteção agora ou depois em Ajustes.');
 usbNoteWizard.destroy();

 // The security step renders a guidance note per method, but the smoke
 // only ever read the validation feedback node: the PIN note and the
 // password note themselves were never read. The plain mount defaults
 // to productMode 'usb', so it renders a third note (the 16-character
 // USB note, itself covered by lane2-33/lane2-60); 'native-disk' renders
 // only the method note and the empty-fields note.
 const securityNotesFixture=await fixture({localSession:true});
 const securityNotesWizard=mountFirstRunExperience(root,securityNotesFixture.ports);
 await reachAccount();
 await click('account-local');
 if(document.querySelector('.ordax-first-run')?.dataset.firstRunStep!=='security')throw Error('Missing security notes step');
 const securityNotes=()=>[...document.querySelectorAll('.ordax-first-run-note')].map((note)=>note.textContent.trim());
 checks.securityNotesReadPinNote=securityNotes().length===3
  && securityNotes()[0]==='Use 6 dígitos e repita exatamente o mesmo PIN.'
  && securityNotes()[1]==='Para manter a Conta OrdaX conectada após reiniciar o USB, use uma senha local forte com pelo menos 16 caracteres. PIN curto desbloqueia apenas a tela.'
  && securityNotes()[2]==='Deixe os dois campos vazios para continuar sem bloqueio autenticado. Você poderá configurar depois em Ajustes.';
 document.querySelector('[data-security-method="password"]').click();
 await delay();
 checks.securityNotesReadPasswordNote=securityNotes().length===3
  && securityNotes()[0]==='Use pelo menos 6 caracteres e repita exatamente a mesma senha.'
  && securityNotes()[1]==='Para manter a Conta OrdaX conectada após reiniciar o USB, use uma senha local forte com pelo menos 16 caracteres. PIN curto desbloqueia apenas a tela.'
  && securityNotes()[2]==='Deixe os dois campos vazios para continuar sem bloqueio autenticado. Você poderá configurar depois em Ajustes.';
 securityNotesWizard.destroy();

 // The same two method notes in 'native-disk' mode: no USB note, so
 // exactly two notes — the method note and the empty-fields note.
 const nativeDiskNotesFixture=await fixture({localSession:true});
 const nativeDiskNotesWizard=mountFirstRunExperience(root,{...nativeDiskNotesFixture.ports,productMode:'native-disk'});
 await reachAccount();
 await click('account-local');
 if(document.querySelector('.ordax-first-run')?.dataset.firstRunStep!=='security')throw Error('Missing native-disk security notes step');
 checks.securityNotesNativeDiskReadsPinNote=securityNotes().length===2
  && securityNotes()[0]==='Use 6 dígitos e repita exatamente o mesmo PIN.'
  && securityNotes()[1]==='Deixe os dois campos vazios para continuar sem bloqueio autenticado. Você poderá configurar depois em Ajustes.';
 nativeDiskNotesWizard.destroy();

 // The mount subscribes to the local-session snapshot and re-renders
 // the security step on every notification. No scenario ever changed
 // the snapshot from outside the wizard — only through its own form.
 const subscribeFixture=await fixture({localSession:true});
 const subscribeWizard=mountFirstRunExperience(root,subscribeFixture.ports);
 await reachAccount();
 await click('account-local');
 if(document.querySelector('.ordax-first-run')?.dataset.firstRunStep!=='security')throw Error('Missing security step');
 await subscribeFixture.ports.localSession.configureCredential('123456');
 await delay();
 checks.subscribeExternalConfigureShowsPanel=document.querySelector('.ordax-first-run-body')?.textContent.includes('Bloqueio local configurado')
  && secretField()===null
  && document.querySelector('[data-security-method="pin"]')?.disabled===true;
 await click('next');
 checks.subscribeExternalConfigureAdvances=document.querySelector('.ordax-first-run')?.dataset.firstRunStep==='spaces'
  && subscribeFixture.localSessionConfigureCalls===1 && subscribeFixture.localSessionConfigured===true;
 subscribeWizard.destroy();

 // The other direction: starting configured, an external removal must
 // bring the form back instead of leaving a stale configured panel.
 const removeFixture=await fixture({localSession:true});
 await removeFixture.ports.localSession.configureCredential('123456');
 const removeWizard=mountFirstRunExperience(root,removeFixture.ports);
 await reachAccount();
 await click('account-local');
 if(document.querySelector('.ordax-first-run')?.dataset.firstRunStep!=='security')throw Error('Missing security step');
 checks.subscribeConfiguredMountShowsPanel=document.querySelector('.ordax-first-run-body')?.textContent.includes('Bloqueio local configurado')
  && secretField()===null;
 await removeFixture.ports.localSession.removeCredential();
 await delay();
 checks.subscribeRemoveShowsForm=document.querySelector('.ordax-first-run')?.dataset.firstRunStep==='security'
  && secretField()!==null
  && !document.querySelector('.ordax-first-run-body')?.textContent.includes('Bloqueio local configurado')
  && removeFixture.writes.length===0;
 removeWizard.destroy();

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
 // The security notes render without a per-mode branch (except the USB
 // strong-password note, which only exists when productMode is 'usb'),
 // and the phone method is disabled by construction in both modes.
 const desktopSecurityBody=document.querySelector('.ordax-first-run-body')?.textContent ?? '';
 checks.desktopSecurityNotesShown=desktopSecurityBody.includes('Use 6 dígitos e repita exatamente o mesmo PIN.')
  && desktopSecurityBody.includes('Deixe os dois campos vazios para continuar sem bloqueio autenticado.')
  && !desktopSecurityBody.includes('pelo menos 16 caracteres');
 const desktopPhoneMethod=document.querySelector('[data-security-method="phone"]');
 checks.desktopPhoneMethodDisabled=desktopPhoneMethod?.disabled===true
  && desktopPhoneMethod.getAttribute('aria-label')==='Celular, indisponível nesta versão'
  && document.querySelector('[data-security-method="pin"]')?.disabled===false
  && document.querySelector('[data-security-method="password"]')?.disabled===false;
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
 // The space card titles were never read on Desktop: the ready tiles prove
 // only the four default spaces, and the descriptions are proved only in
 // the native gallery (lane2-30). Read the five titles in DOM order.
 checks.desktopSpaceCardTitlesReadInDomOrder=[...document.querySelectorAll('.ordax-first-run-space-card strong')].map((title)=>title.textContent.trim()).join(',')==='Trabalho,Pessoal,Criação,Estudo,Família';
 const desktopSpaceCount=()=>document.querySelector('.ordax-first-run-spaces-count')?.textContent.trim()??'';
 const desktopStudyCard=()=>document.querySelector('[data-space-id="study"]');
 if(!desktopStudyCard())throw Error('Missing desktop study space card');
 checks.desktopSpacesPrimaryReadsCreateThreeSpaces=get('next')?.textContent.trim()==='Criar 3 Espaços';
 desktopStudyCard().click();await delay();
 checks.desktopSpacesTogglesCount=desktopSpaceCount()==='4 escolhidos'
  && desktopStudyCard()?.getAttribute('aria-pressed')==='true';
 // The voice/describe control is disabled by design in Desktop too: it
 // must stay visibly unavailable on the spaces step, with the help text.
 checks.desktopVoiceButtonDisabledByDesign=get('spaces-describe')!==null
  && get('spaces-describe').disabled
  && get('spaces-describe').title==='Entrada por voz ainda não está disponível';
 checks.desktopVoiceHelpTextVisible=document.querySelector('.ordax-first-run-spaces-prompt p')?.textContent.trim()==='Prefere descrever? A entrada por voz ainda não está disponível nesta jornada.';
 checks.desktopSpacesPrimaryReadsCreateFourSpaces=get('next')?.textContent.trim()==='Criar 4 Espaços';
 await click('next');await click('next');
 if(document.querySelector('.ordax-first-run')?.dataset.firstRunStep!=='ready')throw Error('Desktop spaces must lead to final review through aura');
 checks.desktopSpacesReachesReceipt=receiptValue('Espaços')==='4 sugestões escolhidas; ainda não criadas'
  && [...document.querySelectorAll('.ordax-first-run-ready-space')].map((tile)=>tile.textContent.trim()).join(',')==='Trabalho,Pessoal,Criação,Estudo';
 await click('finish');
 checks.desktopSpacesCompletesWithFour=desktopSpaces.state.completed && desktopSpaces.writes.length===1;

 // P3: the native space-marker proof (lane2-82) never read the marker on
 // Desktop. Same mount, Desktop mode: account-local, then security ->
 // spaces. No mode branch on the marker (first-run.mjs:958-959).
 const desktopMarkerFixture=await fixture();
 const desktopMarkerWizard=mountFirstRunExperience(root,{...desktopMarkerFixture.ports,productMode:'desktop'});
 await click('next');
 await click('account-local');
 await click('next');
 if(document.querySelector('.ordax-first-run')?.dataset.firstRunStep!=='spaces')throw Error('Missing desktop spaces step');
 const desktopSpaceMarker=(card)=>card?.querySelector('.ordax-first-run-space-marker');
 checks.desktopSpaceMarkerShowsCheckOnSelected=desktopSpaceMarker(document.querySelector('[data-space-id="work"]'))?.textContent==='✓'
  && desktopSpaceMarker(document.querySelector('[data-space-id="work"]'))?.getAttribute('aria-hidden')==='true'
  && desktopSpaceMarker(desktopStudyCard())?.textContent==='';
 desktopStudyCard().click();await delay();
 checks.desktopSpaceMarkerShowsCheckAfterSelecting=desktopSpaceMarker(desktopStudyCard())?.textContent==='✓'
  && desktopSpaceMarker(desktopStudyCard())?.getAttribute('aria-hidden')==='true'
  && desktopSpaceMarker(document.querySelector('[data-space-id="family"]'))?.textContent==='';
 desktopMarkerWizard.destroy();

 // T4: the native space-card check (lane2-38) reads aria-pressed only on
 // the native mount. On Desktop the titles (lane3-100) and the "✓" marker
 // (lane3-114) are proved, but data-selected/aria-pressed of a card were
 // never read there. Same walk as the desktopSpaces block above, fresh
 // mount, reusing desktopStudyCard() (declared before this block, no TDZ).
 const desktopSelectedPressed=await fixture();
 const desktopSelectedPressedWizard=mountFirstRunExperience(root,{...desktopSelectedPressed.ports,productMode:'desktop'});
 await click('next');
 await click('account-local');
 await click('next');
 if(document.querySelector('.ordax-first-run')?.dataset.firstRunStep!=='spaces')throw Error('Missing desktop spaces step');
 const desktopWorkCard=()=>document.querySelector('[data-space-id="work"]');
 checks.desktopSpaceCardsSelectedPressedByDefault=desktopWorkCard()?.dataset.selected==='true'
  && desktopWorkCard()?.getAttribute('aria-pressed')==='true'
  && desktopStudyCard()?.dataset.selected==='false'
  && desktopStudyCard()?.getAttribute('aria-pressed')==='false';
 desktopStudyCard().click();await delay();
 checks.desktopSpaceCardsSelectedPressedAfterToggle=desktopStudyCard()?.dataset.selected==='true'
  && desktopStudyCard()?.getAttribute('aria-pressed')==='true';
 desktopSelectedPressedWizard.destroy();

 // W1: the native terms-acceptance proof (lane2-105, AJ4) reads
 // checkbox.required only on the native mount. On Desktop the version,
 // sections and aria-describedby are proved (lane3-29, lane3-113), but the
 // required attribute itself was never read there. Same walk as the
 // desktopSpaces block above, fresh mount.
 const desktopTermsRequired=await fixture();
 const desktopTermsRequiredWizard=mountFirstRunExperience(root,{...desktopTermsRequired.ports,productMode:'desktop'});
 await click('next');
 await click('account-local');
 await click('next');
 await click('next');
 await click('next');
 if(document.querySelector('.ordax-first-run')?.dataset.firstRunStep!=='ready')throw Error('Desktop terms must lead to final review');
 checks.desktopTermsAcceptanceCheckboxIsOptional=document.querySelector('[data-first-run-system-terms-acceptance]')?.required===false
  && get('finish')?.disabled===false;
 desktopTermsRequiredWizard.destroy();

 // W2: the terms lock was only proved in one direction on Desktop
 // (lane3-29: checking enables finish). The terms branch of onChange
 // sets systemTermsAccepted from the checkbox and re-renders, so
 // unchecking must disable finish again — no mode proved the way back.
 const desktopW2TermsFixture=await fixture();
 const desktopW2TermsWizard=mountFirstRunExperience(root,{...desktopW2TermsFixture.ports,productMode:'desktop'});
 await click('next');
 await click('account-local');
 await click('next');await click('next');await click('next');
 if(document.querySelector('.ordax-first-run')?.dataset.firstRunStep!=='ready')throw Error('Desktop terms uncheck must lead to final review');
 const desktopW2TermsConsent=document.querySelector('[data-first-run-system-terms-acceptance]');
 if(!desktopW2TermsConsent)throw Error('Missing desktop system terms acceptance');
 desktopW2TermsConsent.checked=true;
 desktopW2TermsConsent.dispatchEvent(new Event('change',{bubbles:true}));
 await delay();
 checks.desktopTermsAcceptanceCheckEnablesFinish=get('finish')!==null && get('finish').disabled===false;
 const desktopW2TermsConsentRechecked=document.querySelector('[data-first-run-system-terms-acceptance]');
 if(!desktopW2TermsConsentRechecked)throw Error('Missing desktop system terms acceptance after check');
 desktopW2TermsConsentRechecked.checked=false;
 desktopW2TermsConsentRechecked.dispatchEvent(new Event('change',{bubbles:true}));
 await delay();
 checks.desktopTermsAcceptanceUncheckKeepsFinishEnabled=get('finish')!==null && get('finish').disabled===false
  && document.querySelector('[data-first-run-system-terms-acceptance]')?.checked===false;
 desktopW2TermsWizard.destroy();

 // W3: render() appends the footer in a different place per step, and
 // the native AG3 proof (lane2-98) only asserts the parent on the
 // native mount. On ready the footer is appended as card.append(body,
 // footer) (first-run.mjs:1226-1231), so on Desktop its parent must be
 // the card itself.
 yield {...checks};
 const desktopW3FooterFixture=await fixture();
 const desktopW3FooterWizard=mountFirstRunExperience(root,{...desktopW3FooterFixture.ports,productMode:'desktop'});
 await click('next');
 await click('account-local');
 await click('next');await click('next');await click('next');
 if(document.querySelector('.ordax-first-run')?.dataset.firstRunStep!=='ready')throw Error('Desktop footer parent must be read on ready');
 const desktopW3FooterParent=()=>document.querySelector('.ordax-first-run-footer')?.parentElement;
 checks.desktopFooterParentIsReadyCard=document.querySelector('.ordax-first-run')?.dataset.firstRunStep==='ready'
  && desktopW3FooterParent()?.classList.contains('ordax-first-run-card')===true;
 desktopW3FooterWizard.destroy();

 // W4: the terms document renders 3 sections (h2 + p) from
 // SYSTEM_TERMS_DOCUMENT.sections. The native proof (lane2-81,
 // termsDocumentSectionTexts) reads the paragraph texts, but on Desktop
 // lane3-29 only proves the titles, the version and the acceptance
 // label — the paragraph texts were never read there.
 const desktopW4TermsFixture=await fixture();
 const desktopW4TermsWizard=mountFirstRunExperience(root,{...desktopW4TermsFixture.ports,productMode:'desktop'});
 await click('next');
 await click('account-local');
 await click('next');await click('next');await click('next');
 if(document.querySelector('.ordax-first-run')?.dataset.firstRunStep!=='ready')throw Error('Desktop terms sections must be read on ready');
 checks.desktopTermsDocumentSectionTexts=
  [...document.querySelectorAll('.ordax-first-run-terms-document h2 + p')].map((item)=>item.textContent).join('|')==='Os Termos de Uso do OrdaX OS ainda estão sendo elaborados. Este texto provisório permite avaliar o fluxo de primeiro uso e será substituído pela versão definitiva.|Este aceite se refere ao OrdaX OS neste dispositivo e é separado dos documentos da Conta OrdaX. Você pode usar o sistema com ou sem conta.|As opções de Memória, privacidade e permissões continuam disponíveis em Ajustes e nos recursos correspondentes. Marcar esta caixa não altera essas opções nem ativa sincronização ou serviços pagos.';
 desktopW4TermsWizard.destroy();

 // W5: the onChange of the acceptance checkbox re-renders the step
 // (first-run.mjs:1833-1836), and the reading state is restored by
 // captureFirstRunReadingState / restoreFirstRunReadingState when
 // sameStep (:1150-1157). The native AG1 proof (lane2-96,
 // readingStateKeepsTermsDocumentOpen) opens the terms <details> and
 // verifies it stays open after the checkbox triggers a re-render, but
 // no patch ever read .open of the terms document on Desktop.
 const desktopW5TermsFixture=await fixture();
 const desktopW5TermsWizard=mountFirstRunExperience(root,{...desktopW5TermsFixture.ports,productMode:'desktop'});
 await click('next');
 await click('account-local');
 await click('next');await click('next');await click('next');
 if(document.querySelector('.ordax-first-run')?.dataset.firstRunStep!=='ready')throw Error('Desktop terms disclosure must be read on ready');
 const desktopW5TermsDocument=()=>document.querySelector('.ordax-first-run-terms-document');
 if(!desktopW5TermsDocument())throw Error('Missing desktop terms document');
 desktopW5TermsDocument().open=true;
 document.querySelector('[data-first-run-system-terms-acceptance]').click();
 await delay();
 checks.desktopReadingStateKeepsTermsDocumentOpen=desktopW5TermsDocument()?.open===true
  && document.querySelector('[data-first-run-system-terms-acceptance]')?.checked===true;
 desktopW5TermsWizard.destroy();

 // W6: the ready <dl> renders its rows in a fixed order (Idioma, Fuso,
 // Bloqueio, Conta, Espaços, Aura, Execução on Desktop, without the
 // name step — first-run.mjs:1054-1068). Every row is read by value via
 // receiptValue(term), but no check in any mode ever asserted the
 // order of the <dt> elements. Order is part of the receipt's visual
 // contract; same structural class as W3.
 const desktopW6ReceiptFixture=await fixture();
 const desktopW6ReceiptWizard=mountFirstRunExperience(root,{...desktopW6ReceiptFixture.ports,productMode:'desktop'});
 await click('next');
 await click('account-local');
 await click('next');await click('next');await click('next');
 if(document.querySelector('.ordax-first-run')?.dataset.firstRunStep!=='ready')throw Error('Desktop receipt order must be read on ready');
 checks.desktopReceiptRowOrder=document.querySelector('.ordax-first-run')?.dataset.firstRunStep==='ready'
  && [...document.querySelectorAll('.ordax-first-run-summary dt')].map((term)=>term.textContent.trim()).join(',')==='Idioma,Fuso,Bloqueio,Conta,Espaços,Aura,Execução';
 desktopW6ReceiptWizard.destroy();

 // X1: the footer parent on spaces was never asserted in any mode: the AG3
 // (lane2-98) and W3 (lane3-153) proofs cover welcome/network/ready only,
 // and the spaces footer falls in the render() else branch (card.append).
 const desktopSpacesFooterFixture=await fixture();
 const desktopSpacesFooterWizard=mountFirstRunExperience(root,{...desktopSpacesFooterFixture.ports,productMode:'desktop'});
 await click('next');
 await click('account-local');
 await click('next');
 if(document.querySelector('.ordax-first-run')?.dataset.firstRunStep!=='spaces')throw Error('Missing desktop spaces step');
 checks.desktopFooterParentIsSpacesCard=document.querySelector('.ordax-first-run-footer')?.parentElement?.classList.contains('ordax-first-run-card')===true;
 desktopSpacesFooterWizard.destroy();

 // X2: the five space card descriptions were never read on Desktop
 // (native mirror: lane2-30 staticCopySpaceDescriptions). Titles are
 // proved in DOM order (lane3-100); the descriptions share the same
 // render path with no per-mode branch (first-run.mjs:943-950).
 const desktopX2Fixture=await fixture();
 const desktopX2Wizard=mountFirstRunExperience(root,{...desktopX2Fixture.ports,productMode:'desktop'});
 await click('next');
 await click('account-local');
 await click('next');
 if(document.querySelector('.ordax-first-run')?.dataset.firstRunStep!=='spaces')throw Error('Missing desktop spaces step');
 checks.desktopSpaceCardDescriptions=[...document.querySelectorAll('.ordax-first-run-space-card span:not(.ordax-first-run-space-marker)')].map((item)=>item.textContent.trim()).join('|')==='Clientes, projetos e o Forge.|Fotos, música e a casa.|Design, fotografia e som.|Cursos, leituras e anotações.|Compartilhado com quem você convidar.';
 desktopX2Wizard.destroy();

 // X3: the spaces hero detail was never read on Desktop. The eyebrow and
 // title are proved by lane3-131 (desktopHeroSpaces) and the native
 // detail by lane2-46 (staticCopyHeroSpaces); lane3-62 proves details
 // only for account/security/ready, not spaces (first-run.mjs:935-936).
 const desktopX3Fixture=await fixture();
 const desktopX3Wizard=mountFirstRunExperience(root,{...desktopX3Fixture.ports,productMode:'desktop'});
 await click('next');
 await click('account-local');
 await click('next');
 if(document.querySelector('.ordax-first-run')?.dataset.firstRunStep!=='spaces')throw Error('Missing desktop spaces step');
 const desktopX3HeroDetail=()=>document.querySelector('.ordax-first-run-header p')?.textContent.trim()??'';
 checks.desktopSpacesHeroDetail=desktopX3HeroDetail()==='Cada escolha vira um Espaço, com seus apps, arquivos e memória da Aura separados.';
 desktopX3Wizard.destroy();

 // X4: extension of the T4 (lane3-133) proof, which reads only Trabalho
 // and Estudo by default. Pessoal and Criação (selected by default) and
 // Família (not selected) were never read on Desktop
 // (first-run.mjs:189, 955-956).
 const desktopX4Fixture=await fixture();
 const desktopX4Wizard=mountFirstRunExperience(root,{...desktopX4Fixture.ports,productMode:'desktop'});
 await click('next');
 await click('account-local');
 await click('next');
 if(document.querySelector('.ordax-first-run')?.dataset.firstRunStep!=='spaces')throw Error('Missing desktop spaces step');
 const desktopX4Card=(id)=>document.querySelector('[data-space-id="'+id+'"]');
 const desktopX4SelectedPressed=(id,selected)=>desktopX4Card(id)?.dataset.selected===String(selected)
  && desktopX4Card(id)?.getAttribute('aria-pressed')===String(selected);
 checks.desktopSpaceCardsSelectedPressedRemainingSelected=desktopX4SelectedPressed('personal',true)
  && desktopX4SelectedPressed('creation',true);
 checks.desktopSpaceCardsSelectedPressedFamilyUnselected=desktopX4SelectedPressed('family',false);
 desktopX4Wizard.destroy();

 // X5: the default counter "3 escolhidos" was never read on Desktop in
 // pt-BR (native: main spaceSelectionStartsWithThree; Desktop: the
 // element is read only in en-US and with 0/4 after toggles —
 // first-run.mjs:940).
 const desktopX5Fixture=await fixture();
 const desktopX5Wizard=mountFirstRunExperience(root,{...desktopX5Fixture.ports,productMode:'desktop'});
 await click('next');
 await click('account-local');
 await click('next');
 if(document.querySelector('.ordax-first-run')?.dataset.firstRunStep!=='spaces')throw Error('Missing desktop spaces step');
 const desktopX5Count=()=>document.querySelector('.ordax-first-run-spaces-count')?.textContent.trim()??'';
 checks.desktopSpacesCountStartsWithThree=desktopX5Count()==='3 escolhidos';
 desktopX5Wizard.destroy();

 // X6: five selected spaces were never read on Desktop (the native
 // mirror is lane2-119; the Desktop maximum proved is 4 —
 // desktopSpacesCompletesWithFour). Same code path as the 4-toggle;
 // only input coverage (first-run.mjs:1203-1204, 1061, 1077).
 const desktopX6Fixture=await fixture();
 const desktopX6Wizard=mountFirstRunExperience(root,{...desktopX6Fixture.ports,productMode:'desktop'});
 await click('next');
 await click('account-local');
 await click('next');
 if(document.querySelector('.ordax-first-run')?.dataset.firstRunStep!=='spaces')throw Error('Missing desktop spaces step');
 const desktopX6Count=()=>document.querySelector('.ordax-first-run-spaces-count')?.textContent.trim()??'';
 const desktopX6Card=(id)=>document.querySelector('[data-space-id="'+id+'"]');
 const desktopX6Next=()=>get('next')?.textContent.trim()??'';
 if(!desktopX6Card('family'))throw Error('Missing desktop family space card');
 desktopX6Card('study').click();await delay();
 desktopX6Card('family').click();await delay();
 checks.desktopSpacesSelectAllFiveReadsCountAndPrimary=desktopX6Count()==='5 escolhidos'
  && desktopX6Next()==='Criar 5 Espaços'
  && desktopX6Card('study')?.getAttribute('aria-pressed')==='true'
  && desktopX6Card('family')?.getAttribute('aria-pressed')==='true';
 await click('next');await click('next');
 if(document.querySelector('.ordax-first-run')?.dataset.firstRunStep!=='ready')throw Error('Desktop spaces must lead to final review through aura');
 const desktopX6Term=[...document.querySelectorAll('.ordax-first-run-summary dt')].find((term)=>term.textContent.trim()==='Espaços');
 checks.desktopSpacesSelectAllFiveReadsReceipt=desktopX6Term?.nextElementSibling?.textContent.trim()==='5 sugestões escolhidas; ainda não criadas'
  && [...document.querySelectorAll('.ordax-first-run-ready-space')].map((tile)=>tile.textContent.trim()).join(',')==='Trabalho,Pessoal,Criação,Estudo,Família';
 await click('finish');
 checks.desktopSpacesSelectAllFiveCompletes=desktopX6Fixture.state.completed && desktopX6Fixture.writes.length===1;

 // Typing after a validation error clears the feedback, and switching
 // methods keeps the typed draft — both were only proved in native/USB
 // mode (lane3-12, items 22 and 23). The Desktop security step shares
 // the same input handler and the same shared draft.
 const desktopDraftFixture=await fixture({localSession:true});
 const desktopDraftWizard=mountFirstRunExperience(root,{...desktopDraftFixture.ports,productMode:'desktop'});
 await click('next');
 await click('account-local');
 if(document.querySelector('.ordax-first-run')?.dataset.firstRunStep!=='security')throw Error('Missing desktop security step');
 typeSecret(secretField(),'123456');
 typeSecret(confirmField(),'654321');
 await click('next');
 if(!document.querySelector('#ordax-first-run-local-feedback')?.textContent.includes('Use exatamente 6 dígitos e repita o mesmo PIN.'))throw Error('Missing desktop mismatch feedback');
 typeSecret(secretField(),'1234567');
 checks.desktopTypingClearsValidationFeedback=document.querySelector('.ordax-first-run')?.dataset.firstRunStep==='security'
  && document.querySelector('#ordax-first-run-local-feedback')===null
  && secretField()?.getAttribute('aria-invalid')===null;
 typeSecret(secretField(),'123');
 document.querySelector('[data-security-method="password"]').click();
 await delay();
 checks.desktopMethodSwitchPreservesDraft=document.querySelector('.ordax-first-run')?.dataset.firstRunStep==='security'
  && secretField()?.value==='123' && secretField()?.placeholder==='Mínimo de 6 caracteres'
  && document.querySelector('[data-security-method="pin"]')?.getAttribute('aria-pressed')==='false';
 checks.desktopMethodSwitchShowsPasswordForm=document.querySelector('[data-security-method="password"]')?.getAttribute('aria-pressed')==='true'
  && confirmField()?.placeholder==='Repita a senha';
 desktopDraftWizard.destroy();

 const offline=await fixture();
 const first=mountFirstRunExperience(root,offline.ports);
 checks.offlineWizardShown=first.shown===true && !!document.querySelector('.ordax-first-run');
 checks.rootHiddenWhileMounted=root.getAttribute('aria-hidden')==='true';
 checks.sevenStepNativeJourney=document.querySelectorAll('.ordax-first-run-steps li').length===7;
 checks.modalAccessibility=document.querySelector('.ordax-first-run')?.getAttribute('aria-modal')==='true';
 await reachAccount();await finishLocal();
 checks.offlineReceipt=offline.state.completed && offline.state.accountMode==='local-only';
 checks.osTermsReceipt=offline.state.systemTerms?.accepted===true && offline.state.systemTerms?.status==='draft';
 checks.finishReceiptPersistsTermsIdentity=offline.state.systemTerms?.documentId==='ordax-os-terms' && offline.state.systemTerms?.version==='draft-2026-10-20' && offline.state.systemTerms?.status==='draft' && offline.state.systemTerms?.accepted===true;
 checks.finishReceiptTermsKeysAreExact=Object.keys(offline.state.systemTerms||{}).sort().join(',')==='accepted,documentId,status,version';
 checks.onlyClosesAfterSave=offline.writes.length===1 && !document.querySelector('.ordax-first-run');
 checks.regionalPreference=offline.prefs['regional.locale']==='pt-BR';
 checks.setupDoesNotChangeMemory=!Object.prototype.hasOwnProperty.call(offline.prefs,'memory.auto-capture');
 checks.restoredRoot=root.inert===false && root.getAttribute('aria-hidden')===null;
 checks.noOobeReplay=mountFirstRunExperience(root,{...offline.ports,
  stateStore:await offline.freshStateStore()}).shown===false;
 checks.adapterTransportRoundTrip=offline.reads===2 && offline.posts===1;

 // Native terms acceptance must survive the ready round trip: accept on a
 // fresh ready, go back to aura and forward again — the checkbox stays
 // checked, finish stays enabled, and the survived acceptance completes.
 const termsRoundTripFixture=await fixture();
 yield {...checks};
 mountFirstRunExperience(root,termsRoundTripFixture.ports);
 const termsRoundTripConsent=()=>document.querySelector('[data-first-run-system-terms-acceptance]');
 await reachAccount();
 await click('account-local');
 await click('next');await click('next');await click('next');
 if(document.querySelector('.ordax-first-run')?.dataset.firstRunStep!=='ready')throw Error('Missing ready step');
 termsRoundTripConsent().checked=true;
 termsRoundTripConsent().dispatchEvent(new Event('change',{bubbles:true}));
 await delay();
 await click('back');
 if(document.querySelector('.ordax-first-run')?.dataset.firstRunStep!=='aura')throw Error('Back from ready must reach aura');
 await click('next');
 checks.termsAcceptanceSurvivesBackFromReady=document.querySelector('.ordax-first-run')?.dataset.firstRunStep==='ready'
  && termsRoundTripConsent()?.checked===true && get('finish')!==null && get('finish').disabled===false;
 await click('finish');
 checks.termsAcceptanceSurvivedCompletesFinish=termsRoundTripFixture.state.completed && termsRoundTripFixture.writes.length===1 && !document.querySelector('.ordax-first-run');

 const termsDescribedFixture=await fixture();
 const termsDescribedWizard=mountFirstRunExperience(root,termsDescribedFixture.ports);
 await reachAccount();
 await click('account-local');
 await click('next');await click('next');await click('next');
 if(document.querySelector('.ordax-first-run')?.dataset.firstRunStep!=='ready')throw Error('Terms check must reach ready');
 const termsDescribedConsent=document.querySelector('[data-first-run-system-terms-acceptance]');
 checks.termsAcceptanceDescribedByVersion=termsDescribedConsent?.getAttribute('aria-describedby')==='ordax-system-terms-version';
 termsDescribedWizard.destroy();

 // P2: the native terms-acceptance proof (lane2-80) never read the
 // aria-describedby wiring on Desktop. Same mount, Desktop mode:
 // account-local, then security -> spaces -> aura -> ready. No mode
 // branch on the wiring (first-run.mjs:1119).
 const desktopTermsDesc=await fixture();
 const desktopTermsDescWizard=mountFirstRunExperience(root,{...desktopTermsDesc.ports,productMode:'desktop'});
 await click('next');
 if(document.querySelector('.ordax-first-run')?.dataset.firstRunStep!=='account')throw Error('Missing desktop account step');
 await click('account-local');
 if(document.querySelector('.ordax-first-run')?.dataset.firstRunStep!=='security')throw Error('Missing desktop security step');
 await click('next');await click('next');await click('next');
 if(document.querySelector('.ordax-first-run')?.dataset.firstRunStep!=='ready')throw Error('Missing desktop ready step');
 const desktopTermsDescConsent=document.querySelector('[data-first-run-system-terms-acceptance]');
 checks.desktopTermsAcceptanceDescribedByVersion=desktopTermsDescConsent?.getAttribute('aria-describedby')==='ordax-system-terms-version';
 desktopTermsDescWizard.destroy();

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
 get('account-mode').click();
 // The toggle handler focuses the e-mail field synchronously; the
 // policy read it triggers re-renders later, so the register-direction
 // focus is read before the next tick.
 checks.accountModeToggleToRegisterFocusesEmail=document.activeElement===identityEmailField();
 await delay();
 checks.accountModeTogglesToRegister=document.querySelector('.ordax-first-run-panel-title')?.textContent==='Criar conta'
  && !!get('account-register') && get('account-register').disabled;
 get('account-mode').click();await delay();
 checks.accountModeTogglesBackToSignIn=document.querySelector('.ordax-first-run-panel-title')?.textContent==='Como deseja começar?'
  && !!get('account-sign-in');
 checks.accountModeToggleBackToSignInFocusesEmail=document.activeElement===identityEmailField();
 await click('account-sign-in');
 await delay();
 checks.signInEmptyFieldsDoNothing=document.querySelector('.ordax-first-run')?.dataset.firstRunStep==='account'
  && signInFixture.identitySignInCalls===0 && identityFeedback().includes('Confira o e-mail e a senha');
 // An invalid email format must never reach the credentials port:
 // runIdentity returns early when the identity contract validator
 // refuses it (the contract owns the credential grammar, not the
 // browser's type=email validity).
 typeIdentity(identityEmailField(),'sem-arroba');
 typeIdentity(identityPasswordField(),'senha-qualquer');
 await click('account-sign-in');
 await delay();
 checks.signInInvalidEmailFormatDoesNothing=document.querySelector('.ordax-first-run')?.dataset.firstRunStep==='account'
  && identityEmailField().validity.valid===false
  && signInFixture.identitySignInCalls===0;
 // A contract-valid Unicode address is HTML-invalid for type=email,
 // yet it MUST reach the credentials port: the contract grammar is
 // the single owner (Settings accepts the same address).
 typeIdentity(identityEmailField(),'joão@exemplo.com');
 await click('account-sign-in');
 await delay();
 checks.signInUnicodeEmailReachesCredentialsPort=document.querySelector('.ordax-first-run')?.dataset.firstRunStep==='account'
  && identityEmailField().validity.valid===false
  && signInFixture.identitySignInCalls===1;
 typeIdentity(identityEmailField(),'prova@ordax.com.br');
 typeIdentity(identityPasswordField(),'senha-errada');
 await click('account-sign-in');
 await delay();
 checks.signInWrongPasswordStaysOnAccount=document.querySelector('.ordax-first-run')?.dataset.firstRunStep==='account'
  && identityFeedback().includes('não pôde ser concluída')
  && signInFixture.identitySignInCalls===2;
 // AU1 (lane2-170): the wrong-password sign-in tone in native — the stay,
 // the message and the one call were proved (main); nobody ever read the
 // tone. A failed sign-in sets identityFeedbackTone to "attention"
 // (first-run.mjs:1529-1531). Native twin of lane3 AL5 (Desktop).
 checks.signInWrongPasswordToneIsAttention=document.querySelector('#ordax-first-run-identity-feedback')?.dataset.surfaceFeedbackTone==='attention'
  && identityFeedback().includes('não pôde ser concluída')
  && signInFixture.identitySignInCalls===2;
 typeIdentity(identityPasswordField(),'senha-certa-1');
 await click('account-sign-in');
 await delay();
 checks.signInPublishesSession=document.querySelector('.ordax-first-run-account-identity')?.textContent.includes('Proof User')
  && signInFixture.identitySignInCalls===3;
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
 // The security form proves typing clears its validation feedback, but the
 // sign-in form never proved the same: after a failed sign-in, typing in
 // either credential field must drop the feedback node and its
 // aria-describedby, without calling sign-in again.
 const typingIdentityFixture=await fixture({signedOut:true,workingCredentials:true});
 const typingIdentityWizard=mountFirstRunExperience(root,typingIdentityFixture.ports);
 await reachAccount();await delay();
 typeIdentity(identityEmailField(),'prova@ordax.com.br');
 typeIdentity(identityPasswordField(),'senha-errada');
 await click('account-sign-in');
 await delay();
 if(!document.querySelector('#ordax-first-run-identity-feedback'))throw Error('Missing identity feedback after failed sign-in');
 typeIdentity(identityPasswordField(),identityPasswordField().value+'x');
 checks.typingClearsIdentityFeedbackOnPassword=document.querySelector('#ordax-first-run-identity-feedback')===null
  && identityEmailField()?.getAttribute('aria-describedby')===null
  && identityPasswordField()?.getAttribute('aria-describedby')===null
  && document.querySelector('.ordax-first-run')?.dataset.firstRunStep==='account'
  && typingIdentityFixture.identitySignInCalls===1;
 typingIdentityWizard.destroy();

 const typingEmailFixture=await fixture({signedOut:true,workingCredentials:true});
 const typingEmailWizard=mountFirstRunExperience(root,typingEmailFixture.ports);
 await reachAccount();await delay();
 typeIdentity(identityEmailField(),'prova@ordax.com.br');
 typeIdentity(identityPasswordField(),'senha-errada');
 await click('account-sign-in');
 await delay();
 if(!document.querySelector('#ordax-first-run-identity-feedback'))throw Error('Missing identity feedback after failed sign-in');
 typeIdentity(identityEmailField(),identityEmailField().value+'x');
 checks.typingClearsIdentityFeedbackOnEmail=document.querySelector('#ordax-first-run-identity-feedback')===null
  && identityEmailField()?.getAttribute('aria-describedby')===null
  && identityPasswordField()?.getAttribute('aria-describedby')===null
  && document.querySelector('.ordax-first-run')?.dataset.firstRunStep==='account'
  && typingEmailFixture.identitySignInCalls===1;
 typingEmailWizard.destroy();


 // AU6 (lane2-170): a sign-in that resolves with an empty result stays
 // on account with the not-confirmed message and the attention tone,
 // keeping local use available (first-run.mjs:1518-1526). Native twin
 // of lane3-46 (Desktop). The empty result is a port override in this
 // block (lane2-130 pattern); the fixture option emptySignInResult
 // lives only in the deep pending stack, so no stacking here.
 const au6Fixture=await fixture({signedOut:true,workingCredentials:true});
 let au6SignInCalls=0;
 const au6Creds={...au6Fixture.ports.identityCredentials,
  async signIn(args){au6SignInCalls+=1;return {};}};
 const au6Wizard=mountFirstRunExperience(root,{...au6Fixture.ports,identityCredentials:au6Creds});
 await reachAccount();
 typeIdentity(identityEmailField(),'prova@ordax.com.br');
 typeIdentity(identityPasswordField(),'senha-certa-1');
 await click('account-sign-in');await delay();
 checks.signInEmptyResultStaysOnAccount=document.querySelector('.ordax-first-run')?.dataset.firstRunStep==='account'
  && identityFeedback().includes('A autenticação não foi confirmada')
  && au6SignInCalls===1
  && !!get('account-local') && !get('account-local').disabled;
 checks.signInEmptyResultToneIsAttention=document.querySelector('#ordax-first-run-identity-feedback')?.dataset.surfaceFeedbackTone==='attention';
 au6Wizard.destroy();

 // Switching the account form mode clears the password draft (the
 // account-mode handler zeroes identityPasswordDraft, passwordVisible,
 // registrationLegalAccepted and identityMessage); the email draft
 // survives the switch.
 const modeClearFixture=await fixture({signedOut:true,workingCredentials:true,registerAction:true});
 const modeClearFirst=mountFirstRunExperience(root,modeClearFixture.ports);
 await reachAccount();await delay();
 typeIdentity(identityEmailField(),'prova@ordax.com.br');
 typeIdentity(identityPasswordField(),'senha-parcial');
 get('account-password').click();await delay();
 const identityRevealWasOn=document.querySelector('[data-first-run-action="account-password"]')?.getAttribute('aria-pressed')==='true';
 get('account-mode').click();await delay();
 checks.accountModeSwitchClearsPasswordDraft=identityRevealWasOn
  && document.querySelector('.ordax-first-run-panel-title')?.textContent==='Criar conta'
  && identityPasswordField()!==null
  && identityPasswordField().value===''
  && document.querySelector('[data-first-run-action="account-password"]')?.getAttribute('aria-pressed')==='false';
 get('account-mode').click();await delay();
 checks.accountModeSwitchBackKeepsEmailClearsPassword=document.querySelector('.ordax-first-run-panel-title')?.textContent==='Como deseja começar?'
  && identityEmailField()?.value==='prova@ordax.com.br'
  && identityPasswordField()!==null
  && identityPasswordField().value===''
  && document.querySelector('[data-first-run-action="account-password"]')?.getAttribute('aria-pressed')==='false';
 modeClearFirst.destroy();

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

 // The account-mode toggle was only proved in native mode: on Desktop the
 // sign-in form lives inside section.ordax-first-run-sign-in, whose heading
 // must switch with the panel title, and the typed e-mail draft must
 // survive the switch.
 const desktopToggleFixture=await fixture({signedOut:true,workingCredentials:true,registerAction:true});
 const desktopToggleWizard=mountFirstRunExperience(root,{...desktopToggleFixture.ports,productMode:'desktop'});
 await click('next');await delay();
 typeIdentity(identityEmailField(),'prova@ordax.com.br');
 get('account-mode').click();await delay();
 checks.desktopAccountModeTogglesToRegister=document.querySelector('.ordax-first-run-panel-title')?.textContent==='Criar conta'
  && document.querySelector('.ordax-first-run-sign-in-heading')?.textContent==='Criar conta'
  && !!get('account-register') && get('account-register').disabled
  && get('account-mode')?.textContent==='Já tenho conta'
  && identityEmailField()?.value==='prova@ordax.com.br';
 get('account-mode').click();await delay();
 checks.desktopAccountModeTogglesBackToSignIn=document.querySelector('.ordax-first-run-panel-title')?.textContent==='Como deseja começar?'
  && document.querySelector('.ordax-first-run-sign-in-heading')?.textContent==='Entrar com a Conta OrdaX'
  && !!get('account-sign-in')
  && get('account-mode')?.textContent==='Criar conta'
  && identityEmailField()?.value==='prova@ordax.com.br';
 desktopToggleWizard.destroy();

 // The sign-in branches were only proved in native mode: on Desktop,
 // empty fields must not call sign-in (the contract validator blocks first),
 // the reveal toggle must switch the password field type, and a wrong
 // password must stay on account with feedback.
 const desktopSigninFixture=await fixture({signedOut:true,workingCredentials:true,registerAction:true});
 const desktopSigninWizard=mountFirstRunExperience(root,{...desktopSigninFixture.ports,productMode:'desktop'});
 await click('next');await delay();
 await click('account-sign-in');await delay();
 checks.desktopSignInEmptyFieldsDoNothing=document.querySelector('.ordax-first-run')?.dataset.firstRunStep==='account'
  && desktopSigninFixture.identitySignInCalls===0
  && identityEmailField()?.validity.valueMissing===true;
 get('account-password').click();await delay();
 checks.desktopSignInPasswordRevealTogglesType=identityPasswordField()?.type==='text'
  && document.querySelector('[data-first-run-action="account-password"]')?.getAttribute('aria-pressed')==='true';
 get('account-password').click();await delay();
 checks.desktopSignInPasswordRevealTogglesBack=identityPasswordField()?.type==='password'
  && document.querySelector('[data-first-run-action="account-password"]')?.getAttribute('aria-pressed')==='false';
 typeIdentity(identityEmailField(),'prova@ordax.com.br');
 typeIdentity(identityPasswordField(),'senha-errada');
 await click('account-sign-in');await delay();
 checks.desktopSignInWrongPasswordStaysOnAccountBranches=document.querySelector('.ordax-first-run')?.dataset.firstRunStep==='account'
  && identityFeedback().includes('não pôde ser concluída')
  && desktopSigninFixture.identitySignInCalls===1;
 desktopSigninWizard.destroy();

 const pendingAccountProbe=await fixture({holdIdentityProbe:true});
 const pendingAccountFirst=mountFirstRunExperience(root,pendingAccountProbe.ports);
 await click('next');await click('next');
 checks.localSetupAvailableDuringAccountProbe=!!get('account-local')&&!get('account-local').disabled;
 // M5 (Fase 8): com a probe retida, o nativo só provava o status <p>
 // com role="status" (lane2-50); o rótulo do botão de retry nunca era
 // lido — o Desktop já o prova (desktopProbeRetryDisabledWhilePending,
 // lane3-37). Texto exato + desabilitado enquanto pendente.
 checks.probeRetryReadsVerifyingWhileHeld=get('account-refresh')?.textContent.trim()==='Verificando conta…'
  && get('account-refresh')?.disabled===true;
 await click('account-local');
 checks.localSetupContinuesWithoutWaitingForAccount=pendingAccountFirst.shown
  && document.querySelector('.ordax-first-run')?.dataset.firstRunStep==='security';
 pendingAccountProbe.releaseIdentityProbe();
 pendingAccountFirst.destroy();

 // destroy() must remove the overlay and restore the root: no wizard
 // stays mounted and the page is usable again. A fresh mount after the
 // destroy must work, proving the destroy did not poison the root.
 // (R19(a); R19(b) — drafts cleared when leaving security — is covered
 // by the lane3-24 delivery, already in the integration queue.)
 yield {...checks};
 const destroyFixture=await fixture();
 const destroyWizard=mountFirstRunExperience(root,destroyFixture.ports);
 if(!document.querySelector('.ordax-first-run'))throw Error('Missing first-run overlay');
 if(root.inert!==true)throw Error('Mount must inert the root');
 destroyWizard.destroy();
 checks.destroyRemovesOverlayAndRestoresRoot=!document.querySelector('.ordax-first-run')
  && root.inert===false && root.getAttribute('aria-hidden')===null;
 const remountFixture=await fixture();
 const remountWizard=mountFirstRunExperience(root,remountFixture.ports);
 checks.destroyAllowsRemount=remountWizard.shown===true && !!document.querySelector('.ordax-first-run')
  && root.inert===true;
 remountWizard.destroy();

 // The probe status is a live region: the pending account probe must
 // announce itself politely, not just carry role="status".
 const probeLive=await fixture({holdIdentityProbe:true});
 const probeLiveWizard=mountFirstRunExperience(root,probeLive.ports);
 await click('next');await click('next');
 const probeLiveStatus=[...document.querySelectorAll('.ordax-first-run-status')].find((node)=>node.textContent==='Verificando conta…');
 checks.probeStatusAnnouncesPolitely=probeLiveStatus?.getAttribute('role')==='status'
  && probeLiveStatus?.getAttribute('aria-live')==='polite';
 probeLive.releaseIdentityProbe();
 probeLiveWizard.destroy();

 // The Desktop probe was proven for the disabled retry, the missing
 // network button and the local fallback (3-37) — but never for the
 // panel itself: its title and message, nor the "Verificando conta…"
 // status with role="status". The native status has proof (lane2-50,
 // U5); the Desktop panel does not.
 const desktopUnavailableProbe=await fixture({holdIdentityProbe:true});
 const desktopUnavailableWizard=mountFirstRunExperience(root,{...desktopUnavailableProbe.ports,productMode:'desktop'});
 await click('next');
 if(document.querySelector('.ordax-first-run')?.dataset.firstRunStep!=='account')throw Error('Desktop probe must reach the account step');
 const desktopUnavailablePanel=document.querySelector('.ordax-first-run-availability');
 checks.desktopUnavailablePanelShowsTitleAndMessage=desktopUnavailablePanel?.querySelector('strong')?.textContent.trim()==='Conta indisponível no momento'
  && desktopUnavailablePanel?.querySelector('p')?.textContent.trim()==='Verifique sua conexão e tente novamente. Você também pode terminar a configuração sem conta.';
 const desktopUnavailableStatus=document.querySelector('.ordax-first-run-status[role="status"]');
 checks.desktopUnavailableStatusAnnouncesPolitely=desktopUnavailableStatus?.textContent.trim()==='Verificando conta…'
  && desktopUnavailableStatus?.getAttribute('aria-live')==='polite';
 desktopUnavailableProbe.releaseIdentityProbe();
 desktopUnavailableWizard.destroy();

 // K5: switching the security method focuses the newly selected method
 // button on Desktop too (the native mirror is lane2-48, U3).
 const desktopMethodFocusFixture=await fixture({localSession:true});
 const desktopMethodFocusWizard=mountFirstRunExperience(root,{...desktopMethodFocusFixture.ports,productMode:'desktop'});
 await click('next');
 await click('account-local');
 if(document.querySelector('.ordax-first-run')?.dataset.firstRunStep!=='security')throw Error('Missing desktop security step');
 const desktopSecurityMethodButton=(method)=>document.querySelector('[data-security-method="'+method+'"]');
 desktopSecurityMethodButton('password').click();await delay();
 checks.desktopMethodSwitchToPasswordFocusesButton=document.activeElement===desktopSecurityMethodButton('password')
  && desktopSecurityMethodButton('password')?.getAttribute('aria-pressed')==='true';
 desktopSecurityMethodButton('pin').click();await delay();
 checks.desktopMethodSwitchToPinFocusesButton=document.activeElement===desktopSecurityMethodButton('pin')
  && desktopSecurityMethodButton('pin')?.getAttribute('aria-pressed')==='true';
 desktopMethodFocusWizard.destroy();

 // N6: on Desktop the held-probe retry button reads its label exactly
 // ("Verificando conta…", disabled) — the native mirror is lane4-61
 // (M5); lane3-37 only proves it by prefix.
 const desktopHeldProbe=await fixture({holdIdentityProbe:true});
 const desktopHeldProbeWizard=mountFirstRunExperience(root,{...desktopHeldProbe.ports,productMode:'desktop'});
 await click('next');
 if(document.querySelector('.ordax-first-run')?.dataset.firstRunStep!=='account')throw Error('Missing desktop account step for held probe');
 const desktopHeldProbeRetry=()=>get('account-refresh');
 if(!desktopHeldProbeRetry())throw Error('Missing desktop account refresh control');
 checks.desktopProbeRetryReadsVerifyingWhileHeld=desktopHeldProbeRetry().textContent.trim()==='Verificando conta…'
  && desktopHeldProbeRetry().disabled===true;
 desktopHeldProbe.releaseIdentityProbe();await delay();
 desktopHeldProbeWizard.destroy();

 // P2 (lane4-78): the unavailable panel title was only proved through
 // `.includes` (lane4-35) and the detail only on Desktop (lane3-68);
 // the native detail must read exactly.
 const unavailablePanel=await fixture({holdIdentityProbe:true});
 const unavailableWizard=mountFirstRunExperience(root,unavailablePanel.ports);
 await click('next');await click('next');
 checks.nativeUnavailablePanelDetailReadsExact=document.querySelector('.ordax-first-run-availability p')?.textContent.trim()==='Verifique sua conexão e tente novamente. Você também pode terminar a configuração sem conta.';
 unavailablePanel.releaseIdentityProbe();
 unavailableWizard.destroy();

 const identity=await fixture({identity:true});
 mountFirstRunExperience(root,identity.ports);await reachAccount();
 await click('account-identity');await click('next');
 identity.session({state:'signed-out'});await delay();
 checks.revokedSessionReturnsToAccount=!!get('account-local') && !identity.state.completed && identity.writes.length===0;
 await finishLocal();
 checks.localModeStillWorks=identity.state.completed && identity.state.accountMode==='local-only';

 // AQ4 (lane2-143): a blank displayName falls back to the "O" avatar.
 // renderAccount (first-run.mjs:757) reads the first trimmed character
 // or "O"; the Desktop mirror is lane3-185. The normal case ("Proof
 // User" -> "P") is proved by accountManageLinkAndAvatar.
 const aq147Avatar=await fixture({identity:true});
 const aq147Wizard=mountFirstRunExperience(root,aq147Avatar.ports);
 await reachAccount();
 aq147Avatar.session({state:'signed-in',subjectId:'owner-A',displayName:'   '});
 await delay();
 checks.nativeBlankDisplayNameAvatarFallsBackToO=document.querySelector('.ordax-first-run-avatar')?.textContent==='O';
 checks.nativeBlankDisplayNameAvatarHiddenFromAssistiveTech=document.querySelector('.ordax-first-run-avatar')?.getAttribute('aria-hidden')==='true';
 aq147Wizard.destroy();

 // Decorative aria-hidden sites (AB3): greetings, unavailable-network icon,
 // signed-in avatar and Aura emblem are all hidden from assistive tech.
 const decorative=await fixture({identity:true});
 const decorativeWizard=mountFirstRunExperience(root,decorative.ports);
 const greetingsHidden=document.querySelector('.ordax-first-run-greetings')?.getAttribute('aria-hidden')==='true';
 await click('next');
 if(document.querySelector('.ordax-first-run')?.dataset.firstRunStep!=='network')throw Error('Decorative proof must reach network');
 const wifiIconHidden=document.querySelector('.ordax-first-run-network-unavailable-icon')?.getAttribute('aria-hidden')==='true';
 await click('next');
 if(document.querySelector('.ordax-first-run')?.dataset.firstRunStep!=='account')throw Error('Decorative proof must reach account');
 const avatarHidden=document.querySelector('.ordax-first-run-avatar')?.getAttribute('aria-hidden')==='true';
 await click('account-identity');
 await click('next');await click('next');
 if(document.querySelector('.ordax-first-run')?.dataset.firstRunStep!=='aura')throw Error('Decorative proof must reach aura');
 const auraEmblemHidden=document.querySelector('.ordax-first-run-aura-emblem')?.getAttribute('aria-hidden')==='true';
 checks.decorativeElementsHiddenFromAssistiveTech=greetingsHidden&&wifiIconHidden&&avatarHidden&&auraEmblemHidden;
 decorativeWizard.destroy();

 // Decorative aria-hidden sites on Desktop (P7): greetings, the signed-in
 // avatar and the Aura emblem are all hidden from assistive tech. The
 // unavailable-network icon has no Desktop equivalent — no network step.
 const desktopDecorative=await fixture({identity:true});
 const desktopDecorativeWizard=mountFirstRunExperience(root,{...desktopDecorative.ports,productMode:'desktop'});
 const desktopGreetingsHidden=document.querySelector('.ordax-first-run-greetings')?.getAttribute('aria-hidden')==='true';
 await click('next');
 if(document.querySelector('.ordax-first-run')?.dataset.firstRunStep!=='account')throw Error('Desktop decorative proof must reach account');
 const desktopAvatarHidden=document.querySelector('.ordax-first-run-avatar')?.getAttribute('aria-hidden')==='true';
 await click('account-identity');
 await click('next');await click('next');
 if(document.querySelector('.ordax-first-run')?.dataset.firstRunStep!=='aura')throw Error('Desktop decorative proof must reach aura');
 const desktopAuraEmblemHidden=document.querySelector('.ordax-first-run-aura-emblem')?.getAttribute('aria-hidden')==='true';
 checks.desktopDecorativeElementsHiddenFromAssistiveTech=desktopGreetingsHidden&&desktopAvatarHidden&&desktopAuraEmblemHidden;
 desktopDecorativeWizard.destroy();

 // During a held identity probe on Desktop, the retry button is born
 // disabled ("Verificando conta…"), there is no network step to go back
 // to, and the local path stays available; releasing the probe enables
 // the retry. (Item 13 of the lane re-audit; native mirror:
 // localSetupAvailableDuringAccountProbe.)
 const desktopPendingProbe=await fixture({holdIdentityProbe:true});
 const desktopPendingWizard=mountFirstRunExperience(root,{...desktopPendingProbe.ports,productMode:'desktop'});
 await click('next');await delay();
 if(document.querySelector('.ordax-first-run')?.dataset.firstRunStep!=='account')throw Error('Missing desktop account step for held probe');
 const desktopProbeRetry=()=>get('account-refresh');
 if(!desktopProbeRetry())throw Error('Missing desktop account refresh control');
 checks.desktopProbeRetryDisabledWhilePending=desktopProbeRetry().disabled===true
  && desktopProbeRetry().textContent.includes('Verificando conta…');
 checks.desktopProbeHasNoNetworkButton=!get('account-network');
 checks.desktopProbeLocalAvailable=!!get('account-local') && !get('account-local').disabled;
 desktopPendingProbe.releaseIdentityProbe();await delay();await delay();
 checks.desktopProbeReleaseEnablesRetry=!!desktopProbeRetry() && desktopProbeRetry().disabled===false
  && desktopProbeRetry().textContent.includes('Tentar novamente');
 desktopPendingWizard.destroy();

 // The four secondary account controls were never clicked: switch away
 // from a signed-in account, refresh the availability probe, go back to
 // Network, and show/hide the sign-in password.
 const secondary=await fixture({identity:true});
 yield {...checks};
 const secondaryWizard=mountFirstRunExperience(root,secondary.ports);await reachAccount();
 if(!get('account-switch'))throw Error('Missing account-switch control');
 // The switch button itself was never read: the block below only proves
 // the click works. Pin its exact label while the session is signed-in.
 checks.accountSwitchReadsUseAnotherAccount=get('account-switch')?.textContent==='Usar outra conta';
 await click('account-switch');await delay();
 checks.accountSwitchReturnsToLocalAccount=document.querySelector('.ordax-first-run')?.dataset.firstRunStep==='account'
  && !!get('account-local') && get('account-switch')===null && !secondary.state.completed && secondary.writes.length===0;
 if(!get('account-refresh'))throw Error('Missing account-refresh control');
 await click('account-refresh');await delay();
 checks.accountRefreshKeepsAccountStep=document.querySelector('.ordax-first-run')?.dataset.firstRunStep==='account'
  && !!get('account-refresh') && !!get('account-local');
 if(!get('account-network'))throw Error('Missing account-network control');
 checks.accountNetworkLabelReadsReviewConnection=get('account-network')?.textContent.trim()==='Revisar conexão';
 await click('account-network');
 checks.accountNetworkReturnsToNetwork=document.querySelector('.ordax-first-run')?.dataset.firstRunStep==='network';
 await click('next');
 if(document.querySelector('.ordax-first-run')?.dataset.firstRunStep!=='account')throw Error('Network must lead back to account');
 secondaryWizard.destroy();

 // While the identity probe is held the retry reads "Verificando
 // conta…" and is disabled; once released it reads "Tentar novamente"
 // and enables.
 const heldProbeRetry=await fixture({holdIdentityProbe:true});
 const heldProbeRetryWizard=mountFirstRunExperience(root,heldProbeRetry.ports);
 await reachAccount();await delay();
 const heldRetryButton=get('account-refresh');
 checks.retryDisabledWhileProbePending=!!heldRetryButton && heldRetryButton.textContent==='Verificando conta…' && heldRetryButton.disabled;
 heldProbeRetry.releaseIdentityProbe();await delay();
 const releasedRetryButton=get('account-refresh');
 checks.retryEnabledAfterProbeRelease=!!releasedRetryButton && releasedRetryButton.textContent==='Tentar novamente' && !releasedRetryButton.disabled;
 heldProbeRetryWizard.destroy();

 // A signed-in account with an e-mail address renders the e-mail line
 // under the name and the identified-account help; without an e-mail the
 // line must not exist. Neither the help text nor the e-mail branch was
 // ever read by a check: no fixture passed an e-mail in the session.
 const connectedEmail=await fixture({identity:true});
 connectedEmail.session({state:'signed-in',subjectId:'owner-A',displayName:'Proof User',email:'prova@ordax.com.br'});
 const connectedEmailWizard=mountFirstRunExperience(root,connectedEmail.ports);await reachAccount();
 checks.connectedAccountHelpReadsIdentified=document.querySelector('.ordax-first-run-account-help')?.textContent
  ==='Sua conta está identificada. Agora você pode configurar a proteção local e revisar suas escolhas.';
 checks.connectedAccountShowsEmailLine=document.querySelector('.ordax-first-run-account-identity p')?.textContent==='prova@ordax.com.br';
 connectedEmailWizard.destroy();

 const connectedNoEmail=await fixture({identity:true});
 const connectedNoEmailWizard=mountFirstRunExperience(root,connectedNoEmail.ports);await reachAccount();
 checks.connectedAccountWithoutEmailHidesEmailLine=document.querySelector('.ordax-first-run-account-identity p')===null;
 connectedNoEmailWizard.destroy();

 // P8 (lane3-119): on Desktop the footer also disables Back while the
 // identity probe is held (native mirror lane4-79, P3). Back disabled was
 // proved on Desktop only for sign-in pending (lane3-48, K4) and configure
 // pending; the probe never triggered it there. No mode branch.
 const desktopHeldProbeBack=await fixture({holdIdentityProbe:true});
 const desktopHeldProbeBackWizard=mountFirstRunExperience(root,{...desktopHeldProbeBack.ports,productMode:'desktop'});
 await click('next');await delay();
 if(document.querySelector('.ordax-first-run')?.dataset.firstRunStep!=='account')throw Error('Missing desktop account step');
 checks.desktopBackDisabledWhileProbePending=!!get('back') && get('back').disabled;
 desktopHeldProbeBack.releaseIdentityProbe();await delay();
 checks.desktopBackEnabledAfterProbeRelease=!!get('back') && !get('back').disabled;
 desktopHeldProbeBackWizard.destroy();

 // R2: signing out re-reads the registration policy on Desktop too
 // (mirror of lane4-82, Q1). The session subscribe handler resets the
 // policy and calls refreshRegistrationPolicy() when the session becomes
 // signed-out (first-run.mjs); no productMode branch. The hosted-signup
 // link was proved by text only on a signed-out Desktop mount (lane3-77);
 // the re-read triggered by the sign-out was never read there. Port
 // override at the mount (same pattern lane4-82 uses), so this block
 // needs no fixture option and no stack. Desktop navigation uses a
 // single next from welcome to account (the network step is filtered).
 let r2PolicyCalls=0;
 const r2Credentials={
  schema:'ordax.identity-credentials/1',
  async signIn(){throw Error('R2 proof does not sign in');},
  async register(){throw Error('R2 proof does not register');},
  async registrationPolicy(){r2PolicyCalls+=1;return {registrationEnabled:false,publicRegistrationEnabled:true};},
 };
 const r2DesktopFixture=await fixture({identity:true});
 const r2DesktopWizard=mountFirstRunExperience(root,{...r2DesktopFixture.ports,identityCredentials:r2Credentials,productMode:'desktop'});
 await click('next');
 if(document.querySelector('.ordax-first-run')?.dataset.firstRunStep!=='account')throw Error('Missing desktop account step');
 await delay();
 checks.desktopSignOutRereadNotYetAtMount=r2PolicyCalls===0
  && !document.querySelector('[data-first-run-hosted-signup]')
  && !!get('account-switch');
 await click('account-switch');
 await delay();
 checks.desktopSignOutTriggersRegistrationPolicyReread=r2PolicyCalls===1
  && document.querySelector('[data-first-run-hosted-signup]')?.textContent.trim()==='Criar conta no site OrdaX'
  && !!document.querySelector('[data-first-run-identity-email]')
  && document.querySelector('.ordax-first-run')?.dataset.firstRunStep==='account'
  && !r2DesktopFixture.state.completed && r2DesktopFixture.writes.length===0;
 r2DesktopWizard.destroy();

 // P3 (lane4-79): the footer disables Back while the identity probe is
 // held (`busy` includes step === "account" && identityAvailabilityPending,
 // first-run.mjs:1172); the retry was proved by lane2-37, the Back button
 // never — lane4-48 only covers the sign-in pending (`identityPending`).
 const heldProbeBack=await fixture({holdIdentityProbe:true});
 const heldProbeBackWizard=mountFirstRunExperience(root,heldProbeBack.ports);
 await reachAccount();await delay();
 checks.backDisabledWhileProbePending=!!get('back') && get('back').disabled;
 heldProbeBack.releaseIdentityProbe();await delay();
 checks.backEnabledAfterProbeRelease=!!get('back') && !get('back').disabled;
 heldProbeBackWizard.destroy();

 // Q1: signing out re-reads the registration policy. The session subscribe
 // handler resets the policy and calls refreshRegistrationPolicy() when the
 // session becomes signed-out (first-run.mjs). The initial mount read is
 // proved by the main hosted-signup checks; only the re-read after a
 // sign-out was never proved. With a policy that enables hosted signup, the
 // "Criar conta no site OrdaX" link appears only after the sign-out: at
 // mount (signed-in) the policy is never read. Port override at the mount
 // (same pattern lane2-87 uses), so this block needs no fixture option
 // and no stack.
 let q1PolicyCalls=0;
 const q1Credentials={
  schema:'ordax.identity-credentials/1',
  async signIn(){throw Error('Q1 proof does not sign in');},
  async register(){throw Error('Q1 proof does not register');},
  async registrationPolicy(){q1PolicyCalls+=1;return {registrationEnabled:false,publicRegistrationEnabled:true};},
 };
 const q1Fixture=await fixture({identity:true});
 const q1Wizard=mountFirstRunExperience(root,{...q1Fixture.ports,identityCredentials:q1Credentials});
 await reachAccount();await delay();
 checks.signOutRereadNotYetAtMount=q1PolicyCalls===0
  && !document.querySelector('[data-first-run-hosted-signup]')
  && !!get('account-switch');
 await click('account-switch');
 await delay();
 checks.signOutTriggersRegistrationPolicyReread=q1PolicyCalls===1
  && document.querySelector('[data-first-run-hosted-signup]')?.textContent.trim()==='Criar conta no site OrdaX'
  && !!document.querySelector('[data-first-run-identity-email]')
  && document.querySelector('.ordax-first-run')?.dataset.firstRunStep==='account'
  && !q1Fixture.state.completed && q1Fixture.writes.length===0;
 q1Wizard.destroy();

 // S1: a slow policy response from a prior signed-out visit must not
 // overwrite the fresh read after a sign-in/sign-out round trip. The
 // mount starts the first (held) policy read; publishing signed-in
 // bumps the ordinal and publishing signed-out starts the second
 // (held) read. Releasing the stale response first must leave the
 // loading note, and only the fresh response must apply. No fixture
 // option is added: the credentials port is wrapped with a per-call
 // held registrationPolicy, and the actions port is wrapped so the
 // register mode is reachable on main.
 const stalePolicyFixture=await fixture({signedOut:true,registerAction:true});
 const stalePolicyReleases=[];
 const stalePolicyA={registrationEnabled:true,publicRegistrationEnabled:false,terms:{url:"https://ordax.com.br/termos/"},privacy:{url:"https://ordax.com.br/privacidade/"}};
 const stalePolicyB={registrationEnabled:false,publicRegistrationEnabled:true};
 const stalePolicyCredentials={
  ...stalePolicyFixture.ports.identityCredentials,
  async registrationPolicy(){
   const call=stalePolicyReleases.length;
   await new Promise((resolve)=>{stalePolicyReleases.push(resolve);});
   return call===0?stalePolicyA:stalePolicyB;
  },
 };
 const stalePolicyActions={
  ...stalePolicyFixture.ports.identityActions,
  getSnapshot:()=>({supportedActions:['sign-in','register']}),
 };
 const stalePolicyWizard=mountFirstRunExperience(root,{...stalePolicyFixture.ports,identityCredentials:stalePolicyCredentials,identityActions:stalePolicyActions});
 await reachAccount();await delay();
 get('account-mode').click();await delay();
 stalePolicyFixture.session({state:'signed-in',subjectId:'owner-A',displayName:'Proof User'});await delay();
 stalePolicyFixture.session({state:'signed-out'});await delay();
 const stalePolicyNote=()=>document.querySelector('.ordax-first-run-credentials .ordax-first-run-note')?.textContent??'';
 stalePolicyReleases[0]();await delay();
 checks.stalePolicyResponseIgnoredWhileNewerReadPending=
  document.querySelector('.ordax-first-run')?.dataset.firstRunStep==='account'
  && stalePolicyNote()==='Carregando os documentos do cadastro…'
  && document.querySelector('.ordax-first-run-legal')===null
  && get('account-register')?.disabled===true;
 stalePolicyReleases[1]();await delay();
 checks.freshPolicyResponseAppliesAfterStaleIgnored=
  stalePolicyNote()==='Cadastro indisponível agora. Você pode entrar em uma conta existente ou continuar sem conta.'
  && document.querySelector('.ordax-first-run-legal')===null
  && get('account-register')?.disabled===true
  && stalePolicyReleases.length===2;
 stalePolicyWizard.destroy();

 // S2: a slow policy read that REJECTS after a sign-in/sign-out round
 // trip must not clear the fresh read either. The catch in
 // refreshRegistrationPolicy only clears the policy when the ordinal
 // is current; a stale rejection must be ignored. Same setup as S1:
 // the first (held) policy read rejects, the second (held) read
 // resolves with registration disabled.
 const staleRejectFixture=await fixture({signedOut:true,registerAction:true});
 const staleRejectReleases=[];
 const staleRejectB={registrationEnabled:false,publicRegistrationEnabled:true};
 const staleRejectCredentials={
  ...staleRejectFixture.ports.identityCredentials,
  async registrationPolicy(){
   const call=staleRejectReleases.length;
   await new Promise((resolve)=>{staleRejectReleases.push(resolve);});
   if(call===0)throw Error('stale policy read failed');
   return staleRejectB;
  },
 };
 const staleRejectActions={
  ...staleRejectFixture.ports.identityActions,
  getSnapshot:()=>({supportedActions:['sign-in','register']}),
 };
 const staleRejectWizard=mountFirstRunExperience(root,{...staleRejectFixture.ports,identityCredentials:staleRejectCredentials,identityActions:staleRejectActions});
 await reachAccount();await delay();
 get('account-mode').click();await delay();
 staleRejectFixture.session({state:'signed-in',subjectId:'owner-A',displayName:'Proof User'});await delay();
 staleRejectFixture.session({state:'signed-out'});await delay();
 const staleRejectNote=()=>document.querySelector('.ordax-first-run-credentials .ordax-first-run-note')?.textContent??'';
 staleRejectReleases[0]();await delay();
 checks.stalePolicyRejectionIgnoredWhileNewerReadPending=
  document.querySelector('.ordax-first-run')?.dataset.firstRunStep==='account'
  && staleRejectNote()==='Carregando os documentos do cadastro…'
  && document.querySelector('.ordax-first-run-legal')===null
  && get('account-register')?.disabled===true;
 staleRejectReleases[1]();await delay();
 checks.freshPolicyResponseAppliesAfterStaleRejection=
  staleRejectNote()==='Cadastro indisponível agora. Você pode entrar em uma conta existente ou continuar sem conta.'
  && document.querySelector('.ordax-first-run-legal')===null
  && get('account-register')?.disabled===true
  && staleRejectReleases.length===2;
 staleRejectWizard.destroy();

 // T1: the network list must render strongest-first, not in the port's
 // order. lane4-17 only proves the ten-strongest cap with a list that
 // already arrives sorted, so a broken sort would pass. The fixture
 // on main has no network port, so the port is built in the scenario:
 // status/scan return the networks weakest-first.
 const sortListFixture=await fixture();
 const sortListSnapshot=()=>({wifiInterface:"wlan0",currentSsid:null,savedSsid:"Casa-5G",
  networks:[
   {ssid:"Vizinho-2G",signalDbm:-71,security:"wpa-psk",connected:false,saved:false},
   {ssid:"Rede-Meio",signalDbm:-55,security:"wpa-psk",connected:false,saved:false},
   {ssid:"Casa-5G",signalDbm:-42,security:"wpa-psk",connected:false,saved:true},
  ]});
 const sortListPort={
  schema:"ordax.network-management/1",
  async status(){return sortListSnapshot();},
  async scan(){return sortListSnapshot();},
  async connect(){throw Error("connect must not run in sort proof");},
  async disconnect(){throw Error("disconnect must not run in sort proof");},
  async forget(){throw Error("forget must not run in sort proof");},
  async reconnect(){throw Error("reconnect must not run in sort proof");},
 };
 const sortListWizard=mountFirstRunExperience(root,{...sortListFixture.ports,networkManagement:sortListPort});
 await click('next');await delay();
 if(document.querySelector('.ordax-first-run')?.dataset.firstRunStep!=='network')throw Error('Missing network step');
 const sortListOrder=()=>[...document.querySelectorAll('.ordax-first-run-network-list [data-first-run-action="network-select"]')].map((button)=>button.dataset.firstRunSsid).join(',');
 checks.networkListRendersStrongestFirst=sortListOrder()==='Casa-5G,Rede-Meio,Vizinho-2G';
 await click('network-scan');await delay();
 checks.networkListStaysSortedAfterRescan=sortListOrder()==='Casa-5G,Rede-Meio,Vizinho-2G';
 sortListWizard.destroy();

 // T2: a rescan that returns an empty list must clear the list and
 // show the empty message. The initial empty list is proved by
 // lane4-17, but the transition (non-empty list -> empty rescan) was
 // never exercised. Same setup as T1: the port is built in the
 // scenario, status returns two networks, scan returns none.
 const emptyRescanFixture=await fixture();
 let emptyRescanCalls=0;
 const emptyRescanSnapshot=(networks)=>({wifiInterface:"wlan0",currentSsid:null,savedSsid:"Casa-5G",networks});
 const emptyRescanPort={
  schema:"ordax.network-management/1",
  async status(){return emptyRescanSnapshot([
   {ssid:"Vizinho-2G",signalDbm:-71,security:"wpa-psk",connected:false,saved:false},
   {ssid:"Casa-5G",signalDbm:-42,security:"wpa-psk",connected:false,saved:true},
  ]);},
  async scan(){emptyRescanCalls+=1;return emptyRescanSnapshot([]);},
  async connect(){throw Error("connect must not run in empty-rescan proof");},
  async disconnect(){throw Error("disconnect must not run in empty-rescan proof");},
  async forget(){throw Error("forget must not run in empty-rescan proof");},
  async reconnect(){throw Error("reconnect must not run in empty-rescan proof");},
 };
 const emptyRescanWizard=mountFirstRunExperience(root,{...emptyRescanFixture.ports,networkManagement:emptyRescanPort});
 await click('next');await delay();
 if(document.querySelector('.ordax-first-run')?.dataset.firstRunStep!=='network')throw Error('Missing network step');
 const emptyRescanList=()=>[...document.querySelectorAll('.ordax-first-run-network-list [data-first-run-action="network-select"]')].length;
 const emptyRescanEmpty=()=>document.querySelector('.ordax-first-run-network-list .ordax-first-run-empty')?.textContent??'';
 if(emptyRescanList()!==2)throw Error('Missing initial network list');
 await click('network-scan');await delay();
 checks.networkRescanEmptyClearsListAndShowsMessage=
  emptyRescanList()===0
  && emptyRescanEmpty()==='Nenhuma rede listada. Use “Procurar redes”.'
  && emptyRescanCalls===1;
 emptyRescanWizard.destroy();

 const signinForm=await fixture({signedOut:true});
 const signinWizard=mountFirstRunExperience(root,signinForm.ports);await reachAccount();
 // The email label is proved (lane2-62); the password label "Senha" was never read.
 checks.signinPasswordLabelReadsPassword=document.querySelector('label[for="ordax-first-run-password"]')?.textContent==='Senha';
 const passwordField=()=>document.querySelector('[data-first-run-identity-password]');
 if(!passwordField())throw Error('Missing identity password field');
 const passwordStartsHidden=passwordField().type==='password' && get('account-password')?.getAttribute('aria-pressed')==='false';
 await click('account-password');
 const passwordShown=passwordField().type==='text' && get('account-password')?.getAttribute('aria-pressed')==='true';
 await click('account-password');
 checks.accountPasswordTogglesVisibility=passwordStartsHidden && passwordShown
  && passwordField().type==='password' && get('account-password')?.getAttribute('aria-pressed')==='false';
 // M4 (Fase 8): o rótulo pt-BR do rodapé signed-out nunca era lido — só
 // a variante en-US ("Continue without an account") e a variante
 // signed-in ("Sair e continuar sem conta", lane2-5-r6).
 checks.signedOutLocalFooterReadsContinueWithoutAccount=get('account-local')?.textContent.trim()==='Continuar sem conta';
 signinWizard.destroy();

 // The sign-in form was only ever exercised through its password reveal
 // and Enter submit: the email and password inputs carry attributes the
 // wizard relies on (native validation, keyboard, autofill) that no check
 // ever read. Same fixture as the reveal proof above.
 yield {...checks};
 const identityFields=await fixture({signedOut:true});
 const identityFieldsWizard=mountFirstRunExperience(root,identityFields.ports);await reachAccount();
 const identityEmail=()=>document.querySelector('[data-first-run-identity-email]');
 const identityPassword=()=>document.querySelector('[data-first-run-identity-password]');
 if(!identityEmail()||!identityPassword())throw Error('Missing identity fields');
 checks.identityEmailFieldAttributes=identityEmail().type==='email'
  && identityEmail().maxLength===320 && identityEmail().autocomplete==='username'
  && identityEmail().inputMode==='email' && identityEmail().spellcheck===false
  && identityEmail().required===true;
 checks.identityPasswordFieldAttributes=identityPassword().type==='password'
  && identityPassword().maxLength===1024 && identityPassword().autocomplete==='current-password'
  && identityPassword().required===true;
 identityFieldsWizard.destroy();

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

 // AS6 (lane2-155): the sign-out failure sets the identity feedback tone
 // to "attention" (first-run.mjs:1767). Lane4-10 proved the step, the
 // text and 0 writes, never the tone.
 checks.signOutFailureToneIsAttention=document.querySelector('#ordax-first-run-identity-feedback')?.dataset.surfaceFeedbackTone==='attention'
  && stuckSignOutFeedback()==='Não foi possível sair da conta. Tente novamente.';
 await click('account-local');
 await delay();
 checks.localSignOutFailureStaysOnAccount=document.querySelector('.ordax-first-run')?.dataset.firstRunStep==='account'
  && stuckSignOutFeedback()==='Não foi possível sair da conta. Tente novamente.'
  && !stuckSignOut.state.completed && stuckSignOut.writes.length===0;
 // AU3 (lane2-170): the local sign-out failure tone in native — the stay,
 // the message and the 0 writes were proved (main); nobody ever read the
 // tone. With a null result the sign-out branch sets identityFeedbackTone
 // to "attention" (first-run.mjs:1520-1526). Native twin of
 // desktopLocalSignOutFailureToneIsAttention.
 checks.localSignOutFailureToneIsAttention=document.querySelector('#ordax-first-run-identity-feedback')?.dataset.surfaceFeedbackTone==='attention'
  && stuckSignOutFeedback()==='Não foi possível sair da conta. Tente novamente.';
 stuckSignOutFirst.destroy();

 // AQ3 (lane2-143): a failed sign-out moves the focus to the primary
 // "Continuar com esta conta". runIdentity() focuses
 // [data-first-run-action="account-identity"] when the session is still
 // signed-in after the attempt (first-run.mjs:1545-1551); the Desktop
 // mirror is lane3-187. The success branch is proved by
 // signInSuccessFocusesAccountIdentity and the successful sign-out by
 // nativeSignOutCompletionFocusesEmail; the failure branch had no check.
 const aq146SignOut=await fixture({identity:true,signOutKeepsSession:true});
 const aq146Wizard=mountFirstRunExperience(root,aq146SignOut.ports);
 await reachAccount();
 await click('account-switch');
 await delay();
 checks.nativeFailedSignOutFocusesAccountIdentity=document.querySelector('.ordax-first-run')?.dataset.firstRunStep==='account'
  && document.querySelector('#ordax-first-run-identity-feedback')?.textContent.trim()==='Não foi possível sair da conta. Tente novamente.'
  && document.activeElement===get('account-identity');
 aq146Wizard.destroy();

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

 // AS5 (lane2-155): the late-login revocation sets the identity feedback
 // tone to "attention" (first-run.mjs:1563). Lane4-5 proved the step, the
 // text and 0 writes, never the tone.
 checks.lateLoginToneIsAttention=document.querySelector('#ordax-first-run-identity-feedback')?.dataset.surfaceFeedbackTone==='attention'
  && document.querySelector('#ordax-first-run-identity-feedback')?.textContent.trim()==='A sessão da Conta OrdaX mudou. Entre novamente ou continue sem conta.';
 await finishLocal();
 checks.lateLoginCompletesLocalOnly=lateLogin.state.completed && lateLogin.state.accountMode==='local-only' && lateLogin.writes.length===1;

 // On Desktop the same late login must return a local-only choice to the
 // account step instead of silently becoming a signed-in setup.
 const desktopLateLogin=await fixture();
 mountFirstRunExperience(root,{...desktopLateLogin.ports,productMode:'desktop'});
 await click('next');
 await click('account-local');
 if(document.querySelector('.ordax-first-run')?.dataset.firstRunStep!=='security')throw Error('Missing security step after local-only choice');
 desktopLateLogin.session({state:'signed-in',subjectId:'owner-B',displayName:'Late User'});
 await delay();
 checks.desktopLateLoginReturnsToAccount=document.querySelector('.ordax-first-run')?.dataset.firstRunStep==='account'
  && !!get('account-local')
  && document.querySelector('#ordax-first-run-identity-feedback')?.textContent.trim()==='A sessão da Conta OrdaX mudou. Entre novamente ou continue sem conta.'
  && !desktopLateLogin.state.completed && desktopLateLogin.writes.length===0;
 await finishLocal();
 checks.desktopLateLoginCompletesLocalOnly=desktopLateLogin.state.completed && desktopLateLogin.state.accountMode==='local-only' && desktopLateLogin.writes.length===1;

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

 // Q2: the identity feedback node announces itself politely
 // (first-run.mjs:920-922, surface-feedback.mjs:3-12). The tone was
 // proved (lane2-44/45/65/77) but role/aria-live/aria-atomic were never
 // read. A throwing sign-in (fixture({signedOut:true}) port) produces
 // the failure message; the node must carry all three attributes.
 const q2Feedback=()=>document.querySelector('#ordax-first-run-identity-feedback');
 const q2EmailField=()=>document.querySelector('[data-first-run-identity-email]');
 const q2PasswordField=()=>document.querySelector('[data-first-run-identity-password]');
 const q2TypeIdentity=(field,value)=>{field.value=value;field.dispatchEvent(new Event('input',{bubbles:true}));};
 const q2Form=await fixture({signedOut:true});
 const q2Wizard=mountFirstRunExperience(root,q2Form.ports);await reachAccount();await delay();
 if(!q2EmailField()||!q2PasswordField())throw Error('Missing identity fields');
 q2TypeIdentity(q2EmailField(),'prova@ordax.com.br');
 q2TypeIdentity(q2PasswordField(),'senha-certa-1');
 await click('account-sign-in');await delay();
 checks.identityFeedbackAnnouncesAssertively=q2Feedback()?.getAttribute('role')==='alert'
  && q2Feedback()?.getAttribute('aria-live')==='assertive'
  && q2Feedback()?.getAttribute('aria-atomic')==='true'
  && q2Feedback()?.textContent?.includes('A ação de conta não pôde ser concluída.')
  && document.querySelector('.ordax-first-run')?.dataset.firstRunStep==='account';
 q2Wizard.destroy();

 const current=await fixture({identity:true});
 mountFirstRunExperience(root,current.ports);await reachAccount();
 await click('account-identity');await click('next');await click('next');await click('next');await click('finish');
 checks.activeIdentityReceipt=current.state.completed && current.state.accountMode==='identity'
  && !Object.prototype.hasOwnProperty.call(current.state,'subjectId')
  && current.writes.length===1 && !document.querySelector('.ordax-first-run');

 // O1: with a signed-in session the Desktop account panel reads the same
 // "Conta conectada" title and hero subtitle as the native mirror
 // (lane2-30). The signed-in hero subtitle has no mode branch
 // (first-run.mjs:723-725); only the signed-out subtitle differs.
 // Desktop filters the network step, so one `next` from welcome lands on
 // account.
 const desktopSignedInAccount=await fixture({identity:true});
 const desktopSignedInAccountFirst=mountFirstRunExperience(root,{...desktopSignedInAccount.ports,productMode:'desktop'});
 await click('next');
 if(document.querySelector('.ordax-first-run')?.dataset.firstRunStep!=='account')throw Error('Missing desktop account step');
 checks.desktopSignedInAccountTitleAndSubtitle=document.querySelector('.ordax-first-run-panel-title')?.textContent.trim()==='Conta conectada'
  && document.querySelector('.ordax-first-run-header p')?.textContent.trim()==='Confira a conta que será usada neste OrdaX e continue a configuração.';
 desktopSignedInAccountFirst.destroy();

 // The signed-in account panel carries the manage-account link and the
 // avatar initial (lane2-10); on Desktop they were never read either.
 const desktopAccountManage=await fixture({identity:true});
 const desktopAccountManageWizard=mountFirstRunExperience(root,{...desktopAccountManage.ports,productMode:'desktop'});
 await click('next');
 if(document.querySelector('.ordax-first-run')?.dataset.firstRunStep!=='account')throw Error('Missing desktop account step');
 const desktopManageLink=document.querySelector('.ordax-first-run-account-link');
 checks.desktopAccountManageLinkAndAvatar=desktopManageLink?.textContent.trim()==='Abrir Minha conta na Web'
  && desktopManageLink?.getAttribute('href')==='https://ordax.com.br/conta/'
  && desktopManageLink?.getAttribute('target')==='_blank'
  && desktopManageLink?.getAttribute('rel')==='noopener noreferrer'
  && document.querySelector('.ordax-first-run-avatar')?.textContent.trim()==='P';
 desktopAccountManageWizard.destroy();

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

 // With an active session the footer button offers to sign out and keep
 // going without an account; without sign-out support the choice must
 // stay visibly unavailable instead of starting an action that cannot end.
 const signOut=await fixture({identity:true});
 yield {...checks};
 mountFirstRunExperience(root,signOut.ports);await reachAccount();
 checks.accountLocalSignOutLabel=get('account-local')?.textContent.trim()==='Sair e continuar sem conta'
  && !get('account-local').disabled;
 await click('account-local');await delay();
 checks.accountLocalSignOutAdvancesToSecurity=document.querySelector('.ordax-first-run')?.dataset.firstRunStep==='security';
 await click('next');await click('next');await click('next');
 if(document.querySelector('.ordax-first-run')?.dataset.firstRunStep!=='ready')throw Error('Signed-out local flow must lead to final review');
 await click('finish');
 checks.accountLocalSignOutCompletesLocalOnly=signOut.state.completed && signOut.state.accountMode==='local-only'
  && signOut.writes.length===1;

 const noSignOut=await fixture({identity:true,signOutUnsupported:true});
 const noSignOutWizard=mountFirstRunExperience(root,noSignOut.ports);await reachAccount();
 checks.accountLocalDisabledWithoutSignOut=get('account-local')?.textContent.trim()==='Sair e continuar sem conta'
  && get('account-local').disabled && get('account-switch')===null;
 noSignOutWizard.destroy();

 // A stale cached session must be caught by the live re-read on click:
 // with refreshSilent the fixture refresh applies the signed-out session
 // without publishing (a host with delayed publication), so the button
 // stays rendered while getSnapshot() already changed.
 const staleIdentity=await fixture({identity:true,refreshSilent:true});
 const staleIdentityWizard=mountFirstRunExperience(root,staleIdentity.ports);await reachAccount();
 staleIdentity.onRefresh({state:'signed-out'});
 await staleIdentity.ports.identitySession.refresh();
 await click('account-identity');
 const staleIdentityFeedback=document.querySelector('#ordax-first-run-identity-feedback');
 checks.staleIdentityClickShowsChangedMessage=staleIdentityFeedback?.textContent==='A sessão da Conta OrdaX mudou. Entre novamente ou continue sem conta.';
 checks.staleIdentityClickToneIsAttention=staleIdentityFeedback?.dataset.surfaceFeedbackTone==='attention';
 checks.staleIdentityClickStaysOnAccount=document.querySelector('.ordax-first-run')?.dataset.firstRunStep==='account'
  && !staleIdentity.state.completed && staleIdentity.writes.length===0;
 staleIdentityWizard.destroy();

 // The same revocation and owner-change paths on Desktop: the journey
 // skips network, so one next from welcome lands on account, and the
 // local-use action lives in the account body once signed out.
 const desktopRevoked=await fixture({identity:true});
 mountFirstRunExperience(root,{...desktopRevoked.ports,productMode:'desktop'});
 await click('next');
 if(document.querySelector('.ordax-first-run')?.dataset.firstRunStep!=='account')throw Error('Desktop must skip network to account');
 await click('account-identity');await click('next');
 desktopRevoked.session({state:'signed-out'});await delay();
 checks.desktopRevokedSessionReturnsToAccount=document.querySelector('.ordax-first-run')?.dataset.firstRunStep==='account'
  && !!get('account-local') && !!document.querySelector('.ordax-first-run-local-choice')
  && !desktopRevoked.state.completed && desktopRevoked.writes.length===0;
 await finishLocal();
 checks.desktopRevokedSessionAllowsLocalFallback=desktopRevoked.state.completed && desktopRevoked.state.accountMode==='local-only';

 const desktopExpired=await fixture({identity:true});
 mountFirstRunExperience(root,{...desktopExpired.ports,productMode:'desktop'});
 await click('next');
 if(document.querySelector('.ordax-first-run')?.dataset.firstRunStep!=='account')throw Error('Desktop must skip network to account');
 await click('account-identity');await click('next');await click('next');await click('next');
 desktopExpired.onRefresh({state:'signed-in',subjectId:'owner-B',displayName:'Other Proof User'});
 await click('finish');
 checks.desktopRefreshChangedOwnerReturnsToAccount=document.querySelector('.ordax-first-run')?.dataset.firstRunStep==='account'
  && !!get('account-local') && !desktopExpired.state.completed && desktopExpired.writes.length===0;
 await finishLocal();
 checks.desktopRefreshedOwnerAllowsLocalFallback=desktopExpired.state.completed && desktopExpired.state.accountMode==='local-only';

 // A stale cached session must be caught by the live re-read on click in
 // Desktop mode too (native mirror lane2-77): with refreshSilent the
 // fixture refresh applies the signed-out session without publishing (a
 // host with delayed publication), so the button stays rendered while
 // getSnapshot() already changed.
 const desktopStaleIdentity=await fixture({identity:true,refreshSilent:true});
 const desktopStaleIdentityWizard=mountFirstRunExperience(root,{...desktopStaleIdentity.ports,productMode:'desktop'});
 await click('next');
 if(document.querySelector('.ordax-first-run')?.dataset.firstRunStep!=='account')throw Error('Desktop must reach account in one step');
 desktopStaleIdentity.onRefresh({state:'signed-out'});
 await desktopStaleIdentity.ports.identitySession.refresh();
 await click('account-identity');
 const desktopStaleIdentityFeedback=document.querySelector('#ordax-first-run-identity-feedback');
 checks.desktopStaleIdentityClickShowsChangedMessage=desktopStaleIdentityFeedback?.textContent==='A sessão da Conta OrdaX mudou. Entre novamente ou continue sem conta.';
 checks.desktopStaleIdentityClickToneIsAttention=desktopStaleIdentityFeedback?.dataset.surfaceFeedbackTone==='attention';
 checks.desktopStaleIdentityClickStaysOnAccount=document.querySelector('.ordax-first-run')?.dataset.firstRunStep==='account'
  && !desktopStaleIdentity.state.completed && desktopStaleIdentity.writes.length===0;
 desktopStaleIdentityWizard.destroy();

 const storage=await fixture({failSave:true});
 mountFirstRunExperience(root,storage.ports);await reachAccount();await finishLocal();
 checks.failedSaveKeepsWizard=!!document.querySelector('.ordax-first-run-error') && !!get('finish')
  && storage.writes.length===0 && !storage.state.completed;
 storage.failSave(false);await click('finish');
 checks.retryIsDurable=storage.state.completed && storage.writes.length===1 && !document.querySelector('.ordax-first-run');
 checks.failedWriteWasNotCached=storage.posts===2
  && (await storage.freshStateStore()).load().completed===true;
 // The essentials panel was proved for its four counts (lane2-13), but the
 // informative paragraph below them was never read. It must state, exactly,
 // that the list installs nothing and that out-of-catalog apps are excluded.
 const w4Essentials=await fixture();
 const w4Selection={schema:'ordax.first-run-app-selection/1',authority:'none',installedByThisPlan:false,mayInstallWithoutVerifiedLifecycle:false,alreadyInstalledAppIds:['app-a','app-b'],eligibleCandidateAppIds:['app-c','app-d','app-e'],suppressedAppIds:['app-f'],unavailableAppIds:[]};
 mountFirstRunExperience(root,{...w4Essentials.ports,firstRunAppSelection:w4Selection});
 await reachAccount();
 await click('account-local');await click('next');await click('next');await click('next');
 if(document.querySelector('.ordax-first-run')?.dataset.firstRunStep!=='ready')throw Error('Essentials info flow must lead to final review');
 const w4Paragraphs=[...document.querySelectorAll('[data-first-run-essentials] p')];
 checks.essentialsInfoParagraphReadsExact=w4Paragraphs[w4Paragraphs.length-1]?.textContent.trim()==='Esta lista é informativa e não instala aplicativos. Aplicativos integrados fora do catálogo verificado não entram nesta contagem.';
 await click('finish');
 checks.essentialsInfoFlowCompletes=w4Essentials.state.completed && w4Essentials.writes.length===1;

 // R16: the network list edges — zero networks show the empty message
 // and twelve networks list only the ten strongest.
 const emptyNetwork=await fixture({network:true,networkList:[]});
 const emptyNetworkWizard=mountFirstRunExperience(root,{...emptyNetwork.ports});
 await click('next');
 if(document.querySelector('.ordax-first-run')?.dataset.firstRunStep!=='network')throw Error('Missing network step for empty list');
 await delay();
 checks.networkEmptyListShowsMessage=document.querySelector('.ordax-first-run-empty')?.textContent==='Nenhuma rede listada. Use “Procurar redes”.'
  && document.querySelectorAll('.ordax-first-run-network-list [data-first-run-action="network-select"]').length===0;
 emptyNetworkWizard.destroy();

 const manyNetworks=await fixture({network:true,networkList:[
  {ssid:"Rede-01",signalDbm:-30,security:"wpa-psk",connected:false,saved:true},
  {ssid:"Rede-02",signalDbm:-35,security:"wpa-psk",connected:false,saved:false},
  {ssid:"Rede-03",signalDbm:-40,security:"wpa-psk",connected:false,saved:false},
  {ssid:"Rede-04",signalDbm:-45,security:"wpa-psk",connected:false,saved:false},
  {ssid:"Rede-05",signalDbm:-50,security:"wpa-psk",connected:false,saved:false},
  {ssid:"Rede-06",signalDbm:-55,security:"wpa-psk",connected:false,saved:false},
  {ssid:"Rede-07",signalDbm:-60,security:"wpa-psk",connected:false,saved:false},
  {ssid:"Rede-08",signalDbm:-65,security:"wpa-psk",connected:false,saved:false},
  {ssid:"Rede-09",signalDbm:-70,security:"wpa-psk",connected:false,saved:false},
  {ssid:"Rede-10",signalDbm:-75,security:"wpa-psk",connected:false,saved:false},
  {ssid:"Rede-11",signalDbm:-80,security:"wpa-psk",connected:false,saved:false},
  {ssid:"Rede-12",signalDbm:-85,security:"wpa-psk",connected:false,saved:false},
 ]});
 const manyNetworksWizard=mountFirstRunExperience(root,{...manyNetworks.ports});
 await click('next');
 if(document.querySelector('.ordax-first-run')?.dataset.firstRunStep!=='network')throw Error('Missing network step for long list');
 await delay();
 checks.networkListShowsAllTwelveStrongestFirst=[...document.querySelectorAll('.ordax-first-run-network-list [data-first-run-action="network-select"]')].map((button)=>button.dataset.firstRunSsid).join(',')==='Rede-01,Rede-02,Rede-03,Rede-04,Rede-05,Rede-06,Rede-07,Rede-08,Rede-09,Rede-10,Rede-11,Rede-12';
 manyNetworksWizard.destroy();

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
 const networkFeedbackNode=()=>document.querySelector('#ordax-first-run-network-feedback');
 checks.networkStatusListsNetworksInSignalOrder=networkListOrder()==='Casa-5G,Vizinho-2G'
  && networkCurrent().includes('Sem rede conectada');
 // P1 (lane4-77): the disconnected toolbar was only proved through the
 // combined text (`.includes`); the strong itself must read exactly
 // "Sem rede conectada" — the O2 mirror image for the disconnected case.
 checks.networkCurrentStrongReadsNoNetworkConnected=document.querySelector('.ordax-first-run-network-current strong')?.textContent==='Sem rede conectada';
 await click('network-scan');
 await delay();
 checks.networkScanRefreshesList=networkFixture.networkScanCalls===1
  && networkFeedback()==='Redes Wi-Fi atualizadas.'
  && networkListOrder()==='Casa-5G,Vizinho-2G';
 document.querySelector('[data-first-run-ssid="Casa-5G"]').click();await delay();
 // N2: the selected network button carries data-selected/aria-pressed true
 // and the unselected one false (first-run.mjs:546-547).
 const networkSelectedButton=()=>document.querySelector('[data-first-run-ssid="Casa-5G"]');
 const networkOtherButton=()=>document.querySelector('[data-first-run-ssid="Vizinho-2G"]');
 checks.networkSelectedButtonReadsSelected=networkSelectedButton()?.dataset.selected==='true'
  && networkSelectedButton()?.getAttribute('aria-pressed')==='true';
 checks.networkUnselectedButtonReadsUnselected=networkOtherButton()?.dataset.selected==='false'
  && networkOtherButton()?.getAttribute('aria-pressed')==='false';
 checks.networkSelectOpensPasswordForm=wifiPasswordField()!==null
  && document.querySelector('label[for="ordax-first-run-wifi-password"]')?.textContent==='Senha de Casa-5G'
  && document.querySelector('[data-first-run-action="network-password"]')?.getAttribute('aria-pressed')==='false';
 // The connect button renders with the password form; its label was never
 // read (only clicked, and its disabled state proved elsewhere).
 checks.networkConnectButtonReadsConnect=get('network-connect')?.textContent==='Conectar';
 // K5: the network-select handler ends by focusing the password field
 // (first-run.mjs:1689), after the render — the focus must survive the
 // re-render instead of staying on the list button.
 checks.networkSelectFocusesPasswordField=document.activeElement===wifiPasswordField()
  && wifiPasswordField()!==null;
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

 // AS2 (lane2-155): the empty-password validation branch sets the network
 // feedback tone to "attention" (first-run.mjs:1709). Lane4-6 proved the
 // text, aria-invalid, focus and 0 connect calls, never the tone.
 checks.networkEmptyPasswordToneIsAttention=document.querySelector('#ordax-first-run-network-feedback')?.dataset.surfaceFeedbackTone==='attention'
  && networkFeedback()==='Digite a senha da rede Wi-Fi.';
 typeWifiPassword('curta');
 await click('network-connect');
 await delay();
 checks.networkShortPasswordValidated=document.querySelector('.ordax-first-run')?.dataset.firstRunStep==='network'
  && networkFeedback()==='A senha precisa ter de 8 a 63 bytes UTF-8 (ou ser um PSK de 64 hexadecimais) e não pode conter caracteres de controle.'
  && wifiPasswordField()?.getAttribute('aria-invalid')==='true'
  && document.activeElement===wifiPasswordField()
  && networkFixture.networkConnectCalls===0;

 // AS3 (lane2-155): the short-password validation branch sets the network
 // feedback tone to "attention" (first-run.mjs:1718). Lane4-6 proved the
 // text, aria-invalid, focus and 0 connect calls, never the tone.
 checks.networkShortPasswordToneIsAttention=document.querySelector('#ordax-first-run-network-feedback')?.dataset.surfaceFeedbackTone==='attention'
  && networkFeedback()==='A senha precisa ter de 8 a 63 bytes UTF-8 (ou ser um PSK de 64 hexadecimais) e não pode conter caracteres de controle.';
 typeWifiPassword('senha-errada');
 await click('network-connect');
 await delay();
 checks.networkConnectWrongPasswordStaysOnNetwork=document.querySelector('.ordax-first-run')?.dataset.firstRunStep==='network'
  && networkFeedback().includes('não concluiu a autenticação WPA')
  && networkFixture.networkCurrentSsid===null
  && networkFixture.networkConnectCalls===1;
 // AU2 (lane2-170): the wrong-Wi-Fi-password connect tone in native — the
 // stay, the message and the one call were proved (main); nobody ever read
 // the tone. A failed connect sets networkFeedbackTone to "attention"
 // (first-run.mjs:1357-1358). Only the tone is pinned: in en-US this
 // message stays pt-BR (pt-only catalog, report-only).
 checks.networkConnectWrongPasswordToneIsAttention=document.querySelector('#ordax-first-run-network-feedback')?.dataset.surfaceFeedbackTone==='attention'
  && networkFeedback().includes('não concluiu a autenticação WPA')
  && networkFixture.networkConnectCalls===1;
 const networkFeedbackAttrs={role:networkFeedbackNode()?.getAttribute('role'),live:networkFeedbackNode()?.getAttribute('aria-live'),atomic:networkFeedbackNode()?.getAttribute('aria-atomic'),text:networkFeedback()};
 get('network-password').click();await delay();
 typeWifiPassword('senha-parcial');
 document.querySelector('[data-first-run-ssid="Casa-5G"]').click();await delay();
 checks.networkReselectKeepsPasswordDraft=wifiPasswordField()?.value==='senha-parcial'
  && document.querySelector('label[for="ordax-first-run-wifi-password"]')?.textContent==='Senha de Casa-5G';
 checks.networkReselectKeepsPasswordReveal=wifiPasswordField()?.type==='text'
  && document.querySelector('[data-first-run-action="network-password"]')?.getAttribute('aria-pressed')==='true';
 // R1: the network feedback node announces itself politely
 // (first-run.mjs:520-524, surface-feedback.mjs:3-12). The tone was
 // proved (lane2-32/4-54) and the password field's aria-describedby
 // pointing at the node was proved (lane2-47), but role/aria-live/
 // aria-atomic were never read. Mirror of the Q2 identity check
 // (lane4-83); read right after the WPA failure, before the good
 // password replaces the message.
 checks.networkFeedbackAnnouncesAssertively=networkFeedbackAttrs.role==='alert'
  && networkFeedbackAttrs.live==='assertive'
  && networkFeedbackAttrs.atomic==='true'
  && networkFeedbackAttrs.text==='O Wi-Fi não concluiu a autenticação WPA. Confira a senha e o modo de segurança do roteador.'
  && document.querySelector('.ordax-first-run')?.dataset.firstRunStep==='network';
 typeWifiPassword('senha-correta-8');
 await click('network-connect');
 await delay();
 checks.networkConnectCorrectPasswordConnects=document.querySelector('.ordax-first-run')?.dataset.firstRunStep==='network'
  && networkFeedback()==='Wi-Fi conectado.'
  && networkCurrent().includes('Conectado') && networkCurrent().includes('Casa-5G')
  && networkFixture.networkCurrentSsid==='Casa-5G'
  && networkFixture.networkConnectCalls===2
  && document.querySelector('[data-first-run-ssid="Casa-5G"]')?.disabled===true;

 // AS1 (lane2-155): the connect success branch keeps the "information"
 // tone (first-run.mjs:1344 sets it at connect start; only the failure
 // branch switches to "attention", :1357). The text "Wi-Fi conectado."
 // was already proved by lane4-2; no check ever read the tone.
 checks.networkConnectSuccessToneIsInformation=document.querySelector('#ordax-first-run-network-feedback')?.dataset.surfaceFeedbackTone==='information'
  && networkFeedback()==='Wi-Fi conectado.';
 // With a network connected the primary button reads "Continuar", not
 // "Continuar offline" (the label without a current SSID, proven by lane2-9).
 checks.networkConnectedNextReadsContinue=get('next')?.textContent.trim()==='Continuar';
 // The toolbar itself was never read exactly: the connect check above only
 // proves the current line contains both words. Pin the two nodes.
 checks.networkToolbarConnectedSpanReadsConnected=document.querySelector('.ordax-first-run-network-current span')?.textContent==='Conectado';
 checks.networkToolbarConnectedStrongReadsSsid=document.querySelector('.ordax-first-run-network-current strong')?.textContent==='Casa-5G';
 await click('next');
 checks.networkConnectedFlowReachesAccount=document.querySelector('.ordax-first-run')?.dataset.firstRunStep==='account';
 await finishLocal();
 checks.wifiPasswordNeverPersists=networkFixture.state.completed && networkFixture.writes.length===1
  && !JSON.stringify(networkFixture.writes).includes('senha-correta-8');
 networkFirst.destroy();
 // Typing in the Wi-Fi password field clears the client-side validation
 // feedback: the security form proves the same for PIN/password, the
 // network form did not.
 const networkTypingFixture=await fixture({network:true});
 const networkTypingWizard=mountFirstRunExperience(root,{...networkTypingFixture.ports});
 await click('next');
 if(document.querySelector('.ordax-first-run')?.dataset.firstRunStep!=='network')throw Error('Missing network step');
 await delay();
 document.querySelector('[data-first-run-ssid="Casa-5G"]').click();await delay();
 await click('network-connect');
 await delay();
 if(networkFeedback()!=='Digite a senha da rede Wi-Fi.')throw Error('Missing empty Wi-Fi password feedback');
 typeWifiPassword('s');
 await delay();
 checks.typingClearsWifiValidationFeedback=document.querySelector('.ordax-first-run')?.dataset.firstRunStep==='network'
  && networkFeedback()===''
  && document.querySelector('#ordax-first-run-network-feedback')===null
  && wifiPasswordField()?.getAttribute('aria-invalid')===null
  && wifiPasswordField()?.getAttribute('aria-describedby')===null
  && networkTypingFixture.networkConnectCalls===0;
 networkTypingWizard.destroy();


 // The identity is verified AFTER all prior awaited work and immediately
 // before saving (first-run.mjs:1590). A subject change that arrives
 // without a session notification — the refresh-only swap — is invisible
 // until that check: finishing with another subject signed in must
 // revoke to the account step without completing. Distinct from lane2-6
 // (session signs out during finish) and lane2-93 (local-only race).
 const subjectChangeFixture=await fixture({identity:true});
 let subjectChangeName='OrdaX inicial', subjectChangeRenameCalls=0;
 const subjectChangeProfile={
  schema:'ordax.device-profile-port/1',
  getSnapshot(){return {schema:'ordax.device-profile/1',devicePublicId:'ordax-12345678',displayName:subjectChangeName};},
  async rename(name){subjectChangeRenameCalls++;subjectChangeName=name;return this.getSnapshot();},
 };
 const subjectChangeWizard=mountFirstRunExperience(root,{...subjectChangeFixture.ports,deviceProfile:subjectChangeProfile});
 await reachAccount();
 await click('account-identity');await click('next');await click('next');await click('next');
 if(document.querySelector('.ordax-first-run')?.dataset.firstRunStep!=='ready')throw Error('Identity flow must lead to final review');
 const subjectChangeNameField=document.querySelector('[data-first-run-device-name]');
 if(subjectChangeNameField){subjectChangeNameField.value='Meu   OrdaX';subjectChangeNameField.dispatchEvent(new Event('input',{bubbles:true}));}
 subjectChangeFixture.onRefresh({state:'signed-in',subjectId:'owner-B',displayName:'Other Proof User'});
 await click('finish');await delay();await delay();
 checks.finishSubjectChangeRevokesToAccount=document.querySelector('.ordax-first-run')?.dataset.firstRunStep==='account'
  && !!get('account-local') && !subjectChangeFixture.state.completed && subjectChangeFixture.writes.length===0;
 checks.finishSubjectChangeShowsSessionMessage=document.querySelector('#ordax-first-run-identity-feedback')?.textContent.trim()==='A sessão da Conta OrdaX mudou. Entre novamente ou continue sem conta.';

 // AS7 (lane2-155): the finish-time subject-change revocation sets the
 // identity feedback tone to "attention" (first-run.mjs:1913). Lane4-139
 // proved the step, the text and 0 writes, never the tone.
 checks.finishSubjectChangeToneIsAttention=document.querySelector('#ordax-first-run-identity-feedback')?.dataset.surfaceFeedbackTone==='attention'
  && document.querySelector('#ordax-first-run-identity-feedback')?.textContent.trim()==='A sessão da Conta OrdaX mudou. Entre novamente ou continue sem conta.';
 checks.finishSubjectChangeRenameAppliedBeforeRevoke=subjectChangeRenameCalls===1 && subjectChangeName==='Meu OrdaX';
 subjectChangeWizard.destroy();

 // AS8 (lane2-155): while a scan is pending (held), the network feedback
 // keeps the "information" tone (first-run.mjs:1313). Lane2-130 proved
 // the buttons are disabled during the held scan and lane4-9 proved the
 // waiting message; no check ever read the tone.
 yield {...checks};
 const heldScanFixture=await fixture({network:true});
 let heldScanRelease=null;
 const heldScanPort={...heldScanFixture.ports.networkManagement,
  async scan(){
   const snapshot=await heldScanFixture.ports.networkManagement.status();
   await new Promise((resolve)=>{heldScanRelease=resolve;});
   return snapshot;}};
 const heldScanWizard=mountFirstRunExperience(root,{...heldScanFixture.ports,networkManagement:heldScanPort});
 await click('next');await delay();await delay();
 const heldScanClick=click('network-scan');
 await delay();await delay();
 checks.heldScanToneIsInformation=document.querySelector('#ordax-first-run-network-feedback')?.dataset.surfaceFeedbackTone==='information'
  && networkFeedback()==='Procurando redes Wi-Fi…'
  && get('network-scan')?.disabled===true;
 heldScanRelease();
 await heldScanClick;await delay();await delay();
 checks.heldScanReleaseToneIsInformation=document.querySelector('#ordax-first-run-network-feedback')?.dataset.surfaceFeedbackTone==='information'
  && networkFeedback()==='Redes Wi-Fi atualizadas.';
 heldScanWizard.destroy();

 // AT1 (lane2-164): on the network step the footer lives inside the step
 // panel, not the card — the only native step whose footer parent had no
 // proof (welcome/account/security/spaces/aura parents are pinned).
 const at1Fixture=await fixture({network:true});
 const at1Wizard=mountFirstRunExperience(root,at1Fixture.ports);
 await click('next');
 if(document.querySelector('.ordax-first-run')?.dataset.firstRunStep!=='network')throw Error('Missing AT1 network step');
 await delay();
 const at1Footer=get('next')?.closest('footer');
 checks.networkFooterParentIsStepPanel=at1Footer?.parentElement?.classList.contains('ordax-first-run-step-panel')===true
  && at1Footer?.parentElement?.classList.contains('ordax-first-run-card')===false;
 at1Wizard.destroy();

 // AT5 (lane2-164): Next stays enabled during a held scan — a slow
 // status, scan, or connection request must not prevent continuing
 // offline (networkPending never enters `busy`). The scan button
 // itself is pinned disabled while pending (lane2-27) and the list
 // buttons too (lane2-130); nobody pinned that Next stays enabled
 // in the same instant. Held scan is a port override in this block
 // (lane2-130 pattern), so the only dependency is lane4-2 (merged).
 const at5Fixture=await fixture({network:true});
 let at5ReleaseScan=null;
 const at5Port={...at5Fixture.ports.networkManagement,
  async scan(){
   const snapshot=await at5Fixture.ports.networkManagement.status();
   await new Promise((resolve)=>{at5ReleaseScan=resolve;});
   return snapshot;}};
 const at5Wizard=mountFirstRunExperience(root,{...at5Fixture.ports,networkManagement:at5Port});
 await click('next');await delay();
 if(document.querySelector('.ordax-first-run')?.dataset.firstRunStep!=='network')throw Error('Missing AT5 network step');
 const at5ScanClick=click('network-scan');await delay();
 checks.nextEnabledWhileScanPending=get('next')?.disabled===false
  && get('next')?.textContent==='Continuar offline'
  && get('network-scan')?.disabled===true
  && document.querySelector('.ordax-first-run')?.dataset.firstRunStep==='network';
 at5ReleaseScan?.();
 await at5ScanClick;await delay();
 checks.nextStillEnabledAfterScanCompletes=get('next')?.disabled===false
  && networkFeedback()==='Redes Wi-Fi atualizadas.'
  && get('network-scan')?.disabled===false;
 at5Wizard.destroy();

 // validateWifiCredentials enforces 8 to 63 UTF-8 bytes, with one
 // contract exception: a 64-hex-digit string is a raw PSK and is
 // accepted verbatim. The 64-byte rejection case below therefore
 // uses 'g' (not a hex digit); 'a'.repeat(64) would be a valid PSK
 // and would connect instead of validating. The smoke only
 // proved the short-password case. A 64-byte password must hit the same
 // validation message without calling connect, a 63-byte password must
 // pass validation so connect is attempted, and a 32-character string
 // of 2-byte characters (64 bytes) must also be rejected — the count is
 // in bytes, not characters.
 const wifiLimitFixture=await fixture({network:true});
 const wifiLimitFirst=mountFirstRunExperience(root,{...wifiLimitFixture.ports});
 await click('next');
 if(document.querySelector('.ordax-first-run')?.dataset.firstRunStep!=='network')throw Error('Missing network step');
 await delay();
 document.querySelector('[data-first-run-ssid="Casa-5G"]').click();await delay();
 typeWifiPassword('g'.repeat(64));
 await click('network-connect');
 await delay();
 checks.wifiPassword64BytesValidated=document.querySelector('.ordax-first-run')?.dataset.firstRunStep==='network'
  && networkFeedback()==='A senha precisa ter de 8 a 63 bytes UTF-8 (ou ser um PSK de 64 hexadecimais) e não pode conter caracteres de controle.'
  && wifiPasswordField()?.getAttribute('aria-invalid')==='true'
  && wifiLimitFixture.networkConnectCalls===0;
 typeWifiPassword('é'.repeat(32));
 await click('network-connect');
 await delay();
 checks.wifiPassword64BytesInMultibyteValidated=document.querySelector('.ordax-first-run')?.dataset.firstRunStep==='network'
  && networkFeedback()==='A senha precisa ter de 8 a 63 bytes UTF-8 (ou ser um PSK de 64 hexadecimais) e não pode conter caracteres de controle.'
  && wifiLimitFixture.networkConnectCalls===0;
 typeWifiPassword('a'.repeat(63));
 await click('network-connect');
 await delay();
 checks.wifiPassword63BytesPassesValidation=wifiLimitFixture.networkConnectCalls===1
  && !networkFeedback().includes('8 a 63 bytes')
  && document.querySelector('.ordax-first-run')?.dataset.firstRunStep==='network';
 wifiLimitFirst.destroy();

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
 yield {...checks};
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
 // A re-scan while the connect form is open must disable the form too:
 // the password field, the reveal and the connect button all follow
 // networkPending, not just the scan button and the network list.
 await click('network-scan');
 checks.networkScanDisablesConnectForm=wifiPasswordField()?.disabled===true
  && document.querySelector('[data-first-run-action="network-password"]')?.disabled===true
  && get('network-connect')?.disabled===true
  && get('network-scan')?.disabled===true;
 heldNetwork.releaseNetworkScan();
 await delay();
 checks.networkScanReleaseReenablesConnectForm=wifiPasswordField()?.disabled===false
  && document.querySelector('[data-first-run-action="network-password"]')?.disabled===false
  && get('network-connect')?.disabled===false
  && get('network-scan')?.disabled===false;
 typeWifiPassword('senha-correta-8');
 const connectClick=click('network-connect');
 await delay();
 checks.networkConnectShowsWaiting=networkFeedback()==='Conectando ao Wi-Fi…'
  && wifiPasswordField()?.disabled===true
  && document.querySelector('[data-first-run-action="network-password"]')?.disabled===true
  && get('network-connect')?.disabled===true;
 // The reverse direction is never asserted by lane4-9: while a connect
 // is in flight, the scan button and the network list must also be
 // disabled — they follow the same networkPending flag.
 checks.networkConnectDisablesScanAndList=get('network-scan')?.disabled===true
  && document.querySelector('[data-first-run-ssid="Casa-5G"]')?.disabled===true
  && document.querySelector('[data-first-run-ssid="Vizinho-2G"]')?.disabled===true;
 heldNetwork.releaseNetworkConnect();
 await connectClick;
 await delay();
 checks.networkConnectResolvesAfterWaiting=networkFeedback()==='Wi-Fi conectado.'
  && networkCurrent().includes('Conectado') && networkCurrent().includes('Casa-5G')
  && heldNetwork.networkConnectCalls===1;
 heldNetworkFirst.destroy();

 // A slow status, scan or connection request must not hold the user
 // hostage: the footer stays usable while the network is pending, so
 // the wizard can always continue offline (first-run.mjs renders the
 // footer from `busy`, which never includes networkPending).
 const pendingNetwork=await fixture({network:true,holdNetworkScan:true,holdNetworkConnect:true});
 const pendingNetworkFirst=mountFirstRunExperience(root,{...pendingNetwork.ports});
 await click('next');
 await delay();
 await click('network-scan');
 checks.networkPendingScanNextStaysEnabled=document.querySelector('.ordax-first-run')?.dataset.firstRunStep==='network'
  && get('next')?.disabled===false && get('next')?.textContent.trim()==='Continuar offline'
  && get('back')?.disabled===false
  && get('network-scan')?.textContent.trim()==='Aguarde…';
 pendingNetwork.releaseNetworkScan();
 await delay();
 document.querySelector('[data-first-run-ssid="Casa-5G"]').click();await delay();
 typeWifiPassword('senha-correta-8');
 const pendingConnectClick=click('network-connect');
 await delay();
 checks.networkPendingConnectNextStaysEnabled=document.querySelector('.ordax-first-run')?.dataset.firstRunStep==='network'
  && get('next')?.disabled===false && get('next')?.textContent.trim()==='Continuar offline'
  && get('back')?.disabled===false
  && get('network-connect')?.disabled===true;
 pendingNetwork.releaseNetworkConnect();
 await pendingConnectClick;
 await delay();
 pendingNetworkFirst.destroy();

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
// The scenario is an async generator that yields a snapshot of the checks
// map every 25 wizard blocks. The driver installs it once and then drives
// one slice per Runtime.evaluate, so a hang or a slow runner can only kill
// the slice in flight: every completed slice's checks are already here in
// the driver, and a stall names the slice and the last completed check
// instead of dying as one anonymous 240s "DevTools command timed out"
// with zero of the 900+ checks reported.
const SLICE_MS=60_000;
const MAX_SLICES=200;
const installExpression='window.__ordaxFirstRunSlices={gen:('+scenario.toString()+')('+JSON.stringify(modules)+','+JSON.stringify(css)+','+JSON.stringify(server.origin)+'),checks:{}};true';
const SLICE_STEP_EXPRESSION='(async()=>{const slices=window.__ordaxFirstRunSlices;const step=await slices.gen.next();if(step.done)return{done:true,result:step.value};slices.checks=step.value;return{done:false,checks:step.value};})()';
try {
 await runBrowser(async client=>{
  const evaluate=async(expression,slice)=>{
   let response;
   try {
    response=await client.send('Runtime.evaluate',{expression,awaitPromise:true,returnByValue:true,userGesture:true},{timeoutMs:SLICE_MS});
   } catch (error) {
    if(!/DevTools command timed out/.test(error.message))throw error;
    const names=Object.keys(lastChecks);
    throw Error('First-run smoke stalled in slice '+slice+': no completion for '+SLICE_MS+'ms; checks already reported: '+names.length+'; last completed check: '+(names.at(-1)??'none'));
   }
   if(response.exceptionDetails)throw Error('First-run slice '+slice+' failed: '+(response.exceptionDetails.exception?.description??response.exceptionDetails.text));
   return response.result?.value;
  };
  const startedAt=Date.now();
  let lastChecks={};
  await evaluate(installExpression,0);
  let result=null;
  for(let slice=1;slice<=MAX_SLICES;slice++){
   const step=await evaluate(SLICE_STEP_EXPRESSION,slice);
   if(step?.done){result=step.result;break;}
   lastChecks=step?.checks??{};
   const names=Object.keys(lastChecks);
   console.log('ORDAX_FIRST_RUN_SLICE='+slice+' checks='+names.length+' last='+(names.at(-1)??'none'));
  }
  if(!result)throw Error('First-run smoke exceeded '+MAX_SLICES+' slices without completing');
  console.log('ORDAX_FIRST_RUN_EVALUATE_MS='+(Date.now()-startedAt));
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
