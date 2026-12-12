import { translateSurfaceMessage } from '../../../../services/i18n/surface.mjs';

// Presentation labels only. The Store snapshot and its canonical projector own status semantics.
// Values are message ids owned by the Store catalog (store.state.*).
const LABEL_IDS: Readonly<Record<string, string>> = Object.freeze({
  unknown: 'store.state.unknown',
  'not-listed': 'store.state.not-listed',
  installed: 'store.state.installed',
  'update-available': 'store.state.update-available',
  available: 'store.state.available',
  blocked: 'store.state.blocked',
  'failed-retained': 'store.state.failed-retained',
  'in-progress': 'store.state.in-progress',
  installing: 'store.state.installing',
  updating: 'store.state.updating',
  removing: 'store.state.removing',
  staged: 'store.state.staged',
  unavailable: 'store.state.unavailable',
});

/**
 * Resolve a Store app status to its localized label. Callers with a locale
 * pass their translator (useWebI18n().t); callers without one keep the
 * previous pt-BR source copy instead of guessing a locale.
 */
export function storeAppStatusLabel(
  status: string,
  translate: (id: string) => string = (id) => translateSurfaceMessage('pt-BR', id),
): string {
  return translate(LABEL_IDS[status] ?? 'store.state.unknownState');
}
