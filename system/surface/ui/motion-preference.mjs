/**
 * Single owner for reading the reduced-motion preference from JavaScript.
 *
 * Two sources can request reduced motion and either one wins:
 * - the saved Surface preference, projected as
 *   `data-ordax-motion="reduced"` on the document element by the
 *   preferences owner (the same attribute tokens.css keys its global
 *   animation/transition policy on), and
 * - the operating system / browser `prefers-reduced-motion` setting.
 *
 * CSS already honors both through tokens.css. JavaScript that stages
 * motion over time (timers, staged reveals) must read through here so a
 * saved "reduced" choice is not ignored just because the system setting
 * is off, and vice versa.
 */
export function prefersReducedMotion(windowRef = globalThis.window) {
  if (!windowRef) return false;
  const documentElement = windowRef.document?.documentElement;
  if (documentElement?.dataset?.ordaxMotion === "reduced") return true;
  return windowRef.matchMedia?.("(prefers-reduced-motion: reduce)").matches === true;
}
