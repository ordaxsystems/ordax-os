import assert from 'node:assert/strict';
import test from 'node:test';
import {readdirSync,readFileSync} from 'node:fs';
import {join} from 'node:path';
import {fileURLToPath} from 'node:url';
import {MERIDIAN_SOURCE_MESSAGES,MERIDIAN_ENGLISH_MESSAGES} from '../system/services/i18n/catalog/meridian.mjs';
import {translateSurfaceMessage} from '../system/services/i18n/surface.mjs';
import {createJourneyScenarios} from '../system/surface/ui/journeys/scenarios.mjs';
import {createSettingsJourneyCatalog} from '../system/surface/ui/journeys/settings-catalog.mjs';
import {createJourneyView} from '../system/surface/ui/journeys/view.mjs';
import {newStoryboard,moveStoryboard} from '../system/surface/ui/journeys/navigation.mjs';
import {createSpaceExamples} from '../system/surface/ui/spaces/presentation/examples.mjs';
import {createSpacesView} from '../system/surface/ui/spaces/presentation/view.mjs';
import {mountSettingsJourneys} from '../system/surface/ui/journeys/settings-mount.mjs';
import { loadSurfaceLocale } from "../system/services/i18n/surface.mjs";

// es-ES/de-DE/fr-FR tables load lazily (see surface-locale-tables.mjs);
// preload them so synchronous translation assertions see real tables.
await Promise.all(["es-ES", "de-DE", "fr-FR"].map((locale) => loadSurfaceLocale(locale)));


test('Meridian catalog contains only ids referenced by Surface presentation code',()=>{
 const root=fileURLToPath(new URL('../system/surface/ui/',import.meta.url));
 const walk=directory=>readdirSync(directory,{withFileTypes:true}).flatMap(entry=>entry.isDirectory()?walk(join(directory,entry.name)):[join(directory,entry.name)]);
 const used=new Set();
 for(const file of walk(root).filter(file=>/\.(mjs|js)$/.test(file))){
  const source=readFileSync(file,'utf8');
  for(const match of source.matchAll(/meridian\.(?:text|native|common)\.\d{4}/g))used.add(match[0]);
 }
 for(const id of ['meridian.native.workspace','meridian.common.items','meridian.common.draft','meridian.common.drafts','meridian.step.count'])used.add(id);
 assert.deepEqual([...Object.keys(MERIDIAN_SOURCE_MESSAGES)].sort(),[...used].sort());
});

test('Meridian copy belongs to the existing exact bilingual Surface catalog',()=>{
 assert.deepEqual(Object.keys(MERIDIAN_ENGLISH_MESSAGES),Object.keys(MERIDIAN_SOURCE_MESSAGES));
 for(const [id,source] of Object.entries(MERIDIAN_SOURCE_MESSAGES)){
  assert.equal(translateSurfaceMessage('pt-BR',id),source,id);
  assert.equal(translateSurfaceMessage('en-US',id),MERIDIAN_ENGLISH_MESSAGES[id],id);
  assert.ok(MERIDIAN_ENGLISH_MESSAGES[id].trim(),id);
  assert.doesNotMatch(MERIDIAN_ENGLISH_MESSAGES[id],/[ãõç]|\b(?:nenhuma|somente|concluída|indisponível|continuar|configuração|dispositivo)\b/iu,id);
 }
});

test('representative Meridian translations are exact in every locale, not merely non-Portuguese',()=>{
 // Mutation proof (test-quality sweep residue M14b): non-empty/placeholder/
 // no-Portuguese-marker checks let a garbage translation ("Xyzzy plover")
 // pass in en-US, es-ES, de-DE and fr-FR. Pin exact copy for one message
 // from each Meridian sub-catalog in each translated locale.
 const expected={
 "en-US": {
  "meridian.text.0565": "Device connection",
  "meridian.text.0282": "Files",
  "meridian.text.0019": "OrdaX Account",
  "meridian.text.1035": "Contextual Intelligence",
  "meridian.text.1083": "Availability",
  "meridian.native.workspace": "OrdaX workspace",
  "meridian.text.0254": "Power and session",
  "meridian.text.0952": "Your work deserves a way back.",
  "meridian.text.0075": "Continuity across devices",
  "meridian.text.1106": "Ideas taking shape.",
  "meridian.text.0418": "Your space",
  "meridian.text.0804": "All",
  "meridian.text.0332": "Professional Profile",
  "meridian.text.0002": "Lia · local user",
  "meridian.text.0091": "System update"
 },
 "es-ES": {
  "meridian.text.0565": "Conexión de dispositivo",
  "meridian.text.0282": "Archivos",
  "meridian.text.0019": "Cuenta OrdaX",
  "meridian.text.1035": "Intelligence contextual",
  "meridian.text.1083": "Disponibilidad",
  "meridian.native.workspace": "Espacio de trabajo OrdaX",
  "meridian.text.0254": "Energía y sesión",
  "meridian.text.0952": "Tu trabajo merece una vía de regreso.",
  "meridian.text.0075": "Continuidad entre dispositivos",
  "meridian.text.1106": "Ideas que toman forma.",
  "meridian.text.0418": "Tu Space",
  "meridian.text.0804": "Todos",
  "meridian.text.0332": "Perfil profesional",
  "meridian.text.0002": "Lia · usuaria local",
  "meridian.text.0091": "Actualización del sistema"
 },
 "de-DE": {
  "meridian.text.0565": "Geräteverbindung",
  "meridian.text.0282": "Dateien",
  "meridian.text.0019": "OrdaX-Konto",
  "meridian.text.1035": "Kontextbezogene Intelligence",
  "meridian.text.1083": "Verfügbarkeit",
  "meridian.native.workspace": "OrdaX-Arbeitsbereich",
  "meridian.text.0254": "Energie und Sitzung",
  "meridian.text.0952": "Deine Arbeit verdient einen Weg zurück.",
  "meridian.text.0075": "Kontinuität zwischen Geräten",
  "meridian.text.1106": "Ideen nehmen Gestalt an.",
  "meridian.text.0418": "Dein Space",
  "meridian.text.0804": "Alle",
  "meridian.text.0332": "Berufsprofil",
  "meridian.text.0002": "Lia · lokale Benutzerin",
  "meridian.text.0091": "Systemupdate"
 },
 "fr-FR": {
  "meridian.text.0565": "Connexion d’appareil",
  "meridian.text.0282": "Fichiers",
  "meridian.text.0019": "Compte OrdaX",
  "meridian.text.1035": "Intelligence contextuelle",
  "meridian.text.1083": "Disponibilité",
  "meridian.native.workspace": "Espace de travail OrdaX",
  "meridian.text.0254": "Énergie et session",
  "meridian.text.0952": "Votre travail mérite une voie de retour.",
  "meridian.text.0075": "Continuité entre appareils",
  "meridian.text.1106": "Les idées prennent forme.",
  "meridian.text.0418": "Votre Space",
  "meridian.text.0804": "Tous",
  "meridian.text.0332": "Profil professionnel",
  "meridian.text.0002": "Lia · utilisatrice locale",
  "meridian.text.0091": "Mise à jour du système"
 }
};
 for(const [locale,messages] of Object.entries(expected)){
  for(const [id,translation] of Object.entries(messages)){
   assert.equal(translateSurfaceMessage(locale,id),translation,`${locale}/${id}`);
  }
 }
});

test('localization preserves every scenario, transition, option identity and confirmation gate',()=>{
 const source=createJourneyScenarios('pt-BR').storyboards;
 const english=createJourneyScenarios('en-US').storyboards;
 assert.deepEqual(Object.keys(english),Object.keys(source));
 let confirmations=0;
 for(const [kind,definition] of Object.entries(source)){
  const translated=english[kind];
  assert.equal(translated.start,definition.start);
  assert.deepEqual(Object.keys(translated.screens),Object.keys(definition.screens));
  for(const [step,screen] of Object.entries(definition.screens)){
   const other=translated.screens[step];
   assert.equal(other.next,screen.next,`${kind}/${step}`);
   for(const list of ['actions','conditions','links']){
    assert.deepEqual((other[list]??[]).map(item=>[item.action,item.target]),(screen[list]??[]).map(item=>[item.action,item.target]),`${kind}/${step}/${list}`);
   }
   assert.deepEqual((other.fields??[]).map(field=>[field.id,field.type,field.options?.map(option=>option.value)]),(screen.fields??[]).map(field=>[field.id,field.type,field.options?.map(option=>option.value)]),`${kind}/${step}/fields`);
   assert.equal(Boolean(other.confirm),Boolean(screen.confirm));
   if(other.confirm&&other.next){
    confirmations++;
    const state={...newStoryboard(translated),step};
    assert.equal(moveStoryboard(translated,state,other.next),state,`${kind}/${step}: unconfirmed`);
    assert.equal(moveStoryboard(translated,{...state,fields:{[`confirm:${step}`]:true}},other.next).step,other.next);
   }
  }
 }
 assert.ok(confirmations>10,'review gates must remain exercised');
});

test('English rendering covers all journeys and retains unavailable and example states',()=>{
 const {storyboards,systemFixture}=createJourneyScenarios('en-US');
 const {settingsJourneyTopics}=createSettingsJourneyCatalog('en-US');
 const {journeyView,storyboardFields}=createJourneyView('en-US');
 const {spaceExamples}=createSpaceExamples('en-US');
 const example={id:'example',name:'Example resource',icon:'cube',tone:'sage',description:'Fictional resource'};
 const data={spaces:spaceExamples,activeSpace:'achegue',projects:[],files:[],devices:[example],profiles:[example],store:[example]};
 const ui={windows:[],pendingDraftCount:0,lab:{topics:settingsJourneyTopics,system:systemFixture}};
 let rendered=0;
 for(const [kind,definition] of Object.entries(storyboards))for(const step of Object.keys(definition.screens)){
  const entity=kind==='space'?'achegue':kind==='settings'?'network':['profile','store','device'].includes(kind)?'example':'';
  const state={...newStoryboard(definition,entity),step};
  for(const field of storyboardFields(definition,state,settingsJourneyTopics))state.fields[field.id]=field.value??'';
  const html=journeyView(kind,definition,state,data,ui);
  assert.ok(html.includes('md-story-title'),`${kind}/${step}`);
  assert.doesNotMatch(html,/meridian\.text\.|\b(?:nenhuma|somente|indisponível|continuar|configuração|dispositivo|itens|rascunhos)\b/iu,`${kind}/${step}`);
  rendered++;
 }
 assert.ok(rendered>100);
 const settings=storyboards.settings;
 assert.match(journeyView('settings',settings,{...newStoryboard(settings,'network')},data,ui),/Network and Wi-Fi/);
});

test('English Spaces preserve example identity, isolated favorites and escaped content',()=>{
 const original=createSpaceExamples('pt-BR').spaceExamples;
 const examples=createSpaceExamples('en-US').spaceExamples;
 assert.deepEqual(examples.map(space=>space.id),original.map(space=>space.id));
 const data={spaces:examples,activeSpace:'achegue',spaceActivity:[],spaceTemplates:[],presentationSubject:'examples'};
 const ui={spacesQuery:'',spacesCategory:'All',spacesSort:'recent',spaceFavorites:{}};
 const view=createSpacesView('en-US');
 const html=view.spacesView(data,ui);
 assert.match(html,/SPACE IN USE/);
 assert.match(html,/Create new space/);
 assert.match(html,/Your Spaces/);
 assert.doesNotMatch(html,/meridian\.text\.|ESPAÇO EM USO|Criar novo espaço|Seus espaços/);
 const hostile={...examples[0],name:'<img src=x onerror=alert(1)>'};
 const escaped=view.spacesView({...data,spaces:[hostile],activeSpace:hostile.id},ui);
 assert.ok(!escaped.includes('<img src=x'));
 assert.ok(escaped.includes('&lt;img'));
});

test('Settings use the injected locale and never resurrect a disposed presentation',()=>{
 let locale='pt-BR';
 const listeners=new Set();
 const host={ownerDocument:{},addEventListener(type,listener){listeners.add(listener);},removeEventListener(type,listener){listeners.delete(listener);}};
 const mounted=mountSettingsJourneys(host,{getLocale:()=>locale});
 assert.match(mounted.overview(),/Jornadas completas de exemplo/);
 locale='en-US';
 assert.match(mounted.overview(),/Complete example journeys/);
 assert.equal(listeners.size,1);
 mounted.destroy();mounted.destroy();mounted.open('network');
 assert.equal(mounted.overview(),'');
 assert.equal(listeners.size,0);
});
