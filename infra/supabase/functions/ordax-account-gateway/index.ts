import "jsr:@supabase/functions-js/edge-runtime.d.ts";
import { createClient } from "npm:@supabase/supabase-js@2";
import {
  authRateLimitBucket,
  canonicalizeClientAddress,
  validateRateLimitRpcResult,
} from "../_shared/auth_rate_limit.mjs";
import { readBoundedBody } from "../_shared/bounded_body.mjs";
import { ACCOUNT_MCP_USAGE_PATH, readAccountMcpUsage } from "../_shared/account_mcp_usage.mjs";
import { ACCOUNT_MCP_DEVICES_PATH, ACCOUNT_MCP_AUTHORITY_PATH, ACCOUNT_MCP_REVOKE_PATH, ACCOUNT_MCP_DEVICE_REVOKE_PATH, ACCOUNT_MCP_DEVICE_ACTIVATION_PATH, ACCOUNT_MCP_REAUTHORIZE_PATH, ACCOUNT_MCP_DEVICE_GRANTS_PATH, ACCOUNT_MCP_PROJECT_GRANTS_PATH, ACCOUNT_MCP_CENTRAL_TARGETS_PATH, ACCOUNT_MCP_CENTRAL_SELECTIONS_PATH, ACCOUNT_MCP_PROJECT_ONBOARDING_PATH, ACCOUNT_MCP_PROJECTS_PATH, ACCOUNT_MCP_PROJECT_BINDING_INTENTS_PATH, ACCOUNT_MCP_GITHUB_CHALLENGES_PATH, ACCOUNT_MCP_GITHUB_CALLBACK_PATH, ACCOUNT_MCP_GITHUB_CANDIDATES_PATH, ACCOUNT_MCP_GITHUB_SELECTIONS_PATH, isOwnerUuid, readAccountOwnerDevices, readAccountOwnerAuthority, revokeAccountOwnerDevice, activateAccountOwnerDevice, parseAccountOwnerDeviceActivation, revokeAccountOwnerGrant, parseAccountOwnerRevoke, reauthorizeAccountOwnerGrant, parseAccountOwnerProfileReauthorization, createAccountOwnerDeviceDevGrant, parseAccountOwnerDeviceDevGrant, createAccountOwnerProjectGrant, parseAccountOwnerProjectGrant, readAccountOwnerCentralTargets, readAccountOwnerCentralSelections, selectAccountOwnerCentralDevice, parseAccountOwnerCentralSelection, readAccountOwnerProjectOnboarding, createAccountOwnerProject, parseAccountOwnerProjectCreate, createAccountOwnerProjectBindingIntent, parseAccountOwnerProjectBindingIntent, startAccountOwnerGithubAuthorization, parseAccountOwnerGithubAuthorizationStart, completeAccountOwnerGithubAuthorization, parseAccountOwnerGithubCallback, readAccountOwnerGithubCandidates, selectAccountOwnerGithubRepository, parseAccountOwnerGithubSelection } from "../_shared/account_mcp_owner.mjs";
import { verifyTrustedPublicRequestContext } from "../ordax-public-account-gateway/public_request_context.mjs";
import { accountPrivilegedRpc } from "../_shared/account_privileged_rpc.mjs";
import { revokeSupabaseLocalSession } from "../_shared/account_local_signout.mjs";
import { projectAccountSubscription } from "../_shared/account_subscription.mjs";
import { authorizeAccountTransport, accountGatewayRoutePath, isPublicAccountPreActivationRoute, isPublicMcpOwnerPreActivationRoute, isReleasedOwnerDeviceConsoleRoute } from "../_shared/account_transport_admission.mjs";
import { parseSpaceCreateRequest, projectSpaceCreateResult, spaceCreateRpcArgs } from "../_shared/space_create_contract.mjs";
import { PUBLIC_CONFIRMATION_PATH, PUBLIC_SIGNUP_REDIRECT, PUBLIC_RECOVERY_VERIFY_PATH, PUBLIC_RECOVERY_VERIFY_URL, parseSignupConfirmation, parseRecoveryLink } from "../_shared/account_email_confirmation.mjs";

const SESSION_SCHEMA = "prototype-ordax.public-identity-session/1";
const REGISTRATION_POLICY_SCHEMA = "prototype-ordax.registration-legal-policy/1";
const ACCOUNT_SPACES_SCHEMA = "prototype-ordax.account-spaces/1";
const SPACE_MEMBERS_PAGE_SCHEMA = "ordax.space-members-page/3";
const SPACE_ACTOR_CAPABILITY_SCHEMA = "ordax.space-actor-capability/1";
const SPACE_MEMBERSHIP_ACTION_REQUEST_SCHEMA = "ordax.space-membership-action-request/1";
const SPACE_MEMBERSHIP_ACTION_RESULT_SCHEMA = "ordax.space-membership-action-result/1";
const SPACE_MEMBERSHIP_ACTIONS = new Set(["change-role", "suspend", "reactivate", "remove"]);
const SPACE_MEMBERSHIP_ASSIGNABLE_ROLES = new Set(["admin", "member", "viewer"]);
const ACCOUNT_SPACE_UUID = /^[0-9a-f]{8}-[0-9a-f]{4}-[1-5][0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12}$/i;
const MAX_SPACE_MEMBERS_PAGE_SIZE = 128;
const ENTITLEMENTS_SCHEMA = "ordax.entitlements/1";
const MEMORY_CLOUD_ENTITLEMENT = "memory.cloud.enabled";
const MAX_MEMORY_ENTITLEMENT_ROWS = 16;
const MAX_VISIBLE_SPACES = 64;
const SPACE_SEMANTIC_IDENTIFIER = /^[a-z0-9][a-z0-9]*(?:[._-][a-z0-9]+)*$/;
const NETWORK_MUTATION_SCHEMA = "prototype-ordax.network-mutation-outcome/2";
const NETWORK_SEND_PATH = "/network/v2/messages/send";
const MAX_NETWORK_MESSAGE_CHARACTERS = 4000;
const NETWORK_UUID = /^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$/i;
const NETWORK_IDEMPOTENCY_KEY = /^[A-Za-z0-9._:-]{16,120}$/;
const NETWORK_MACHINE_CODE = /^[a-z][a-z0-9-]{2,95}$/;
const NETWORK_RESOURCE_ID = /^[A-Za-z0-9][A-Za-z0-9._:-]{7,159}$/;
const NETWORK_UNSAFE_CONTROL = /[\u0000-\u0008\u000b\u000c\u000e-\u001f\u007f]/;
const NETWORK_OUTCOMES = new Set(["applied", "idempotent", "rate_limited", "denied", "invalid"]);
const PUBLIC_SITE_NETWORK_ENABLED = false;
const SYNC_BATCH_SCHEMA = "prototype-ordax.sync-batch/1";
const SYNC_SNAPSHOT_SCHEMA = "prototype-ordax.sync-snapshot/1";
const SYNC_CHANGES_SCHEMA = "prototype-ordax.sync-changes/1";
const SYNC_ACK_SCHEMA = "prototype-ordax.sync-ack/1";
const ERROR_SCHEMA = "prototype-ordax.public-identity-error/1";
const ACCESS_COOKIE = "ordax_access";
const REFRESH_COOKIE = "ordax_refresh";
const RECOVERY_COOKIE = "ordax_recovery";
const RECOVERY_ACCESS_COOKIE = "ordax_recovery_access";
const RECOVERY_REFRESH_COOKIE = "ordax_recovery_refresh";
const RECOVERY_SESSION_MAX_AGE = 10 * 60;
const MAX_BODY = 64 * 1024;
const MIN_REGISTRATION_PASSWORD_CHARS = 12;
const MAX_REGISTRATION_PASSWORD_CHARS = 256;
const PWNED_PASSWORDS_ORIGIN = "https://api.pwnedpasswords.com";
const PWNED_PASSWORDS_MAX_RESPONSE = 256 * 1024;
const PWNED_PASSWORDS_USER_AGENT = "OrdaX-Account-Gateway/1";
const PUBLIC_SITE_ACCOUNT_ENABLED = false;
const ACCOUNT_REGISTRATION_ENABLED = false;
const PUBLIC_WEB_AUTH_ENABLED = true;
// Public login stays available. Signup requires separately approved immutable
// legal documents; an active database policy alone is not release proof.
const PUBLIC_WEB_REGISTRATION_ENABLED = false;
// Limit public login/registration to explicit methods and routes; sync,
// memory, Network and account-data operations remain behind their own gates.
const PUBLIC_WEB_AUTH_ROUTES = new Set([
  "GET /auth/session",
  "GET /auth/registration-policy",
  "GET /auth/login",
  "GET /auth/register",
  "GET /auth/confirm",
  "GET /auth/recover/verify",
  "POST /auth/recover",
  "POST /auth/recover/complete",
  "POST /auth/login",
  "POST /auth/register",
  "POST /auth/logout",
]);
const LEGAL_ACCEPTANCE_FIELD = "legal_acceptance";
const LEGAL_ACCEPTANCE_VALUE = "accepted";
const REGISTRATION_INTENT_UUID = /^[0-9a-f]{8}-[0-9a-f]{4}-[1-5][0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12}$/i;
const ACCOUNT_SUBJECT_UUID = /^[0-9a-f]{8}-[0-9a-f]{4}-[1-5][0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12}$/i;
const ACCOUNT_CLOSE_ENABLED = false;
const ACCOUNT_RECOVERY_REQUEST_ENABLED = false;
const ACCOUNT_RECOVERY_COMPLETION_ENABLED = false;
const DATA_CLASSES = new Set([
  "appearance",
  "preferences",
  "workspace-metadata",
  "app-state-metadata",
  "user-selected-cloud-content",
]);

function json(status: number, value: unknown, cookies: string[] = []) {
  const headers = new Headers({
    "content-type": "application/json; charset=utf-8",
    "cache-control": "no-store, max-age=0",
    "pragma": "no-cache",
    "x-content-type-options": "nosniff",
  });
  for (const cookie of cookies) headers.append("set-cookie", cookie);
  return new Response(JSON.stringify(value) + "\n", { status, headers });
}

function error(status: number, code: string, message: string) {
  return json(status, { $schema: ERROR_SCHEMA, error: code, message });
}

function redirectResponse(location: string, cookies: string[] = []) {
  const headers = new Headers({
    location,
    "cache-control": "no-store, max-age=0",
    pragma: "no-cache",
    "x-content-type-options": "nosniff",
  });
  for (const cookie of cookies) headers.append("set-cookie", cookie);
  return new Response(null, { status: 303, headers });
}

function githubCallbackRedirect(location: string, cookies: string[] = []) {
  const response = redirectResponse(location, cookies);
  response.headers.set("referrer-policy", "no-referrer");
  return response;
}

function wantsJson(req: Request) {
  const accept = (req.headers.get("accept") ?? "").toLowerCase();
  return accept.includes("application/json") && !accept.includes("text/html");
}

function parseCookies(req: Request) {
  const result = new Map<string, string>();
  for (const part of (req.headers.get("cookie") ?? "").split(";")) {
    const index = part.indexOf("=");
    if (index < 1) continue;
    const name = part.slice(0, index).trim();
    const value = part.slice(index + 1).trim();
    if (name) result.set(name, value);
  }
  return result;
}

function cookie(name: string, value: string, maxAge: number, path = "/") {
  return `${name}=${value}; Path=${path}; HttpOnly; Secure; SameSite=Lax; Max-Age=${maxAge}`;
}

function sessionCookies(access: string, refresh: string, expiresIn: number) {
  return [
    cookie(ACCESS_COOKIE, access, Math.max(60, expiresIn)),
    cookie(REFRESH_COOKIE, refresh, 60 * 60 * 24 * 30),
  ];
}

function clearCookies() {
  return [cookie(ACCESS_COOKIE, "", 0), cookie(REFRESH_COOKIE, "", 0)];
}

function recoveryCookies(access: string, refresh: string, expiresIn: number) {
  const maxAge = Math.max(1, Math.min(Number(expiresIn) || RECOVERY_SESSION_MAX_AGE, RECOVERY_SESSION_MAX_AGE));
  return [
    cookie(RECOVERY_ACCESS_COOKIE, access, maxAge, "/auth/recover"),
    cookie(RECOVERY_REFRESH_COOKIE, refresh, maxAge, "/auth/recover"),
    cookie(RECOVERY_COOKIE, "1", maxAge, "/auth/recover"),
  ];
}

function clearRecoveryCookies() {
  return [
    cookie(RECOVERY_ACCESS_COOKIE, "", 0, "/auth/recover"),
    cookie(RECOVERY_REFRESH_COOKIE, "", 0, "/auth/recover"),
    cookie(RECOVERY_COOKIE, "", 0, "/auth/recover"),
  ];
}

function firstNamedKey(raw: string, name: string) {
  if (!raw.trim()) return null;
  try {
    const value = JSON.parse(raw);
    const key = value && typeof value === "object" ? value[name] : null;
    return typeof key === "string" && key.trim() ? key.trim() : null;
  } catch {
    return null;
  }
}

function config() {
  const url = (Deno.env.get("SUPABASE_URL") ?? "").trim();
  const key = firstNamedKey(Deno.env.get("SUPABASE_PUBLISHABLE_KEYS") ?? "", "default")
    ?? (Deno.env.get("SUPABASE_ANON_KEY") ?? "").trim();
  if (!url || !key) throw new Error("provider-unconfigured");
  return { url, key };
}

function adminConfig() {
  const url = (Deno.env.get("SUPABASE_URL") ?? "").trim();
  const key = firstNamedKey(Deno.env.get("SUPABASE_SECRET_KEYS") ?? "", "default")
    ?? (Deno.env.get("SUPABASE_SERVICE_ROLE_KEY") ?? "").trim();
  if (!url || !key) throw new Error("provider-admin-unconfigured");
  return { url, key };
}

// A single production HTTPS recovery destination, not an environment
// fallback which could silently reopen localhost or an unrelated origin.
function recoveryRedirect() {
  return PUBLIC_RECOVERY_VERIFY_URL;
}

async function compromisedPasswordCount(password: string) {
  const digestBuffer = await crypto.subtle.digest(
    "SHA-1",
    new TextEncoder().encode(password),
  );
  const digest = Array.from(new Uint8Array(digestBuffer))
    .map((value) => value.toString(16).padStart(2, "0"))
    .join("")
    .toUpperCase();
  const prefix = digest.slice(0, 5);
  const suffix = digest.slice(5);

  const response = await fetch(`${PWNED_PASSWORDS_ORIGIN}/range/${prefix}`, {
    method: "GET",
    headers: {
      Accept: "text/plain",
      "Add-Padding": "true",
      "User-Agent": PWNED_PASSWORDS_USER_AGENT,
    },
    signal: AbortSignal.timeout(5_000),
  });
  if (!response.ok) throw new Error("pwned-passwords-unavailable");
  // The remote response is attacker-controlled; never call text() first.
  const body = new TextDecoder("utf-8", { fatal: true }).decode(
    await readBoundedBody(
      response.body,
      response.headers.get("content-length"),
      PWNED_PASSWORDS_MAX_RESPONSE,
    ),
  );
  for (const line of body.split(/\r?\n/)) {
    const separator = line.indexOf(":");
    if (separator < 1) continue;
    if (line.slice(0, separator).trim().toUpperCase() !== suffix) continue;
    const count = Number(line.slice(separator + 1).trim());
    if (!Number.isSafeInteger(count) || count < 0) {
      throw new Error("pwned-passwords-invalid-response");
    }
    return count;
  }
  return 0;
}

async function screenNewPassword(password: string) {
  try {
    return (await compromisedPasswordCount(password)) > 0
      ? "compromised"
      : "safe";
  } catch {
    return "unavailable";
  }
}

function client(accessToken?: string) {
  const { url, key } = config();
  return createClient(url, key, {
    auth: { persistSession: false, autoRefreshToken: false, detectSessionInUrl: false },
    global: accessToken ? { headers: { Authorization: `Bearer ${accessToken}` } } : undefined,
  });
}

function accountAdminRpc(name: string, args: Record<string, unknown> = {}) {
  const { url, key } = adminConfig();
  return accountPrivilegedRpc({ url, key, name, args });
}

async function registrationLegalPolicy(publicRequest = false) {
  const { data, error: rpcError } = await accountAdminRpc(
    "ordax_get_account_registration_legal_policy_v1",
    {},
  );
  if (
    rpcError
    || !Array.isArray(data)
    || data.length !== 1
    || !data[0]
  ) {
    throw new Error("registration-legal-policy-unavailable");
  }
  const item = data[0] as Record<string, unknown>;
  const validSha = (value: unknown) => typeof value === "string" && /^[0-9a-f]{64}$/.test(value);
  const validVersion = (value: unknown) =>
    typeof value === "string" && /^[A-Za-z0-9][A-Za-z0-9._-]{0,63}$/.test(value);
  const validDate = (value: unknown) => typeof value === "string" && /^\d{4}-\d{2}-\d{2}$/.test(value);
  const validHttpsUrl = (value: unknown) => {
    if (typeof value !== "string") return false;
    try {
      const parsed = new URL(value);
      return parsed.protocol === "https:"
        && !parsed.username
        && !parsed.password
        && !parsed.search
        && !parsed.hash;
    } catch {
      return false;
    }
  };
  if (
    typeof item.policy_id !== "string"
    || !REGISTRATION_INTENT_UUID.test(item.policy_id)
    || !validVersion(item.privacy_version)
    || !validDate(item.privacy_effective_date)
    || !validSha(item.privacy_sha256)
    || !validHttpsUrl(item.privacy_url)
    || !validVersion(item.terms_version)
    || !validDate(item.terms_effective_date)
    || !validSha(item.terms_sha256)
    || !validHttpsUrl(item.terms_url)
  ) {
    throw new Error("registration-legal-policy-invalid");
  }
  return {
    $schema: REGISTRATION_POLICY_SCHEMA,
    active: true,
    registrationEnabled: ACCOUNT_REGISTRATION_ENABLED || (publicRequest && PUBLIC_WEB_REGISTRATION_ENABLED),
    // Read-only, server-owned capability for clients that cannot register natively.
    publicRegistrationEnabled: PUBLIC_WEB_REGISTRATION_ENABLED,
    policyId: item.policy_id,
    privacy: {
      version: item.privacy_version,
      effectiveDate: item.privacy_effective_date,
      sha256: item.privacy_sha256,
      url: item.privacy_url,
    },
    terms: {
      version: item.terms_version,
      effectiveDate: item.terms_effective_date,
      sha256: item.terms_sha256,
      url: item.terms_url,
    },
  };
}

async function beginRegistrationLegalIntent(email: string, legalAcceptance: string) {
  if (legalAcceptance !== LEGAL_ACCEPTANCE_VALUE) {
    throw new Error("registration-legal-acceptance-required");
  }
  const normalized = email.trim().toLowerCase();
  const { data, error: rpcError } = await accountAdminRpc(
    "ordax_begin_account_registration_legal_intent_v1",
    {
      p_normalized_email: normalized,
      p_accepted: legalAcceptance === LEGAL_ACCEPTANCE_VALUE,
    },
  );
  if (
    rpcError
    || !Array.isArray(data)
    || data.length !== 1
    || !data[0]
    || typeof data[0].intent_id !== "string"
    || !REGISTRATION_INTENT_UUID.test(data[0].intent_id)
  ) {
    throw new Error("registration-legal-intent-unavailable");
  }
  return data[0].intent_id;
}

async function hasRegistrationLegalReceipt(userId: unknown) {
  if (typeof userId !== "string" || !ACCOUNT_SUBJECT_UUID.test(userId)) {
    throw new Error("account-subject-invalid");
  }
  const { data, error: rpcError } = await accountAdminRpc(
    "ordax_account_has_registration_legal_receipt_v1",
    { p_user_id: userId },
  );
  if (rpcError || typeof data !== "boolean") {
    throw new Error("account-legal-receipt-check-unavailable");
  }
  return data;
}

async function revokeCurrentSession(accessToken: string): Promise<boolean> {
  try {
    const { url, key } = config();
    return await revokeSupabaseLocalSession({ url, key, accessToken });
  } catch {
    // Rejected signups/legal receipts never return session tokens to the user.
    // An explicit user logout below must instead fail when revocation fails.
    return false;
  }
}

function crossSiteStateChange(req: Request) {
  if (!["POST", "PUT", "PATCH", "DELETE"].includes(req.method)) return false;
  // The signed public-service bridge carries the canonical Vercel authority
  // validated at the outer edge. Supabase can rewrite x-forwarded-host.
  // The bridge secret is verified by authorizeAccountTransport immediately
  // after this early CSRF check; a forged service marker cannot grant access.
  if (publicSiteRequest(req)) return !verifyTrustedPublicRequestContext(req).ok;
  const fetchSite = (req.headers.get("sec-fetch-site") ?? "").toLowerCase();
  if (fetchSite === "cross-site") return true;

  const forwardedHost = (req.headers.get("x-forwarded-host") ?? "").trim().toLowerCase();
  const origin = (req.headers.get("origin") ?? "").trim();
  if (!forwardedHost || !origin) return false;
  try {
    return new URL(origin).host.toLowerCase() !== forwardedHost;
  } catch {
    return true;
  }
}

function publicSiteRequest(req: Request) {
  return (req.headers.get("x-ordax-public-site") ?? "") === "1";
}

function directNativeClientAddress(req: Request) {
  if (publicSiteRequest(req)) return null;
  return canonicalizeClientAddress(req.headers.get("cf-connecting-ip"));
}

async function enforceDirectAuthRateLimit(req: Request, path: string) {
  if (publicSiteRequest(req)) return null;
  const bucket = authRateLimitBucket(req.method, path);
  if (!bucket) return null;

  const address = directNativeClientAddress(req);
  if (!address) {
    return error(
      400,
      "native-client-address-required",
      "Endereço de origem confiável ausente.",
    );
  }

  let data: unknown;
  let rpcError: unknown;
  try {
    const result = await accountAdminRpc("ordax_consume_public_auth_rate_limit_v1", {
      p_bucket: bucket,
      p_client_address: address,
    });
    data = result.data;
    rpcError = result.error;
  } catch {
    return error(
      503,
      "auth-rate-limit-unavailable",
      "A proteção de acesso está temporariamente indisponível.",
    );
  }

  const decision = rpcError ? null : validateRateLimitRpcResult(data, bucket);
  if (!decision) {
    return error(
      503,
      "auth-rate-limit-unavailable",
      "A proteção de acesso está temporariamente indisponível.",
    );
  }
  if (decision.decision === "rate_limited") {
    const response = error(
      429,
      "auth-rate-limited",
      "Muitas tentativas. Tente novamente mais tarde.",
    );
    response.headers.set("retry-after", String(decision.retry_after_seconds));
    return response;
  }
  return null;
}

async function boundedBody(req: Request) {
  const raw = await readBoundedBody(req.body, req.headers.get("content-length"), MAX_BODY);
  return new TextDecoder().decode(raw);
}

function parseSpaceMembershipActionBody(raw: string) {
  let value: Record<string, unknown>;
  try {
    const parsed = JSON.parse(raw);
    if (!parsed || typeof parsed !== "object" || Array.isArray(parsed)) throw new Error("invalid");
    value = parsed as Record<string, unknown>;
  } catch {
    throw new Error("invalid-space-membership-action-request");
  }
  const action = typeof value.action === "string" ? value.action : "";
  const allowed = new Set(["schema", "action", "spaceId", "targetUserId", "idempotencyKey"]);
  if (action === "change-role") allowed.add("role");
  if (value.schema !== SPACE_MEMBERSHIP_ACTION_REQUEST_SCHEMA
      || !SPACE_MEMBERSHIP_ACTIONS.has(action)
      || Object.keys(value).some((key) => !allowed.has(key))
      || !ACCOUNT_SPACE_UUID.test(String(value.spaceId ?? ""))
      || !ACCOUNT_SPACE_UUID.test(String(value.targetUserId ?? ""))
      || !ACCOUNT_SPACE_UUID.test(String(value.idempotencyKey ?? ""))) {
    throw new Error("invalid-space-membership-action-request");
  }
  const role = action === "change-role" ? value.role : null;
  if ((action === "change-role" && !SPACE_MEMBERSHIP_ASSIGNABLE_ROLES.has(String(role)))
      || (action !== "change-role" && "role" in value)) {
    throw new Error("invalid-space-membership-action-request");
  }
  return {
    action,
    spaceId: String(value.spaceId).toLowerCase(),
    targetUserId: String(value.targetUserId).toLowerCase(),
    idempotencyKey: String(value.idempotencyKey).toLowerCase(),
    role: role === null ? null : String(role),
  };
}

function syncObject(item: Record<string, unknown>) {
  return {
    objectId: item.stable_object_id,
    dataClass: item.data_class,
    objectSchemaVersion: item.object_schema_version,
    resolverVersion: item.resolver_version,
    serverRevision: item.server_revision,
    tombstone: item.tombstone,
    payload: item.payload,
    updatedAt: item.updated_at ?? item.changed_at,
  };
}

// A request must resolve its Supabase session only once, including after a
// refresh: both transport admission and the route handler consume this owner.
const sessionVerificationCache = new WeakMap<Request, ReturnType<typeof resolveAuthenticated>>();

function bearerUserToken(req: Request) {
  const raw = (req.headers.get("authorization") ?? "").trim();
  if (!raw.startsWith("Bearer ")) return "";
  const value = raw.slice("Bearer ".length).trim();
  return value.length >= 32 && value.length <= 8192
    && /^[A-Za-z0-9_-]+\.[A-Za-z0-9_-]+\.[A-Za-z0-9_-]+$/.test(value)
    ? value : "";
}

async function resolveAuthenticated(req: Request) {
  const cookies = parseCookies(req);
  const access = cookies.get(ACCESS_COOKIE) || bearerUserToken(req);
  const refresh = cookies.get(REFRESH_COOKIE) ?? "";
  if (access) {
    const supabase = client();
    // Supabase Auth, not a locally decoded JWT, is the sole user authority.
    const { data, error } = await supabase.auth.getUser(access);
    if (!error && data.user) return { access, user: data.user, cookies: [] as string[] };
  }
  if (refresh) {
    const supabase = client();
    const { data, error } = await supabase.auth.refreshSession({ refresh_token: refresh });
    if (!error && data.session && data.user) {
      return {
        access: data.session.access_token,
        user: data.user,
        cookies: sessionCookies(data.session.access_token, data.session.refresh_token, data.session.expires_in),
      };
    }
  }
  return { access: "", user: null, cookies: clearCookies() };
}

function authenticated(req: Request) {
  let result = sessionVerificationCache.get(req);
  if (!result) {
    result = resolveAuthenticated(req);
    sessionVerificationCache.set(req, result);
  }
  return result;
}

// An explicit logout cannot claim success if the Auth server has not
// acknowledged local refresh-session revocation. Anonymous logout is idempotent.
async function logoutCurrentAccountSession(req: Request): Promise<Response> {
  const cookies = parseCookies(req);
  const hasCredential = Boolean(
    cookies.get(ACCESS_COOKIE) || cookies.get(REFRESH_COOKIE)
    || bearerUserToken(req)
  );
  // If Auth rotates the refresh token while resolving an expired access JWT,
  // return that same fresh cookie on a failed revoke so the user can retry.
  const unconfirmed = (sessionCookies: string[] = []) => json(503, {
    $schema: ERROR_SCHEMA, error: "account-logout-revocation-unconfirmed",
    message: "Não foi possível confirmar a saída. Tente novamente.",
  }, sessionCookies);
  if (hasCredential) {
    let session;
    try {
      session = await authenticated(req);
    } catch {
      return unconfirmed();
    }
    if (!session.user || !session.access || !await revokeCurrentSession(session.access)) {
      return unconfirmed(session.cookies);
    }
  }
  return wantsJson(req)
    ? json(200, { signedOut: true }, [...clearCookies(), ...clearRecoveryCookies()])
    : redirectResponse("/", [...clearCookies(), ...clearRecoveryCookies()]);
}

function safeAccountDisplayName(value: unknown): string | null {
  if (typeof value !== "string") return null;
  const displayName = value.trim();
  if (!displayName || Array.from(displayName).length > 120 || /[\u0000-\u001f\u007f]/u.test(displayName)) {
    return null;
  }
  return displayName;
}

// Auth.getUser is the only registration/login timestamp authority. A stale,
// malformed or future timestamp must not become verified Account history.
function safeAccountAuthTimestamp(value: unknown): string | null {
  if (typeof value !== "string" || value.length > 40
    || !/^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}(?:\.\d{1,6})?(?:Z|[+-]\d{2}:\d{2})$/.test(value)) return null;
  const time = Date.parse(value);
  if (!Number.isFinite(time) || time <= 0 || time > Date.now() + 300000) return null;
  return new Date(time).toISOString();
}

function safeAccountPreferredLocale(value: unknown): "pt-BR" | "en-US" | null {
  return value === "pt-BR" || value === "en-US" ? value : null;
}

type AccountOptionalCommunications = {
  productDigest: boolean;
  news: boolean;
};

type AccountPublicProfile = {
  displayName: string | null;
  preferredLocale: "pt-BR" | "en-US" | null;
  optionalCommunications: AccountOptionalCommunications | null;
};

function safeAccountOptionalCommunications(productDigest: unknown, news: unknown): AccountOptionalCommunications | null {
  return typeof productDigest === "boolean" && typeof news === "boolean"
    ? { productDigest, news } : null;
}

// Reuse the existing Account row and user-JWT RLS for both profile fields;
// the site never accesses Supabase tables or raw session tokens.
async function readAccountProfile(access: string, userId: string): Promise<AccountPublicProfile | null> {
  try {
    const { data, error: profileError } = await client(access)
      .from("ordax_accounts")
      .select("display_name,preferred_locale,communications_product_digest,communications_news")
      .eq("user_id", userId)
      .maybeSingle();
    return profileError || !data ? null : {
      displayName: safeAccountDisplayName(data.display_name),
      preferredLocale: safeAccountPreferredLocale(data.preferred_locale),
      optionalCommunications: safeAccountOptionalCommunications(
        data.communications_product_digest, data.communications_news,
      ),
    };
  } catch {
    return null;
  }
}

async function authenticatedRecovery(req: Request) {
  const cookies = parseCookies(req);
  if (cookies.get(RECOVERY_COOKIE) !== "1") {
    return { access: "", user: null, cookies: clearRecoveryCookies() };
  }
  const access = cookies.get(RECOVERY_ACCESS_COOKIE);
  const refresh = cookies.get(RECOVERY_REFRESH_COOKIE);
  if (access) {
    const supabase = client(access);
    const { data, error } = await supabase.auth.getUser(access);
    if (!error && data.user) {
      return { access, user: data.user, cookies: [] as string[] };
    }
  }
  if (refresh) {
    const supabase = client();
    const { data, error } = await supabase.auth.refreshSession({ refresh_token: refresh });
    if (!error && data.session && data.user) {
      return {
        access: data.session.access_token,
        user: data.user,
        cookies: recoveryCookies(
          data.session.access_token,
          data.session.refresh_token,
          data.session.expires_in,
        ),
      };
    }
  }
  return { access: "", user: null, cookies: clearRecoveryCookies() };
}

async function recovery(req: Request) {
  if (!ACCOUNT_RECOVERY_REQUEST_ENABLED) {
    return error(503, "account-recovery-disabled", "A recuperação da Conta OrdaX ainda não foi ativada.");
  }
  const redirectTo = recoveryRedirect();
  if (!redirectTo) {
    return error(503, "account-recovery-unavailable", "A recuperação da Conta OrdaX ainda não está configurada.");
  }
  let raw = "";
  try { raw = await boundedBody(req); } catch {
    return error(413, "request-too-large", "A solicitação excede o limite permitido.");
  }
  const type = req.headers.get("content-type") ?? "";
  if (!type.toLowerCase().startsWith("application/x-www-form-urlencoded")) {
    return wantsJson(req)
      ? error(400, "invalid-recovery-form", "Revise o e-mail informado.")
      : redirectResponse("/login/?erro=recuperacao-formulario");
  }
  const form = new URLSearchParams(raw);
  const email = (form.get("email") ?? "").trim();
  if (
    email.length < 3 ||
    email.length > 320 ||
    !email.includes("@") ||
    email.includes("\n") ||
    email.includes("\r")
  ) {
    return wantsJson(req)
      ? error(400, "invalid-recovery-form", "Revise o e-mail informado.")
      : redirectResponse("/login/?erro=recuperacao-formulario");
  }

  try {
    const supabase = client();
    const { error: recoveryError } = await supabase.auth.resetPasswordForEmail(email, { redirectTo });
    if (recoveryError) {
      const status = Number(recoveryError.status ?? 0);
      if (status === 429) {
        return wantsJson(req)
          ? error(429, "account-recovery-rate-limited", "Tente novamente mais tarde.")
          : redirectResponse("/login/?erro=recuperacao-limite");
      }
      if (!status || status >= 500) {
        return wantsJson(req)
          ? error(503, "account-recovery-unavailable", "A recuperação da Conta OrdaX está temporariamente indisponível.")
          : redirectResponse("/login/?erro=recuperacao-indisponivel");
      }
      // Provider-level 4xx is intentionally normalized to avoid account enumeration.
    }
  } catch {
    return wantsJson(req)
      ? error(503, "account-recovery-unavailable", "A recuperação da Conta OrdaX está temporariamente indisponível.")
      : redirectResponse("/login/?erro=recuperacao-indisponivel");
  }

  return wantsJson(req)
    ? json(202, {
        recoveryRequested: true,
        message: "Se a conta puder ser recuperada, as instruções serão enviadas por e-mail.",
      })
    : redirectResponse("/login/?recuperacao=verifique-email");
}

async function verifyRecoveryLink(req: Request, url: URL) {
  if (!ACCOUNT_RECOVERY_COMPLETION_ENABLED) {
    return error(503, "account-recovery-completion-disabled", "A conclusão da recuperação da Conta OrdaX ainda não foi ativada.");
  }
  const tokenHash = parseRecoveryLink(url, PUBLIC_RECOVERY_VERIFY_PATH);
  if (!tokenHash) {
    return wantsJson(req)
      ? error(400, "invalid-recovery-link", "O link de recuperação é inválido ou expirou.")
      : redirectResponse("/recuperar/?erro=link-invalido");
  }

  try {
    const supabase = client();
    const { data, error: verifyError } = await supabase.auth.verifyOtp({
      token_hash: tokenHash,
      type: "recovery",
    });
    if (verifyError || !data.session) {
      return error(400, "invalid-recovery-link", "O link de recuperação é inválido ou expirou.");
    }
    const expiresIn = Math.min(
      Number(data.session.expires_in ?? RECOVERY_SESSION_MAX_AGE),
      RECOVERY_SESSION_MAX_AGE,
    );
    return redirectResponse(
      "/recuperar/nova-senha/",
      [
        ...clearCookies(),
        ...recoveryCookies(
          data.session.access_token,
          data.session.refresh_token,
          expiresIn,
        ),
      ],
    );
  } catch {
    return error(400, "invalid-recovery-link", "O link de recuperação é inválido ou expirou.");
  }
}

async function updateRecoveryPassword(req: Request) {
  if (!ACCOUNT_RECOVERY_COMPLETION_ENABLED) {
    return error(503, "account-recovery-completion-disabled", "A conclusão da recuperação da Conta OrdaX ainda não foi ativada.");
  }
  const session = await authenticatedRecovery(req);
  if (!session.user || !session.access) {
    return json(
      401,
      {
        $schema: ERROR_SCHEMA,
        error: "recovery-session-required",
        message: "Inicie novamente a recuperação da Conta OrdaX.",
      },
      session.cookies,
    );
  }

  let raw = "";
  try { raw = await boundedBody(req); } catch {
    return error(413, "request-too-large", "A solicitação excede o limite permitido.");
  }
  const type = req.headers.get("content-type") ?? "";
  if (!type.toLowerCase().startsWith("application/x-www-form-urlencoded")) {
    return error(400, "recovery-password-policy", "Use uma senha válida e confirme exatamente o mesmo valor.");
  }
  const form = new URLSearchParams(raw);
  const password = form.get("password") ?? "";
  const confirmation = form.get("password_confirmation") ?? "";
  if (
    password !== confirmation ||
    password.length < MIN_REGISTRATION_PASSWORD_CHARS ||
    password.length > MAX_REGISTRATION_PASSWORD_CHARS ||
    password.includes("\0")
  ) {
    return error(400, "recovery-password-policy", "Use uma senha válida e confirme exatamente o mesmo valor.");
  }

  const screening = await screenNewPassword(password);
  if (screening === "compromised") {
    return error(400, "compromised-password", "Escolha outra senha; esta senha aparece em bases públicas de credenciais comprometidas.");
  }
  if (screening === "unavailable") {
    return error(503, "password-screening-unavailable", "A validação de segurança da senha está temporariamente indisponível.");
  }

  try {
    const { url, key } = config();
    const response = await fetch(`${url}/auth/v1/user`, {
      method: "PUT",
      headers: {
        apikey: key,
        Authorization: `Bearer ${session.access}`,
        "content-type": "application/json",
      },
      body: JSON.stringify({ password }),
    });
    if (!response.ok) {
      if (response.status === 429) {
        return error(429, "account-recovery-rate-limited", "Tente novamente mais tarde.");
      }
      return error(503, "account-recovery-unavailable", "Não foi possível concluir a recuperação da Conta OrdaX.");
    }
    try {
      await client(session.access).auth.signOut({ scope: "global" });
    } catch {
      // Password was already changed; local cookie clearing still wins.
    }
  } catch {
    return error(503, "account-recovery-unavailable", "Não foi possível concluir a recuperação da Conta OrdaX.");
  }

  return wantsJson(req)
    ? json(
        200,
        { recoveryCompleted: true },
        [...clearCookies(), ...clearRecoveryCookies()],
      )
    : redirectResponse(
        "/login/?recuperacao=concluida",
        [...clearCookies(), ...clearRecoveryCookies()],
      );
}

async function closeAccount(req: Request) {
  if (!ACCOUNT_CLOSE_ENABLED) {
    return error(503, "account-close-disabled", "O fechamento da Conta OrdaX ainda não está ativado.");
  }

  const session = await authenticated(req);
  if (!session.user || !session.access || !session.user.email) {
    return json(401, {
      $schema: ERROR_SCHEMA,
      error: "authentication-required",
      message: "Entre novamente na Conta OrdaX.",
    }, session.cookies);
  }

  let raw = "";
  try {
    raw = await boundedBody(req);
  } catch {
    return error(413, "request-too-large", "A solicitação excede o limite permitido.");
  }
  const type = (req.headers.get("content-type") ?? "").toLowerCase();
  if (!type.startsWith("application/x-www-form-urlencoded")) {
    return error(400, "invalid-account-close-request", "Solicitação de fechamento inválida.");
  }
  const form = new URLSearchParams(raw);
  const password = form.get("password") ?? "";
  const confirmation = form.get("confirmation") ?? "";
  if (!password || confirmation !== "close-account") {
    return error(
      400,
      "account-close-confirmation-required",
      "Confirmação explícita e senha atual são obrigatórias.",
    );
  }

  const authClient = client();
  const { data: fresh, error: reauthError } = await authClient.auth.signInWithPassword({
    email: session.user.email,
    password,
  });
  if (reauthError || !fresh.session) {
    return error(401, "recent-authentication-required", "Confirme sua senha atual para fechar a conta.");
  }

  const { url, key } = config();
  let lifecycleResponse: Response;
  try {
    lifecycleResponse = await fetch(url + "/functions/v1/ordax-account-lifecycle/close", {
      method: "POST",
      headers: {
        "content-type": "application/json",
        "apikey": key,
        "authorization": "Bearer " + fresh.session.access_token,
      },
      body: JSON.stringify({ confirmation: "close-account" }),
    });
  } catch {
    return error(503, "account-close-unavailable", "O serviço de fechamento está indisponível.");
  }

  if (!lifecycleResponse.ok) {
    let code = "account-close-unavailable";
    try {
      const payload = await lifecycleResponse.json();
      if (payload && typeof payload.error === "string") code = payload.error;
    } catch {
      // Keep a neutral error code.
    }
    if (lifecycleResponse.status === 401) {
      return error(401, "recent-authentication-required", "Reautenticação recente obrigatória.");
    }
    if (lifecycleResponse.status === 409) {
      return error(409, "account-close-blocked", "Não foi possível concluir o fechamento da conta.");
    }
    return error(503, code, "O serviço de fechamento está indisponível.");
  }

  return wantsJson(req)
    ? json(200, { closed: true }, [...clearCookies(), ...clearRecoveryCookies()])
    : redirectResponse("/", [...clearCookies(), ...clearRecoveryCookies()]);
}

// One-time email token hash is exchanged server-side; any resulting Auth
// session is revoked immediately. The browser gets no JWT and must sign in
// normally through the same-origin OrdaX login flow.
async function confirmPublicSignup(url: URL) {
  const tokenHash = parseSignupConfirmation(url, PUBLIC_CONFIRMATION_PATH);
  if (!tokenHash) return redirectResponse("/login/?erro=confirmacao-invalida");
  try {
    const result = await client().auth.verifyOtp({ token_hash: tokenHash, type: "email" });
    if (result.error || !result.data?.user?.id) {
      return redirectResponse("/login/?erro=confirmacao-invalida");
    }
    if (result.data.session?.access_token) {
      await revokeCurrentSession(result.data.session.access_token);
    }
    return redirectResponse("/login/?cadastro=confirmado");
  } catch {
    return redirectResponse("/login/?erro=confirmacao-indisponivel");
  }
}

async function credentials(req: Request, register: boolean) {
  if (register && !(ACCOUNT_REGISTRATION_ENABLED || (PUBLIC_WEB_REGISTRATION_ENABLED && publicSiteRequest(req)))) {
    return error(
      503,
      "account-registration-disabled",
      "A criação de Conta OrdaX ainda não foi ativada.",
    );
  }
  let raw = "";
  try { raw = await boundedBody(req); } catch { return error(413, "request-too-large", "A solicitação excede o limite permitido."); }
  const type = req.headers.get("content-type") ?? "";
  if (!type.toLowerCase().startsWith("application/x-www-form-urlencoded")) {
    return wantsJson(req)
      ? error(400, "invalid-credentials-form", "Revise o e-mail e a senha informados.")
      : redirectResponse(register ? "/cadastro/?erro=formulario" : "/login/?erro=formulario");
  }
  const form = new URLSearchParams(raw);
  const email = (form.get("email") ?? "").trim();
  const password = form.get("password") ?? "";
  const legalAcceptance = form.get(LEGAL_ACCEPTANCE_FIELD) ?? "";
  if (!email || !password) {
    return wantsJson(req)
      ? error(400, "invalid-credentials-form", "Revise o e-mail e a senha informados.")
      : redirectResponse(register ? "/cadastro/?erro=formulario" : "/login/?erro=formulario");
  }
  if (register && legalAcceptance !== LEGAL_ACCEPTANCE_VALUE) {
    return wantsJson(req)
      ? error(
          400,
          "registration-legal-acceptance-required",
          "Confirme o aceite da Política de Privacidade e dos Termos para criar a Conta OrdaX.",
        )
      : redirectResponse("/cadastro/?erro=aceite-legal");
  }
  if (
    register &&
    (password.length < MIN_REGISTRATION_PASSWORD_CHARS ||
      password.length > MAX_REGISTRATION_PASSWORD_CHARS)
  ) {
    return wantsJson(req)
      ? error(400, "registration-password-policy", "Use uma senha com pelo menos 12 caracteres.")
      : redirectResponse("/cadastro/?erro=senha");
  }

  if (register) {
    const screening = await screenNewPassword(password);
    if (screening === "compromised") {
      return wantsJson(req)
        ? error(400, "compromised-password", "Escolha outra senha; esta senha aparece em bases públicas de credenciais comprometidas.")
        : redirectResponse("/cadastro/?erro=senha-comprometida");
    }
    if (screening === "unavailable") {
      return wantsJson(req)
        ? error(503, "password-screening-unavailable", "A validação de segurança da senha está temporariamente indisponível.")
        : redirectResponse("/cadastro/?erro=seguranca-indisponivel");
    }
  }

  const supabase = client();
  let registrationIntentId: string | null = null;
  if (register) {
    try {
      registrationIntentId = await beginRegistrationLegalIntent(email, legalAcceptance);
    } catch {
      return wantsJson(req)
        ? error(503, "registration-legal-policy-unavailable", "A política legal de cadastro ainda não está disponível.")
        : redirectResponse("/cadastro/?erro=politica-legal-indisponivel");
    }
  }
  const result = register
    ? await supabase.auth.signUp({
        email,
        password,
        options: {
          // Explicit canonical HTTPS fallback if provider template still uses ConfirmationURL.
          // Provider must also allowlist this exact URL; no localhost fallback is acceptable.
          emailRedirectTo: PUBLIC_SIGNUP_REDIRECT,
          data: {
            ordax_registration_intent_id: registrationIntentId,
          },
        },
      })
    : await supabase.auth.signInWithPassword({ email, password });

  if (result.error) {
    if (!wantsJson(req)) {
      return redirectResponse(register ? "/cadastro/?erro=cadastro" : "/login/?erro=credenciais");
    }
    return error(register ? 400 : 401, register ? "registration-failed" : "authentication-failed", "Não foi possível concluir esta operação de conta.");
  }
  if (!result.data.session) {
    return wantsJson(req)
      ? json(202, { authenticated: false, confirmationRequired: true })
      : redirectResponse("/login/?cadastro=verifique-email");
  }

  if (!register && publicSiteRequest(req)) {
    let legalReceiptPresent = false;
    try {
      legalReceiptPresent = await hasRegistrationLegalReceipt(result.data.user?.id);
    } catch {
      await revokeCurrentSession(result.data.session.access_token);
      return wantsJson(req)
        ? error(
            503,
            "account-legal-receipt-check-unavailable",
            "A validação da Conta OrdaX está temporariamente indisponível.",
          )
        : redirectResponse("/login/?erro=validacao-conta-indisponivel");
    }
    if (!legalReceiptPresent) {
      await revokeCurrentSession(result.data.session.access_token);
      return wantsJson(req)
        ? error(
            403,
            "account-legal-receipt-required",
            "Esta conta precisa ser reconciliada antes do acesso público.",
          )
        : redirectResponse("/login/?erro=conta-requer-reconciliacao");
    }
  }

  const cookies = sessionCookies(
    result.data.session.access_token,
    result.data.session.refresh_token,
    result.data.session.expires_in,
  );
  return wantsJson(req)
    ? json(200, { authenticated: true, confirmationRequired: false }, cookies)
    : redirectResponse("/conta/", cookies);
}

function exactObjectKeys(value: Record<string, unknown>, expected: string[]) {
  const actual = Object.keys(value).sort();
  const wanted = [...expected].sort();
  return actual.length === wanted.length && actual.every((key, index) => key === wanted[index]);
}

function validNetworkOutcomeRow(value: unknown, expectedIdempotencyKey: string) {
  if (!value || typeof value !== "object" || Array.isArray(value)) return false;
  const row = value as Record<string, unknown>;
  if (!exactObjectKeys(row, [
    "schema",
    "outcome",
    "operation",
    "code",
    "resource_id",
    "retry_after_seconds",
    "idempotency_key",
  ])) return false;
  if (row.schema !== NETWORK_MUTATION_SCHEMA || row.operation !== "message-send") return false;
  if (typeof row.outcome !== "string" || !NETWORK_OUTCOMES.has(row.outcome)) return false;
  if (typeof row.code !== "string" || !NETWORK_MACHINE_CODE.test(row.code)) return false;
  if (row.idempotency_key !== expectedIdempotencyKey) return false;

  const successLike = row.outcome === "applied" || row.outcome === "idempotent";
  if (successLike) {
    if (typeof row.resource_id !== "string" || !NETWORK_RESOURCE_ID.test(row.resource_id)) return false;
  } else if (row.resource_id !== null) {
    return false;
  }

  if (row.outcome === "rate_limited") {
    if (
      !Number.isInteger(row.retry_after_seconds)
      || Number(row.retry_after_seconds) < 1
      || Number(row.retry_after_seconds) > 86400
    ) return false;
  } else if (row.retry_after_seconds !== null) {
    return false;
  }
  return true;
}

async function sendNetworkMessage(req: Request) {
  let session;
  try {
    session = await authenticated(req);
  } catch {
    return error(503, "network-identity-unavailable", "A identidade da Rede OrdaX está temporariamente indisponível.");
  }
  if (!session.user || !session.access) {
    return json(401, {
      $schema: ERROR_SCHEMA,
      error: "authentication-required",
      message: "Entre na Conta OrdaX para enviar mensagens.",
    }, session.cookies);
  }

  const contentType = (req.headers.get("content-type") ?? "").toLowerCase();
  if (!contentType.startsWith("application/json")) {
    return error(400, "invalid-network-send-request", "A solicitação de envio é inválida.");
  }

  let request: Record<string, unknown>;
  try {
    const parsed = JSON.parse(await boundedBody(req));
    if (!parsed || typeof parsed !== "object" || Array.isArray(parsed)) throw new Error("object-required");
    request = parsed as Record<string, unknown>;
  } catch {
    return error(400, "invalid-network-send-request", "A solicitação de envio é inválida.");
  }

  if (
    !exactObjectKeys(request, ["space_id", "conversation_id", "idempotency_key", "body"])
    || typeof request.space_id !== "string"
    || !NETWORK_UUID.test(request.space_id)
    || typeof request.conversation_id !== "string"
    || !NETWORK_UUID.test(request.conversation_id)
    || typeof request.idempotency_key !== "string"
    || !NETWORK_IDEMPOTENCY_KEY.test(request.idempotency_key)
    || typeof request.body !== "string"
    || request.body.length < 1
    || request.body.length > MAX_NETWORK_MESSAGE_CHARACTERS
    || NETWORK_UNSAFE_CONTROL.test(request.body)
    || request.body.trim().length < 1
  ) {
    return error(400, "invalid-network-send-request", "A solicitação de envio é inválida.");
  }

  try {
    const supabase = client(session.access);
    const { data, error: rpcError } = await supabase.rpc("ordax_network_send_message_v2", {
      p_space_id: request.space_id,
      p_conversation_id: request.conversation_id,
      p_client_idempotency_key: request.idempotency_key,
      p_body: request.body,
    });
    if (
      rpcError
      || !Array.isArray(data)
      || data.length !== 1
      || !validNetworkOutcomeRow(data[0], request.idempotency_key)
    ) {
      return error(502, "network-send-failed", "Não foi possível concluir o envio pela Rede OrdaX.");
    }
    return json(200, data[0], session.cookies);
  } catch {
    return error(503, "network-unavailable", "A Rede OrdaX está temporariamente indisponível.");
  }
}

Deno.serve(async (req: Request) => {
  const url = new URL(req.url);
  const path = accountGatewayRoutePath(url.pathname) ?? "";

  if (crossSiteStateChange(req)) {
    return error(403, "cross-site-request-rejected", "Solicitação de outra origem rejeitada.");
  }

  // Must run before Native rate-limit bypass and before any route handler.
  // Public calls prove the named service key; Native sessions are verified
  // by Supabase Auth itself and then reused by the route handler.
  const transport = await authorizeAccountTransport(req, path, {
    rawBridgeSecretKeys: Deno.env.get("SUPABASE_SECRET_KEYS") ?? "",
    verifyNativeSession: async () => {
      const session = await authenticated(req);
      return Boolean(session.user && session.access);
    },
  });
  if (!transport.ok) {
    const transportCode = transport.code ?? "account-transport-untrusted";
    if (transportCode === "public-account-boundary-authentication-required") {
      return error(403, transportCode, "Boundary público não autenticado.");
    }
    if (transportCode === "native-identity-unavailable") {
      return error(503, transportCode, "O serviço de identidade OrdaX está indisponível.");
    }
    return error(401, transportCode, "Autenticação da Conta OrdaX obrigatória.");
  }

  const directRateLimitResponse = await enforceDirectAuthRateLimit(req, path);
  if (directRateLimitResponse) return directRateLimitResponse;

  if (publicSiteRequest(req) && path.startsWith("/network/") && !PUBLIC_SITE_NETWORK_ENABLED) {
    return error(503, "public-network-access-disabled", "A Rede OrdaX pública ainda não foi ativada.");
  }

  // Existing Owner MCP capability can be released independently of the
  // public Account/registration cutover. Method and path inherit the shared
  // public transport allowlist and require the existing Owner release flag.
  // Signed service transport, Account session, Owner grants and CSRF are
  // still checked by their original owners below.
  if (publicSiteRequest(req) && !PUBLIC_SITE_ACCOUNT_ENABLED
    && !(PUBLIC_WEB_AUTH_ENABLED && PUBLIC_WEB_AUTH_ROUTES.has(req.method + " " + path))
    && !isPublicAccountPreActivationRoute(req.method, path)
    && !isPublicMcpOwnerPreActivationRoute(req.method, path,
      Deno.env.get("ORDAX_MCP_OWNER_ACCOUNT_ENABLED") === "1")) {
    if (path === "/auth/login" && req.method === "GET") return redirectResponse("/login/");
    if (path === "/auth/register" && req.method === "GET") return redirectResponse("/cadastro/");
    if (path === "/auth/logout" && req.method === "POST") {
      return logoutCurrentAccountSession(req);
    }
    if (path === "/auth/registration-policy" && req.method === "GET") {
      try {
        return json(200, await registrationLegalPolicy(publicSiteRequest(req)));
      } catch {
        return error(503, "registration-legal-policy-unavailable", "A política legal de cadastro ainda não está disponível.");
      }
    }
    if (path === "/auth/session" && req.method === "GET") {
      return json(200, {
        $schema: SESSION_SCHEMA,
        authenticated: false,
        provider: "gated",
        status: "anonymous",
        accountCloseEnabled: false,
      }, clearCookies());
    }
    if (path.startsWith("/auth/") || path.startsWith("/sync/") || path.startsWith("/account/")) {
      return error(503, "public-account-access-disabled", "O acesso público à Conta OrdaX ainda não foi ativado.");
    }
  }

  if (path === "/health" && req.method === "GET") {
    return json(200, { status: "ok", service: "ordax-account-gateway", version: 18 });
  }

  if (path === NETWORK_SEND_PATH && req.method === "POST") {
    return sendNetworkMessage(req);
  }

  if (path === "/auth/registration-policy" && req.method === "GET") {
    try {
      return json(200, await registrationLegalPolicy(publicSiteRequest(req)));
    } catch {
      return error(503, "registration-legal-policy-unavailable", "A política legal de cadastro ainda não está disponível.");
    }
  }

  if (path === "/auth/session" && req.method === "GET") {
    try {
      const session = await authenticated(req);
      if (!session.user) {
        return json(200, {
          $schema: SESSION_SCHEMA,
          authenticated: false,
          provider: "supabase",
          status: "anonymous",
          accountCloseEnabled: false,
        }, session.cookies);
      }
      const profile = session.access
        ? await readAccountProfile(session.access, session.user.id)
        : null;
      const registeredAt = safeAccountAuthTimestamp(session.user.created_at);
      const lastSignInAt = safeAccountAuthTimestamp(session.user.last_sign_in_at);
      return json(200, {
        $schema: SESSION_SCHEMA,
        authenticated: true,
        provider: "supabase",
        status: "authenticated",
        subject: session.user.id,
        email: session.user.email ?? null,
        ...(profile?.displayName ? { displayName: profile.displayName } : {}),
        ...(profile?.preferredLocale ? { preferredLocale: profile.preferredLocale } : {}),
        ...(profile?.optionalCommunications
          ? { optionalCommunications: profile.optionalCommunications } : {}),
        ...(registeredAt ? { registeredAt } : {}),
        ...(lastSignInAt ? { lastSignInAt } : {}),
        accountCloseEnabled: ACCOUNT_CLOSE_ENABLED,
        profileEditEnabled: !publicSiteRequest(req) || PUBLIC_SITE_ACCOUNT_ENABLED,
        dataExportEnabled: !publicSiteRequest(req) || PUBLIC_SITE_ACCOUNT_ENABLED,
        localePreferenceEditEnabled: !publicSiteRequest(req) || PUBLIC_SITE_ACCOUNT_ENABLED,
        communicationsPreferenceEditEnabled: !publicSiteRequest(req) || PUBLIC_SITE_ACCOUNT_ENABLED,
      }, session.cookies);
    } catch {
      return error(503, "identity-provider-unavailable", "O serviço de identidade OrdaX está indisponível.");
    }
  }

  if (path === "/auth/login" && req.method === "GET") return redirectResponse("/login/");
  if (path === "/auth/register" && req.method === "GET") return redirectResponse("/cadastro/");
  if (path === "/auth/confirm" && req.method === "GET") return confirmPublicSignup(url);
  if (path === "/auth/login" && req.method === "POST") return credentials(req, false);
  if (path === "/auth/register" && req.method === "POST") return credentials(req, true);
  if (path === "/auth/recover" && req.method === "POST") return recovery(req);
  if (path === "/auth/recover/verify" && req.method === "GET") return verifyRecoveryLink(req, url);
  if (path === "/auth/recover/complete" && req.method === "POST") return updateRecoveryPassword(req);

  if (path === "/auth/logout" && req.method === "POST") {
    return logoutCurrentAccountSession(req);
  }


  if (path === "/account/close" && req.method === "POST") {
    return closeAccount(req);
  }

  if (path === "/account/export" && req.method === "GET") {
    const session = await authenticated(req);
    if (!session.user || !session.access) {
      return json(401, {
        $schema: ERROR_SCHEMA,
        error: "authentication-required",
        message: "Entre na Conta OrdaX para exportar seus dados.",
      }, session.cookies);
    }
    const supabase = client(session.access);
    const { data, error: rpcError } = await supabase.rpc("ordax_account_export_v1");
    if (
      rpcError ||
      !data ||
      typeof data !== "object" ||
      data.$schema !== "prototype-ordax.account-export/1"
    ) {
      return error(502, "account-export-failed", "Não foi possível gerar a exportação da Conta OrdaX.");
    }
    return json(200, data, session.cookies);
  }

  // Owner devices/grants use the same Supabase Account session as MCP usage.
  // Browser never receives the Product bearer. This is a fixed allowlisted
  // transport to the single MCP Owner authority; no local grant store.
  if ((path === ACCOUNT_MCP_DEVICES_PATH && req.method === "GET")
      || (path === ACCOUNT_MCP_AUTHORITY_PATH && req.method === "GET")
      || (path === ACCOUNT_MCP_REVOKE_PATH && req.method === "POST")
      || (path === ACCOUNT_MCP_DEVICE_REVOKE_PATH && req.method === "POST")
      || (path === ACCOUNT_MCP_DEVICE_ACTIVATION_PATH && req.method === "POST")
      || (path === ACCOUNT_MCP_REAUTHORIZE_PATH && req.method === "POST")
      || (path === ACCOUNT_MCP_DEVICE_GRANTS_PATH && req.method === "POST")
      || (path === ACCOUNT_MCP_PROJECT_GRANTS_PATH && req.method === "POST")
      || (path === ACCOUNT_MCP_CENTRAL_TARGETS_PATH && req.method === "GET")
      || (path === ACCOUNT_MCP_CENTRAL_SELECTIONS_PATH && ["GET","POST"].includes(req.method))
      || (path === ACCOUNT_MCP_PROJECT_ONBOARDING_PATH && req.method === "GET")
      || (path === ACCOUNT_MCP_PROJECTS_PATH && req.method === "POST")
      || (path === ACCOUNT_MCP_PROJECT_BINDING_INTENTS_PATH && req.method === "POST")
      || (path === ACCOUNT_MCP_GITHUB_CHALLENGES_PATH && req.method === "POST")
      || (path === ACCOUNT_MCP_GITHUB_CALLBACK_PATH && req.method === "GET")
      || (path === ACCOUNT_MCP_GITHUB_CANDIDATES_PATH && req.method === "GET")
      || (path === ACCOUNT_MCP_GITHUB_SELECTIONS_PATH && req.method === "POST")) {
    const session = await authenticated(req);
    if (!session.user || !session.access) {
      if (path === ACCOUNT_MCP_GITHUB_CALLBACK_PATH) {
        return githubCallbackRedirect("/login/?erro=sessao-mcp-github", session.cookies);
      }
      return json(401, {
        $schema: ERROR_SCHEMA, error: "authentication-required",
        message: "Entre na Conta OrdaX para administrar o MCP.",
      }, session.cookies);
    }
    // Code and SQL can be deployed independently without opening the public
    // Owner console before its authenticated gateway E2E is approved.
    // The signed-in Owner device console is a canonical Account capability.
    // Project/GitHub remain separately gated; DEV grants still require one
    // explicit signed Owner POST, OAuth consent and exact Platform readback.
    if (!isReleasedOwnerDeviceConsoleRoute(req.method, path)
        && Deno.env.get("ORDAX_MCP_OWNER_ACCOUNT_ENABLED") !== "1") {
      return error(503, "mcp-owner-console-unavailable", "A administração MCP ainda não está disponível.");
    }
    if (path === ACCOUNT_MCP_DEVICES_PATH) {
      if (url.search !== "") return error(400, "mcp-owner-devices-query-invalid", "Consulta inválida.");
      try {
        return json(200, await readAccountOwnerDevices(session.access), session.cookies);
      } catch {
        return error(503, "mcp-owner-devices-unavailable", "Não foi possível consultar dispositivos MCP.");
      }
    }
    if (path === ACCOUNT_MCP_DEVICE_REVOKE_PATH) {
      if (!publicSiteRequest(req) || !verifyTrustedPublicRequestContext(req).ok)
        return error(403,"mcp-owner-csrf-denied","Origem da revogação não autorizada.");
      if (url.search !== "" || (req.headers.get("content-type") ?? "").split(";")[0].trim().toLowerCase() !== "application/json")
        return error(400,"mcp-owner-device-revoke-invalid","Solicitação inválida.");
      let input;
      try {
        const raw=await boundedBody(req);
        if(raw.length>1024) throw new Error("too-large");
        input=JSON.parse(raw);
      } catch {
        return error(400,"mcp-owner-device-revoke-invalid","Solicitação inválida.");
      }
      if (!input || Object.keys(input).join(",")!=="device_id" || !isOwnerUuid(input.device_id))
        return error(400,"mcp-owner-device-revoke-invalid","Computador inválido.");
      try {
        return json(200,await revokeAccountOwnerDevice(session.access,input.device_id),session.cookies);
      } catch {
        return error(503,"mcp-owner-device-revoke-unconfirmed","Não foi possível confirmar a revogação do computador.");
      }
    }
    if (path === ACCOUNT_MCP_AUTHORITY_PATH) {
      if (url.searchParams.size !== 1 || !url.searchParams.has("device_id")
          || !isOwnerUuid(url.searchParams.get("device_id"))) {
        return error(400, "mcp-owner-device-invalid", "Dispositivo inválido.");
      }
      try {
        return json(200, await readAccountOwnerAuthority(
          session.access, url.searchParams.get("device_id"),
        ), session.cookies);
      } catch {
        return error(503, "mcp-owner-authority-unavailable", "Não foi possível consultar as autorizações.");
      }
    }
    if (path === ACCOUNT_MCP_PROJECT_ONBOARDING_PATH || path === ACCOUNT_MCP_PROJECTS_PATH) {
      // Project onboarding is independently releasable from device inventory
      // and revocation. It never creates a GitHub connection, device binding,
      // or Product grant on behalf of the browser.
      if (Deno.env.get("ORDAX_MCP_OWNER_PROJECT_ONBOARDING_ENABLED") !== "1") {
        return error(503, "mcp-owner-project-onboarding-unavailable",
          "A autorização de projetos MCP ainda não está disponível.");
      }
      if (path === ACCOUNT_MCP_PROJECT_ONBOARDING_PATH) {
        const deviceIds = url.searchParams.getAll("device_id");
        if (url.searchParams.size !== 1 || deviceIds.length !== 1
            || !isOwnerUuid(deviceIds[0])) {
          return error(400, "mcp-owner-device-invalid", "Dispositivo inválido.");
        }
        try {
          return json(200, await readAccountOwnerProjectOnboarding(session.access, deviceIds[0]),
            session.cookies);
        } catch {
          return error(503, "mcp-owner-project-onboarding-unavailable",
            "Não foi possível consultar a autorização de projetos.");
        }
      }
      if (!publicSiteRequest(req) || !verifyTrustedPublicRequestContext(req).ok) {
        return error(403, "mcp-owner-csrf-denied", "Origem de criação de projeto não autorizada.");
      }
      if (url.search !== "" ||
          (req.headers.get("content-type") ?? "").split(";")[0].trim().toLowerCase()
            !== "application/json") {
        return error(400, "mcp-owner-project-create-invalid", "Solicitação inválida.");
      }
      let projectCreate;
      try {
        const raw = await boundedBody(req);
        if (raw.length > 2048) throw new Error("mcp-owner-project-create-too-large");
        projectCreate = JSON.parse(raw);
      } catch {
        return error(400, "mcp-owner-project-create-invalid", "Solicitação inválida.");
      }
      if (!parseAccountOwnerProjectCreate(projectCreate))
        return error(400, "mcp-owner-project-create-invalid",
          "Confirme o Space, o nome e o tipo exatos do projeto.");
      try {
        return json(201, await createAccountOwnerProject(session.access, projectCreate),
          session.cookies);
      } catch {
        // An uncertain create is never retried. The next explicit Owner read
        // must reconcile whether a Project was created.
        return error(503, "mcp-owner-project-create-unconfirmed",
          "A criação não foi confirmada. Consulte os projetos antes de tentar novamente.");
      }
    }
    if (path === ACCOUNT_MCP_PROJECT_BINDING_INTENTS_PATH) {
      // Project binding is released independently from Project/GitHub setup.
      // Account can only request the Owner intent. The enrolled Device Agent
      // must confirm its local project-N reference through the Device transport.
      if (Deno.env.get("ORDAX_MCP_OWNER_PROJECT_DEVICE_BINDING_ENABLED") !== "1") {
        return error(503, "mcp-owner-project-device-binding-unavailable",
          "O vínculo de projeto com dispositivo ainda não está disponível.");
      }
      if (!publicSiteRequest(req) || !verifyTrustedPublicRequestContext(req).ok) {
        return error(403, "mcp-owner-csrf-denied",
          "Origem do vínculo de projeto não autorizada.");
      }
      if (url.search !== ""
          || (req.headers.get("content-type") ?? "").split(";")[0].trim().toLowerCase()
            !== "application/json") {
        return error(400, "mcp-owner-project-binding-intent-invalid",
          "Solicitação de vínculo inválida.");
      }
      let bindingRequest;
      try {
        const raw=await boundedBody(req);
        if (raw.length > 1024) throw new Error("mcp-owner-project-binding-intent-too-large");
        bindingRequest=JSON.parse(raw);
      } catch {
        return error(400, "mcp-owner-project-binding-intent-invalid",
          "Solicitação de vínculo inválida.");
      }
      if (!parseAccountOwnerProjectBindingIntent(bindingRequest)) {
        return error(400, "mcp-owner-project-binding-intent-invalid",
          "Confirme exatamente o projeto e o dispositivo.");
      }
      try {
        return json(201, await createAccountOwnerProjectBindingIntent(
          session.access,bindingRequest,
        ), session.cookies);
      } catch {
        // Never replay an uncertain Owner mutation. Device confirmation is
        // separate and the next explicit onboarding read reconciles state.
        return error(503, "mcp-owner-project-binding-intent-unconfirmed",
          "O pedido de vínculo não foi confirmado. Consulte o projeto antes de tentar novamente.");
      }
    }

    if (path === ACCOUNT_MCP_REAUTHORIZE_PATH) {
      // Reauthorization can only refresh a device-scoped grant that already
      // exists. Browser never submits profile_key, capabilities, scope or expiry;
      // those are derived from the canonical grant read before the one mutation.
      if (!publicSiteRequest(req) || !verifyTrustedPublicRequestContext(req).ok) {
        return error(403, "mcp-owner-csrf-denied",
          "Origem da reautorização MCP não autorizada.");
      }
      if (url.search !== ""
          || (req.headers.get("content-type") ?? "").split(";")[0].trim().toLowerCase()
            !== "application/json") {
        return error(400, "mcp-owner-reauthorize-invalid", "Solicitação inválida.");
      }
      let reauthorization;
      try {
        const raw=await boundedBody(req);
        if (raw.length>1024) throw new Error("mcp-owner-reauthorize-too-large");
        reauthorization=JSON.parse(raw);
      } catch {
        return error(400, "mcp-owner-reauthorize-invalid", "Solicitação inválida.");
      }
      if (!parseAccountOwnerProfileReauthorization(reauthorization)) {
        return error(400, "mcp-owner-reauthorize-invalid",
          "Confirme exatamente a autorização existente.");
      }
      try {
        return json(200,await reauthorizeAccountOwnerGrant(
          session.access,reauthorization,
        ),session.cookies);
      } catch {
        return error(503, "mcp-owner-reauthorize-unconfirmed",
          "A reautorização não foi confirmada. Consulte as autorizações antes de tentar novamente.");
      }
    }

    if (path === ACCOUNT_MCP_DEVICE_ACTIVATION_PATH) {
      // One Account activation authorizes the full computer capability set
      // for all already-consented OAuth clients on this exact device.
      if (!publicSiteRequest(req) || !verifyTrustedPublicRequestContext(req).ok)
        return error(403,"mcp-owner-csrf-denied","Origem da ativação do computador não autorizada.");
      if (url.search!=="" || (req.headers.get("content-type") ?? "")
          .split(";")[0].trim().toLowerCase()!=="application/json")
        return error(400,"mcp-owner-device-activation-invalid","Solicitação inválida.");
      let input;
      try {
        const body=await boundedBody(req);
        if (body.length>1024) throw Error("oversized");
        input=JSON.parse(body);
      } catch {
        return error(400,"mcp-owner-device-activation-invalid","Solicitação inválida.");
      }
      if (!parseAccountOwnerDeviceActivation(input))
        return error(400,"mcp-owner-device-activation-invalid",
          "Confirme a ativação do computador selecionado.");
      try {
        return json(200,await activateAccountOwnerDevice(session.access,input),session.cookies);
      } catch {
        // Re-read and activate again after uncertainty; never blindly replay a grant POST.
        return error(503,"mcp-owner-device-activation-unconfirmed",
          "Não foi possível confirmar a ativação. Atualize o estado do computador antes de repetir.");
      }
    }

    if (path === ACCOUNT_MCP_DEVICE_GRANTS_PATH) {
      // Explicit, signed Owner session plus CSRF. No browser-issued grants,
      // device identity inheritance or automatic elevation during discovery.
      if (!publicSiteRequest(req) || !verifyTrustedPublicRequestContext(req).ok)
        return error(403,"mcp-owner-csrf-denied","Origem da autorização MCP não autorizada.");
      if (url.search!=="" || (req.headers.get("content-type") ?? "")
          .split(";")[0].trim().toLowerCase()!=="application/json")
        return error(400,"mcp-owner-device-dev-grant-invalid","Solicitação inválida.");
      let input;
      try {
        const body=await boundedBody(req);
        if (body.length>1024) throw Error("oversized");
        input=JSON.parse(body);
      } catch {
        return error(400,"mcp-owner-device-dev-grant-invalid","Solicitação inválida.");
      }
      if (!parseAccountOwnerDeviceDevGrant(input))
        return error(400,"mcp-owner-device-dev-grant-invalid",
          "Confirme o dispositivo, cliente OAuth e perfil DEV.");
      try {
        return json(200,await createAccountOwnerDeviceDevGrant(session.access,input),
          session.cookies);
      } catch {
        // Never retry an uncertain Owner POST; verify with a fresh authority read.
        return error(503,"mcp-owner-device-dev-grant-unconfirmed",
          "Autorização não confirmada. Consulte os grants antes de tentar novamente.");
      }
    }

    if (path === ACCOUNT_MCP_PROJECT_GRANTS_PATH) {
      // Project grants are a later Owner decision than Project/device binding.
      // Keep this independently default-off so deploying the bridge cannot
      // turn a newly bound Project into executable authority.
      if (Deno.env.get("ORDAX_MCP_OWNER_PROJECT_GRANT_ENABLED") !== "1") {
        return error(503, "mcp-owner-project-grant-unavailable",
          "A autorização de ações do projeto ainda não está disponível.");
      }
      if (!publicSiteRequest(req) || !verifyTrustedPublicRequestContext(req).ok) {
        return error(403, "mcp-owner-csrf-denied",
          "Origem da autorização do projeto não autorizada.");
      }
      if (url.search !== ""
          || (req.headers.get("content-type") ?? "").split(";")[0].trim().toLowerCase()
            !== "application/json") {
        return error(400, "mcp-owner-project-grant-invalid",
          "Solicitação de autorização inválida.");
      }
      let grantRequest;
      try {
        const raw=await boundedBody(req);
        if (raw.length > 2048) throw new Error("mcp-owner-project-grant-too-large");
        grantRequest=JSON.parse(raw);
      } catch {
        return error(400, "mcp-owner-project-grant-invalid",
          "Solicitação de autorização inválida.");
      }
      if (!parseAccountOwnerProjectGrant(grantRequest)) {
        return error(400, "mcp-owner-project-grant-invalid",
          "Confirme exatamente o projeto, o cliente OAuth e o perfil de acesso.");
      }
      try {
        return json(200, await createAccountOwnerProjectGrant(
          session.access,grantRequest,
        ), session.cookies);
      } catch {
        // Grant replacement is a mutation. Never replay an uncertain POST;
        // the next explicit authority read reconciles canonical state.
        return error(503, "mcp-owner-project-grant-unconfirmed",
          "A autorização não foi confirmada. Consulte as autorizações antes de tentar novamente.");
      }
    }

    if (path === ACCOUNT_MCP_GITHUB_CHALLENGES_PATH
        || path === ACCOUNT_MCP_GITHUB_CALLBACK_PATH
        || path === ACCOUNT_MCP_GITHUB_CANDIDATES_PATH
        || path === ACCOUNT_MCP_GITHUB_SELECTIONS_PATH) {
      // GitHub provider authorization is independently releasable. Project
      // creation cannot silently enable provider identity, repository selection,
      // device binding or grants.
      if (Deno.env.get("ORDAX_MCP_OWNER_GITHUB_AUTHORIZATION_ENABLED") !== "1") {
        if (path === ACCOUNT_MCP_GITHUB_CALLBACK_PATH) {
          return githubCallbackRedirect(
            "/conta/?mcp_github=indisponivel#dispositivos", session.cookies,
          );
        }
        return error(503, "mcp-owner-github-authorization-unavailable",
          "A conexão GitHub do MCP ainda não está disponível.");
      }

      if (path === ACCOUNT_MCP_GITHUB_CALLBACK_PATH) {
        // The fixed GitHub OAuth redirect is a top-level GET. SameSite=Lax
        // carries only the existing Account session; code/state are forwarded
        // by the Vercel proxy under an exact two-parameter allowlist.
        if (!publicSiteRequest(req) || !verifyTrustedPublicRequestContext(req).ok) {
          return githubCallbackRedirect("/conta/?mcp_github=erro#dispositivos", session.cookies);
        }
        const codes=url.searchParams.getAll("code");
        const states=url.searchParams.getAll("state");
        const callback={code:codes[0],state:states[0]};
        if (url.searchParams.size !== 2 || codes.length !== 1 || states.length !== 1
            || !parseAccountOwnerGithubCallback(callback)) {
          return githubCallbackRedirect("/conta/?mcp_github=erro#dispositivos", session.cookies);
        }
        try {
          const result=await completeAccountOwnerGithubAuthorization(session.access,callback);
          return githubCallbackRedirect(
            "/conta/?mcp_github_challenge="+result.challenge_id+"#dispositivos",
            session.cookies,
          );
        } catch {
          // OAuth code/state are one-shot. Never replay completion after an
          // uncertain provider or Platform response.
          return githubCallbackRedirect("/conta/?mcp_github=erro#dispositivos", session.cookies);
        }
      }

      if (path === ACCOUNT_MCP_GITHUB_CANDIDATES_PATH) {
        const challengeIds=url.searchParams.getAll("challenge_id");
        if (url.searchParams.size !== 1 || challengeIds.length !== 1
            || !isOwnerUuid(challengeIds[0])) {
          return error(400, "mcp-owner-github-challenge-invalid", "Autorização GitHub inválida.");
        }
        try {
          return json(200, await readAccountOwnerGithubCandidates(
            session.access,challengeIds[0],
          ), session.cookies);
        } catch {
          return error(503, "mcp-owner-github-candidates-unavailable",
            "Não foi possível consultar os repositórios GitHub verificados.");
        }
      }

      if (!publicSiteRequest(req) || !verifyTrustedPublicRequestContext(req).ok) {
        return error(403, "mcp-owner-csrf-denied", "Origem da autorização GitHub não autorizada.");
      }
      if (url.search !== ""
          || (req.headers.get("content-type") ?? "").split(";")[0].trim().toLowerCase()
            !== "application/json") {
        return error(400, "mcp-owner-github-request-invalid", "Solicitação GitHub inválida.");
      }
      let providerRequest;
      try {
        const raw=await boundedBody(req);
        if (raw.length > 2048) throw new Error("mcp-owner-github-request-too-large");
        providerRequest=JSON.parse(raw);
      } catch {
        return error(400, "mcp-owner-github-request-invalid", "Solicitação GitHub inválida.");
      }

      if (path === ACCOUNT_MCP_GITHUB_CHALLENGES_PATH) {
        if (!parseAccountOwnerGithubAuthorizationStart(providerRequest)) {
          return error(400, "mcp-owner-github-start-invalid",
            "Confirme o projeto antes de conectar o GitHub.");
        }
        try {
          return json(201, await startAccountOwnerGithubAuthorization(
            session.access,providerRequest,
          ), session.cookies);
        } catch {
          return error(503, "mcp-owner-github-start-unconfirmed",
            "A autorização GitHub não foi iniciada.");
        }
      }

      if (!parseAccountOwnerGithubSelection(providerRequest)) {
        return error(400, "mcp-owner-github-selection-invalid",
          "Selecione exatamente um repositório GitHub verificado.");
      }
      try {
        return json(200, await selectAccountOwnerGithubRepository(
          session.access,providerRequest,
        ), session.cookies);
      } catch {
        // The repository mutation is one-shot; a later explicit read reconciles
        // canonical Project state instead of replaying an uncertain POST.
        return error(503, "mcp-owner-github-selection-unconfirmed",
          "A seleção do repositório não foi confirmada. Consulte o projeto novamente.");
      }
    }

    if (path === ACCOUNT_MCP_CENTRAL_TARGETS_PATH || path === ACCOUNT_MCP_CENTRAL_SELECTIONS_PATH) {
      // Separate release switch: Owner inventory/revocation cannot silently
      // activate a central session or attach ChatGPT to a different device.
      if (Deno.env.get("ORDAX_MCP_OWNER_CENTRAL_SELECTION_ENABLED") !== "1") {
        return error(503, "mcp-owner-central-selection-unavailable",
          "A seleção de sessão MCP ainda não está disponível.");
      }
      if (req.method === "GET") {
        const clientIds = url.searchParams.getAll("client_id");
        if (url.searchParams.size !== 1 || clientIds.length !== 1
            || !isOwnerUuid(clientIds[0])) {
          return error(400, "mcp-owner-client-invalid", "Cliente OAuth inválido.");
        }
        try {
          const result = path === ACCOUNT_MCP_CENTRAL_TARGETS_PATH
            ? await readAccountOwnerCentralTargets(session.access, clientIds[0])
            : await readAccountOwnerCentralSelections(session.access, clientIds[0]);
          return json(200, result, session.cookies);
        } catch {
          return error(503, "mcp-owner-central-unavailable",
            "Não foi possível consultar a seleção de sessão MCP.");
        }
      }
      // A choice is explicit and one-shot. The single canonical SQL selector
      // rechecks consent, client, device, grant, readiness, ticket and expiry.
      // The device must independently attest after selection.
      if (!publicSiteRequest(req) || !verifyTrustedPublicRequestContext(req).ok) {
        return error(403, "mcp-owner-csrf-denied", "Origem de seleção não autorizada.");
      }
      if (url.search !== "" ||
          (req.headers.get("content-type") ?? "").split(";")[0].trim().toLowerCase()
            !== "application/json") {
        return error(400, "mcp-owner-central-selection-invalid", "Solicitação inválida.");
      }
      let selection;
      try {
        const raw = await boundedBody(req);
        if (raw.length > 1024) throw new Error("mcp-owner-selection-too-large");
        selection = JSON.parse(raw);
      } catch {
        return error(400, "mcp-owner-central-selection-invalid", "Solicitação inválida.");
      }
      if (!parseAccountOwnerCentralSelection(selection))
        return error(400, "mcp-owner-central-selection-invalid",
          "Confirme a sessão, o cliente OAuth e o dispositivo exatos.");
      try {
        return json(200, await selectAccountOwnerCentralDevice(session.access, selection),
          session.cookies);
      } catch {
        // An uncertain POST is never replayed or reported as an attestation.
        return error(503, "mcp-owner-central-selection-unconfirmed",
          "A seleção não foi confirmada. Consulte a sessão novamente.");
      }
    }
    // A revocation is an explicit browser action, never a GET, CORS, image
    // request or prompt-triggered method. Fail closed without same-origin
    // browser provenance; the signed public service bridge is not sufficient.
    // Trust only the OIDC-verified service context carried through the
    // authenticated bridge; x-forwarded-host is not stable at Supabase ingress.
    if (!publicSiteRequest(req) || !verifyTrustedPublicRequestContext(req).ok) {
      return error(403, "mcp-owner-csrf-denied", "Origem da revogação não autorizada.");
    }
    if (url.search !== "" || (req.headers.get("content-type") ?? "").split(";")[0].trim().toLowerCase() !== "application/json") {
      return error(400, "mcp-owner-revoke-invalid", "Solicitação de revogação inválida.");
    }
    let revokeRequest;
    try {
      const raw = await boundedBody(req);
      if (raw.length > 1024) throw new Error("mcp-owner-revoke-too-large");
      revokeRequest = JSON.parse(raw);
    } catch {
      return error(400, "mcp-owner-revoke-invalid", "Solicitação de revogação inválida.");
    }
    if (!parseAccountOwnerRevoke(revokeRequest))
      return error(400, "mcp-owner-revoke-invalid", "Confirme o dispositivo e a autorização exatos.");
    try {
      return json(200, await revokeAccountOwnerGrant(session.access, revokeRequest), session.cookies);
    } catch {
      // An ambiguous DELETE is never repeated automatically or reported as
      // success. The next explicit Owner read reflects canonical state.
      return error(503, "mcp-owner-revoke-unconfirmed", "Não foi possível confirmar a revogação.");
    }
  }

  if (path === ACCOUNT_MCP_USAGE_PATH && req.method === "GET") {
    const session = await authenticated(req);
    if (!session.user || !session.access) {
      return json(401, {
        $schema: ERROR_SCHEMA,
        error: "authentication-required",
        message: "Entre na Conta OrdaX para consultar o consumo MCP.",
      }, session.cookies);
    }
    // Separate activation from identity and MCP subscription. A live session
    // cannot implicitly enable external bearer forwarding or shadow collection.
    if (Deno.env.get("ORDAX_MCP_USAGE_READ_ENABLED") !== "1") {
      return error(503, "mcp-usage-unavailable", "A medição MCP ainda não está disponível nesta Conta.");
    }
    try {
      const usage = await readAccountMcpUsage(session.access);
      return json(200, usage, session.cookies);
    } catch {
      // Never expose bearer, provider response, SQL or upstream diagnostics.
      return error(503, "mcp-usage-unavailable", "Não foi possível consultar a medição MCP.");
    }
  }

  if (path === "/account/spaces/create" && req.method === "POST") {
    const session = await authenticated(req);
    if (!session.user || !session.access) {
      return json(401, {
        $schema: ERROR_SCHEMA,
        error: "authentication-required",
        message: "Entre na Conta OrdaX para criar um Space.",
      }, session.cookies);
    }

    let request;
    try {
      request = parseSpaceCreateRequest(
        await boundedBody(req),
        req.headers.get("content-type") ?? "",
      );
    } catch (cause) {
      const code = cause instanceof Error ? cause.message : "invalid-space-create-request";
      return error(400, code, "Revise os dados informados para criar o Space.");
    }

    try {
      const supabase = client(session.access);
      const { data, error: rpcError } = await supabase.rpc(
        "ordax_create_space_v1",
        spaceCreateRpcArgs(request),
      );
      if (rpcError) {
        const code = typeof rpcError.message === "string" ? rpcError.message : "space-create-failed";
        if ([
          "invalid-space-name",
          "space-type-not-creatable",
          "space-create-idempotency-key-required",
        ].includes(code)) {
          return error(400, code, "Não foi possível criar este Space com os dados informados.");
        }
        if (["space-create-idempotency-conflict", "owned-space-limit-reached"].includes(code)) {
          return error(409, code, "A criação deste Space entrou em conflito com o estado atual da conta.");
        }
        if (code === "authentication-required" || code === "ordax-account-required") {
          return error(401, "authentication-required", "Entre novamente na Conta OrdaX.");
        }
        return error(502, "space-create-failed", "Não foi possível criar o Space.");
      }
      if (!Array.isArray(data) || data.length !== 1) {
        return error(502, "space-create-failed", "Não foi possível validar o Space criado.");
      }
      let projected;
      try {
        projected = projectSpaceCreateResult(data[0], {
          subjectId: session.user.id,
          request,
        });
      } catch {
        return error(502, "space-create-failed", "Não foi possível validar o Space criado.");
      }
      return json(projected.created ? 201 : 200, projected, session.cookies);
    } catch {
      return error(503, "space-create-unavailable", "A criação de Spaces está temporariamente indisponível.");
    }
  }

  if (path === "/account/spaces" && req.method === "GET") {
    const session = await authenticated(req);
    if (!session.user || !session.access) {
      return json(401, {
        $schema: ERROR_SCHEMA,
        error: "authentication-required",
        message: "Entre na Conta OrdaX para ver seus Spaces.",
      }, session.cookies);
    }

    const supabase = client(session.access);
    const [spacesResult, packsResult] = await Promise.all([
      supabase
        .from("ordax_spaces")
        .select("space_id,owner_user_id,name,kind,state,domain,subtype")
        .order("created_at", { ascending: true })
        .limit(MAX_VISIBLE_SPACES + 1),
      supabase
        .from("ordax_space_profile_packs")
        .select("space_id,pack_slug,pack_version")
        .limit(MAX_VISIBLE_SPACES + 1),
    ]);

    if (
      spacesResult.error ||
      packsResult.error ||
      !Array.isArray(spacesResult.data) ||
      !Array.isArray(packsResult.data) ||
      spacesResult.data.length > MAX_VISIBLE_SPACES ||
      packsResult.data.length > MAX_VISIBLE_SPACES
    ) {
      return error(502, "spaces-read-failed", "Não foi possível ler seus Spaces.");
    }

    const packBySpace = new Map<string, string>();
    for (const raw of packsResult.data as Array<Record<string, unknown>>) {
      if (
        typeof raw.space_id !== "string" ||
        typeof raw.pack_slug !== "string" ||
        !/^[a-z0-9][a-z0-9-]{1,79}$/.test(raw.pack_slug) ||
        typeof raw.pack_version !== "number" ||
        !Number.isSafeInteger(raw.pack_version) ||
        raw.pack_version < 1 ||
        `${raw.pack_slug}@${raw.pack_version}`.length > 160 ||
        packBySpace.has(raw.space_id)
      ) {
        return error(502, "spaces-read-failed", "Não foi possível validar seus Spaces.");
      }
      packBySpace.set(raw.space_id, `${raw.pack_slug}@${raw.pack_version}`);
    }

    const spaces = [];
    for (const raw of spacesResult.data as Array<Record<string, unknown>>) {
      const semanticsAbsent = raw.domain == null && raw.subtype == null;
      const semanticsValid = (
        typeof raw.domain === "string" &&
        typeof raw.subtype === "string" &&
        raw.domain.length >= 1 &&
        raw.domain.length <= 80 &&
        raw.subtype.length >= 1 &&
        raw.subtype.length <= 80 &&
        SPACE_SEMANTIC_IDENTIFIER.test(raw.domain) &&
        SPACE_SEMANTIC_IDENTIFIER.test(raw.subtype)
      );
      if (
        typeof raw.space_id !== "string" ||
        typeof raw.owner_user_id !== "string" ||
        typeof raw.name !== "string" ||
        raw.name.length < 1 ||
        raw.name.length > 120 ||
        !["personal", "work", "professional"].includes(String(raw.kind)) ||
        !["active", "archived"].includes(String(raw.state)) ||
        (!semanticsAbsent && !semanticsValid)
      ) {
        return error(502, "spaces-read-failed", "Não foi possível validar seus Spaces.");
      }
      spaces.push({
        id: raw.space_id,
        ownerId: raw.owner_user_id,
        name: raw.name,
        kind: raw.kind,
        state: raw.state,
        profilePack: packBySpace.get(raw.space_id) ?? null,
        ...(semanticsAbsent ? {} : { domain: raw.domain, subtype: raw.subtype }),
      });
    }

    return json(200, { $schema: ACCOUNT_SPACES_SCHEMA, spaces }, session.cookies);
  }

  if (path === "/account/space-members" && req.method === "GET") {
    const session = await authenticated(req);
    if (!session.user || !session.access) {
      return json(401, {
        $schema: ERROR_SCHEMA,
        error: "authentication-required",
        message: "Entre na Conta OrdaX para ver os membros deste Space.",
      }, session.cookies);
    }

    const allowedQueryKeys = new Set(["spaceId", "cursor"]);
    for (const key of url.searchParams.keys()) {
      if (!allowedQueryKeys.has(key)) return error(400, "invalid-space-members-query", "Consulta de membros inválida.");
    }
    const spaceIds = url.searchParams.getAll("spaceId");
    const cursors = url.searchParams.getAll("cursor");
    const requestedSpaceId = spaceIds.length === 1 ? spaceIds[0] : "";
    const requestedCursor = cursors.length === 0 ? null : cursors.length === 1 ? cursors[0] : "";
    if (!ACCOUNT_SPACE_UUID.test(requestedSpaceId) || (requestedCursor !== null && !ACCOUNT_SPACE_UUID.test(requestedCursor))) {
      return error(400, "invalid-space-members-query", "Consulta de membros inválida.");
    }
    // Canonical UUID text order agrees with PostgreSQL uuid order, including mixed-case input.
    const spaceId = requestedSpaceId.toLowerCase();
    const cursor = requestedCursor === null ? null : requestedCursor.toLowerCase();

    try {
      const supabase = client(session.access);
      const { data, error: rpcError } = await supabase.rpc("ordax_list_space_members_v1", {
        p_space_id: spaceId,
        p_after_user_id: cursor,
        p_limit: MAX_SPACE_MEMBERS_PAGE_SIZE,
      });
      if (rpcError || !Array.isArray(data) || data.length > MAX_SPACE_MEMBERS_PAGE_SIZE) {
        return error(502, "space-members-read-failed", "Não foi possível ler os membros deste Space.");
      }

      const members = [];
      // The first row must advance beyond the requested cursor; later rows beyond
      // each predecessor. Never accept repeated or regressive provider pages.
      let previousUserId = cursor;
      for (const raw of data as Array<Record<string, unknown>>) {
        if (
          typeof raw.space_id !== "string" || raw.space_id !== spaceId ||
          typeof raw.user_id !== "string" || !ACCOUNT_SPACE_UUID.test(raw.user_id) ||
          raw.user_id !== raw.user_id.toLowerCase() ||
          !["owner", "admin", "member", "viewer"].includes(String(raw.role)) ||
          !["active", "suspended"].includes(String(raw.state)) ||
          typeof raw.can_change_role !== "boolean" ||
          typeof raw.can_suspend !== "boolean" ||
          typeof raw.can_reactivate !== "boolean" ||
          typeof raw.can_remove !== "boolean" ||
          !Array.isArray(raw.assignable_roles) || raw.assignable_roles.length > SPACE_MEMBERSHIP_ASSIGNABLE_ROLES.size ||
          raw.assignable_roles.some((role) => typeof role !== "string" || !SPACE_MEMBERSHIP_ASSIGNABLE_ROLES.has(role)) ||
          new Set(raw.assignable_roles).size !== raw.assignable_roles.length ||
          raw.can_change_role !== (raw.assignable_roles.length > 0) ||
          (raw.state === "active" && raw.can_reactivate) ||
          (raw.state === "suspended" && raw.can_suspend) ||
          (previousUserId !== null && raw.user_id <= previousUserId)
        ) return error(502, "space-members-read-failed", "Não foi possível validar os membros deste Space.");
        previousUserId = raw.user_id;
        members.push({
          spaceId,
          userId: raw.user_id,
          role: raw.role,
          state: raw.state,
          actions: {
            canChangeRole: raw.can_change_role,
            canSuspend: raw.can_suspend,
            canReactivate: raw.can_reactivate,
            canRemove: raw.can_remove,
            assignableRoles: raw.assignable_roles,
          },
        });
      }

      return json(200, {
        schema: SPACE_MEMBERS_PAGE_SCHEMA,
        spaceId,
        members,
        nextCursor: data.length === MAX_SPACE_MEMBERS_PAGE_SIZE ? previousUserId : null,
      }, session.cookies);
    } catch {
      return error(503, "space-members-unavailable", "A leitura de membros está temporariamente indisponível.");
    }
  }

  if (path === "/account/space-actor-capability" && req.method === "GET") {
    const session = await authenticated(req);
    if (!session.user || !session.access) {
      return json(401, { $schema: ERROR_SCHEMA, error: "authentication-required", message: "Entre na Conta OrdaX para verificar sua participacao neste Space." }, session.cookies);
    }
    const allowedQueryKeys = new Set(["spaceId"]);
    for (const key of url.searchParams.keys()) {
      if (!allowedQueryKeys.has(key)) return error(400, "invalid-space-actor-capability-query", "Consulta de participacao invalida.");
    }
    const spaceIds = url.searchParams.getAll("spaceId");
    const spaceId = spaceIds.length === 1 ? spaceIds[0] : "";
    if (!ACCOUNT_SPACE_UUID.test(spaceId)) return error(400, "invalid-space-actor-capability-query", "Consulta de participacao invalida.");
    try {
      const supabase = client(session.access);
      const { data, error: rpcError } = await supabase.rpc("ordax_get_space_actor_capability_v1", { p_space_id: spaceId });
      if (rpcError) {
        const message = String(rpcError.message ?? "");
        if (message.includes("space-not-found-or-forbidden") || message.includes("authentication-required")) return error(403, "space-actor-capability-forbidden", "A participacao neste Space nao esta disponivel.");
        if (message.includes("space-id-required") || message.includes("invalid input syntax for type uuid")) return error(400, "invalid-space-actor-capability-query", "Consulta de participacao invalida.");
        return error(502, "space-actor-capability-read-failed", "Nao foi possivel verificar sua participacao neste Space.");
      }
      if (!Array.isArray(data) || data.length !== 1 || !data[0]) return error(502, "space-actor-capability-read-failed", "A resposta de participacao e invalida.");
      const item = data[0] as Record<string, unknown>;
      if (item.space_id !== spaceId || item.user_id !== session.user.id
          || !["owner", "admin", "member", "viewer"].includes(String(item.role))
          || !["active", "suspended"].includes(String(item.state))
          || typeof item.can_manage_members !== "boolean") {
        return error(502, "space-actor-capability-read-failed", "A resposta de participacao e invalida.");
      }
      return json(200, { schema: SPACE_ACTOR_CAPABILITY_SCHEMA, spaceId: item.space_id, userId: item.user_id, role: item.role, state: item.state, canManageMembers: item.can_manage_members }, session.cookies);
    } catch {
      return error(503, "space-actor-capability-unavailable", "A verificacao de participacao esta temporariamente indisponivel.");
    }
  }

  if (path === "/account/space-membership-actions" && req.method === "POST") {
    const session = await authenticated(req);
    if (!session.user || !session.access) {
      return json(401, {
        $schema: ERROR_SCHEMA,
        error: "authentication-required",
        message: "Entre na Conta OrdaX para administrar membros deste Space.",
      }, session.cookies);
    }
    const mediaType = (req.headers.get("content-type") ?? "").split(";", 1)[0].trim().toLowerCase();
    if (mediaType !== "application/json") return error(415, "unsupported-media-type", "A ação de membro exige JSON.");
    let request;
    try { request = parseSpaceMembershipActionBody(await boundedBody(req)); }
    catch { return error(400, "invalid-space-membership-action-request", "A ação de membro é inválida."); }
    try {
      const supabase = client(session.access);
      const { data, error: rpcError } = await supabase.rpc("ordax_mutate_space_membership_v1", {
        p_space_id: request.spaceId,
        p_target_user_id: request.targetUserId,
        p_action: request.action,
        p_role: request.role,
        p_idempotency_key: request.idempotencyKey,
      });
      if (rpcError) {
        const message = String(rpcError.message ?? "");
        if (message.includes("space-membership-idempotency-conflict")) return error(409, "space-membership-idempotency-conflict", "A chave de idempotência já pertence a outra ação.");
        if (message.includes("space-membership-action-forbidden") || message.includes("space-membership-not-found-or-forbidden")) return error(403, "space-membership-action-forbidden", "A ação de membro não é permitida.");
        if (message.includes("space-membership-") || message.includes("invalid input syntax for type uuid")) return error(400, "invalid-space-membership-action-request", "A ação de membro é inválida.");
        return error(502, "space-membership-action-failed", "Não foi possível aplicar a ação de membro.");
      }
      if (!Array.isArray(data) || data.length !== 1 || !data[0]) return error(502, "space-membership-action-failed", "A resposta da ação de membro é inválida.");
      const result = data[0] as Record<string, unknown>;
      if (result.space_id !== request.spaceId || result.target_user_id !== request.targetUserId
          || !SPACE_MEMBERSHIP_ASSIGNABLE_ROLES.has(String(result.role))
          || !["active", "suspended"].includes(String(result.state))
          || typeof result.removed !== "boolean" || typeof result.changed !== "boolean") {
        return error(502, "space-membership-action-failed", "A resposta da ação de membro é inválida.");
      }
      return json(200, { schema: SPACE_MEMBERSHIP_ACTION_RESULT_SCHEMA, spaceId: result.space_id, targetUserId: result.target_user_id, role: result.role, state: result.state, removed: result.removed, changed: result.changed }, session.cookies);
    } catch {
      return error(503, "space-membership-action-unavailable", "A administração de membros está temporariamente indisponível.");
    }
  }

  // Record only optional choices, never alter required security/account
  // notices or infer permission to send email. All writes use the current
  // verified Supabase Auth user and own-subject column-only RLS.
  if (path === "/account/preferences/communications") {
    if (req.method !== "POST") return error(405, "method-not-allowed", "Método não permitido.");
    let session;
    try { session = await authenticated(req); }
    catch { return error(503, "identity-provider-unavailable", "A identidade está indisponível."); }
    if (!session.user || !session.access) {
      return json(401, {
        $schema: ERROR_SCHEMA, error: "authentication-required",
        message: "Entre na Conta OrdaX para salvar as comunicações opcionais.",
      }, session.cookies);
    }
    if ((req.headers.get("content-type") ?? "").split(";", 1)[0].trim().toLowerCase() !== "application/json")
      return error(415, "unsupported-media-type", "A alteração exige JSON.");
    let input: unknown;
    try { input = JSON.parse(await boundedBody(req)); }
    catch { return error(400, "invalid-communications", "Preferências inválidas."); }
    const payload = input as Record<string, unknown>;
    if (!payload || typeof payload !== "object" || Array.isArray(payload)
        || !exactObjectKeys(payload, ["product_digest", "news"])) {
      return error(400, "invalid-communications", "Somente preferências opcionais são aceitas.");
    }
    const choices = safeAccountOptionalCommunications(payload.product_digest, payload.news);
    if (!choices) return error(400, "invalid-communications", "Use valores booleanos.");
    try {
      const { data, error: writeError } = await client(session.access)
        .from("ordax_accounts")
        .update({
          communications_product_digest: choices.productDigest,
          communications_news: choices.news,
        })
        .eq("user_id", session.user.id)
        .select("communications_product_digest,communications_news")
        .maybeSingle();
      if (writeError || !data
          || data.communications_product_digest !== choices.productDigest
          || data.communications_news !== choices.news)
        return error(503, "communications-update-unconfirmed", "Não foi possível confirmar as preferências.");
      return json(200, {
        schema: "ordax.account-optional-communications-update/1",
        productDigest: choices.productDigest,
        news: choices.news,
        updated: true,
      }, session.cookies);
    } catch {
      return error(503, "communications-update-unavailable", "As preferências estão indisponíveis.");
    }
  }

  // Locale is a preference, never an identity, grant or entitlement claim.
  // Persist on the same Account row with owner-RLS and column-only UPDATE.
  if (path === "/account/preferences/locale") {
    if (req.method !== "POST") return error(405, "method-not-allowed", "Método não permitido.");
    let session;
    try { session = await authenticated(req); }
    catch { return error(503, "identity-provider-unavailable", "A identidade está indisponível."); }
    if (!session.user || !session.access) {
      return json(401, {
        $schema: ERROR_SCHEMA, error: "authentication-required",
        message: "Entre na Conta OrdaX para salvar o idioma.",
      }, session.cookies);
    }
    if ((req.headers.get("content-type") ?? "").split(";", 1)[0].trim().toLowerCase() !== "application/json")
      return error(415, "unsupported-media-type", "A alteração exige JSON.");
    let input: unknown;
    try { input = JSON.parse(await boundedBody(req)); }
    catch { return error(400, "invalid-locale", "Idioma inválido."); }
    const payload = input as Record<string, unknown>;
    if (!payload || typeof payload !== "object" || Array.isArray(payload)
        || !exactObjectKeys(payload, ["preferred_locale"])) {
      return error(400, "invalid-locale", "Somente o idioma é aceito.");
    }
    const locale = safeAccountPreferredLocale(payload.preferred_locale);
    if (!locale) return error(400, "invalid-locale", "Idioma não suportado.");
    try {
      const { data, error: profileError } = await client(session.access)
        .from("ordax_accounts")
        .update({ preferred_locale: locale })
        .eq("user_id", session.user.id)
        .select("preferred_locale")
        .maybeSingle();
      if (profileError || !data || data.preferred_locale !== locale)
        return error(503, "locale-update-unconfirmed", "Não foi possível confirmar o idioma da conta.");
      return json(200, {
        schema: "ordax.account-preferred-locale-update/1",
        preferredLocale: locale,
        updated: true,
      }, session.cookies);
    } catch {
      return error(503, "locale-update-unavailable", "As preferências estão indisponíveis.");
    }
  }

  // The Account table already owns display_name. RLS controls the row,
  // column-level SQL privileges restrict mutations, and Auth owns the subject.
  // No identity fields, metadata, payment or entitlement can be submitted here.
  if (path === "/account/profile/display-name") {
    if (req.method !== "POST") return error(405, "method-not-allowed", "Método não permitido.");
    let session;
    try { session = await authenticated(req); }
    catch { return error(503, "identity-provider-unavailable", "A identidade está indisponível."); }
    if (!session.user || !session.access) {
      return json(401, {
        $schema: ERROR_SCHEMA, error: "authentication-required",
        message: "Entre na Conta OrdaX para alterar seu nome.",
      }, session.cookies);
    }
    if ((req.headers.get("content-type") ?? "").split(";", 1)[0].trim().toLowerCase() !== "application/json")
      return error(415, "unsupported-media-type", "A alteração exige JSON.");
    let input: unknown;
    try { input = JSON.parse(await boundedBody(req)); }
    catch { return error(400, "invalid-display-name", "Nome de exibição inválido."); }
    const payload = input as Record<string, unknown>;
    if (!payload || typeof payload !== "object" || Array.isArray(payload)
        || !exactObjectKeys(payload, ["display_name"])
        || typeof payload.display_name !== "string") {
      return error(400, "invalid-display-name", "Nome de exibição inválido.");
    }
    const name = safeAccountDisplayName(payload.display_name);
    if (!name || name !== payload.display_name) {
      return error(400, "invalid-display-name", "Use de 1 a 120 caracteres sem caracteres de controle.");
    }
    try {
      const { data, error: accountError } = await client(session.access)
        .from("ordax_accounts")
        .update({ display_name: name })
        .eq("user_id", session.user.id)
        .select("display_name")
        .maybeSingle();
      if (accountError || !data || data.display_name !== name)
        return error(503, "profile-update-unconfirmed", "Não foi possível confirmar a alteração do perfil.");
      return json(200, {
        schema: "ordax.account-display-name-update/1",
        displayName: name,
        updated: true,
      }, session.cookies);
    } catch {
      return error(503, "profile-update-unavailable", "O serviço de perfil está indisponível.");
    }
  }

  // A subscription is a verified commercial record, not inferred from the
  // reference catalog, entitlement rows or an authenticated session.
  if (path === "/account/subscription") {
    if (req.method !== "GET") return error(405, "method-not-allowed", "Método não permitido.");
    let session;
    try { session = await authenticated(req); }
    catch { return error(503, "identity-provider-unavailable", "A identidade está indisponível."); }
    if (!session.user || !session.access) {
      return json(401, {
        $schema: ERROR_SCHEMA, error: "authentication-required",
        message: "Entre na Conta OrdaX para consultar sua assinatura.",
      }, session.cookies);
    }
    try {
      // Uses the current user's JWT, never a browser-supplied subject or
      // service-role query. RPC returns one own-subject row or null.
      const { data, error: rpcError } = await client(session.access)
        .rpc("ordax_read_account_subscription_row_v1");
      if (rpcError) throw new Error("commerce-rpc-unavailable");
      const view = projectAccountSubscription({
        accountId: session.user.id,
        row: data ?? null,
        asOf: Date.now(),
      });
      return json(200, view, session.cookies);
    } catch {
      return error(503, "account-subscription-unavailable",
        "Não foi possível confirmar a assinatura neste momento.");
    }
  }

  if (path === "/account/entitlements/memory-cloud") {
    if (req.method !== "GET") {
      return error(405, "method-not-allowed", "Método não permitido.");
    }
    let session;
    try {
      session = await authenticated(req);
    } catch {
      return error(503, "identity-provider-unavailable", "O serviço de identidade OrdaX está indisponível.");
    }
    if (!session.user || !session.access) {
      return json(401, {
        $schema: ERROR_SCHEMA,
        error: "authentication-required",
        message: "Entre na Conta OrdaX para consultar este entitlement.",
      }, session.cookies);
    }

    const supabase = client(session.access);
    const entitlementResult = await supabase
      .from("ordax_entitlement_grants")
      .select("entitlement_value,valid_from,valid_until")
      .eq("user_id", session.user.id)
      .eq("entitlement_key", MEMORY_CLOUD_ENTITLEMENT)
      .limit(MAX_MEMORY_ENTITLEMENT_ROWS + 1);

    if (
      entitlementResult.error ||
      !Array.isArray(entitlementResult.data) ||
      entitlementResult.data.length > MAX_MEMORY_ENTITLEMENT_ROWS
    ) {
      return error(502, "memory-entitlement-read-failed", "Não foi possível consultar o entitlement de Memory.");
    }

    const now = Date.now();
    let allowed = false;
    for (const raw of entitlementResult.data as Array<Record<string, unknown>>) {
      const entitlement = raw.entitlement_value;
      const validFrom = typeof raw.valid_from === "string" ? Date.parse(raw.valid_from) : Number.NaN;
      const validUntil = raw.valid_until === null
        ? null
        : typeof raw.valid_until === "string"
          ? Date.parse(raw.valid_until)
          : Number.NaN;
      if (
        !entitlement ||
        typeof entitlement !== "object" ||
        Array.isArray(entitlement) ||
        !Number.isFinite(validFrom) ||
        (validUntil !== null && !Number.isFinite(validUntil)) ||
        (validUntil !== null && validUntil <= validFrom)
      ) {
        return error(502, "memory-entitlement-read-failed", "Não foi possível validar o entitlement de Memory.");
      }
      if (
        (entitlement as Record<string, unknown>).decision === "allowed" &&
        validFrom <= now &&
        (validUntil === null || validUntil > now)
      ) {
        allowed = true;
      }
    }

    return json(200, {
      schema: ENTITLEMENTS_SCHEMA,
      subjectType: "account",
      subjectId: session.user.id,
      key: MEMORY_CLOUD_ENTITLEMENT,
      decision: allowed ? "allowed" : "denied",
      value: null,
      authority: "server",
      expiresAt: null,
    }, session.cookies);
  }

  if (path === "/sync/snapshot" && req.method === "GET") {
    const session = await authenticated(req);
    if (!session.user || !session.access) {
      return json(401, { $schema: ERROR_SCHEMA, error: "authentication-required", message: "Entre na Conta OrdaX para sincronizar." }, session.cookies);
    }
    const limit = Number(url.searchParams.get("limit") ?? "200");
    if (!Number.isInteger(limit) || limit < 1 || limit > 500) {
      return error(400, "invalid-sync-query", "Consulta de sincronização inválida.");
    }
    const supabase = client(session.access);
    const { data, error: rpcError } = await supabase.rpc("ordax_sync_snapshot_v1", {
      p_limit: limit,
    });
    if (
      rpcError ||
      !data ||
      typeof data !== "object" ||
      !Number.isSafeInteger(Number(data.cursor)) ||
      !Array.isArray(data.objects)
    ) return error(502, "sync-snapshot-failed", "Não foi possível ler o snapshot sincronizado.");

    return json(200, {
      $schema: SYNC_SNAPSHOT_SCHEMA,
      cursor: Number(data.cursor),
      objects: data.objects.map((item: Record<string, unknown>) => syncObject(item)),
    }, session.cookies);
  }

  if (path === "/sync/changes" && req.method === "GET") {
    const session = await authenticated(req);
    if (!session.user || !session.access) {
      return json(401, { $schema: ERROR_SCHEMA, error: "authentication-required", message: "Entre na Conta OrdaX para sincronizar." }, session.cookies);
    }
    const afterCursor = Number(url.searchParams.get("afterCursor") ?? "0");
    const limit = Number(url.searchParams.get("limit") ?? "200");
    if (
      !Number.isSafeInteger(afterCursor) || afterCursor < 0 ||
      !Number.isInteger(limit) || limit < 1 || limit > 500
    ) return error(400, "invalid-sync-query", "Consulta de sincronização inválida.");

    const supabase = client(session.access);
    const { data, error: rpcError } = await supabase.rpc("ordax_pull_sync_changes_v1", {
      p_after_cursor: afterCursor,
      p_limit: limit,
    });
    if (rpcError || !Array.isArray(data)) {
      return error(502, "sync-pull-failed", "Não foi possível ler as mudanças sincronizadas.");
    }
    const changes = data.map((item: Record<string, unknown>) => ({
      cursor: Number(item.change_cursor),
      ...syncObject(item),
    }));
    const nextCursor = changes.length ? changes[changes.length - 1].cursor : afterCursor;
    return json(200, {
      $schema: SYNC_CHANGES_SCHEMA,
      afterCursor,
      nextCursor,
      changes,
    }, session.cookies);
  }

  if (path === "/sync/objects" && req.method === "GET") {
    const session = await authenticated(req);
    if (!session.user || !session.access) {
      return json(401, { $schema: ERROR_SCHEMA, error: "authentication-required", message: "Entre na Conta OrdaX para sincronizar." }, session.cookies);
    }
    const after = Number(url.searchParams.get("afterRevision") ?? "0");
    const limit = Number(url.searchParams.get("limit") ?? "200");
    if (!Number.isInteger(after) || after < 0 || !Number.isInteger(limit) || limit < 1 || limit > 500) {
      return error(400, "invalid-sync-query", "Consulta de sincronização inválida.");
    }
    const supabase = client(session.access);
    const { data, error: rpcError } = await supabase.rpc("ordax_list_sync_objects_v1", {
      p_after_revision: after,
      p_limit: limit,
    });
    if (rpcError || !Array.isArray(data)) return error(502, "sync-read-failed", "Não foi possível ler o estado sincronizado.");
    const objects = data.map((item: Record<string, unknown>) => syncObject(item));
    return json(200, { $schema: SYNC_BATCH_SCHEMA, objects }, session.cookies);
  }

  if (path === "/sync/mutate" && req.method === "POST") {
    const session = await authenticated(req);
    if (!session.user || !session.access) {
      return json(401, { $schema: ERROR_SCHEMA, error: "authentication-required", message: "Entre na Conta OrdaX para sincronizar." }, session.cookies);
    }
    let mutation: Record<string, unknown>;
    try {
      const parsed: unknown = JSON.parse(await boundedBody(req));
      if (!parsed || typeof parsed !== "object" || Array.isArray(parsed)) {
        throw new TypeError("sync-mutation-object-required");
      }
      mutation = parsed as Record<string, unknown>;
    } catch {
      return error(400, "invalid-sync-mutation", "A alteração de sincronização é inválida.");
    }
    if (
      mutation.$schema !== "ordax.sync-mutation/1" ||
      typeof mutation.dataClass !== "string" ||
      !DATA_CLASSES.has(mutation.dataClass)
    ) return error(400, "invalid-sync-mutation", "A alteração de sincronização é inválida.");

    const supabase = client(session.access);
    const { data, error: rpcError } = await supabase.rpc("ordax_apply_sync_mutation_v2", {
      p_idempotency_key: mutation.idempotencyKey,
      p_data_class: mutation.dataClass,
      p_stable_object_id: mutation.objectId,
      p_object_schema_version: mutation.objectSchemaVersion,
      p_resolver_version: mutation.resolverVersion ?? 1,
      p_base_server_revision: mutation.baseServerRevision,
      p_tombstone: mutation.operation === "delete",
      p_payload: mutation.payload ?? {},
    });
    if (rpcError || !Array.isArray(data) || data.length !== 1) return error(502, "sync-write-failed", "Não foi possível gravar o estado sincronizado.");
    const item = data[0] as Record<string, unknown>;
    return json(200, {
      $schema: SYNC_ACK_SCHEMA,
      objectId: mutation.objectId,
      dataClass: mutation.dataClass,
      serverRevision: item.server_revision,
      tombstone: item.tombstone,
      applied: item.applied,
      conflict: item.conflict,
      changeCursor: item.change_cursor === null ? null : Number(item.change_cursor),
    }, session.cookies);
  }

  if (
    (path.startsWith("/auth/") || path.startsWith("/sync/") || path.startsWith("/account/") || path.startsWith("/network/")) &&
    !["GET", "POST"].includes(req.method)
  ) {
    return error(405, "method-not-allowed", "Método não permitido.");
  }
  return error(404, "gateway-route-not-found", "Rota inexistente.");
});
