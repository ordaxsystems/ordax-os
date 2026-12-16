#!/usr/bin/env node
import assert from 'node:assert/strict';
import {readFile, mkdir, writeFile} from 'node:fs/promises';
import {createServer} from 'node:http';
import {resolve, relative, isAbsolute, sep, join, extname} from 'node:path';
import {runBrowser, sleep} from '../browser-proof/chromium.mjs';
import { getSurfaceWindowTitle } from '../../system/services/surface/destination-catalog.mjs';

// Every proof step funnels through evaluate() below, which sends
// Runtime.evaluate with awaitPromise. ready() uses that funnel to await
// document.fonts.ready and the decode() of every visible image —
// resource-completion waits, not bounded CPU work. Left at the CDP
// per-command default (30s, CDP_COMMAND_TIMEOUT_MS in
// tools/browser-proof/chromium.mjs) they die on a loaded runner as an
// unnamed "DevTools command timed out" naming neither step nor viewport.
// Pass the explicit budget the first-run smoke uses for its long
// scenario instead of raising the shared default for every command.
const EVALUATE_TIMEOUT_MS=240_000;
// Integration selectors use the structural Surface destination's canonical title.
const productTitle=getSurfaceWindowTitle('intelligence');
const substituteProductTitle=value=>value.replaceAll('@@INTELLIGENCE_TITLE@@',productTitle);
const args=process.argv.slice(2);
if(args.length%2)throw Error('Arguments require values');
if (args.some((value,index)=>index%2===0&&!['--bundle-dir','--evidence-dir','--public-policy','--mount-path'].includes(value))) throw Error('Unsupported argument');
const value=(key,fallback)=>args.includes(key)?args[args.indexOf(key)+1]:fallback;
const bundle=resolve(value('--bundle-dir','out/web-client'));
const evidence=resolve(value('--evidence-dir','out/web-viewport-proof'));
const mountPath=value('--mount-path','/');
if(!/^\/(?:[a-z0-9-]+\/)*$/.test(mountPath))throw Error('Invalid same-origin mount path');
const policyPath=value('--public-policy',null);
const publicHeaders=policyPath?JSON.parse(await readFile(resolve(policyPath),'utf8')).headers.find(rule=>rule.source==='/(.*)')?.headers:null;
if(policyPath&&!publicHeaders?.some(header=>header.key.toLowerCase()==='content-security-policy'))throw Error('Public policy must define the global CSP');
const mime={'.js':'text/javascript','.css':'text/css','.html':'text/html','.png':'image/png','.jpg':'image/jpeg','.woff2':'font/woff2','.json':'application/json'};
const server=createServer(async(request,response)=>{
  try {
    const pathname=decodeURIComponent(new URL(request.url,'http://127.0.0.1').pathname);
    const path=resolve(bundle,'.'+(pathname.endsWith('/')?pathname+'index.html':pathname));
    const rel=relative(bundle,path);
    if(rel==='..'||rel.startsWith('..'+sep)||isAbsolute(rel))throw Error('Outside bundle');
    // Resolve the file before emitting HTTP 200. A missing asset must never
    // commit success headers and then crash the entire Chromium smoke server.
    const bytes = await readFile(path);
    response.writeHead(200,{...Object.fromEntries((publicHeaders??[]).map(header=>[header.key,header.value])),'content-type':mime[extname(path)]??'application/octet-stream'});
    response.end(bytes);
  } catch {
    if (!response.headersSent) {
      response.writeHead(404);
      response.end();
    } else {
      response.destroy();
    }
  }
});
await new Promise(done=>server.listen(0,'127.0.0.1',done));
const origin='http://127.0.0.1:'+server.address().port;
const runtimeUrl=origin+mountPath;
// A screenshot is a compositor wait, not bounded CPU work: capturing the
// frame waits for the renderer to produce a stable surface. Sent with no
// explicit timeout it inherits the CDP per-command default (30s,
// CDP_COMMAND_TIMEOUT_MS in tools/browser-proof/chromium.mjs), so on a
// loaded runner an evidence capture dies as an unnamed "DevTools command
// timed out after 30000ms: Page.captureScreenshot" and takes the whole
// proof with it. Pass the explicit budget the long proof scenarios use
// instead of raising the shared default for every command.
const SCREENSHOT_TIMEOUT_MS=240_000;
await mkdir(evidence,{recursive:true});
try {
  for (const path of ['/web2','/web2/','/preview/']) assert.equal((await fetch(origin+path)).status,404,'Only the canonical root is mounted');
  const reports=await runBrowser(async client=>{
    if(publicHeaders)await client.send('Page.addScriptToEvaluateOnNewDocument',{source:"window.surfacePolicyViolations=[];document.addEventListener('securitypolicyviolation',event=>window.surfacePolicyViolations.push({directive:event.effectiveDirective,blocked:event.blockedURI,source:event.sourceFile,line:event.lineNumber}));"});
    async function evaluate(expression){
      expression=substituteProductTitle(expression);
      const reply=await client.send('Runtime.evaluate',{expression,returnByValue:true,awaitPromise:true},{timeoutMs:EVALUATE_TIMEOUT_MS});
      if(reply.exceptionDetails)throw Error(reply.exceptionDetails.exception?.description??'Evaluation failed');
      return reply.result?.value;
    }
    async function screenshot(params={}){
      return client.send('Page.captureScreenshot',{format:'png',...params},{timeoutMs:SCREENSHOT_TIMEOUT_MS});
    }
    async function until(expression){
      const deadline=Date.now()+15000;
      while(!await evaluate(expression)){
        if(Date.now()>deadline)throw Error('Timed out: '+expression);
        await sleep(50);
      }
    }
    async function ready(){
      await until("!!document.querySelector('.os-shell,.classic-desktop') && document.querySelector('#ordax-boot-screen').hidden");
      await evaluate('document.fonts.ready.then(()=>true)');
      await evaluate("Promise.all([...document.images].filter(img=>img.getClientRects().length).map(img=>img.decode())).then(()=>true)");
    }
    async function click(selector){
      selector=substituteProductTitle(selector);
      const point=await evaluate("(()=>{const node=[...document.querySelectorAll("+JSON.stringify(selector)+")].find(n=>n.getClientRects().length);if(!node)throw Error("+JSON.stringify('Missing control: '+selector)+");node.scrollIntoView({block:'center',inline:'nearest',behavior:'instant'});const box=node.getBoundingClientRect();return{x:box.left+box.width/2,y:box.top+box.height/2};})()");
      await client.send('Input.dispatchMouseEvent',{type:'mousePressed',...point,button:'left',clickCount:1});
      await client.send('Input.dispatchMouseEvent',{type:'mouseReleased',...point,button:'left',clickCount:1});
      await sleep(100);
    }
    async function chooseColorTheme(theme) {
      // Use the real shared Settings application and its accessible buttons.
      // Never write preference storage or DOM theme attributes from the proof.
      const selector='[aria-label="Janela Ajustes"] [data-color-theme='+JSON.stringify(theme)+']';
      await until("([...document.querySelectorAll("+JSON.stringify(selector)+")].some(n=>n.getClientRects().length>0))");
      await click(selector);
      await until("document.documentElement.dataset.theme==="+JSON.stringify(theme));
      await until("document.querySelector("+JSON.stringify(selector)+")?.getAttribute('aria-checked')==='true'");
    }
    async function clickByText(selector,text){
      // Radix popup items are mounted asynchronously after the pointer event.
      // Observe their actual visible state instead of relying on a fixed delay.
      const expression="([...document.querySelectorAll("+JSON.stringify(selector)+")].some(n=>n.getClientRects().length&&n.textContent.trim()==="+JSON.stringify(text)+"))";
      try {
        await until(expression);
      } catch (error) {
        const diagnostics=await evaluate("(()=>({items:[...document.querySelectorAll("+JSON.stringify(selector)+")].map(n=>({text:n.textContent.trim(),visible:!!n.getClientRects().length})),triggers:[...document.querySelectorAll('[aria-label]')].filter(n=>n.getAttribute('aria-label')?.startsWith('Mais ações de ')).map(n=>{const r=n.getBoundingClientRect();const x=r.left+r.width/2,y=r.top+r.height/2;return{label:n.getAttribute('aria-label'),state:n.getAttribute('data-state'),rect:{x,y,width:r.width,height:r.height},hit:document.elementsFromPoint(x,y).slice(0,5).map(e=>({tag:e.tagName,cls:e.className?.baseVal??e.className,aria:e.getAttribute('aria-label'),role:e.getAttribute('role')}))}}),compact:document.querySelector('.window-workspace')?.dataset.compact,viewport:[innerWidth,innerHeight]}))()");
        throw Error('Missing visible menu action '+JSON.stringify(text)+': '+JSON.stringify(diagnostics),{cause:error});
      }
      const marker=await evaluate("(()=>{const nodes=[...document.querySelectorAll("+JSON.stringify(selector)+")];const node=nodes.find(n=>n.getClientRects().length&&n.textContent.trim()==="+JSON.stringify(text)+");if(!node)throw Error('Menu item changed while selecting');node.dataset.proofClick='current';return '[data-proof-click=current]';})()");
      await click(marker);
      await evaluate("document.querySelector('[data-proof-click=current]')?.removeAttribute('data-proof-click')");
    }
    await client.send('Page.navigate',{url:runtimeUrl});await ready();
    async function compactAction(title,label,menuTitle){
      title=substituteProductTitle(title);
      label=substituteProductTitle(label);
      const selector='[aria-label='+JSON.stringify(label)+']';
      const visible=await evaluate('[...document.querySelectorAll('+JSON.stringify(selector)+')].some(node=>node.getClientRects().length>0)');
      const clickedSelector=visible?selector:'[aria-label='+JSON.stringify('Mais ações de '+title)+']';
      const hit=await evaluate("(()=>{const n=[...document.querySelectorAll("+JSON.stringify(clickedSelector)+")].find(x=>x.getClientRects().length);if(!n)return {missing:true};const r=n.getBoundingClientRect();const x=r.left+r.width/2,y=r.top+r.height/2;const target=document.elementFromPoint(x,y);return {label:n.getAttribute('aria-label'),box:r.toJSON(),reachable:n===target||n.contains(target),hitTag:target?.tagName,hitAria:target?.getAttribute('aria-label'),hitClass:target?.getAttribute('class'),mode:document.querySelector('.window-workspace')?.dataset.compact,viewport:[innerWidth,innerHeight]}})()");
      if(!hit.reachable) throw Error('Compact action is obstructed: '+JSON.stringify(hit));
      if(visible) await click(selector);
      else {
        await click(clickedSelector);
        await clickByText('[role="menuitem"]',menuTitle);
      }
      if(menuTitle==='Recolher painel'||menuTitle==='Expandir painel'){
        const expected=menuTitle==='Recolher painel'?'collapsed':'expanded';
        try {
          await until("document.querySelector('.window-workspace').dataset.compact==="+JSON.stringify(expected));
        } catch(error) {
          const details=await evaluate("(()=>({compact:document.querySelector('.window-workspace')?.dataset.compact,trigger:[...document.querySelectorAll('[aria-label]')].filter(n=>n.getAttribute('aria-label')?.startsWith('Mais ações de ')).map(n=>({label:n.getAttribute('aria-label'),open:n.getAttribute('data-state'),box:n.getBoundingClientRect().toJSON()})),visibleControls:[...document.querySelectorAll('.workspace-window[data-mode=\"compact\"] button')].filter(n=>n.getClientRects().length).map(n=>({label:n.getAttribute('aria-label'),box:n.getBoundingClientRect().toJSON()})),focus:document.activeElement?.outerHTML?.slice(0,240),viewport:[innerWidth,innerHeight]}))()");
          throw Error('Compact action did not reach '+expected+': '+JSON.stringify({hit,details}),{cause:error});
        }
      }
    }
    async function openSidebarDestination(title) {
      const direct='.workspace-sidebar [aria-label='+JSON.stringify(title)+']';
      const directVisible=await evaluate('[...document.querySelectorAll('+JSON.stringify(direct)+')].some(node=>node.getClientRects().length>0)');
      if (directVisible) return click(direct);
      // The navigation service deliberately exposes fewer pinned destinations
      // when the sidebar height is short; remaining apps stay in "Mais destinos".
      const more='.workspace-sidebar [aria-label="Mais destinos"]';
      const moreVisible=await evaluate('[...document.querySelectorAll('+JSON.stringify(more)+')].some(node=>node.getClientRects().length>0)');
      if(moreVisible)await click(more);
      else await click('[aria-label="Abrir aplicativos e navegação"]');
      await clickByText('.desktop-menu-apps button',title);
      await until("!document.querySelector('.desktop-start-menu')");
    }
    const results=[];
    for(const [width,height] of [[1440,900],[1024,768],[820,650],[760,650],[390,844],[320,568],[844,390]]){
      await client.send('Emulation.setDeviceMetricsOverride',{width,height,deviceScaleFactor:1,mobile:false});
      await evaluate("localStorage.removeItem('ordax.preferences.v1')");
      await client.send('Page.navigate',{url:runtimeUrl});await ready();
      await until("!!document.querySelector('.os-shell')");
      assert.equal(await evaluate("!document.querySelector('.web-workspace')"),true,'Previous page must not be mounted');
      assert.equal(await evaluate("document.querySelector('.brand-name')?.textContent.trim()==='OrdaX' && document.querySelector('.brand-sub')?.textContent.trim()==='OS'"),true,'Shared Meridian product wordmark is stable across Web and Native');
      assert.equal(await evaluate('document.documentElement.scrollWidth<=innerWidth+1'),true,'No horizontal document overflow');
      assert.equal(await evaluate("(()=>{const main=document.querySelector('.central-presentation .os-main');return main.clientHeight>0&&main.scrollWidth<=main.clientWidth+1&&['auto','scroll','hidden'].includes(getComputedStyle(main).overflowY);})()"),true,'Central fits horizontally and retains its bounded content area');
      assert.equal(await evaluate("!document.querySelector('.home-overflow')"),true,'Home overflow button is removed');
      assert.equal(await evaluate("!!document.querySelector('.meridian-welcome h1') && !!document.querySelector('.meridian-home-space-picker[aria-label] select') && !!document.querySelector('.meridian-session-strip[aria-label]')"),true,'Meridian greeting, authorized Space picker and session state remain available');
      await click('.meridian-session-strip button');
      await until("!!document.querySelector('.meridian-account-panel')");
      assert.equal(await evaluate("(()=>{const panel=document.querySelector('.meridian-account-panel');return parseFloat(getComputedStyle(panel).paddingLeft)>=18&&panel.scrollWidth<=panel.clientWidth+1;})()"),true,'Account retains readable padding without horizontal overflow');
      assert.equal(await evaluate("document.querySelector('.meridian-account-panel a').href"),'https://ordax.com.br/conta/','Account management belongs to the public portal');
      assert.equal(await evaluate("[...document.querySelectorAll('.meridian-account-panel a')].every(a=>a.target==='_blank'&&a.rel.includes('noopener')&&a.rel.includes('noreferrer'))"),true,'Portal links preserve the workspace and isolate the new tab');
      assert.equal(await evaluate("document.querySelector('.meridian-rail-account').getAttribute('title').includes(document.querySelector('.meridian-rail-account strong').textContent)"),true,'Full account name remains available when rail text is truncated');
      if(width===1440){
        await click('.account-local-shortcuts button');
        await until("!!document.querySelector('.meridian-account-spaces')");
        await click('[aria-label="Fechar Espaços"]');
        await until("document.querySelector('.meridian-account-panel').getClientRects().length>0");
      }
      const accountShot=await screenshot();
      await writeFile(join(evidence,'account-'+width+'x'+height+'.png'),Buffer.from(accountShot.data,'base64'));
      await click('[aria-label="Minimizar Minha conta"]');
      await until("document.activeElement===document.querySelector('[data-window-restore=\"Minha conta\"]')");
      await click('[data-window-restore="Minha conta"]');
      await until("document.querySelector('.meridian-account-panel').getClientRects().length>0");
      await click('[aria-label="Fechar Minha conta"]');
      await openSidebarDestination('Espaços');
      await until("!!document.querySelector('.meridian-account-spaces')");
      assert.equal(await evaluate("(()=>{const panel=document.querySelector('.meridian-account-spaces');return parseFloat(getComputedStyle(panel).paddingLeft)>=18&&panel.scrollWidth<=panel.clientWidth+1;})()"),true,'Spaces retains its account layout inset at every breakpoint');
      const spacesShot=await screenshot();
      await writeFile(join(evidence,'spaces-'+width+'x'+height+'.png'),Buffer.from(spacesShot.data,'base64'));
      await click('[aria-label="Fechar Espaços"]');
      if(width===1440||width===320){
        for(const title of ['Projetos','Arquivos','Dispositivos','Atividades','Continuidade']){
          if(title==='Continuidade'&&width===1440)await click('.meridian-rail-utilities [aria-label="Continuidade"]');
          else await openSidebarDestination(title);
          await until("!!document.querySelector('.meridian-capability-grid')");
          assert.equal(await evaluate("(()=>{const p=document.querySelector('.meridian-capability-grid').closest('.os-panel');return p.scrollWidth<=p.clientWidth+1&&p.querySelectorAll('article').length===3;})()"),true,'Planned service pages retain their resources without overflowing');
          if(title==='Dispositivos'){
            const shot=await screenshot();
            await writeFile(join(evidence,'devices-'+width+'x'+height+'.png'),Buffer.from(shot.data,'base64'));
          }
          await click('[aria-label="Fechar '+title+'"]');
        }
      }
      if(width===1440){
        await openSidebarDestination('Loja');
        await until("!!document.querySelector('[data-store-session-state]') || !!document.querySelector('.ordax-store-experience[data-meridian]')");
        assert.equal(await evaluate("!document.querySelector('[data-store-preview-host]') && !document.querySelector('[data-store-mode=planned]')"),true,'Store never falls back to retired demo preview');
        assert.equal(await evaluate("(()=>{const gate=document.querySelector('[data-store-session-state]');return !gate || (gate.getAttribute('role')==='status' && !document.querySelector('.ordax-store-experience'));})()"),true,'Unauthorized Store does not mount previous catalog presentation');
        await click('[aria-label="Fechar Loja"]');
        await openSidebarDestination('Espaços');
        await until("!!document.querySelector('.meridian-spaces-experience')");
        assert.equal(await evaluate("(()=>{const panel=document.querySelector('.meridian-spaces-experience');return panel.textContent.includes('Espaços da minha conta') && !panel.textContent.includes('Ver exemplos completos') && !document.querySelector('.meridian-spaces-presentation');})()"),true,'Spaces renders authorized account context without demo data');
        await click('[aria-label="Fechar Espaços"]');
      }
      const before=await evaluate("getComputedStyle(document.body).backgroundColor");
      assert.equal(await evaluate("document.documentElement.dataset.theme"),'light','Clean profile starts with official light palette');
      await openSidebarDestination('Ajustes');
      await chooseColorTheme('dark');
      assert.notEqual(await evaluate('getComputedStyle(document.body).backgroundColor'),before);
      await client.send('Page.navigate',{url:runtimeUrl});await ready();
      await until("document.documentElement.dataset.theme==='dark'");
      await openSidebarDestination('Ajustes');
      await until("document.querySelector('[aria-label=\"Janela Ajustes\"] [data-color-theme=\"dark\"]')?.getAttribute('aria-checked')==='true'");
      await chooseColorTheme('native');
      assert.equal(await evaluate("document.documentElement.dataset.ordaxTheme"),'dark','USB palette remains a dark accessible color scheme');
      assert.equal(await evaluate("document.documentElement.dataset.ordaxPalette"),'native','USB palette is the canonical native palette, not a fourth app theme');
      await client.send('Page.navigate',{url:runtimeUrl});await ready();
      await until("document.documentElement.dataset.theme==='native'");
      await openSidebarDestination('Ajustes');
      await chooseColorTheme('light');
      await click('[aria-label="Fechar Ajustes"]');
      assert.equal(await evaluate("document.querySelectorAll('.workspace-navigation').length"),1,'One navigation in both views');
      assert.equal(await evaluate("document.querySelectorAll('.workspace-sidebar').length"),1,'One shared sidebar');
      if(width>950){
        const initiallyExpanded=await evaluate("document.querySelector('.sidebar-collapse').getAttribute('aria-expanded')");
        const initialRail=await evaluate("document.querySelector('.workspace-sidebar').getBoundingClientRect().width");
        await click('.sidebar-collapse');
        await until("document.querySelector('.sidebar-collapse').getAttribute('aria-expanded')!=="+JSON.stringify(initiallyExpanded));
        await until("document.querySelector('.workspace-sidebar').getBoundingClientRect().width!=="+initialRail);
        const previousScale=await evaluate("document.documentElement.getAttribute('data-ordax-display-scale')");
        for(const scale of ['compact','comfortable','large','automatic']){
          await evaluate('document.documentElement.dataset.ordaxDisplayScale='+JSON.stringify(scale));
          const utilityGeometry=await evaluate("[...document.querySelectorAll('.meridian-rail-utilities button')].filter(button=>button.getClientRects().length).map(button=>{const box=button.getBoundingClientRect();return {label:button.getAttribute('aria-label'),width:Math.round(box.width*100)/100,height:Math.round(box.height*100)/100};})");
          assert.ok(utilityGeometry.length>0,'Collapsed sidebar exposes visible utilities at '+scale);
          assert.deepEqual(utilityGeometry.filter(button=>button.width<44||button.height<44),[],'Collapsed sidebar utilities keep 44px hit areas at '+scale+': '+JSON.stringify(utilityGeometry));
        }
        await evaluate('(()=>{const scale='+JSON.stringify(previousScale)+";if(scale===null)document.documentElement.removeAttribute('data-ordax-display-scale');else document.documentElement.setAttribute('data-ordax-display-scale',scale);})()");
        await click('.sidebar-collapse');
        await until("document.querySelector('.sidebar-collapse').getAttribute('aria-expanded')==="+JSON.stringify(initiallyExpanded));
      }
      assert.equal(await evaluate("document.querySelectorAll('.meridian-taskbar-end [aria-label=\"Notificações\"]').length"),1,'Notification control remains reachable in the global dock');
      await openSidebarDestination('Notificações');
      await until("!!document.querySelector('.web-notifications [data-notification-center]')");
      assert.equal(await evaluate("document.querySelector('.web-notifications [data-notification-center]').dataset.availability"),'unavailable','Web cannot claim a connected account feed');
      assert.equal(await evaluate("[...document.querySelectorAll('.web-notifications button')].every(button => button.disabled)"),true,'Unavailable actions fail closed');
      assert.equal(await evaluate("document.querySelectorAll('.web-notifications [data-notification-id]').length"),0,'No fabricated events');
      assert.equal(await evaluate("[...document.querySelectorAll('.web-notifications button')].every(button => button.getClientRects().length === 0)"),true,'Unavailable feed must not display zero counters or inactive actions');

      const notificationScreenshot = await screenshot();
      await writeFile(join(evidence,'notifications-'+width+'x'+height+'.png'),Buffer.from(notificationScreenshot.data,'base64'));

      // The notification rail carries the pinned focus clip-room geometry
      // (tests/test_surface_corner_clip.mjs): padding 6px, margin
      // calc(-1 * 6px + 2px) = -4px, so the rail overshoots the pane by
      // exactly 4px by design; the fit allowance is that overshoot, not 1px.
      assert.equal(await evaluate("(()=>{const node=document.querySelector('.web-notifications');return node.scrollWidth<=node.clientWidth+4;})()"),true,'Notification content fits narrow panes');
      await click('[aria-label="Compactar Notificações"]');
      assert.equal(await evaluate("document.querySelectorAll('.web-notifications [data-notification-center]').length"),1,'Compact mode keeps one notification view');
      await click('[aria-label="Fechar Notificações"]');

      assert.equal(await evaluate("!!document.querySelector('.home-footer,.home-mode-select')"),false,'Home footer and its mode selector are removed');
      assert.equal(await evaluate("getComputedStyle(document.querySelector('.workspace-sidebar')).overflowY"),'hidden','Sidebar does not scroll');
      const railGeometry=await evaluate("(()=>{const rail=document.querySelector('.workspace-sidebar');const box=rail.getBoundingClientRect();return {bottom:box.bottom,viewport:innerHeight,workspaceScrollTop:document.querySelector('.window-workspace').scrollTop,visible:!!rail.getClientRects().length,launcherVisible:!!document.querySelector('.meridian-launcher')?.getClientRects().length};})()");
      if(width<=600) assert.equal(railGeometry.visible===false&&railGeometry.launcherVisible,true,'Narrow screens use the global launcher instead of the rail');
      // The rail is an absolute child of the workspace docked by inset:0, so
      // its layout geometry is exact; but the click helper centers each
      // control with scrollIntoView, and the workspace is itself a scroll
      // container (overflow:hidden) with exactly 3px of scrollable overflow
      // — the dock carries the pinned focus clip-room geometry
      // (tests/test_surface_corner_clip.mjs: padding 6px, margin
      // calc(-1 * 6px + 2px) = -4px), so its box overshoots the running
      // track by 3px. Centering the Notifications rail button scrolls the
      // workspace to that 3px maximum and the rail's visual box rides the
      // scroll. The contract is the unscrolled geometry: add the workspace
      // scrollTop back before comparing with the viewport bottom.
      else assert.ok(Math.abs(railGeometry.bottom+railGeometry.workspaceScrollTop-railGeometry.viewport)<2,'Sidebar reaches viewport bottom: '+JSON.stringify(railGeometry));
      assert.equal(await evaluate("!!document.querySelector('.workspace-navigation [data-workspace-switch]') && !document.querySelector('.desktop-start-button')"),true,'View switch belongs to the dock; Start button is absent');
      // Current verified Surface has no Web Aura composer or legacy prompt.
      // Smoke must not demand a retired input or imply engine availability.
      assert.equal(await evaluate("!document.querySelector('#meridian-prompt,.aura-experience,[aria-label=\"Enviar pergunta\"]')"),true,
        'Web Central has no fake Aura composer');
      await openSidebarDestination('Projetos');
      await until("!!document.querySelector('[aria-label=\"Janela Projetos\"]')");
      await evaluate("window.proofPrimary=document.querySelector('[aria-label=\"Janela Projetos\"]');true");
      await click('[aria-label="Compactar Projetos"]');
      assert.equal(await evaluate("document.querySelector('.window-workspace').dataset.compact"),'expanded');
      assert.equal(await evaluate("window.proofPrimary===document.querySelector('[aria-label=\"Janela Projetos\"]')"),true,
        'Compact preserves the real mounted window');
      await openSidebarDestination('Arquivos');
      await click('[aria-label="Compactar Arquivos"]');
      assert.equal(await evaluate("document.querySelectorAll('.workspace-window[data-mode=\"compact\"]').length"),2,
        'Both real compact windows stay mounted');
      if (width <= 760) {
        await until("(()=>{const strip=document.querySelector('.workspace-windows');const panes=[...strip.querySelectorAll('[data-mode=\"compact\"]')];const shown=panes.filter(p=>p.getClientRects().length>0);if(panes.length!==2||shown.length!==1)return false;const box=shown[0].getBoundingClientRect();const full=strip.getBoundingClientRect();return shown[0].getAttribute('aria-label')==='Janela Arquivos'&&shown[0].dataset.compactSelected==='true'&&Math.abs(box.width-full.width)<2&&strip.scrollWidth<=strip.clientWidth+1;})()");
        assert.equal(await evaluate("(()=>{const pane=document.querySelector('[aria-label=\"Janela Arquivos\"]');const select=pane?.querySelector('.compact-window-switcher');return !!select&&select.getClientRects().length>0&&[...select.options].some(option=>option.value==='Projetos');})()"),true,
          'Mobile compact panel includes a keyboard-reachable switcher');
      } else {
        assert.equal(await evaluate("document.querySelectorAll('.workspace-window[data-mode=\"compact\"]:not([hidden])').length"),2,
          'Desktop displays both compact windows');
        assert.equal(await evaluate("(()=>{const a=document.querySelector('[aria-label=\"Janela Projetos\"]').getBoundingClientRect();const b=document.querySelector('[aria-label=\"Janela Arquivos\"]').getBoundingClientRect();return Math.abs(a.top-b.top)<2&&a.right<=b.left+1;})()"),true,
          'Compact windows tile horizontally without overlap');
        assert.equal(await evaluate("(()=>{const strip=document.querySelector('.workspace-windows');const panes=[...strip.querySelectorAll('[data-mode=\"compact\"]:not([hidden])')].map(p=>p.getBoundingClientRect());return strip.scrollWidth<=strip.clientWidth+1&&Math.abs(panes[0].width-panes[1].width)<2;})()"),true,
          'Compact windows share available width');
      }
      assert.equal(await evaluate("window.proofPrimary===document.querySelector('[aria-label=\"Janela Projetos\"]')"),true,
        'Neighbor window does not remount primary window');
      await click('[aria-label="Fechar Arquivos"]');
      if (width <= 760) await until("document.querySelector('[aria-label=\"Janela Projetos\"]').getClientRects().length>0");
      await openSidebarDestination('Atividades');
      await evaluate("window.proofUpperHeight=document.querySelector('[aria-label=\"Janela Atividades\"]').getBoundingClientRect().height");
      assert.equal(await evaluate("(()=>{const upper=document.querySelector('[aria-label=\"Janela Atividades\"]').getBoundingClientRect();const lower=document.querySelector('[aria-label=\"Janela Projetos\"]').getBoundingClientRect();return upper.bottom<=lower.top+1;})()"),true,
        'Regular window fits above compact panels');
      await compactAction('Projetos','Recolher painel Projetos','Recolher painel');
      await until("document.querySelector('.window-workspace').dataset.compact==='collapsed'");
      await until("document.querySelector('[aria-label=\"Janela Atividades\"]').getBoundingClientRect().height>window.proofUpperHeight");
      await compactAction('Projetos','Expandir painel Projetos','Expandir painel');
      await until("document.querySelector('.window-workspace').dataset.compact==='expanded'");
      await until("Math.abs(document.querySelector('[aria-label=\"Janela Atividades\"]').getBoundingClientRect().height-window.proofUpperHeight)<2");
      await click('[aria-label="Fechar Atividades"]');
      await compactAction('Projetos','Minimizar Projetos','Minimizar');
      await until("window.proofPrimary.hidden===true");
      await click('[aria-label="Restaurar janela Projetos · Minimizado"]');
      assert.equal(await evaluate("window.proofPrimary===document.querySelector('[aria-label=\"Janela Projetos\"]')"),true,
        'Minimize and restore preserve the mounted window');
      await compactAction('Projetos','Expandir janela Projetos','Expandir janela');
      await click('[aria-label="Fechar Projetos"]');
      await evaluate("window.proofNavigation=document.querySelector('.workspace-navigation');window.proofToggle=document.querySelector('[data-workspace-switch]').getBoundingClientRect().left-document.querySelector('.workspace-navigation').getBoundingClientRect().left");
      await click('[data-workspace-switch]');
      assert.equal(await evaluate("window.proofNavigation===document.querySelector('.workspace-navigation')"),true,'Switch keeps the same navigation node');
      assert.equal(await evaluate("Math.abs(document.querySelector('[data-workspace-switch]').getBoundingClientRect().left-document.querySelector('.workspace-navigation').getBoundingClientRect().left-window.proofToggle)<2"),true,'Toggle stays at the dock edge in both views');
      await until("!!document.querySelector('.classic-desktop')");
      await clickByText('.desktop-shortcuts button','Projetos');
      await click('[aria-label="Janela Projetos ativa · Ativo"]');
      assert.equal(await evaluate("document.querySelectorAll('[aria-label=\"Janela Projetos\"]').length"),1);
      await click('[aria-label="Restaurar Projetos"]');
      await click('[aria-label="Maximizar Projetos"]');
      assert.equal(await evaluate("(()=>{const app=document.querySelector('[aria-label=\"Janela Projetos\"]').getBoundingClientRect();const rail=document.querySelector('.workspace-sidebar').getBoundingClientRect();const dock=document.querySelector('.workspace-navigation').getBoundingClientRect();return Math.abs(app.left-rail.right)<2&&Math.abs(app.top)<2&&Math.abs(app.right-innerWidth)<2&&Math.abs(app.bottom-dock.top)<2;})()"),true,'Maximized app fills the area between sidebar and dock');
      assert.equal(await evaluate("document.querySelector('[aria-label=\"Janela Projetos\"]').dataset.maximized"),'true');
      await click('[aria-label="Minimizar Projetos"]');
      assert.equal(await evaluate("document.querySelector('[aria-label=\"Janela Projetos\"]').hidden"),true);
      await click('[aria-label="Restaurar janela Projetos · Minimizado"]');
      assert.equal(await evaluate("document.querySelector('[aria-label=\"Janela Projetos\"]').dataset.maximized"),'true');
      await click('[aria-label="Minimizar Projetos"]');
      assert.equal(await evaluate("document.querySelectorAll('.desktop-window:not([hidden])').length"),0);
      await click('[aria-label="Restaurar janela Projetos · Minimizado"]');
      await click('[aria-label="Fechar Projetos"]');
      assert.equal(await evaluate("!document.querySelector('[aria-label=\"Restaurar janela Projetos · Minimizado\"]')"),true);
      await click('[data-workspace-switch]');
      await until("!!document.querySelector('.os-shell')");
      const shot=await screenshot({captureBeyondViewport:false});
      await writeFile(join(evidence,'central-'+width+'x'+height+'.png'),Buffer.from(shot.data,'base64'));
      if(publicHeaders){
        const violations=await evaluate('window.surfacePolicyViolations');
        await writeFile(join(evidence,'policy-'+width+'x'+height+'.json'),JSON.stringify(violations,null,2)+'\n');
        if(violations.length)await writeFile(join(evidence,'blocked-styles-'+width+'x'+height+'.json'),JSON.stringify(await evaluate("[...document.querySelectorAll('style')].map(node=>({attributes:[...node.attributes].map(attr=>[attr.name,attr.value]),css:node.textContent}))"),null,2)+'\n');
        assert.deepEqual(violations,[],'Web must satisfy the public policy without blocked resources');
      }
      results.push({width,height,primaryCentral:true,themePersistence:true,mobileNavigation:width<=760,desktopLifecycle:true,compactLifecycle:true,stableAppNode:true,noFakeAuraComposer:true,noHorizontalOverflow:true,...(publicHeaders?{publicPolicy:true}:{})});
      console.log('SURFACE_VIEWPORT=PASS '+width+'x'+height);
    }
    return results;
  });
  await writeFile(join(evidence,'report.json'),JSON.stringify(reports,null,2)+'\n');
  console.log('SURFACE_BROWSER_SMOKE=PASS '+JSON.stringify(reports));
}finally{await new Promise(done=>server.close(done));}
