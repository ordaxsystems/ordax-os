// Bluetooth pairing UI (owner-direct): scan, pair, connect, disconnect,
// forget. Port is injected by the host composition; unavailable hardware
// is named honestly instead of hiding the section. Labels come from the
// i18n catalog (bluetoothControls.*/captivePortal.* in
// owner-accessibility-bluetooth catalogs, 5 locales) via the injected
// translate; without one, the pt-BR source catalog is the fallback,
// never a raw message id.
import { OWNER_ACCESSIBILITY_BLUETOOTH_SOURCE_MESSAGES } from "../../services/i18n/catalog/owner-accessibility-bluetooth.mjs";

function fallbackTranslate(id, params = {}) {
  const text = OWNER_ACCESSIBILITY_BLUETOOTH_SOURCE_MESSAGES[id] ?? id;
  return text.replace(/\{(\w+)\}/g, (_m, k) => String(params[k] ?? `{${k}}`));
}
export function mountBluetoothControls(container, {
  documentObject = container?.ownerDocument,
  port = null,
  translate = fallbackTranslate,
} = {}) {
  if (!container || !documentObject) throw new TypeError("Bluetooth controls require a container and document");
  let snapshot = null;
  let pending = false;
  let destroyed = false;
  const section = documentObject.createElement("section");
  section.className = "ordax-bluetooth";
  const title = documentObject.createElement("h4");
  title.textContent = translate("bluetoothControls.title");
  const status = documentObject.createElement("p");
  status.setAttribute("role", "status");
  status.setAttribute("aria-live", "polite");
  const scanButton = documentObject.createElement("button");
  scanButton.type = "button";
  scanButton.textContent = translate("bluetoothControls.scan");
  scanButton.dataset.bluetoothScan = "true";
  // Adapter switches: power and discoverable are owner controls, not
  // side effects of scanning. Discoverable is what lets a phone find
  // and pair to this notebook.
  const powerButton = documentObject.createElement("button");
  powerButton.type = "button";
  powerButton.dataset.bluetoothAdapter = "power";
  const discoverableButton = documentObject.createElement("button");
  discoverableButton.type = "button";
  discoverableButton.dataset.bluetoothAdapter = "discoverable";
  const list = documentObject.createElement("ul");
  list.className = "ordax-bluetooth-list";
  section.append(title, status, scanButton, powerButton, discoverableButton, list);
  container.replaceChildren(section);

  const reasons = {
    "provider-missing": "bluetoothControls.providerMissing",
    "no-controller": "bluetoothControls.noController",
    "host-unavailable": "bluetoothControls.hostUnavailable",
  };
  function render() {
    if (destroyed) return;
    scanButton.disabled = pending || !port;
    const adapterReady = Boolean(port && snapshot?.available && port.adapter);
    powerButton.disabled = pending || !adapterReady;
    discoverableButton.disabled = pending || !adapterReady || !snapshot?.powered;
    powerButton.textContent = translate(snapshot?.powered
      ? "bluetoothControls.turnOff" : "bluetoothControls.turnOn");
    discoverableButton.textContent = translate(snapshot?.discoverable
      ? "bluetoothControls.hideAdapter" : "bluetoothControls.makeDiscoverable");
    if (!port) { status.textContent = translate("bluetoothControls.installedOnly"); list.replaceChildren(); return; }
    if (!snapshot?.available) {
      status.textContent = translate(reasons[snapshot?.reason] ?? "bluetoothControls.unavailable");
      list.replaceChildren();
      return;
    }
    // A refused action (rfkill, pairing rejected) must be named, not
    // silently folded back into the device count.
    status.textContent = snapshot.lastAction && snapshot.lastAction.ok === false
      ? translate("bluetoothControls.actionFailed")
      : snapshot.powered
        ? translate("bluetoothControls.knownDevices", { count: snapshot.devices.length })
        : translate("bluetoothControls.poweredOff");
    list.replaceChildren(...snapshot.devices.map((device) => {
      const item = documentObject.createElement("li");
      const label = documentObject.createElement("span");
      label.textContent = translate("bluetoothControls.deviceLabel", {
        name: device.name,
        state: translate(device.connected
          ? "bluetoothControls.deviceConnected"
          : device.paired ? "bluetoothControls.devicePaired" : "bluetoothControls.deviceUnpaired"),
      });
      item.append(label);
      const actions = device.connected
        ? [["disconnect", "bluetoothControls.actionDisconnect"]]
        : device.paired
          ? [["connect", "bluetoothControls.actionConnect"], ["remove", "bluetoothControls.actionRemove"]]
          : [["pair", "bluetoothControls.actionPair"]];
      for (const [action, messageId] of actions) {
        const text = translate(messageId);
        const button = documentObject.createElement("button");
        button.type = "button";
        button.textContent = text;
        button.disabled = pending;
        button.dataset.bluetoothAction = action;
        button.dataset.bluetoothAddress = device.address;
        button.setAttribute("aria-label", translate("bluetoothControls.actionAria", { action: text, name: device.name }));
        button.addEventListener("click", () => void run(() => port.act(action, device.address)));
        item.append(button);
      }
      return item;
    }));
  }
  async function run(operation) {
    if (!port || pending || destroyed) return;
    pending = true; render();
    try { snapshot = await operation(); }
    catch { snapshot = { available: false, reason: "host-unavailable", devices: [] }; }
    finally { if (!destroyed) { pending = false; render(); } }
  }
  const onScan = () => void run(() => port.scan());
  scanButton.addEventListener("click", onScan);
  const onPower = () => void run(() => port.adapter("power", !snapshot?.powered));
  const onDiscoverable = () => void run(() => port.adapter("discoverable", !snapshot?.discoverable));
  powerButton.addEventListener("click", onPower);
  discoverableButton.addEventListener("click", onDiscoverable);
  render();
  if (port) void run(() => port.read());
  return Object.freeze({
    element: section,
    destroy() {
      destroyed = true;
      scanButton.removeEventListener("click", onScan);
      powerButton.removeEventListener("click", onPower);
      discoverableButton.removeEventListener("click", onDiscoverable);
      if (container.contains?.(section)) container.replaceChildren();
    },
  });
}

// Captive-portal banner: Wi-Fi connected but a login page intercepts.
// Returns null when online/offline so the panel stays clean.
export function captivePortalBanner(documentObject, probe, { onOpenPortal = null, translate = fallbackTranslate } = {}) {
  if (!probe || probe.state !== "captive") return null;
  const banner = documentObject.createElement("div");
  banner.className = "ordax-captive-portal";
  banner.setAttribute("role", "alert");
  const text = documentObject.createElement("p");
  text.textContent = translate("captivePortal.text");
  banner.append(text);
  if (probe.portalUrl && onOpenPortal) {
    const button = documentObject.createElement("button");
    button.type = "button";
    button.textContent = translate("captivePortal.open");
    button.dataset.captivePortalOpen = probe.portalUrl;
    button.addEventListener("click", () => onOpenPortal(probe.portalUrl));
    banner.append(button);
  }
  return banner;
}
