// Fail-closed snapshot read for Home cards. Subscription events are only
// signals; every repaint re-reads the OS owner and validates the snapshot
// before it paints. An invalid snapshot (host bug, schema drift, torn write)
// must read as the named unavailable/absent state of that card, never throw
// inside the publisher's subscribe call or freeze the last value as current.
export function readHomeSnapshot(port, validate) {
  if (port === null || port === undefined) return null;
  if (typeof port.getSnapshot !== "function" || typeof validate !== "function") {
    throw new TypeError("Home snapshot read requires a readable port and snapshot validator");
  }
  try {
    return validate(port.getSnapshot());
  } catch {
    return null;
  }
}
