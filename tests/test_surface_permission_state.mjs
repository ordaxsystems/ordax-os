import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import test from 'node:test';

const panel = readFileSync(new URL('../system/surface/workspace/components/central/space-members-panel.tsx', import.meta.url), 'utf8');
const account = readFileSync(new URL('../system/surface/ui/account-overview-controls.mjs', import.meta.url), 'utf8');
const readme = readFileSync(new URL('../system/surface/README.md', import.meta.url), 'utf8');

test('a manager row with no projected action explains the absence instead of hiding it', () => {
  // Every per-member gate renders its action when granted...
  for (const gate of ['actions.canChangeRole', 'actions.canSuspend', 'actions.canReactivate', 'actions.canRemove']) {
    assert.ok(panel.includes(gate), `missing projected gate ${gate}`);
  }
  // ...and the zero-grant row for an authorized manager carries a visible
  // reason sourced from the server projection, never inferred from role.
  assert.match(panel, /canManageMembers && !editable && <span className="meridian-space-member-no-actions">Sem ações de gestão para este membro — o servidor não as autorizou para a sua sessão\.<\/span>/);
  assert.doesNotMatch(panel, /role\s*===\s*['"](?:admin|owner)['"]/);
});

test('read-only and suspended sessions name who can grant access', () => {
  assert.match(panel, /Modo somente leitura; sem permissão para gerenciar membros\. Para gerenciar membros, peça a um proprietário ou administrador deste Space que altere a sua função\./);
  assert.match(panel, /Acesso suspenso; ações de gestão indisponíveis\. Peça a um proprietário ou administrador deste Space para reativar o seu acesso\./);
  // Capability failure keeps a retry path and enables nothing meanwhile.
  assert.match(panel, /Não foi possível confirmar permissões administrativas\./);
  assert.match(panel, /Nenhuma ação habilitada\./);
});

test('account Space gates explain unavailability instead of vanishing', () => {
  // Spaces are local-first: no sign-in gate remains to explain; the
  // unavailable catalog and unavailable creation still name their reason.
  assert.doesNotMatch(account, /account\.spaces\.signIn/);
  for (const key of ['account.spaces.unavailable', 'account.spaces.create.unavailable']) {
    assert.ok(account.includes(`t("${key}")`), `missing explained gate ${key}`);
  }
  assert.match(readme, /## Permission-state rule/);
});
