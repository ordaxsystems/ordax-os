import test from "node:test";
import assert from "node:assert/strict";
import { createSystemTermsAcceptance } from "../system/contracts/system-terms.mjs";

import {
  FIRST_RUN_STATE_SCHEMA,
  completeFirstRunState,
  createInitialFirstRunState,
  matchesFirstRunIdentitySelection,
  verifyFirstRunIdentitySession,
  seedMissingRegionalPreferencesFromFirstRun,
  validateFirstRunState,
} from "../system/services/state/first-run.mjs";
import {
  REGIONAL_LOCALE_OPTIONS,
  REGIONAL_LOCALE_PREFERENCE_ID,
  REGIONAL_TIME_ZONE_PREFERENCE_ID,
  regionalLocalePreference,
  regionalTimeZonePreference,
} from "../system/services/preferences/regional.mjs";
import {
  FIRST_RUN_PUBLIC_MVP_LOCALES,
  FIRST_RUN_SUPPORTED_LOCALES,
} from "../system/contracts/first-run-state-store.mjs";

test("first-run begins incomplete and local/account choice is not preselected", () => {
  assert.deepEqual(createInitialFirstRunState(), {
    schema: FIRST_RUN_STATE_SCHEMA,
    completed: false,
    locale: "pt-BR",
    timeZone: "America/Bahia",
    accountMode: null,
  });
});

test("first-run completion supports local-only and identity modes", () => {
  for (const accountMode of ["local-only", "identity"]) {
    const state = completeFirstRunState({
      locale: "pt-BR",
      timeZone: "America/Bahia",
      accountMode,
    });
    assert.equal(state.completed, true);
    assert.equal(state.accountMode, accountMode);
  }
});

test("first-run accepts launch locales and rejects unsupported locale, timezone and incomplete account persistence", () => {
  for (const locale of ["pt-BR", "en-US", "es-ES", "de-DE", "fr-FR"]) {
    assert.equal(
      completeFirstRunState({ locale, timeZone: "America/Bahia", accountMode: "local-only" }).locale,
      locale,
    );
  }
  assert.throws(
    () => completeFirstRunState({ locale: "it-IT", timeZone: "America/Bahia", accountMode: "local-only" }),
    TypeError,
  );
  for (const timeZone of ["UTC", "Europe/London", "America/Bahia"]) {
    assert.equal(
      completeFirstRunState({ locale: "pt-BR", timeZone, accountMode: "local-only" }).timeZone,
      timeZone,
    );
  }
  assert.throws(
    () => completeFirstRunState({ locale: "pt-BR", timeZone: "Mars/Olympus_Mons", accountMode: "local-only" }),
    TypeError,
  );
  assert.throws(
    () => validateFirstRunState({
      schema: FIRST_RUN_STATE_SCHEMA,
      completed: false,
      locale: "pt-BR",
      timeZone: "America/Bahia",
      accountMode: "local-only",
    }),
    TypeError,
  );
});

test("public MVP locale selector offers every complete locale", () => {
  assert.deepEqual(
    [...FIRST_RUN_PUBLIC_MVP_LOCALES],
    ["pt-BR", "en-US", "es-ES", "de-DE", "fr-FR"],
  );
  assert.deepEqual(
    REGIONAL_LOCALE_OPTIONS.map((entry) => entry.value),
    ["pt-BR", "en-US", "es-ES", "de-DE", "fr-FR"],
  );
  assert.deepEqual(
    [...FIRST_RUN_SUPPORTED_LOCALES],
    ["pt-BR", "en-US", "es-ES", "de-DE", "fr-FR"],
  );
});

test("regional preferences are canonical preference definitions", () => {
  assert.equal(regionalLocalePreference.id, REGIONAL_LOCALE_PREFERENCE_ID);
  assert.equal(regionalLocalePreference.validate("pt-BR"), "pt-BR");
  assert.equal(regionalTimeZonePreference.id, REGIONAL_TIME_ZONE_PREFERENCE_ID);
  assert.equal(regionalTimeZonePreference.validate("America/Bahia"), "America/Bahia");
  for (const locale of ["pt-BR", "en-US", "es-ES", "de-DE", "fr-FR"]) {
    assert.equal(regionalLocalePreference.validate(locale), locale);
  }
  assert.throws(() => regionalLocalePreference.validate("it-IT"), TypeError);
});

test("completed first-run repairs only missing regional preference keys", () => {
  const completed = completeFirstRunState({
    locale: "pt-BR",
    timeZone: "America/Manaus",
    accountMode: "local-only",
  });

  const seeded = seedMissingRegionalPreferencesFromFirstRun(
    { "appearance.theme": "dark" },
    completed,
  );
  assert.equal(seeded.changed, true);
  assert.deepEqual(seeded.snapshot, {
    "appearance.theme": "dark",
    "regional.locale": "pt-BR",
    "regional.time-zone": "America/Manaus",
  });

  const preserved = seedMissingRegionalPreferencesFromFirstRun(
    {
      "regional.locale": "pt-BR",
      "regional.time-zone": "America/Sao_Paulo",
    },
    completed,
  );
  assert.equal(preserved.changed, false);
  assert.equal(preserved.snapshot["regional.time-zone"], "America/Sao_Paulo");

  const incomplete = seedMissingRegionalPreferencesFromFirstRun(
    {},
    createInitialFirstRunState(),
  );
  assert.equal(incomplete.changed, false);
  assert.deepEqual(incomplete.snapshot, {});
});

test("first-run identity choice is bound to the current exact authenticated subject", () => {
  const accountA = { state: "signed-in", subjectId: "account-A", displayName: "Pessoa" };
  const accountB = { state: "signed-in", subjectId: "account-B", displayName: "Pessoa" };
  assert.equal(matchesFirstRunIdentitySelection("account-A", accountA), true);
  assert.equal(matchesFirstRunIdentitySelection("account-A", accountB), false);
  assert.equal(matchesFirstRunIdentitySelection("account-A", { state: "signed-out" }), false);
  assert.equal(matchesFirstRunIdentitySelection("account-A", { state: "unavailable" }), false);
  assert.equal(matchesFirstRunIdentitySelection(null, accountA), false);
  assert.equal(matchesFirstRunIdentitySelection("", accountA), false);
  assert.equal(matchesFirstRunIdentitySelection("account-A", { state: "signed-in", subjectId: "account-A" }), false);
  assert.equal(matchesFirstRunIdentitySelection("account-A", null), false);
});

test("first-run identity completion refreshes the real session before saving a receipt", async () => {
  const accountA = { state: "signed-in", subjectId: "account-A", displayName: "Pessoa" };
  const accountB = { state: "signed-in", subjectId: "account-B", displayName: "Pessoa" };
  let current = accountA;
  let calls = 0;
  const session = {
    getSnapshot: () => current,
    refresh: async () => { calls += 1; },
  };
  assert.equal(await verifyFirstRunIdentitySession(session, "account-A"), true);
  assert.equal(calls, 1);
  current = accountB;
  assert.equal(await verifyFirstRunIdentitySession(session, "account-A"), false);
  current = { state: "signed-out" };
  assert.equal(await verifyFirstRunIdentitySession(session, "account-A"), false);
  assert.equal(calls, 3);
  assert.equal(await verifyFirstRunIdentitySession({ getSnapshot: () => accountA }, "account-A"), false);
  assert.equal(await verifyFirstRunIdentitySession({
    getSnapshot: () => accountA, refresh: async () => { throw new Error("offline"); },
  }, "account-A"), false);
  current = accountA;
  assert.equal(await verifyFirstRunIdentitySession({
    getSnapshot: () => current, refresh: async () => { current = accountB; },
  }, "account-A"), false);
  assert.equal(await verifyFirstRunIdentitySession(null, "account-A"), false);
});

test("OS draft terms acknowledgement is separate, versioned and only saved on completion", () => {
  const systemTerms = createSystemTermsAcceptance(true);
  const receipt = completeFirstRunState({ locale: "pt-BR", timeZone: "America/Bahia", accountMode: "local-only", systemTerms });
  assert.deepEqual(receipt.systemTerms, systemTerms);
  assert.equal(receipt.systemTerms.status, "draft");
  assert.throws(() => createSystemTermsAcceptance(false), TypeError);
  assert.throws(() => validateFirstRunState({ ...createInitialFirstRunState(), systemTerms }), TypeError);
  assert.throws(() => validateFirstRunState({ ...receipt, systemTerms: { ...systemTerms, accepted: false } }), TypeError);
});