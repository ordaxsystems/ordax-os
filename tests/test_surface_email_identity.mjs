import test from "node:test";
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";

import {
  normalizeIdentityEmail,
  validateIdentityCredentialInput,
} from "../system/contracts/identity-credentials.mjs";
import { validateIdentitySessionSnapshot } from "../system/contracts/identity-session.mjs";
import {
  readRememberedLoginEmail,
  rememberVerifiedLoginEmail,
} from "../system/services/account/remembered-login-email.mjs";

const ACCEPTED = new Map([
  ["pessoa+tag@sub.example.com", "pessoa+tag@sub.example.com"],
  ["josé@exemplo.com.br", "josé@exemplo.com.br"],
  ["jose\u0301@exemplo.com.br", "josé@exemplo.com.br"],
  ["PESSOA@EXAMPLE.COM", "PESSOA@example.com"],
  [" pessoa@example.com ", "pessoa@example.com"],
  ["a@b", "a@b"],
]);
const REJECTED = [
  "", "invalid", "pessoa @example.com", "pessoa@ example.com",
  "a@@b.com", "@example.com", "pessoa@", "pessoa@.com",
  "pessoa@example.", "pessoa..x@example.com", ".pessoa@example.com",
  "pessoa.@example.com", "pessoa@example..com", "pessoa@-example.com",
  "pessoa@example-.com", "pessoa@exam ple.com", "pessoa@[127.0.0.1]",
  `${"a".repeat(65)}@example.com`, `a@${"b".repeat(64)}.com`,
  null, undefined, 42,
];

test("email identity shape has one owner and one boundary table", () => {
  for (const [input, expected] of ACCEPTED) {
    assert.equal(normalizeIdentityEmail(input), expected, input);
    assert.equal(
      validateIdentityCredentialInput({ email: input, password: "x" }).email,
      expected, input);
  }
  for (const input of REJECTED) {
    assert.equal(normalizeIdentityEmail(input), null, String(input));
    assert.throws(
      () => validateIdentityCredentialInput({ email: input, password: "x" }),
      TypeError, String(input));
  }
});

test("remembered email and session snapshot agree with the contract", () => {
  const store = new Map();
  const win = { localStorage: {
    getItem: (k) => store.get(k) ?? null,
    setItem: (k, v) => store.set(k, v),
  } };
  assert.equal(rememberVerifiedLoginEmail(win, " PESSOA@EXAMPLE.COM "), true);
  assert.equal(readRememberedLoginEmail(win), "PESSOA@example.com");
  assert.equal(rememberVerifiedLoginEmail(win, "a@@b.com"), false);
  assert.equal(readRememberedLoginEmail(win), "PESSOA@example.com");

  const base = { state: "signed-in", subjectId: "s1", displayName: "Pessoa" };
  assert.equal(
    validateIdentitySessionSnapshot({ ...base, email: "PESSOA@EXAMPLE.COM" }).email,
    "PESSOA@example.com");
  assert.equal("email" in validateIdentitySessionSnapshot(
    { ...base, email: "pessoa @example.com" }), false);
});

test("no second email-shape regex survives in the identity owners", () => {
  for (const file of [
    "system/contracts/identity-session.mjs",
    "system/services/account/remembered-login-email.mjs",
  ]) {
    const source = readFileSync(new URL(`../${file}`, import.meta.url), "utf8");
    assert.match(source, /normalizeIdentityEmail/, file);
    assert.doesNotMatch(source, /\[\^\\s@\]/, file);
  }
});
