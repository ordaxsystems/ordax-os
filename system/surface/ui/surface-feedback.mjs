// Shared, presentation-only accessibility for native Account/Settings/System.
// The source of truth for an operation remains its owning OS service.
export function markSurfaceFeedback(element, tone = "information") {
  if (tone !== "information" && tone !== "attention") {
    throw new TypeError("Surface feedback tone must be information or attention");
  }
  element.dataset.surfaceFeedbackTone = tone;
  // Attention is a failure the user must hear now, not a polite status:
  // callers build the node already filled, so only an assertive alert
  // inserted with its text is announced reliably.
  element.setAttribute("role", tone === "attention" ? "alert" : "status");
  element.setAttribute("aria-live", tone === "attention" ? "assertive" : "polite");
  element.setAttribute("aria-atomic", "true");
  return element;
}
