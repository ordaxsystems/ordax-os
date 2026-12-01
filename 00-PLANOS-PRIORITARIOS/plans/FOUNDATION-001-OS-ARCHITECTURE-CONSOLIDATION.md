# FOUNDATION-001 — histórico de consolidação

> **Status: HISTÓRICO / ENCERRADO COMO PLANO DE EXECUÇÃO.** O handoff extenso foi substituído pelas autoridades atuais da main e por ADR-032. Seu conteúdo anterior permanece recuperável no histórico Git deste arquivo; não execute checklists, SHAs, paths ou comandos do snapshot antigo.

## Resultado estrutural preservado

O OrdaX OS mantém uma única composição canônica, com owners claros:
- bootstrap/: boot, initramfs, kernel e aquisição de release.
- system/: serviços, Supervisor, adapters, composição e runtime.
- desktop/: host Electron/Windows e empacotamento.
- site/: site público e seu build independente.
- docs/contracts/: contratos machine-readable efetivamente consumidos.

Não manter cópias paralelas, producers/updaters duplicados ou compatibilidade sem consumidor real. Testar no owner da mudança e integrar a revisão validada à main.

## Aposentadoria do Creator e mídia física

ADR-032 encerrou o aplicativo Creator, seu Core, scripts e workflows exclusivos, o gravador físico e o instalador Native para SSD/NVMe/HDD. Não existe writer USB nem instalador Native ativo no source atual. O identificador native-disk permanece apenas reservado; não é uma instalação disponível nem um bloqueador do MVP.

A única direção futura de distribuição física está em docs/proposals/ORDAX-OS-OFFICIAL-IMAGE-AND-RUFUS.md. É uma proposta, não uma imagem implementada: o seed atual é somente bootstrap e não deve ser gravado como instalador completo. Não restaurar fluxos antigos nem tratar QEMU/RAW descartável como prova física.

## Autoridades atuais

- AGENTS.md — regras de trabalho e ownership.
- MVP.md — escopo do produto e critérios do lançamento.
- docs/README.md e docs/CURRENT-STATE.md — índice dos owners/fontes em uso.
- docs/DECISIONS.md — decisões aceitas, incluindo ADR-032.
- docs/DEVELOPMENT-WORKFLOW.md — fluxo de execução e integração.
- docs/contracts/ — contratos machine-readable mantidos pelos seus owners.

Este documento não estabelece status ou prova, não declara estado atual, não cria gates, não concede autorização e não deve gerar branches ou PRs próprios. Revalidar sempre a main, os owners e os artefatos efetivamente usados.
