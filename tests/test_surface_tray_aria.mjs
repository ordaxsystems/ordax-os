import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import test from "node:test";

import { APP_ACTIVATION_SCHEMA } from "../system/contracts/app-activation.mjs";
import { createLocaleProfile } from "../system/contracts/locale-profile.mjs";
import { NETWORK_STATUS_SCHEMA } from "../system/contracts/network-status.mjs";
import { mountDesktopClock } from "../system/surface/ui/desktop-shell.mjs";
import { mountNetworkTrayControls } from "../system/surface/ui/network-tray-controls.mjs";
import { mountUpdateControls } from "../system/surface/ui/update-controls.mjs";

const read = (path) => readFileSync(new URL(`../${path}`, import.meta.url), "utf8");

class FakeElement {
  constructor() {
    this.dataset = {};
    this.attrs = {};
    this.children = [];
  }
  setAttribute(name, value) {
    this.attrs[name] = value;
    if (name === "aria-label") this.ariaLabel = value;
  }
  append(...children) { this.children.push(...children); }
  remove() {}
}

function harness() {
  const originalElement = globalThis.Element;
  globalThis.Element = FakeElement;
  const localization = {
    schema: "ordax.localization/2",
    getLocale: () => "pt-BR",
    getProfile: () => createLocaleProfile("pt-BR"),
    translate: (id, values) => (values ? `${id}:${JSON.stringify(values)}` : id),
    subscribe: () => () => {},
  };
  const preferences = {
    schema: "ordax.preference-runtime/1",
    getSnapshot: () => ({}),
    set() {},
    subscribe: () => () => {},
  };
  const lifecycle = {
    schema: "ordax.surface-render-lifecycle/5",
    localization,
    preferences,
    subscribeRender: () => () => {},
    getAppTarget: () => null,
    setAppTarget() {},
  };
  const rootWith = (map) => {
    const root = new FakeElement();
    root.querySelector = (selector) => map[selector] ?? null;
    root.addEventListener = () => {};
    root.removeEventListener = () => {};
    root.ownerDocument = { createElement: () => new FakeElement() };
    root.contains = () => true;
    return root;
  };
  return {
    localization,
    preferences,
    lifecycle,
    rootWith,
    restore: () => { globalThis.Element = originalElement; },
  };
}

test("network tray accessible name carries kind, state and staleness", async () => {
  const h = harness();
  const tray = new FakeElement();
  tray.ariaLabel = "shell.network.quickOpen";
  const label = new FakeElement();
  const icon = new FakeElement();
  let fail = false;
  let trayControls;
  try {
    trayControls = mountNetworkTrayControls(
      h.rootWith({
        "[data-connectivity-tray]": tray,
        "[data-connectivity-label]": label,
        "[data-connectivity-icon]": icon,
      }),
      {
        schema: NETWORK_STATUS_SCHEMA,
        async read() {
          if (fail) throw new Error("down");
          return {
            interfaces: [
              { name: "wlan0", kind: "wifi", state: "connected", signalDbm: -47 },
            ],
          };
        },
      },
      h.lifecycle,
      { pollIntervalMs: 300000 },
    );
    await new Promise((resolve) => setImmediate(resolve));
    assert.match(tray.ariaLabel, /network\.status\.wifi\.connectedSignal\.title/);
    assert.match(tray.ariaLabel, /shell\.network\.quickOpen/);
    fail = true;
    await trayControls.refresh();
    assert.match(tray.ariaLabel, /network\.tray\.stale\.title/);
  } finally {
    trayControls?.destroy();
    h.restore();
  }

  // Unavailable first read names the unavailable state, not just quick-open.
  const h2 = harness();
  const tray2 = new FakeElement();
  let controls2;
  try {
    controls2 = mountNetworkTrayControls(
      h2.rootWith({
        "[data-connectivity-tray]": tray2,
        "[data-connectivity-label]": new FakeElement(),
        "[data-connectivity-icon]": new FakeElement(),
      }),
      {
        schema: NETWORK_STATUS_SCHEMA,
        async read() { throw new Error("down"); },
      },
      h2.lifecycle,
      { pollIntervalMs: 300000 },
    );
    await new Promise((resolve) => setImmediate(resolve));
    assert.match(tray2.ariaLabel, /network\.tray\.unavailable\.title/);
  } finally {
    controls2?.destroy();
    h2.restore();
  }
});

test("update shortcut accessible name carries attention state", () => {
  const h = harness();
  const slot = new FakeElement();
  let snapshot = { status: "idle", bootRefreshRequired: false };
  let notify = () => {};
  let controls;
  try {
    controls = mountUpdateControls(
      h.rootWith({ "[data-update-slot]": slot }),
      {
        getSnapshot: () => snapshot,
        subscribe: (listener) => { notify = listener; return () => {}; },
      },
      { schema: APP_ACTIVATION_SCHEMA, publish() {}, subscribe: () => () => {} },
      h.lifecycle,
    );
    const button = slot.children[0];
    assert.equal(button.ariaLabel, "system.updateShortcut.aria");
    snapshot = { status: "stage-error", bootRefreshRequired: false };
    notify();
    assert.equal(button.dataset.alerting, "true");
    assert.equal(button.ariaLabel, "system.updateShortcut.title.attention");
    snapshot = { status: "idle", bootRefreshRequired: true };
    notify();
    assert.equal(button.ariaLabel, "system.updateShortcut.title.basePending");
    snapshot = { status: "idle", bootRefreshRequired: false };
    notify();
    assert.equal(button.ariaLabel, "system.updateShortcut.aria");
  } finally {
    controls?.destroy();
    h.restore();
  }
});

test("clock tray accessible name carries live time and time zone", () => {
  const h = harness();
  const nodes = {};
  for (const selector of [
    "[data-ordax-tray-clock]",
    "[data-ordax-quick-clock]",
    "[data-ordax-quick-date]",
    "[data-ordax-timezone]",
  ]) nodes[selector] = new FakeElement();
  const button = new FakeElement();
  button.ariaLabel = "shell.datetime.quickOpen";
  nodes['[data-quick-panel-toggle="datetime"]'] = button;
  let clock;
  try {
    clock = mountDesktopClock(h.rootWith(nodes), h.preferences, h.localization, {
      // Visibility-poll contract: one-shot timeout, not an interval.
      setTimeout: () => 1,
      clearTimeout: () => {},
    });
    assert.match(button.ariaLabel, /^\d{2}:\d{2}\. /);
    assert.match(button.ariaLabel, /shell\.clock\.timeZone/);
    assert.match(button.ariaLabel, /shell\.datetime\.quickOpen/);
    assert.ok(button.ariaLabel.startsWith(nodes["[data-ordax-tray-clock]"].textContent));
  } finally {
    clock?.destroy();
    h.restore();
  }
});

test("shell localization sync does not reset live tray names", () => {
  const shell = read("system/surface/ui/desktop-shell.mjs");
  assert.doesNotMatch(shell, /aria\("\[data-connectivity-tray\]"/);
  assert.doesNotMatch(shell, /aria\('\[data-quick-panel-toggle="datetime"\]'/);
  // Fallback connectivity owner in surface.mjs sets the live name too.
  const surface = read("system/surface/ui/surface.mjs");
  assert.match(surface, /shell\.network\.quickOpen/);
  // Remaining status controls inventoried with the same pattern.
  const webShell = read("system/surface/workspace/components/web/shell.tsx");
  assert.match(webShell, /t\('web\.shell\.account\.identityMenuAvailable'\)/);
  // Dock accessible name carries the live window state (pinned, minimized,
  // active/compact/maximized or focusable) and is the button's aria-label.
  assert.match(
    webShell,
    /webServices\.identity === 'unavailable' \? t\('web\.shell\.account\.identityMenuUnavailable'\)/,
  );
  assert.match(
    webShell,
    /t\('web\.shell\.dock\.openPinned', \{ app: dockAppName \}\)/,
  );
  assert.match(webShell, /win\.mode === 'minimized' \? t\('web\.shell\.dock\.restoreMinimized'/);
  assert.match(webShell, /aria-label=\{dockLabel\}/);
  assert.doesNotMatch(webShell, /pelo dock|Dock de aplicativos/);
  assert.match(
    read("system/surface/workspace/components/central/meridian-navigation.tsx"),
    /aria-label=\{t\('shell\.nav\.systemWebAria'\)\}/,
  );
  assert.match(
    read("system/surface/ui/sidebar-account.mjs"),
    /aria-label="\$\{escapeMarkup\(native \? view\.notificationsUnavailable/,
  );
  // Notification tray already carries count/DND in its accessible name.
  assert.match(
    read("system/surface/ui/notification-center-controls.mjs"),
    /trayAriaLabel\(snapshot, t\)/,
  );
});
