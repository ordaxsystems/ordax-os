// Single owner of the Store presentation route history.
//
// The browser history only carries the hash; the presentation state that
// belongs to each entry (search, filters, scroll, focus, return context)
// lives here, one snapshot per entry. In-app "back" moves within this
// stack instead of pushing a duplicate entry, so the browser back button
// never returns to a page the user already left. Entries carry an id that
// the standalone page stamps into history.state, which disambiguates
// back from forward when the same hash appears on both sides.
export function createRouteHistory() {
  let entries = [];
  let index = -1;
  let expecting = null;
  let nextId = 1;
  const entry = hash => ({ id: nextId++, hash, snapshot: null });
  return {
    current: () => entries[index] ?? null,
    get index() { return index; },
    get length() { return entries.length; },
    seed(hash) {
      entries = [entry(hash)];
      index = 0;
      expecting = null;
      return entries[0];
    },
    save(snapshot) {
      if (entries[index]) entries[index].snapshot = snapshot;
    },
    // A navigation the presentation itself starts: a new entry, forward
    // entries truncated exactly like the browser does.
    push(hash) {
      entries = entries.slice(0, index + 1);
      entries.push(entry(hash));
      index += 1;
      expecting = hash;
      return entries[index];
    },
    // The hashchange a push caused; not a back/forward move.
    consume(hash) {
      if (expecting !== hash) return null;
      expecting = null;
      return entries[index] ?? null;
    },
    // A hashchange the presentation did not start: browser back/forward,
    // a history jump, or a manual hash edit (a new entry).
    visit(hash, stateId = null) {
      if (stateId !== null) {
        const at = entries.findIndex(candidate => candidate.id === stateId);
        if (at !== -1) {
          const direction = at < index ? 'back' : at > index ? 'forward' : 'current';
          index = at;
          return { entry: entries[index], direction };
        }
      }
      for (let at = index - 1; at >= 0; at -= 1) {
        if (entries[at].hash === hash) {
          index = at;
          return { entry: entries[index], direction: 'back' };
        }
      }
      for (let at = index + 1; at < entries.length; at += 1) {
        if (entries[at].hash === hash) {
          index = at;
          return { entry: entries[index], direction: 'forward' };
        }
      }
      entries = entries.slice(0, index + 1);
      entries.push(entry(hash));
      index += 1;
      return { entry: entries[index], direction: 'new' };
    },
    // Distance back to the nearest earlier entry with this hash, or 0.
    backDistance(hash) {
      for (let at = index - 1; at >= 0; at -= 1) {
        if (entries[at].hash === hash) return index - at;
      }
      return 0;
    },
    back(distance = 1) {
      if (distance <= 0 || distance > index) return null;
      index -= distance;
      return entries[index];
    },
  };
}
