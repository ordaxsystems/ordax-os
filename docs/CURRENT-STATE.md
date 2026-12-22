# OrdaX - índice operacional de owners e fontes

> **Autoridade dos fatos:** código da revisão efetivamente integrada e instalada, contratos consumidos, artefatos verificáveis e recibos do destino. Este documento NÃO é um snapshot de versão, nem uma autorização de publicação; é somente um índice de navegação para localizar owners, fontes e tipos de comprovação. NÃO armazena flags, versões, status, resultados de prova ou autorizações. Consultar a main e o dispositivo a cada operação.
>
> Os antigos checkpoints acumulados neste arquivo eram históricos. Eles foram retirados do conteúdo ativo para impedir a reativação de arquiteturas e dependências descartadas. O histórico continua disponível pelo Git: git log --follow -- docs/CURRENT-STATE.md.

## Como verificar antes de agir

1. Comparar os SHAs de ordaxsystems/ordax-os/main, do produtor, do artefato entregue e do sistema fisicamente instalado. Nunca supor que coincidem.
2. Ler somente os contratos e locks realmente consumidos pelo código executado nessa revisão; registros históricos e documentos não substituem seus valores.
3. Verificar CI pelo commit e pela cobertura específica. Gates verdes não comprovam instalação, boot ou disponibilidade física.
4. Identificar a fase e o owner da falha antes de construir, atualizar ou corrigir um componente.

## Pontos de entrada canônicos existentes

| Escopo | Fonte executável | Comprovação necessária |
| --- | --- | --- |
| Boot e Pull Native DEV | bootstrap/initramfs/root/init, bootstrap/dev-base/ordax-pull, system/supervisor | Boot, Git, transação, saúde e recuperação no notebook |
| Base e entrega | system/services/base-update/agent.sh (owner contratual), system/services/base-update/dev_stage.py (canal dev), docs/contracts/base-update.json e docs/contracts/distribution-profiles.json (gate de ativação por canal) | Integridade, staging, ativação e recibos distintos |
| Desktop Windows | desktop/dev-update.cjs, system/adapters/desktop/update-observation.mjs | Nova revisão ativa e saudável após reinício independente |
| Surface | system/surface/bin/ordax-surface, docs/contracts/surface-source.json (contrato canonical/same-commit) | Identidade da composição, runtime e heartbeat reais |
| Forge App/Core, Forge MCP e Forge Git | ordaxsystems/forge (apps/forge e apps/forge-git) | Contratos, testes e CI no owner independente; validar compatibilidade com Runtime/Platform |
| Runtime Windows/device-host | ordaxsystems/ordax-runtime e seus consumidores no OS | Sessão, catálogo de capacidades, transport e grants verificáveis |
| Control plane/Product MCP + OAuth/grants remotos | ordaxsystems/ordax-platform | Atestação da autoridade; presença não equivale a permissão |
| Identidade/permissões estruturais | ordaxsystems/ordax-os (entrada platform em docs/contracts/repository-ownership.json) | Contrato de ownership vigente; presença não equivale a permissão |
| Conta MCP pública | site/public/assets/account-portal.js, lib/account-proxy-core.mjs, api/account-proxy.mjs, api/web-account-proxy.mjs, api/oauth-consent.mjs, infra/supabase/functions/ordax-account-gateway | Inventário de dispositivos, autoridade por dispositivo/app e revogação; rotas e limites em docs/PUBLIC-SITE.md |
| Intelligence/Capability Fabric | system/intelligence/ (mesmo commit do OS), docs/INTELLIGENCE.md, docs/CAPABILITY-FABRIC.md | Contratos e recibos do owner; descoberta não substitui grants nem atestação |
| Apps/Store | ordaxsystems/ordax-apps (source first-party/Studio) e composição no OS; ver docs/contracts/repository-ownership.json | Contratos, testes e CI no owner; validar composição no OS |
| Secure Boot/trust | docs/SECURE-BOOT.md, system/trust/ | Evidência e âncora conforme contrato/cerimônia do owner; não presumir âncora canônica |
| Local AI (owner-dev) | docs/LOCAL-AI-TUNING.md e owner/gate da issue correspondente | Recibo datado no owner/evidência; este índice não registra entrega nem prova |

## Arquitetura que não deve regredir

- Não restaurar bootstrap/dev-base/build.py nem bootstrap/stable-base/build.py: foram retirados da main. Não recolocar Alpine/APK ou provisionamento gráfico dinâmico como solução de boot.
- Um único Update Engine e política de integridade, ativação e rollback, sem updater paralelo fora do mapa contratual (docs/contracts/distribution-profiles.json): no canal owner-dev, aquisição normal em bootstrap/dev-base/ordax-pull, runtime em system/supervisor, base em system/services/base-update/agent.sh e health/promotion do Desktop em desktop/dev-update.cjs; no canal stable, aquisição normal em bootstrap/release-acquisition e base conforme o gate de ativação do contrato. Quem decide promoção em cada canal é o owner indicado nesse contrato, não este índice.
- O Pull no ambiente Native usa recuperação transacional. Stable/canonical segue sem imagem Stable pública/promovida nem gravador de distribuição após ADR-032; prereleases assinadas não são Stable. Separado disso, o canal do dono é descrito em `docs/USB-DEV-IMAGE.md` (só candidato de run verde é gravável; nunca chamar de Stable) e o executor owner em disco descartável em `docs/ARM64-AND-DISK-INSTALLER.md` (autorização destrutiva explícita). Árvores aposentadas são preservadas para diagnóstico, **não** reativadas.
- O initramfs já contém verificação e crescimento ext4. Não duplicar o serviço ou supor que editar a GPT aumenta automaticamente o filesystem.
- Conta, Ajustes, Sistema e Loja são funções proprietárias da composição Surface, não apps removíveis duplicados. Apps externos têm owners próprios.
- O Runtime executa ações autorizadas; sessão, clientes OAuth, grants remotos e vínculo são responsabilidades do control plane (ordaxsystems/ordax-platform), e identidade/permissões estruturais seguem o contrato de ownership no ordax-os. Discovery ou heartbeat não substituem readiness.
- Desenvolvimento não autoriza automaticamente promoção Stable, assinatura, acesso de produção ou gravação física.

## Builds, manutenção e limpeza

- Priorizar testes locais dirigidos ao código alterado; reutilizar cache e artefatos válidos.
- Kernel, Base, Surface e QEMU só devem recompilar quando houver dependência ou gate de impacto pertinente. Mudança em docs ou CLI não autoriza rebuild geral.
- Integrar PR validada, remover a branch integrada e limpar worktrees próprios quando estiverem limpos. Branch divergente, rescue e trabalho do Codex/Forge permanecem preservados até auditoria.
- Remover implementações sem consumidores do código ativo. Preservar histórico pelo Git em vez de manter compatibilidade executável fictícia.
- Não copiar SHAs ou status antigos para este documento: consultar o GitHub e o destino físico no momento do diagnóstico.

## Regras de comprovação antes de declarar conclusão

O Pull bem-sucedido no Desktop não homologa o ambiente Native do notebook. Wi-Fi não prova HTTPS ou Git. Capturar fase do Pull, erro, espaço, checkout, ativação e recibo do Supervisor no próprio notebook. O seed RAW canonical é apenas bootstrap e não há imagem Stable pública/promovida nem writer USB OrdaX de distribuição após ADR-032 (prereleases assinadas não são Stable); o canal Owner Development é separado, descrito em docs/USB-DEV-IMAGE.md, e não deve ser chamada de release/instalação Stable. Provas físicas vão para recibo datado no owner/evidência; este índice só ganha ponteiro de navegação, sem armazenar resultado de prova.

Referências operacionais: docs/README.md (hierarquia documental), docs/DEVELOPMENT-WORKFLOW.md, docs/contracts/repository-ownership.json, docs/contracts/distribution-profiles.json, MVP.md e docs/PROMOTION-GATES.md (promoção), código e testes no SHA inspecionado, manifestos publicados e recibos físicos. **Não acrescentar cronologias ou instruções oriundas de snapshots antigos neste índice.**
