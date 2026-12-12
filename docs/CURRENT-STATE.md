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
| Base e entrega | system/services/base-update/dev_stage.py e seu canal | Integridade, staging, ativação e recibos distintos |
| Desktop Windows | desktop/dev-update.cjs, system/adapters/desktop/update-observation.mjs | Nova revisão ativa e saudável após reinício independente |
| Surface | system/surface/bin/ordax-surface, docs/contracts/surface-source.json quando realmente consumido | Identidade da composição, runtime e heartbeat reais |
| Forge App/Core, Forge MCP e Forge Git | ordaxsystems/forge (apps/forge e apps/forge-git) | Contratos, testes e CI no owner independente; validar compatibilidade com Runtime/Platform |
| Runtime MCP | ordaxsystems/ordax-runtime e seus consumidores no OS | Sessão, catálogo de capacidades, transport e grants verificáveis |
| Identidade e grants | ordaxsystems/ordax-platform | Atestação da autoridade; presença não equivale a permissão |
| Conta MCP pública | site/public/assets/account-portal.js, lib/account-proxy-core.mjs, infra/supabase/functions/ordax-account-gateway | Inventário de dispositivos, autoridade por dispositivo/app e revogação; rotas e limites em docs/PUBLIC-SITE.md |

## Arquitetura que não deve regredir

- Não restaurar bootstrap/dev-base/build.py nem bootstrap/stable-base/build.py: foram retirados da main. Não recolocar Alpine/APK ou provisionamento gráfico dinâmico como solução de boot.
- Um único Update Engine e política de integridade, ativação e rollback. Desktop e OS Native preservam seus adapters; o Supervisor é o único owner de atualização, sem outro updater.
- O Pull no ambiente Native usa recuperação transacional. Stable/canonical segue sem imagem assinada nem gravador de mídia após ADR-032; separado disso, a imagem Owner Development gravável (`docs/USB-DEV-IMAGE.md`) e o executor owner em disco descartável (`docs/ARM64-AND-DISK-INSTALLER.md`, autorização destrutiva explícita) existem como ferramenta do dono. Árvores aposentadas são preservadas para diagnóstico, **não** reativadas.
- O initramfs já contém verificação e crescimento ext4. Não duplicar o serviço ou supor que editar a GPT aumenta automaticamente o filesystem.
- Conta, Ajustes, Sistema e Loja são funções proprietárias da composição Surface, não apps removíveis duplicados. Apps externos têm owners próprios.
- Runtime MCP executa ações autorizadas; sessão, clientes OAuth, grants e vínculo são responsabilidades da Platform. Discovery ou heartbeat não substituem readiness.
- Desenvolvimento não autoriza automaticamente promoção Stable, assinatura, acesso de produção ou gravação física.

## Builds, manutenção e limpeza

- Priorizar testes locais dirigidos ao código alterado; reutilizar cache e artefatos válidos.
- Kernel, Base, Surface e QEMU só devem recompilar quando houver dependência ou gate de impacto pertinente. Mudança em docs ou CLI não autoriza rebuild geral.
- Integrar PR validada, remover a branch integrada e limpar worktrees próprios quando estiverem limpos. Branch divergente, rescue e trabalho do Codex/Forge permanecem preservados até auditoria.
- Remover implementações sem consumidores do código ativo. Preservar histórico pelo Git em vez de manter compatibilidade executável fictícia.
- Não copiar SHAs ou status antigos para este documento: consultar o GitHub e o destino físico no momento do diagnóstico.

## Regras de comprovação antes de declarar conclusão

O Pull bem-sucedido no Desktop não homologa o ambiente Native do notebook. Wi-Fi não prova HTTPS ou Git. Capturar fase do Pull, erro, espaço, checkout, ativação e recibo do Supervisor no próprio notebook. O seed RAW canonical é apenas bootstrap e não há imagem Stable assinada nem writer USB OrdaX de distribuição após ADR-032; a imagem Owner Development gravável por Rufus DD é canal separado do dono e não deve ser chamada de release/instalação Stable.

Referências operacionais: docs/DEVELOPMENT-WORKFLOW.md, código e testes no SHA inspecionado, manifestos publicados e recibos físicos. **Não acrescentar cronologias ou instruções oriundas de snapshots antigos neste índice.**
