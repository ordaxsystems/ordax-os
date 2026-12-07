// Development host for Native contracts. Account authority stays in the HTTPS gateway.
import { mkdir, lstat, open, readFile, rename, unlink } from "node:fs/promises";
import { createRequire } from "node:module";
import { join } from "node:path";
import { randomUUID, timingSafeEqual, randomBytes } from "node:crypto";
import { readDesktopNetworkStatus } from "../../system/adapters/desktop/network-status.mjs";
import { readDesktopSystemMetrics } from "../../system/adapters/desktop/system-metrics.mjs";
import { createDesktopPowerStatusObservation } from "../../system/adapters/desktop/power-status.mjs";
import { readDesktopUpdateStatus, readDesktopUpdateHistory } from "../../system/adapters/desktop/update-observation.mjs";
import { readDesktopRecovery } from "../../system/adapters/desktop/recovery-observation.mjs";
import { createDesktopBuiltAssetsMiddleware } from "./desktop-built-assets.mjs";
import { createDesktopFileSpaceMiddleware } from "../../system/adapters/desktop/file-space-host.mjs";
import { createDesktopAccountCookieVault } from "../../system/adapters/desktop/account-cookie-vault.mjs";
import { createDesktopLocalSessionMiddleware } from "../../system/adapters/desktop/local-session-host.mjs";
import { createDesktopClientDiagnosticsMiddleware } from "../../system/adapters/desktop/client-diagnostics-host.mjs";
import { createDesktopDeviceProfileMiddleware } from "../../system/adapters/desktop/device-profile-host.mjs";
import { createDesktopAccountSyncStateMiddleware } from "../../system/adapters/desktop/account-sync-state-host.mjs";
import { createDesktopWlanMiddleware } from "../../system/adapters/desktop/wifi-radio-host.mjs";
import { createDesktopLocalAiMiddleware } from "../../system/adapters/desktop/local-ai-host.mjs";
import { createDesktopVerifiedComponentSlotMiddleware } from "../../system/adapters/desktop/verified-component-slot-host.mjs";
import { createDesktopVerifiedStoreCatalogMiddleware, resolveDesktopStoreHttpsOrigins } from "../../system/adapters/desktop/verified-store-catalog-host.mjs";
import { createDesktopStoreLifecycleMiddleware } from "../../system/adapters/desktop/store-lifecycle-host.mjs";
import { createDesktopProductRuntimeSupervisor, createDesktopSignedRuntimeHandoff } from "../../system/adapters/desktop/product-runtime-supervisor.mjs";
import { createDesktopSurfaceRuntimeBridge, DESKTOP_SURFACE_BRIDGE_PATH } from "../../system/adapters/desktop/surface-runtime-bridge.mjs";
import { createDesktopIntelligenceRuntimeBridge } from "../../system/adapters/desktop/intelligence-runtime-bridge.mjs";
import { createDesktopDisplayCurrentModeMiddleware } from "../../system/adapters/desktop/display-current-mode-host.mjs";
import observationPolicy from "../../system/adapters/desktop/observation-grant.cjs";
const { OBSERVATION_ROUTES, createDesktopObservationGrantMiddleware }=observationPolicy;
import { createInitialFirstRunState, validateFirstRunState } from "../../system/contracts/first-run-state-store.mjs";
import { validatePreferenceRecord } from "../../system/contracts/preference-store.mjs";
import { validateNativeSpaceSelectionEnvelope } from "../../system/contracts/space-selection.mjs";
import { FIRST_RUN_CURSOR_SCHEMA, validateFirstRunCursor } from "../../system/contracts/first-run-cursor.mjs";
import { createEmulatorAccountGateway } from "./account-gateway.mjs";

export function createEmulatorNativeHost({
  stateDirectory, accountGatewayOrigin = "", fetchImpl = globalThis.fetch,
  cookieVault = null, sessionLocked = null,
  stateToken = null, allowEmulatorReset = true,
}) {
  const authorizedStateToken = stateToken===null ? null :
    /^[0-9a-f]{64}$/.test(stateToken) ? Buffer.from(stateToken,"hex") :
    (()=>{throw new TypeError("Desktop state requires a verified per-launch grant");})();
  const accountMiddleware = createEmulatorAccountGateway({
    origin: accountGatewayOrigin, fetchImpl, cookieVault,
  });
  const file = join(stateDirectory, "native-state.json");
  // Three bounded Native state ports share this one record. Never follow a
  // linked or oversized receipt into another path owned by the Windows user.
  const MAX_STATE_FILE_BYTES = 256 * 1024;
  const regularOrMissing = async () => {
    try {
      const entry = await lstat(file);
      if (!entry.isFile() || entry.isSymbolicLink() ||
          entry.size < 1 || entry.size > MAX_STATE_FILE_BYTES)
        throw new Error("Untrusted Desktop Native state file");
      return true;
    } catch (error) {
      if (error?.code === "ENOENT") return false;
      throw error;
    }
  };
  const initialCursor = () => ({ schema: FIRST_RUN_CURSOR_SCHEMA, step: "welcome" });
  const emptySelection = () => validateNativeSpaceSelectionEnvelope({ record: null });
  const defaults = () => ({
    firstRun: createInitialFirstRunState(),
    preferences: validatePreferenceRecord({}),
    cursor: initialCursor(),
    spaceSelection: emptySelection(),
  });
  const load = async () => {
    try {
      if (!await regularOrMissing()) return defaults();
      const saved = JSON.parse(await readFile(file, "utf8"));
      return {
        firstRun: validateFirstRunState(saved.firstRun),
        preferences: validatePreferenceRecord(saved.preferences),
        cursor: validateFirstRunCursor(saved.cursor),
        // Existing Native records had no Space selection. Missing is
        // unselected, never permission to select the first catalog item.
        spaceSelection: saved.spaceSelection === undefined
          ? emptySelection() : validateNativeSpaceSelectionEnvelope(saved.spaceSelection),
      };
    } catch (error) {
      throw new Error("Saved development state is unreadable", { cause: error });
    }
  };
  const persist = async state => {
    await mkdir(stateDirectory, { recursive: true });
    await regularOrMissing();
    // A predictable ".tmp" name can be pre-created or linked by another
    // process. Exclusive creation, file sync and rename avoid acknowledging
    // incomplete First Run state and leave the prior receipt intact on error.
    const temporary = join(stateDirectory, ".native-state.json." + randomUUID());
    let handle = null;
    try {
      handle = await open(temporary, "wx", 0o600);
      await handle.writeFile(JSON.stringify(state), "utf8");
      await handle.sync();
      await handle.close();
      handle = null;
      await regularOrMissing();
      await rename(temporary, file);
    } finally {
      if (handle) await handle.close();
      await unlink(temporary).catch(error => {
        if (error?.code !== "ENOENT") throw error;
      });
    }
  };
  let queue = Promise.resolve();
  const change = operation => {
    const result = queue.then(async () => {
      const state = await load();
      // A POST can start unlocked, then finish receiving its body after PIN
      // lock. Authorization must be checked again at the mutation boundary.
      if (authorizedStateToken && sessionLocked && await sessionLocked()) {
        const denied = new Error("Desktop Native state write denied after session lock");
        denied.status = 423;
        throw denied;
      }
      operation(state);
      await persist(state);
      return state;
    });
    queue = result.catch(() => {});
    return result;
  };
  const routes = new Map([
    ["/__ordax/native/first-run", ["firstRun", validateFirstRunState]],
    ["/__ordax/native/preferences", ["preferences", validatePreferenceRecord]],
    ["/__ordax/native/space-selection", ["spaceSelection", validateNativeSpaceSelectionEnvelope]],
    ["/__ordax/native/first-run-cursor", ["cursor", validateFirstRunCursor]],
  ]);
  return async function middleware(request, response, next) {
    const path = request.url.split("?")[0];
    if (sessionLocked && /^(\/auth\/|\/account\/|\/sync\/|\/network\/)/.test(path)) {
      try {
        if (await sessionLocked()) {
          response.writeHead(423, { "Content-Type": "application/json", "Cache-Control": "no-store" });
          response.end(JSON.stringify({ error: "OrdaX Desktop session locked" }));
          return;
        }
      } catch {
        response.writeHead(503, { "Content-Type": "application/json", "Cache-Control": "no-store" });
        response.end(JSON.stringify({ error: "Desktop local session unavailable" }));
        return;
      }
    }
    if (await accountMiddleware(request, response)) return;
    if (!path.startsWith("/__ordax/")) return next();
    const reply = (status, body) => {
      response.writeHead(status, { "Content-Type": "application/json", "Cache-Control": "no-store" });
      response.end(JSON.stringify(body));
    };
    const route = routes.get(path);
    const reset = path === "/__ordax/emulator/reset-first-run";
    if (reset && !allowEmulatorReset) return reply(404, { error: "Emulator reset unavailable on installed Desktop" });
    if (!route && !reset) return reply(503, { error: "Capability unavailable in Windows development host" });
    if (authorizedStateToken) {
      const supplied=request.headers["x-ordax-desktop-state-token"];
      const token=typeof supplied==="string" && /^[0-9a-f]{64}$/.test(supplied)
        ? Buffer.from(supplied,"hex") : null;
      if (request.socket?.remoteAddress!=="127.0.0.1" &&
          request.socket?.remoteAddress!=="::1" &&
          request.socket?.remoteAddress!=="::ffff:127.0.0.1" ||
          !token || !timingSafeEqual(token,authorizedStateToken))
        return reply(401,{error:"Native Desktop state authorization required"});
      if (request.url!==path)return reply(400,{error:"Query not supported"});
    }
    try {
      // The trusted Surface needs read-only preferences/first-run state
      // BEFORE mounting the unlock screen. Lock mutations, not bootstrap.
      if (authorizedStateToken && sessionLocked && request.method==="POST" &&
          await sessionLocked())
        return reply(423,{error:"OrdaX Desktop session locked"});
      if (request.method === "GET" && route) {
        await queue;
        return reply(200, (await load())[route[0]]);
      }
      if (request.method !== "POST") return reply(405, { error: "Method unavailable" });
      if (request.headers.origin !== "http://" + request.headers.host) return reply(403, { error: "Same-origin writes required" });
      if (reset) {
        await change(state => { state.firstRun = createInitialFirstRunState(); state.cursor = initialCursor(); });
        return reply(200, { reset: true });
      }
      if (!request.headers["content-type"]?.startsWith("application/json")) return reply(415, { error: "JSON required" });
      let size = 0;
      const chunks = [];
      for await (const chunk of request) {
        size += chunk.length;
        if (size > 65536) return reply(413, { error: "State too large" });
        chunks.push(chunk);
      }
      const validated = route[1](JSON.parse(Buffer.concat(chunks).toString("utf8")));
      const state = await change(state => {
        // Previously completed development receipts without a Terms field
        // remain readable/idempotent. Every NEW completion must carry the
        // versioned OS acknowledgement already required by First Run UI.
        if (route[0] === "firstRun" && !state.firstRun.completed
            && validated.completed && validated.systemTerms === undefined) {
          throw new TypeError("New First Run completion requires OS terms acknowledgement");
        }
        if (route[0] === "firstRun" && state.firstRun.completed
            && JSON.stringify(state.firstRun) !== JSON.stringify(validated)) {
          const conflict = new Error("Completed development receipt cannot be replaced");
          conflict.status = 409;
          throw conflict;
        }
        state[route[0]] = validated;
      });
      return reply(200, state[route[0]]);
    } catch (error) {
      return reply(error.status === 423 ? 423 : error.status === 409 ? 409 :
        error instanceof TypeError || error instanceof SyntaxError ? 400 : 503,
        { error: "Development state could not be read or saved" });
    }
  };
}

// Local HMR and immutable installed bundles share the same Electron-granted
// session owner, but only an immutable source may write source-attributed
// diagnostics. A malformed SHA must never become an HMR exemption.
export function selectDesktopDiagnosticSessionMode({
  desktopHost=false, platform=process.platform, userData="",
  renderedSha="", unversionedSourceSession=false, assetsRoot="",
}={}) {
  if(!desktopHost || platform!=="win32" ||
     typeof userData!=="string" || !userData ||
     typeof renderedSha!=="string")return null;
  if(/^[0-9a-f]{40}$/.test(renderedSha))return Object.freeze({
    sourceSha:renderedSha,allowUnversionedDevelopmentSession:false,
  });
  if(renderedSha==="" && unversionedSourceSession===true && !assetsRoot)return Object.freeze({
    sourceSha:null,allowUnversionedDevelopmentSession:true,
  });
  return null;
}

export function nativeEmulatorPlugin(stateDirectory, { desktopHost = false, accountGatewayOrigin = "" } = {}) {
  return {
    name: "ordax-native-emulator-host",
    configureServer(server) {
      const userData=process.env.ORDAX_DESKTOP_UPDATE_USER_DATA;
      const powerObservation=process.platform==="win32"
        ? createDesktopPowerStatusObservation():null;
      // Start the exact Windows provider during Native bootstrap, before
      // Surface's first read. No persistent helper or duplicate authority.
      if(desktopHost)powerObservation?.warm();
      const localSession=desktopHost && process.platform==="win32" && userData
        ? createDesktopLocalSessionMiddleware(userData, {
            token:process.env.ORDAX_DESKTOP_LOCAL_SESSION_TOKEN,
          }) : null;
      // The same Electron-granted session works with an immutable release
      // or direct HMR. Only an immutable source may persist diagnostics.
      const diagnosticMode=selectDesktopDiagnosticSessionMode({
        desktopHost,platform:process.platform,userData,
        renderedSha:process.env.ORDAX_DESKTOP_RENDERED_SOURCE_SHA??"",
        unversionedSourceSession:
          process.env.ORDAX_DESKTOP_UNVERSIONED_SOURCE_SESSION==="1",
        assetsRoot:process.env.ORDAX_DESKTOP_ASSETS_ROOT??"",
      });
      const diagnostics=diagnosticMode
        ? createDesktopClientDiagnosticsMiddleware(userData,{
            sessionToken:process.env.ORDAX_DESKTOP_NATIVE_SESSION_TOKEN,
            diagnosticToken:process.env.ORDAX_DESKTOP_DIAGNOSTIC_TOKEN,
            networkToken:process.env.ORDAX_DESKTOP_NETWORK_TOKEN,
            displayToken:process.env.ORDAX_DESKTOP_DISPLAY_TOKEN,
            ...diagnosticMode,
          }):null;
      if (desktopHost && process.env.ORDAX_DESKTOP_ASSETS_ROOT) {
        // Same compiled Native composition, served before Vite source transforms.
        server.middlewares.use(createDesktopBuiltAssetsMiddleware(process.env.ORDAX_DESKTOP_ASSETS_ROOT));
      }
      if (localSession)server.middlewares.use(localSession.middleware);
      // The Intelligence bridge snapshot reads this same verified engine;
      // without a mounted Local AI host the snapshot stays unavailable
      // instead of inventing an engine identity.
      let localAiSnapshot = null;
      if (desktopHost && process.platform === "win32" && userData &&
          process.env.ORDAX_DESKTOP_LOCAL_AI_ROOT &&
          /^[0-9a-f]{64}$/.test(process.env.ORDAX_DESKTOP_LOCAL_AI_TOKEN ?? "")) {
        const localAi = createDesktopLocalAiMiddleware({
          packageRoot: process.env.ORDAX_DESKTOP_LOCAL_AI_ROOT,
          userData,
          token: process.env.ORDAX_DESKTOP_LOCAL_AI_TOKEN,
          sessionLocked: localSession?.readLocked ?? null,
        });
        localAiSnapshot = localAi.getSnapshot;
        server.middlewares.use(localAi.middleware);
        process.once("exit", () => { void localAi.dispose(); });
      }
      if(desktopHost && process.platform==="win32" && userData){
        server.middlewares.use(createDesktopDisplayCurrentModeMiddleware({
          token:process.env.ORDAX_DESKTOP_DISPLAY_TOKEN,
        }));
      }
      if (diagnostics)server.middlewares.use(diagnostics.middleware);
      if(desktopHost && process.platform==="win32" && userData && localSession){
        server.middlewares.use(createDesktopWlanMiddleware({
          token:process.env.ORDAX_DESKTOP_NETWORK_TOKEN,
          sessionLocked:localSession.readLocked,
        }));
      }
      if (desktopHost && process.platform==="win32" && userData) {
        server.middlewares.use(createDesktopDeviceProfileMiddleware(userData,{
          token:process.env.ORDAX_DESKTOP_DEVICE_PROFILE_TOKEN,
          sessionLocked:localSession?.readLocked??null,
        }).middleware);
      }
      // The installed Windows host is the Native owner for the SAME
      // checkpoint/sync-state ports as Linux. Reuse Electron's existing
      // state grant, never a renderer-supplied token or a second sync owner.
      if (desktopHost && process.platform === "win32" && userData) {
        server.middlewares.use(createDesktopAccountSyncStateMiddleware(userData,{
          token:process.env.ORDAX_DESKTOP_STATE_TOKEN,
          sessionLocked:localSession?.readLocked??null,
        }).middleware);
      }
      // Every Native development and installed host exposes the same read-only
      // Store contract. Without installed Electron trust or a signed publication
      // the canonical response is unavailable, never a 503 or fake catalog.
      // No preview can activate Windows signature verification by setting env.
      const installedStoreTrust = desktopHost && process.platform === "win32"
        && Boolean(userData) && Boolean(process.env.ORDAX_DESKTOP_COMPONENT_VERIFIER_ROOT);
      const storeHttpsOrigins = installedStoreTrust
        ? resolveDesktopStoreHttpsOrigins(
            process.env.ORDAX_DESKTOP_STORE_CATALOG_BASE_ORIGIN ?? "",
            process.env.ORDAX_DESKTOP_STORE_ARTIFACT_BASE_ORIGIN ?? "",
          )
        : resolveDesktopStoreHttpsOrigins();
      const signedStoreCatalog = createDesktopVerifiedStoreCatalogMiddleware({
        systemRoot: process.cwd(),
        verifierRoot: installedStoreTrust ? process.env.ORDAX_DESKTOP_COMPONENT_VERIFIER_ROOT : "",
        userData: installedStoreTrust ? userData : stateDirectory,
        platform: installedStoreTrust ? "win32" : "unavailable",
        // Operator-selected HTTPS byte origin only for the installed Native host.
        // Preview, renderer and HTTP requests never supply a catalog source.
        catalogBaseOrigin: storeHttpsOrigins.catalogBaseOrigin,
      });
      server.middlewares.use(signedStoreCatalog);
      if (installedStoreTrust) {
        // One signed catalog reader and the existing installed Go activation
        // writer. No second catalog, installer, signer or state authority.
        server.middlewares.use(createDesktopStoreLifecycleMiddleware({
          systemRoot: process.cwd(),
          verifierRoot: process.env.ORDAX_DESKTOP_COMPONENT_VERIFIER_ROOT,
          userData,
          catalogReader: signedStoreCatalog.readVerifiedLocalCatalog,
          // Only the installed Native process may select the signed
          // content-addressed artifact origin; no Store UI URLs are accepted.
          artifactBaseOrigin: storeHttpsOrigins.artifactBaseOrigin,
        }));
      }
      if (desktopHost && process.platform === "win32" && userData &&
          process.env.ORDAX_DESKTOP_COMPONENT_VERIFIER_ROOT) {
        // The current OS revision owns policies; the Electron installer owns
        // the Go component verifier executable, also for ordax-pull checkouts.
        // Signed-slot reads reuse the canonical Go verifier; no signing,
        // installation, health, grant or promotion authority lives here.
        server.middlewares.use(createDesktopVerifiedComponentSlotMiddleware({
          systemRoot: process.cwd(),
          verifierRoot: process.env.ORDAX_DESKTOP_COMPONENT_VERIFIER_ROOT,
          userData,
        }));
      }
      if (desktopHost && process.env.ORDAX_DESKTOP_UPDATE_USER_DATA) {
        // Logical "/" is a private, persistent Windows user-data file-space,
        // not the host drive root. This precedes the emulator 503 fallback.
        server.middlewares.use(createDesktopFileSpaceMiddleware(
          join(process.env.ORDAX_DESKTOP_UPDATE_USER_DATA,"Files"),
          {token:process.env.ORDAX_DESKTOP_FILE_TOKEN,
           sessionLocked:localSession?.readLocked??null}
        ));
      }
      if (desktopHost) {
        const bridgeRuntimeToken = randomBytes(32).toString("hex");
        const surfaceBridge = createDesktopSurfaceRuntimeBridge({
          reportToken: process.env.ORDAX_DESKTOP_SURFACE_REPORT_TOKEN,
          runtimeToken: bridgeRuntimeToken,
          onFirstReport: () => console.info("runtime: Native Surface state reporter authenticated"),
          onFirstCommandPoll: () => console.info("runtime: Native Surface command polling authenticated"),
        });
        server.middlewares.use(surfaceBridge.middleware);
        // This is only an authenticated peer transport into the SAME Aura
        // Intelligence port in the mounted Surface, not another inference
        // engine, Memory service, Model Router or executor. The snapshot
        // route serves the same verified engine state so the Runtime can
        // check Aura readiness before consulting.
        // Instance binding for the Intelligence ledger: the Electron main
        // process passes the per-boot binding through the environment.
        // Any failure degrades to "no ledger" instead of breaking the bridge.
        let recordLedgerEvent=null;
        try{
          const {openDesktopInstanceLedger,validateDesktopInstanceBinding}=
            createRequire(import.meta.url)("../../desktop/desktop-instance.cjs");
          const binding=validateDesktopInstanceBinding({
            instanceId:process.env.ORDAX_DESKTOP_INSTANCE_ID??"",
            catalogDigest:process.env.ORDAX_DESKTOP_CATALOG_DIGEST??"",
            createdAt:process.env.ORDAX_DESKTOP_INSTANCE_CREATED_AT??"",
          });
          if(binding && userData){
            const ledger=openDesktopInstanceLedger({userData,binding,log:()=>{}});
            recordLedgerEvent=(kind,detail)=>ledger.record(kind,detail);
          }
        }catch{}
        const intelligenceBridge=createDesktopIntelligenceRuntimeBridge({
          reportToken:process.env.ORDAX_DESKTOP_SURFACE_REPORT_TOKEN,
          runtimeToken:bridgeRuntimeToken,
          isSurfaceReady:surfaceBridge.isSurfaceReady,
          getIntelligenceSnapshot:localAiSnapshot,
          recordLedgerEvent,
        });
        server.middlewares.use(intelligenceBridge.middleware);
        server.httpServer?.once?.("close",()=>intelligenceBridge.dispose());
        // No localhost process may inspect network, power, recovery or
        // storage/update observations without the owning Electron grant.
        server.middlewares.use(createDesktopObservationGrantMiddleware({
          token:process.env.ORDAX_DESKTOP_OBSERVATION_TOKEN,
        }));
        if (process.platform === "win32" && userData) {
          // The installed Native Host is the OrdaX Supervisor owner. It may
          // supervise a verified Runtime, never the separate Windows agent.
          // Current unsigned component policy intentionally leaves it blocked.
          const productRuntime = createDesktopProductRuntimeSupervisor({
            systemRoot:process.cwd(),userData,
            nativeBridge:()=>{
              const port=Number(process.env.ORDAX_EMULATOR_PORT);
              if(!Number.isInteger(port)||port<1||port>65535)return null;
              return {url:"http://127.0.0.1:"+port+DESKTOP_SURFACE_BRIDGE_PATH,
                token:bridgeRuntimeToken};
            },
            verifiedHandoff:process.env.ORDAX_DESKTOP_COMPONENT_VERIFIER_ROOT
              ? createDesktopSignedRuntimeHandoff({
                  verifierRoot:process.env.ORDAX_DESKTOP_COMPONENT_VERIFIER_ROOT,
                }) : null,
            // Explicit Windows Desktop development opt-in only. This consumes
            // the OS-pinned CI binary hash; it never changes production trust,
            // signs a component, grants MCP access or enables Stable/MVP.
            developmentCandidate:process.env.ORDAX_DESKTOP_HOST==="1" &&
              process.env.ORDAX_DESKTOP_MCP_DEV==="1",
            log:message=>console.info("runtime: "+message),
          });
          void productRuntime.reconcile().catch(() => {});
          // Re-check post-boot enrollment and trust under one serialized
          // Supervisor: a revoked identity cannot keep a Runtime alive.
          const productRuntimeTimer=setInterval(() => {
            void productRuntime.reconcile().catch(() => {});
          },30000);
          productRuntimeTimer.unref?.();
          // Stop the owned child on the normal Native Host shutdown signals,
          // not only in the final process exit callback (too late to reap).
          let productRuntimeStopped=false;
          const stopProductRuntime=()=>{
            if(productRuntimeStopped)return;
            productRuntimeStopped=true;
            clearInterval(productRuntimeTimer);
            productRuntime.stop();
            process.off("SIGINT",stopProductRuntime);
            process.off("SIGTERM",stopProductRuntime);
            process.off("exit",stopProductRuntime);
          };
          process.once("SIGINT",stopProductRuntime);
          process.once("SIGTERM",stopProductRuntime);
          process.once("exit",stopProductRuntime);
          // A Vite config reload closes this HTTP server without exiting
          // the Node host. Its old Runtime must end before a new owner starts.
          server.httpServer?.once?.("close",stopProductRuntime);
          server.middlewares.use(async (request,response,next) => {
            if (request.url?.split("?")[0]!=="/__ordax/native/product-runtime-status")
              return next();
            // The preceding shared observation middleware already verified
            // loopback, the per-launch Electron grant, GET and exact URL.
            // Observe the SAME supervised Runtime's launch-bound loopback
            // readiness; never infer a Platform binding from process presence.
            const observation=await productRuntime.observe().catch(()=>productRuntime.status());
            response.writeHead(200,{"Content-Type":"application/json",
              "Cache-Control":"no-store","X-Content-Type-Options":"nosniff"});
            response.end(JSON.stringify(observation));
          });
        }
        // Genuine Windows host observation under the canonical Native port.
        server.middlewares.use((request, response, next) => {
          const path = request.url.split("?")[0];
          if (!OBSERVATION_ROUTES.includes(path)) return next();
          response.setHeader("Content-Type", "application/json");
          response.setHeader("Cache-Control", "no-store");
          if (request.method !== "GET") {
            response.statusCode = 405;
            return response.end(JSON.stringify({ error: "Read-only Desktop capability" }));
          }
          const respond = (payload) => {
            response.statusCode = 200;
            response.end(JSON.stringify(payload));
          };
          try {
            if (path === "/__ordax/native/network-status") {
              void readDesktopNetworkStatus().then(respond).catch(() => {
                response.statusCode = 503;
                response.end(JSON.stringify({error:"Windows network link telemetry unavailable"}));
              });
              return;
            }
            if (path === "/__ordax/native/power-status") {
              void (powerObservation?.read() ?? Promise.reject(
                new Error("Windows power provider requires Windows")))
                .then(respond).catch(error => {
                  console.warn("runtime: Windows power status unavailable: "+
                    String(error?.message??"unknown"));
                  response.statusCode = 503;
                  response.end(JSON.stringify({error:"Windows power status unavailable"}));
                });
              return;
            }
            if (path === "/__ordax/native/metrics") {
              const root = process.env.ORDAX_DESKTOP_UPDATE_USER_DATA;
              if (!root) { response.statusCode=503; return response.end(JSON.stringify({error:"User profile path unavailable"})); }
              void readDesktopSystemMetrics(root).then(respond).catch(() => {
                response.statusCode=503;
                response.end(JSON.stringify({error:"Windows host metrics unavailable"}));
              });
              return;
            }
            if (path === "/__ordax/native/update-history") return respond(readDesktopUpdateHistory());
            if (path === "/__ordax/desktop/recovery") {
              const directory = process.env.ORDAX_DESKTOP_UPDATE_USER_DATA;
              if (!directory) {
                response.statusCode = 503;
                return response.end(JSON.stringify({ error: "Desktop recovery profile unavailable" }));
              }
              void readDesktopRecovery(directory).then(respond).catch(() => {
                response.statusCode = 503;
                response.end(JSON.stringify({ error: "Desktop recovery observation unavailable" }));
              });
              return;
            }
            const directory = process.env.ORDAX_DESKTOP_UPDATE_USER_DATA;
            if (!directory) {
              response.statusCode = 503;
              return response.end(JSON.stringify({ error: "Desktop update journal path was not configured" }));
            }
            // The Electron host supplies this SHA only after Native bundle
            // provenance/bytes (or immutable Git candidate) are verified.
            // The HTTP caller cannot override the selected running revision.
            const renderedSourceSha = desktopHost
              ? process.env.ORDAX_DESKTOP_RENDERED_SOURCE_SHA || "" : "";
            void readDesktopUpdateStatus(directory,{renderedSourceSha}).then(respond).catch(() => {
              response.statusCode = 503;
              response.end(JSON.stringify({ error: "Desktop update observation failed" }));
            });
          } catch {
            response.statusCode = 503;
            return response.end(JSON.stringify({ error: "Desktop capability unavailable" }));
          }
        });
      }
      const cookieVault = desktopHost && process.platform === "win32" && userData
        ? createDesktopAccountCookieVault(userData, accountGatewayOrigin) : null;
      server.middlewares.use(createEmulatorNativeHost({
        stateDirectory, accountGatewayOrigin, cookieVault,
        sessionLocked:localSession?.readLocked??null,
        stateToken:desktopHost ? process.env.ORDAX_DESKTOP_STATE_TOKEN : null,
        allowEmulatorReset:!desktopHost,
      }));
      // Native's real host serves system/ as its static root.
      server.middlewares.use((request, _response, next) => {
        if (/^\/(?:surface|apps|contracts|services|profile-packs|adapters|composition)\//.test(request.url)) request.url = "/system" + request.url;
        next();
      });
    },
  };
}
