// Presentation notes from the compatibility review, not a runtime capability source.
import { useWebI18n } from './preferences-context';
const pending = {
  store: {
    statusId: 'web.spaces.integration.backendPending',
    noteIds: ['web.spaces.integration.store.note1', 'web.spaces.integration.store.note2', 'web.spaces.integration.store.note3'],
  },
  projects: {
    statusId: 'web.spaces.integration.pending',
    noteIds: ['web.spaces.integration.projects.note1', 'web.spaces.integration.projects.note2'],
  },
  files: {
    statusId: 'web.spaces.integration.pending',
    noteIds: ['web.spaces.integration.files.note1', 'web.spaces.integration.files.note2'],
  },
  devices: {
    statusId: 'web.spaces.integration.backendPending',
    noteIds: ['web.spaces.integration.devices.note1', 'web.spaces.integration.devices.note2'],
  },
  activity: {
    statusId: 'web.spaces.integration.backendPending',
    noteIds: ['web.spaces.integration.activity.note1', 'web.spaces.integration.activity.note2'],
  },
  continuity: {
    statusId: 'web.spaces.integration.pending',
    noteIds: ['web.spaces.integration.continuity.note1', 'web.spaces.integration.continuity.note2'],
  },
} as const;

export function IntegrationNote({area}: {area: keyof typeof pending}) {
  const item=pending[area];
  const { t } = useWebI18n();
  return <details className="meridian-integration-note"><summary><span className="meridian-integration-status">{t(item.statusId)}</span> {t('web.spaces.integration.whatIsMissing')}</summary>
    <p>{t('web.spaces.integration.plannedView')}</p><ul>{item.noteIds.map(noteId => <li key={noteId}>{t(noteId)}</li>)}</ul>
  </details>;
}
