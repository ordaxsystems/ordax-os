import assert from "node:assert/strict";
import test from "node:test";
import { LOOKS, lookPreference } from "../system/services/preferences/look.mjs";

test("the earlier look stays one choice away and nothing else is accepted", () => {
  assert.equal(lookPreference.defaultValue, "ring");
  assert.ok(LOOKS.some(({ value }) => value === "classic"));
  for (const { value } of LOOKS) assert.equal(lookPreference.validate(value), value);
  for (const value of ["", "RING", null, 3]) assert.throws(() => lookPreference.validate(value), TypeError);
});
