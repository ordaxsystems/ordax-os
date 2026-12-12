// Presentation-only continuity for one First Run modal. Never retain
// credential values, OS grants, lifecycle results or secondary state stores.
const EXPANDABLE = Object.freeze([
  ".ordax-first-run-keyboard",
  ".ordax-first-run-account-documents",
  ".ordax-first-run-account-detail",
  ".ordax-first-run-terms-document",
  ".ordax-first-run-essentials",
]);

export function captureFirstRunFocus(overlay, focused) {
  if (!focused || !overlay?.contains?.(focused)) return null;
  const attrs = Array.from(focused.attributes ?? []);
  const marker = attrs.find(a => a.name === "data-first-run-action")
    ?? attrs.find(a => a.name.startsWith("data-first-run-"));
  const id = typeof focused.id === "string" && focused.id ? focused.id : null;
  if (!marker && !id) return null;
  const caret = Number.isInteger(focused.selectionStart) && Number.isInteger(focused.selectionEnd)
    ? Object.freeze({start:focused.selectionStart,end:focused.selectionEnd,
        direction:focused.selectionDirection ?? "none"}) : null;
  // PF2/PF3: shared actions (spaces/aura/security toggles) need the
  // discriminator, otherwise restore lands on the first matching control.
  const discriminator = ["spaceId","auraSetting","securityMethod"]
    .map(key => [key, focused.dataset?.[key] ?? null]).find(([,v]) => v !== null) ?? null;
  return Object.freeze({attribute:marker?.name ?? null,value:marker?.value ?? null,
    ssid:focused.dataset?.firstRunSsid ?? null,
    discriminator: discriminator ? Object.freeze({key:discriminator[0],value:discriminator[1]}) : null,
    id,caret});
}

export function restoreFirstRunFocus(overlay, intent) {
  if (!overlay || !intent) return false;
  const matches = intent.attribute
    ? overlay.querySelectorAll("[" + intent.attribute + "]") : overlay.querySelectorAll("[id]");
  let target = null;
  for (const candidate of matches) {
    if (intent.attribute
      ? candidate.getAttribute(intent.attribute) !== intent.value
          || (candidate.dataset?.firstRunSsid ?? null) !== intent.ssid
          || (intent.discriminator
            && (candidate.dataset?.[intent.discriminator.key] ?? null) !== intent.discriminator.value)
      : candidate.id !== intent.id) continue;
    if (candidate.disabled || candidate.hidden || candidate.closest?.("[hidden], [inert]")) continue;
    target = candidate;
    break;
  }
  if (!target) {
    // A revoked or removed operation must never get a synthetic focus target.
    (overlay.querySelector("#ordax-first-run-title") ?? overlay).focus?.({preventScroll:true});
    return false;
  }
  target.focus?.({preventScroll:true});
  if (intent.caret && typeof target.setSelectionRange === "function") {
    target.setSelectionRange(intent.caret.start,intent.caret.end,intent.caret.direction);
  }
  return true;
}

// A scan/status result is a sample of what the radio saw, not a registry
// of what exists: an access point can be missing from one scan (busy
// interface, beacon timing) and present in the next. Treating one absent
// sample as "the selected network is gone" destroyed the selection and
// the password the owner had just typed (on the on-screen keyboard, when
// the physical one is broken). The selection therefore survives any
// sample that omits it: the entry captured at selection time stays the
// connect target until the owner picks another network or a connect
// succeeds. A genuinely vanished network fails at connect with the
// host's named error, which is honest feedback instead of silent loss.
export function resolveFirstRunNetworkSelection(selectedSsid, retainedEntry, snapshot) {
  if (typeof selectedSsid !== "string" || selectedSsid === "") return null;
  const live = snapshot?.networks?.find((entry) => entry.ssid === selectedSsid) ?? null;
  if (live) return live;
  return retainedEntry && retainedEntry.ssid === selectedSsid ? retainedEntry : null;
}

export function captureFirstRunReadingState(body) {
  if (!body) return null;
  return Object.freeze({
    scrollTop:Number.isFinite(body.scrollTop) ? body.scrollTop : 0,
    expanded:Object.freeze(EXPANDABLE.filter(sel => body.querySelector(sel)?.open === true)),
  });
}

export function restoreFirstRunReadingState(body, snapshot) {
  if (!body || !snapshot) return;
  for (const selector of snapshot.expanded) {
    const disclosure = body.querySelector(selector);
    if (disclosure) disclosure.open = true;
  }
  body.scrollTop = snapshot.scrollTop;
}
