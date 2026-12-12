import assert from "node:assert/strict";
import test from "node:test";

import { createLocaleProfile } from "../system/contracts/locale-profile.mjs";
import { NETWORK_STATUS_SCHEMA } from "../system/contracts/network-status.mjs";
import { mountNetworkTrayControls } from "../system/surface/ui/network-tray-controls.mjs";

const wifi = (signalDbm) => ({
  interfaces: [{ name: "wlan0", kind: "wifi", state: "connected", signalDbm }],
});

test("network tray renders only changed values or observation transitions", async () => {
  const originalElement = globalThis.Element;
  class FakeElement {}
  globalThis.Element = FakeElement;
  let localeListener;
  let preferenceListener;
  let unsubscribed = 0;
  const labelWrites = [];
  const label = {
    get textContent() { return labelWrites.at(-1); },
    set textContent(value) { labelWrites.push(value); },
  };
  const tray = { dataset: {}, title: "" };
  const icon = { dataset: {} };
  class FakeRoot extends FakeElement {
    querySelector(selector) {
      return {
        "[data-connectivity-tray]": tray,
        "[data-connectivity-label]": label,
        "[data-connectivity-icon]": icon,
      }[selector] ?? null;
    }
  }
  const localization = {
    schema: "ordax.localization/2",
    getLocale: () => "pt-BR",
    getProfile: () => createLocaleProfile("pt-BR"),
    translate: (id) => id,
    subscribe(listener) { localeListener = listener; return () => { unsubscribed++; }; },
  };
  const preferences = {
    schema: "ordax.preference-runtime/1",
    getSnapshot: () => ({}),
    set() {},
    subscribe(listener) { preferenceListener = listener; return () => { unsubscribed++; }; },
  };
  const lifecycle = {
    schema: "ordax.surface-render-lifecycle/5",
    localization,
    preferences,
    subscribeRender() { return () => {}; },
    getAppTarget() { return null; },
    setAppTarget() {},
  };
  const observations = [
    wifi(-47), wifi(-48), wifi(-48), new Error("offline"), new Error("offline"),
    wifi(-48), wifi(-75),
  ];
  const port = {
    schema: NETWORK_STATUS_SCHEMA,
    async read() {
      const next = observations.shift();
      if (next instanceof Error) throw next;
      if (!next) throw new Error("unplanned read");
      return next;
    },
  };
  let controls;
  try {
    controls = mountNetworkTrayControls(new FakeRoot(), port, lifecycle, {
      pollIntervalMs: 300000,
    });
    await new Promise((resolve) => setImmediate(resolve));
    assert.equal(tray.dataset.networkObservation, "current");
    assert.equal(labelWrites.length, 1);
    await controls.refresh(); // same visible summary (signal level unchanged)
    assert.equal(labelWrites.length, 1, "same summary is a no-op for DOM");
    await controls.refresh(); // identical snapshot again
    assert.equal(labelWrites.length, 1, "repeated poll tick is a no-op");
    await controls.refresh(); // first failed read
    assert.equal(tray.dataset.networkObservation, "stale");
    assert.equal(labelWrites.length, 2, "stale transition is visible");
    await controls.refresh(); // repeated failure
    assert.equal(labelWrites.length, 2, "repeated stale state is a no-op");
    await controls.refresh(); // recovery with unchanged values
    assert.equal(tray.dataset.networkObservation, "current");
    assert.equal(labelWrites.length, 3, "recovery clears stale warning");
    await controls.refresh(); // signal level changed
    assert.equal(labelWrites.length, 4);
    localeListener();
    assert.equal(labelWrites.length, 5, "locale change still forces new copy");
    preferenceListener({ "appearance.theme": "dark" });
    assert.equal(labelWrites.length, 5, "unrelated preference is a no-op");
    preferenceListener({ "regional.time-zone": "America/Sao_Paulo" });
    assert.equal(labelWrites.length, 6, "time-zone change updates presentation");
  } finally {
    controls?.destroy();
    globalThis.Element = originalElement;
  }
  assert.equal(unsubscribed, 2, "owner releases both subscriptions");
  assert.equal(tray.dataset.networkObservation, undefined);
});
