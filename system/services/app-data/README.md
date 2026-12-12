# App Data service foundation

`ordax.app-data/1` is the app-facing boundary for private device-local state owned by independently delivered applications.

It is intentionally **not** Memory, File Space, Account Sync, credentials storage, or a generic filesystem escape hatch.

## Identity and isolation

A runtime creates a bound App Data port for exactly one `(publisherId, appId, device)` partition. App calls never supply a different `appId` or publisher on individual operations.

The runtime port is an operational capability: possession of the injected port permits bounded mutation of that one partition. A package, catalog entry, Store UI, manifest, model output, or SDK descriptor does not create that capability.

Production `publisherId` must be derived from the verified package/install owner. It is not accepted as a self-claim from the app request body.

## State model

The v1 app-facing model is a bounded key/value partition of opaque bytes with a partition-wide monotonic revision. Every mutation is compare-and-swap against that revision. Hard protocol ceilings are safety bounds, not subscription quotas. Owner profile decision: the in-memory store defaults to those ceilings themselves (64 MiB per partition, 4096 keys, 1 MiB per value) — there is no lower 8 MiB product quota barring the owner's own apps; the ceiling is the disk-fill protection. A caller may still pass a smaller explicit quota.

The Native owner does **not** rewrite a whole app snapshot for each change. Each hashed app partition contains a small authoritative manifest plus immutable SHA-256 content-addressed blobs. A mutation writes and verifies the new blob first and commits only by atomically replacing the manifest. Unreferenced blobs or temp files left by an interrupted write are never authoritative and are collected on a later successful mutation.

Reads and list operations do not materialize missing partitions. Mutations use a per-partition lock, fsync, atomic manifest replacement and directory fsync. Symlinks, permissive targets, corrupt manifests and blob digest mismatches fail closed.

**Recuperação da autoridade do manifesto:** a primeira operação de escrita preserva, antes de qualquer dado de aplicativo, um manifesto gênese vazio (revisão zero) confirmado em disco. Uma partição **já existente** sem `manifest.json` é tratada como corrompida e bloqueada; jamais é reinterpretada como recém-criada para aceitar `put`/CAS com revisão zero. Isso também protege o checkpoint da geração vazia quando o manifesto ativo desaparece. A ausência da partição inteira continua sendo o único estado inicial vazio válido para leitura, sem criação física. Uma interrupção durante a própria criação da partição, antes da persistência do manifesto gênese, também falha fechada na recuperação — exige intervenção explícita do owner, nunca reset automático de dados.

**Integridade física da partição:** o `lock` de uma partição existente não pode ser recriado quando ausente: outro processo pode ainda manter o bloqueio exclusivo no inode original, e um lock novo quebraria a exclusão mútua. O diretório `blobs/` também não pode ser recriado se desaparecer, pois o manifesto atual poderia continuar apontando para dados perdidos. Leitura, escrita e recuperação falham fechadas nesses casos, preservando o manifesto e o checkpoint para investigação e recuperação explícita pelo owner. Isso inclui a rota pública `get`/`list`: uma partição já existente sem `lock`, mesmo que o manifesto também tenha desaparecido, nunca pode ser apresentada ao aplicativo como uma revisão zero vazia. Somente a ausência completa da partição mantém a leitura inicial não materializada.

## Recuperação transacional interna do owner (candidata)

A geração inicial vazia (revisão 0) também pode ser preservada
antes da primeira gravação de dados; sua restauração exige CAS,
retorna a partição a zero chaves e avança a revisão monotônica.
Essa proteção evita exigir dados inventados para iniciar um update stateful.

O próprio owner Native agora dispõe das funções privadas
`create_app_data_checkpoint`, `restore_app_data_checkpoint` e
`retire_app_data_checkpoint`. Essas funções **não** são ações do
`ordax.app-data/1`, não são expostas pelo endpoint e não permitem que o
aplicativo solicite restauração. São peças de persistência para futura
orquestração segura pelo owner Native/State.

Cada partição mantém **um único manifesto ativo** e, no máximo, **um
checkpoint não autoritativo** (`checkpoint.json`) vinculado à identidade
da partição, à versão/commit de origem e ao manifesto exato salvo.
A gravação do checkpoint e a troca do manifesto são duráveis (fsync,
rename atômico); todos os blobs retidos são identificados e verificados
por SHA-256. Enquanto existir checkpoint válido, a coleta de lixo
considera os blobs apontados **tanto pelo manifesto ativo quanto pelo
checkpoint**. Alterações e exclusões comuns jamais podem descartá-los.

A restauração exige referência exata do release de origem, revisão
atual CAS, verificação completa dos blobs e avança monotonamente a revisão
do manifesto ativo. Interrupção antes ou depois do commit conserva uma
geração consistente. A aposentadoria do checkpoint só acontece por
chamada interna explícita e sincronizada; após fsync da remoção, o GC
pode liberar os blobs antigos. Pin inválido, symlink ou corrupção
bloqueiam mutações, sem descarte preventivo de dados.

**Inspeção privada, somente de leitura:** `inspect_app_data_checkpoint`
consulta a identidade vinculada, exige a revisão CAS esperada, verifica
todos os blobs da geração ativa **e** da geração retida sob `flock`
compartilhado e retorna os SHA-256 dos bytes efetivos de `manifest.json` (geração atual)
e `checkpoint.json` (geração retida), além das revisões e da referência
de release. Sob `flock`, os dois digests vinculam os conteúdos observados
na mesma inspeção e mudam quando o manifesto atual é confirmado. Não retorna valores/chaves
de aplicativos; o resultado declara explicitamente `authority: none`.
A inspeção não é ação do endpoint e não modifica dados. Sua validade é
pontual: quando o lock é liberado, a geração pode mudar. SHA-256 e
`sourceRelease` **não constituem assinatura Ed25519, autorização
do State owner ou lease de atualização**. A futura integração com o
writer Go deverá fazer verificação de confiança, travar sua transação,
vincular o owner da instalação e revalidar todos os dados imediatamente
antes de qualquer mudança de ativação.

**Prova cruzada com o atualizador oficial:** o workflow
`.github/workflows/area-tests.yml (area: native-app-data)` agora executa também regressões
reais em Go do mesmo writer `tools/runtime-component-channel`: upgrade
com estado inalterado, criação de novo estado persistente, prevenção de
upgrade sem caminho de retorno e rollback cuja faixa de leitura parece
compatível. Todos devem continuar bloqueados até existir recuperação de
State verificada e transacional. Esses testes protegem contra concessão
acidental de autoridade à inspeção diagnóstica; **não afirmam** que o
caminho de recuperação já foi conectado ao Go.

**Limites importantes:** o valor `sourceRelease` armazenado é uma
referência de correlação recebida pelo owner, **não uma assinatura
verificada nem autorização de instalação**. A ativação do componente Go,
a política de retenção, a confirmação da origem assinada, a interação
com processos abertos e a autorização para eventualmente reverter dados
do usuário **não estão conectadas a essas APIs**. Consequentemente,
o rollback de componentes com estado persiste bloqueado no writer Native.
A fronteira `/ordax/home` continua separada; isto não é backup de
arquivos pessoais.

## Barreira de manutenção do owner (pré-requisito para ativação transacional)

A função privada `hold_app_data_maintenance(identity, source_release,
expected_revision)` mantém o **mesmo `flock(LOCK_EX)` canônico** que
protege gravações e exclusões durante todo o escopo do coordenador.
Também bloqueia as rotas públicas `get` e `list`, pois `list_app_data`
agora adquire `flock(LOCK_SH)`, como já fazia `get`.
O escopo valida identidade, revisão CAS, integridade dos blobs atuais e
checkpoint retido **antes** de permitir a operação e expõe somente métodos
privados `checkpoint`, `restore`, `retire` e `revision`.
São os mesmos algoritmos do owner usados pelas operações individuais,
extraídos para helpers internos: não se tenta adquirir novamente um flock
por descritor diferente durante o escopo, evitando deadlock.

A manutenção termina e libera o lock mesmo em exceção. Checkpoints
permanecem armazenados se houver falha: **não são apagados nem
restaurados automaticamente**, porque a decisão de rollback depende da
assinatura e do resultado da ativação oficial. Testes com **outros processos**
verificam que `get`/`list`/`put` ficam bloqueados durante o escopo
e que um escritor com CAS antigo é rejeitado depois de uma recuperação;
outro processo consegue restaurar após uma falha do coordenador.

**Limites:** esta barreira não pausa processos fora do App Data,
arquivos em `/ordax/home`, outras fontes de dados nem os efeitos colaterais
de um app. Também não verifica a assinatura da versão nem assume o lock
do grafo de ativação Go. É um mecanismo que a orquestração confiável deverá
usar **depois de** comprovar a identidade do release e a quiescência real
do aplicativo e **enquanto** mantém a transação canônica do atualizador.
Não liberar os gates de upgrade/rollback stateful só por este escopo.

## Integração com o host Native e permissões antigas

O host `NativeAppDataHostServer`, que já vincula permissões a comprovantes
de instalação verificáveis, disponibiliza internamente o escopo
`hold_verified_app_data_maintenance(receipt_sha256, source_release,
expected_revision)`. Ele **não é uma rota HTTP**. A ordem é canônica:

1. Reabrir o comprovante de instalação pelo digest confiável que já estava
   vinculado no host; recusar comprovante diferente, ausente ou corrompido.
   **Antes de revogar**, exigir que `componentId` e `version` da referência
   de origem coincidam com `appId` e `sourceVersion` desse comprovante.
   Divergência não bloqueia nem desliga a permissão válida de outro release.
   Essa comparação é apenas um requisito de correlação: o comprovante não
   autentica o `sourceCommit` do slot assinado nem substitui o writer Go.
2. Revogar imediatamente a permissão opaca da versão antiga e impedir
   emissão de outra permissão para a mesma partição durante a manutenção.
3. **Aguardar o fim de todas as requisições já admitidas** dessa identidade,
   inclusive as que usaram uma permissão anterior à rotação do comprovante.
4. Só então adquirir o mesmo `flock(LOCK_EX)` do armazenamento Native,
   verificar CAS e integridade, e permitir checkpoint/restore/retire no escopo.
5. Liberar recursos ao sair, **sem reemitir** a permissão antiga. O owner
   confiável de instalação deverá validar a versão efetivamente instalada
   antes de emitir uma nova permissão pelo mecanismo existente.

Novas requisições HTTP com a permissão antiga recebem 404, sem entrar
no armazenamento. Os testes exercitam requisições simultâneas em threads,
a rotação de comprovantes, a drenagem e o **servidor HTTP real** antes e
depois da recuperação. Essa implementação mantém uma única autoridade
de armazenamento, um registro **efêmero** de permissões do host e o mesmo
arquivo de lock existente — não há estado de instalação paralelo.

**Fronteira ainda pendente:** a drenagem deste registro abrange as permissões
desse host Native, não encerra processos executáveis ou outros hosts por
si só. O `source_release` fornecido para correlação ainda **não** é
uma comprovação de assinatura vinculada ao slot e ao publisher. Supervisor
e writer Go devem garantir quiescência global e verificação Ed25519
sob transação canônica. Não há novo grant de update, tampouco rollback
stateful permitido por esta função.


## Um único host Native por boot

`native_app_data_runtime.py` (owner atual de emissão das capabilities
App Data) agora adquire antes de abrir a porta HTTP ou processar os recibos
o lock de kernel exclusivo e não bloqueante em
`/run/ordax-surface/native-host-instance.lock`. O diretório e o inode
precisam pertencer ao usuário executor, ser privados, não conter symlink nem
hardlink adicional. A referência ao inode é mantida até o fechamento
do processo, e o arquivo **não é apagado** no encerramento, prevenindo
duas instâncias com locks sobre inodes diferentes. Depois de um crash
ou SIGKILL, o kernel libera automaticamente o `flock`.

A segunda instância falha antes de montar o servidor, importar
recibos para o registro de bindings ou publicar qualquer capability
de composição. A trava é do **único processo de host** e não configura
novo SSOT de dados, estado de ativação, ponte de acesso à Store ou
autoridade de atualização. Os locks por partição continuam protegendo
a geração persistente; o writer Go continua sendo o proprietário
das decisões assinadas.

**Limite atual (não habilitar stateful):** o launcher
`system/surface/bin/ordax-surface` ainda cria o host HTTP e o encerra
no próprio `cleanup()`; também executa a limpeza de processos do
runtime gráfico na inicialização. Assim, esse controle previne duas
instâncias *vivas* de emissor, mas não faz o host sobreviver à parada
da Surface nem prova quiescência de processos de cada aplicativo.
O próximo cutover precisa transferir a propriedade do ciclo de vida
para o Supervisor antes de retirar o host da Surface, preservando o
handoff de boot e evitando que a limpeza do launcher mate o owner
vivo. Não existe atalho de flag para promover/retirar checkpoint.

As regressões exercitam exclusão entre processos reais, retomada após
morte abrupta, rejeição de diretório público, inode não privado,
symlink, hardlink e bloqueio antes da construção do servidor.

### Barreira de parada no Supervisor (Issue #1680)

Antes de iniciar outra geração da Surface e depois de `stop_surface()`,
o Supervisor tenta adquirir de modo **não bloqueante** o mesmo
`native-host-instance.lock` do owner HTTP. Isso cobre também o caso
em que o launcher morreu, `SURFACE_PID` já foi colhido, mas o processo
Native permaneceu órfão: o novo launcher não pode começar enquanto a
autoridade de App Data ainda estiver viva. A espera é limitada; contenção,
erro de `flock` ou inode simbólico/inesperado resultam em **falha fechada**.
O arquivo não é apagado. O applet BusyBox é comprovado na Base portátil
com sucesso e contenção de processos reais.

Esta barreira prova somente a **ausência de posse do lock no instante da
verificação**, não a ausência futura de qualquer processo ou efeito externo.
Não supervisiona aplicativos individualmente, não mantém o host vivo após
o reinício gráfico e não concede autoridade de transação stateful ao
Supervisor. A divisão de responsabilidade por mounts, processos e o
handoff privilegiado do WebKit continua necessária antes do cutover.

### Limpeza de handoff quando o Native host sai

O mesmo lock exclusivo de instância do Native host delimita também o arquivo
temporário `app-data-port-bindings.json`: antes de iniciar outro servidor,
o owner verifica o diretório privado e elimina qualquer bootstrap não
consumido deixado por uma geração anterior. Na saída normal ou em erro
de inicialização do listener, o owner elimina o arquivo restante **antes
de liberar** o lock. Uma instância concorrente que não adquiriu o lock
jamais toca o arquivo da instância ativa. Usa
`clear_app_data_port_bootstrap` do owner existente, com validação
de propriedade do diretório e `fsync`; não existe outra fonte de
permissões. Os testes exercitam arquivo obsoleto na entrada, arquivo
novo não consumido, falha depois da publicação e preservação do
arquivo quando outro host detém a autoridade.

Em `SIGKILL` ou queda de energia, nenhuma limpeza de usuário é
executável. O arquivo temporário poderá persistir até a próxima
instância, que o invalida **antes** de emitir novos bindings; por isso
a mera existência do arquivo nunca autoriza reativação de um app e
não substitui a prova de recuperação de App Data nem o processo
stateful de Supervisor/Go.

## Linearização de permissões com checkpoint persistente

A decisão do host que emite capabilities para uma versão autenticada usa
**os locks compartilhados já existentes** do App Data até a gravação final
no registro efêmero de permissões. Em lotes, a ordem de aquisição é
estável pelo SHA-256 da identidade da partição; nenhum novo lock,
registro de instalação ou fonte de estado é criado. A verificação
de recuperação pendente e a emissão da capability ficam no mesmo escopo
de locks, impedindo que um checkpoint seja confirmado entre as duas
operações para partições já materializadas. O mutex do registro de
permissões só é adquirido **depois** dos locks do armazenamento; o
coordenador de manutenção continua revogando/drenando no registro
**antes** de pedir lock exclusivo, evitando deadlock por requisições
em andamento.

Em partições nunca materializadas, a emissão não cria armazenamento:
não há lock existente para manter. Uma criação posterior de checkpoint
continua vedando imediatamente as operações App Data e as emissões
seguintes pelo owner persistente. Em nenhuma hipótese o token é
uma prova de slot assinado, de quiescência do processo ou de decisão
de ativação stateful; o writer Go mantém esses gates bloqueados.

As regressões exercitam as duas ordens de corrida real: checkpoint
confirmado antes da aquisição dos locks (lote inteiro recusado) e
checkpoint tentando confirmar após a aquisição (gravação bloqueada até
a decisão de permissão, seguida por recusa de uso e novas emissões).

## Transport

`native_app_data_endpoint.py` defines the typed JSON boundary, but it deliberately accepts the app identity as a trusted host argument rather than from JSON. Request bodies contain only `action`, keys, bytes and revisions.

`system/adapters/native/app-data.mjs` is an async adapter for an opaque runtime-injected endpoint. It verifies that the store cannot be retargeted after binding and never serializes publisher/app identity into requests.

The Native route is now wired by `native_app_data_host.py`. Verified current-boot install identities are bound to opaque capabilities by trusted composition, and apps receive only the typed `ordax.app-data/1` port. The opaque endpoint is not exposed in app context.

## Lifecycle

App payload lifecycle and user data lifecycle stay separate:

- install does not grant access to another publisher/app identity;
- update cannot destructively rewrite data in-place by default;
- uninstall preserves App Data unless the user separately requests data removal;
- reinstall can reuse preserved data only for the same trusted app identity and policy;
- app rollback does not silently rewind user data.

## Current status

Implemented and tested:

- in-memory reference store and bound public port;
- private atomic Native manifest/blob owner;
- typed endpoint helper with no request identity self-claims;
- async Native adapter using an opaque bound endpoint inside trusted composition;
- verified install/publisher binding and one-shot current-boot port injection;
- active Native host route for the trusted first-party composition;
- App SDK 1.6.0 publication of `ordax.app-data/1` without transport authority;
- crash/orphan, reboot, CAS, quota, corruption, symlink, content-integrity and isolation regressions;
- single-key updates do not rewrite unrelated values.

Still deliberately incomplete:

- independent install/update/rollback/reinstall lifecycle proof for external app packages;
- third-party realm/origin isolation and enablement;
- Store integration;
- Notes migration/cutover.

Notes remains the first migration candidate because its current specialized Native/Web persistence demonstrates why the platform needs a generic App Data boundary instead of one core endpoint per app.


### Admissão e manutenção anterior ao corte da versão

A rotação para novo receipt da mesma identidade é recusada enquanto existir
requisição antiga já admitida no host. Em lote, a recusa é atômica: nenhuma
capability nova é emitida. O owner de instalação deve drenar as requisições
antes de tentar novamente.

O host também rejeita `sourceCommit` ou revisão com forma inválida
**antes** de revogar a capability ativa, utilizando a validação do próprio
owner App Data. A checagem CAS e de integridade continua sob `flock`
exclusivo. Estas proteções não autenticam um slot Ed25519, não encerram
processos via Supervisor e não autorizam ativação ou rollback stateful.


### Recuperação não resolvida bloqueia todas as versões

O checkpoint persistente é uma **barreira de recuperação pendente**,
e não uma autorização de continuidade da versão antiga. Quando existe
um checkpoint não aposentado, o host recusa a emissão de **qualquer**
capability para a identidade correspondente, inclusive se o recibo
verificado declara exatamente a mesma versão. Isso também vale após
reiniciar o host, e lotes com identidades diferentes não admitem
concessões parciais.

O owner App Data aplica a mesma regra sob `flock` para todas as
operações `get/list/put/delete` já admitidas: mesmo uma capability
emitida **antes** da criação do pin recebe HTTP 409. Não há leitura
ou gravação de dados sob recuperação pendente. O bloqueio nasce da
presença do próprio `checkpoint.json`, não de um registro paralelo.
Somente a conclusão explícita e durável da decisão pelo owner confiável
pode aposentar o pin; uma inspeção, uma versão correspondente ou um
reinício **não** comprovam essa decisão.

Isso evita modificações durante uma janela de rollback ainda indefinida.
A política não substitui assinatura Ed25519, quiescência de processos
do Supervisor, locks do writer Go ou a transação de ativação/rollback:
o caminho stateful do Go continua fail-closed até estar integrado.

## Aposentadoria do checkpoint exige integridade completa

A operação privada de aposentadoria é irreversível para aquele horizonte
de recuperação. Antes de excluir `checkpoint.json`, o owner valida a
revisão CAS, a correspondência da release, a ordem das gerações e **os
bytes reais de todos os blobs ativos e retidos**, mantendo `flock(LOCK_EX)`
durante toda a operação. Qualquer byte corrompido impede a retirada
do checkpoint e preserva suas referências, sem coleta de lixo. Os testes
exercitam corrupção da versão corrente **e** dos blobs pinados, além
da recuperação posterior do estado intacto. Não há nova cópia de
estado nem segundo gerenciador de dados.

Esta verificação de integridade é necessária, mas não é autorização de
ativação, aprovação de health check ou decisão de rollback; estas
dependem dos owners do Supervisor e do writer Go.

## Aplicação obrigatória da barreira em todos os acessos de aplicativo

A verificação na emissão de capabilities é insuficiente: outro processo
pode criar um checkpoint depois da emissão. Por isso o handler tipado
`handle_app_data_request` exige sempre `app_access=True` no owner de
persistência para `get/list/put/delete`, sem parâmetro opcional de versão
ou possibilidade de omitir o controle pelo chamador do endpoint.
O owner valida o checkpoint **dentro do mesmo flock** da leitura ou
gravação e responde HTTP 409 para qualquer recuperação não resolvida,
sem alterar os dados. O registro efêmero de capabilities continua
dependendo de receipts verificados, mas não replica política de checkpoint.

As chamadas administrativas confiáveis do próprio owner continuam com
acesso privado sob lock e revisão CAS para fazer restauração e encerramento
explícitos; essas funções nunca são ações do endpoint do aplicativo.
Um checkpoint não autentica uma release nem autoriza rollback: somente
Go e Supervisor poderão concluir a transação depois de provarem
assinaturas, quiescência e integridade de estado.
