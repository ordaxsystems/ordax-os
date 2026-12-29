import { mountStoreOverviewControls } from "../../surface/ui/store-overview-controls.mjs";
import { mountNativeStoreCatalogPreview } from "../../surface/ui/native-store-catalog-preview.mjs";

// Native Store window adapter with the owner-local install port wired.
// mountStoreWindows (store-experience) does not forward ownerLocalInstallPort,
// so composition mounts the same overview controls directly, with the same
// slot discovery and verified preview. Signed lifecycle remains the path
// for public distribution; owner-local install is the direct-tool path.
export function mountNativeStoreWindows(
  root,
  catalogPort,
  surfaceLifecycle,
  lifecycleRequestPort = null,
  modelHardwareReader = null,
  modelMetricsPort = null,
  appActivationPort = null,
  ownerLocalInstallPort = null,
  pinnedAppsPort = null,
  localAppsPort = null,
) {
  let slot = null;
  let instance = null;
  const nativePreview = mountNativeStoreCatalogPreview(root, catalogPort, surfaceLifecycle);
  function render() {
    const next = root.querySelector('[data-window-id="store"] [data-app-extension="store-overview"]');
    if (next !== slot) {
      instance?.destroy();
      instance = null;
      slot = next;
      if (slot) {
        instance = mountStoreOverviewControls(
          slot,
          catalogPort,
          surfaceLifecycle,
          lifecycleRequestPort,
          modelHardwareReader,
          modelMetricsPort,
          appActivationPort,
          () => slot,
          ownerLocalInstallPort,
          pinnedAppsPort,
          localAppsPort,
        );
      }
    }
  }
  const unsubscribe = surfaceLifecycle.subscribeRender(render);
  render();
  return Object.freeze({
    destroy() {
      unsubscribe?.();
      nativePreview.destroy();
      instance?.destroy();
      instance = null;
      slot = null;
    },
  });
}
