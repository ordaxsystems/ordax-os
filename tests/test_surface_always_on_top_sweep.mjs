import test from "node:test";
import assert from "node:assert/strict";
import { readdirSync, readFileSync, statSync } from "node:fs";
import { join } from "node:path";
import { fileURLToPath } from "node:url";
import {
  desktopReducer,
  initialDesktopState,
} from "../system/surface/workspace/components/central/desktop-state.ts";
import { listPreferenceDefinitions } from "../system/services/preferences/catalog.mjs";

// Always-on-top / mini-window sweep guard: the Surface has no
// always-on-top window host port today, and no copy in any locale
// promises pinning a window above the others. The one floating window
// that exists is the media element's own (picture-in-picture in the
// owner-apps panel): the browser owns it, so it is not a Surface
// window layer and is carved out per-file below. The pin hits
// that exist are unrelated owners: the local-session PIN credential,
// dock-pinned launcher shortcuts (data-dock-pinned-app, a launch
// shortcut, not a window layer), a signed model source pin and the
// update "pinned" status. The one real mini-window is the Central
// compact pane strip: focusing a compact pane makes it the active
// window without reordering its neighbours, refocusing it is a no-op,
// and collapsing the strip hides the pane body while its titlebar --
// with the expand control -- stays visible, so the mini never
// silently disappears and never steals focus. The Web shell's compact
// carousel is not mounted by any composition (recorded decision not
// to migrate web/), so its known active-window gap is declared, not
// churned here. A real always-on-top/PiP flow may only land together
// with its host port, a named pinned state, a focus order that never
// traps keyboard focus behind the pinned window, and honest copy in
// every locale; inventing a provider here would be a new feature in
// the wrong owner (window host).

const root = fileURLToPath(new URL("..", import.meta.url));

function walk(dir, out = []) {
  for (const entry of readdirSync(dir)) {
    const path = join(dir, entry);
    if (statSync(path).isDirectory()) walk(path, out);
    else out.push(path);
  }
  return out;
}

const surfaceFiles = [
  ...walk(join(root, "system/surface/ui")),
  ...walk(join(root, "system/surface/workspace")),
].filter((path) => /\.(mjs|tsx|ts|js|css)$/.test(path));

const topApi =
  /alwaysOnTop|always-on-top|pictureInPicture|picture-in-picture|requestPictureInPicture|keepOnTop|stayOnTop|pinWindow|windowPin|miniWindow|mini-window|miniPlayer|mini-player/i;
// Window pinning stays banned everywhere. The one exception is the
// media element's own floating window in its named owner
// (owner-apps-controls): the browser owns that window and its focus,
// the toggle is a named button whose pressed state is reflected from
// the element's enter/leave events, and the copy in every locale is
// honest about it being the video's floating window -- no Surface
// window is pinned above the others there.
const windowPinApi =
  /alwaysOnTop|always-on-top|keepOnTop|stayOnTop|pinWindow|windowPin|miniWindow|mini-window|miniPlayer|mini-player/i;
const pipOwner = "system/surface/ui/owner-apps-controls.mjs";

test("no always-on-top or picture-in-picture API in Surface code", () => {
  const offenders = surfaceFiles
    .filter((path) => {
      const api = path.slice(root.length) === pipOwner ? windowPinApi : topApi;
      return api.test(readFileSync(path, "utf8"));
    })
    .map((path) => path.slice(root.length));
  assert.deepEqual(offenders, []);
});

test("no pin-on-top promise in catalog copy or preferences", () => {
  const promise =
    /sempre no topo|always on top|immer im vordergrund|toujours au premier plan|siempre (visible|encima)|picture.in.picture|mini-?janela|mini-?window|fixar (a )?janela|pin (the )?window|keep on top|stay on top/i;
  const catalogs = walk(join(root, "system/services/i18n")).filter((path) =>
    path.endsWith(".mjs"),
  );
  const offenders = catalogs
    .filter((path) => promise.test(readFileSync(path, "utf8")))
    .map((path) => path.slice(root.length));
  assert.deepEqual(offenders, []);

  const ids = listPreferenceDefinitions().map((definition) => definition.id);
  assert.equal(ids.length, 12);
  assert.deepEqual(
    ids.filter((id) => /pin|top|mini|picture/i.test(id)),
    [],
  );
});

test("the real mini-window (Central compact pane) keeps honest focus", () => {
  const dispatch = (state, type, title) =>
    desktopReducer(state, { type, title });
  let state = dispatch(initialDesktopState, "open", "Aura");
  state = dispatch(state, "compact", "Aura");
  state = dispatch(state, "open", "Projetos");
  // A floating window above the mini does not erase its selection.
  assert.equal(state.active, "Projetos");
  assert.equal(state.compactActive, "Aura");

  const order = state.windows.map((window) => window.title);
  state = dispatch(state, "focus", "Aura");
  // Focusing the mini makes it active without reordering neighbours,
  // and refocusing it is a no-op instead of stealing focus again.
  assert.equal(state.active, "Aura");
  assert.equal(state.compactActive, "Aura");
  assert.deepEqual(
    state.windows.map((window) => window.title),
    order,
  );
  assert.equal(dispatch(state, "focus", "Aura"), state);

  // Collapsing hides the pane body, never the whole mini: the
  // titlebar with its expand control stays rendered.
  const layer = readFileSync(
    join(
      root,
      "system/surface/workspace/components/central/window-layer.tsx",
    ),
    "utf8",
  );
  assert.match(layer, /<div className="desktop-window-body" hidden=\{collapsed\}>/);
  assert.match(layer, /data-collapsed=\{collapsed\}/);
});
