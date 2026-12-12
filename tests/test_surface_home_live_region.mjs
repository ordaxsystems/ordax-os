import assert from "node:assert/strict";
import test from "node:test";

import { homeConceptSections } from "../system/surface/ui/home-concept.mjs";

// One live region per Home widget. The status rows used to each carry
// aria-live="polite" inside their buttons, on top of the connection
// summary: every status refresh announced up to six overlapping changes,
// and each row value was also part of its button's accessible name.
// Row values stay readable on demand; the connection summary announces.
test("home status widget has exactly one live region, not one per row", () => {
  const icons = { networkWifi: "", account: "", clock: "", folder: "", system: "", home: "" };
  const { status, currentSpace } = homeConceptSections((id) => id, icons);

  const liveRegions = status.match(/aria-live=/g) ?? [];
  assert.equal(liveRegions.length, 1, "only the connection summary announces");
  assert.match(status, /data-home-status-connection[^>]*aria-live="polite"/);
  assert.doesNotMatch(status, /data-home-status-value="[^"]*"[^>]*aria-live/);
  // All five detail rows still render their values for on-demand reading.
  assert.equal((status.match(/data-home-status-value=/g) ?? []).length, 5);

  assert.equal((currentSpace.match(/aria-live=/g) ?? []).length, 1);
});
