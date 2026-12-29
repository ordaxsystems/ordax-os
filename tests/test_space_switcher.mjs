import assert from "node:assert/strict";
import test from "node:test";
import { readFileSync } from "node:fs";
import { fileURLToPath } from "node:url";
import { resolve, dirname } from "node:path";

import { deriveSpaceSwitcherView } from "../system/surface/ui/space-switcher-controls.mjs";
import { deriveAuthorizedSpaces } from "../system/services/spaces/authorized-view.mjs";

const root = resolve(dirname(fileURLToPath(import.meta.url)), "..");
const read = (path) => readFileSync(resolve(root, path), "utf8");
const subjectId = "subject-owner";
const spaces = [
  { id: "pizza", name: "Minha Pizzaria", kind: "professional", state: "active" },
  { id: "legal", name: "Advocacia", kind: "professional", state: "archived" },
];
const signedIn = { state: "signed-in", subjectId };
const ready = { state: "ready", spaces };
const selected = {
  state: "selected",
  subjectId,
  selectedSpace: { id: "pizza", name: "Minha Pizzaria", kind: "professional", state: "active" },
};

test("Space switcher derives active identity exclusively from authenticated catalog and selection", () => {
  const view = deriveSpaceSwitcherView(signedIn, ready, selected);
  assert.equal(view.active?.name, "Minha Pizzaria");
  assert.deepEqual(view.visibleSpaces, spaces);
  assert.ok(Object.isFrozen(view));
  const foreignSubject = deriveSpaceSwitcherView(signedIn, ready, {
    ...selected, subjectId: "other-user",
  });
  assert.equal(foreignSubject.active, null);
  assert.deepEqual(foreignSubject.visibleSpaces, []);
  assert.deepEqual(foreignSubject.profilesBySpace, []);
  const unavailableSelection = deriveSpaceSwitcherView(signedIn, ready, {
    schema: "ordax.space-selection/1",
    state: "unavailable",
    subjectId: null,
    selectedSpace: null,
  });
  assert.deepEqual(unavailableSelection.visibleSpaces, []);
  assert.equal(unavailableSelection.active, null);
  const currentUnselected = deriveSpaceSwitcherView(signedIn, ready, {
    schema: "ordax.space-selection/1",
    state: "unselected",
    subjectId,
    selectedSpace: null,
  });
  assert.deepEqual(currentUnselected.visibleSpaces, spaces);
  assert.equal(
    deriveSpaceSwitcherView(signedIn, ready, {
      ...selected, selectedSpace: { id: "not-in-catalog" },
    }).active,
    null,
  );
  assert.equal(
    deriveSpaceSwitcherView(signedIn, ready, {
      ...selected, selectedSpace: { id: "legal" },
    }).active,
    null,
  );
});

test("Space switcher clears identities and catalog items on logout or stale catalog", () => {
  for (const identity of [{ state: "signed-out" }, { state: "unavailable" }]) {
    const view = deriveSpaceSwitcherView(identity, ready, selected);
    assert.deepEqual(view.visibleSpaces, []);
    assert.equal(view.active, null);
  }
  for (const state of ["loading", "unavailable", "error", "idle"]) {
    const view = deriveSpaceSwitcherView(signedIn, { state, spaces: [] }, selected);
    assert.deepEqual(view.visibleSpaces, []);
    assert.equal(view.active, null);
  }
});

test("Native shell uses real ports; canonical Web preserves the Spaces interface", () => {
  const shell = read("system/surface/ui/desktop-shell.mjs");
  const native = read("system/composition/native/main.mjs");
  const web = read("system/composition/web/main.tsx");
  const account = read("system/services/i18n/catalog/account.mjs");
  const component = read("system/surface/ui/space-switcher-controls.mjs");
  assert.match(shell, /data-space-switcher-slot/);
  for (const composition of [native]) {
    assert.match(composition, /mountSpaceSwitcherControls\(/);
    assert.match(composition, /spaceSwitcherControls\?\.destroy\(\)/);
    // The same view the selection runs on: without an account the computer's own Spaces are usable.
    assert.match(composition, /root, ownerIdentitySession, spaces, spaceSelection,/);
    assert.match(composition, /appActivation,\s*surface,/);
  }
  assert.match(native, /spaces,\s*spaceSelection,\s*appActivation/);
  assert.match(component, /assertSpaceSelectionPort/);
  assert.match(web, /<Central key=/);
  assert.doesNotMatch(web, /WebShell/);
  assert.doesNotMatch(web, /adapters\/native/);
  assert.match(component, /selectionPort\.select\(match\.id\)/);
  assert.match(component, /describeSpacePresentation/);
  assert.match(component, /semanticTypeLabel/);
  assert.doesNotMatch(component, /activeProfile \? profileLabel\(activeProfile\)/);
  assert.match(component, /activationPort\.publish\(\{ appId: "account", target: "spaces" \}\)/);
  // Account Spaces are never made here; the computer's own go through their one owner.
  assert.doesNotMatch(component.replaceAll("localSpaces.create(", ""), /\.createSpace\(|\.create\(|localStorage|sessionStorage/);
  assert.equal(account.split('"account.spaces.switcher.manage"').length - 1, 2);
  for (const composition of ["native"]) {
    assert.match(read(`system/composition/${composition}/index.html`), /space-switcher\.css/);
  }
});

test("Professional Profile derives only from current activation on authorized Spaces", () => {
  const activation = {
    schema: "ordax.profile-activation-state/1",
    spaces: [
      {
        spaceId: "pizza", spaceKind: "professional",
        current: { profile: { slug: "pizzaria-br", version: 1 } },
        previous: { profile: { slug: "developer", version: 1 } },
      },
      {
        spaceId: "legal", spaceKind: "professional",
        current: { profile: { slug: "legal-br", version: 1 } }, previous: null,
      },
      {
        spaceId: "hidden", spaceKind: "professional",
        current: { profile: { slug: "developer", version: 1 } }, previous: null,
      },
    ],
  };
  const view = deriveSpaceSwitcherView(signedIn, ready, selected, activation);
  assert.deepEqual(view.activeProfile, { slug: "pizzaria-br", version: 1 });
  assert.deepEqual(view.profilesBySpace, [
    { spaceId: "pizza", profile: { slug: "pizzaria-br", version: 1 } },
    { spaceId: "legal", profile: null },
  ]);
  assert.equal(deriveSpaceSwitcherView(signedIn, ready,
    { ...selected, subjectId: "other-user" }, activation).activeProfile, null);
  assert.deepEqual(deriveSpaceSwitcherView(
    { state: "signed-out" }, ready, selected, activation).profilesBySpace, []);
  assert.equal(deriveSpaceSwitcherView(signedIn, ready, selected, {
    schema: "ordax.profile-activation-state/1",
    spaces: [{ spaceId: "pizza", spaceKind: "personal",
      current: { profile: { slug: "pizzaria-br", version: 1 } } }],
  }).activeProfile, null);
  assert.equal(deriveSpaceSwitcherView(signedIn, ready, selected, {
    schema: "ordax.profile-activation-state/1",
    spaces: [{ spaceId: "pizza", spaceKind: "professional",
      current: null, previous: { profile: { slug: "pizzaria-br", version: 1 } } }],
  }).activeProfile, null);
});

test("Native wires canonical Profile state to shell while Web remains without it", () => {
  const native = read("system/composition/native/main.mjs");
  const web = read("system/composition/web/main.tsx");
  const selector = read("system/surface/ui/space-switcher-controls.mjs");
  assert.match(native, /spaceSelection,\s*appActivation,\s*surface,\s*profileActivationState/);
  assert.match(selector, /assertProfileActivationStatePort/);
  assert.match(selector, /lifecycle\.subscribeRender\(render\)/);
  assert.match(selector, /profilePort\?\.subscribe\?\.\(render\)/);
  assert.match(read("system/surface/ui/account-overview-controls.mjs"),
    /profileActivationPort\?\.subscribe\?\.\(/);
});

test("Space selector retains catalog choices after transient selection failure", () => {
  const component = read("system/surface/ui/space-switcher-controls.mjs");
  assert.match(component, /selectionFailed = true;\s*render\(\);/);
  assert.match(component, /if \(selectionFailed\) \{[\s\S]*?role", "alert"/);
  assert.match(component, /menu\.append\(list\);\s*if \(selectionFailed\)/);
  assert.doesNotMatch(component, /catch \{\s*error = true;\s*render\(\);/);
  assert.match(component, /if \(open\) \{ error = false; selectionFailed = false; \}/);
});

test("Space selector keeps navigable, dismissible, focus-safe popup on updates", () => {
  const component = read("system/surface/ui/space-switcher-controls.mjs");
  const smoke = read("tools/surface-native/browser-smoke.mjs");
  assert.match(component, /aria-haspopup", "dialog"/);
  assert.match(component, /menu\.setAttribute\("role", "dialog"\)/);
  assert.match(component, /const focusOption = \(key\) =>/);
  assert.match(component, /\["ArrowDown", "ArrowUp", "Home", "End"\]/);
  assert.match(component, /doc\.addEventListener\("focusin", onFocusIn\)/);
  assert.match(component, /doc\.removeEventListener\("focusin", onFocusIn\)/);
  assert.match(component, /focusedSpaceId/);
});


test("Account and Shell use the same subject-bound Space view for every transition", () => {
  const own = deriveAuthorizedSpaces(signedIn, ready, selected);
  assert.equal(own.ready, true);
  assert.equal(own.activeSpace.id, "pizza");
  assert.deepEqual(own.visibleSpaces, spaces);

  const subjectChanged = deriveAuthorizedSpaces(
    { state: "signed-in", subjectId: "another-account" }, ready, selected,
  );
  assert.equal(subjectChanged.ready, false);
  assert.equal(subjectChanged.activeSpace, null);
  assert.deepEqual(subjectChanged.visibleSpaces, []);

  const unavailable = deriveAuthorizedSpaces(signedIn, ready, {
    state: "unavailable", subjectId: null, selectedSpace: null,
  });
  assert.deepEqual(unavailable.visibleSpaces, []);
  assert.equal(unavailable.activeSpace, null);

  const kindMismatch = deriveAuthorizedSpaces(signedIn, ready, {
    ...selected, selectedSpace: { ...selected.selectedSpace, kind: "personal" },
  });
  assert.deepEqual(kindMismatch.visibleSpaces, spaces);
  assert.equal(kindMismatch.activeSpace, null);

  const deleted = deriveAuthorizedSpaces(signedIn, { state: "ready", spaces: [] }, selected);
  assert.equal(deleted.activeSpace, null);
  assert.deepEqual(deleted.visibleSpaces, []);

  const webReadOnly = deriveAuthorizedSpaces(signedIn, ready, null);
  assert.equal(webReadOnly.ready, true);
  assert.deepEqual(webReadOnly.visibleSpaces, spaces);
  assert.equal(webReadOnly.activeSpace, null);
});

test("Account resets catalog when the subject changes and gates activation using authorized selection", () => {
  const account = read("system/surface/ui/account-overview-controls.mjs");
  const shell = read("system/surface/ui/space-switcher-controls.mjs");
  assert.match(account, /deriveAuthorizedSpaces\(/);
  assert.match(shell, /deriveAuthorizedSpaces\(/);
  assert.match(account, /priorSubject !== currentSubject/);
  assert.match(account, /spacesPort\?\.reset\(\)/);
  assert.match(account, /authorizedSpaces\(\)\.activeSpace/);
  assert.match(account, /authorizedSpaces\(\)\.visibleSpaces/);
});
