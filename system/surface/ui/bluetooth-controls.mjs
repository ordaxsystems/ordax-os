// Bluetooth pairing UI (owner-direct): scan, pair, connect, disconnect,
// forget. Port is injected by the host composition; unavailable hardware
// is named honestly instead of hiding the section.
export function mountBluetoothControls(container, {
  documentObject = container?.ownerDocument,
  port = null,
} = {}) {
  if (!container || !documentObject) throw new TypeError("Bluetooth controls require a container and document");
  let snapshot = null;
  let pending = false;
  let destroyed = false;
  const section = documentObject.createElement("section");
  section.className = "ordax-bluetooth";
  const title = documentObject.createElement("h4");
  title.textContent = "Bluetooth";
  const status = documentObject.createElement("p");
  status.setAttribute("role", "status");
  status.setAttribute("aria-live", "polite");
  const scanButton = documentObject.createElement("button");
  scanButton.type = "button";
  scanButton.textContent = "Procurar dispositivos";
  scanButton.dataset.bluetoothScan = "true";
  const list = documentObject.createElement("ul");
  list.className = "ordax-bluetooth-list";
  section.append(title, status, scanButton, list);
  container.replaceChildren(section);

  const reasons = {
    "provider-missing": "Bluetooth não está disponível nesta imagem.",
    "no-controller": "Nenhum adaptador Bluetooth encontrado.",
    "host-unavailable": "Bluetooth indisponível agora; tente de novo.",
  };
  function render() {
    if (destroyed) return;
    scanButton.disabled = pending || !port;
    if (!port) { status.textContent = "Bluetooth disponível no OrdaX instalado no pendrive."; list.replaceChildren(); return; }
    if (!snapshot?.available) {
      status.textContent = reasons[snapshot?.reason] ?? "Bluetooth indisponível.";
      list.replaceChildren();
      return;
    }
    status.textContent = snapshot.powered
      ? `${snapshot.devices.length} dispositivo(s) conhecido(s).`
      : "Bluetooth desligado; procurar liga o adaptador.";
    list.replaceChildren(...snapshot.devices.map((device) => {
      const item = documentObject.createElement("li");
      const label = documentObject.createElement("span");
      label.textContent = `${device.name} · ${device.connected ? "conectado" : device.paired ? "pareado" : "não pareado"}`;
      item.append(label);
      const actions = device.connected
        ? [["disconnect", "Desconectar"]]
        : device.paired
          ? [["connect", "Conectar"], ["remove", "Esquecer"]]
          : [["pair", "Parear"]];
      for (const [action, text] of actions) {
        const button = documentObject.createElement("button");
        button.type = "button";
        button.textContent = text;
        button.disabled = pending;
        button.dataset.bluetoothAction = action;
        button.dataset.bluetoothAddress = device.address;
        button.setAttribute("aria-label", `${text} ${device.name}`);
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
  render();
  if (port) void run(() => port.read());
  return Object.freeze({
    element: section,
    destroy() {
      destroyed = true;
      scanButton.removeEventListener("click", onScan);
      if (container.contains?.(section)) container.replaceChildren();
    },
  });
}

// Captive-portal banner: Wi-Fi connected but a login page intercepts.
// Returns null when online/offline so the panel stays clean.
export function captivePortalBanner(documentObject, probe, { onOpenPortal = null } = {}) {
  if (!probe || probe.state !== "captive") return null;
  const banner = documentObject.createElement("div");
  banner.className = "ordax-captive-portal";
  banner.setAttribute("role", "alert");
  const text = documentObject.createElement("p");
  text.textContent = "Esta rede pede login no navegador antes de liberar a internet.";
  banner.append(text);
  if (probe.portalUrl && onOpenPortal) {
    const button = documentObject.createElement("button");
    button.type = "button";
    button.textContent = "Abrir página de login da rede";
    button.dataset.captivePortalOpen = probe.portalUrl;
    button.addEventListener("click", () => onOpenPortal(probe.portalUrl));
    banner.append(button);
  }
  return banner;
}
