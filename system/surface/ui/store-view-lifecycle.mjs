import { SURFACE_RENDER_LIFECYCLE_SCHEMA } from '../../contracts/surface-render-lifecycle.mjs';
import { assertLocalizationPort } from '../../contracts/localization.mjs';
import { notifyCallbackListeners } from './callback-listeners.mjs';

// An embedded Web view owns only ephemeral navigation. This grants no host action.
export function createStoreViewLifecycle(localization) {
  assertLocalizationPort(localization);
  const listeners = new Set();
  let target = 'discover';
  return Object.freeze({
    schema: SURFACE_RENDER_LIFECYCLE_SCHEMA, localization,
    getAppTarget(appId) {return appId === 'store' ? target : null;},
    setAppTarget(appId, next) {
      if (appId !== 'store') return;
      target = next;
      notifyCallbackListeners(listeners, (error) => {
        console.error("OrdaX Store view listener failed after target commit", error);
      });
    },
    subscribeRender(listener) {
      if (typeof listener !== 'function') {
        throw new TypeError('Store view render listener must be a function');
      }
      listeners.add(listener);
      return () => listeners.delete(listener);
    },
  });
}
