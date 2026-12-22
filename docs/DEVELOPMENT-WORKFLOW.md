# Development Workflow

Status: CANONICAL FOR PROTOTYPE
Revisado em: 2026-12-21 (auditoria documental; revisão documental, sem execução de código/CI).
Não prova: regime de proteção de `ordax-os/main` (decisão do dono pendente, issue #2011) nem ativação física em dispositivo.


## URGENTE — DEV direto e compilação por necessidade (2026-11-21)

**Regra transversal para todos os repositórios OrdaX:** editar → aplicar → executar → observar → corrigir. Trabalhar diretamente na main dos repositórios DEV quando autorizada; preservar as proteções atuais de ordax-runtime e os controles de promoção Stable/MVP. Não criar branches, PRs, builds, auditorias ou testes gerais por rotina. Validar só o impacto real. Documentação não dispara compilação. Git é a recuperação de código, não de dados pessoais ou partições.

Plano de execução: (1) remover builds de USB acionados por alterações de source atualizável; (2) separar fundação binária (kernel, drivers, bootloader, interpretadores, WebKit/bibliotecas) em artefatos independentes, reutilizando binários compatíveis; (3) tornar o checkout Git DEV no USB editável e persistente, com aplicação direta e reinício seletivo; (4) usar o mesmo Update Engine em ordax-pull e Supervisor, sem rebuild de mídia por rotina; (5) reduzir CI de todos os owners a validação causal, reservar homologação completa para mudanças que a exigem e promoções Stable/MVP. Não confundir DEV com produção; preservar autorização de dispositivos, dados, integridade e histórico. Esta é a política central, não copiar para outros repos.

**Prova física de atualização DEV:** para testar apenas o recebimento de uma revisão Git, registrar o SHA ativo no dispositivo, conferir o HEAD remoto de `main` e solicitar a atualização pelo mecanismo canônico (`ordax-pull` ou Ajustes). Confirmar separadamente descoberta, aplicação e SHA ativo após o ciclo de saúde; presença de um commit no GitHub, download ou CI verde não comprovam ativação física. Uma revisão exclusivamente documental é suficiente para testar a descoberta de HEAD, mas não comprova atualização de binários ou reinício de serviços. Não recompilar a base ou regravar a mídia para essa prova sem impacto causal.

## Autonomia operacional transversal — Owner/Development (2026-11-19)

**Regra única para todo o ecossistema OrdaX, inclusive novos repositórios.** Enquanto o destino for um dispositivo/instalação **Owner/Development** autorizado, privilegiar operação contínua, implementação imediata e automação real. Esta regra abrange OS, Desktop, Runtime, MCP, Platform, Surface, Apps/Forge, Site e os serviços do produto. Não significa publicar o perfil DEV nem criar outra autoridade técnica: cada owner implementa seu próprio comportamento pelo contrato existente, sem duplicar a política de execução.

**Experiência DEV esperada:**
- **Autorização reutilizável:** depois da escolha explícita do proprietário para uma instalação, computador, cliente e escopo, reutilizar o vínculo/grant persistente até revogação ou mudança material de capacidades. Não exigir confirmação por clique, comando, arquivo, tarefa, nova conversa ou reinício quando a operação já está coberta pela autorização; exibir com precisão quando houver uma aprovação realmente nova. Não confundir *presença*, *descoberta* e *permissão de executar*.
- **Capacidades reais:** oferecer terminal, arquivos, processos, UI, atualização, instalação e diagnóstico que o destino DEV já implementa, pelo executor/contrato canônico. Remover allowlists redundantes e exigências artificiais somente dentro das permissões que o proprietário efetivamente concedeu. Não criar segundo executor, banco, grant, prompt de consentimento ou fallback silencioso para suprir uma lacuna.
- **Continuidade automática:** iniciar/recuperar Runtime e serviços pelo Supervisor/host correto, preservar configuração e destino atestados e reaproveitar resultados válidos entre sessões. Falhas operacionais recuperáveis devem produzir ação ou erro específico, não solicitação repetitiva de aprovação, simulação de sucesso ou redefinição do dispositivo.
- **Entrega rápida:** implementar a menor correção funcional no owner correto, usar Git como SSOT de código, reutilizar artefatos e cache, executar apenas testes ligados ao diff e integrar à `main` após os gates aplicáveis. Não converter mudanças client-only em rebuild do kernel, USB ou QEMU sem dependência real.
- **Recuperação adequada:** commits e rollback permitem recuperar código e releases verificáveis, mas **Git não recupera** dados de usuário, bancos, credenciais ou mídia física. Operações destrutivas nesses recursos exigem identidade de destino, escopo e preflight próprios; não presumir autorização com base no uso de um computador de desenvolvimento.

**Fronteira obrigatória:** `owner-development` já é o perfil de distribuição canônico em `docs/contracts/distribution-profiles.json`; `stable-mvp` é independente. Este documento é a regra operacional *transversal*, não um grant executável. Platform continua a autoridade de OAuth, vínculo de dispositivo e grants; Runtime/host controla acesso local e valida ações; OS/Supervisor controla lifecycle; cada owner mantém seus contratos de entrega. Autorizações externas do ChatGPT, GitHub, Windows/UAC, provedores e limites legais não podem ser removidas pelo código OrdaX. Não desabilitar segurança/atestado, isolamento entre usuários, integridade, recuperação, proteções atuais da `main` de `ordax-runtime` ou gates de publicação Stable/MVP. Nos demais repositórios, o proprietário autorizou remover requisitos administrativos de PR, aprovação e checks bloqueantes desnecessários para DEV, sem alterar permissões externas ou a publicação Stable. Nunca permitir que uma configuração DEV conceda acesso a ambiente público, contas de terceiros ou instalações não autorizadas.

**Aceitação funcional:** em destino DEV já autorizado, uma sequência de operações normais (ler, editar, compilar/testar o diff, instalar componente e observar resultado) ocorre sem prompts internos redundantes; o estado continua após reinício/nova conversa **quando houver vínculo de destino válido**; erros distinguem ausência de capacidade, Runtime offline, seleção ambígua e grant revogado. A promoção para Stable/MVP nunca herda essa autonomia por padrão.

## Regra operacional transversal — Evolução Rápida (DEV, 2026-11-04)

**Princípio:** entregar o que foi pedido primeiro; validar o resultado com o menor conjunto suficiente de provas, depois. Esta é uma regra de trabalho para todos os owners/repositórios OrdaX em desenvolvimento, inclusive quando o operador disser apenas `continue`. Não altera limites de segurança, gates obrigatórios de promoção ou autoridade de cada repositório.

1. **Localizar sem reabrir auditoria:** confirmar somente o owner, o arquivo/fluxo afetado, a revisão atual e o bloqueio concreto. Reutilizar diagnósticos, commits, testes e artefatos já válidos; não fazer inventário integral, pesquisa ou planejamento novo para uma tarefa simples.
2. **Executar imediatamente:** criar, editar, substituir ou remover no lugar canônico e fechar o menor fluxo funcional completo. Não gerar funcionalidades, registries, wrappers, documentação, tarefas ou infraestrutura adjacentes sem dependência comprovada. Se o pedido é escrever um alfabeto até Z, escrever um alfabeto até Z — não dez variações nem dez workflows.
3. **Validar depois, proporcionalmente ao impacto:** alterações triviais de texto/configuração exigem apenas checagem pertinente; código exige os testes direcionados da área afetada; integração exige smoke/E2E do fluxo alterado. CI amplo, rebuild de kernel/USB/Creator, testes físicos e repetição de suites só quando uma dependência real, contrato aplicável ou gate de merge/release exigir. Não criar workflow/teste novo para repetir cobertura existente.
4. **Encerrar a entrega:** corrigir a causa raiz de defeitos no escopo, verificar o resultado utilizável e integrar na `main` quando os gates aplicáveis permitirem. Evitar PRs/branches paralelas e pendências artificiais. Em `continue`, retomar a última mudança ou bloqueio real e avançar código/integração, não reiniciar relatórios.
5. **Conter desvios:** classificar CI vermelho alheio como externo somente após demonstrar que não depende do change set; corrigi-lo em seu owner sem transformar a tarefa atual em reforma de outro domínio. Melhorias opcionais não bloqueiam o objetivo; não criar fila paralela para elas.
6. **Comunicar entrega, não atividade:** reportar exatamente o que foi alterado, teste pertinente, revisão/PR e se está na `main`/remoto. Se impedido, identificar **um bloqueio concreto** e a ação necessária; nunca declarar finalizado o que só foi planejado ou documentado.

### Como decidir os testes sem atrasar a entrega

| Impacto real da mudança | Ação padrão em desenvolvimento |
| --- | --- |
| Texto, comentário, documentação, CSS ou ajuste visual isolado | Editar imediatamente; conferir o trecho/preview afetado, sem suíte completa, build de release ou novo workflow. |
| Código/comportamento de um único owner | Implementar no source canônico; executar testes existentes e direcionados; corrigir somente falhas causadas pelo diff. |
| Integração entre componentes | Concluir o fluxo vertical solicitado; depois executar smoke/E2E específico das interfaces modificadas. Reutilizar artefatos válidos. |
| Identidade, segurança, trust, dados, disco, boot, update, pagamentos ou promoção | Fazer antes da mutação os preflights realmente exigidos; depois aplicar testes e gates obrigatórios pertinentes. Não dispensar autorização nem integridade. |

### Ciclo de vida de checkouts DEV

- Reutilizar o checkout canônico do owner quando estiver livre. Criar worktree temporária somente por isolamento de trabalho concorrente ou necessidade técnica comprovada; nunca clonar novamente um owner nem usar repositório arquivado como fonte ativa.
- Worktree nunca vai para `/tmp` (tmpfs pequeno na VM de desenvolvimento; worktrees esquecidas lá enchem o `/tmp` e quebram frentes alheias): usar o workspace. Para as já presas em `/tmp`, `tools/dev/clean_tmp_worktrees.py` lista (dry-run) e, com `--apply`, remove só as limpas, antigas e sem processo — nunca sujas.
- Clone descartável de integração no PC (`integ*-clone`, `ordax-*-clone*`, `*.del-tmp`, `*-scratch*`) não fica para trás: a regra é 1 pasta por repositório em `Documents/GitHub`, na `main`. `tools/dev/clean_pc_clones.py` inventaria (dry-run por padrão, `--no-bytes` para inventário leve em PC ocupado) e, com `--apply`, remove só o que provar descartável — nome descartável, fora da pasta canônica, outra cópia do mesmo remoto sobrevivendo, árvore limpa, sem stash, sem commit/branch fora do `origin/main` local, sem worktree ligada, sem `index.lock`, sem arquivo de segredo no topo e antigo o bastante. Sujo, com stash ou com commit único é bloqueado nomeado: concluir/integrar ou salvar bundle antes, nunca apagar trabalho único. Pasta `*.del-tmp` sem `.git` é conteúdo desconhecido e nunca sai automática.
- Quem cria a worktree é responsável por encerrá-la na mesma entrega: verificar o estado local, a integração/publicação da revisão e a ausência de uso concorrente; remover com `git worktree remove` e conferir a ausência da pasta e do registro. Não deixar branches ou candidatos descartáveis como checkpoints operacionais.
- Se a criação for interrompida, tratar a worktree incompleta antes de criar outra. Não reconstruir o checkout apenas para descartá-lo. Verificar arquivos exclusivos, locks e links/junções; remover somente estruturas comprovadamente descartáveis. Nunca seguir uma junção durante a limpeza nem apagar o destino compartilhado. Usar `git worktree prune --dry-run` antes de limpar registros órfãos e limitar a operação a registros confirmados.
- Preservar worktrees de outras missões, vínculos do host, dados locais exclusivos, dependências canônicas e processos ativos. Se houver trabalho ainda não integrado, concluir ou publicar pelo owner correto antes de limpar; não reintegrar implementação obsoleta para justificar exclusão. Não criar outro serviço, registro ou rotina paralela de limpeza.

### Protocolo anti-loop e critério de parada

- **Sem preparação infinita:** uma verificação objetiva de estado/owner deve produzir uma alteração ou identificar um impedimento comprovado. Não reiniciar a mesma auditoria após um resultado sem mudança no source ou no ambiente.
- **Sem trabalho artificial:** não criar planos, RFCs, novos testes, workflows, relatórios, branches, PRs ou arquivos de evidência só para demonstrar diligência. Usar os instrumentos existentes; criar um novo apenas se a entrega ou uma obrigação concreta exigir.
- **Sem efeito cascata:** falha fora do diff não autoriza migrar a missão para outros domínios. Corrigir no owner certo quando for dependência real; caso contrário, manter escopo e registrar apenas o bloqueio indispensável.
- **Sem recompilar por hábito:** mudanças em client/Surface não disparam kernel/USB/QEMU por padrão; cache e resultados imutáveis aprovados devem ser reaproveitados.
- **Sem parar em análise:** ao descobrir a causa de um defeito em escopo, corrigir o código existente; não substituir a correção por explicação, issue ou documentação.
- **Sem concluir por aparência:** só marcar entregue quando existir diff/artefato real, validação proporcional e integração/publicação requerida; caso a proteção da main ou gate exigido impeça, informar PR, estado e único bloqueio verificável.
- **Em pedidos de continuação:** retomar a última mudança incompleta no mesmo owner/PR; não abrir etapa lateral nem reiniciar a investigação sem evidência nova.

**Exceções não negociáveis:** antes de uma ação que possa ser destrutiva, vazar dados, alterar identidade, permissões, trust, assinatura, atualização/recovery, pagamento ou promoção pública, executar os preflights e obter as autorizações pertinentes. Não burlar proteção de branch, checks realmente obrigatórios, rollback, integridade, segurança ou fail-closed. Quando há risco, a verificação preventiva necessária antecede a execução; não serve de justificativa para auditorias ou builds sem relação causal.

**Critério de sucesso:** o pedido produz um comportamento/artefato observável e validado no owner correto, não uma coleção de planos, evidências e workflows sem entrega.


## Integração multi-repositório — composição do produto (2026-11-13)

A separação de repositórios **separa ownership e ciclos de desenvolvimento; não separa o produto OrdaX em forks**. A integração normal deve ocorrer por contratos versionados, artefatos imutáveis e dependências diretas. Copiar source entre owners, coordenar HEADs idênticos ou fazer cada consumidor pinçar todos os repositórios transitivos recria um monólito distribuído e é proibido.

### Regra de dependência direta

- Surface visual e workspace pertencem a ordax-os, no mesmo commit Git dos servicos nativos. Desktop e apps não selecionam um segundo repo ou SHA visual.
- `ordax-apps` publica componentes/pacotes e catálogo pelos contratos existentes. A Surface apresenta estado e ações através dos ports do produto; não importa source de apps nem se torna autoridade de instalação.
- Intelligence pertence a `system/intelligence/` do próprio `ordax-os`, no mesmo commit da composição Native. Não clonar, sincronizar nem fixar SHA de `ordax-intelligence` em builds ou instalação.
- ordax-os e o compositor Native: host, servicos, Surface, lifecycle, contratos e verificacao de fontes externas restantes. A Surface pertence ao proprio OS.
- `desktop/` no `ordax-os` consome **a composição/candidato OrdaX verificável do mesmo commit** para o host Windows. Não integra Surface, Apps ou Intelligence separadamente quando esses componentes já são transitivamente selecionados pela composição do OS.
- `` consome artefatos de mídia OrdaX já produzidos e verificados. Não recompila kernel, Surface, Runtime, Apps ou Base para o usuário final.
- O Site público pertence ao módulo site/ do próprio ordax-os, com o mesmo commit Git e builder local. Consome somente catálogos e artefatos autorizados pelos owners e não participa da composição Native. A publicação Vercel mantém seu projeto e seus gates.
- Runtime/Control Plane permanecem owners independentes de suas capacidades e são consumidos por contratos públicos; composição nunca autoriza duplicar dispatcher, grants, OAuth ou controle local em outro repositório.

**Regra transitiva:** um consumidor fixa apenas sua dependência direta canônica. Se A compõe B e B compõe C, A não cria um segundo pin de C sem uma dependência direta real e documentada.

### Paralelismo por owner

Trabalhos independentes avançam simultaneamente. Um owner só espera outro no ponto em que realmente precisa consumir um novo contrato/artefato/revisão. Não transformar a existência de repositórios separados em uma fila global.

Exemplos:
- uma correção visual na Surface pode ser implementada e validada sem Desktop, kernel ou USB;
- Mudancas visuais na Surface usam o mesmo commit do OS e somente os gates de composicao aplicaveis.
- o Desktop só precisa de nova execução quando houver intenção de produzir/validar um novo pacote Desktop com aquela composição;
- - uma mudança isolada em Forge/app não exige alteração de Surface/OS se os contratos existentes já bastarem.

### Estados de conclusão

Não usar `merged` como sinônimo de produto entregue:

1. **Implementado** — source do owner alterado e validação proporcional aprovada.
2. **Integrado** — alteração incorporada à `main` canônica do owner.
3. **Entregável** — existe artefato/candidato/canal verificável quando essa responsabilidade exige distribuição.
4. **Produto concluído** — a jornada correspondente funciona no destino aplicável (por exemplo Desktop instalado, USB inicializado ou app realmente instalado/aberto).

O estado exigido depende do pedido. Uma correção interna pode terminar em Integrado; uma entrega de Desktop, USB ou instalação de app não pode ser chamada de concluída só porque o source foi mesclado.

### Anti-cascata

- Não abrir PR em vários repos apenas para “sincronizar” SHAs sem consumo real.
- Não manter SHA histórico em README como instrução operacional; consultar o lock, workflow, manifesto ou proveniência vigente.
- Não reconstruir upstream no consumidor. Reutilizar artefatos imutáveis e cache válidos.
- Não executar QEMU/kernel/USB para alteração client-only sem causalidade.
- Se a interface pública continua compatível, o producer pode avançar sem bloquear consumidores; a adoção ocorre quando o consumidor realmente precisar da nova revisão.
- Mudança incompatível exige evolução versionada do contrato e adoção explícita, não edição coordenada informal em múltiplos repos.

## Checkpoint histórico — Native MCP no Windows/Desktop DEV (31/10/2026)

**Atualização de handoff (04/11/2026):** o código do Capability Fabric v1
já foi integrado (OS PR #2406). Consultar
[`docs/CAPABILITY-FABRIC.md`](CAPABILITY-FABRIC.md) e o estado atual
antes de aplicar as instruções de 31/10 abaixo. Descoberta semântica
não significa execução MCP; OS #2400, Runtime, Platform, grants e
recibos reais mantêm gates próprios. **Este bloco preserva o histórico
DEV**, não autoriza substituir versões, instalar agentes ou repetir
processos enquanto não houver verificação do estado atual e owner.

**Missão registrada naquele checkpoint:** provar o mesmo `ordax-runtime` no OrdaX OS Desktop
instalado no Windows **e**, depois, no agente auxiliar Windows com outra
identidade Product Device. Esta formulação é evidência histórica de 31/10,
não prioridade atual nem autorização para repetir a missão.
A Platform, OAuth/grants, Worker e Supervisor existentes são as únicas
autoridades. Não criar Runtime, dispatcher, CLI, banco, sessão, workflow ou
instalador paralelo.
## Ponte Native Product — checkpoint histórico da PR #2400 (integrada em 04/11/2026)

Owners: ordax-os (Native Host, Supervisor e ponte autenticada);
ordax-runtime (dispatcher e ação Product Device);
ordax-surface (UI e appActivation existentes);
ordax-platform (Device, identidade, atestação e grants do cliente ChatGPT).
O MCP auxiliar Windows mantém identidade independente.
O histórico de testes locais abaixo é evidência do candidato daquela revisão.
A PR #2400 já foi integrada; não reabrir ou duplicar a ponte por causa deste
bloco. Readiness, recibos remotos e Store `CURRENT` devem ser verificados no
estado atual dos owners e contratos antes de qualquer ação.



**Estado local comprovado:**
- A Surface publica estado de aplicativo por appId, sem usar windowId.
- Apenas o Runtime Product recebe o token de acao; o Electron
  injeta credencial distinta para a propria Surface. Rotas
  desktop-surface-state, desktop-surface-command e
  desktop-surface-receipt negam clientes sem credenciais.
- ordax.surface.open aceita somente account/settings/system/store,
  usa appActivation e aguarda confirmacao da janela exibida.
  Em timeout, app nao instalado, grant ausente ou resposta falsa,
  retorna erro, nunca sucesso. Sem controle de janelas Windows.
  O reporte transitorio de HTTP 503 nao repete appActivation:
  o canal reenvia apenas estado ate o Host aceitar a observacao;
  uma confirmacao antecipada nao e aceita. O reporter agora espera
  a janela visivel antes de reconhecer a ativacao, sem repetir o
  publish se a Surface renderizar mais tarde; abrir a janela que ja
  esta ativa nao cria outra. Se nao abrir, o Host devolve HTTP 504
  sem confirmar uma acao inexistente. Prova integrada sobre HTTP
  loopback com tokens distintos e rejeicao de acesso indevido.
  Testes: 58 OS e 130 Surface.
- Runtime canonico sincronizado em
  d37149e96b8a6c26efeba4385e3fef3a227aceac (0.4.8), com source lock
  OS no mesmo SHA. Candidate Linux pós-merge: run 43570687048 / artifact
  14103998630; continua unsigned, source-only e sem autoridade de instalacao.
- Candidate Windows pós-merge: run 43571454760 / artifact 14104387935;
  ordax-product-agent.exe SHA-256
  5b41b527f0557b25a715b8c1c766a1b7c82383e1b99b31dd0cf08f17deeb66e3,
  19.549.060 bytes. Prova física isolada e self-test no slot DEV passaram
  sem Python, checkout, rede ou credencial e sem reinstalar Electron.
- O Supervisor GitHub atual observa readiness do mesmo Runtime por handoff
  launch-bound e nunca converte readiness em binding/grant. No estado físico
  atual o Product está fail-closed em device_not_enrolled e nenhum processo
  ordax-product-agent está ativo; restaurar matrícula é uma ação Owner separada.
- SSOT de evidencias: docs/evidence/desktop-runtime-windows-candidate-2026-11-14.json.
  Evidencias anteriores permanecem historicas e nao autorizam o slot atual.

**Gates por responsabilidade (02/11/2026):**
- Platform #333 ja foi integrada a main (bcb9c8e7), com
  ordax_surface_status e ordax_surface_open sob perfis de Owner
  ordax-surface-read/ordax-surface-control, nunca Computer Control.
- Runtime #306 ja foi integrado a main (f89ab01c), sem segunda
  implementacao de dispatcher. O pacote Windows valida a lista Native
  pelo mesmo product_action_scope, e todos os gates de codigo
  passaram. O executavel DEV instalado continua pinned pelo hash
  de evidencia OS, sem promocao silenciosa.
- Esta revisao OS usa os contratos Native e appActivation existentes:
  credenciais efemeras distintas, relatorios apos comandos, receipt
  quando o app montou realmente, timeout fail-closed e uma arvore
  de processos sob o Supervisor. Sem acesso aos arquivos/janelas
  Windows pelo Device OrdaX Desktop.
- O MCP publico ainda esta no catalogo antigo e sua publicacao requer
  check_mcp_release.py, Owner grants reais e E2E atestado.
  Nao reduzir gate, habilitar full-computer-control, inventar grants
  ou produzir outro Worker/Runtime. Progresso de runtime/Platform no
  Git remoto nao e prova de deploy nem de acao GPT.
- Melhorias de Home/Loja/Spaces/Aura so devem usar novas capacidades
  canonicamente autorizadas, nunca cliques do Windows como substituto
  do OrdaX OS. Preservar o fluxo First Run de outros proprietarios.
## Source model

`main` is the source authority for this prototype.

The intended daily loop is:

```text
edit source
  -> run affected tests
  -> preview in browser when Surface/app work is affected
  -> commit to main
  -> CI builds/verifies only affected owners
  -> publish/materialize a verified release or delta when applicable
  -> reconcile only the affected owner
  -> verify health/readiness
  -> record evidence
```

A full image rebuild, USB reflash or notebook reboot is not the default development action.

## Host independence

Development must not require WSL, QEMU, PowerShell, Bash or one desktop OS as a mandatory substrate.

Canonical tools must have portable cores. Host-specific adapters are allowed only for operations where the host OS genuinely controls access, such as raw disks, elevation or device enumeration.

QEMU is optional test infrastructure. It can improve disposable boot coverage, but source development and product correctness must not depend on its presence.

## Product targets

The same shared product source serves:

```text
Web preview / hosted Web
Mobile application
Desktop application
USB OrdaX
Native SSD/HD OrdaX
```

A normal Surface change should be visible through browser HMR before commit and then reach the applicable product modes from the same source commit. No manual Web-to-device port or copied UI fork is allowed.

## Phases

### Phase A - source-only

Work that can be completed without the notebook:

- architecture/contracts;
- shared Surface/apps/services;
- browser preview/HMR;
- Web/Mobile/Desktop capability adapters;
- provisioning core logic;
- release layout;
- security policy;
- unit/fixture tests;
- deterministic artifact tests;
- static image/filesystem verification;
- optional emulator-based tests when available.

### Phase B - physical bootstrap

Once provisioning, canonical release trust and pinned boot artifacts are proven against safe disposable/fixture targets:

- identify the physical USB independently from drive letters;
- require explicit destructive authorization;
- clean-provision the two-partition layout;
- install only the minimal pre-release bootstrap;
- verify physical bytes/layout/hashes;
- boot the notebook;
- prove UEFI boot + minimum network + signed release acquisition + verification + activation;
- prove recovery when first acquisition cannot complete.

SSH, Remote Core and Control Plane are not prerequisites for this phase.

### Phase C - live evolution

Once the notebook can safely consume verified releases:

```text
Git main
 -> build/test affected component
 -> publish release or delta
 -> OrdaX updater acquires it
 -> verify
 -> activate
 -> owner-local reconcile
 -> readiness/health evidence
```

Ordinary system changes must not require USB reflash, a remote shell or Codex. Boot/kernel/initramfs changes remain separately gated and may require a base update plus reboot.

Base-update evolution is now governed by `docs/contracts/base-update.json`: candidate kernel/initramfs bytes must stage only into an inactive A/B slot, use a one-shot systemd-boot candidate entry, leave the default/current entry untouched before health, and promote only after base heartbeat plus Surface health that is fresh (Surface heartbeat at most 90 seconds old and at most 30 seconds in the future, revalidated at the commit point) and never at or below the persisted anti-downgrade release-sequence floor. The promoted slot's current entry is written in counted form (three tries): on a later healthy boot of that same promoted slot, the runtime owner confirms the promotion (development channel: `dev_postboot_confirm.py`, run after the postboot promotion pass) and restores the plain current entry; a promotion whose counted tries are exhausted without confirmation falls back to the recovery entry for the previous slot, and a trial boot never confirms. The current contract/planner does **not** authorize ESP writes yet; disposable FAT32 and physical rollback proofs remain required.

## Branching

Prefer one permanent branch: `main`.

A temporary work branch is acceptable for isolated validation, but should be short-lived and integrated only after tests pass. Do not create a forest of long-lived feature branches as alternate source authorities.

A small work-in-progress budget (normally two or three active PRs per repository) is a review goal, not a hard cap or a reason to discard validated work. Keep one owner per responsibility and avoid parallel PRs implementing the same cutover.

The canonical `tools/ops/branch_hygiene.py` may prune an unchanged merged-PR head or a branch verified to have zero commits ahead of `main`, with exact SHA revalidation before deletion. **Closing a PR without merging does not by itself authorize deleting its branch**: exclusive commits must remain accessible for reconciliation or explicit archive. Open-PR heads, frozen release candidates and reserved refs remain excluded. Do not create additional branch pruners or manually force-delete unreviewed histories.

## Release model

Every deployed system version must be addressable by source commit.

Target shape:

```text
/ordax/releases/<commit>/
/ordax/current -> releases/<commit>
```

Rules:

- release directories are immutable after verification;
- activation is an atomic pointer/state transition;
- rollback selects a previously verified release;
- persistent mutable state never lives inside a release directory.

## Remote capability

Remote management is optional and is not part of the normal development/update path.

The normal path is repository/release driven:

```text
Git/GitHub
 -> build/test
 -> signed release or delta
 -> OrdaX updater
 -> verify
 -> activate
```

If a future product requirement justifies Remote Core or another remote-management capability, it must be delivered as a normal versioned release component behind explicit authorization. It must not become a hidden prerequisite for daily development, bootstrap, recovery or source authority. SSH remains optional and is not the default fallback.

See `docs/REMOTE-CONTROL.md` and ADR-007.

## Distribuição futura por imagem + Rufus

O Creator e o gravador próprio foram retirados. Não existe fluxo OrdaX de gravação de USB ativo. A proposta futura de imagem oficial completa e gravação externa está em docs/proposals/ORDAX-OS-OFFICIAL-IMAGE-AND-RUFUS.md; não é trabalho operacional até existir decisão explícita de retomada.

## Evidence

For changes that affect boot, storage, identity, optional remote access or release activation, record at least:

```text
SOURCE_SHA=
TESTS=
TARGET=
OPERATION=
RESULT=
PHYSICAL_WRITE=YES|NO
REBOOT_REQUIRED=YES|NO
```

Evidence is not a substitute for tests, but makes the state of the prototype auditable by another conversation or agent.

## When the native target is offline

Do not block source work that is independently testable. Continue contracts, browser preview, fixtures, static artifact validation and other host-neutral work. Mark real-hardware validation explicitly as pending.
