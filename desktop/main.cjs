'use strict';
// Windows Electron host owned by ordax-os/desktop; Native and Surface share this OS commit.
const { app, BrowserWindow, WebContentsView, ipcMain, session, Menu, Tray, shell, dialog, powerMonitor, screen } = require('electron');
const { createDesktopBackgroundLifecycle } = require('./background-lifecycle.cjs');
const { createDesktopBrowserHost } = require('./browser-host.cjs');
const { join, resolve, isAbsolute, basename } = require('node:path');
const { randomBytes } = require('node:crypto');
const { mkdirSync, createWriteStream, existsSync, readFileSync } = require('node:fs');
const { resolveTemplate, runtimeStateDirectory } = require('./runtime.cjs');
const { chooseBootVersion, confirmHealthy, rejectCandidate, stageMain, desktopFirstRunComplete, createDesktopIdleActivation, createDesktopWindowIdleTracker, readState, retireHealthyPrevious, unpin } = require('./dev-update.cjs');
const { startHost, stopHost, watchHostAfterReady, canAutoRelaunchHost } = require('./host.cjs');
const { createDesktopHealthRecorder, DESKTOP_HEALTH_STAGES } = require('./desktop-health.cjs');
const { createDesktopInstance } = require('./desktop-instance.cjs');
const { createDesktopMainHeartbeat, detectPreviousInstanceUnclean } = require('./desktop-main-heartbeat.cjs');
const { createDesktopSessionAttestation } = require('./desktop-session.cjs');
const { readDesktopWindowLayout,desktopMinimumWindowSize,
  reconcileDesktopWindowDisplayChange,readDesktopWindowPreference,
  fitDesktopWindowPreference,
  createDesktopWindowLayoutPersistence } = require('./window-layout.cjs');
const { verifyBundledNativeReceipt } = require('./native-build.cjs');
const { resolveInstalledPowerHelper } = require('./power-helper.cjs');
const { isTrustedNativeRequest,isNativeStateRoute } = require('./native-grant-frame.cjs');
let window=null, runtime=null, stream=null, browserHost=null, backgroundLifecycle=null, nativeSurfaceMounted=false, initialUpdateTimer=null, updateTimer=null, activationTimer=null, sessionRefreshTimer=null, staging=false, idleActivation=null, health=null, instance=null, mainHeartbeat=null;
let quitting=false,disarmNativeHostExit=null;
let nativeShutdownRetryTimer=null,nativeShutdownRetryCount=0;
const nativeBootAbort=new AbortController();
// A normal close, a health recovery, and an update relaunch are distinct events.
// Never infer a crash solely from the absence of a running Electron process.
let shutdownReason='unclassified';
const HOST_RECOVERY_ARG='--ordax-native-host-recovery-once';
const PRODUCT='/system/composition/native/index.html';
// Explicit stable per-user storage must be set before the instance lock or any
// Electron internal service can resolve a path from the npm package name.
app.setName('OrdaX OS Desktop Dev');
// An installed smoke must not load the real user's account/files or
// desktop-dev-update-state.json. This is a profile selector only, never a
// different OrdaX runtime, Surface, updater or product channel.
const devProfile = process.env.ORDAX_DESKTOP_TEST_PROFILE === '1';
// Installing the Windows-only unsigned Desktop Dev package opts in to its
// OS-verified development Runtime candidate across ordinary Windows starts.
// Do not create another preference or agent; explicit environment overrides
// still win. Stable and the isolated smoke profile never gain this grant.
// The Native Supervisor independently checks enrollment, exact binary hash,
// dev-only evidence and release state; remote MCP grants remain Platform-owned.
if(process.platform==='win32' && app.isPackaged && !devProfile &&
    require('./package.json').name==='ordax-os-desktop-dev' &&
    process.env.ORDAX_DESKTOP_MCP_DEV === undefined)
  process.env.ORDAX_DESKTOP_MCP_DEV='1';
const localDevelopment = !app.isPackaged && process.env.ORDAX_DESKTOP_LOCAL_DEV === '1';
// Direct source execution uses the canonical Owner Dev profile, but it still
// needs the same verified OS/Surface preparation as the isolated HMR launcher.
// Reuse the one prepare() owner; never copy Surface source into Desktop.
if(!app.isPackaged && !devProfile && !localDevelopment) {
  const surfaceRoot=require('./local-dev.cjs').prepare();
  process.env.ORDAX_DESKTOP_SURFACE_ROOT=surfaceRoot;
}
const explicitTestDirectory = process.env.ORDAX_DESKTOP_TEST_PROFILE_DIR || '';
// Smoke tests on an already-used Windows machine need a unique directory,
// regardless of whether Electron resolves appData from Windows known folders
// or from APPDATA. Never permit the override for a normal Desktop launch.
if (explicitTestDirectory && (!devProfile || !isAbsolute(explicitTestDirectory) ||
    basename(resolve(explicitTestDirectory)) !== 'OrdaX OS Desktop Dev Test')) {
  throw Error('Unsafe isolated Desktop test profile path');
}
const desktopUserData = explicitTestDirectory
  ? resolve(explicitTestDirectory)
  : join(app.getPath('appData'),devProfile ? 'OrdaX OS Desktop Dev Test'
    : localDevelopment ? 'OrdaX OS Desktop Local Development' : 'OrdaX OS Desktop Dev');
mkdirSync(desktopUserData,{recursive:true});
app.setPath('userData',desktopUserData);
if (process.platform==='win32') app.setAppUserModelId('dev.ordax.os.desktop');
const primaryInstance=app.requestSingleInstanceLock();
if(!primaryInstance)app.quit();
else app.on('second-instance',()=>{if(backgroundLifecycle?.show())return;if(window&&!window.isDestroyed()){if(window.isMinimized())window.restore();if(!window.isVisible())window.show();window.focus();}});
function log(message) {
  const line=new Date().toISOString()+' '+String(message)+'\n';
  stream?.write(line);
  process.stderr.write(line);
}
function status(message) {
  if(!window || window.isDestroyed())return Promise.resolve();
  const safe=String(message).replaceAll('&','&amp;').replaceAll('<','&lt;').replaceAll('>','&gt;');
  const navigation=window.loadURL('data:text/html;charset=utf-8,'+encodeURIComponent(
    '<!doctype html><html lang="pt-BR"><head><meta charset="utf-8"><meta http-equiv="Content-Security-Policy" content="default-src \'none\'; style-src \'unsafe-inline\'"><title>OrdaX OS Desktop Dev</title></head><body style="background:#101820;color:white;font:16px Segoe UI,Arial,sans-serif;margin:8%"><main><h1>OrdaX OS Desktop Dev</h1><p>'+safe+'</p></main></body></html>'
  ));
  // A later Native navigation must never race with this splash load. A
  // transient status navigation may still fail on shutdown; do not leak an
  // unhandled Electron rejection from callers displaying an error state.
  navigation.catch(error=>log('Desktop status page unavailable: '+String(error?.message??error)));
  return navigation;
}
// Menu copy has pt-BR and en-US tables, matching the supported product
// locales; any en* system locale uses the en-US copy and any other locale
// falls back to the pt-BR source copy. The Surface locale preference
// is not read here: the shell menu follows the OS locale
// (app.getLocale(), valid once the app is ready, as when menu() is called).
// Keep this table outside navigationPolicy()..menu(): host-startup tests
// slice that span and evaluate it as a single function expression.
const MENU_COPY={
  'pt-BR':{reload:'Recarregar interface',logs:'Abrir logs',
    checkUpdates:'Verificar atualizações Dev',resumeUpdates:'Retomar atualizações Dev',
    quit:'Sair',edit:'Editar',undo:'Desfazer',redo:'Refazer',cut:'Recortar',
    copy:'Copiar',paste:'Colar',selectAll:'Selecionar tudo',view:'Exibir',
    resetZoom:'Zoom padrão',zoomIn:'Aumentar zoom',zoomOut:'Diminuir zoom',
    development:'Desenvolvimento',devTools:'Ferramentas de desenvolvimento'},
  'en-US':{reload:'Reload interface',logs:'Open logs',
    checkUpdates:'Check for Dev updates',resumeUpdates:'Resume Dev updates',
    quit:'Quit',edit:'Edit',undo:'Undo',redo:'Redo',cut:'Cut',
    copy:'Copy',paste:'Paste',selectAll:'Select all',view:'View',
    resetZoom:'Reset zoom',zoomIn:'Zoom in',zoomOut:'Zoom out',
    development:'Development',devTools:'Developer tools'},
};
function navigationPolicy() {
  // Install once before any Native document loads. A provisional splash or
  // an unverified redirect has no authority to open external applications.
  // Electron emits 'will-redirect' separately from 'will-navigate'.
  let allowedOrigin=null;
  const setTrustedOrigin=base=>{
    if(base===null){allowedOrigin=null;return;}
    const target=new URL(base);
    if(target.protocol!=='http:' || target.hostname!=='127.0.0.1' ||
       !target.port || target.username || target.password ||
       target.pathname!=='/' || target.search || target.hash)
      throw TypeError('Native navigation requires exact loopback host origin');
    allowedOrigin=target.origin;
  };
  const fromNative=()=>{
    if(!allowedOrigin || window.webContents.isDestroyed?.())return false;
    try{return new URL(window.webContents.getURL()).origin===allowedOrigin;}
    catch{return false;}
  };
  const external=url=>{
    try {
      const target=new URL(url);
      if(target.protocol!=='https:')return;
      // Electron returns a Promise here. Windows can reject URL association
      // or the shell launch; don't let that rejection crash the Native host.
      try {
        void Promise.resolve(shell.openExternal(target.href))
          .catch(error=>log('System browser launch failed: '+String(error?.message??error)));
      }catch(error){
        log('System browser launch failed: '+String(error?.message??error));
      }
    } catch { /* Unsafe navigation stays blocked */ }
  };
  const guardNavigation=(event,legacyUrl,{redirect=false}={})=>{
    if(event?.isMainFrame===false)return;
    // Electron 40 provides the destination on the event itself. Accept the
    // old tuple only for compatibility with earlier Dev installations.
    const destination=typeof event?.url==='string'?event.url:legacyUrl;
    try {
      if(allowedOrigin && new URL(destination).origin===allowedOrigin)return;
    } catch {}
    event.preventDefault();
    // Never open a browser automatically from a server redirect, an iframe
    // navigation or a splash/foreign document.
    if(!redirect && fromNative())external(destination);
  };
  window.webContents.on('will-navigate',(event,url)=>guardNavigation(event,url));
  window.webContents.on('will-redirect',(event,url)=>
    guardNavigation(event,url,{redirect:true}));
  window.webContents.setWindowOpenHandler(({url})=>{
    if(fromNative())external(url);
    return {action:'deny'};
  });
  return Object.freeze({setTrustedOrigin});
}
function menu(userData) {
  const copy=String(app.getLocale()??'').toLowerCase().startsWith('en')
    ? MENU_COPY['en-US'] : MENU_COPY['pt-BR'];
  Menu.setApplicationMenu(Menu.buildFromTemplate([
    {label:'OrdaX',submenu:[
      {label:copy.reload,accelerator:'Ctrl+R',click:()=>window?.webContents.reload()},
      {label:copy.logs,click:()=>shell.openPath(join(userData,'desktop.log'))},
      ...(app.isPackaged ? [
        {type:'separator'},
        {label:copy.checkUpdates,click:()=>void stageInBackground(userData,resolveTemplate(__dirname,process.resourcesPath,true))},
        {label:copy.resumeUpdates,click:()=>{
          try {unpin(userData);void stageInBackground(userData,resolveTemplate(__dirname,process.resourcesPath,true));}
          catch(error){log('Update unpin failed: '+error.message);}
        }},
      ] : []),
      {type:'separator'},{role:'quit',label:copy.quit},
    ]},
    {label:copy.edit,submenu:[
      {role:'undo',label:copy.undo},
      {role:'redo',label:copy.redo},
      {type:'separator'},
      {role:'cut',label:copy.cut},
      {role:'copy',label:copy.copy},
      {role:'paste',label:copy.paste},
      {role:'selectAll',label:copy.selectAll},
    ]},
    {label:copy.view,submenu:[
      {role:'resetZoom',label:copy.resetZoom},
      {role:'zoomIn',label:copy.zoomIn},
      {role:'zoomOut',label:copy.zoomOut},
    ]},
    {label:copy.development,submenu:[
      {label:copy.devTools,accelerator:'Ctrl+Shift+I',
        click:()=>window?.webContents.toggleDevTools()},
    ]},
  ]));
}
function nativeBuiltAssetsFor(root, template) {
  // The build is generated from exactly the selected source revision.
  // Never show an old Desktop bundle as a freshly updated checkout.
  const built = app.isPackaged
    ? root===template ? join(template,'desktop-assets')
      : join(root,'out','windows-desktop-native')
    : process.env.ORDAX_DESKTOP_TEST_BUILT_ASSETS==='1'
      ? join(root,'out','windows-desktop-native') : null;
  if (!built) return null;
  if (app.isPackaged && root===template && !verifyBundledNativeReceipt(template,built))
    throw Error('Bundled Windows Native assets lack exact OS and Surface provenance');
  const html=join(built,'system','composition','native','index.html');
  if (!existsSync(html)) {
    if (app.isPackaged && root===template) throw Error('Packaged canonical Native bundle missing');
    return null;
  }
  return built;
}
const FILE_ROUTES=new Set([
  '/__ordax/native/files','/__ordax/native/trash',
  '/__ordax/native/file-content','/__ordax/native/file-import',
  '/__ordax/native/file-export','/__ordax/native/image-preview',
  '/__ordax/native/media-preview','/__ordax/native/document-preview',
]);
function authorizeDesktopFileRequests(browserWindow,base,fileToken,localSessionToken,nativeSessionToken,deviceProfileToken,stateToken,observationToken,localAiToken,surfaceReportToken) {
  // The Electron shell lives in app.asar, while the canonical OS runtime is
  // installed under resources/runtime-template. Never import ../../system
  // from the shell's asar location or duplicate the route owner in the shell.
  const template=resolveTemplate(__dirname,process.resourcesPath,app.isPackaged);
  const { OBSERVATION_ROUTES }=require(join(template,'system','adapters',
    'desktop','observation-grant.cjs'));
  const permittedOrigin=new URL(base).origin;
  // The secret never enters the renderer or a browser cookie. Only the
  // canonical main frame of the verified Surface receives any native grant:
  // same-WebContents iframes and external Chromium tabs are not principals.
  browserWindow.webContents.session.webRequest.onBeforeSendHeaders(
    {urls:['http://127.0.0.1/*']},
    (details,callback)=>{
      const headers={...details.requestHeaders};
      // Strip any renderer-supplied fake grant first, even if the route is
      // untrusted. Only the owning Electron WebContents may receive secrets.
      for(const key of Object.keys(headers)){
        if(/^(x-ordax-file-token|x-ordax-local-session-token|x-ordax-session-token|x-ordax-device-profile-token|x-ordax-desktop-state-token|x-ordax-observation-token|x-ordax-local-ai-token|x-ordax-surface-report-token)$/i.test(key))delete headers[key];
      }
      try {
        const target=new URL(details.url);
        const trusted=isTrustedNativeRequest({
          details,contentsId:browserWindow.webContents.id,
          mainFrame:browserWindow.webContents.mainFrame,
          activeUrl:browserWindow.webContents.getURL(),
          allowedOrigin:permittedOrigin,
        });
        if(trusted && FILE_ROUTES.has(target.pathname))headers['X-OrdaX-File-Token']=fileToken;
        if(trusted && target.pathname==='/__ordax/native/local-session')
          headers['X-OrdaX-Local-Session-Token']=localSessionToken;
        if(trusted && target.pathname==='/__ordax/native/session')
          headers['X-OrdaX-Session-Token']=nativeSessionToken;
        if(trusted && target.pathname==='/__ordax/native/device-profile')
          headers['X-OrdaX-Device-Profile-Token']=deviceProfileToken;
        if(trusted && isNativeStateRoute(target.pathname))
          headers['X-OrdaX-Desktop-State-Token']=stateToken;
        if(trusted && ['/__ordax/native/desktop-surface-state',
                       '/__ordax/native/desktop-surface-command',
                       '/__ordax/native/desktop-surface-receipt',
                        '/__ordax/native/desktop-intelligence-command',
                        '/__ordax/native/desktop-intelligence-result'].includes(target.pathname))
          headers['X-OrdaX-Surface-Report-Token']=surfaceReportToken;
        if(trusted && OBSERVATION_ROUTES.includes(target.pathname))
          headers['X-OrdaX-Observation-Token']=observationToken;
        if(trusted && target.pathname.startsWith('/__ordax/native/local-ai/'))
          headers['X-OrdaX-Local-AI-Token']=localAiToken;
      } catch {}
      callback({requestHeaders:headers});
    }
  );
}
async function assertDesktopFileSpaceSmoke(browserWindow) {
  if(process.env.ORDAX_DESKTOP_FILE_SMOKE!=='1')return;
  const result=await browserWindow.webContents.executeJavaScript(
    "(async()=>{const paths=['/__ordax/native/files?path=%2F','/__ordax/native/trash'];"+
    "return Promise.all(paths.map(async p=>{const r=await fetch(p,{credentials:'same-origin',cache:'no-store'});"+
    "if(!r.ok)return {status:r.status};const data=await r.json();"+
    "return {status:r.status,entries:Array.isArray(data.entries),path:data.path??null};}));})()"
  );
  if(result.length!==2 || !result.every(x=>x.status===200 && x.entries) ||
     result[0].path!=='/') {
    throw Error('Canonical Windows Files were not accessible through Electron Surface');
  }
  log('DESKTOP_FILE_SPACE_SMOKE=PASS');
  const localSession=await browserWindow.webContents.executeJavaScript(
    "(async()=>{const r=await fetch('/__ordax/native/local-session',"+
    "{cache:'no-store',credentials:'same-origin'});"+
    "if(!r.ok)return {status:r.status};"+
    "const s=await r.json();return {status:r.status,...s};})()"
  );
  if(localSession.status!==200 || localSession.schema!=='ordax.local-session/1' ||
     localSession.state!=='unlocked' || localSession.credentialConfigured!==false ||
     localSession.protectionScope!=='surface-session-not-storage-encryption') {
    throw Error('Trusted Electron Surface cannot read canonical Windows local session');
  }
  log('DESKTOP_LOCAL_SESSION_TRUSTED_SURFACE_SMOKE=PASS');
  const diagnostic=await browserWindow.webContents.executeJavaScript(
    "(async()=>{const s=await fetch('/__ordax/native/session',"+
    "{credentials:'same-origin',cache:'no-store'});"+
    "if(!s.ok)return {sessionStatus:s.status};const payload=await s.json();"+
    "const sha=new URL(location.href).searchParams.get('source');"+
    "const r=await fetch('/__ordax/native/client-diagnostic',"+
    "{method:'POST',credentials:'same-origin',"+
    "headers:{'Content-Type':'application/json','X-OrdaX-Diagnostic-Token':payload.diagnosticToken},"+
    "body:JSON.stringify({sourceSha:sha,stage:'desktop-install-smoke',errorName:'Error',source:''})});"+
    "return {sessionStatus:s.status,reportStatus:r.status,sha,hasToken:typeof payload.diagnosticToken==='string'};})()"
  );
  if(diagnostic.sessionStatus!==200 || diagnostic.reportStatus!==204 ||
    diagnostic.hasToken!==true || !/^[0-9a-f]{40}$/.test(diagnostic.sha)) {
    throw Error('Trusted Electron Surface cannot submit a verified Native client diagnostic');
  }
  log('DESKTOP_NATIVE_DIAGNOSTIC_TRUSTED_SURFACE_SMOKE=PASS');
  const deviceProfile=await browserWindow.webContents.executeJavaScript(
    "(async()=>{const url='/__ordax/native/device-profile';"+
    "const first=await fetch(url,{cache:'no-store',credentials:'same-origin'});"+
    "if(!first.ok)return {readStatus:first.status};"+
    "const initial=await first.json();"+
    "const put=async name=>fetch(url,{method:'POST',credentials:'same-origin',"+
    "headers:{'Content-Type':'application/json'},"+
    "body:JSON.stringify({displayName:name})});"+
    "const renamed=await put('Desktop Teste');"+
    "if(!renamed.ok)return {readStatus:first.status,renameStatus:renamed.status};"+
    "const changed=await renamed.json();"+
    "const restored=await put(initial.displayName);"+
    "const final=restored.ok?await restored.json():{};"+
    "return {readStatus:first.status,renameStatus:renamed.status,"+
    "restoreStatus:restored.status,initial,changed,final};})()"
  );
  if(deviceProfile.readStatus!==200 || deviceProfile.renameStatus!==200 ||
    deviceProfile.restoreStatus!==200 ||
    !/^ordax-[0-9a-f]{32}$/.test(deviceProfile.initial?.devicePublicId??'') ||
    deviceProfile.changed?.displayName!=='Desktop Teste' ||
    deviceProfile.final?.displayName!==deviceProfile.initial?.displayName ||
    deviceProfile.final?.devicePublicId!==deviceProfile.initial?.devicePublicId) {
    throw Error('Trusted Electron Surface cannot read and rename canonical OrdaX device profile');
  }
  log('DESKTOP_DEVICE_PROFILE_TRUSTED_SURFACE_SMOKE=PASS');
  const privateState=await browserWindow.webContents.executeJavaScript(
    "(async()=>{const paths=['/__ordax/native/first-run',"+
    "'/__ordax/native/preferences','/__ordax/native/first-run-cursor',"+
    "'/__ordax/native/space-selection'];"+
    "const values=await Promise.all(paths.map(async p=>{"+
    "const r=await fetch(p,{cache:'no-store',credentials:'same-origin'});"+
    "return {status:r.status,body:r.ok?await r.json():null};}));"+
    "return values.map(v=>({status:v.status,valid:v.body!==null}));})()"
  );
  if(privateState.length!==4 || !privateState.every(value=>value.status===200 && value.valid)){
    throw Error('Trusted Electron Surface cannot read canonical state with host authorization');
  }
  log('DESKTOP_PRIVATE_STATE_TRUSTED_SURFACE_SMOKE=PASS');
  const wlanRead=await browserWindow.webContents.executeJavaScript(
    "(async()=>{const session=await fetch('/__ordax/native/session',"+
    "{cache:'no-store',credentials:'same-origin'});"+
    "if(!session.ok)return {status:session.status};"+
    "const s=await session.json();"+
    "if(!/^[0-9a-f]{64}$/.test(s.networkToken??''))return {status:0};"+
    "const r=await fetch('/__ordax/native/network-management',"+
    "{cache:'no-store',credentials:'same-origin',headers:{'X-OrdaX-Network-Token':s.networkToken}});"+
    "return {status:r.status,snapshot:r.ok?await r.json():null};})()"
  );
  if(![200,503].includes(wlanRead.status) ||
    (wlanRead.status===200 &&
      (wlanRead.snapshot?.wifiInterface!==null ||
       wlanRead.snapshot?.unavailableReason!=='no-wlan-interface' ||
       wlanRead.snapshot?.networks?.length!==0 ||
       wlanRead.snapshot?.currentSsid!==null ||
       wlanRead.snapshot?.savedSsid!==null))) {
    throw Error('Installed Desktop WLAN discovery invents connectivity or bypasses the Native session');
  }
  log('DESKTOP_WLAN_DISCOVERY_TRUSTED_SURFACE_SMOKE=PASS');
  const displayRead=await browserWindow.webContents.executeJavaScript(
    "(async()=>{const s=await fetch('/__ordax/native/session',"+
    "{credentials:'same-origin',cache:'no-store'});"+
    "if(!s.ok)return {sessionStatus:s.status};const session=await s.json();"+
    "const token=session.displayOutputsToken;"+
    "if(!/^[0-9a-f]{64}$/.test(token??''))return {sessionStatus:200,status:0};"+
    "const headers={'X-OrdaX-Display-Token':token};"+
    "const res=await fetch('/__ordax/native/display-outputs',"+
    "{credentials:'same-origin',cache:'no-store',headers});"+
    "const body=res.ok?await res.json():null;"+
    "const denied=await fetch('/__ordax/native/display-outputs',"+
    "{method:'POST',credentials:'same-origin',headers:{...headers,'Content-Type':'application/json'},"+
    "body:JSON.stringify({action:'preview',outputId:'DISPLAY1',modeId:'1920x1080@60'})});"+
    "return {sessionStatus:200,status:res.status,body,postStatus:denied.status};})()"
  );
  if(displayRead.sessionStatus!==200 || displayRead.postStatus!==503 ||
     ![200,503].includes(displayRead.status) ||
     (displayRead.status===200 && (
       displayRead.body?.schema!=='ordax.display-outputs/1' ||
       displayRead.body.available!==true ||
       !Array.isArray(displayRead.body.outputs) ||
       !displayRead.body.outputs.length ||
       displayRead.body.preview!==null ||
       !displayRead.body.outputs.every(output=>output.enabled===true &&
         output.modes?.length===1 && output.modes[0].current===true &&
         output.currentModeId===output.modes[0].id &&
         output.modes[0].refreshHz>0)))) {
    throw Error('Windows real display current modes unavailable or unsafe in trusted Surface');
  }
  log(displayRead.status===200?
    'DESKTOP_DISPLAY_CURRENT_MODE_TRUSTED_SURFACE_SMOKE=PASS':
    'DESKTOP_DISPLAY_MODE_HEADLESS_UNAVAILABLE=EXPECTED');
  // Prove the real Native providers still serve the installed Surface,
  // without making localhost directly authorized in the NSIS smoke.
  const observations=await browserWindow.webContents.executeJavaScript(
    "(async()=>{const paths=['/__ordax/native/network-status',"+
    "'/__ordax/native/metrics','/__ordax/native/update',"+
    "'/__ordax/native/update-history','/__ordax/desktop/recovery',"+
    "'/__ordax/native/power-status'];"+
    "return Promise.all(paths.map(async path=>{const res=await fetch(path,"+
    "{cache:'no-store',credentials:'same-origin'});"+
    "return {status:res.status,body:res.ok?await res.json():null};}));})()"
  );
  if(observations.length!==6 || !observations.every(x=>x.status===200 && x.body!==null)
     || !Array.isArray(observations[0].body.interfaces)
     || !(observations[1].body.memoryTotalBytes>0)
     || !observations[2].body.sourceSha
     || !Array.isArray(observations[3].body.releases)
     || !Array.isArray(observations[3].body.applications)
     || !('battery' in observations[5].body)
     || !('externalPower' in observations[5].body)) {
    throw Error('Trusted Electron Surface cannot read real canonical Native host observations');
  }
  log('DESKTOP_OBSERVATION_TRUSTED_SURFACE_SMOKE=PASS');
}
async function assertNativeShellMounted(browserWindow) {
  const started=Date.now(),deadline=started+90000;
  let previous='';let last=null;
  while(Date.now()<deadline && !browserWindow.isDestroyed()) {
    const result=await browserWindow.webContents.executeJavaScript(
      "({count:document.querySelector('#ordax-root')?.childElementCount||0,"+
      "phase:document.querySelector('#ordax-boot-screen')?.dataset.state||'missing',"+
      "status:document.querySelector('[data-ordax-boot-status]')?.textContent?.slice(0,150)||'',"+
      "ready:document.readyState,script:!!document.querySelector('script[src]'),"+
      "milestone:document.documentElement.dataset.ordaxNativeMilestone||'module-not-evaluated',"+
      "resources:performance.getEntriesByType('resource').length,url:location.pathname})"
    );
    last=result;
    const current=[result.phase,result.count,result.status,result.ready,result.milestone,result.resources].join('|');
    if(current!==previous){
      log('Native mount observation '+Math.round((Date.now()-started)/1000)+'s: '+current.slice(0,280));
      previous=current;
    }
    if(result.phase==='error')throw Error('Canonical Native composition boot failed: '+result.status);
    if(result.count>0 && result.phase==='ready') {
      const bridge=await browserWindow.webContents.executeJavaScript(
        "typeof window.ordaxDesktopBrowser?.postMessage === 'function'"
      );
      if(!bridge)throw Error('OrdaX Native Internet browser bridge is unavailable');
      return true;
    }
    await new Promise(resolve=>setTimeout(resolve,450));
  }
  throw Error('Canonical Native composition not mounted within 90s; last='+JSON.stringify(last).slice(0,400));
}
// CI-only installed .exe proof: the real packaged Native Host, real GGUF and
// one trusted Electron Surface must produce a nonempty CPU inference response.
// This never changes production startup, user data or provider selection.
async function assertDesktopLocalAiSmoke(browserWindow) {
  // A missing installed GGUF must remain a truthful 503, without preventing
  // the actual Electron/Native Surface from booting in the isolated profile.
  if(process.env.ORDAX_DESKTOP_AURA_FAILURE_SMOKE === '1') {
    const statuses=await browserWindow.webContents.executeJavaScript(
      "(async()=>{const statuses=[];for(let i=0;i<3;i++){"+
      "const r=await fetch('/__ordax/native/local-ai/v1/models',"+
      "{credentials:'same-origin',cache:'no-store'});statuses.push(r.status);"+
      "await new Promise(resolve=>setTimeout(resolve,300));}return statuses})()"
    );
    if(statuses.length!==3 || statuses.some(code=>code!==503))
      throw Error('Installed Desktop did not fail closed on missing GGUF');
    log('DESKTOP_LOCAL_AI_MISSING_MODEL_FAIL_CLOSED=PASS');
    return;
  }
  if(process.env.ORDAX_DESKTOP_AURA_SMOKE !== '1') return;
  const deadline=Date.now()+180000;
  let discovered=null;
  while(Date.now()<deadline) {
    const value=await browserWindow.webContents.executeJavaScript(
      "(async()=>{try{const r=await fetch('/__ordax/native/local-ai/v1/models',"+
      "{cache:'no-store',credentials:'same-origin'});"+
      "return {status:r.status,model:r.ok?(await r.json())?.data?.[0]?.id:null};}"+
      "catch{return {status:0}}})()"
    );
    if(value.status===200 && typeof value.model==='string' && value.model) {
      discovered=value.model;
      break;
    }
    await new Promise(resolve=>setTimeout(resolve,1500));
  }
  if(!discovered) throw Error('Verified installed Windows Aura never exposed a real model');
  const outcome=await browserWindow.webContents.executeJavaScript(
    "(async()=>{const res=await fetch('/__ordax/native/local-ai/v1/chat/completions',"+
    "{method:'POST',credentials:'same-origin',headers:{'Content-Type':'application/json'},"+
    "body:JSON.stringify({model:"+JSON.stringify(discovered)+","+
    "messages:[{role:'user',content:'Responda com uma palavra em portugues.'}],"+
    "max_tokens:32,stream:false})});"+
    "const v=res.ok?await res.json():null;"+
    "return {status:res.status,model:v?.model??null,"+
    "answer:v?.choices?.[0]?.message?.content??null};})()"
  );
  if(outcome.status!==200 || (outcome.model && outcome.model!==discovered) ||
     typeof outcome.answer!=='string' || !outcome.answer.trim())
    throw Error('Installed Windows Aura failed to generate local inference');
  log('DESKTOP_LOCAL_AI_REAL_GGUF_SMOKE=PASS');
}
// CI-only proof: the renderer sends the same typed command as Internet,
// and the isolated Chromium host must instantiate and close an actual view.
async function assertDesktopInternetSmoke(browserWindow,host) {
  if(process.env.ORDAX_DESKTOP_BROWSER_SMOKE!=='1')return;
  const id='ordax-ci-internet';
  await browserWindow.webContents.executeJavaScript(
    "window.ordaxDesktopBrowser.postMessage(JSON.stringify({type:'tab.open',tabId:'ordax-ci-internet',url:'about:blank'}))"
  );
  const deadline=Date.now()+10000;
  while(Date.now()<deadline) {
    const tabs=host.getSnapshot().tabs;
    if(tabs.some(tab=>tab.id===id && tab.url==='about:blank')) {
      await browserWindow.webContents.executeJavaScript(
        "window.ordaxDesktopBrowser.postMessage(JSON.stringify({type:'tab.close',tabId:'ordax-ci-internet'}))"
      );
      const closeDeadline=Date.now()+3000;
      while(Date.now()<closeDeadline) {
        if(!host.getSnapshot().tabs.some(tab=>tab.id===id)){
          log('DESKTOP_INTERNET_SMOKE=PASS');
          return;
        }
        await new Promise(resolve=>setTimeout(resolve,50));
      }
      throw Error('Internet smoke tab did not close');
    }
    await new Promise(resolve=>setTimeout(resolve,75));
  }
  throw Error('Canonical Internet bridge could not instantiate isolated Chromium tab');
}
// Do not invent a second updater. The existing ordax-pull Git-main staging
// transaction is the single Desktop Dev source materializer; this is only
// the safe handoff to the already health-gated Electron boot supervisor.
async function stageInBackground(userData,template) {
  if(quitting || staging || !app.isPackaged) return;
  staging=true;
  try {
    // Match ordax-main-watch: never acquire/activate a new main revision
    // while OOBE is still in progress on the canonical Native state store.
    if(!await desktopFirstRunComplete(userData,template))return;
    const result=await stageMain({userData,template,log});
    if(result.status==='staged') log('ordax-pull Desktop Dev: verified candidate staged; idle activation scheduled: '+result.sha);
    else if(!['current','pending','pinned','rejected'].includes(result.status))
      log('Desktop Dev update check: '+result.status);
  }catch(error){log('Desktop Dev update check blocked: '+error.message);}
  finally{
    staging=false;
    // Shutdown must not schedule a second activation while a Git check drains.
    if(!quitting)void idleActivation?.();
  }
}
// The Electron process owns this Native host. If it dies after readiness,
// relaunch Electron ONCE so every Native token, HTTP route, Surface binding and
// app bridge is reconstructed through the canonical boot path. A repeat crash
// shows a truthful error instead of a restart storm or a false MCP-ready state.
// A failed Surface mount must not leave a started Native listener or its
// Product child running behind the error splash. Preserve responsibility for
// a process tree that the OS policy could not confirm stopped; before-quit
// must get another attempt rather than losing the exact child PID.
function releaseFailedNativeStartup({currentHost,browser,disarm,stop,log}) {
  try {disarm?.();} catch(error){log('Native exit watcher cleanup failed: '+error.message);}
  try {browser?.dispose();} catch(error){log('Internet host cleanup failed: '+error.message);}
  if(!currentHost?.child)return null;
  try {
    if(stop(currentHost.child,currentHost.template))return null;
  }catch(error){log('Native startup cleanup failed: '+error.message);}
  log('Native shutdown not confirmed after startup failure; keeping exact PID for exit cleanup');
  return currentHost;
}
function monitorNativeHost(child) {
  disarmNativeHostExit?.();
  disarmNativeHostExit=watchHostAfterReady(child,{
    isCurrent:current=>runtime?.child===current,
    isStopping:()=>quitting,
    onUnexpectedExit:({code,signal})=>{
      nativeSurfaceMounted=false;
      log('Native host exited unexpectedly after readiness: '+
        String(signal??code??'unknown'));
      health?.update({native:{state:'exited'},surface:{state:'starting'}});
      health?.record(DESKTOP_HEALTH_STAGES.HOST_EXITED,
        {code:code??null,signal:signal??null});
      // The OS-owned Product supervisor has no cross-process orphan proof.
      // If the Device identity directory exists, fail closed rather than
      // relaunching a second Product agent after its parent crashed.
      const productIdentityPresent=existsSync(join(
        app.getPath('userData'),'native-state','product-runtime'));
      if(canAutoRelaunchHost({
        packaged:app.isPackaged,
        alreadyRetried:process.argv.includes(HOST_RECOVERY_ARG),
        productIdentityPresent,
      })) {
        try {
          log('Rebuilding Native host through one bounded Electron relaunch');
          app.relaunch({args:[...process.argv.slice(1),HOST_RECOVERY_ARG]});
          shutdownReason='native-host-recovery';
          app.quit();
          return;
        }catch(error){
          log('Native host relaunch unavailable: '+error.message);
        }
      }
      log('Native host auto-recovery blocked: '+
        (productIdentityPresent?'Product Runtime may remain alive':
          'retry exhausted or un-packaged host')+'; fail closed');
      status('O serviço Native encerrou. Reinicie o OrdaX Desktop para tentar novamente.');
    },
  });
}
// Live window state for desktop-health.json, so the MCP discovers the
// window by its native handle instead of guessing by title. The handle
// comes from Electron itself (BrowserWindow.getNativeWindowHandle); the
// snapshot is best-effort and never throws into the boot path.
function readDesktopWindowSnapshot() {
  if (!window || window.isDestroyed()) return null;
  let hwnd = null;
  try {
    const handle = window.getNativeWindowHandle();
    if (Buffer.isBuffer(handle) && handle.length >= 4) {
      const value = handle.length >= 8
        ? handle.readBigUInt64LE(0) : BigInt(handle.readUInt32LE(0));
      if (value !== 0n) hwnd = '0x' + value.toString(16).toUpperCase();
    }
  } catch {}
  let bounds = null, normalBounds = null;
  try {
    const current = window.getBounds();
    bounds = { x: current.x, y: current.y, width: current.width, height: current.height };
  } catch {}
  try {
    const normal = window.getNormalBounds();
    normalBounds = { x: normal.x, y: normal.y, width: normal.width, height: normal.height };
  } catch {}
  return {
    hwnd, pid: process.pid,
    visible: window.isVisible(), minimized: window.isMinimized(),
    maximized: window.isMaximized(), fullscreen: window.isFullScreen(),
    focused: window.isFocused(), bounds, normalBounds,
  };
}
// Shutdown is a single Electron-owned transaction. A throwing Chromium
// teardown must never skip the exact Native child or leave update timers
// running. Record only slow stages or failures to diagnose physical shutdown
// delays without changing the OS-owned synchronous process-tree policy.
function runDesktopShutdownStages(stages,report,{clock=()=>performance.now(),slowMs=500}={}) {
  if(!Array.isArray(stages)||typeof report!=='function'||typeof clock!=='function')
    throw new TypeError('Desktop shutdown requires owned stages and a clock');
  const note=message=>{try{report(message);}catch{ /* stderr/log already unavailable */ }};
  let allConfirmed=true;
  for(const [name,release] of stages) {
    const started=clock();
    try {
      if(release()===false) {
        allConfirmed=false;
        note('Desktop shutdown stage '+name+' not confirmed; retaining exact owner');
      }
    }catch(error){
      allConfirmed=false;
      note('Desktop shutdown stage '+name+' failed: '+String(error?.message??error));
    }
    const elapsed=Math.max(0,Math.round(clock()-started));
    if(elapsed>=slowMs)note('Desktop shutdown stage '+name+' took '+elapsed+'ms');
  }
  return allConfirmed;
}
app.on('before-quit',event=>{
  if(quitting)return;
  // Menu Quit calls before-quit before the window close event. A normal
  // explicit quit must never be logged as an unexplained termination.
  if(shutdownReason==='unclassified') shutdownReason='application-quit';
  log('Desktop shutdown requested: '+shutdownReason);
  health?.record(DESKTOP_HEALTH_STAGES.SHUTDOWN_REQUESTED,{reason:shutdownReason});
  quitting=true;
  let nativeStopConfirmed=true;
  runDesktopShutdownStages([
    ['stop-main-heartbeat',()=>{mainHeartbeat?.stop();mainHeartbeat=null;}],
    ['abort-native-boot',()=>nativeBootAbort.abort()],
    ['disarm-native-watch',()=>{
      disarmNativeHostExit?.();disarmNativeHostExit=null;
    }],
    ['cancel-update-timers',()=>{
      if(initialUpdateTimer){clearTimeout(initialUpdateTimer);initialUpdateTimer=null;}
      if(updateTimer){clearInterval(updateTimer);updateTimer=null;}
      if(activationTimer){clearInterval(activationTimer);activationTimer=null;}
      if(sessionRefreshTimer){clearInterval(sessionRefreshTimer);sessionRefreshTimer=null;}
    }],
    ['dispose-browser',()=>{browserHost?.dispose();browserHost=null;}],
    ['stop-native',()=>{
      if(!runtime?.child)return true;
      nativeStopConfirmed=stopHost(runtime.child,runtime.template);
      if(nativeStopConfirmed)runtime=null;
      return nativeStopConfirmed;
    }],
    ['dispose-background-tray',()=>{
      // If shutdown is deferred, keep the tray available to reopen the
      // still-owned Native runtime instead of leaving an invisible process.
      if(!nativeStopConfirmed)return;
      nativeSurfaceMounted=false;
      backgroundLifecycle?.dispose();backgroundLifecycle=null;
    }],
    ['close-log',()=>{
      if(!nativeStopConfirmed)return;
      const previous=stream;stream=null;previous?.end();
    }],
  ],log);
  if(!nativeStopConfirmed){
    // An unverified Windows process-tree stop must NEVER make Electron exit:
    // a live Native parent may still own a connected Product Python child.
    event.preventDefault();
    quitting=false;
    log('Desktop exit deferred: owned Native process tree not stopped');
    if(nativeShutdownRetryCount<2 && nativeShutdownRetryTimer===null){
      nativeShutdownRetryCount++;
      nativeShutdownRetryTimer=setTimeout(()=>{
        nativeShutdownRetryTimer=null;
        if(!quitting)app.quit();
      },800);
    }else if(nativeShutdownRetryCount>=2){
      dialog.showErrorBox('OrdaX Desktop — encerramento bloqueado',
        'Não foi possível confirmar o encerramento seguro do host Native. '+
        'O Desktop foi mantido ativo para evitar um Runtime órfão. '+
        'Verifique o diagnóstico antes de tentar encerrar novamente.');
    }
  }else if(nativeShutdownRetryTimer!==null){
    clearTimeout(nativeShutdownRetryTimer);
    nativeShutdownRetryTimer=null;
  }
  if(nativeStopConfirmed) instance?.record('instance-ended',{reason:shutdownReason});
});
app.on('window-all-closed',()=>{
  if(shutdownReason==='unclassified') shutdownReason='all-windows-closed';
  app.quit();
});
app.whenReady().then(async()=>{
  if(!primaryInstance)return;
  const userData=app.getPath('userData');
  mkdirSync(userData,{recursive:true});
  stream=createWriteStream(join(userData,'desktop.log'),{flags:'a'});
  // The version is the first health fact: log it on every boot and publish
  // it in desktop-health.json, so the MCP can read it without opening a window.
  log('Desktop version '+app.getVersion());
  health=createDesktopHealthRecorder({userData,app:app.getName(),
    version:app.getVersion(),pid:process.pid,log,readWindow:readDesktopWindowSnapshot});
  health.record(DESKTOP_HEALTH_STAGES.BOOT_START);
  // One Desktop instance per boot: the binding (instance id + catalog
  // digest) is published in desktop-health.json and passed to the Native
  // host, so the MCP can tell which instance serves which capabilities.
  // A failure here is observability only and must never fail the boot.
  try {
    instance=createDesktopInstance({userData,app:app.getName(),
      version:app.getVersion(),pid:process.pid,log});
    instance.record('instance-created');
    health.update({instance: instance.getBinding()});
  } catch (error) {
    log('Desktop instance unavailable: ' + error.message);
  }
  // The main process itself needs a pulse in desktop.log: a missing pulse
  // after a missing instance-ended is the only evidence of an unclean
  // death. Detection and heartbeat are observability only and must never
  // fail the boot.
  try {
    const previous=detectPreviousInstanceUnclean({userData,
      currentInstanceId:instance?.instanceId??null,log});
    if(previous.unclean){
      log('Desktop previous instance ended without shutdown: instance='+
        previous.instanceId+' lastEvent='+previous.lastEventKind+
        ' at='+previous.lastEventAt);
      health.update({previousInstanceUnclean:{
        instanceId:previous.instanceId,lastEventKind:previous.lastEventKind,
        lastEventAt:previous.lastEventAt,detectedAt:previous.detectedAt}});
    }else{
      log('Desktop previous instance check: '+previous.reason);
    }
  } catch (error) {
    log('Desktop previous instance check unavailable: ' + error.message);
  }
  try {
    mainHeartbeat=createDesktopMainHeartbeat({log,
      instanceId:instance?.instanceId??null,pid:process.pid});
    mainHeartbeat.start();
  } catch (error) {
    log('Desktop main heartbeat unavailable: ' + error.message);
  }
  // Restore the same OS-owned window across restarts. The current screen
  // work areas clamp saved positions after resolution or monitor changes.
  const primary=screen.getPrimaryDisplay();
  const availableScreens=[primary,...screen.getAllDisplays().filter(
    display=>display.id!==primary.id)];
  const savedWindow=readDesktopWindowLayout(userData,
    availableScreens.map(display=>display.workArea));
  const preferredWindow=readDesktopWindowPreference(userData);
  window=new BrowserWindow({
    ...savedWindow.bounds,...desktopMinimumWindowSize(savedWindow.bounds),
    title:'OrdaX OS Desktop Dev',backgroundColor:'#101820',
    webPreferences:{nodeIntegration:false,contextIsolation:true,
      preload:join(__dirname,'browser-preload.cjs'),
      sandbox:true,webSecurity:true,allowRunningInsecureContent:false,
      // The Native Surface is the OS shell, not an ordinary background tab.
      // Its 5s state report must remain scheduled below the Host's 15s
      // freshness budget even when Chrome/Forge has foreground focus.
      backgroundThrottling:false},
  });
  const geometry=createDesktopWindowLayoutPersistence({
    userData,preferredBounds:preferredWindow,
    getNormalBounds:()=>window.getNormalBounds(),
    isMaximized:()=>window.isMaximized(),
  });
  // A window initially clamped by an RDP/small display must not overwrite
  // the stored preference on its first startup resize event.
  if(preferredWindow &&
     ['x','y','width','height'].some(key=>
       preferredWindow[key]!==savedWindow.bounds[key]))
    geometry.markDisplayAdjustment(savedWindow.bounds);
  for(const event of ['move','resize','maximize','unmaximize'])
    window.on(event,geometry.schedule);
  // The health snapshot carries the live window state; refresh it on every
  // visibility change (debounced inside the recorder) so the MCP never
  // reads a stale handle, bounds or focus state.
  for(const event of ['move','resize','maximize','unmaximize','minimize',
    'restore','show','hide','focus','blur'])
    window.on(event,()=>health?.requestWindowRefresh());
  // Respond to monitor unplug, RDP resize, DPI/work-area changes while
  // the Desktop remains open. This belongs to the Electron window shell,
  // not to the Surface layout or the Product Runtime.
  let displayChangeTimer=null;
  const onDisplayChange=()=>{
    if(displayChangeTimer!==null)clearTimeout(displayChangeTimer);
    displayChangeTimer=setTimeout(()=>{
      displayChangeTimer=null;
      if(!window||window.isDestroyed()||window.isFullScreen()||
         window.isMaximized())return;
      try{
        const primary=screen.getPrimaryDisplay();
        const areas=[primary,...screen.getAllDisplays().filter(
          display=>display.id!==primary.id)].map(display=>display.workArea);
        const current=window.getNormalBounds();
        const restored=geometry.isDisplayAdjusted()
          ? fitDesktopWindowPreference(areas,geometry.getPreferredBounds())
          : null;
        const target=restored &&
          ['x','y','width','height'].some(key=>restored[key]!==current[key])
          ? restored : reconcileDesktopWindowDisplayChange(areas,current);
        if(!target)return;
        const minimum=desktopMinimumWindowSize(target);
        // Programmatic repositioning is not a deliberate user resize.
        geometry.markDisplayAdjustment(target);
        window.setMinimumSize(minimum.minWidth,minimum.minHeight);
        window.setBounds(target,false);
        geometry.schedule();
        log('Desktop window repositioned inside available display');
      }catch{
        // During remote display handoff, topology may briefly be unavailable.
        // Keep the existing window; the next topology event retries.
        log('Desktop window topology temporarily unavailable');
      }
    },300);
    displayChangeTimer.unref?.();
  };
  const displayEvents=['display-added','display-removed','display-metrics-changed'];
  for(const event of displayEvents)screen.on(event,onDisplayChange);
  window.once('closed',()=>{
    if(displayChangeTimer!==null)clearTimeout(displayChangeTimer);
    for(const event of displayEvents)screen.removeListener(event,onDisplayChange);
  });
  window.on('close',event=>{
    if(!quitting && backgroundLifecycle?.close(event))return;
    if(!quitting && shutdownReason==='unclassified')shutdownReason='window-close';
    if(!geometry.close())log('Desktop window geometry not saved');
  });
  // The installed Windows DEV Desktop owns exactly one Native supervisor.
  // Closing its UI should not kill the MCP/Aura engine; the tray retains the
  // SAME Electron window and renderer. Explicit Quit still shuts down fully.
  if(process.platform==='win32' && app.isPackaged && !devProfile){
    try{
      const icon=await app.getFileIcon(process.execPath,{size:'small'});
      backgroundLifecycle=createDesktopBackgroundLifecycle({
        Tray,Menu,icon,window,log,
        canContinue:()=>!quitting && nativeSurfaceMounted &&
          runtime?.child && runtime.child.exitCode===null &&
          runtime.child.signalCode===null,
        requestQuit:()=>{
          shutdownReason='tray-explicit-quit';
          app.quit();
        },
      });
      log('Windows background lifecycle ready for MCP and Aura');
    }catch(error){
      // A missing/invalid OS icon must not create a hidden unmanageable agent.
      // Preserve ordinary window-close termination instead.
      log('Desktop tray unavailable; closing window exits: '+error.message);
    }
  }
  if(savedWindow.maximized)window.maximize();
  const windowIdle=createDesktopWindowIdleTracker();
  // One source of truth for whether OrdaX itself has been unattended.
  // A remote session or activity in other Windows apps must not keep a
  // minimized OrdaX pending forever. Focused OrdaX still uses powerMonitor.
  window.on('focus',windowIdle.onAttention);
  window.on('show',windowIdle.onAttention);
  window.on('restore',windowIdle.onAttention);
  window.on('blur',windowIdle.onBackground);
  window.on('hide',windowIdle.onBackground);
  window.on('minimize',windowIdle.onBackground);
  // Electron 40 passes a single details event, not the legacy (event, level,
  // message) tuple. Without this, actual Native renderer errors were invisible.
  window.webContents.on('console-message',details=>{
    const value=String(details?.message??'').replace(/[\\r\\n]+/g,' ').trim();
    if(!value)return;
    if(Number(details?.level)>=2 ||
       /OrdaX native composition failed|Uncaught|TypeError|ReferenceError|failed/i.test(value)){
      log('renderer ['+String(details?.level??'unknown')+'] '+
        value.slice(0,900)+' @ '+String(details?.sourceId??'').slice(0,180)+
        ':'+String(details?.lineNumber??'?'));
    }
  });
  window.webContents.on('render-process-gone',(_event,details)=>{
    log('Renderer process gone: '+String(details?.reason||'unknown'));
  });
  menu(userData);
  browserHost=createDesktopBrowserHost({window,ipcMain,WebContentsView,session,dialog,log});
  const nativeNavigation=navigationPolicy();
  const bindNativeOrigin=base=>{
    browserHost.setTrustedOrigin(base);
    nativeNavigation.setTrustedOrigin(base);
  };
  window.webContents.on('page-title-updated',event=>{event.preventDefault();window?.setTitle('OrdaX OS Desktop Dev');});
  try{
    // Electron can reject the in-flight data: URL with ERR_ABORTED (-3)
    // when Native navigation begins first. Wait for splash completion before
    // starting the sole installed Native host; fail closed on a real error.
    await status('Iniciando a Surface Native compartilhada...');
    const fileToken=randomBytes(32).toString('hex');
    const localSessionToken=randomBytes(32).toString('hex');
    const nativeSessionToken=randomBytes(32).toString('hex');
    const diagnosticToken=randomBytes(32).toString('hex');
    const deviceProfileToken=randomBytes(32).toString('hex');
    const stateToken=randomBytes(32).toString('hex');
    const networkToken=randomBytes(32).toString('hex');
    const observationToken=randomBytes(32).toString('hex');
    const surfaceReportToken=randomBytes(32).toString('hex');
    const localAiToken=randomBytes(32).toString('hex');
    const displayToken=randomBytes(32).toString('hex');
    const template=resolveTemplate(__dirname,process.resourcesPath,app.isPackaged);
    if(!existsSync(join(template,'tools','windows-emulator','dev-supervisor.mjs')))
      throw Error('Canonical OrdaX runtime snapshot missing');
    // Packaged startup never waits for Git/network or mutates a running checkout.
    // A staged source gets one trial; a missing health receipt rolls it back.
    const powerHelperPath=app.isPackaged
      ? resolveInstalledPowerHelper(template) : null;
    const selected=app.isPackaged
      ? await chooseBootVersion({userData,template,log,
          allowPendingTrial:await desktopFirstRunComplete(userData,template)})
      : {root:template,sha:null,trial:false};
    // The exact installed OS SHA is already pinned by the verified Native
    // bundle receipt; update candidates use their validated Git SHA.
    const bundledSourceSha=app.isPackaged
      ? JSON.parse(readFileSync(join(template,'desktop-assets','source-provenance.json'),'utf8')).os_sha
      : '';
    if(app.isPackaged && !/^[0-9a-f]{40}$/.test(bundledSourceSha))
      throw Error('Packaged Desktop source provenance unavailable');
    const sourceOf=selection=>selection.sha??bundledSourceSha;
    const nativeUrl=(base,sha)=>base+PRODUCT+(sha?'?source='+sha:'');
    // The dev-update state is the SSOT for activeSha; the mounted source
    // may be the bundled receipt instead of a Git candidate.
    try {
      health.update({activeSha:readState(userData).activeSha??null,
        sourceSha:sourceOf(selected)||null});
    }catch(error){
      log('Desktop health active source unavailable: '+error.message);
    }
    let root=selected.root;
    try {
      log(root===template?'Bundled OrdaX Surface':'Verified Git-managed OrdaX Surface');
      runtime=await startHost({root,template,stateDirectory:runtimeStateDirectory(userData),userData,log,fileToken,localSessionToken,nativeSessionToken,diagnosticToken,deviceProfileToken,stateToken,networkToken,observationToken,surfaceReportToken,displayToken,localAiToken,sourceSha:sourceOf(selected),
         builtAssetsRoot:nativeBuiltAssetsFor(root,template),
         powerHelperPath,signal:nativeBootAbort.signal,
         onStage:(stage,detail)=>health.record(stage,detail),
         instanceBinding:instance?.getBinding() ?? null});
      if(nativeBootAbort.signal.aborted)throw Error('Desktop Native startup cancelled by shutdown');
      bindNativeOrigin(runtime.url);
      authorizeDesktopFileRequests(window,runtime.url,fileToken,localSessionToken,nativeSessionToken,deviceProfileToken,stateToken,observationToken,localAiToken,surfaceReportToken);
      await window.loadURL(nativeUrl(runtime.url,sourceOf(selected)));
      await assertNativeShellMounted(window);
      health.update({surface:{state:'mounted'}});
      health.record(DESKTOP_HEALTH_STAGES.SURFACE_MOUNTED);
      await assertDesktopInternetSmoke(window,browserHost);
      await assertDesktopFileSpaceSmoke(window);
      await assertDesktopLocalAiSmoke(window);
      log('Native shell mounted and ready: '+runtime.url);
      log('Native Surface ready: '+runtime.url);
      health.update({host:{url:runtime.url,port:Number(new URL(runtime.url).port),
        mode:runtime.mode,pid:runtime.child?.pid??null},
        native:{state:'ready'},surface:{state:'ready'}});
      health.record(DESKTOP_HEALTH_STAGES.SURFACE_READY);
      instance?.record('host-bound',{url:runtime.url,port:Number(new URL(runtime.url).port),
        mode:runtime.mode,pid:runtime.child?.pid??null});
      if(nativeBootAbort.signal.aborted)throw Error('Desktop Native startup cancelled by shutdown');
      if(selected.trial) {
        confirmHealthy(userData,selected.sha);
        log('Desktop Dev candidate committed healthy: '+selected.sha);
        // The commit rewrites the dev-update state, the single source of
        // truth for activeSha; republish it now, or the snapshot keeps
        // naming the previous build until the next boot.
        try {
          health.update({activeSha:readState(userData).activeSha??null});
        }catch(error){
          log('Desktop health active source unavailable: '+error.message);
        }
        health.record(DESKTOP_HEALTH_STAGES.CANDIDATE_COMMITTED,{sha:selected.sha});
      }
      nativeSurfaceMounted=true;
    } catch(error) {
      nativeSurfaceMounted=false;
      // Closing Electron is not a failed candidate health check. Retain its
      // verified pending trial instead of writing a false rejection receipt.
      if(nativeBootAbort.signal.aborted || !selected.trial)throw error;
      log('Desktop Dev candidate health failed; reverting to known-good: '+error.message);
      bindNativeOrigin(null);
      rejectCandidate(userData,selected.sha);
      // Do not discard the prior Native owner or start a rollback host until
      // its exact Windows process tree (including the Product child) is gone.
      // Outer startup cleanup retains this handle and blocks remote grants
      // when the canonical OS-owned stop policy cannot confirm termination.
      if(runtime?.child && !stopHost(runtime.child,runtime.template))
        throw Error('Native rollback blocked: previous owned process tree not stopped');
      runtime=null;
      const fallback=await chooseBootVersion({userData,template,log});
      root=fallback.root;
      runtime=await startHost({root,template,stateDirectory:runtimeStateDirectory(userData),userData,log,fileToken,localSessionToken,nativeSessionToken,diagnosticToken,deviceProfileToken,stateToken,networkToken,observationToken,surfaceReportToken,displayToken,localAiToken,sourceSha:sourceOf(fallback),
         builtAssetsRoot:nativeBuiltAssetsFor(root,template),
         powerHelperPath,signal:nativeBootAbort.signal,
         onStage:(stage,detail)=>health.record(stage,detail),
         instanceBinding:instance?.getBinding() ?? null});
       if(nativeBootAbort.signal.aborted)throw Error('Desktop Native startup cancelled by shutdown');
      bindNativeOrigin(runtime.url);
      authorizeDesktopFileRequests(window,runtime.url,fileToken,localSessionToken,nativeSessionToken,deviceProfileToken,stateToken,observationToken,localAiToken,surfaceReportToken);
      await window.loadURL(nativeUrl(runtime.url,sourceOf(fallback)));
      await assertNativeShellMounted(window);
      health.update({surface:{state:'mounted'}});
      health.record(DESKTOP_HEALTH_STAGES.SURFACE_MOUNTED);
      await assertDesktopInternetSmoke(window,browserHost);
      await assertDesktopFileSpaceSmoke(window);
      await assertDesktopLocalAiSmoke(window);
      log('Native shell mounted and ready after rollback: '+runtime.url);
      log('Native Surface ready after rollback: '+runtime.url);
      health.update({sourceSha:sourceOf(fallback)||null,
        host:{url:runtime.url,port:Number(new URL(runtime.url).port),
        mode:runtime.mode,pid:runtime.child?.pid??null},
        native:{state:'ready'},surface:{state:'ready'}});
      health.record(DESKTOP_HEALTH_STAGES.SURFACE_READY);
      instance?.record('host-bound',{url:runtime.url,port:Number(new URL(runtime.url).port),
        mode:runtime.mode,pid:runtime.child?.pid??null});
    }
    if(nativeBootAbort.signal.aborted)throw Error('Desktop Native startup cancelled by shutdown');
    monitorNativeHost(runtime.child);
    // Publish the Desktop login attestation (D2) in desktop-health.json: the
    // account session and the local PIN session, read from the Native host
    // loopback. Refresh on boot, every 60 s and on window show; a logout
    // becomes visible to the Runtime (and through it to the gateway) within
    // a minute. A failure here is observability only and never fails the boot.
    let desktopSession = null;
    try {
      desktopSession = createDesktopSessionAttestation({
        getNativeUrl: () => runtime?.url ?? null,
        getLocalSessionToken: () => localSessionToken, log,
      });
    } catch (error) {
      log('Desktop session attestation unavailable: ' + error.message);
    }
    const refreshDesktopSession = () => {
      if (!desktopSession || quitting || !runtime?.url) return;
      void desktopSession.read().then(attestation => {
        health.update({ session: attestation });
      }).catch(error => {
        log('Desktop session attestation refresh failed: ' + error.message);
      });
    };
    refreshDesktopSession();
    sessionRefreshTimer = setInterval(refreshDesktopSession, 60 * 1000);
    sessionRefreshTimer.unref?.();
    window.on('show', refreshDesktopSession);
    // Migrate the earlier two-version Dev journal only after an exact,
    // already-verified active Native boot is healthy. An in-flight candidate
    // keeps its known-good active source until confirmation.
    if(app.isPackaged && !selected.trial && selected.sha) {
      try {
        if(retireHealthyPrevious(userData,selected.sha))
          log('Retired verified previous Native Dev revision after healthy boot');
      }catch(error){log('Native Dev retirement deferred: '+error.message);}
    }
    if(app.isPackaged) {
      idleActivation=createDesktopIdleActivation({
        userData,template,log,
        isReady:()=>!quitting && !devProfile && !staging && window && !window.isDestroyed() &&
          runtime?.child && runtime.child.exitCode===null &&
          runtime.child.signalCode===null && browserHost &&
          !browserHost.hasActiveWork() &&
          !window.webContents.isCurrentlyAudible?.() &&
          !window.webContents.isLoadingMainFrame?.(),
        getIdleSnapshot:()=>windowIdle.snapshot({
          // Global idle is meaningful only while OrdaX is foreground.
          // A remote desktop session may continuously report zero OS idle,
          // which must not block a genuinely unattended OrdaX window.
          systemIdleSeconds:window.isFocused() && !window.isMinimized()
            ? powerMonitor.getSystemIdleTime() : 0,
          windowVisible:window.isVisible(),
          windowMinimized:window.isMinimized(),
          windowFocused:window.isFocused(),
        }),
        relaunch:()=>{
          app.relaunch();
          shutdownReason='verified-native-update';
          app.quit();
        },
      });
      // Safe background discovery, never a startup dependency or live-tree merge.
      initialUpdateTimer=setTimeout(()=>{
        initialUpdateTimer=null;
        if(!quitting)void stageInBackground(userData,template);
      },5000);
      initialUpdateTimer.unref?.();
      updateTimer=setInterval(()=>{void stageInBackground(userData,template);},60*1000);
      updateTimer.unref?.();
      // Discovery and activation are separate stages; a staged revision
      // must not remain pending indefinitely until someone restarts the app.
      activationTimer=setInterval(()=>{void idleActivation?.();},5*1000);
      activationTimer.unref?.();
    }

  }catch(error){
    // Revoke navigation and privileged Internet commands before the splash.
    bindNativeOrigin(null);
    // A started host is not a healthy Surface; clear its permissions and
    // stop its Native process before displaying the failure splash.
    runtime=releaseFailedNativeStartup({
      currentHost:runtime,browser:browserHost,disarm:disarmNativeHostExit,
      stop:stopHost,log,
    });
    browserHost=null;
    disarmNativeHostExit=null;
    if(nativeBootAbort.signal.aborted)return; // The splash window has already closed.
    log('Startup failed: '+error.message);
    health?.update({native:{state:'failed'},surface:{state:'failed'}});
    health?.record(DESKTOP_HEALTH_STAGES.BOOT_FAILED,{error:error.message.slice(0,300)});
    status('Falha ao iniciar: '+error.message+'. Verifique os logs no menu OrdaX.');
  }
}).catch(e=>{
  log('Application failed: '+e.message);
  shutdownReason='application-failure';
  app.quit();
});
