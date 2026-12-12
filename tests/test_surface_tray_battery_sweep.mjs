import assert from "node:assert/strict";
import test from "node:test";

import { createLocaleProfile } from "../system/contracts/locale-profile.mjs";
import { POWER_STATUS_SCHEMA } from "../system/contracts/power-status.mjs";
import { mountBatteryQuickPanel } from "../system/surface/ui/battery-quick-panel.mjs";
import { mountBatteryTrayControls } from "../system/surface/ui/battery-tray-controls.mjs";

class FakeElement {
  constructor() {
    this.dataset = {};
    this.listeners = {};
    this.hidden = false;
    this.title = "";
  }
  addEventListener(name, listener) { this.listeners[name] = listener; }
  removeEventListener(name) { delete this.listeners[name]; }
}

const localization = {
  schema: "ordax.localization/2",
  getLocale: () => "pt-BR",
  getProfile: () => createLocaleProfile("pt-BR"),
  translate: (id, params) => id + (params ? JSON.stringify(params) : ""),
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
const wait = (ms) => new Promise((resolve) => setTimeout(resolve, ms));
const snapshot = (percent, state = "charging") => ({
  battery: { percent, state },
  externalPower: true,
});

test("tray battery: stalled read shows unavailable, releases guard, late settle never repaints", async () => {
  const originalElement = globalThis.Element;
  globalThis.Element = FakeElement;
  const item = new FakeElement();
  item.hidden = true;
  const icon = new FakeElement();
  const label = { textContent: "--%" };
  class Root extends FakeElement {
    querySelector(selector) {
      return {
        "[data-battery-tray]": item,
        "[data-battery-icon]": icon,
        "[data-battery-label]": label,
      }[selector] ?? null;
    }
  }
  let settleStalled;
  let reads = 0;
  const port = {
    schema: POWER_STATUS_SCHEMA,
    read() {
      reads += 1;
      if (reads === 1) return new Promise((resolve) => { settleStalled = resolve; });
      return Promise.resolve(snapshot(80));
    },
  };
  let tray;
  try {
    tray = mountBatteryTrayControls(new Root(), port, lifecycle, {
      pollIntervalMs: 300000,
      readTimeoutMs: 20,
    });
    await wait(50);
    assert.equal(item.hidden, false, "stalled first read must not hide the tray item forever");
    assert.equal(item.dataset.batteryObservation, "unavailable");
    assert.equal(label.textContent, "--");
    await tray.refresh();
    assert.equal(reads, 2, "deadline releases the poll guard for a retry");
    assert.equal(label.textContent, "80%");
    assert.equal(icon.dataset.charging, "true");
    settleStalled(snapshot(5, "discharging"));
    await wait(10);
    assert.equal(label.textContent, "80%", "late settle of the stalled read never repaints");
  } finally {
    tray?.destroy();
    globalThis.Element = originalElement;
  }
});

test("battery quick panel: open panel keeps polling and stops on close", async () => {
  const originalElement = globalThis.Element;
  globalThis.Element = FakeElement;
  const panel = new FakeElement();
  const percent = { textContent: "--%" };
  const state = { textContent: "" };
  const power = { textContent: "" };
  class Root extends FakeElement {
    querySelector(selector) {
      return {
        '[data-quick-panel="battery"]': panel,
        "[data-quick-battery-percent]": percent,
        "[data-quick-battery-state]": state,
        "[data-quick-battery-power]": power,
      }[selector] ?? null;
    }
  }
  let current = snapshot(50);
  let reads = 0;
  const port = {
    schema: POWER_STATUS_SCHEMA,
    read() { reads += 1; return Promise.resolve(current); },
  };
  let quick;
  try {
    quick = mountBatteryQuickPanel(new Root(), port, lifecycle, {
      pollIntervalMs: 20,
      readTimeoutMs: 1000,
    });
    panel.listeners["ordax:quick-panel-open"]();
    await wait(10);
    assert.equal(percent.textContent, "50%");
    current = snapshot(90);
    await wait(70);
    assert.equal(percent.textContent, "90%", "open panel must not freeze at the opening percent");
    assert.equal(panel.dataset.powerObservation, "current");
    panel.listeners["ordax:quick-panel-close"]();
    const readsAtClose = reads;
    current = snapshot(91, "full");
    await wait(70);
    assert.equal(reads, readsAtClose, "closed panel does not poll");
    assert.equal(percent.textContent, "90%");
  } finally {
    quick?.destroy();
    globalThis.Element = originalElement;
  }
});

test("battery quick panel: stalled read names unavailable and reopen retries", async () => {
  const originalElement = globalThis.Element;
  globalThis.Element = FakeElement;
  const panel = new FakeElement();
  const percent = { textContent: "--%" };
  const state = { textContent: "" };
  const power = { textContent: "" };
  class Root extends FakeElement {
    querySelector(selector) {
      return {
        '[data-quick-panel="battery"]': panel,
        "[data-quick-battery-percent]": percent,
        "[data-quick-battery-state]": state,
        "[data-quick-battery-power]": power,
      }[selector] ?? null;
    }
  }
  let reads = 0;
  const port = {
    schema: POWER_STATUS_SCHEMA,
    read() {
      reads += 1;
      if (reads === 1) return new Promise(() => {});
      return Promise.resolve(snapshot(64));
    },
  };
  let quick;
  try {
    quick = mountBatteryQuickPanel(new Root(), port, lifecycle, {
      pollIntervalMs: 300000,
      readTimeoutMs: 20,
    });
    panel.listeners["ordax:quick-panel-open"]();
    await wait(50);
    assert.equal(panel.dataset.powerObservation, "unavailable");
    assert.equal(percent.textContent, "--%");
    panel.listeners["ordax:quick-panel-close"]();
    panel.listeners["ordax:quick-panel-open"]();
    await wait(10);
    assert.equal(reads, 2, "reopen after a stalled read retries instead of staying pending");
    assert.equal(percent.textContent, "64%");
  } finally {
    quick?.destroy();
    globalThis.Element = originalElement;
  }
});
