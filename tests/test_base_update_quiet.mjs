import assert from "node:assert/strict";
import test from "node:test";
import { baseUpdateNeedsAttention, updateIsAlerting } from "../system/services/update/presentation.mjs";

test("a Base only being stored is not an alert; anything further along still is", () => {
  const at = (baseUpdatePhase, status = "running") => ({ status, bootRefreshRequired: true, baseUpdatePhase });
  for (const phase of ["candidate-requested", "candidate-fetching", "candidate-ready"]) {
    assert.equal(updateIsAlerting(at(phase)), false, phase);
    assert.equal(updateIsAlerting(at(phase, "pull-error")), true, phase);
  }
  for (const phase of ["waiting-candidate", "staged", "activation-ready", undefined]) {
    assert.equal(baseUpdateNeedsAttention(at(phase)), true, String(phase));
  }
});
