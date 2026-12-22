# Baseline de Lançamento — OrdaX

Status: CANÔNICO PARA ESCOPO DE LANÇAMENTO

> Antes de trabalhar, leia também [`URGENTE-LEIA.md`](URGENTE-LEIA.md) (encaminhamento para a política DEV referenciada — regime em decisão, ver abaixo) e [`AGENTS.md`](AGENTS.md). Atualizado em 2026-12-21 (correções documentais factuais; regime de integração da `main` segue pendente de decisão do dono — ver `URGENTE-LEIA.md` e o contrato Forge no fim do `AGENTS.md`, sem precedência nova criada por esta edição).

> Compatibilidade documental: o arquivo continua se chamando `MVP.md` porque esse caminho é referenciado por agentes, contratos, documentação e histórico. **“MVP” como redução artificial do produto não é a estratégia ativa.** O fechamento operacional é feito por jornadas completas e independentes por owner/canal, com sincronização somente onde houver dependência real. Quando documentos antigos, nomes de profiles, contratos ou identificadores técnicos usarem `MVP`/`stable-mvp`, leia-os como nomenclatura histórica ou identificador de compatibilidade até uma migração específica, e não como autorização para reduzir o produto ou impor uma fila global.

Este arquivo define **o que pertence ao ciclo de lançamento do OrdaX**. Leia-o antes de trabalhar em lançamento, USB, Native, Surface, apps, Conta, Spaces, Intelligence, Studio, Runtime, Web, Mobile, Platform, distribuição ou monetização.

`docs/CURRENT-STATE.md` é somente um índice para encontrar o código e as autoridades de cada capacidade; **não contém estado comprovado, pins ou recibos atuais**. O que existe, foi habilitado e foi provado deve ser conferido no código executado, contratos consumidos, artefatos publicados e recibos do destino na revisão exata. Este arquivo define escopo e política; não transforma implementação incompleta em `PASS`.

## 1. Princípio central

O OrdaX não usa “produto mínimo” como justificativa para cortar, simular ou abandonar capacidades iniciadas. A entrega operacional é fechada por **jornadas completas de cada owner/canal**, que podem avançar em paralelo quando independentes; nenhuma modalidade vira fila global para as demais.

A regra de lançamento é:

> **Tudo que já foi efetivamente iniciado, incorporado ao produto, exposto ao usuário ou assumido como parte necessária de um fluxo do OrdaX deve ser levado a um estado funcional, seguro, integrado e coerente.**

Isso não significa esperar indefinidamente por toda ideia futura antes de lançar.

Também não significa cortar funcionalidades já iniciadas apenas para reduzir escopo.

O equilíbrio obrigatório é:

- concluir o que já faz parte do produto;
- não criar versões falsas ou reduzidas apenas para “caber no lançamento”;
- não transformar ideias ainda não iniciadas em bloqueadores automáticos;
- não manter mocks permanentes no lugar de capacidades que o produto realmente precisa;
- não atrasar um canal funcional por outra capacidade independente que ainda esteja em homologação;
- preservar segurança, integridade, privacidade, recovery e autoridade dos owners como gates reais.

## Modelo de fechamento operacional — jornadas paralelas por owner (2026-11-13)

**Decisão de execução:** OS, Desktop, Surface, Apps, Site e Intelligence podem avançar simultaneamente quando não existe dependência causal. A sincronização ocorre no ponto real de composição, publicação, instalação ou adoção de contrato/artefato. Nenhum canal precisa esperar outro apenas por ordem histórica de roadmap.

Cada canal mantém seu próprio critério de produto real. Para o **Desktop Windows**, continuam válidos os critérios antes definidos: instalador canônico realmente executado; Surface/OS/proveniência confirmados; Conta/Space quando o fluxo exigir; Loja com catálogo verificado; pelo menos um app real instalado/aberto/atualizado/removido quando essa jornada for declarada; atualização/recovery comprovados; prova física proporcional. Para o **OrdaX OS**, conclusão exige os artefatos canônicos, boot, health e recovery do runtime. O instalador Native e o gravador próprio foram retirados por ADR-032; a distribuição física futura depende da imagem oficial completa e assinada, ainda não disponível. Source/CI isolados não substituem provas do produto.

**Integração entre repos:** Desktop (`desktop/`), Surface (`system/surface/`), Intelligence (`system/intelligence/`) e Site público (`site/`) são módulos same-commit de `ordaxsystems/ordax-os`, sem pin de outro repositório; Apps, Runtime e Platform permanecem owners independentes que produzem componentes consumidos por contrato/artefato; o owner canônico do Forge segue em reconciliação (ver `docs/REPOSITORY-OWNERSHIP.md` §10). Dependências transitivas não são pinadas novamente pelos consumidores. Ver `docs/REPOSITORY-OWNERSHIP.md`, ADR-031 e `docs/DEVELOPMENT-WORKFLOW.md`.

Priorizar integração vertical funcional em cada jornada em vez de polimento, auditorias, documentação ou infraestrutura repetitivos. Executar primeiro no owner correto, validar proporcionalmente e integrar com gates aplicáveis. Nenhum atalho revoga assinatura, autenticação, autorização, integridade, update/recovery ou critérios do canal. Provas ficam como recibos no owner do artefato/canal e em `docs/evidence/` quando aplicável; `docs/CURRENT-STATE.md` apenas aponta para os owners e caminhos de comprovação.

## 2. Regra de inclusão no Baseline de Lançamento

Uma capacidade pertence ao Baseline de Lançamento quando pelo menos uma das condições abaixo for verdadeira:

1. existe implementação efetivamente iniciada no owner canônico;
2. a capacidade já aparece em um fluxo real entregue ou em construção para o usuário;
3. outra capacidade já iniciada depende dela para funcionar corretamente;
4. já foi assumida como parte do produto em contrato, owner, Surface, app, Runtime, Platform ou documentação canônica;
5. sua ausência deixaria um fluxo iniciado incompleto, enganoso, inseguro ou estruturalmente provisório;
6. uma referência de produto aprovada revela a necessidade de uma capacidade coerente com o OrdaX e a decisão de produto é incorporá-la ao sistema real.

Quando uma capacidade entrar por esses critérios, a resposta padrão não é “pós-MVP”. A resposta é **integrar corretamente ou registrar um bloqueio técnico real com próximo gate explícito**.

## 3. O que não entra automaticamente

Não são bloqueadores automáticos do lançamento:

- ideias somente conceituais que nunca foram iniciadas;
- expansões futuras sem dependência de um fluxo atual;
- polimento ilimitado depois que a experiência já está correta, acessível e consistente;
- integrações de terceiros ainda não assumidas pelo produto;
- variantes adicionais de uma capability que já possui uma versão segura e funcional;
- features experimentais que não foram reconciliadas com contratos e arquitetura do OrdaX.

Esses itens podem ser planejados, mas não devem transformar o lançamento em uma meta infinitamente móvel.

## 4. Implementado, integrado, homologado e disponível não são sinônimos

Toda capacidade deve preservar estados de maturidade explícitos:

```text
conceito
 -> contrato/owner
 -> implementação
 -> testes
 -> integração
 -> homologação no host/canal
 -> disponibilidade autorizada
```

Ter UI, código, contrato, branch, ícone, endpoint, build ou CI verde isoladamente não significa que a funcionalidade esteja disponível ao usuário.

Da mesma forma, uma capacidade ainda não homologada publicamente **não sai do escopo de desenvolvimento** apenas por ainda não poder ser exposta.

Nunca alterar um gate para fazer uma UI parecer funcional.

## 5. Um produto, múltiplos modos

O OrdaX é um produto com modos de capacidade compartilhando o mesmo domínio e owners:

```text
OrdaX Web
OrdaX Mobile
OrdaX Desktop
OrdaX OS — imagem oficial para USB
```

O perfil interno native-disk permanece reservado no runtime; não é uma edição, instalador ou entrega de produto. Não criar forks permanentes, backends paralelos ou domínios distintos para resolver diferenças de ambiente.

Diferenças legítimas pertencem a adapters, capabilities, profiles, configuração, canal de distribuição e políticas de autorização.

Uma modalidade não precisa bloquear outra quando são independentes. O modo USB pode evoluir no seu owner sem depender de uma instalação em disco. Native Disk foi retirado do Baseline de Lançamento por ADR-032; não manter uma etapa de instalação pendente como bloqueador.

## 6. Owner / Development e Stable

### Owner / Development

Pode usar ferramentas de engenharia necessárias ao desenvolvimento, incluindo checkout Git e diagnóstico detalhado, desde que essas ferramentas não se tornem dependências ocultas do produto final. Exceção: a recuperação/atualização offline do Owner Dev não pode depender de Git nem de rede (ex.: `git ls-remote` no notebook); o baseline funcional do Owner/Development Dev USB está detalhado no `AGENTS.md` §16.

### Stable

O usuário não depende de Git operacional, shell, Codex, ferramenta do desenvolvedor ou conhecimento interno para usar, atualizar ou recuperar o OrdaX.

Stable usa releases verificadas, health, conhecido-bom e rollback/recovery conforme os owners e contratos correspondentes.

Na jornada do usuário, o canal hoje quebra no primeiro passo — obter a imagem oficial completa assinada e gravá-la com verificação (§11) — e os passos seguintes (boot UEFI, First Run, Wi-Fi, Conta, Space/Profile, persistência após reinício e atualização/recovery) só contam como provados quando exercitados num único ciclo físico sobre o mesmo candidato final nomeado e congelado (commit, imagem e hashes), conforme `docs/PROMOTION-GATES.md`. Recibos de CI/QEMU ou do canal Owner Development não substituem esse ciclo, e até ele não há claim de Secure Boot, Legacy/CSM, compatibilidade universal nem de Stable pronto para usuários finais. Se atualização/recovery e suporte ao usuário final são requisito do primeiro lançamento ou escopo explicitamente adiado é decisão do dono, ainda pendente; esta seção não a antecipa.

Identificadores legados como `stable-mvp` podem continuar existindo tecnicamente até migração segura. O nome não redefine o escopo atual.

## 7. Regra para interfaces e concepts — incluindo Meridian

Referências visuais e concepts devem ser reconciliados com o produto real, não tratados apenas como decoração.

Para cada elemento ou funcionalidade presente em uma referência aprovada, classifique:

### A. Capacidade já existente

Conectar a UI ao owner, contrato, service, adapter e persistência canônicos existentes.

Não duplicar lógica.

### B. Capacidade ainda inexistente, mas coerente com o produto

Não apagar automaticamente a função do layout e não manter mock permanente.

Definir o owner correto e implementar a capacidade real, preferencialmente no fluxo:

```text
contrato/domínio
 -> owner/service
 -> adapter/persistência/backend quando necessário
 -> UI
 -> testes
```

Uma capability criada a partir dessa análise passa a integrar o Baseline de Lançamento quando for assumida pelo produto e iniciada no owner canônico.

### C. Capacidade válida, mas dependente de infraestrutura ainda bloqueada

Preservar a intenção de produto e apresentar estado honesto quando necessário. Não simular sucesso.

Registrar a dependência e o gate real. A capacidade continua no inventário e pode continuar sendo desenvolvida sem ser exposta antes da homologação.

### D. Elemento experimental que não pertence ao OrdaX

Não implementar apenas para copiar uma referência. Documentar a decisão quando necessário.

### Regra Meridian

Meridian é referência visual/produto conforme sua proveniência e decisões vigentes, **não uma segunda arquitetura**.

Não criar runtime, store, lifecycle, identidade, rede, preferências ou backend “do Meridian”.

Se a evolução do produto tornar um gate documental Meridian obsoleto, o correto é **atualizar/revalidar o gate e a documentação canônica na mesma frente**, e não ignorá-lo silenciosamente nem deixar um documento antigo bloquear indefinidamente uma decisão atual de produto.

## 8. Mocks e lacunas de backend

Mocks são permitidos em testes, previews e experimentos explicitamente identificados.

No produto real:

- não fingir login;
- não fingir conexão de rede;
- não fingir persistência;
- não fingir sync;
- não fingir instalação;
- não fingir conclusão de fluxo;
- não fingir disponibilidade de backend.

Quando a UI necessita de uma capacidade que ainda não existe, decidir primeiro se essa capacidade pertence ao produto.

Se pertence, implementar no owner correto.

Se depende de infraestrutura ainda não autorizada, mostrar estado indisponível/pendente de forma honesta e continuar a implementação no lugar correto quando possível.

## 9. Critério de bloqueio do lançamento

Uma capacidade bloqueia um canal/release quando sua ausência ou falha:

- impede o fluxo anunciado daquele canal;
- causa risco crítico de segurança ou privacidade;
- ameaça dados do usuário;
- viola integridade, assinatura ou autorização;
- impede boot, first-run, uso essencial, atualização ou recovery daquele modo;
- deixa uma funcionalidade explicitamente prometida naquele release falsamente funcional;
- quebra um contrato canônico necessário para o modo anunciado.

Uma capacidade independente em desenvolvimento **não bloqueia automaticamente** outro canal que já esteja completo e seguro.

Assim, o objetivo é evitar os dois extremos:

```text
ERRADO: cortar o produto até sobrar um MVP artificialmente pequeno.
ERRADO: adiar o lançamento até toda ideia futura estar pronta.
CERTO: concluir o produto já iniciado e liberar cada capacidade/canal quando seus gates reais passarem.
```

## 10. Primeiro uso, Conta e sessão local

A jornada de primeiro uso deve usar owners reais e só concluir quando seu owner canônico confirmar a conclusão.

Conta OrdaX e proteção local são responsabilidades distintas:

- **Conta OrdaX**: identidade online, autenticação, sessão, recuperação, sync e serviços autorizados;
- **sessão/bloqueio local**: proteção daquele dispositivo/sessão e funcionamento local/offline.

Não reutilizar senha da Conta como senha/PIN local por conveniência arquitetural.

A disponibilidade de uma Conta real não deve criar uma segunda identidade local paralela.

Quando o produto permitir uso offline, a indisponibilidade da nuvem não pode transformar o sistema em inutilizável.

Fluxos de login, cadastro, recuperação, PIN/senha local, privacidade, idioma, teclado, região e rede que já estiverem iniciados devem ser concluídos nos owners correspondentes, e não removidos para reduzir escopo. Cadastro público só abre após textos legais finais (Privacidade/Termos) aprovados e E2E same-origin provado; até lá, fail-closed.

## 11. USB, Native e distribuição por imagem

O USB é um modo de produto utilizável e não deve ser tratado apenas como instalador transitório.

O aplicativo OrdaX Creator e o gravador físico próprio foram retirados. A direção futura é distribuir uma imagem oficial completa, assinada e verificável, gravada por ferramenta externa como Rufus. Essa imagem ainda não está disponível: o seed atual é somente bootstrap e não comprova instalação completa, boot físico ou recuperação.

A única proposta futura está em docs/proposals/ORDAX-OS-OFFICIAL-IMAGE-AND-RUFUS.md. Ela não é implementação nem gate de lançamento. O OS continuará responsável pela verificação da release, boot, armazenamento, Supervisor, atualização, rollback e recovery. Nenhuma instalação Native em SSD/NVMe/HD é declarada disponível por esta mudança.

Native em SSD/NVMe/HD permanece sem disponibilidade pública. Retirar o Creator também retira a implementação de preparação/instalação Native associada; qualquer retomada exige uma proposta e homologação próprias, sem reintroduzir um segundo instalador ou updater.

Não usar uma opção de UI ou mudança documental para contornar integridade de imagem, identificação de mídia, preservação de dados ou provas de boot e recovery.

Três coisas distintas, sem confundi-las: (1) seed bootstrap atual (somente bootstrap, geometria em `docs/contracts/physical-media.json`); (2) layout-alvo Portable v2 (`ORDAX-ESP` 512 MiB + `ORDAX-DATA` exFAT, em `docs/contracts/portable-usb-v2.json`, ainda sem writer que o materialize — ver `AGENTS.md` §4); (3) distribuição futura por imagem oficial completa assinada + ferramenta externa como Rufus (proposta, ainda não disponível).

## 12. Surface, Apps, Intelligence, Spaces, Studio, Runtime e Platform

Tudo que já foi efetivamente iniciado nesses domínios deve ser inventariado e reconciliado com seus owners atuais.

Isso inclui, quando já iniciado ou assumido pelos owners atuais:

- Surface e experiência visual;
- apps first-party;
- OrdaX Intelligence e IA local;
- Conta e identidade;
- Spaces e Profile Packs;
- Store/distribuição;
- Network e colaboração;
- Studio;
- Runtime/Device Host;
- ferramentas e ações governadas;
- Web/Desktop/Mobile;
- serviços Platform e control plane;
- atualização, distribuição e recovery;
- segurança e privacidade.

A presença nesta lista **não declara que tudo está público hoje**. Disponibilidade continua capability-driven e baseada em prova.

Também não autoriza criar implementações duplicadas para “fechar rapidamente” uma feature. O inventário de itens iniciados mas deferidos vive no hub de planejamento `00-PLANOS-PRIORITARIOS/` (não canônico): ele não cria fila nem autoridade, e item deferido não bloqueia canal independente.

## 13. Segurança e integridade

Não são negociáveis para acelerar lançamento:

- autenticação e autorização corretas;
- isolamento entre usuários/Spaces;
- proteção de secrets e credenciais;
- consentimento para ações destrutivas;
- integridade e assinatura de artefatos onde exigidas;
- fail-closed para capacidades sensíveis;
- rollback/recovery onde o modo exigir;
- proteção contra conclusão falsa de operações;
- logs e diagnósticos sem vazar secrets;
- source authority e owners únicos.

“Lançar sem atrasar” nunca significa aceitar uma gambiarra de segurança.

## 14. Atualizações e evolução depois do lançamento

O lançamento não congela o OrdaX.

Uma capacidade pode receber melhorias posteriores sem que isso signifique que estava incompleta no lançamento, desde que a versão publicada já seja funcional, segura, coerente e honesta sobre seus limites.

Depois do lançamento, novas capacidades continuam entrando por owners canônicos e atualizações verificadas.

Não usar “vamos atualizar depois” para justificar fluxo quebrado, mock permanente, perda de dados, falsa autenticação ou feature iniciada sem implementação mínima coerente.

## 15. Monetização

Monetização não deve ser inventada apenas para fechar o lançamento.

Preço, tiers, quotas e limites comerciais exigem decisão própria.

A arquitetura pode possuir entitlements e capacidades premium sem que exemplos ou defaults internos se tornem automaticamente política comercial pública.

Perfil da conta, Space, Profile Pack e entitlement continuam conceitos diferentes e não devem ser fundidos por conveniência de UI.

## 16. Regra para documentação e planos antigos

Documentos e planos históricos que usam as expressões:

- `MVP`;
- `pré-MVP`;
- `pós-MVP`;
- `MVP-only`;
- `depois do MVP`;

não têm autoridade para retirar automaticamente uma capacidade já iniciada do Baseline de Lançamento.

Ao tocar uma frente afetada:

1. compare o texto antigo com este documento, os owners e contratos atuais; use `docs/CURRENT-STATE.md` somente para localizar as fontes;
2. preserve evidência histórica;
3. atualize a documentação ativa quando houver conflito real;
4. não faça limpeza massiva de nomes/IDs técnicos sem necessidade, para evitar regressão;
5. não mantenha uma restrição antiga apenas porque ainda existe a palavra `MVP` em algum arquivo.

## 17. Regras para agentes e próximos chats

- `main` é a source authority;
- ler `AGENTS.md` e a documentação obrigatória antes de alterar;
- não duplicar owner, backend, store, adapter ou fluxo;
- concluir capacidades já iniciadas em vez de descartá-las por “escopo de MVP”;
- não transformar toda ideia futura em requisito de lançamento;
- não reduzir front-end para esconder backend incompleto quando a capacidade deve existir;
- implementar backend/owner correto quando uma capability válida estiver faltando;
- mocks somente em teste/preview explicitamente identificado;
- preservar gates técnicos reais e fail-closed;
- não anunciar função futura como disponível;
- não declarar prova física quando houve somente CI/emulação;
- não reconstruir kernel ou artefatos não afetados sem dependência real;
- mudanças de UI não devem disparar builds de Base/kernel sem motivo técnico;
- preservar SSOT e evitar documentos paralelos;
- preferir solução estrutural limpa a paliativo;
- quando uma decisão de produto tornar uma restrição documental obsoleta, reconciliar a documentação canônica em vez de ignorá-la.

## 18. Critério prático de encerramento do Baseline de Lançamento

O Baseline de Lançamento está suficientemente fechado quando:

1. os fluxos anunciados para cada canal publicado funcionam ponta a ponta;
2. capacidades iniciadas não permanecem como shells vazios ou mocks de produção;
3. capacidades ainda não publicáveis possuem implementação isolada e gate real conhecido, sem mentir para o usuário;
4. segurança, privacidade, atualização e recovery dos modos publicados estão provados;
5. não existem duas autoridades para a mesma responsabilidade;
6. documentação, contratos e source não contradizem materialmente o produto entregue;
7. itens futuros ainda não iniciados podem continuar evoluindo sem impedir a publicação do que já está completo.

Gates abertos por canal e prova exigida vivem em `docs/PROMOTION-GATES.md` (e nos owners/recibos de cada canal), exceto Desktop Windows, cujos gates vivem no perfil `windows-desktop` (`docs/contracts/distribution-profiles.json`) e nos seus owners; esta lista não declara nenhum canal pronto nem substitui aqueles gates.

## 19. Autoridades relacionadas

Consultar sempre, conforme a frente:

- `URGENTE-LEIA.md` (encaminhamento para a política DEV referenciada — regime em decisão, ver cabeçalho);
- `AGENTS.md`;
- `docs/DEVELOPMENT-WORKFLOW.md`;
- `docs/CURRENT-STATE.md`;
- `docs/README.md`;
- `docs/ARCHITECTURE.md`;
- `docs/PRODUCT-MODES.md`;
- `docs/PROMOTION-GATES.md`;
- `docs/DECISIONS.md`;
- `docs/ACCOUNT-SYNC-AND-PLANS.md`;
- `docs/PHYSICAL-MEDIA.md`;
- `docs/PUBLIC-SITE.md`;
- `docs/UPDATE-NOMENCLATURE.md`;
- `docs/CAPABILITY-FABRIC.md`;
- `docs/VERSION-GOVERNANCE.md`;
- contratos machine-readable correspondentes em `docs/contracts/`.

Este arquivo é o **SSOT de escopo do Baseline de Lançamento**. Estado atual, flags, versões, disponibilidade e provas permanecem nos owners, manifests, contratos e recibos do destino; `docs/CURRENT-STATE.md` é somente um índice de navegação e não recebe esses valores.
