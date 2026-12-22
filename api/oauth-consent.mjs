import { PUBLIC_ACCOUNT_ORIGIN } from "../infra/supabase/functions/_shared/account_email_confirmation.mjs";

// Canonical first-party OAuth consent presentation owned by OrdaX OS public site.
// Uses the official Supabase OAuth methods; no new grant/identity/executor owner.
// Migrated from ordax-platform/control-plane/cloudflare/src/oauth_consent.ts.

// The Product Auth issuer is the single source of truth for the OAuth
// consent project's origin. Never configure a separate Supabase URL.
function consentProvider(env) {
  const issuer = env.PRODUCT_AUTH_ISSUER ?? "";
  const publishableKey = env.SUPABASE_PUBLISHABLE_KEY ?? "";
  const match = /^https:\/\/([a-z0-9-]+)\.supabase\.co\/auth\/v1$/.exec(issuer);
  if (!match || !/^sb_publishable_[A-Za-z0-9_-]+$/.test(publishableKey)) return null;
  return { origin: `https://${match[1]}.supabase.co`, publishableKey };
}
const SUPABASE_JS = "https://cdn.jsdelivr.net/npm/@supabase/supabase-js@2.117.2/+esm";

function jsonForScript(value) {
  return JSON.stringify(value).replace(/</g, "\\u003c").replace(/>/g, "\\u003e").replace(/&/g, "\\u0026");
}

export function oauthConsentResponse(request, env) {
  const provider = consentProvider(env);
  if (!provider) {
    return new Response("ORDAX OAuth indisponível: configuração de autenticação inválida.", {
      status: 503,
      headers: {
        "content-type": "text/plain; charset=utf-8",
        "cache-control": "no-store",
        "x-content-type-options": "nosniff",
      },
    });
  }
  if (request.method !== "GET") {
    return new Response("Method not allowed", { status: 405, headers: { allow: "GET", "cache-control": "no-store" } });
  }
  const url = new URL(request.url);
  const authorizationId = url.searchParams.get("authorization_id") ?? "";
  if (url.searchParams.getAll("authorization_id").length !== 1 || !/^[A-Za-z0-9_-]{1,256}$/.test(authorizationId)) return new Response("Solicitação OAuth inválida.", {status:400,headers:{"cache-control":"no-store"}});
  const nonce = crypto.randomUUID().replace(/-/g, "");
  const redirectUrl = `${PUBLIC_ACCOUNT_ORIGIN}/oauth/consent?authorization_id=${encodeURIComponent(authorizationId)}`;
  const html = `<!doctype html>
<html lang="pt-BR"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>Autorizar acesso ao ORDAX</title>
<style nonce="${nonce}">
:root{color-scheme:dark;font-family:Inter,ui-sans-serif,system-ui,sans-serif;background:#080f19;color:#e2ebf7}*{box-sizing:border-box}body{margin:0;min-height:100vh;display:grid;place-items:center;padding:24px}.card{width:min(560px,100%);background:#111e30;border:1px solid #243249;border-radius:20px;padding:28px;box-shadow:0 24px 80px #0008}.eyebrow{color:#a9c9f7;font-size:12px;letter-spacing:.16em;text-transform:uppercase}h1{font-size:28px;font-weight:450;margin:10px 0 8px}p{color:#8e9db4;line-height:1.55}.panel{background:#090f1b;border:1px solid #243249;border-radius:14px;padding:16px;margin:18px 0}.row{display:flex;gap:10px;flex-wrap:wrap}input{width:100%;background:#080f19;color:#e2ebf7;border:1px solid #34445e;border-radius:10px;padding:12px;margin:6px 0}button,.return-link{border:0;border-radius:10px;padding:12px 16px;font-weight:600;cursor:pointer;background:#d1e4ff;color:#172b47;text-decoration:none;display:inline-block}.secondary{background:#1a2a40;color:#c9d8eb}.danger{background:#35212a;color:#ffc7d7}.muted{font-size:13px;color:#8e9db4}.status{white-space:pre-wrap;font-size:13px;margin-top:12px}.hidden{display:none!important}.details dt{font-size:12px;color:#8e9db4;margin-top:10px}.details dd{margin:3px 0 0;overflow-wrap:anywhere}code{font-size:12px;color:#a9c9f7}
</style></head><body><main class="card"><div class="eyebrow">ORDAX</div><h1>Autorizar conexão</h1><p>Autorize este cliente a acessar capabilities ORDAX no seu dispositivo. O acesso continua limitado pelos grants, pelo vínculo do dispositivo e pela política local; todas as ações permanecem auditáveis.</p>
<div id="missing" class="panel hidden">Solicitação OAuth inválida: <code>authorization_id</code> ausente.</div>
<section id="login" class="hidden"><div class="panel"><strong>Entre na sua conta ORDAX</strong><p class="muted">A senha é enviada diretamente ao Supabase Auth e nunca passa pelo Worker do ORDAX. Após o login, continuaremos nesta solicitação sem recarregar a página.</p><input id="email" type="email" autocomplete="email" placeholder="E-mail" aria-label="E-mail"><input id="password" type="password" autocomplete="current-password" placeholder="Senha" aria-label="Senha"><div class="row"><button id="passwordLogin">Entrar</button><button id="magicLogin" class="secondary">Enviar link de acesso</button></div><div id="loginStatus" class="status" aria-live="polite"></div></div></section>
<section id="consent" class="hidden"><div class="panel"><div class="muted">Conectado como</div><div id="userEmail"></div><dl class="details"><dt>Cliente</dt><dd id="clientName"></dd><dt>Redirecionamento</dt><dd id="redirectUri"></dd><dt>Permissões OAuth</dt><dd id="scopes"></dd></dl></div><div class="row"><button id="approve">Autorizar</button><button id="deny" class="danger">Negar</button><button id="signOut" class="secondary">Trocar conta</button><a id="clientReturn" class="return-link hidden" rel="noreferrer">Concluir no ORDAX Studio</a></div><div id="consentStatus" class="status" aria-live="polite"></div></section>
</main><script type="module" nonce="${nonce}">
import { createClient } from "${SUPABASE_JS}";
const authorizationId=${jsonForScript(authorizationId)};
const returnUrl=${jsonForScript(redirectUrl)};
const client=createClient(${jsonForScript(provider.origin)},${jsonForScript(provider.publishableKey)},{auth:{persistSession:true,autoRefreshToken:true,detectSessionInUrl:true}});
const q=(id)=>document.getElementById(id); const show=(id,on=true)=>q(id).classList.toggle('hidden',!on); const status=(id,msg)=>q(id).textContent=msg||'';
const authorizationExpired=(error)=>error?.status===404||/authorization (?:not found|expired)|authorization.*expir/i.test(error?.message||'');
function showExpired(){q('approve').disabled=true;q('deny').disabled=true;q('signOut').disabled=false;show('clientReturn',false);status('consentStatus','Este pedido do ChatGPT expirou. Volte ao ChatGPT e inicie a conexão novamente. Sua sessão ORDAX já está ativa, então o próximo consentimento deve abrir direto.')}
function returnToClient(value){let target;try{target=new URL(value)}catch{target=null}const loopback=target&&(target.hostname==='127.0.0.1'||target.hostname==='localhost'||target.hostname==='[::1]');if(!target||target.username||target.password||!(target.protocol==='https:'||(target.protocol==='http:'&&loopback))){q('signOut').disabled=false;status('consentStatus','Redirecionamento inválido recebido. Volte ao cliente e inicie a conexão novamente.');return}q('clientReturn').href=target.href;show('clientReturn');status('consentStatus','Autorização concluída. Retornando ao ORDAX Studio… Se o navegador não voltar automaticamente, use “Concluir no ORDAX Studio”.');location.assign(target.href)}
const setBusy=(ids,on)=>ids.forEach((id)=>{q(id).disabled=on});
async function load(){q('approve').disabled=true;q('deny').disabled=true;if(!authorizationId){show('missing');return}let user;try{const {data,error:userError}=await client.auth.getUser();user=data?.user;if(userError||!user){show('login');show('consent',false);setBusy(['passwordLogin','magicLogin'],false);return}}catch(error){show('login');show('consent',false);setBusy(['passwordLogin','magicLogin'],false);status('loginStatus',error?.message||'Falha ao verificar a sessão. Tente novamente.');return}show('login',false);show('consent');q('userEmail').textContent=user.email||user.id;let data,error;try{({data,error}=await client.auth.oauth.getAuthorizationDetails(authorizationId))}catch(thrown){status('consentStatus',thrown?.message||'Falha ao carregar a solicitação. Você ainda pode negar ou trocar de conta.');q('deny').disabled=false;q('signOut').disabled=false;return}if(error||!data){if(authorizationExpired(error)){showExpired();return}status('consentStatus',error?.message||'Solicitação OAuth inválida.');q('deny').disabled=false;q('signOut').disabled=false;return}if(!('authorization_id' in data)){returnToClient(data.redirect_url);return}q('clientName').textContent=data.client?.name||data.client_id||'Cliente ORDAX';q('redirectUri').textContent=data.redirect_uri||'';q('scopes').textContent=data.scope||'openid email offline_access';q('approve').disabled=false;q('deny').disabled=false}
q('passwordLogin').onclick=async()=>{setBusy(['passwordLogin','magicLogin'],true);status('loginStatus','Entrando…');try{const {error}=await client.auth.signInWithPassword({email:q('email').value.trim(),password:q('password').value});if(error){status('loginStatus',error.message);return}status('loginStatus','');await load()}catch(error){status('loginStatus',error?.message||'Falha ao entrar. Tente novamente.')}finally{setBusy(['passwordLogin','magicLogin'],false)}};
q('magicLogin').onclick=async()=>{const email=q('email').value.trim();if(!email){status('loginStatus','Informe seu e-mail.');return}setBusy(['passwordLogin','magicLogin'],true);status('loginStatus','Enviando link…');try{const {error}=await client.auth.signInWithOtp({email,options:{emailRedirectTo:returnUrl,shouldCreateUser:false}});status('loginStatus',error?error.message:'Link enviado. Abra o e-mail neste navegador para continuar.')}catch(error){status('loginStatus',error?.message||'Falha ao enviar o link. Tente novamente.')}finally{setBusy(['passwordLogin','magicLogin'],false)}};
q('approve').onclick=async()=>{const prior=['approve','deny','signOut'].map((id)=>q(id).disabled);setBusy(['approve','deny','signOut'],true);status('consentStatus','Autorizando…');let terminal=false;try{const {data,error}=await client.auth.oauth.approveAuthorization(authorizationId);if(error){if(authorizationExpired(error)){terminal=true;showExpired();return}status('consentStatus',error.message);return}terminal=true;returnToClient(data.redirect_url)}catch(error){status('consentStatus',error?.message||'Falha ao autorizar. Tente novamente.')}finally{if(!terminal)['approve','deny','signOut'].forEach((id,index)=>{q(id).disabled=prior[index]})}};
q('deny').onclick=async()=>{const prior=['approve','deny','signOut'].map((id)=>q(id).disabled);setBusy(['approve','deny','signOut'],true);let terminal=false;try{const {data,error}=await client.auth.oauth.denyAuthorization(authorizationId);if(error){if(authorizationExpired(error)){terminal=true;showExpired();return}status('consentStatus',error.message);return}terminal=true;returnToClient(data.redirect_url)}catch(error){status('consentStatus',error?.message||'Falha ao negar. Tente novamente.')}finally{if(!terminal)['approve','deny','signOut'].forEach((id,index)=>{q(id).disabled=prior[index]})}};
q('signOut').onclick=async()=>{const prior=['approve','deny','signOut'].map((id)=>q(id).disabled);setBusy(['approve','deny','signOut'],true);try{await client.auth.signOut();location.reload()}catch(error){['approve','deny','signOut'].forEach((id,index)=>{q(id).disabled=prior[index]});status('consentStatus',error?.message||'Falha ao trocar de conta. Tente novamente.')}};
try{await load()}catch(error){status('consentStatus',error?.message||'Falha ao carregar. Recarregue a página.')}
</script></body></html>`;
  return new Response(html,{status:200,headers:{"content-type":"text/html; charset=utf-8","cache-control":"no-store","referrer-policy":"no-referrer","x-content-type-options":"nosniff","content-security-policy":`default-src 'none'; script-src 'nonce-${nonce}' https://cdn.jsdelivr.net; style-src 'nonce-${nonce}'; connect-src ${provider.origin}; img-src 'self' data:; base-uri 'none'; form-action 'none'; frame-ancestors 'none'`}});
}


export default {
  fetch(request) {
    return oauthConsentResponse(request, {
      PRODUCT_AUTH_ISSUER: process.env.ORDAX_PLATFORM_OAUTH_ISSUER,
      SUPABASE_PUBLISHABLE_KEY: process.env.ORDAX_PLATFORM_SUPABASE_PUBLISHABLE_KEY,
    });
  },
};
