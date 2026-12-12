// UI-only React key for ephemeral Meridian Home drafts and example checklist.
// Authentication and Space access are decided upstream by the OS projection.
// Do not include connectivity: losing network is not a change of identity.
export function meridianHomeContextKey(identity, authorizedSpace) {
  if (identity?.state === "signed-in") {
    return JSON.stringify(["signed-in", identity.subjectId, authorizedSpace?.id ?? null]);
  }
  return JSON.stringify([identity?.state ?? "unavailable"]);
}

// Presentation state (open windows, view) is scoped per identity+Space so
// switching Space remounts content without discarding that Space's windows,
// and returning restores them. A different subject (or sign-out) owns
// nothing here: every cached context is dropped before it can be read.
export function createMeridianContextStateCache() {
  let entries = new Map();
  let owner = null;
  const scope = (identity) => {
    const nextOwner = identity?.state === "signed-in" ? identity.subjectId : null;
    if (nextOwner !== owner) {
      owner = nextOwner;
      entries = new Map();
    }
    return owner;
  };
  return Object.freeze({
    read(identity, authorizedSpace, initial) {
      if (scope(identity) === null) return initial;
      return entries.get(meridianHomeContextKey(identity, authorizedSpace)) ?? initial;
    },
    write(identity, authorizedSpace, state) {
      if (scope(identity) === null) return;
      entries.set(meridianHomeContextKey(identity, authorizedSpace), state);
    },
  });
}
