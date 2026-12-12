import { defineComponentManifest } from "../../contracts/component-manifest.mjs";
import { validateComponentRuntimeMetadata } from "../../contracts/component-runtime-metadata.mjs";
import { assertVerifiedComponentPackageSource } from "../../contracts/verified-component-package-source.mjs";
import { validateFileAssociationManifest } from "../../contracts/file-association-manifest.mjs";
import { validateAppPresentationManifest } from "../../contracts/app-presentation-manifest.mjs";
import {
  EXTERNAL_FIRST_PARTY_OWNER,
  isExternalFirstPartyComponentId,
  hasNativeExternalFirstPartyModuleRead,
  isNativeExternalFirstPartyCurrentSlotBlockedByBundledOwner,
  listExternalFirstPartyComponentIds,
} from "./external-first-party-policy.mjs";

const REQUEST_OPTIONS = Object.freeze({
  method: "GET",
  cache: "no-store",
  credentials: "same-origin",
  redirect: "error",
});

async function readJson(response, label, optional = false) {
  if (!response || typeof response !== "object" || typeof response.status !== "number") {
    throw new TypeError(`${label} response is invalid`);
  }
  if (optional && response.status === 404) return null;
  if (response.ok !== true || typeof response.json !== "function") {
    throw new Error(`${label} unavailable: HTTP ${response.status}`);
  }
  const value = await response.json();
  if (!value || typeof value !== "object" || Array.isArray(value)) {
    throw new TypeError(`${label} must be a JSON object`);
  }
  return value;
}

async function readPackageFile({ source, fetchImpl, appId, metadata, file, optional = false }) {
  const url = source.fileUrl({
    componentId: appId,
    state: "current",
    resolution: metadata,
    path: `system/apps/${appId}/${file}`,
  });
  return readJson(await fetchImpl(url, REQUEST_OPTIONS), `Verified ${appId} ${file}`, optional);
}

// Discovery is descriptive. The native broker remains the only reader of
// signature-checked immutable component slots. No package code is evaluated.
export async function discoverVerifiedExternalApplications({
  source,
  fetchImpl,
  appIds = listExternalFirstPartyComponentIds(),
  onError = null,
  deadlineMs = 5_000,
} = {}) {
  const packageSource = assertVerifiedComponentPackageSource(source);
  if (typeof fetchImpl !== "function") {
    throw new TypeError("Verified external app discovery requires fetchImpl()");
  }
  if (!Array.isArray(appIds) || appIds.length > 32
      || new Set(appIds).size !== appIds.length
      || appIds.some((id) => !isExternalFirstPartyComponentId(id))) {
    throw new TypeError("Verified external app IDs must belong to the canonical package policy");
  }
  if (onError !== null && typeof onError !== "function") {
    throw new TypeError("Verified external app onError must be a function or null");
  }
  if (!Number.isSafeInteger(deadlineMs) || deadlineMs < 100 || deadlineMs > 30_000) {
    throw new TypeError("Verified external app discovery deadline must be 100..30000 ms");
  }
  const controller = new AbortController();
  const fetchWithAbort = (url, options) =>
    fetchImpl(url, { ...options, signal: controller.signal });
  // The deadline stops discovery; it must not discard the apps already
  // verified before it fired. Every other failure in this loop is isolated
  // per app, so a single hung slot emptying the whole catalog (and never
  // reaching onError, the caller's incomplete-set signal) was the odd one
  // out. On expiry the loop unwinds, the interrupted app is reported through
  // onError like any other per-app failure, and the verified prefix is
  // returned to the caller.
  const entries = [];
  let deadlineError = null;
  let deadlineNotified = false;
  let pendingAppId = null;
  const notifyDeadline = () => {
    if (deadlineError === null || deadlineNotified || pendingAppId === null) return;
    deadlineNotified = true;
    try {
      onError?.(deadlineError, pendingAppId);
    } catch {
      // The deadline report must not turn a partial result back into a
      // rejection; the caller still receives the verified prefix.
    }
  };
  let timer = null;
  const deadline = new Promise((resolve) => {
    timer = setTimeout(() => {
      deadlineError = new Error("Verified external app discovery deadline exceeded");
      controller.abort();
      resolve();
    }, deadlineMs);
  });
  const readAll = async () => {
  for (const appId of appIds) {
    pendingAppId = appId;
    if (controller.signal.aborted) {
      notifyDeadline();
      break;
    }
    // Owner eligibility does not hand off platform-owned source. In
    // particular, a Files slot must not shadow the bundled bootstrap copy;
    // Native exposes its ports only after Gate A removes that implementation.
    if (isNativeExternalFirstPartyCurrentSlotBlockedByBundledOwner(appId)) continue;
    // A store candidate is not yet a native module-read permission.
    if (!hasNativeExternalFirstPartyModuleRead(appId)) continue;
    try {
      const metadataPayload = await readJson(
        await fetchWithAbort(packageSource.metadataUrl(appId, "current"), REQUEST_OPTIONS),
        `Verified ${appId} slot metadata`,
        true,
      );
      if (metadataPayload === null) continue;
      const metadata = validateComponentRuntimeMetadata(metadataPayload, {
        componentId: appId, state: "current",
      });
      if (metadata.source !== "slot") continue;
      if (!metadata.entrypoint.startsWith(`system/apps/${appId}/`)) {
        throw new TypeError(`Verified ${appId} entrypoint escaped its package`);
      }
      const component = defineComponentManifest(await readPackageFile({
        source: packageSource, fetchImpl: fetchWithAbort, appId, metadata, file: "app.json",
      }));
      if (component.id !== appId || component.version !== metadata.version
          || component.kind !== "app" || component.releaseMode !== "component-slot"
          || component.owner !== EXTERNAL_FIRST_PARTY_OWNER) {
        throw new TypeError(`Verified external app identity drifted: ${appId}`);
      }
      const presentationPayload = await readPackageFile({
        source: packageSource, fetchImpl: fetchWithAbort, appId, metadata,
        file: "presentation/manifest.json", optional: true,
      });
      if (presentationPayload === null) continue;
      const presentation = validateAppPresentationManifest(presentationPayload, {
        appId, appVersion: component.version,
      });
      const associationPayload = await readPackageFile({
        source: packageSource, fetchImpl: fetchWithAbort, appId, metadata,
        file: "associations/manifest.json", optional: true,
      });
      const association = associationPayload === null ? null
        : validateFileAssociationManifest(associationPayload, {
          appId, appVersion: component.version,
        });
      // The Native channel can promote/remove a current slot between reads.
      // Do not publish a presentation built from a stale immutable identity.
      const currentAfterFiles = validateComponentRuntimeMetadata(
        await readJson(
          await fetchWithAbort(packageSource.metadataUrl(appId, "current"), REQUEST_OPTIONS),
          `Verified ${appId} current slot recheck`,
        ),
        { componentId: appId, state: "current" },
      );
      if (currentAfterFiles.source !== "slot"
        || ["revision", "version", "sourceCommit", "entrypoint"].some(
          (field) => currentAfterFiles[field] !== metadata[field]
        )) {
        throw new TypeError(`Verified external app activation changed during discovery: ${appId}`);
      }
      if (controller.signal.aborted) {
        notifyDeadline();
        break;
      }
      entries.push(Object.freeze({
        component, metadata, presentation, association,
      }));
    } catch (error) {
      if (controller.signal.aborted) {
        notifyDeadline();
        break;
      }
      onError?.(error, appId);
    }
  }
  pendingAppId = null;
  return Object.freeze(entries);
  };
  const readAllPromise = readAll();
  let graceTimer = null;
  try {
    const winner = await Promise.race([
      readAllPromise.then(() => "done"),
      deadline.then(() => "deadline"),
    ]);
    if (winner === "deadline") {
      // Aborted fetches reject asynchronously; give the loop a brief grace
      // to unwind and report the interrupted app. A fetch that ignores the
      // abort signal entirely still cannot hold discovery past the grace:
      // the verified prefix collected so far is the result either way.
      await Promise.race([
        readAllPromise.catch(() => {}),
        new Promise((resolve) => { graceTimer = setTimeout(resolve, 250); }),
      ]);
      notifyDeadline();
    }
    return Object.freeze([...entries]);
  } finally {
    if (timer !== null) clearTimeout(timer);
    if (graceTimer !== null) clearTimeout(graceTimer);
  }
}

// The verified catalog is a suggestion for the owner, not a gate: installing
// from a local path or URL is allowed with a visible warning. Signature
// verification remains the rule for public distribution.
export const OWNER_LOCAL_INSTALL_WARNING =
  "Instalação local sem verificação de assinatura do catálogo.";

export function classifyLocalInstallSource(source) {
  if (typeof source !== "string" || source.trim().length === 0 || source.length > 2048) {
    throw new TypeError("Local install source must be a non-empty path or URL");
  }
  const value = source.trim();
  const kind = /^https?:\/\//i.test(value) ? "local-url" : "local-path";
  return Object.freeze({
    kind,
    source: value,
    verified: false,
    warning: OWNER_LOCAL_INSTALL_WARNING,
  });
}
