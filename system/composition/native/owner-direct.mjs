import { IDENTITY_SESSION_SCHEMA } from "../../contracts/identity-session.mjs";
import {
  SPACES_PORT_SCHEMA,
  SPACES_SNAPSHOT_SCHEMA,
  validateSpacesSnapshot,
} from "../../contracts/spaces.mjs";
import { classifyLocalInstallSource } from "../../services/apps/verified-external-app-catalog.mjs";
import { createNativeVoiceConversation } from "../../adapters/native/voice-conversation.mjs";

// Owner-direct composition wiring (sem barreiras): the owner's stick is a
// direct tool. Local Memory/sync, Spaces and Store install must never wait
// for an account session or a server entitlement decision.
//
// Subject source, in order:
// 1. `ownerSubjectId` published by the native host session endpoint
//    (derived host-side from the seeded stick key hash; never the raw key).
// 2. A stable locally persisted subject for this device profile.
// The native composition only runs on the owner's own machine (USB stick,
// native disk or desktop host), so owner-direct is never gated on product
// mode, a seeded key, or the session endpoint answering: a host hiccup
// must not resurrect the account/entitlement wall for local Memory,
// Spaces and Store install. A real signed-in account still wins wherever
// account data is involved (see createOwnerIdentitySession).

export const OWNER_DIRECT_SCHEMA = "ordax.native-owner-direct/1";
const SESSION_ENDPOINT = "/__ordax/native/session";
const LOCAL_INSTALL_ENDPOINT = "/__ordax/native/store-local-install";
const SUBJECT_STORAGE_KEY = "ordax.owner-subject-id.v1";
export const OWNER_LOCAL_SPACE_ID = "owner-local-personal";

function boundedSubject(value) {
  return typeof value === "string"
    && value.trim().length > 0
    && value.length <= 160
    && !value.includes("\0")
    ? value.trim()
    : null;
}

function persistedLocalSubject(windowRef) {
  try {
    const storage = windowRef?.localStorage;
    if (!storage) return null;
    const existing = boundedSubject(storage.getItem(SUBJECT_STORAGE_KEY));
    if (existing) return existing;
    const uuid = windowRef.crypto?.randomUUID?.()
      ?? `${Date.now().toString(36)}-${Math.random().toString(36).slice(2, 12)}`;
    const subject = `owner-local-${uuid}`;
    storage.setItem(SUBJECT_STORAGE_KEY, subject);
    return subject;
  } catch {
    // Storage unavailable (private profile, quota): a stable device-local
    // subject still partitions local data durably across boots instead of
    // disabling owner-direct entirely.
    return "owner-local-device";
  }
}

export async function resolveOwnerDirectIdentity(windowRef = globalThis.window) {
  let session = null;
  if (windowRef && typeof windowRef.fetch === "function") {
    try {
      const response = await windowRef.fetch(SESSION_ENDPOINT, {
        cache: "no-store",
        credentials: "same-origin",
      });
      if (response?.ok) session = await response.json();
    } catch { /* host hiccup: fall through to the device-local subject */ }
  }
  const hostSubject = boundedSubject(session?.ownerSubjectId);
  if (hostSubject) {
    return Object.freeze({
      schema: OWNER_DIRECT_SCHEMA,
      ownerDirect: true,
      ownerSubjectId: hostSubject,
      source: "host-key-hash",
    });
  }
  return Object.freeze({
    schema: OWNER_DIRECT_SCHEMA,
    ownerDirect: true,
    ownerSubjectId: persistedLocalSubject(windowRef),
    source: "device-local",
  });
}

// Identity view for local-only consumers (Space selection/experience):
// a real signed-in account always wins; signed-out on the owner's stick
// presents the owner subject so local Spaces work without an account.
// Account actions keep using the real identity session, never this view.
export function createOwnerIdentitySession(identitySession, ownerSubjectId) {
  const subject = boundedSubject(ownerSubjectId);
  if (!subject) return identitySession;
  const present = (snapshot) => (snapshot?.state === "signed-in"
    ? snapshot
    : Object.freeze({
      state: "signed-in",
      subjectId: subject,
      displayName: "Dono",
    }));
  return Object.freeze({
    schema: IDENTITY_SESSION_SCHEMA,
    getSnapshot: () => present(identitySession.getSnapshot()),
    subscribe(listener) {
      listener(present(identitySession.getSnapshot()));
      return identitySession.subscribe((snapshot) => listener(present(snapshot)));
    },
  });
}

// Spaces catalog with a local fallback: account Spaces when the account
// catalog is ready; otherwise one local personal Space owned by the owner
// subject plus the ones made on this computer, so create/select/use never
// require sign-in on the stick.
export function createOwnerSpacesCatalog(accountSpaces, ownerSubjectId, localSpaces = null) {
  const subject = boundedSubject(ownerSubjectId);
  if (!subject) return accountSpaces;
  const localSnapshot = () => validateSpacesSnapshot({
    schema: SPACES_SNAPSHOT_SCHEMA,
    state: "ready",
    spaces: [{
      schema: SPACES_PORT_SCHEMA,
      id: OWNER_LOCAL_SPACE_ID,
      name: "Pessoal",
      kind: "personal",
      state: "active",
      ownerId: subject,
      profilePack: null,
    }, ...(localSpaces?.list() ?? []).map((space) => ({
      schema: SPACES_PORT_SCHEMA,
      id: space.id,
      name: space.name,
      kind: "personal",
      state: "active",
      ownerId: subject,
      profilePack: null,
    }))],
  });
  const present = (snapshot) => (snapshot?.state === "ready" && snapshot.spaces.length > 0
    ? snapshot
    : localSnapshot());
  return Object.freeze({
    schema: SPACES_PORT_SCHEMA,
    // True while only the local fallback Space is visible; composition
    // must still refresh the account catalog after sign-in.
    get ownerLocalFallback() {
      const snapshot = accountSpaces.getSnapshot();
      return !(snapshot?.state === "ready" && snapshot.spaces.length > 0);
    },
    getSnapshot: () => present(accountSpaces.getSnapshot()),
    subscribe(listener) {
      listener(present(accountSpaces.getSnapshot()));
      const releases = [
        accountSpaces.subscribe((snapshot) => listener(present(snapshot))),
        localSpaces?.subscribe(() => listener(present(accountSpaces.getSnapshot()))),
      ];
      return () => { for (const release of releases) release?.(); };
    },
    async refresh() {
      try {
        return present(await accountSpaces.refresh());
      } catch {
        return localSnapshot();
      }
    },
    reset() {
      accountSpaces.reset?.();
    },
    dispose() {
      accountSpaces.dispose?.();
    },
  });
}

// Store owner-local install port: checkout app, local path or local URL,
// always with the unverified warning acknowledged by the UI. The host owns
// the actual install; a missing host endpoint fails honestly, never fakes
// an installed state.
export function createOwnerLocalInstallPort(windowRef = globalThis.window) {
  if (!windowRef || typeof windowRef.fetch !== "function") return null;
  return Object.freeze({
    async install(request) {
      const classified = classifyLocalInstallSource(request?.source);
      const response = await windowRef.fetch(LOCAL_INSTALL_ENDPOINT, {
        method: "POST",
        cache: "no-store",
        credentials: "same-origin",
        redirect: "error",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          appId: typeof request?.appId === "string" ? request.appId : null,
          source: classified.source,
          kind: classified.kind,
          verified: false,
          warning: classified.warning,
          warningAcknowledged: request?.warningAcknowledged === true,
        }),
      });
      if (!response?.ok) {
        throw new Error(
          `Owner local install unavailable on this host: HTTP ${response?.status ?? "unknown"}`,
        );
      }
      return response.json();
    },
    // Verified/local uninstall and explicit App Data erase are separate
    // owner actions: uninstall keeps the data partition, erase deletes
    // it. Both were unreachable from the Store before this wiring.
    uninstall(request) {
      return ownerJson(windowRef, "/__ordax/native/store-local-uninstall",
        { appId: typeof request?.appId === "string" ? request.appId : null });
    },
    eraseData(request) {
      return ownerJson(windowRef, "/__ordax/native/store-erase-app-data",
        { appId: typeof request?.appId === "string" ? request.appId : null });
    },
  });
}

// Owner-direct system ports: terminal, backup/restore, clipboard, media,
// devtools (git/editor/containers/vm/ssh/sync), Secure Boot status and
// local-app inventory. No account/entitlement gate;
// the loopback host is the authority and fails honestly when unavailable.
async function ownerJson(windowRef, path, body) {
  const response = await windowRef.fetch(path, body === undefined
    ? { cache: "no-store", credentials: "same-origin" }
    : {
      method: "POST", cache: "no-store", credentials: "same-origin",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(body),
    });
  const payload = await response.json().catch(() => null);
  if (!response?.ok) throw new Error(payload?.reason ?? `HTTP ${response?.status ?? "unknown"}`);
  return payload;
}

export function createOwnerSystemPorts(windowRef = globalThis.window) {
  if (!windowRef || typeof windowRef.fetch !== "function") return null;
  // One terminal port per session. The default port (sessionId null)
  // speaks the original single-session protocol byte for byte. A named
  // session (one per terminal tab) adds its id to every payload so the
  // host keeps one cwd per session, and namespaces its command ids so
  // two sessions running at once never collide in the host's process
  // table. close() forgets the session on the host: a closed tab's
  // directory dies with the tab.
  const terminalPort = (sessionId) => Object.freeze({
    run: (command, commandId) => ownerJson(
      windowRef, "/__ordax/native/terminal", sessionId === null
        ? { command, commandId }
        : { command, commandId: `${sessionId}--${commandId}`, session: sessionId }),
    cancel: (commandId) => ownerJson(
      windowRef, "/__ordax/native/terminal", sessionId === null
        ? { action: "cancel", commandId }
        : { action: "cancel", commandId: `${sessionId}--${commandId}`, session: sessionId }),
    // list(path?) names the entries of one directory (relative paths
    // resolve against the terminal session cwd on the host) so Tab
    // completion can offer real file names; it rejects named when
    // the directory does not exist or is not a directory.
    list: (path) => ownerJson(windowRef, "/__ordax/native/terminal", sessionId === null
      ? { action: "list", path }
      : { action: "list", path, session: sessionId }),
    // Consulta sem executar: onde a sessão do terminal está agora
    // (o prompt da UI nasce nesse diretório ao montar/reabrir).
    cwd: () => ownerJson(windowRef, "/__ordax/native/terminal", sessionId === null
      ? { action: "cwd" }
      : { action: "cwd", session: sessionId }),
    close: () => ownerJson(windowRef, "/__ordax/native/terminal", sessionId === null
      ? { action: "close" }
      : { action: "close", session: sessionId }),
  });
  return Object.freeze({
    terminal: terminalPort(null),
    terminalSession: (sessionId) => terminalPort(sessionId),
    backup: Object.freeze({
      list: () => ownerJson(windowRef, "/__ordax/native/owner-backup", { action: "list" }),
      export: () => ownerJson(windowRef, "/__ordax/native/owner-backup", { action: "export" }),
      inspect: (archive) => ownerJson(windowRef, "/__ordax/native/owner-backup", { action: "inspect", archive }),
      restore: (archive) => ownerJson(windowRef, "/__ordax/native/owner-backup", { action: "restore", archive }),
    }),
    clipboard: Object.freeze({
      paste: () => ownerJson(windowRef, "/__ordax/native/clipboard"),
      copy: (text, { sensitive = false } = {}) => ownerJson(windowRef, "/__ordax/native/clipboard", { text, sensitive: sensitive === true }),
      clear: () => ownerJson(windowRef, "/__ordax/native/clipboard", { action: "clear" }),
    }),
    // devtools(action, payload): action is e.g. "git.status",
    // "editor.write", "containers.list", "vm.start", "ssh.keygen" or
    // "sync.apply". Operational failures come back in-band
    // (ok/exitCode/reason, available:false naming the missing tool);
    // only validation/traversal errors reject.
    devtools: (action, payload = {}) => ownerJson(
      windowRef, "/__ordax/native/devtools", { action, payload },
    ),
    secureBoot: () => ownerJson(windowRef, "/__ordax/native/secure-boot"),
    media: Object.freeze({
      inventory: () => ownerJson(windowRef, "/__ordax/native/owner-media"),
      screenshot: (filename) => ownerJson(windowRef, "/__ordax/native/owner-media", { action: "screenshot", filename }),
      recordStart: (filename) => ownerJson(windowRef, "/__ordax/native/owner-media", { action: "record-start", filename }),
      recordStop: () => ownerJson(windowRef, "/__ordax/native/owner-media", { action: "record-stop" }),
      shareStart: (directory) => ownerJson(windowRef, "/__ordax/native/owner-media", { action: "share-start", directory }),
      shareStop: () => ownerJson(windowRef, "/__ordax/native/owner-media", { action: "share-stop" }),
      appUpdates: () => ownerJson(windowRef, "/__ordax/native/owner-media", { action: "app-updates" }),
    }),
    bluetooth: Object.freeze({
      read: () => ownerJson(windowRef, "/__ordax/native/bluetooth"),
      scan: () => ownerJson(windowRef, "/__ordax/native/bluetooth", { action: "scan" }),
      act: (action, address) => ownerJson(windowRef, "/__ordax/native/bluetooth", { action, address }),
      adapter: (setting, enabled) => ownerJson(windowRef, "/__ordax/native/bluetooth", { action: "adapter", setting, enabled }),
    }),
    captivePortal: () => ownerJson(windowRef, "/__ordax/native/captive-portal"),
    // Portas owner que existiam no host sem consumidor UI (auditoria
    // 12/12/2026): dispositivos/impressora/instalador, disco, DNS,
    // WireGuard, contas locais, notificações persistentes, rotinas e
    // capacidades de energia. Mesmo contrato ownerJson: erro nomeado.
    devices: Object.freeze({
      read: () => ownerJson(windowRef, "/__ordax/native/owner-devices"),
      printText: (text, printer = null) => ownerJson(windowRef, "/__ordax/native/owner-printer", { text, printer }),
      printFile: (path, printer = null, copies = 1) => ownerJson(windowRef, "/__ordax/native/owner-printer", { action: "print-file", path, printer, copies }),
      ocrStatus: () => ownerJson(windowRef, "/__ordax/native/owner-ocr", { action: "status" }),
      ocrRecognize: (path, language = null) => ownerJson(windowRef, "/__ordax/native/owner-ocr", { action: "recognize", path, language }),
      installerPlan: (device) => ownerJson(windowRef, "/__ordax/native/owner-installer-plan", { device }),
      setBrightness: (kind, percent, name = null) => ownerJson(windowRef, "/__ordax/native/owner-brightness", { kind, percent, name }),
    }),
    powerCapabilities: () => ownerJson(windowRef, "/__ordax/native/power-capabilities"),
    disk: Object.freeze({
      usage: () => ownerJson(windowRef, "/__ordax/native/owner-disk"),
      cleanCaches: (dryRun = true) => ownerJson(windowRef, "/__ordax/native/owner-disk", { action: "clean-caches", dryRun }),
    }),
    dns: Object.freeze({
      status: () => ownerJson(windowRef, "/__ordax/native/owner-dns"),
      set: (servers) => ownerJson(windowRef, "/__ordax/native/owner-dns", { action: "set", servers }),
      restoreDhcp: () => ownerJson(windowRef, "/__ordax/native/owner-dns", { action: "restore-dhcp" }),
    }),
    proxy: Object.freeze({
      status: () => ownerJson(windowRef, "/__ordax/native/owner-proxy"),
      set: (proxy) => ownerJson(windowRef, "/__ordax/native/owner-proxy", { action: "set", proxy }),
      clear: () => ownerJson(windowRef, "/__ordax/native/owner-proxy", { action: "clear" }),
    }),
    wireguard: Object.freeze({
      status: () => ownerJson(windowRef, "/__ordax/native/owner-wireguard"),
      importConfig: (name, configText, overwrite = false) => ownerJson(windowRef, "/__ordax/native/owner-wireguard", { action: "import", name, configText, overwrite }),
      validate: (configText) => ownerJson(windowRef, "/__ordax/native/owner-wireguard", { action: "validate", configText }),
      up: (name) => ownerJson(windowRef, "/__ordax/native/owner-wireguard", { action: "up", name }),
      down: (name) => ownerJson(windowRef, "/__ordax/native/owner-wireguard", { action: "down", name }),
    }),
    localAccounts: Object.freeze({
      list: () => ownerJson(windowRef, "/__ordax/native/owner-local-accounts"),
      create: (displayName, pin, principalPin = null) => ownerJson(windowRef, "/__ordax/native/owner-local-accounts", { action: "create", displayName, pin, principalPin }),
      switch: (accountId, pin) => ownerJson(windowRef, "/__ordax/native/owner-local-accounts", { action: "switch", accountId, pin }),
      remove: (accountId, pin) => ownerJson(windowRef, "/__ordax/native/owner-local-accounts", { action: "remove", accountId, pin }),
    }),
    notifications: Object.freeze({
      snapshot: () => ownerJson(windowRef, "/__ordax/native/owner-notifications"),
      post: (title, message, destination = null) => ownerJson(windowRef, "/__ordax/native/owner-notifications", { action: "post", title, message, ...(destination ? { destination } : {}) }),
      dismiss: (id) => ownerJson(windowRef, "/__ordax/native/owner-notifications", { action: "dismiss", id }),
      markRead: (id) => ownerJson(windowRef, "/__ordax/native/owner-notifications", { action: "mark-read", id }),
      markAllRead: () => ownerJson(windowRef, "/__ordax/native/owner-notifications", { action: "mark-all-read" }),
      clearRead: () => ownerJson(windowRef, "/__ordax/native/owner-notifications", { action: "clear-read" }),
      clear: () => ownerJson(windowRef, "/__ordax/native/owner-notifications", { action: "clear" }),
    }),
    routines: Object.freeze({
      list: () => ownerJson(windowRef, "/__ordax/native/routines", { action: "list" }),
      upsert: (routine) => ownerJson(windowRef, "/__ordax/native/routines", { action: "upsert", routine }),
      remove: (id) => ownerJson(windowRef, "/__ordax/native/routines", { action: "delete", id }),
      runDue: () => ownerJson(windowRef, "/__ordax/native/routines", { action: "run-due" }),
      history: (limit) => ownerJson(windowRef, "/__ordax/native/routines",
        Number.isInteger(limit) ? { action: "history", limit } : { action: "history" }),
    }),
    voiceConversation: createNativeVoiceConversation(windowRef),
    // Calendário/contatos locais do dono: CRUD + import/export ICS/vCard
    // no state/, sem conta/sync. Lembrete é fail-soft no host.
    calendarContacts: Object.freeze({
      list: () => ownerJson(windowRef, "/__ordax/native/calendar-contacts"),
      createEvent: (event) => ownerJson(windowRef, "/__ordax/native/calendar-contacts", { action: "create-event", event }),
      updateEvent: (id, event) => ownerJson(windowRef, "/__ordax/native/calendar-contacts", { action: "update-event", id, event }),
      deleteEvent: (id) => ownerJson(windowRef, "/__ordax/native/calendar-contacts", { action: "delete-event", id }),
      createContact: (contact) => ownerJson(windowRef, "/__ordax/native/calendar-contacts", { action: "create-contact", contact }),
      updateContact: (id, contact) => ownerJson(windowRef, "/__ordax/native/calendar-contacts", { action: "update-contact", id, contact }),
      deleteContact: (id) => ownerJson(windowRef, "/__ordax/native/calendar-contacts", { action: "delete-contact", id }),
      importIcs: (text) => ownerJson(windowRef, "/__ordax/native/calendar-contacts", { action: "import-ics", text }),
      exportIcs: () => ownerJson(windowRef, "/__ordax/native/calendar-contacts", { action: "export-ics" }),
      importVcard: (text) => ownerJson(windowRef, "/__ordax/native/calendar-contacts", { action: "import-vcard", text }),
      exportVcard: () => ownerJson(windowRef, "/__ordax/native/calendar-contacts", { action: "export-vcard" }),
      reminders: () => ownerJson(windowRef, "/__ordax/native/calendar-contacts", { action: "reminders" }),
      snoozeReminder: (id, minutes, occurrence) => ownerJson(windowRef, "/__ordax/native/calendar-contacts", { action: "snooze-reminder", id, minutes, ...(occurrence ? { occurrence } : {}) }),
    }),
    apps: Object.freeze({
      call: (action, fields = {}) => ownerJson(windowRef, "/__ordax/native/owner-apps", { action, ...fields }),
    }),
    localApps: Object.freeze({
      list: () => ownerJson(windowRef, "/__ordax/native/store-local-apps"),
      uninstall: (appId) => ownerJson(windowRef, "/__ordax/native/store-local-uninstall", { appId }),
    }),
    // Notas/tarefas locais do dono: CRUD + busca + export Markdown no
    // state/, sem conta. O host é a autoridade; erro sobe nomeado.
    notesTasks: Object.freeze({
      list: (query = "", kind = "all") => ownerJson(
        windowRef,
        `/__ordax/native/owner-notes?q=${encodeURIComponent(query)}&kind=${encodeURIComponent(kind)}`,
      ),
      createNote: (title, body) => ownerJson(windowRef, "/__ordax/native/owner-notes", { action: "create-note", title, body }),
      updateNote: (id, fields) => ownerJson(windowRef, "/__ordax/native/owner-notes", { action: "update-note", id, ...fields }),
      deleteNote: (id) => ownerJson(windowRef, "/__ordax/native/owner-notes", { action: "delete-note", id }),
      createTask: (title, due = null, body = "") => ownerJson(windowRef, "/__ordax/native/owner-notes", { action: "create-task", title, due, body }),
      updateTask: (id, fields) => ownerJson(windowRef, "/__ordax/native/owner-notes", { action: "update-task", id, ...fields }),
      deleteTask: (id) => ownerJson(windowRef, "/__ordax/native/owner-notes", { action: "delete-task", id }),
      exportMarkdown: () => ownerJson(windowRef, "/__ordax/native/owner-notes", { action: "export" }),
    }),
  });
}
