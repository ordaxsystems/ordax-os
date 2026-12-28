import { defaultSidebarForPresentation, resolveSidebarMode } from "../workspace/presentation.mjs";
import { validateSurfaceSnapshot } from "../../contracts/surface-host.mjs";
import {
  MAX_WORKSPACE_AREAS,
  MAX_WORKSPACE_COORDINATE,
  MAX_WORKSPACE_WINDOWS,
  validateWorkspaceRecord,
  validateWorkspaceTarget,
} from "../../contracts/workspace-store.mjs";
import { assertAppRuntimeCatalog, defaultAppRuntimeCatalog } from "../../apps/runtime-catalog.mjs";
import {
  recoverPreferenceSnapshot,
  setPreferenceValue,
  setPreferenceValues,
} from "../../services/preferences/catalog.mjs";
import {
  LAST_PRESENTATION_PREFERENCE_ID,
  STARTUP_PRESENTATION_PREFERENCE_ID,
  remembersLastPresentation,
  resolveStartupPresentation,
} from "../../services/preferences/workspace-presentation.mjs";

function freezeWindow(windowState) {
  return Object.freeze({ ...windowState });
}

function freezeArea(area) {
  return Object.freeze({
    ...area,
    windows: Object.freeze(area.windows.map(freezeWindow)),
  });
}

function freezeState(state) {
  // Reuse already-frozen canonical collections. A launcher toggle or network
  // change cannot imply a preference write or rebuild every workspace area.
  // Fresh reducer values are copied and frozen before joining the state.
  return Object.freeze({
    ...state,
    capabilityIds: Object.isFrozen(state.capabilityIds)
      ? state.capabilityIds : Object.freeze([...state.capabilityIds]),
    areas: Object.isFrozen(state.areas)
      ? state.areas : Object.freeze(state.areas.map(freezeArea)),
    preferences: Object.isFrozen(state.preferences)
      ? state.preferences : Object.freeze({ ...state.preferences }),
  });
}

function activeFallback(windows) {
  for (let index = windows.length - 1; index >= 0; index -= 1) {
    if (!windows[index].minimized) return windows[index].id;
  }
  return null;
}

// External-record adoption predicate for the shared workspace/preference
// stores. A record read from the store is an external write only when it
// differs from the last record this instance actually observed in the
// store AND from this instance's current record. A store may not retain
// this instance's save (no owner partition selected yet, a blocked
// partition, volatile-only storage); the next load then returns the
// previously observed record, which is absence of retention, not another
// instance wiping the workspace, and must never be adopted over live
// windows. Likewise a retained save reads back as the current record.
export function externalRecordChanged(observedJson, loadedJson, currentJson) {
  return loadedJson !== observedJson && loadedJson !== currentJson;
}

export function getActiveArea(state) {
  const area = state.areas.find((item) => item.id === state.activeAreaId);
  if (!area) throw new TypeError("Surface state active area is missing");
  return area;
}

/** Native semantic observation for trusted local consumers (MCP, Intelligence).
 * Only the selected area and its visible focused app may be reported.
 * Window IDs, workspace contents and host details never cross this boundary. */
export function getActiveSurfaceAppId(state) {
  const area = getActiveArea(state);
  const active = area.windows.find((item) => item.id === area.activeWindowId);
  return active && !active.minimized ? active.appId : null;
}

export function getActiveWindows(state) {
  return getActiveArea(state).windows;
}

export function getActiveWindowId(state) {
  return getActiveArea(state).activeWindowId;
}

function replaceArea(state, areaId, nextArea, extra = {}) {
  const index = state.areas.findIndex((item) => item.id === areaId);
  if (index < 0) return state;
  const areas = state.areas.map((item, itemIndex) => itemIndex === index ? nextArea : item);
  return freezeState({ ...state, ...extra, areas });
}

function updateActiveArea(state, updater, extra = {}) {
  const area = getActiveArea(state);
  const nextArea = updater(area);
  if (nextArea === area && Object.keys(extra).length === 0) return state;
  return replaceArea(state, area.id, nextArea, extra);
}

function focusWindow(state, windowId) {
  const area = getActiveArea(state);
  const index = area.windows.findIndex((item) => item.id === windowId);
  if (index < 0) return state;
  const current = area.windows[index];
  if (
    area.activeWindowId === windowId &&
    !current.minimized &&
    index === area.windows.length - 1 &&
    !state.launcherOpen
  ) {
    return state;
  }

  return updateActiveArea(state, (area) => {
    const index = area.windows.findIndex((item) => item.id === windowId);
    if (index < 0) return area;
    const target = { ...area.windows[index], minimized: false };
    const windows = [
      ...area.windows.slice(0, index),
      ...area.windows.slice(index + 1),
      target,
    ];
    return { ...area, windows, activeWindowId: windowId };
  }, { launcherOpen: false });
}

function validateWindowCoordinate(value, name) {
  if (!Number.isFinite(value) || value < 0) {
    throw new TypeError(`Window ${name} must be a finite non-negative number`);
  }
  // The persisted workspace contract bounds coordinates; clamp instead of
  // letting a move create state that snapshot/persist then rejects.
  return Math.min(Math.round(value), MAX_WORKSPACE_COORDINATE);
}

function recoverWorkspaceWindows(workspace, capabilityIds, appCatalog) {
  const windows = [];
  const singletonApps = new Set();
  for (const windowState of workspace.windows) {
    const app = appCatalog.get(windowState.appId);
    if (!appCatalog.isAvailable(app, capabilityIds)) continue;
    if (app.singleton) {
      if (windowState.id !== app.id || singletonApps.has(app.id)) continue;
      singletonApps.add(app.id);
    } else if (!windowState.id.startsWith(`${app.id}:`)) {
      continue;
    }
    windows.push({ ...windowState });
  }
  return windows;
}

// Reading panels keep nothing open worth bringing back: one the owner had
// already put away used to return at every start, forever, as a parked window.
const PARKED_PANELS = new Set(["settings", "store", "account", "system"]);

function withoutParkedPanels(area) {
  return {
    ...area,
    windows: area.windows.filter((item) => !(item.minimized && PARKED_PANELS.has(item.appId))),
  };
}

function recoverArea(area, capabilityIds, appCatalog) {
  const windows = recoverWorkspaceWindows(area, capabilityIds, appCatalog);
  const highestOrdinal = windows.reduce(
    (highest, windowState) => Math.max(highest, windowState.placementOrdinal),
    0,
  );
  const persistedActive = windows.find(
    (windowState) => windowState.id === area.activeWindowId && !windowState.minimized,
  );
  return {
    id: area.id,
    ordinal: area.ordinal,
    windows,
    activeWindowId: persistedActive?.id ?? activeFallback(windows),
    nextWindowOrdinal: Math.max(area.nextWindowOrdinal, highestOrdinal + 1),
  };
}

export function createWorkspaceSnapshot(state) {
  return validateWorkspaceRecord({
    activeAreaId: state.activeAreaId,
    nextAreaOrdinal: state.nextAreaOrdinal,
    areas: state.areas.map((area) => ({
      id: area.id,
      ordinal: area.ordinal,
      windows: area.windows.map((windowState) => ({
        id: windowState.id,
        appId: windowState.appId,
        minimized: windowState.minimized,
        maximized: windowState.maximized,
        placementOrdinal: windowState.placementOrdinal,
        positionX: windowState.positionX,
        positionY: windowState.positionY,
        target: windowState.target,
      })),
      activeWindowId: area.activeWindowId,
      nextWindowOrdinal: area.nextWindowOrdinal,
    })),
  });
}

export function createSurfaceState(snapshot, preferenceSeed = {}, workspaceSeed = null, appCatalog = defaultAppRuntimeCatalog) {
  assertAppRuntimeCatalog(appCatalog);
  const safeSnapshot = validateSurfaceSnapshot(snapshot);
  const workspace = validateWorkspaceRecord(workspaceSeed);
  const preferences = recoverPreferenceSnapshot(preferenceSeed);
  // The opening view comes from the user's startup choice; the workspace record
  // itself never stores presentation.
  const presentation = resolveStartupPresentation(preferences);
  return freezeState({
    launcherOpen: false,
    presentation,
    sidebarMode: defaultSidebarForPresentation(presentation),
    connectivity: safeSnapshot.connectivity,
    capabilityIds: safeSnapshot.capabilityIds,
    activeAreaId: workspace.activeAreaId,
    nextAreaOrdinal: workspace.nextAreaOrdinal,
    areas: workspace.areas.map((area) => recoverArea(withoutParkedPanels(area), safeSnapshot.capabilityIds, appCatalog)),
    preferences,
  });
}

export function reduceSurfaceState(state, action, appCatalog = defaultAppRuntimeCatalog) {
  assertAppRuntimeCatalog(appCatalog);
  switch (action?.type) {
    case "launcher.toggle":
      return freezeState({ ...state, launcherOpen: !state.launcherOpen });
    case "launcher.close":
      return state.launcherOpen ? freezeState({ ...state, launcherOpen: false }) : state;
    case "area.switch": {
      if (action.areaId === state.activeAreaId) {
        return state.launcherOpen ? freezeState({ ...state, launcherOpen: false }) : state;
      }
      if (!state.areas.some((area) => area.id === action.areaId)) return state;
      return freezeState({ ...state, activeAreaId: action.areaId, launcherOpen: false });
    }
    case "area.create": {
      if (state.areas.length >= MAX_WORKSPACE_AREAS) return state;
      const ordinal = state.nextAreaOrdinal;
      const area = {
        id: `area-${ordinal}`,
        ordinal,
        windows: [],
        activeWindowId: null,
        nextWindowOrdinal: 1,
      };
      return freezeState({
        ...state,
        launcherOpen: false,
        activeAreaId: area.id,
        nextAreaOrdinal: ordinal + 1,
        areas: [...state.areas, area],
      });
    }
    case "area.close": {
      // Areas could be created but never closed: once the owner made the
      // maximum of eight, every later create silently no-opped and the
      // switcher stayed cluttered forever. Closing removes the area and
      // its windows; the last remaining area can never be closed, because
      // the persisted contract requires at least one area. Area ids are
      // never reused (nextAreaOrdinal is untouched), so a later create
      // cannot resurrect the closed area's identity or windows.
      if (state.areas.length <= 1) return state;
      const index = state.areas.findIndex((area) => area.id === action.areaId);
      if (index < 0) return state;
      const areas = state.areas.filter((area) => area.id !== action.areaId);
      const wasActive = state.activeAreaId === action.areaId;
      if (!wasActive) return freezeState({ ...state, areas });
      const fallback = areas[Math.min(index, areas.length - 1)];
      return freezeState({
        ...state,
        areas,
        activeAreaId: fallback.id,
        launcherOpen: false,
      });
    }
    case "workspace.restore": {
      // The verified workspace owner changed (sign-in, sign-out, account
      // switch), or another live instance persisted a newer workspace
      // record: adopt that record wholesale before this instance writes,
      // so the previous owner's (or a stale snapshot's) windows neither
      // stay visible nor overwrite the newer record on persist/destroy.
      const workspace = validateWorkspaceRecord(action.record);
      return freezeState({
        ...state,
        launcherOpen: false,
        activeAreaId: workspace.activeAreaId,
        nextAreaOrdinal: workspace.nextAreaOrdinal,
        areas: workspace.areas.map((area) => recoverArea(
          // A record another live instance just saved is adopted as it is.
          action.opening ? withoutParkedPanels(area) : area, state.capabilityIds, appCatalog,
        )),
      });
    }
    case "preferences.restore": {
      // Same rule for preferences: adopt the record another instance saved
      // before applying this instance's change on top of it.
      const preferences = recoverPreferenceSnapshot(action.record ?? {});
      const unchanged = Object.keys(preferences).length === Object.keys(state.preferences).length
        && Object.entries(preferences).every(([id, value]) => state.preferences[id] === value);
      return unchanged ? state : freezeState({ ...state, preferences });
    }
    case "app.catalog.sync": {
      // Catalog removal is authoritative for persisted windows: a missing or
      // failed external app cannot leave a launchable/restorable window behind.
      return freezeState({
        ...state,
        areas: state.areas.map((area) => recoverArea(area, state.capabilityIds, appCatalog)),
      });
    }
    case "app.launch": {
      const app = appCatalog.get(action.appId);
      if (!appCatalog.isAvailable(app, state.capabilityIds)) return state;
      const hasTarget = Object.prototype.hasOwnProperty.call(action, "target");
      const target = hasTarget ? validateWorkspaceTarget(action.target) : undefined;
      const initialMaximized = action.maximized === undefined ? true : action.maximized;
      if (typeof initialMaximized !== "boolean") {
        throw new TypeError("Initial window maximized state must be a boolean");
      }
      const area = getActiveArea(state);
      const existing = area.windows.find((item) => item.appId === app.id && app.singleton);
      if (existing) {
        let nextState = state;
        if (hasTarget && existing.target !== target) {
          nextState = updateActiveArea(state, (current) => ({
            ...current,
            windows: current.windows.map((item) =>
              item.id === existing.id ? { ...item, target } : item
            ),
          }));
        }
        return focusWindow(nextState, existing.id);
      }

      if (area.windows.length >= MAX_WORKSPACE_WINDOWS) {
        // The persisted workspace contract caps windows per area. Creating
        // one more would make every later snapshot/persist throw, so focus
        // the newest window of this app instead of opening another.
        const latest = [...area.windows].reverse().find((item) => item.appId === app.id);
        if (latest) return focusWindow(state, latest.id);
        return state.launcherOpen ? freezeState({ ...state, launcherOpen: false }) : state;
      }

      const ordinal = area.nextWindowOrdinal;
      const windowId = app.singleton ? app.id : `${app.id}:${ordinal}`;
      return updateActiveArea(state, (current) => ({
        ...current,
        windows: [
          ...current.windows,
          {
            id: windowId,
            appId: app.id,
            minimized: false,
            maximized: initialMaximized,
            placementOrdinal: ordinal,
            positionX: null,
            positionY: null,
            target: target ?? null,
          },
        ],
        activeWindowId: windowId,
        nextWindowOrdinal: ordinal + 1,
      }), { launcherOpen: false });
    }
    case "app.target": {
      const target = validateWorkspaceTarget(action.target);
      return updateActiveArea(state, (area) => {
        const index = area.windows.findIndex((item) => item.appId === action.appId);
        if (index < 0 || area.windows[index].target === target) return area;
        const windows = area.windows.map((item, itemIndex) =>
          itemIndex === index ? { ...item, target } : item
        );
        return { ...area, windows };
      });
    }
    case "window.focus":
      return focusWindow(state, action.windowId);
    case "window.move": {
      const positionX = validateWindowCoordinate(action.x, "x");
      const positionY = validateWindowCoordinate(action.y, "y");
      return updateActiveArea(state, (area) => {
        const index = area.windows.findIndex((item) => item.id === action.windowId);
        if (index < 0 || area.windows[index].maximized) return area;
        const current = area.windows[index];
        if (current.positionX === positionX && current.positionY === positionY) return area;
        const windows = area.windows.map((item, itemIndex) =>
          itemIndex === index ? { ...item, positionX, positionY } : item
        );
        return { ...area, windows };
      });
    }
    case "window.minimize":
      return updateActiveArea(state, (area) => {
        const index = area.windows.findIndex((item) => item.id === action.windowId);
        if (index < 0) return area;
        const windows = area.windows.map((item, itemIndex) =>
          itemIndex === index ? { ...item, minimized: true } : item
        );
        return {
          ...area,
          windows,
          activeWindowId:
            area.activeWindowId === action.windowId ? activeFallback(windows) : area.activeWindowId,
        };
      });
    case "window.maximize":
      return updateActiveArea(state, (area) => {
        const index = area.windows.findIndex((item) => item.id === action.windowId);
        if (index < 0) return area;
        const updated = {
          ...area.windows[index],
          minimized: false,
          maximized: !area.windows[index].maximized,
        };
        const windows = [
          ...area.windows.slice(0, index),
          ...area.windows.slice(index + 1),
          updated,
        ];
        return { ...area, windows, activeWindowId: action.windowId };
      });
    case "window.close":
      return updateActiveArea(state, (area) => {
        const windows = area.windows.filter((item) => item.id !== action.windowId);
        if (windows.length === area.windows.length) return area;
        return {
          ...area,
          windows,
          activeWindowId:
            area.activeWindowId === action.windowId ? activeFallback(windows) : area.activeWindowId,
        };
      });
    case "workspace.presentation": {
      if (!["central", "desktop"].includes(action.value) || state.presentation === action.value) return state;
      // Only users who chose "last" get their switch recorded (and persisted).
      const preferences = remembersLastPresentation(state.preferences)
        ? setPreferenceValue(state.preferences, LAST_PRESENTATION_PREFERENCE_ID, action.value)
        : state.preferences;
      return freezeState({ ...state, presentation: action.value, sidebarMode: defaultSidebarForPresentation(action.value), launcherOpen: false, preferences });
    }
    case "workspace.sidebar": {
      if (!["collapsed", "expanded"].includes(action.value) || state.sidebarMode === action.value) return state;
      const sidebarMode = resolveSidebarMode(state.presentation, action.value);
      return sidebarMode === state.sidebarMode ? state : freezeState({ ...state, sidebarMode });
    }
    case "workspace.show-desktop": {
      const area = getActiveArea(state);
      if (!area.windows.some((item) => !item.minimized) && !state.launcherOpen) return state;
      return updateActiveArea(state, (current) => ({
        ...current,
        windows: current.windows.map((item) => ({ ...item, minimized: true })),
        activeWindowId: null,
      }), { launcherOpen: false });
    }
    case "preference.set":
    case "preference.set-many": {
      const entries = action.type === "preference.set-many"
        ? action.entries
        : [[action.preferenceId, action.value]];
      let preferences = setPreferenceValues(state.preferences, entries);
      // Choosing "last" starts from the view the user is in right now.
      if (entries.some(([preferenceId]) => preferenceId === STARTUP_PRESENTATION_PREFERENCE_ID)
        && remembersLastPresentation(preferences)) {
        preferences = setPreferenceValue(preferences, LAST_PRESENTATION_PREFERENCE_ID, state.presentation);
      }
      return preferences === state.preferences
        ? state
        : freezeState({ ...state, preferences });
    }
    case "host.snapshot": {
      const snapshot = validateSurfaceSnapshot(action.snapshot);
      // Host heartbeats may publish new objects without changing capabilities.
      // Preserve state identity so unchanged observations never repaint Native UI.
      if (
        snapshot.connectivity === state.connectivity
        && snapshot.capabilityIds.length === state.capabilityIds.length
        && snapshot.capabilityIds.every((id, index) => id === state.capabilityIds[index])
      ) return state;
      return freezeState({
        ...state,
        connectivity: snapshot.connectivity,
        capabilityIds: snapshot.capabilityIds,
      });
    }
    default:
      return state;
  }
}
