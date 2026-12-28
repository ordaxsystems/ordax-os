import assert from "node:assert/strict";
import test from "node:test";

import { createLocaleProfile } from "../system/contracts/locale-profile.mjs";
import {
  createHomeContinuationPresentation,
  mountHomeContinuation,
} from "../system/surface/ui/home-continuation.mjs";
import { createHomePendingPresentation } from "../system/surface/ui/home-pending.mjs";

function projects(overrides = {}) {
  return {
    persistence: "device",
    projects: [
      {
        id: "project-1",
        name: "OrdaX",
        path: "/Documentos/OrdaX",
        createdAt: 100,
        lastOpenedAt: 300,
      },
      {
        id: "project-2",
        name: "Modelos 3D",
        path: "/Documentos/Modelos",
        createdAt: 100,
        lastOpenedAt: 500,
      },
      {
        id: "project-3",
        name: "Arquivo antigo",
        path: "/Documentos/Antigo",
        createdAt: 50,
        lastOpenedAt: 200,
      },
    ],
    ...overrides,
  };
}

function recentFiles(overrides = {}) {
  return {
    persistence: "device",
    entries: [
      {
        path: "/Documentos/OrdaX/notas.md",
        name: "notas.md",
        openedAt: 700,
      },
      {
        path: "/Downloads/referencia.txt",
        name: "referencia.txt",
        openedAt: 600,
      },
      {
        path: "/Imagens/antiga.png",
        name: "antiga.png",
        openedAt: 100,
      },
    ],
    ...overrides,
  };
}

function notifications(overrides = {}) {
  return {
    persistence: "device",
    policyPersistence: "device",
    doNotDisturb: false,
    disabledSources: [],
    entries: [
      {
        id: "notification-2",
        sourceId: "system-updates",
        level: "warning",
        title: "Atualização requer atenção",
        message: "Uma atualização aguarda ação local.",
        destination: null,
        createdAt: 200,
        read: false,
      },
      {
        id: "notification-1",
        sourceId: "system-updates",
        level: "success",
        title: "Atualização aplicada",
        message: "A atualização anterior foi aplicada.",
        destination: null,
        createdAt: 100,
        read: true,
      },
    ],
    ...overrides,
  };
}

function syncRuntime(overrides = {}) {
  return {
    transport: "host-required",
    accountContinuity: "not-active",
    pendingMutationCount: 1,
    queuePersistence: "device",
    trackedDataClasses: ["appearance"],
    ...overrides,
  };
}

test("Home continuation presents projects and recent files by real activity without inventing file open support", () => {
  const presentation = createHomeContinuationPresentation({
    projects: projects(),
    recentFiles: recentFiles(),
  });

  assert.equal(presentation.visible, true);
  assert.equal(presentation.items.length, 4);
  assert.deepEqual(
    presentation.items.map((item) => [item.kind, item.title, item.target]),
    [
      ["recent-file", "notas.md", "/Documentos/OrdaX"],
      ["recent-file", "referencia.txt", "/Downloads"],
      ["project", "Modelos 3D", "/Documentos/Modelos"],
      ["project", "OrdaX", "/Documentos/OrdaX"],
    ],
  );
  assert.equal(presentation.items[0].actionMessageId, "home.continuation.recentAction");
  assert.deepEqual(presentation.items[0].actionParams, { name: "notas.md" });
  assert.ok(Object.isFrozen(presentation));
  assert.ok(Object.isFrozen(presentation.items));
});

test("Home continuation stays absent on first use instead of rendering an empty dashboard card", () => {
  const presentation = createHomeContinuationPresentation({
    projects: { persistence: "device", projects: [] },
    recentFiles: { persistence: "device", entries: [] },
  });

  assert.deepEqual(presentation, {
    visible: false,
    items: [],
  });
});

test("session-only sources remain explicit in Home metadata", () => {
  const presentation = createHomeContinuationPresentation({
    projects: projects({ persistence: "session" }),
    recentFiles: recentFiles({ persistence: "session" }),
  });

  for (const item of presentation.items) {
    assert.equal(item.persistence, "session");
  }
});

test("Home continuation validates owner snapshots instead of accepting malformed context", () => {
  assert.throws(
    () => createHomeContinuationPresentation({
      projects: { persistence: "device", projects: [{ id: "bad" }] },
    }),
    TypeError,
  );
  assert.throws(
    () => createHomeContinuationPresentation({
      recentFiles: {
        persistence: "device",
        entries: [{ path: "/x.txt", name: "wrong.txt", openedAt: 1 }],
      },
    }),
    TypeError,
  );
});

test("Home pending summary aggregates only real unread notifications and queued local sync mutations", () => {
  const presentation = createHomePendingPresentation({
    notifications: notifications(),
    syncRuntime: syncRuntime({ accountContinuity: "active" }),
  });

  assert.equal(presentation.visible, true);
  assert.deepEqual(
    presentation.items.map((item) => [item.kind, item.titleMessageId, item.actionKind, item.appId, item.target]),
    [
      ["notifications", "home.pending.notifications.title.one", "quick-panel", null, null],
      ["sync", "home.pending.sync.title.one", "app", "account", "sync"],
    ],
  );
  assert.equal(presentation.items[0].panel, "notifications");
  assert.ok(presentation.items[1].detailMessageIds.includes("home.pending.sync.transport.unavailable"));
  assert.ok(Object.isFrozen(presentation));
  assert.ok(Object.isFrozen(presentation.items));
});

test("Home pending summary disappears when there is no real attention state", () => {
  const presentation = createHomePendingPresentation({
    notifications: notifications({ entries: [] }),
    syncRuntime: syncRuntime({ pendingMutationCount: 0 }),
  });

  assert.deepEqual(presentation, {
    visible: false,
    items: [],
  });
});

test("Home pending summary is explicit about muted attention and session-only queues", () => {
  const presentation = createHomePendingPresentation({
    notifications: notifications({
      persistence: "session",
      doNotDisturb: true,
    }),
    syncRuntime: syncRuntime({ queuePersistence: "session", accountContinuity: "active" }),
  });
  assert.equal(createHomePendingPresentation({ syncRuntime: syncRuntime() }).visible, false, "no account, nothing pending");

  assert.ok(presentation.items[0].detailMessageIds.includes("home.pending.notifications.detail.dnd"));
  assert.ok(presentation.items[0].detailMessageIds.includes("home.pending.notifications.detail.session"));
  assert.ok(presentation.items[1].detailMessageIds.includes("home.pending.sync.account.active"));
  assert.ok(presentation.items[1].detailMessageIds.includes("home.pending.sync.queue.session"));
});

test("Home pending summary validates canonical owner snapshots", () => {
  assert.throws(
    () => createHomePendingPresentation({
      notifications: { persistence: "device", entries: [] },
    }),
    TypeError,
  );
  assert.throws(
    () => createHomePendingPresentation({
      syncRuntime: syncRuntime({ pendingMutationCount: -1 }),
    }),
    TypeError,
  );
});

// Minimal DOM that enforces the real insertBefore contract: the anchor
// must be a direct child, otherwise it throws NotFoundError exactly like
// a browser. The panel mirrors the canonical shell template, where the
// running-windows section is nested inside the aside and only the space
// section is a direct child.
class FakeElement {
  constructor(tag, ownerDocument) {
    this.tagName = tag.toUpperCase();
    this.ownerDocument = ownerDocument;
    this.children = [];
    this.parentNode = null;
    this.dataset = {};
    this.className = "";
    this.id = "";
    this.type = "";
    this.textContent = "";
    this.attributes = {};
  }

  setAttribute(name, value) {
    this.attributes[name] = value;
    if (name.startsWith("data-")) {
      const key = name.slice(5).replace(/-([a-z])/g, (_, letter) => letter.toUpperCase());
      this.dataset[key] = value;
    }
  }

  append(...nodes) {
    for (const node of nodes) this.insertBefore(node, null);
  }

  insertBefore(node, anchor) {
    if (anchor !== null && anchor.parentNode !== this) {
      const error = new Error("The child can not be found in the parent.");
      error.name = "NotFoundError";
      throw error;
    }
    node.remove();
    const index = anchor === null ? this.children.length : this.children.indexOf(anchor);
    this.children.splice(index, 0, node);
    node.parentNode = this;
    return node;
  }

  replaceWith(node) {
    if (!this.parentNode) return;
    this.parentNode.insertBefore(node, this);
    this.remove();
  }

  remove() {
    if (!this.parentNode) return;
    const siblings = this.parentNode.children;
    siblings.splice(siblings.indexOf(this), 1);
    this.parentNode = null;
  }

  contains(node) {
    return node === this || this.children.some((child) => child.contains(node));
  }

  matches(selector) {
    if (selector.startsWith(".")) {
      return this.className.split(/\s+/).includes(selector.slice(1));
    }
    const attribute = selector.match(/^\[([a-z-]+)(?:='([^']*)')?\]$/);
    if (attribute) {
      const [, name, value] = attribute;
      const key = name.startsWith("data-")
        ? name.slice(5).replace(/-([a-z])/g, (_, letter) => letter.toUpperCase())
        : null;
      const actual = key === null ? this.attributes[name] : this.dataset[key];
      return value === undefined ? actual !== undefined : actual === value;
    }
    return false;
  }

  querySelectorAll(selector) {
    const found = [];
    for (const child of this.children) {
      if (child.matches(selector)) found.push(child);
      found.push(...child.querySelectorAll(selector));
    }
    return found;
  }

  querySelector(selector) {
    return this.querySelectorAll(selector)[0] ?? null;
  }
}

function fakeHomeShell() {
  const documentObject = {
    activeElement: null,
    createElement: (tag) => new FakeElement(tag, documentObject),
  };
  const root = new FakeElement("div", documentObject);
  const panel = new FakeElement("div", documentObject);
  panel.className = "ordax-home-panel";
  const aside = new FakeElement("aside", documentObject);
  aside.className = "ordax-home-aside";
  const running = new FakeElement("section", documentObject);
  running.className = "ordax-home-running";
  running.dataset.homeRunningWindows = "";
  aside.append(running);
  const space = new FakeElement("section", documentObject);
  space.className = "ordax-space";
  panel.append(aside, space);
  root.append(panel);
  return { root, panel, aside, running, space };
}

function fakeLifecycle() {
  return {
    schema: "ordax.surface-render-lifecycle/5",
    localization: {
      schema: "ordax.localization/2",
      getLocale: () => "pt-BR",
      getProfile: () => createLocaleProfile("pt-BR"),
      translate: (id) => id,
      subscribe: () => () => {},
    },
    subscribeRender: () => () => {},
    getAppTarget: () => null,
    setAppTarget() {},
  };
}

test("Home continuation mounts as a direct panel child when the shell nests running windows in the aside", () => {
  const { root, panel, space } = fakeHomeShell();
  let projectListener = null;
  let snapshot = projects();
  const mounted = mountHomeContinuation(root, {
    projects: {
      schema: "ordax.project-catalog/1",
      getSnapshot: () => snapshot,
      subscribe(listener) { projectListener = listener; return () => {}; },
    },
    recentFiles: {
      schema: "ordax.recent-files/1",
      getSnapshot: () => ({ persistence: "device", entries: [] }),
      subscribe: () => () => {},
      recordOpened() {}, remove() {}, clear() {}, relocate() {},
    },
    surfaceLifecycle: fakeLifecycle(),
  });

  const section = panel.children.find((child) => child.dataset.homeContinuation !== undefined);
  assert.ok(section, "continuation section is mounted");
  assert.equal(section.parentNode, panel);
  assert.ok(panel.children.indexOf(section) < panel.children.indexOf(space));
  const item = section.querySelectorAll("[data-home-continuation-key]")[0];
  assert.equal(item.dataset.launchApp, "files");
  assert.equal(item.dataset.appTarget, "/Documentos/Modelos");

  // A repaint after the panel dropped the section re-inserts it instead
  // of replacing a detached node into nowhere.
  section.remove();
  snapshot = projects({
    projects: [{
      id: "project-9", name: "Novo", path: "/Documentos/Novo",
      createdAt: 100, lastOpenedAt: 900,
    }],
  });
  projectListener();
  const repainted = panel.children.find((child) => child.dataset.homeContinuation !== undefined);
  assert.ok(repainted, "continuation section is re-inserted after removal");
  assert.equal(
    repainted.querySelectorAll("[data-home-continuation-key]")[0].dataset.appTarget,
    "/Documentos/Novo",
  );

  mounted.dispose();
  assert.equal(
    panel.children.some((child) => child.dataset.homeContinuation !== undefined),
    false,
  );
});
