// Touchpad/touch gestures for the Surface. Cage/libinput delivers pointer
// events; this recognizer turns multi-finger movement into owner actions:
// 3-finger swipe left/right = switch workspace, up = overview, down =
// close overview; pinch = zoom. Pure logic, injectable clock, no gate.
export const GESTURE_SWIPE_MIN_PX = 48;
export const GESTURE_PINCH_MIN_RATIO = 0.12;
export const GESTURE_COOLDOWN_MS = 350;

export function createGestureRecognizer({ onGesture, now = () => Date.now() } = {}) {
  if (typeof onGesture !== "function") throw new TypeError("Gesture recognizer requires onGesture");
  const pointers = new Map();
  let start = null;
  let lastFiredAt = -Infinity;

  const centroid = () => {
    let x = 0, y = 0;
    for (const p of pointers.values()) { x += p.x; y += p.y; }
    return { x: x / pointers.size, y: y / pointers.size };
  };
  const spread = () => {
    const pts = [...pointers.values()];
    if (pts.length < 2) return 0;
    return Math.hypot(pts[0].x - pts[1].x, pts[0].y - pts[1].y);
  };
  const fire = (gesture) => {
    const at = now();
    if (at - lastFiredAt < GESTURE_COOLDOWN_MS) return false;
    lastFiredAt = at;
    onGesture(Object.freeze(gesture));
    start = null;
    return true;
  };

  return Object.freeze({
    pointerDown(id, x, y) {
      pointers.set(id, { x, y });
      if (pointers.size >= 2) start = { ...centroid(), spread: spread(), fingers: pointers.size };
    },
    pointerMove(id, x, y) {
      if (!pointers.has(id)) return;
      pointers.set(id, { x, y });
      if (!start || pointers.size < 2) return;
      const fingers = Math.max(start.fingers, pointers.size);
      const currentSpread = spread();
      if (fingers < 3 && start.spread > 0 && currentSpread > 0) {
        const ratio = currentSpread / start.spread - 1;
        if (Math.abs(ratio) >= GESTURE_PINCH_MIN_RATIO) {
          fire({ type: "pinch", direction: ratio > 0 ? "out" : "in", fingers, ratio });
          return;
        }
      }
      if (fingers >= 3) {
        const c = centroid();
        const dx = c.x - start.x, dy = c.y - start.y;
        if (Math.max(Math.abs(dx), Math.abs(dy)) >= GESTURE_SWIPE_MIN_PX) {
          const direction = Math.abs(dx) >= Math.abs(dy) ? (dx > 0 ? "right" : "left") : (dy > 0 ? "down" : "up");
          fire({ type: "swipe", direction, fingers, dx, dy });
        }
      }
    },
    pointerUp(id) {
      pointers.delete(id);
      if (pointers.size < 2) start = null;
      else start = { ...centroid(), spread: spread(), fingers: pointers.size };
    },
    get activePointers() { return pointers.size; },
  });
}

export function attachTouchpadGestures(element, options) {
  const recognizer = createGestureRecognizer(options);
  const down = (e) => recognizer.pointerDown(e.pointerId, e.clientX, e.clientY);
  const move = (e) => recognizer.pointerMove(e.pointerId, e.clientX, e.clientY);
  const up = (e) => recognizer.pointerUp(e.pointerId);
  element.addEventListener("pointerdown", down);
  element.addEventListener("pointermove", move);
  element.addEventListener("pointerup", up);
  element.addEventListener("pointercancel", up);
  return Object.freeze({
    recognizer,
    destroy() {
      element.removeEventListener("pointerdown", down);
      element.removeEventListener("pointermove", move);
      element.removeEventListener("pointerup", up);
      element.removeEventListener("pointercancel", up);
    },
  });
}
