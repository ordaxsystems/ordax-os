# Índice de evidências — `docs/evidence/`

Status: índice de classificação inicial (mecânica), não prova viva nem autoridade atual.

Este índice operacionaliza a regra de `docs/README.md` (autoridade nível 7):
evidência prova o que aconteceu em uma data, mas **não define o que deve
acontecer agora** e não substitui source, contratos machine-readable,
`docs/CURRENT-STATE.md` como índice de navegação, nem os owners canônicos.
Evidência antiga não se edita para parecer atual; classifica-se aqui.

## Como ler a classificação

- **histórico datado** — o caminho contém `2026`/data; é prova ou registro
  daquela data. Só sustenta um gate atual se o owner/gate vigente o citar
  explicitamente; este índice não infere esse vínculo.
- **ambíguo — validar** — sem data no caminho. Não tratar como prova viva
  nem como morto até o owner/dono validar; ausência de citação nominal
  também não prova arquivo morto (o caminho pode ser montado dinamicamente).
- **procedimento (runbook)** — instrução para uso futuro, não prova datada:
  `internet-native-physical-proof-runbook.md`,
  `mvp-surface-smoke-runbook.md` e `physical-ata-performance-runbook.md`.
  Eles permanecem neste endereço por ora; movê-los para `docs/runbooks/`
  (com ponteiro aqui) é decisão do dono, pois pode quebrar links externos.
  Nenhum deles transforma CI/harness em prova física declarada.
- **histórico aposentado** — material de `retired-buildroot/`, já sinalizado
  pelo README daquela subpasta; sem autoridade atual.

Nenhum arquivo abaixo foi classificado automaticamente como **prova viva**:
essa classificação exige citação/validação do owner ou gate vigente, item a
item, em especial para os arquivos ambíguos sem data no caminho.

Regra de manutenção: evidência nova entra neste índice na mesma mudança que
a cria, com data no caminho sempre que possível e citação pelo owner/gate
que ela sustenta; sem isso, ela nasce ambígua.

## Inventário (146 arquivos de evidência, além deste índice)

| Arquivo | Data no caminho | Classificação inicial | Observação |
|---|---|---|---|
| [`account-destination-storage-quota-inventory-2026-10-26.json`](account-destination-storage-quota-inventory-2026-10-26.json) | 2026-10-26 | histórico datado | Prova/registro datado; não define estado atual (autoridade nível 7 em `docs/README.md`). |
| [`account-legal-destination-state-2026-10-26.json`](account-legal-destination-state-2026-10-26.json) | 2026-10-26 | histórico datado | Prova/registro datado; não define estado atual (autoridade nível 7 em `docs/README.md`). |
| [`account-runtime-consistency-85c4e266.json`](account-runtime-consistency-85c4e266.json) | — | ambíguo — validar | Sem data no caminho; não classificar como prova viva sem validação do owner/dono. |
| [`account-session-port-62086448.json`](account-session-port-62086448.json) | — | ambíguo — validar | Sem data no caminho; não classificar como prova viva sem validação do owner/dono. |
| [`account-storage-destination-forward-preflight-2026-10-26.json`](account-storage-destination-forward-preflight-2026-10-26.json) | 2026-10-26 | histórico datado | Prova/registro datado; não define estado atual (autoridade nível 7 em `docs/README.md`). |
| [`architecture-consolidation-history-2026-11-14.md`](architecture-consolidation-history-2026-11-14.md) | 2026-11-14 | histórico datado | Prova/registro datado; não define estado atual (autoridade nível 7 em `docs/README.md`). |
| [`authenticated-private-helper-dependencies-2026-10-26.json`](authenticated-private-helper-dependencies-2026-10-26.json) | 2026-10-26 | histórico datado | Prova/registro datado; não define estado atual (autoridade nível 7 em `docs/README.md`). |
| [`authenticated-private-helper-dependencies-expanded-2026-10-26.json`](authenticated-private-helper-dependencies-expanded-2026-10-26.json) | 2026-10-26 | histórico datado | Prova/registro datado; não define estado atual (autoridade nível 7 em `docs/README.md`). |
| [`boot-verification-consolidation-2026-10-10.md`](boot-verification-consolidation-2026-10-10.md) | 2026-10-10 | histórico datado | Prova/registro datado; não define estado atual (autoridade nível 7 em `docs/README.md`). |
| [`branch-ancestry-2026-10-10.json`](branch-ancestry-2026-10-10.json) | 2026-10-10 | histórico datado | Prova/registro datado; não define estado atual (autoridade nível 7 em `docs/README.md`). |
| [`branch-retirement-20260924.json`](branch-retirement-20260924.json) | 2026-09-24 | histórico datado | Prova/registro datado; não define estado atual (autoridade nível 7 em `docs/README.md`). |
| [`canonical-trust-local-progress-2026-09-21.json`](canonical-trust-local-progress-2026-09-21.json) | 2026-09-21 | histórico datado | Prova/registro datado; não define estado atual (autoridade nível 7 em `docs/README.md`). |
| [`canonical-trust-toolkit-ready.json`](canonical-trust-toolkit-ready.json) | — | ambíguo — validar | Sem data no caminho; não classificar como prova viva sem validação do owner/dono. |
| [`canonical-v4-next-candidate-2026-10-10.md`](canonical-v4-next-candidate-2026-10-10.md) | 2026-10-10 | histórico datado | Prova/registro datado; não define estado atual (autoridade nível 7 em `docs/README.md`). |
| [`canonical-v4-offline-signing-2026-10-10.md`](canonical-v4-offline-signing-2026-10-10.md) | 2026-10-10 | histórico datado | Prova/registro datado; não define estado atual (autoridade nível 7 em `docs/README.md`). |
| [`canonical-v4-offline-signing-2026-10-11.md`](canonical-v4-offline-signing-2026-10-11.md) | 2026-10-11 | histórico datado | Prova/registro datado; não define estado atual (autoridade nível 7 em `docs/README.md`). |
| [`canonical-v4-post-hardening-https-proof-2026-10-11.md`](canonical-v4-post-hardening-https-proof-2026-10-11.md) | 2026-10-11 | histórico datado | Prova/registro datado; não define estado atual (autoridade nível 7 em `docs/README.md`). |
| [`canonical-v4-release-proof.json`](canonical-v4-release-proof.json) | — | ambíguo — validar | Sem data no caminho; não classificar como prova viva sem validação do owner/dono. |
| [`canonical-v4-signed-envelope-03f88eeaf382a59aaefbcf4943d0639d2730741b.json`](canonical-v4-signed-envelope-03f88eeaf382a59aaefbcf4943d0639d2730741b.json) | — | ambíguo — validar | Sem data no caminho; não classificar como prova viva sem validação do owner/dono. |
| [`canonical-v4-signed-handoff-git-bytes-2026-10-11.md`](canonical-v4-signed-handoff-git-bytes-2026-10-11.md) | 2026-10-11 | histórico datado | Prova/registro datado; não define estado atual (autoridade nível 7 em `docs/README.md`). |
| [`desktop-concept-direction-2026-09-17.md`](desktop-concept-direction-2026-09-17.md) | 2026-09-17 | histórico datado | Prova/registro datado; não define estado atual (autoridade nível 7 em `docs/README.md`). |
| [`desktop-runtime-windows-candidate-2026-11-14.json`](desktop-runtime-windows-candidate-2026-11-14.json) | 2026-11-14 | histórico datado | Prova/registro datado; não define estado atual (autoridade nível 7 em `docs/README.md`). |
| [`desktop-runtime-windows-candidate-2026-11-19.json`](desktop-runtime-windows-candidate-2026-11-19.json) | 2026-11-19 | histórico datado | Prova/registro datado; não define estado atual (autoridade nível 7 em `docs/README.md`). |
| [`desktop-runtime-windows-candidate-2026-11-22.json`](desktop-runtime-windows-candidate-2026-11-22.json) | 2026-11-22 | histórico datado | Prova/registro datado; não define estado atual (autoridade nível 7 em `docs/README.md`). |
| [`desktop-runtime-windows-candidate-2585f6f18c7f361fd2cd4cd3ac0554f6156063e8.json`](desktop-runtime-windows-candidate-2585f6f18c7f361fd2cd4cd3ac0554f6156063e8.json) | — | ambíguo — validar | Sem data no caminho; não classificar como prova viva sem validação do owner/dono. |
| [`desktop-runtime-windows-candidate-3ba239c7aa034cd258c13642b12c2aa1e930581c.json`](desktop-runtime-windows-candidate-3ba239c7aa034cd258c13642b12c2aa1e930581c.json) | — | ambíguo — validar | Sem data no caminho; não classificar como prova viva sem validação do owner/dono. |
| [`desktop-runtime-windows-candidate-7b853c8be59d184449ce3b259715ef2ebf5091c5.json`](desktop-runtime-windows-candidate-7b853c8be59d184449ce3b259715ef2ebf5091c5.json) | — | ambíguo — validar | Sem data no caminho; não classificar como prova viva sem validação do owner/dono. |
| [`desktop-runtime-windows-candidate-c6297f31dfe59d0d74e4a065aa981c0bf907839a.json`](desktop-runtime-windows-candidate-c6297f31dfe59d0d74e4a065aa981c0bf907839a.json) | — | ambíguo — validar | Sem data no caminho; não classificar como prova viva sem validação do owner/dono. |
| [`desktop-runtime-windows-candidate-c7731ce8c6177b5c6e5dd8aa05a716a64fc71fba.json`](desktop-runtime-windows-candidate-c7731ce8c6177b5c6e5dd8aa05a716a64fc71fba.json) | — | ambíguo — validar | Sem data no caminho; não classificar como prova viva sem validação do owner/dono. |
| [`desktop-runtime-windows-candidate-e35eb9a4dc358ed7a64c2c11450cdec52aa32fb3.json`](desktop-runtime-windows-candidate-e35eb9a4dc358ed7a64c2c11450cdec52aa32fb3.json) | — | ambíguo — validar | Sem data no caminho; não classificar como prova viva sem validação do owner/dono. |
| [`desktop-runtime-windows-candidate-e88882d7777278399a8d88a7564d7e8b73e5cc81.json`](desktop-runtime-windows-candidate-e88882d7777278399a8d88a7564d7e8b73e5cc81.json) | — | ambíguo — validar | Sem data no caminho; não classificar como prova viva sem validação do owner/dono. |
| [`dev-base/safe-hardlinks-2026-10-08.md`](dev-base/safe-hardlinks-2026-10-08.md) | 2026-10-08 | histórico datado | Prova/registro datado; não define estado atual (autoridade nível 7 em `docs/README.md`). |
| [`dev-base/source-inode-size-2026-10-08.md`](dev-base/source-inode-size-2026-10-08.md) | 2026-10-08 | histórico datado | Prova/registro datado; não define estado atual (autoridade nível 7 em `docs/README.md`). |
| [`external-app-boundary-consolidation-2026-10-10.md`](external-app-boundary-consolidation-2026-10-10.md) | 2026-10-10 | histórico datado | Prova/registro datado; não define estado atual (autoridade nível 7 em `docs/README.md`). |
| [`final-rename-efi-reproducibility-2026-10-08.md`](final-rename-efi-reproducibility-2026-10-08.md) | 2026-10-08 | histórico datado | Prova/registro datado; não define estado atual (autoridade nível 7 em `docs/README.md`). |
| [`first-run-chromium-smoke-2026-10-11.md`](first-run-chromium-smoke-2026-10-11.md) | 2026-10-11 | histórico datado | Prova/registro datado; não define estado atual (autoridade nível 7 em `docs/README.md`). |
| [`first-run-ssot-2026-10-17/README.md`](first-run-ssot-2026-10-17/README.md) | 2026-10-17 | histórico datado | Prova/registro datado; não define estado atual (autoridade nível 7 em `docs/README.md`). |
| [`first-run-ssot-2026-10-17/setup-design-reference.json`](first-run-ssot-2026-10-17/setup-design-reference.json) | 2026-10-17 | histórico datado | Prova/registro datado; não define estado atual (autoridade nível 7 em `docs/README.md`). |
| [`foundation-001-source-map-2026-10-23.md`](foundation-001-source-map-2026-10-23.md) | 2026-10-23 | histórico datado | Prova/registro datado; não define estado atual (autoridade nível 7 em `docs/README.md`). |
| [`full-bootstrap-main-proof-2026-09-21.json`](full-bootstrap-main-proof-2026-09-21.json) | 2026-09-21 | histórico datado | Prova/registro datado; não define estado atual (autoridade nível 7 em `docs/README.md`). |
| [`full-bootstrap-media-proof-06331fa6.json`](full-bootstrap-media-proof-06331fa6.json) | — | ambíguo — validar | Sem data no caminho; não classificar como prova viva sem validação do owner/dono. |
| [`full-bootstrap-media-proof-95de305c.json`](full-bootstrap-media-proof-95de305c.json) | — | ambíguo — validar | Sem data no caminho; não classificar como prova viva sem validação do owner/dono. |
| [`full-bootstrap-media-proof-bf2e1b9a.json`](full-bootstrap-media-proof-bf2e1b9a.json) | — | ambíguo — validar | Sem data no caminho; não classificar como prova viva sem validação do owner/dono. |
| [`identity-actions-f9160b6d.json`](identity-actions-f9160b6d.json) | — | ambíguo — validar | Sem data no caminho; não classificar como prova viva sem validação do owner/dono. |
| [`internet-native-physical-proof-runbook.md`](internet-native-physical-proof-runbook.md) | — | procedimento (runbook) | Procedimento para uso futuro, não prova datada; mudança para `docs/runbooks/` pendente de decisão do dono. |
| [`kernel-6.6.158-staged-source-2026-10-10.md`](kernel-6.6.158-staged-source-2026-10-10.md) | 2026-10-10 | histórico datado | Prova/registro datado; não define estado atual (autoridade nível 7 em `docs/README.md`). |
| [`localization-consolidation-2026-10-10.md`](localization-consolidation-2026-10-10.md) | 2026-10-10 | histórico datado | Prova/registro datado; não define estado atual (autoridade nível 7 em `docs/README.md`). |
| [`meridian-integration-2026-10-14/README.md`](meridian-integration-2026-10-14/README.md) | 2026-10-14 | histórico datado | Prova/registro datado; não define estado atual (autoridade nível 7 em `docs/README.md`). |
| [`meridian-integration-2026-10-14/browser-results.json`](meridian-integration-2026-10-14/browser-results.json) | 2026-10-14 | histórico datado | Prova/registro datado; não define estado atual (autoridade nível 7 em `docs/README.md`). |
| [`meridian-integration-2026-10-14/central-hero.jpg`](meridian-integration-2026-10-14/central-hero.jpg) | 2026-10-14 | histórico datado | Prova/registro datado; não define estado atual (autoridade nível 7 em `docs/README.md`). |
| [`meridian-integration-2026-10-14/central-mobile.jpg`](meridian-integration-2026-10-14/central-mobile.jpg) | 2026-10-14 | histórico datado | Prova/registro datado; não define estado atual (autoridade nível 7 em `docs/README.md`). |
| [`meridian-integration-2026-10-14/chrome-browser-results.json`](meridian-integration-2026-10-14/chrome-browser-results.json) | 2026-10-14 | histórico datado | Prova/registro datado; não define estado atual (autoridade nível 7 em `docs/README.md`). |
| [`meridian-integration-2026-10-14/chrome-central.jpg`](meridian-integration-2026-10-14/chrome-central.jpg) | 2026-10-14 | histórico datado | Prova/registro datado; não define estado atual (autoridade nível 7 em `docs/README.md`). |
| [`meridian-integration-2026-10-14/chrome-desktop.jpg`](meridian-integration-2026-10-14/chrome-desktop.jpg) | 2026-10-14 | histórico datado | Prova/registro datado; não define estado atual (autoridade nível 7 em `docs/README.md`). |
| [`meridian-integration-2026-10-14/chrome-mobile.jpg`](meridian-integration-2026-10-14/chrome-mobile.jpg) | 2026-10-14 | histórico datado | Prova/registro datado; não define estado atual (autoridade nível 7 em `docs/README.md`). |
| [`meridian-integration-2026-10-14/desktop-grafite.jpg`](meridian-integration-2026-10-14/desktop-grafite.jpg) | 2026-10-14 | histórico datado | Prova/registro datado; não define estado atual (autoridade nível 7 em `docs/README.md`). |
| [`meridian-integration-2026-10-14/loja-integrada.jpg`](meridian-integration-2026-10-14/loja-integrada.jpg) | 2026-10-14 | histórico datado | Prova/registro datado; não define estado atual (autoridade nível 7 em `docs/README.md`). |
| [`meridian-integration-2026-10-14/preferences-store.jpg`](meridian-integration-2026-10-14/preferences-store.jpg) | 2026-10-14 | histórico datado | Prova/registro datado; não define estado atual (autoridade nível 7 em `docs/README.md`). |
| [`meridian-integration-2026-10-14/profile-catalog.jpg`](meridian-integration-2026-10-14/profile-catalog.jpg) | 2026-10-14 | histórico datado | Prova/registro datado; não define estado atual (autoridade nível 7 em `docs/README.md`). |
| [`meridian-integration-2026-10-14/profile-taxonomy.jpg`](meridian-integration-2026-10-14/profile-taxonomy.jpg) | 2026-10-14 | histórico datado | Prova/registro datado; não define estado atual (autoridade nível 7 em `docs/README.md`). |
| [`meridian-integration-2026-10-14/provenance.json`](meridian-integration-2026-10-14/provenance.json) | 2026-10-14 | histórico datado | Prova/registro datado; não define estado atual (autoridade nível 7 em `docs/README.md`). |
| [`meridian-integration-2026-10-14/store-parity.jpg`](meridian-integration-2026-10-14/store-parity.jpg) | 2026-10-14 | histórico datado | Prova/registro datado; não define estado atual (autoridade nível 7 em `docs/README.md`). |
| [`meridian-native-first-run-2026-10-18/README.md`](meridian-native-first-run-2026-10-18/README.md) | 2026-10-18 | histórico datado | Prova/registro datado; não define estado atual (autoridade nível 7 em `docs/README.md`). |
| [`meridian-native-first-run-2026-10-18/account-refined-desktop.png`](meridian-native-first-run-2026-10-18/account-refined-desktop.png) | 2026-10-18 | histórico datado | Prova/registro datado; não define estado atual (autoridade nível 7 em `docs/README.md`). |
| [`meridian-native-first-run-2026-10-18/account-refined-mobile.png`](meridian-native-first-run-2026-10-18/account-refined-mobile.png) | 2026-10-18 | histórico datado | Prova/registro datado; não define estado atual (autoridade nível 7 em `docs/README.md`). |
| [`meridian-native-first-run-2026-10-18/device-name-refined-desktop.png`](meridian-native-first-run-2026-10-18/device-name-refined-desktop.png) | 2026-10-18 | histórico datado | Prova/registro datado; não define estado atual (autoridade nível 7 em `docs/README.md`). |
| [`meridian-native-first-run-2026-10-18/native-welcome-desktop.png`](meridian-native-first-run-2026-10-18/native-welcome-desktop.png) | 2026-10-18 | histórico datado | Prova/registro datado; não define estado atual (autoridade nível 7 em `docs/README.md`). |
| [`meridian-native-first-run-2026-10-18/native-welcome-narrow.png`](meridian-native-first-run-2026-10-18/native-welcome-narrow.png) | 2026-10-18 | histórico datado | Prova/registro datado; não define estado atual (autoridade nível 7 em `docs/README.md`). |
| [`meridian-native-first-run-2026-10-18/network-refined-desktop.png`](meridian-native-first-run-2026-10-18/network-refined-desktop.png) | 2026-10-18 | histórico datado | Prova/registro datado; não define estado atual (autoridade nível 7 em `docs/README.md`). |
| [`meridian-native-first-run-2026-10-18/privacy-refined-desktop.png`](meridian-native-first-run-2026-10-18/privacy-refined-desktop.png) | 2026-10-18 | histórico datado | Prova/registro datado; não define estado atual (autoridade nível 7 em `docs/README.md`). |
| [`meridian-native-first-run-2026-10-18/privacy-refined-mobile.png`](meridian-native-first-run-2026-10-18/privacy-refined-mobile.png) | 2026-10-18 | histórico datado | Prova/registro datado; não define estado atual (autoridade nível 7 em `docs/README.md`). |
| [`meridian-native-first-run-2026-10-18/ready-refined-desktop.png`](meridian-native-first-run-2026-10-18/ready-refined-desktop.png) | 2026-10-18 | histórico datado | Prova/registro datado; não define estado atual (autoridade nível 7 em `docs/README.md`). |
| [`meridian-native-first-run-2026-10-18/ready-refined-mobile.png`](meridian-native-first-run-2026-10-18/ready-refined-mobile.png) | 2026-10-18 | histórico datado | Prova/registro datado; não define estado atual (autoridade nível 7 em `docs/README.md`). |
| [`meridian-native-first-run-2026-10-18/security-refined-desktop.png`](meridian-native-first-run-2026-10-18/security-refined-desktop.png) | 2026-10-18 | histórico datado | Prova/registro datado; não define estado atual (autoridade nível 7 em `docs/README.md`). |
| [`meridian-native-shell-2026-10-18/README.md`](meridian-native-shell-2026-10-18/README.md) | 2026-10-18 | histórico datado | Prova/registro datado; não define estado atual (autoridade nível 7 em `docs/README.md`). |
| [`meridian-native-shell-2026-10-18/home-desktop-dark.png`](meridian-native-shell-2026-10-18/home-desktop-dark.png) | 2026-10-18 | histórico datado | Prova/registro datado; não define estado atual (autoridade nível 7 em `docs/README.md`). |
| [`meridian-native-shell-2026-10-18/home-desktop.png`](meridian-native-shell-2026-10-18/home-desktop.png) | 2026-10-18 | histórico datado | Prova/registro datado; não define estado atual (autoridade nível 7 em `docs/README.md`). |
| [`meridian-native-shell-2026-10-18/home-mobile.png`](meridian-native-shell-2026-10-18/home-mobile.png) | 2026-10-18 | histórico datado | Prova/registro datado; não define estado atual (autoridade nível 7 em `docs/README.md`). |
| [`meridian-native-shell-2026-10-18/network-quick-panel.png`](meridian-native-shell-2026-10-18/network-quick-panel.png) | 2026-10-18 | histórico datado | Prova/registro datado; não define estado atual (autoridade nível 7 em `docs/README.md`). |
| [`meridian-native-shell-2026-10-18/settings-materials-dark.png`](meridian-native-shell-2026-10-18/settings-materials-dark.png) | 2026-10-18 | histórico datado | Prova/registro datado; não define estado atual (autoridade nível 7 em `docs/README.md`). |
| [`meridian-native-shell-2026-10-18/spaces-menu.png`](meridian-native-shell-2026-10-18/spaces-menu.png) | 2026-10-18 | histórico datado | Prova/registro datado; não define estado atual (autoridade nível 7 em `docs/README.md`). |
| [`meridian-pr01-workspace-baseline-2026-10-14/relatorio.md`](meridian-pr01-workspace-baseline-2026-10-14/relatorio.md) | 2026-10-14 | histórico datado | Prova/registro datado; não define estado atual (autoridade nível 7 em `docs/README.md`). |
| [`meridian-sidebar-validation-2026-10-21.md`](meridian-sidebar-validation-2026-10-21.md) | 2026-10-21 | histórico datado | Prova/registro datado; não define estado atual (autoridade nível 7 em `docs/README.md`). |
| [`meridian-web-2026-10-16/README.md`](meridian-web-2026-10-16/README.md) | 2026-10-16 | histórico datado | Prova/registro datado; não define estado atual (autoridade nível 7 em `docs/README.md`). |
| [`meridian-web-2026-10-16/production-proof.json`](meridian-web-2026-10-16/production-proof.json) | 2026-10-16 | histórico datado | Prova/registro datado; não define estado atual (autoridade nível 7 em `docs/README.md`). |
| [`movable-workspace-614678d4.json`](movable-workspace-614678d4.json) | — | ambíguo — validar | Sem data no caminho; não classificar como prova viva sem validação do owner/dono. |
| [`mvp-surface-smoke-runbook.md`](mvp-surface-smoke-runbook.md) | — | procedimento (runbook) | Procedimento para uso futuro, não prova datada; mudança para `docs/runbooks/` pendente de decisão do dono. |
| [`namespace-cutover-efi-reproducibility-2026-10-08.md`](namespace-cutover-efi-reproducibility-2026-10-08.md) | 2026-10-08 | histórico datado | Prova/registro datado; não define estado atual (autoridade nível 7 em `docs/README.md`). |
| [`native-graphics-kernel-prereqs-8e05f2a0.json`](native-graphics-kernel-prereqs-8e05f2a0.json) | — | ambíguo — validar | Sem data no caminho; não classificar como prova viva sem validação do owner/dono. |
| [`owner-dev-git-delivery-probe-2026-10-20.md`](owner-dev-git-delivery-probe-2026-10-20.md) | 2026-10-20 | histórico datado | Prova/registro datado; não define estado atual (autoridade nível 7 em `docs/README.md`). |
| [`owner-dev-hot-update-physical-proof-2026-10-16.md`](owner-dev-hot-update-physical-proof-2026-10-16.md) | 2026-10-16 | histórico datado | Prova/registro datado; não define estado atual (autoridade nível 7 em `docs/README.md`). |
| [`owner-dev-initramfs-rebind-2026-10-13.md`](owner-dev-initramfs-rebind-2026-10-13.md) | 2026-10-13 | histórico datado | Prova/registro datado; não define estado atual (autoridade nível 7 em `docs/README.md`). |
| [`owner-dev-physical-boot-5c62b6b6.md`](owner-dev-physical-boot-5c62b6b6.md) | — | ambíguo — validar | Sem data no caminho; não classificar como prova viva sem validação do owner/dono. |
| [`owner-dev-removable-root-guard-2026-10-13.md`](owner-dev-removable-root-guard-2026-10-13.md) | 2026-10-13 | histórico datado | Prova/registro datado; não define estado atual (autoridade nível 7 em `docs/README.md`). |
| [`owner-development-usb-audit-2026-10-13.md`](owner-development-usb-audit-2026-10-13.md) | 2026-10-13 | histórico datado | Prova/registro datado; não define estado atual (autoridade nível 7 em `docs/README.md`). |
| [`physical-ata-performance-runbook.md`](physical-ata-performance-runbook.md) | — | procedimento (runbook) | Procedimento para uso futuro, não prova datada; mudança para `docs/runbooks/` pendente de decisão do dono. |
| [`physical-native-surface-2026-09-17.md`](physical-native-surface-2026-09-17.md) | 2026-09-17 | histórico datado | Prova/registro datado; não define estado atual (autoridade nível 7 em `docs/README.md`). |
| [`physical-stable-mvp-2026-09-27.md`](physical-stable-mvp-2026-09-27.md) | 2026-09-27 | histórico datado | Prova/registro datado; não define estado atual (autoridade nível 7 em `docs/README.md`). |
| [`physical-test-2026-09-17-command-builtin.md`](physical-test-2026-09-17-command-builtin.md) | 2026-09-17 | histórico datado | Prova/registro datado; não define estado atual (autoridade nível 7 em `docs/README.md`). |
| [`portable-initramfs-rebind-2026-10-10.md`](portable-initramfs-rebind-2026-10-10.md) | 2026-10-10 | histórico datado | Prova/registro datado; não define estado atual (autoridade nível 7 em `docs/README.md`). |
| [`portable-runtime-v3-main-proof.json`](portable-runtime-v3-main-proof.json) | — | ambíguo — validar | Sem data no caminho; não classificar como prova viva sem validação do owner/dono. |
| [`portable-state-inspection-initramfs-rebind-2026-10-22.md`](portable-state-inspection-initramfs-rebind-2026-10-22.md) | 2026-10-22 | histórico datado | Prova/registro datado; não define estado atual (autoridade nível 7 em `docs/README.md`). |
| [`portable-v3-one-shot-qemu-proof.json`](portable-v3-one-shot-qemu-proof.json) | — | ambíguo — validar | Sem data no caminho; não classificar como prova viva sem validação do owner/dono. |
| [`pr-branch-consolidation-2026-10-10.md`](pr-branch-consolidation-2026-10-10.md) | 2026-10-10 | histórico datado | Prova/registro datado; não define estado atual (autoridade nível 7 em `docs/README.md`). |
| [`private-schema-data-api-exclusion-2026-10-26.json`](private-schema-data-api-exclusion-2026-10-26.json) | 2026-10-26 | histórico datado | Prova/registro datado; não define estado atual (autoridade nível 7 em `docs/README.md`). |
| [`product-public-naming-2026-10-16.md`](product-public-naming-2026-10-16.md) | 2026-10-16 | histórico datado | Prova/registro datado; não define estado atual (autoridade nível 7 em `docs/README.md`). |
| [`public-account-layout-reference-2026-10-10.json`](public-account-layout-reference-2026-10-10.json) | 2026-10-10 | histórico datado | Prova/registro datado; não define estado atual (autoridade nível 7 em `docs/README.md`). |
| [`public-account-postgres-privilege-observation-2026-10-26.json`](public-account-postgres-privilege-observation-2026-10-26.json) | 2026-10-26 | histórico datado | Prova/registro datado; não define estado atual (autoridade nível 7 em `docs/README.md`). |
| [`public-account-profile-menu-2026-10-10.md`](public-account-profile-menu-2026-10-10.md) | 2026-10-10 | histórico datado | Prova/registro datado; não define estado atual (autoridade nível 7 em `docs/README.md`). |
| [`public-auth-only-runtime-observation-2026-10-13.md`](public-auth-only-runtime-observation-2026-10-13.md) | 2026-10-13 | histórico datado | Prova/registro datado; não define estado atual (autoridade nível 7 em `docs/README.md`). |
| [`public-dns-delegation-2026-10-26.json`](public-dns-delegation-2026-10-26.json) | 2026-10-26 | histórico datado | Prova/registro datado; não define estado atual (autoridade nível 7 em `docs/README.md`). |
| [`public-identity-runtime-source-parity-2026-10-26.json`](public-identity-runtime-source-parity-2026-10-26.json) | 2026-10-26 | histórico datado | Prova/registro datado; não define estado atual (autoridade nível 7 em `docs/README.md`). |
| [`public-legal-integrity-2026-10-10.md`](public-legal-integrity-2026-10-10.md) | 2026-10-10 | histórico datado | Prova/registro datado; não define estado atual (autoridade nível 7 em `docs/README.md`). |
| [`public-trust-promotion-zip-ci-proof-2026-09-21.json`](public-trust-promotion-zip-ci-proof-2026-09-21.json) | 2026-09-21 | histórico datado | Prova/registro datado; não define estado atual (autoridade nível 7 em `docs/README.md`). |
| [`public-vercel-canonical-git-deploy-2026-10-10.md`](public-vercel-canonical-git-deploy-2026-10-10.md) | 2026-10-10 | histórico datado | Prova/registro datado; não define estado atual (autoridade nível 7 em `docs/README.md`). |
| [`public-vercel-production-only-git-deploy-policy-2026-10-13.md`](public-vercel-production-only-git-deploy-policy-2026-10-13.md) | 2026-10-13 | histórico datado | Prova/registro datado; não define estado atual (autoridade nível 7 em `docs/README.md`). |
| [`public-vercel-production-only-minimatch-correction-2026-10-13.md`](public-vercel-production-only-minimatch-correction-2026-10-13.md) | 2026-10-13 | histórico datado | Prova/registro datado; não define estado atual (autoridade nível 7 em `docs/README.md`). |
| [`release-agent-provenance-a795ccbc7dfa87161996074c7c71df2d00fcf12a.json`](release-agent-provenance-a795ccbc7dfa87161996074c7c71df2d00fcf12a.json) | — | ambíguo — validar | Sem data no caminho; não classificar como prova viva sem validação do owner/dono. |
| [`release-agent-publication-2026-09-21.json`](release-agent-publication-2026-09-21.json) | 2026-09-21 | histórico datado | Prova/registro datado; não define estado atual (autoridade nível 7 em `docs/README.md`). |
| [`release-trust-ceremony.json`](release-trust-ceremony.json) | — | ambíguo — validar | Sem data no caminho; não classificar como prova viva sem validação do owner/dono. |
| [`release-trust-proof-manifest.json`](release-trust-proof-manifest.json) | — | ambíguo — validar | Sem data no caminho; não classificar como prova viva sem validação do owner/dono. |
| [`release-trust-recovery-envelope.json`](release-trust-recovery-envelope.json) | — | ambíguo — validar | Sem data no caminho; não classificar como prova viva sem validação do owner/dono. |
| [`release/canonical-v4-https-publication-03f88eea.md`](release/canonical-v4-https-publication-03f88eea.md) | — | ambíguo — validar | Sem data no caminho; não classificar como prova viva sem validação do owner/dono. |
| [`release/canonical-v4-unsigned-handoff-2026-10-09.md`](release/canonical-v4-unsigned-handoff-2026-10-09.md) | 2026-10-09 | histórico datado | Prova/registro datado; não define estado atual (autoridade nível 7 em `docs/README.md`). |
| [`rename-ordax-os/canonical-v4-pre-rename-request.json`](rename-ordax-os/canonical-v4-pre-rename-request.json) | — | ambíguo — validar | Sem data no caminho; não classificar como prova viva sem validação do owner/dono. |
| [`rename-ordax-platform/transfer-and-rename-2026-10-08.md`](rename-ordax-platform/transfer-and-rename-2026-10-08.md) | 2026-10-08 | histórico datado | Prova/registro datado; não define estado atual (autoridade nível 7 em `docs/README.md`). |
| [`retired-buildroot/PHASE2-2026.md`](retired-buildroot/PHASE2-2026.md) | 2026 (ano no caminho) | histórico aposentado | Ver `retired-buildroot/README.md`; sem autoridade atual. |
| [`retired-buildroot/README.md`](retired-buildroot/README.md) | — | histórico aposentado | Ver `retired-buildroot/README.md`; sem autoridade atual. |
| [`retired-buildroot/SURFACE-IPROUTE2-PARITY-2026.md`](retired-buildroot/SURFACE-IPROUTE2-PARITY-2026.md) | 2026 (ano no caminho) | histórico aposentado | Ver `retired-buildroot/README.md`; sem autoridade atual. |
| [`shared-sync-core-446625ed.json`](shared-sync-core-446625ed.json) | — | ambíguo — validar | Sem data no caminho; não classificar como prova viva sem validação do owner/dono. |
| [`stable-v4-lidermix-readonly-preflight-2026-10-11.md`](stable-v4-lidermix-readonly-preflight-2026-10-11.md) | 2026-10-11 | histórico datado | Prova/registro datado; não define estado atual (autoridade nível 7 em `docs/README.md`). |
| [`stable-v4-operator-source-freeze-2026-10-11.md`](stable-v4-operator-source-freeze-2026-10-11.md) | 2026-10-11 | histórico datado | Prova/registro datado; não define estado atual (autoridade nível 7 em `docs/README.md`). |
| [`storage-quota-historical-deployment-claims-2026-10-26.json`](storage-quota-historical-deployment-claims-2026-10-26.json) | 2026-10-26 | histórico datado | Prova/registro datado; não define estado atual (autoridade nível 7 em `docs/README.md`). |
| [`store-preview-2026-10-14/README.md`](store-preview-2026-10-14/README.md) | 2026-10-14 | histórico datado | Prova/registro datado; não define estado atual (autoridade nível 7 em `docs/README.md`). |
| [`store-preview-2026-10-14/browser-results.json`](store-preview-2026-10-14/browser-results.json) | 2026-10-14 | histórico datado | Prova/registro datado; não define estado atual (autoridade nível 7 em `docs/README.md`). |
| [`store-preview-2026-10-14/desktop-argila.jpg`](store-preview-2026-10-14/desktop-argila.jpg) | 2026-10-14 | histórico datado | Prova/registro datado; não define estado atual (autoridade nível 7 em `docs/README.md`). |
| [`store-preview-2026-10-14/mobile-grafite.jpg`](store-preview-2026-10-14/mobile-grafite.jpg) | 2026-10-14 | histórico datado | Prova/registro datado; não define estado atual (autoridade nível 7 em `docs/README.md`). |
| [`surface-repository-cutover-2026-10-23.md`](surface-repository-cutover-2026-10-23.md) | 2026-10-23 | histórico datado | Prova/registro datado; não define estado atual (autoridade nível 7 em `docs/README.md`). |
| [`surface-runtime-lock-refresh-20260924.json`](surface-runtime-lock-refresh-20260924.json) | 2026-09-24 | histórico datado | Prova/registro datado; não define estado atual (autoridade nível 7 em `docs/README.md`). |
| [`trust-transition-v1-ci-proof-2026-09-21.json`](trust-transition-v1-ci-proof-2026-09-21.json) | 2026-09-21 | histórico datado | Prova/registro datado; não define estado atual (autoridade nível 7 em `docs/README.md`). |
| [`web-account-runtime-2026-10-16.json`](web-account-runtime-2026-10-16.json) | 2026-10-16 | histórico datado | Prova/registro datado; não define estado atual (autoridade nível 7 em `docs/README.md`). |
| [`web-canonical-host-cutover-postflight-2026-10-16.md`](web-canonical-host-cutover-postflight-2026-10-16.md) | 2026-10-16 | histórico datado | Prova/registro datado; não define estado atual (autoridade nível 7 em `docs/README.md`). |
| [`web-canonical-host-cutover-preflight-2026-10-16.md`](web-canonical-host-cutover-preflight-2026-10-16.md) | 2026-10-16 | histórico datado | Prova/registro datado; não define estado atual (autoridade nível 7 em `docs/README.md`). |
| [`web-central-reference-2026-10-11.json`](web-central-reference-2026-10-11.json) | 2026-10-11 | histórico datado | Prova/registro datado; não define estado atual (autoridade nível 7 em `docs/README.md`). |
| [`web-layout-reference-2026-10-10.json`](web-layout-reference-2026-10-10.json) | 2026-10-10 | histórico datado | Prova/registro datado; não define estado atual (autoridade nível 7 em `docs/README.md`). |
| [`windows-aura-cpu-10s-2026-10-29.md`](windows-aura-cpu-10s-2026-10-29.md) | 2026-10-29 | histórico datado | Prova/registro datado; não define estado atual (autoridade nível 7 em `docs/README.md`). |
