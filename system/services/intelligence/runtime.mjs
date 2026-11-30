import * as intelligence from "../../contracts/intelligence.mjs";
import * as localAi from "../../contracts/local-ai.mjs";
import * as modelRouter from "../../contracts/model-router.mjs";
import { regionalLocalePreference } from "../preferences/regional.mjs";
import { bindIntelligenceContracts } from "../../intelligence/src/index.mjs";
import { solveExactArithmetic } from "./exact-arithmetic.mjs";

const { createIntelligenceRuntime: createBoundIntelligenceRuntime } =
  bindIntelligenceContracts({ intelligence, localAi, modelRouter, regionalLocalePreference });

// Deterministic arithmetic is an OS-owned local fast path. It runs only for
// plain consultative asks without authorized context; contextual requests and
// unsupported expressions remain on the canonical model-backed runtime.
export function createIntelligenceRuntime(options = {}) {
  const runtime = createBoundIntelligenceRuntime(options);
  const getLocale = options.getLocale ?? null;
  let disposed = false;

  return Object.freeze({
    schema: runtime.schema,
    getSnapshot() {
      return runtime.getSnapshot();
    },
    subscribe(listener) {
      return runtime.subscribe(listener);
    },
    async respond(value, { signal = null, onDelta = null } = {}) {
      if (disposed) throw new Error("Ordax Intelligence runtime is disposed");
      const request = intelligence.validateIntelligenceRequest(value);
      if (signal !== null && !(signal instanceof AbortSignal)) {
        throw new TypeError("Intelligence inference signal must be an AbortSignal");
      }
      if (signal?.aborted) throw new Error("Intelligence request cancelled");
      if (onDelta !== null && typeof onDelta !== "function") {
        throw new TypeError("Intelligence onDelta must be a function");
      }

      if (request.intent === "ask" && request.context.length === 0) {
        if (runtime.getSnapshot().state !== "ready") {
          throw new Error("Ordax Intelligence local inference is not ready");
        }
        const locale = getLocale === null
          ? "pt-BR"
          : regionalLocalePreference.validate(getLocale());
        const exact = solveExactArithmetic(request.prompt, { locale });
        if (exact !== null) {
          if (disposed) throw new Error("Ordax Intelligence runtime is disposed");
          if (signal?.aborted) throw new Error("Intelligence request cancelled");
          const response = intelligence.validateIntelligenceResponse({
            schema: intelligence.INTELLIGENCE_RESPONSE_SCHEMA,
            text: exact.text,
            engineId: exact.engineId,
            modelId: exact.modelId,
            authority: "none",
          });
          if (onDelta !== null) {
            await onDelta(response.text);
            if (disposed) throw new Error("Ordax Intelligence runtime is disposed");
            if (signal?.aborted) throw new Error("Intelligence request cancelled");
          }
          return response;
        }
      }

      return runtime.respond(request, { signal, onDelta });
    },
    dispose() {
      if (disposed) return;
      disposed = true;
      runtime.dispose();
    },
  });
}
