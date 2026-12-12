// Owner system panels: UI consumer for the owner host ports that had no
// surface (devices/printer/installer-plan, disk, DNS, WireGuard, local
// accounts, saved notifications, routines, power capabilities) plus the
// already-ported backup/Secure Boot/local-apps. Ports are injected by
// the native composition (createOwnerSystemPorts); without a port the
// card names itself unavailable instead of hiding. Labels come from the
// owner-system-panels catalog (5 locales) via injected translate.
import { OWNER_SYSTEM_PANELS_SOURCE_MESSAGES } from "../../services/i18n/catalog/owner-system-panels.mjs";

function fallbackTranslate(id, params = {}) {
  const text = OWNER_SYSTEM_PANELS_SOURCE_MESSAGES[id] ?? id;
  return text.replace(/\{(\w+)\}/g, (_m, k) => String(params[k] ?? `{${k}}`));
}

const fmtBytes = (n) => {
  const v = Number(n);
  if (!Number.isFinite(v)) return "?";
  if (v >= 1e9) return `${(v / 1e9).toFixed(1)} GB`;
  if (v >= 1e6) return `${(v / 1e6).toFixed(1)} MB`;
  if (v >= 1e3) return `${(v / 1e3).toFixed(1)} KB`;
  return `${v} B`;
};

// group: "system" (security section) | "network" | "notifications"
export function mountOwnerSystemControls(container, {
  documentObject = container?.ownerDocument,
  ports = null,
  translate = fallbackTranslate,
  group = "system",
  activation = null,
} = {}) {
  // Destination opening is the app-activation port's job; without it the
  // notifications card simply has no open action (never a dead button).
  const activationPort = activation && typeof activation.publish === "function"
    ? activation
    : null;
  if (!container || !documentObject) throw new TypeError("Owner system controls require a container and document");
  const t = translate;
  let destroyed = false;
  const cleanups = [];
  const section = documentObject.createElement("section");
  section.className = "ordax-owner-system";
  section.dataset.ownerSystemGroup = group;
  const title = documentObject.createElement("h4");
  title.textContent = t("ownerSystem.title");
  section.append(title);
  container.replaceChildren(section);

  function card(id, titleId) {
    const el = documentObject.createElement("div");
    el.className = "ordax-owner-system-card";
    el.dataset.ownerCard = id;
    const head = documentObject.createElement("h5");
    head.textContent = t(titleId);
    const status = documentObject.createElement("p");
    status.setAttribute("role", "status");
    status.setAttribute("aria-live", "polite");
    const list = documentObject.createElement("ul");
    const actions = documentObject.createElement("div");
    el.append(head, status, list, actions);
    section.append(el);
    return { el, status, list, actions };
  }
  function button(parent, labelId, dataset, onClick) {
    const b = documentObject.createElement("button");
    b.type = "button";
    b.textContent = t(labelId);
    for (const [k, v] of Object.entries(dataset)) b.dataset[k] = v;
    const handler = () => { void onClick(b); };
    b.addEventListener("click", handler);
    cleanups.push(() => b.removeEventListener("click", handler));
    parent.append(b);
    return b;
  }
  function input(parent, placeholderId, dataset, type = "text") {
    const i = documentObject.createElement("input");
    i.type = type;
    i.placeholder = t(placeholderId);
    i.setAttribute("aria-label", t(placeholderId));
    for (const [k, v] of Object.entries(dataset)) i.dataset[k] = v;
    parent.append(i);
    return i;
  }
  // Run a port call, rendering failure by name; never fake success.
  async function run(c, operation, render) {
    if (destroyed) return;
    try {
      const result = await operation();
      if (destroyed) return;
      if (result && result.ok === false) {
        c.status.textContent = t("ownerSystem.failed", { reason: result.reason ?? "?" });
        return;
      }
      render?.(result);
    } catch (error) {
      if (!destroyed) c.status.textContent = t("ownerSystem.failed", { reason: error?.message ?? "?" });
    }
  }
  const unavailable = (c) => { c.status.textContent = t("ownerSystem.unavailable"); };
  const items = (c, lines) => {
    c.list.replaceChildren(...lines.map((line) => {
      const li = documentObject.createElement("li");
      if (typeof line === "string") li.textContent = line;
      else li.append(...line);
      return li;
    }));
  };
  const span = (text) => {
    const s = documentObject.createElement("span");
    s.textContent = text;
    return s;
  };

  if (group === "network") {
    const dns = card("dns", "ownerSystem.dns");
    if (!ports?.dns) unavailable(dns);
    else {
      const show = (r) => { dns.status.textContent = t("ownerSystem.dnsSummary", { servers: (r?.nameservers ?? r?.servers ?? []).join(", ") || "—" }); };
      button(dns.actions, "ownerSystem.refresh", { ownerAction: "dns-refresh" }, () => run(dns, () => ports.dns.status(), show));
      const field = input(dns.actions, "ownerSystem.dnsPlaceholder", { ownerInput: "dns-servers" });
      button(dns.actions, "ownerSystem.dnsSet", { ownerAction: "dns-set" }, () =>
        run(dns, () => ports.dns.set(field.value.split(/[,\s]+/).filter(Boolean)), show));
      button(dns.actions, "ownerSystem.dnsRestore", { ownerAction: "dns-restore" }, () =>
        run(dns, () => ports.dns.restoreDhcp(), show));
      void run(dns, () => ports.dns.status(), show);
    }
    const proxy = card("proxy", "ownerSystem.proxy");
    if (!ports?.proxy) unavailable(proxy);
    else {
      const show = (r) => {
        proxy.status.textContent = r?.proxy
          ? t("ownerSystem.proxySummary", r.proxy)
          : t("ownerSystem.proxyNone");
      };
      button(proxy.actions, "ownerSystem.refresh", { ownerAction: "proxy-refresh" }, () => run(proxy, () => ports.proxy.status(), show));
      const field = input(proxy.actions, "ownerSystem.proxyPlaceholder", { ownerInput: "proxy-host-port" });
      button(proxy.actions, "ownerSystem.proxySet", { ownerAction: "proxy-set" }, () => {
        const m = /^\s*(?:(https?|socks5h?):\/\/)?([^:\/\s]+):(\d{1,5})\s*$/.exec(field.value);
        if (!m) { proxy.status.textContent = t("ownerSystem.proxyNone"); return; }
        run(proxy, () => ports.proxy.set({ scheme: m[1] ?? "http", host: m[2], port: Number(m[3]) }), show);
      });
      button(proxy.actions, "ownerSystem.proxyClear", { ownerAction: "proxy-clear" }, () =>
        run(proxy, () => ports.proxy.clear(), show));
      void run(proxy, () => ports.proxy.status(), show);
    }
    const wg = card("wireguard", "ownerSystem.wireguard");
    if (!ports?.wireguard) unavailable(wg);
    else {
      const show = (r) => {
        const configs = r?.configs ?? [];
        wg.status.textContent = configs.length ? "" : t("ownerSystem.wgEmpty");
        items(wg, configs.map((cfg) => {
          // ● = handshake fresh (connected); ◌ = interface up but no
          // fresh handshake -- never present a dead tunnel as live.
          const row = [span(`${cfg.name}${cfg.connected ? " · ●" : cfg.active ? " · ◌" : ""}`)];
          const b = documentObject.createElement("button");
          b.type = "button";
          b.textContent = t(cfg.active ? "ownerSystem.wgDown" : "ownerSystem.wgUp");
          b.dataset.ownerAction = cfg.active ? "wg-down" : "wg-up";
          b.dataset.ownerName = cfg.name;
          const handler = () => void run(wg, () => (cfg.active ? ports.wireguard.down(cfg.name) : ports.wireguard.up(cfg.name)),
            () => run(wg, () => ports.wireguard.status(), show));
          b.addEventListener("click", handler);
          cleanups.push(() => b.removeEventListener("click", handler));
          row.push(b);
          return row;
        }));
      };
      button(wg.actions, "ownerSystem.refresh", { ownerAction: "wg-refresh" }, () => run(wg, () => ports.wireguard.status(), show));
      const name = input(wg.actions, "ownerSystem.wgName", { ownerInput: "wg-name" });
      const text = input(wg.actions, "ownerSystem.wgText", { ownerInput: "wg-text" });
      button(wg.actions, "ownerSystem.wgImport", { ownerAction: "wg-import" }, () =>
        run(wg, () => ports.wireguard.importConfig(name.value.trim(), text.value), () => {
          text.value = "";
          return run(wg, () => ports.wireguard.status(), show);
        }));
      void run(wg, () => ports.wireguard.status(), show);
    }
  }

  if (group === "notifications") {
    const c = card("notifications", "ownerSystem.notifications");
    if (!ports?.notifications) unavailable(c);
    else {
      const show = (r) => {
        const snap = r?.snapshot ?? r;
        const entries = snap?.entries ?? [];
        c.status.textContent = t("ownerSystem.notificationsSummary", {
          count: entries.length, unread: snap?.unreadCount ?? entries.filter((e) => !e.read).length,
        });
        items(c, entries.map((entry) => {
          const row = [span(`${entry.title ?? ""} — ${entry.message ?? ""}`)];
          if (entry.destination && activationPort) {
            const open = documentObject.createElement("button");
            open.type = "button";
            open.textContent = t("ownerSystem.notificationsOpen");
            open.dataset.ownerAction = "notification-open";
            open.dataset.ownerId = entry.id;
            const openHandler = () => {
              try {
                activationPort.publish(entry.destination);
                if (typeof ports.notifications.markRead === "function") {
                  void run(c, () => ports.notifications.markRead(entry.id), show);
                }
              } catch (error) {
                c.status.textContent = t("ownerSystem.failed", { reason: error?.message ?? "?" });
              }
            };
            open.addEventListener("click", openHandler);
            cleanups.push(() => open.removeEventListener("click", openHandler));
            row.push(open);
          }
          // Per-entry mark-read: the host/store have always supported
          // marking ONE saved notification read; without this button the
          // only choices were mark-all or dismiss (losing the entry).
          if (!entry.read) {
            const mark = documentObject.createElement("button");
            mark.type = "button";
            mark.textContent = t("ownerSystem.notificationsMarkOneRead");
            mark.dataset.ownerAction = "notification-mark-read";
            mark.dataset.ownerId = entry.id;
            const markHandler = () => void run(c, () => ports.notifications.markRead(entry.id), show);
            mark.addEventListener("click", markHandler);
            cleanups.push(() => mark.removeEventListener("click", markHandler));
            row.push(mark);
          }
          const b = documentObject.createElement("button");
          b.type = "button";
          b.textContent = t("ownerSystem.notificationsDismiss");
          b.dataset.ownerAction = "notification-dismiss";
          b.dataset.ownerId = entry.id;
          const handler = () => void run(c, () => ports.notifications.dismiss(entry.id), show);
          b.addEventListener("click", handler);
          cleanups.push(() => b.removeEventListener("click", handler));
          row.push(b);
          return row;
        }));
      };
      button(c.actions, "ownerSystem.refresh", { ownerAction: "notifications-refresh" }, () => run(c, () => ports.notifications.snapshot(), show));
      button(c.actions, "ownerSystem.notificationsMarkRead", { ownerAction: "notifications-mark-read" }, () => run(c, () => ports.notifications.markAllRead(), show));
      button(c.actions, "ownerSystem.notificationsClearRead", { ownerAction: "notifications-clear-read" }, () => run(c, () => ports.notifications.clearRead(), show));
      void run(c, () => ports.notifications.snapshot(), show);
    }
  }

  if (group === "system") {
    const devices = card("devices", "ownerSystem.devices");
    if (!ports?.devices) unavailable(devices);
    else {
      const refresh = () => run(devices, () => ports.devices.read(), show);
      const rowButton = (labelId, dataset, onClick) => {
        const b = documentObject.createElement("button");
        b.type = "button"; b.textContent = t(labelId);
        for (const [k, v] of Object.entries(dataset)) b.dataset[k] = v;
        const handler = () => { void onClick(b); };
        b.addEventListener("click", handler);
        cleanups.push(() => b.removeEventListener("click", handler));
        return b;
      };
      const show = (r) => {
        const printers = r?.printers?.printers ?? [];
        const scanners = r?.scanners?.scanners ?? [];
        const disks = r?.disks?.disks ?? [];
        devices.status.textContent = t("ownerSystem.devicesSummary", { printers: printers.length, disks: disks.length });
        items(devices, [
          ...printers.map((p) => {
            const row = [span(`${p.name}${p.name === r?.printers?.defaultPrinter ? " ●" : ""} · ${p.enabled === false ? t("ownerSystem.printerPaused") : (p.state ?? "")}`)];
            if (typeof ports.devices.printerQueue === "function") {
              const act = p.enabled === false ? "resume" : "pause";
              row.push(rowButton(p.enabled === false ? "ownerSystem.printerResume" : "ownerSystem.printerPause",
                { ownerAction: `printer-${act}`, ownerName: p.name },
                () => run(devices, () => ports.devices.printerQueue(p.name, act), refresh)));
              if (p.name !== r?.printers?.defaultPrinter) {
                row.push(rowButton("ownerSystem.printerDefault", { ownerAction: "printer-default", ownerName: p.name },
                  () => run(devices, () => ports.devices.printerQueue(p.name, "set-default"), refresh)));
              }
              let armed = false;
              row.push(rowButton("ownerSystem.printerRemove", { ownerAction: "printer-remove", ownerName: p.name },
                (b) => {
                  if (!armed) { armed = true; b.textContent = t("ownerSystem.printerRemoveConfirm"); return; }
                  return run(devices, () => ports.devices.printerQueue(p.name, "remove"), refresh);
                }));
            }
            return row;
          }),
          ...(r?.printers?.guidance ? [r.printers.guidance] : []),
          ...scanners.map((s) => `${s.model ?? s.id}`),
          ...(r?.scanners?.guidance && !scanners.length ? [r.scanners.guidance] : []),
          ...disks.map((d) => `${d.device} · ${fmtBytes(d.sizeBytes)}${d.model ? ` · ${d.model}` : ""}${d.isBootDisk ? " · boot" : ""}`),
        ]);
      };
      button(devices.actions, "ownerSystem.refresh", { ownerAction: "devices-refresh" }, () => run(devices, () => ports.devices.read(), show));
      if (typeof ports.devices.printerJobs === "function") {
        const showJobs = () => run(devices, () => ports.devices.printerJobs(), (r) => {
          const jobs = r?.jobs ?? [];
          devices.status.textContent = jobs.length ? "" : t("ownerSystem.printerJobsEmpty");
          items(devices, jobs.map((job) => {
            const row = [span(`${job.id} ${job.detail ?? ""}`.trim())];
            if (typeof ports.devices.holdPrintJob === "function") {
              row.push(rowButton("ownerSystem.printerHold", { ownerAction: "printer-hold", ownerId: job.id },
                () => run(devices, () => ports.devices.holdPrintJob(job.id, true), showJobs)));
              row.push(rowButton("ownerSystem.printerRelease", { ownerAction: "printer-release", ownerId: job.id },
                () => run(devices, () => ports.devices.holdPrintJob(job.id, false), showJobs)));
            }
            if (typeof ports.devices.cancelPrintJob === "function") {
              row.push(rowButton("ownerSystem.printerCancel", { ownerAction: "printer-cancel", ownerId: job.id },
                () => run(devices, () => ports.devices.cancelPrintJob(job.id), showJobs)));
            }
            return row;
          }));
        });
        button(devices.actions, "ownerSystem.printerQueue", { ownerAction: "printer-queue" }, showJobs);
      }
      const printField = input(devices.actions, "ownerSystem.printPlaceholder", { ownerInput: "print-text" });
      button(devices.actions, "ownerSystem.print", { ownerAction: "print" }, () =>
        run(devices, () => ports.devices.printText(printField.value), () => { devices.status.textContent = t("ownerSystem.done"); }));
      if (typeof ports.devices.scanDocument === "function") {
        button(devices.actions, "ownerSystem.scan", { ownerAction: "scan" }, () =>
          run(devices, () => ports.devices.scanDocument(), (r) => {
            devices.status.textContent = r?.path ?? t("ownerSystem.done");
          }));
      }
      const planField = input(devices.actions, "ownerSystem.installerPlaceholder", { ownerInput: "installer-device" });
      button(devices.actions, "ownerSystem.installerPlan", { ownerAction: "installer-plan" }, () =>
        run(devices, () => ports.devices.installerPlan(planField.value.trim()), (r) => {
          devices.status.textContent = r?.warning ?? t("ownerSystem.done");
          items(devices, r?.steps ?? []);
        }));
      void run(devices, () => ports.devices.read(), show);
    }

    const disk = card("disk", "ownerSystem.disk");
    if (!ports?.disk) unavailable(disk);
    else {
      const show = (r) => {
        disk.status.textContent = t("ownerSystem.diskSummary", {
          percent: r?.filesystem?.percentUsed ?? "?", cache: fmtBytes(r?.cache?.cleanableBytes),
        });
        items(disk, (r?.areas ?? []).slice(0, 8).map((a) => `${a.name} · ${fmtBytes(a.bytes)}`));
      };
      button(disk.actions, "ownerSystem.refresh", { ownerAction: "disk-refresh" }, () => run(disk, () => ports.disk.usage(), show));
      button(disk.actions, "ownerSystem.diskDryRun", { ownerAction: "disk-dry-run" }, () =>
        run(disk, () => ports.disk.cleanCaches(true), (r) => {
          disk.status.textContent = t("ownerSystem.diskSummary", { percent: "?", cache: fmtBytes(r?.bytesWouldFree) });
        }));
      button(disk.actions, "ownerSystem.diskClean", { ownerAction: "disk-clean" }, () =>
        run(disk, () => ports.disk.cleanCaches(false), () => run(disk, () => ports.disk.usage(), show)));
      void run(disk, () => ports.disk.usage(), show);
    }

    const power = card("power-capabilities", "ownerSystem.powerCap");
    if (typeof ports?.powerCapabilities !== "function") unavailable(power);
    else {
      const cap = (c) => (c?.available ? t("ownerSystem.available") : t("ownerSystem.notAvailable", { reason: c?.reason ?? "?" }));
      const show = (r) => {
        power.status.textContent = t("ownerSystem.powerCapSummary", { suspend: cap(r?.suspend), hibernate: cap(r?.hibernate) });
      };
      button(power.actions, "ownerSystem.refresh", { ownerAction: "power-cap-refresh" }, () => run(power, () => ports.powerCapabilities(), show));
      void run(power, () => ports.powerCapabilities(), show);
    }

    const brightness = card("brightness", "ownerSystem.brightness");
    if (!ports?.devices?.setBrightness) unavailable(brightness);
    else {
      const slider = (entry, labelId) => {
        const row = documentObject.createElement("label");
        const name = span(t(labelId));
        const inputEl = documentObject.createElement("input");
        inputEl.type = "range";
        inputEl.min = entry.kind === "display" ? "5" : "0";
        inputEl.max = "100";
        inputEl.step = "1";
        inputEl.value = String(entry.percent);
        inputEl.dataset.ownerInput = `brightness-${entry.kind}`;
        inputEl.setAttribute("aria-label", t(labelId));
        const value = span(t("ownerSystem.brightnessValue", { percent: entry.percent }));
        const handler = () => {
          value.textContent = t("ownerSystem.brightnessValue", { percent: inputEl.value });
          void run(brightness, () => ports.devices.setBrightness(entry.kind, Number(inputEl.value), entry.name),
            (r) => { inputEl.value = String(r.percent); value.textContent = t("ownerSystem.brightnessValue", { percent: r.percent }); });
        };
        inputEl.addEventListener("change", handler);
        cleanups.push(() => inputEl.removeEventListener("change", handler));
        row.append(name, inputEl, value);
        return row;
      };
      const show = (r) => {
        const b = r?.brightness ?? {};
        const displays = b.displays ?? [];
        const keyboards = b.keyboards ?? [];
        brightness.status.textContent = (displays.length || keyboards.length)
          ? "" : t("ownerSystem.brightnessUnavailable");
        brightness.list.replaceChildren(
          ...displays.slice(0, 1).map((e) => { const li = documentObject.createElement("li"); li.append(slider(e, "ownerSystem.brightnessDisplay")); return li; }),
          ...keyboards.slice(0, 1).map((e) => { const li = documentObject.createElement("li"); li.append(slider(e, "ownerSystem.brightnessKeyboard")); return li; }),
        );
      };
      button(brightness.actions, "ownerSystem.refresh", { ownerAction: "brightness-refresh" },
        () => run(brightness, () => ports.devices.read(), show));
      void run(brightness, () => ports.devices.read(), show);
    }

    const backup = card("backup", "ownerSystem.backup");
    if (!ports?.backup) unavailable(backup);
    else {
      button(backup.actions, "ownerSystem.backupExport", { ownerAction: "backup-export" }, () =>
        run(backup, () => ports.backup.export(), (r) => {
          backup.status.textContent = r?.archive ?? r?.path ?? t("ownerSystem.done");
        }));
      const field = input(backup.actions, "ownerSystem.backupPlaceholder", { ownerInput: "backup-archive" });
      button(backup.actions, "ownerSystem.backupInspect", { ownerAction: "backup-inspect" }, () =>
        run(backup, () => ports.backup.inspect(field.value.trim()), (r) => {
          backup.status.textContent = JSON.stringify(r?.manifest ?? r ?? {}).slice(0, 200);
        }));
      // Restore overwrites state: first click arms, second confirms.
      let armed = false;
      const restoreBtn = button(backup.actions, "ownerSystem.backupRestore", { ownerAction: "backup-restore" }, () => {
        if (!armed) {
          armed = true;
          restoreBtn.textContent = t("ownerSystem.backupRestoreConfirm");
          return;
        }
        armed = false;
        restoreBtn.textContent = t("ownerSystem.backupRestore");
        return run(backup, () => ports.backup.restore(field.value.trim()), () => {
          backup.status.textContent = t("ownerSystem.done");
        });
      });
    }

    const secureBoot = card("secure-boot", "ownerSystem.secureBoot");
    if (typeof ports?.secureBoot !== "function") unavailable(secureBoot);
    else {
      const show = (r) => {
        secureBoot.status.textContent = t("ownerSystem.secureBootSummary", { status: r?.status ?? "?" });
      };
      button(secureBoot.actions, "ownerSystem.refresh", { ownerAction: "secure-boot-refresh" }, () => run(secureBoot, () => ports.secureBoot(), show));
      void run(secureBoot, () => ports.secureBoot(), show);
    }

    const localApps = card("local-apps", "ownerSystem.localApps");
    if (!ports?.localApps) unavailable(localApps);
    else {
      const show = (r) => {
        const apps = r?.apps ?? [];
        localApps.status.textContent = apps.length ? "" : t("ownerSystem.localAppsEmpty");
        items(localApps, apps.map((app) => {
          const row = [span(app.name ?? app.id ?? "?")];
          const b = documentObject.createElement("button");
          b.type = "button";
          b.textContent = t("ownerSystem.uninstall");
          b.dataset.ownerAction = "local-app-uninstall";
          b.dataset.ownerId = app.id;
          const handler = () => void run(localApps, () => ports.localApps.uninstall(app.id),
            () => run(localApps, () => ports.localApps.list(), show));
          b.addEventListener("click", handler);
          cleanups.push(() => b.removeEventListener("click", handler));
          row.push(b);
          return row;
        }));
      };
      button(localApps.actions, "ownerSystem.refresh", { ownerAction: "local-apps-refresh" }, () => run(localApps, () => ports.localApps.list(), show));
      void run(localApps, () => ports.localApps.list(), show);
    }

    const accounts = card("local-accounts", "ownerSystem.accounts");
    if (!ports?.localAccounts) unavailable(accounts);
    else {
      const pin = input(accounts.actions, "ownerSystem.accountPin", { ownerInput: "account-pin" }, "password");
      const show = (r) => {
        const list = r?.accounts ?? [];
        accounts.status.textContent = "";
        items(accounts, list.map((account) => {
          const row = [span(`${account.displayName}${account.isActive ? ` · ${t("ownerSystem.accountActive")}` : ""}`)];
          for (const [action, label, call] of [
            ["account-switch", "ownerSystem.accountSwitch", () => ports.localAccounts.switch(account.id, pin.value)],
            ["account-remove", "ownerSystem.accountRemove", () => ports.localAccounts.remove(account.id, pin.value)],
          ]) {
            const b = documentObject.createElement("button");
            b.type = "button";
            b.textContent = t(label);
            b.dataset.ownerAction = action;
            b.dataset.ownerId = account.id;
            const handler = () => void run(accounts, call, show);
            b.addEventListener("click", handler);
            cleanups.push(() => b.removeEventListener("click", handler));
            row.push(b);
          }
          return row;
        }));
      };
      const name = input(accounts.actions, "ownerSystem.accountName", { ownerInput: "account-name" });
      button(accounts.actions, "ownerSystem.accountCreate", { ownerAction: "account-create" }, () =>
        run(accounts, () => ports.localAccounts.create(name.value.trim(), pin.value), show));
      button(accounts.actions, "ownerSystem.refresh", { ownerAction: "accounts-refresh" }, () => run(accounts, () => ports.localAccounts.list(), show));
      void run(accounts, () => ports.localAccounts.list(), show);
    }

    const routines = card("routines", "ownerSystem.routines");
    if (!ports?.routines) unavailable(routines);
    else {
      // Toggle state lives with the card, not in a render closure: each
      // click flips the latest intended state and the upserts for one
      // routine run in click order. Reading `enabled` from the rendered
      // row made a fast second click (OSK/touch double-tap) re-send the
      // same value — two clicks on a toggle must cancel out — and two
      // writes racing to the threaded host could land in either order.
      let lastRoutines = [];
      const toggleState = new Map();
      const toggleEntry = (routine) => {
        let entry = toggleState.get(routine.id);
        if (!entry) {
          entry = { enabled: routine.enabled !== false, pending: 0, chain: Promise.resolve() };
          toggleState.set(routine.id, entry);
        }
        return entry;
      };
      const show = (r) => {
        const list = r?.routines ?? [];
        lastRoutines = list;
        // Server truth re-seeds the intended state only while no toggle
        // for that routine is in flight; a refresh must not clobber a
        // click the host has not answered yet.
        for (const routine of list) {
          const entry = toggleEntry(routine);
          if (!entry.pending) entry.enabled = routine.enabled !== false;
        }
        routines.status.textContent = list.length ? "" : t("ownerSystem.routinesEmpty");
        items(routines, list.map((routine) => {
          // The host records last_run_date/last_result on every run; surface
          // them instead of leaving the owner blind to failures.
          let label = `${routine.name ?? routine.id} · ${routine.time ?? ""}`;
          if (routine.enabled === false) label += ` · ${t("ownerSystem.routinePaused")}`;
          if (routine.last_result) {
            label += ` · ${routine.last_result.ok
              ? t("ownerSystem.routineLastOk", { date: routine.last_run_date ?? "" })
              : t("ownerSystem.routineLastFailed", { reason: routine.last_result.reason ?? "?" })}`;
          }
          const row = [span(label)];
          const toggle = documentObject.createElement("button");
          toggle.type = "button";
          toggle.textContent = t(routine.enabled === false ? "ownerSystem.routineResume" : "ownerSystem.routinePause");
          toggle.dataset.ownerAction = "routine-toggle";
          toggle.dataset.ownerId = routine.id;
          const toggleHandler = () => {
            const entry = toggleEntry(routine);
            entry.enabled = !entry.enabled;
            const target = entry.enabled;
            entry.pending += 1;
            entry.chain = entry.chain.then(async () => {
              let landed = false;
              await run(routines,
                () => ports.routines.upsert({ ...routine, enabled: target }),
                () => { landed = true; return run(routines, () => ports.routines.list(), show); });
              // A failed write never happened: roll the intended state
              // back unless a later click already superseded this one.
              if (!landed && entry.enabled === target) entry.enabled = !target;
              entry.pending -= 1;
            });
          };
          toggle.addEventListener("click", toggleHandler);
          cleanups.push(() => toggle.removeEventListener("click", toggleHandler));
          row.push(toggle);
          const b = documentObject.createElement("button");
          b.type = "button";
          b.textContent = t("ownerSystem.accountRemove");
          b.dataset.ownerAction = "routine-remove";
          b.dataset.ownerId = routine.id;
          const handler = () => void run(routines, () => ports.routines.remove(routine.id),
            () => run(routines, () => ports.routines.list(), show));
          b.addEventListener("click", handler);
          cleanups.push(() => b.removeEventListener("click", handler));
          row.push(b);
          return row;
        }));
      };
      const name = input(routines.actions, "ownerSystem.routineName", { ownerInput: "routine-name" });
      const time = input(routines.actions, "ownerSystem.routineName", { ownerInput: "routine-time" }, "time");
      const text = input(routines.actions, "ownerSystem.routineText", { ownerInput: "routine-text" });
      button(routines.actions, "ownerSystem.routineAdd", { ownerAction: "routine-add" }, () => {
        // A spoken routine with no text is a dead entry the host accepts;
        // refuse here by name instead of creating it.
        if (!text.value.trim()) {
          routines.status.textContent = t("ownerSystem.routineTextRequired");
          return;
        }
        return run(routines, () => ports.routines.upsert({
          id: `routine-${Date.now().toString(36)}`,
          name: name.value.trim() || text.value.trim(),
          enabled: true,
          time: time.value || "08:00",
          days: null,
          action: { type: "speak", text: text.value.trim() },
        }), () => run(routines, () => ports.routines.list(), show));
      });
      button(routines.actions, "ownerSystem.routineRunDue", { ownerAction: "routine-run-due" }, () =>
        run(routines, () => ports.routines.runDue(), (result) => {
          const ran = result?.ran ?? [];
          const failed = ran.filter((entry) => entry?.result && entry.result.ok === false).length;
          const summary = ran.length
            ? t("ownerSystem.routineRunSummary", { ran: ran.length, failed })
            : t("ownerSystem.routineRanNone");
          // Refresh the list (fresh last_result), then restore the summary:
          // show() clears the status line, so set it after the refresh.
          void run(routines, () => ports.routines.list(), (r) => {
            show(r);
            routines.status.textContent = summary;
          });
        }));
      // The host keeps an audit history of every run (action "history");
      // without this wiring it was readable only over the API, never on
      // screen. The button toggles between the history and the routine
      // list. No history method on the port (older host) = no button,
      // never a faked history.
      if (typeof ports.routines.history === "function") {
        let showingHistory = false;
        const showHistory = (r) => {
          const entries = [...(r?.entries ?? [])].reverse();
          const names = new Map(lastRoutines.map((routine) => [routine.id, routine.name ?? routine.id]));
          routines.status.textContent = entries.length
            ? t("ownerSystem.routineHistoryCount", { count: entries.length })
            : t("ownerSystem.routineHistoryEmpty");
          items(routines, entries.map((entry) => {
            const result = entry?.result ?? {};
            const verdict = result.ok
              ? t("ownerSystem.routineHistoryOk")
              : t("ownerSystem.routineHistoryFailed", {
                reason: result.reason ?? (result.exit != null ? `exit ${result.exit}` : "?"),
              });
            return `${entry?.at ?? entry?.date ?? ""} \u00b7 ${names.get(entry?.id) ?? entry?.id ?? "?"} \u00b7 ${verdict}`;
          }));
        };
        const historyButton = button(routines.actions, "ownerSystem.routineHistory", { ownerAction: "routine-history" }, () => {
          if (showingHistory) {
            showingHistory = false;
            historyButton.textContent = t("ownerSystem.routineHistory");
            return run(routines, () => ports.routines.list(), show);
          }
          showingHistory = true;
          historyButton.textContent = t("ownerSystem.routineHistoryBack");
          return run(routines, () => ports.routines.history(), showHistory);
        });
      }
      void run(routines, () => ports.routines.list(), show);
    }
  }

  return Object.freeze({
    element: section,
    destroy() {
      destroyed = true;
      for (const cleanup of cleanups) cleanup();
      if (container.contains?.(section)) container.replaceChildren();
    },
  });
}
