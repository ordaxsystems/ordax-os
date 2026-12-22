# OrdaX OS

Repositório oficial e canônico do sistema operacional OrdaX em `ordaxsystems/ordax-os`. A `main` é a autoridade do código; os limites entre OS, Apps, Runtime e Platform seguem `docs/contracts/repository-ownership.json`.

> **Status do repositório:** oficial, com migração concluída conforme `docs/contracts/repository-migration-status.json`.
>
> **Status do produto:** MVP em desenvolvimento/homologação. Uma release pública Stable/MVP, a aprovação de assinatura e a gravação física de USB/HD/SSD **não são autorizadas** pela promoção do repositório. Consulte `MVP.md` e `docs/PROMOTION-GATES.md` para os gates independentes.
>
> `washingtonmsdj/novo-ordax-os` permanece referência histórica, não uma segunda fonte de verdade ou destino de publicação.

**Acesso rápido:** [URGENTE — leia antes de trabalhar](URGENTE-LEIA.md) · [por onde começar](#leia-primeiro) · [documentação por assunto](docs/README.md) · [índice operacional de owners e fontes](docs/CURRENT-STATE.md) · [owner de cada repositório](docs/REPOSITORY-OWNERSHIP.md) · [planos classificados](00-PLANOS-PRIORITARIOS/REGISTRY.md).

## Integração dos repositórios

O OrdaX é um produto modular, não um conjunto de forks. Cada repositório possui uma responsabilidade; a composição Native é feita no `ordax-os` por contratos, locks e artefatos verificados. Consumidores não repetem pins transitivos: o Desktop consome uma composição OrdaX/OS, a Surface consome ports e Apps publica componentes/catálogo.

A regra operacional completa está em [docs/DEVELOPMENT-WORKFLOW.md](docs/DEVELOPMENT-WORKFLOW.md#integração-multi-repositório--composição-do-produto-2026-11-13) e a decisão em ADR-031 de [docs/DECISIONS.md](docs/DECISIONS.md). Owners independentes avançam em paralelo e só sincronizam quando uma nova revisão/artefato realmente precisa ser adotada.

## MVP e canais de produto

O alvo de lançamento, a divisão **Owner/Development vs Stable/MVP**, o modelo de atualização sem Git para usuário final e os gates mínimos de produto estão documentados em [MVP.md](MVP.md). Leia esse arquivo antes de trabalhar em pendrive, imagem de distribuição, releases, site, conta ou lançamento.

**Canais físicos (não confundir):** (1) **Stable/canonical** — sem promoção Stable nem distribuição pública e ainda sem imagem completa assinada desse canal; isso não nega a prerelease assinada registrada nos docs de release (ver `docs/RELEASE-MANIFEST.md`), que não é promoção Stable. ADR-032 continua valendo para esse canal. (2) **Owner Development** — imagem de 4 GB gravável via Rufus DD existe, não assinada, Secure Boot desligado; é ferramenta do dono, não release. Artefato, retenção de **1 dia** e credenciais semeadas: owner em [`docs/USB-DEV-IMAGE.md`](docs/USB-DEV-IMAGE.md) — baixar logo e apagar o artefato. (3) **Executor em disco descartável** — `system/surface/runtime/owner_disk_installer.py` existe (ver `docs/ARM64-AND-DISK-INSTALLER.md`); só escreve com autorização destrutiva explícita, frase exata e token do plano. Não há gravador físico OrdaX próprio nem instalador de distribuição.

## Continuidade do Intelligence entre OS, Web e aplicativos

Para trabalho em **OrdaX Intelligence**, comece por `docs/INTELLIGENCE.md`, use `docs/CURRENT-STATE.md` somente para localizar owners/fontes e confira contratos, source e PRs vivos. Para provenance dos checkpoints antigos de ChatGPT/plugin MCP, use o [snapshot histórico](https://github.com/ordaxsystems/ordax-os/blob/d4027cd6d4c2458b735946767043d6ba49526dad/INTELLIGENCE-HANDOFF.md); ele não é roteiro operacional. O chat dentro do Web e o conector usado no ChatGPT externo continuam fluxos distintos; source experimental não confirma disponibilidade real.

**Capability Fabric v1 já integrado:** consulte [docs/CAPABILITY-FABRIC.md](docs/CAPABILITY-FABRIC.md) para arquitetura, fronteiras, capacidades consumidas e critérios de aceite de Aura/Personal. O guia não concede ferramentas MCP nem grants; lacunas e disponibilidade atuais são confirmadas nos owners, source, contratos e recibos vivos.

## Planejamento e referências históricas

A classificação de planos ativos, adiados ou históricos pertence ao [registro único de planos](00-PLANOS-PRIORITARIOS/REGISTRY.md) e ao [roteiro de planejamento](00-PLANOS-PRIORITARIOS/ROADMAP.md). O antigo diário de consolidação de 14/11 foi arquivado em `docs/evidence/architecture-consolidation-history-2026-11-14.md`; é apenas proveniência histórica, não uma fila operacional. Os snapshots Git dos planos retirados da árvore ativa permanecem vinculados no Registry, sem reproduzir o conteúdo histórico nesta entrada.

Planos não definem estado nem autorizam implementação por si: prevalecem código, contratos, owners e recibos do destino; `docs/CURRENT-STATE.md` é apenas o índice para localizar essas fontes. `MVP.md` define escopo e aceitação; `docs/README.md` organiza a documentação. Não criar planos `v2`, `final` ou `novo` para responsabilidades já existentes.

## Um produto, modos evolutivos

**Família oficial de nomes:** OrdaX Web (navegador), OrdaX Mobile (Android/iOS, com layout para tablet), OrdaX Desktop (aplicativo para PC) e **OrdaX OS** (um único sistema, distribuído futuramente como imagem oficial completa e assinada para USB). OrdaX Studio é aplicativo, não uma sexta edição. O owner executável de nomes e versões por modo é [`system/contracts/product-family.mjs`](system/contracts/product-family.mjs); a política de disponibilidade e releases continua separada em seus contratos próprios. Não atribuir a clientes ainda não publicados uma versão imaginária.

A arquitetura do produto preserva os modos Web, Mobile, Desktop e OS sem forks; imagem de distribuição Stable assinada continua adiada por ADR-032. A imagem Owner Development gravável e o executor em disco descartável (acima) são ferramenta do dono, não distribuição.

```text
Boot e desenvolvimento -> imagem Owner Development gravável (Rufus DD, não assinada) + checkout vivo
Distribuição física Stable -> imagem completa assinada futura (não implementada)
Outros modos -> conforme disponibilidade/release autorizada
```

Instalação de distribuição e escrita destrutiva como produto foram retiradas do escopo Stable por ADR-032. O executor owner em disco descartável existe como ferramenta do dono e exige autorização destrutiva explícita no momento; não é instalador de distribuição nem writer público.

## Site publico

O site público pertence exclusivamente ao [módulo `site/` do `ordax-os/main`](site/). `site/public/` contém o frontend; `site/api/` reexporta as funções de Conta e OAuth de `api/` e `lib/` do **mesmo commit**, sem checkout externo nem cópias do gateway. O contrato `docs/contracts/public-site-source.json` fixa essa fonte. A produção `ordax.com.br` usa o projeto Vercel `ordax-os-public`, conectado ao monorepo; `ordaxsystems/ordax-site` foi arquivado para histórico somente. OrdaX Web permanece produto distinto. A publicação do bundle não autoriza cadastro, Conta integral, downloads ou Stable.

Enquanto identidade e catalogo de releases nao estiverem configurados, essas integracoes falham fechado e mostram estado indisponivel sem formularios ou downloads ficticios. Ver `docs/PUBLIC-SITE.md` e `docs/contracts/public-site.json`.

## Ownership dos repositórios

A divisão canônica entre **sistema, apps, runtime e infraestrutura remota** está em [docs/REPOSITORY-OWNERSHIP.md](docs/REPOSITORY-OWNERSHIP.md). Esse documento e o contrato `docs/contracts/repository-ownership.json` são a fonte única para decidir onde uma responsabilidade deve viver. Antes de mover código entre repositórios, criar novos serviços, connectors ou adapters, valide esse ownership.

## Principios

- `ordax-os/main` e a source authority **do código/contratos/composição pertencentes ao OS**; Desktop, Site e Surface pertencem ao OS; Runtime e Platform permanecem independentes conforme `docs/contracts/repository-ownership.json`.
- Pendrive/notebook sao alvos materializados.
- Codex e parceiro opcional, nunca requisito de source/build/release/instalacao.
- Builds nascem de receitas versionadas + CI + provenance/hash.
- Kernel e initramfs sao artefatos normais do pipeline canonico.
- O seed bootstrap não é uma imagem de instalação completa. `docs/contracts/portable-usb-v2.json` descreve somente o layout alvo/prova descartável; não fornece writer nem autoriza gravação. Use `docs/CURRENT-STATE.md` para localizar owners/contratos.
- O seed definido por `docs/contracts/physical-media.json` é somente bootstrap canonical. Separado dele, a imagem Owner Development gravável por Rufus DD existe (`docs/USB-DEV-IMAGE.md`); a imagem oficial Stable assinada continua proposta futura em `docs/proposals/ORDAX-OS-OFFICIAL-IMAGE-AND-RUFUS.md`.
- HOME e estado de usuario sao logicos; nao reintroduzir `ORDAX-HOME` como particao separada.
- O bootstrap mínimo reúne boot + kernel/initramfs + rede + aquisição/verificação de release + recovery.
- SSH, Remote Core e Control Plane nao sao requisitos do bootstrap nem do desenvolvimento diario.
- WSL, QEMU e toolchains locais nao sao requisitos do usuario final.
- Nada do repositorio antigo entra por copia em massa.
- Segredos/chaves privadas nunca sao versionados.
- Criptografia caseira e proibida.
- Escrita fisica exige gates, hashes, identidade de target e autorizacao explicita.

## Leia primeiro

Não existe leitura obrigatória dos 19 documentos para cada alteração. Comece pelo menor conjunto aplicável:

1. [`URGENTE-LEIA.md`](URGENTE-LEIA.md) e [`AGENTS.md`](AGENTS.md) — política DEV obrigatória (via ponteiro) e regras de trabalho e segurança; identifique o **owner** e o contrato afetado.
2. [`docs/README.md`](docs/README.md) — índice canônico por responsabilidade; abra apenas os documentos do domínio envolvido.
3. [`docs/CURRENT-STATE.md`](docs/CURRENT-STATE.md) e [`MVP.md`](MVP.md) — use o primeiro para localizar owners e fontes; confirme estado comprovado, entrega e gates nos contratos, código executado e recibos correspondentes.

Para mudancas entre repositorios, use [`docs/REPOSITORY-OWNERSHIP.md`](docs/REPOSITORY-OWNERSHIP.md) e [`docs/contracts/repository-ownership.json`](docs/contracts/repository-ownership.json). Para planejar ou classificar uma consolidacao, use `00-PLANOS-PRIORITARIOS/REGISTRY.md` e os owners canonicos correspondentes. Nenhum destes roteadores substitui codigo, contratos, estado ou gates.

## Estrutura principal e owners externos

```text
ordaxsystems/ordax-os
  boot/ + bootstrap/       # boot, kernel/base, acquisition, recovery
  system/
    contracts/             # contratos públicos/sistêmicos
    surface/               # host/runtime Native + visual SSOT same-commit (ui/, workspace/)
    apps/                  # catálogos/projeções/integração, não app source
    services/              # serviços/lifecycle do OS
    adapters/              # capability boundaries
    composition/           # composição verificada
  desktop/                 # host Electron/NSIS Windows, mesma main/composição OS
  tools/                   # producers/verifiers do OS
  docs/contracts/          # ownership, locks, distribuição e trust
  tests/

owners externos consumidos por contrato/artefato:
  ordax-apps               # apps removíveis + Forge/Studio
  ordax-intelligence       # source portátil de Intelligence
  ordax-runtime            # Runtime/Device Host local
  ordax-platform           # Control Plane/Product MCP/grants remotos
  site/                    # apresentação/distribuição pública no OS
```

Esta árvore é de **ownership/composição**, não uma exigência de checkout monorepo. Paths externos podem aparecer materializados no staging/release sem mudar de owner.
## Build autonomo

```text
alteração no owner correto
 -> integrar/testar proporcionalmente naquele repo
 -> produzir source/artefato verificável
 -> consumidor direto adota revisão apenas quando necessário
 -> composição CI resolve pins/locks exatos
 -> build apenas do impacto causal
 -> provenance + SHA-256
 -> artefato/candidato/release
```

O objetivo é que ChatGPT, outra IA ou qualquer desenvolvedor mantenha cada componente pelo seu owner/pipeline canônico sem depender de Codex e sem reconstruir dependências transitivas por rotina.

## Pendrive inicial

O bootstrap seed e a midia final preparada nao devem ser confundidos. A geometria exata deve sempre ser lida dos contratos atuais.

```text
USB minimo
 -> UEFI
 -> kernel/initramfs
 -> /ordax/bootstrap/entrypoint
 -> se current conhecido existe: boot offline
 -> senao: rede minima
 -> release HTTPS assinada
 -> verificar
 -> releases/<commit>
 -> current
 -> OrdaX completa
```

## Distribuição por imagem oficial + Rufus

O Creator e o gravador físico próprios foram retirados do OS. Para o dono, a imagem Owner Development já é gravável por Rufus DD (`docs/USB-DEV-IMAGE.md`). A direção Stable futura é publicar uma única imagem oficial completa e assinada gravável pela mesma ferramenta externa; essa ainda não está implementada, e o seed canonical é apenas bootstrap, não instalação completa.

A única proposta estrutural futura está em [ORDAX-OS-OFFICIAL-IMAGE-AND-RUFUS.md](docs/proposals/ORDAX-OS-OFFICIAL-IMAGE-AND-RUFUS.md). Ela não cria pacote, workflow, aplicativo ou autorização física. O OrdaX continuará proprietário da integridade, confiança, ativação, atualização e recuperação depois do boot; o Supervisor permanece o único Update Engine.

O estado atual deve ser confirmado no código executado, contratos consumidos, artefatos publicados e recibos do destino na revisão exata, junto aos gates de `docs/PROMOTION-GATES.md`; `docs/CURRENT-STATE.md` serve apenas para localizar os owners e pontos de entrada. Este README não replica flags de autorização física.
## Desenvolvimento

```text
editar no owner correto
 -> validar proporcionalmente
 -> integrar na main daquele owner
 -> produzir revisão/artefato
 -> continuar sem tocar consumidores compatíveis

quando um produto/canal precisar da mudança:
 -> consumidor direto adota revisão exata
 -> composição verifica contratos/proveniência
 -> somente os gates causais são executados
 -> destino recebe candidato verificado
```

Uma mudança de Surface não deve reconstruir kernel nem abrir PR Desktop por bookkeeping. Uma mudança de kernel não deve reconstruir Surface sem dependência real. Um app/Forge compatível pode avançar no `ordax-apps` sem alterar o OS até existir adoção real.

## Promocao

Promoção não é inferida de plano, README, build verde ou artefato existente. Os critérios vivos são exclusivamente os owners canônicos, contratos e evidências exigidas por eles.

O caminho esperado continua incluindo, conforme o modo e gate aplicável:

```text
source/build reproduzivel
 -> imagem oficial completa, quando implementada
 -> gravação externa pelo usuário
 -> UEFI/boot
 -> rede quando necessária
 -> aquisicao/verificacao de release
 -> known-good/rollback
 -> Surface compartilhada
 -> evidência física quando exigida
```

Até que cada gate seja promovido pelo owner correto, capacidades históricas ou futuras permanecem referência, não autorização.
