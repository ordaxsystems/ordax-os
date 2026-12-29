import { formatByteSize } from "../../services/i18n/byte-format.mjs";
import { createPageKit } from "./page-kit.mjs";
import { BUNDLED_LOCAL_AI_MODEL_CANDIDATE } from "../../services/local-ai/model-candidate.generated.mjs";
import { assessBundledLocalAiModel } from "../../services/local-ai/model-compatibility.mjs";

function node(documentObject, tag, className, text) {
  const element = documentObject.createElement(tag);
  if (className) element.className = className;
  if (text !== undefined) element.textContent = text;
  return element;
}

const bytesText = (bytes, locale) => (bytes === null || !Number.isSafeInteger(bytes) ? "—" : formatByteSize(bytes, locale));

/**
 * Read-only visual projection. No app-store lifecycle, model downloads, or
 * "Install" buttons can be introduced through this component.
 */
export function appendStoreLocalAiModels(documentObject, target, {
  hardware = null,
  metrics = null,
  readState = "idle",
  systemUpdatesAvailable = false,
  t,
  locale = "pt-BR",
} = {}) {
  const candidate = BUNDLED_LOCAL_AI_MODEL_CANDIDATE;
  const result = assessBundledLocalAiModel({ candidate, hardware, metrics });

  const kit = createPageKit(documentObject);
  const note = (id) => node(documentObject, "p", "ordax-page-note", t(id));
  const actions = node(documentObject, "div", "ordax-page-actions");
  if (systemUpdatesAvailable) actions.append(kit.button(t("store.models.openSystemUpdates"), { data: { storeModelSystemUpdates: "true" } }));
  actions.append(kit.button(t(readState === "loading" ? "store.models.checking" : "store.models.check"), {
    data: { storeModelsRefresh: "true" }, disabled: readState === "loading",
  }));
  const blocked = result.status === "blocked-architecture";
  const notes = [];
  if (readState === "error") {
    const failed = note("store.models.readFailed");
    failed.setAttribute("role", "status");
    notes.push(failed);
  }
  const status = kit.status({
    state: readState === "loading" ? "working" : blocked || readState === "error" ? "attention" : "ok",
    title: candidate.title, detail: t("store.models.status." + result.status), notes, action: actions,
  });
  status.dataset.storeModelsView = "true";
  status.dataset.storeModelCompatibility = result.status;
  status.dataset.storeModelStatus = result.status;
  status.dataset.storeModelAuthority = "none";
  target.append(
    status,
    kit.group(t("store.models.needs"), [
      kit.row({ label: t("store.models.ramAvailable"), value: bytesText(result.memoryAvailableBytes, locale) }),
      kit.row({ label: t("store.models.storageFree"), detail: t("store.models.storageDisclaimer"), value: bytesText(result.userStorageFreeBytes, locale) }),
      kit.row({ label: t("store.models.binaryLowerBound"), value: bytesText(result.modelAndEngineBytesLowerBound, locale) }),
      kit.row({ label: t("store.models.gpu"), value: t("store.models.gpuOptional") }),
      kit.row({ label: t("store.models.performance"), detail: t(blocked ? "store.models.architectureBlocked" : "store.models.performanceDisclaimer"), value: t("store.models.unqualified") }),
    ]),
    note("store.models.noIndependentLifecycle"),
    kit.details(t("store.details.technical"), [kit.facts([
      [t("store.models.engine"), candidate.engine],
      [t("store.models.modelId"), candidate.id],
      [t("store.models.revision"), candidate.modelRevision],
      [t("store.models.format"), candidate.modelFormat + " · " + candidate.quantization],
      [t("store.models.license"), candidate.license + " / " + candidate.engineLicense],
      [t("store.models.architecture"), result.artifactArchitecture],
      [t("store.models.deviceArchitecture"), result.deviceArchitecture ?? t("store.models.unknown")],
      [t("store.models.ramTotal"), bytesText(result.memoryTotalBytes, locale)],
      [t("store.models.minimumRam"), t("store.models.unqualified")],
    ])]),
  );
}
