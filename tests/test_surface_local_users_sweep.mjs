import test from "node:test";
import assert from "node:assert/strict";
import { existsSync, readdirSync, readFileSync, statSync } from "node:fs";
import { join } from "node:path";
import { fileURLToPath } from "node:url";
import { validateIdentitySessionSnapshot } from "../system/contracts/identity-session.mjs";
import { validateLocalSessionSnapshot } from "../system/contracts/local-session.mjs";

// Local-users sweep guard: the Surface has one identity subject and one
// device-local session credential today. There is no local-users host
// port, no user switching/removal and no guest mode, so copy,
// preferences and sections must not promise them without that port.
// Fictional journey fixtures (a named local user, a Space member role
// "Guest") are presentation only and carry no authority.

const root = fileURLToPath(new URL("..", import.meta.url));

function walk(dir, out = []) {
  for (const entry of readdirSync(dir)) {
    const path = join(dir, entry);
    if (statSync(path).isDirectory()) walk(path, out);
    else out.push(path);
  }
  return out;
}

test("local user controls are not promised without a host port", () => {
  const portExists = [
    "system/contracts/local-users.mjs",
    "system/contracts/users.mjs",
    "system/contracts/user-accounts.mjs",
    "system/contracts/guest-session.mjs",
  ].some((path) => existsSync(join(root, path)));
  if (portExists) return; // a real port may back real controls
  const promise =
    /switchUser|addUser|removeUser|deleteUser|localUsers|guestMode|settings\.users\.|account\.users\.|switch user|add user|remove user|delete (the )?user account|guest mode|trocar de usu[aá]rio|novo usu[aá]rio|remover usu[aá]rio|modo convidado|Benutzer wechseln|neuer Benutzer|Gastmodus|changer d'utilisateur|nouvel utilisateur|mode invit|cambiar de usuario|nuevo usuario|modo invit/i;
  const offenders = [];
  const scanned = [
    ...walk(join(root, "system/surface/ui")),
    ...walk(join(root, "system/surface/workspace")),
    ...walk(join(root, "system/services/preferences")),
    ...walk(join(root, "system/services/i18n/catalog")),
  ].filter((path) => /\.(mjs|tsx|ts)$/.test(path));
  for (const path of scanned) {
    if (promise.test(readFileSync(path, "utf8"))) {
      offenders.push(path.slice(root.length));
    }
  }
  assert.deepEqual(offenders, []);
});

test("identity session holds a single subject and no guest state", () => {
  assert.deepEqual(
    validateIdentitySessionSnapshot({ state: "signed-out" }),
    { state: "signed-out", subjectId: null, displayName: null },
  );
  const signedIn = validateIdentitySessionSnapshot({
    state: "signed-in",
    subjectId: "subject-1",
    displayName: "Lia",
  });
  assert.equal(signedIn.subjectId, "subject-1");
  assert.throws(
    () => validateIdentitySessionSnapshot({ state: "guest" }),
    /Unsupported identity session state/,
  );
});

test("local session is one credential with no per-user identity", () => {
  const snapshot = validateLocalSessionSnapshot({
    state: "unlocked",
    credentialConfigured: true,
    protectionScope: "surface-session-not-storage-encryption",
  });
  assert.deepEqual(Object.keys(snapshot).sort(), [
    "canLock",
    "credentialConfigured",
    "protectionScope",
    "schema",
    "state",
  ]);
  assert.throws(
    () =>
      validateLocalSessionSnapshot({
        state: "locked",
        credentialConfigured: false,
        protectionScope: "surface-session-not-storage-encryption",
      }),
    /cannot be locked without a configured credential/,
  );
});

test("settings and account sections carry no users section", () => {
  const settings = readFileSync(
    join(root, "system/surface/ui/settings-overview-controls.mjs"),
    "utf8",
  );
  const account = readFileSync(
    join(root, "system/surface/ui/account-overview-controls.mjs"),
    "utf8",
  );
  assert.doesNotMatch(settings, /settings\.section\.users/);
  assert.doesNotMatch(account, /account\.section\.users/);
});
