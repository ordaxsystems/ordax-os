import assert from "node:assert/strict";
import test from "node:test";
import { LOOKS, lookPreference } from "../system/services/preferences/look.mjs";

test("the Central has one look; only what lies behind the ring is a choice", () => {
  assert.equal(lookPreference.defaultValue, "ring");
  assert.deepEqual(LOOKS, ["ring", "ring-photo"]);
  for (const value of LOOKS) assert.equal(lookPreference.validate(value), value);
  assert.equal(lookPreference.validate("classic"), "ring");
  for (const value of ["", "RING", null, 3]) assert.throws(() => lookPreference.validate(value), TypeError);
});
