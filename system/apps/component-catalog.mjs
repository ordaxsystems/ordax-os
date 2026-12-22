import { validateComponentManifests } from "../contracts/component-manifest.mjs";
import { appComponentManifests } from "../services/components/manifests/apps.mjs";
import { coreComponentManifests } from "../services/components/manifests/core.mjs";

// Uniqueness (and dependency-cycle) checks live in validateComponentManifests
// (system/contracts/component-manifest.mjs); this catalog adds no own throw.
const COMPONENTS = validateComponentManifests([
  ...coreComponentManifests,
  ...appComponentManifests,
]);

const COMPONENT_BY_ID = new Map(
  COMPONENTS.map((component) => [component.id, component]),
);

export function listSystemComponents() {
  return COMPONENTS;
}

export function getSystemComponent(componentId) {
  return COMPONENT_BY_ID.get(componentId) ?? null;
}
