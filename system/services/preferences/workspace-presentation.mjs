// Which presentation the Surface opens in. Central and Desktop stay one toggle
// apart during a session; this only decides the first view when the Surface
// starts (unlocking an existing session keeps whatever view was in use).
export const STARTUP_PRESENTATION_PREFERENCE_ID = "workspace.startup-presentation";
// Internal: the presentation in use when the user last switched, read only when
// the startup choice is "last". Never rendered in Settings.
export const LAST_PRESENTATION_PREFERENCE_ID = "workspace.last-presentation";

const PRESENTATIONS = Object.freeze(["central", "desktop"]);

const STARTUP_OPTIONS = Object.freeze([
  Object.freeze({ value: "central", label: "Central" }),
  Object.freeze({ value: "desktop", label: "Área de trabalho" }),
  Object.freeze({ value: "last", label: "Último modo usado" }),
]);
const STARTUP_VALUES = new Set(STARTUP_OPTIONS.map((option) => option.value));

export const startupPresentationPreference = Object.freeze({
  id: STARTUP_PRESENTATION_PREFERENCE_ID,
  sectionId: "appearance",
  label: "Ao iniciar",
  title: "Modo ao iniciar",
  description:
    "Escolha se o OrdaX abre na Central, na área de trabalho ou no último modo que você usou quando é ligado. Você continua podendo alternar entre os dois a qualquer momento.",
  defaultValue: "central",
  options: STARTUP_OPTIONS,
  validate(value) {
    if (!STARTUP_VALUES.has(value)) {
      throw new TypeError(`Unsupported startup presentation: ${String(value)}`);
    }
    return value;
  },
});

export const lastPresentationPreference = Object.freeze({
  id: LAST_PRESENTATION_PREFERENCE_ID,
  sectionId: "internal",
  label: "Último modo usado",
  title: "Último modo usado",
  description: "Registro interno do último modo usado, aplicado quando o modo ao iniciar é \"Último modo usado\".",
  defaultValue: "central",
  validate(value) {
    if (!PRESENTATIONS.includes(value)) {
      throw new TypeError(`Unsupported last presentation: ${String(value)}`);
    }
    return value;
  },
});

/** The presentation a freshly mounted Surface should show for these preferences. */
export function resolveStartupPresentation(snapshot) {
  if (!snapshot || typeof snapshot !== "object" || Array.isArray(snapshot)) {
    throw new TypeError("Startup presentation snapshot must be an object");
  }
  const choice = snapshot[STARTUP_PRESENTATION_PREFERENCE_ID];
  if (choice === "desktop") return "desktop";
  if (choice === "last") {
    return snapshot[LAST_PRESENTATION_PREFERENCE_ID] === "desktop" ? "desktop" : "central";
  }
  return "central";
}

/** Whether switching presentation should be remembered for the next start. */
export function remembersLastPresentation(snapshot) {
  return snapshot?.[STARTUP_PRESENTATION_PREFERENCE_ID] === "last";
}
