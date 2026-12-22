# Checklist de QA manual — canal desktop-windows

> **Status:** checklist em branco (canal: desktop-windows). Marcar este arquivo
> **não** é a prova; a prova é a sessão física real executada com autorização
> expressa do dono, registrada num recibo por gate a partir dos moldes
> [`gate-2252.md`](gate-2252.md), [`gate-2251.md`](gate-2251.md),
> [`gate-2351.md`](gate-2351.md) e [`gate-2007.md`](gate-2007.md). Nenhum item
> abaixo afirma resultado de prova que não rodou.
> **Como usar:** copiar este checklist para um arquivo novo por sessão (nunca
> preencher sobre o molde), junto com uma cópia de cada molde de gate.
> Resolver todos os `[CONFIRMAR]` dos 4 moldes antes da sessão (contagem
> oficial no [`README.md`](README.md) deste diretório). Item não executado
> registra-se como NÃO EXECUTADO com motivo — nunca como aprovado; campo em
> branco ou `[CONFIRMAR]` aberto = incompleto = não-verde. Nunca registrar
> senha, token, cookie, chave ou credencial; corpos resumidos/redigidos e
> Conta de teste mascarada.
> **Fonte:** checklist de QA desktop-windows verificado (a partir dos
> roteiros roteiro do gate #2252/roteiro do gate #2251/roteiro do gate #2351/roteiro do gate #2007). Se um molde, roteiro-fonte ou contrato
> vigente divergir deste checklist, prevalece a fonte vigente e este arquivo
> deve ser atualizado antes do uso.

---8<---
# QA manual desktop-windows — folha da sessão
Um candidato, uma sessão: instalador, origem, SHA-256, commit/revisão e
versão do .exe registrados antes e citados em todos os recibos. Sem os 4
recibos o canal não é declarado pronto, e verde de um gate não fecha o canal
nem promove release. Cada item marcado exatamente uma vez:
PASS / FAIL / NÃO EXECUTADO—motivo (no #2252 também vale provado /
indisponível-declarado / pendente com owner).

| Campo | Valor |
|---|---|
| Data/hora de início/fim (com fuso) | ____ |
| Executor/operador | ____ |
| Candidato (instalador, origem, SHA-256, commit/revisão, versão do .exe) | ____ |
| Recibos desta sessão (um por gate) | ____ |

## Bloco 0 — Pré-sessão (sem isto, não começar)
- [ ] Autorizações explícitas registradas, uma a uma: PC Windows, instalador
      canônico, publicação do envelope, ligar flags/origin, Conta de teste e
      Space real em produção, leitura de metadados de produção.
- [ ] Todos os `[CONFIRMAR]` dos 4 moldes resolvidos ANTES da sessão.
- [ ] Candidato atual nomeado (fontes históricas citam alpha.20/alpha.21 e
      revisão `9f3a7f0abc45`, nenhum necessariamente atual).
- [ ] Estado vivo das 4 issues reconfirmado antes de repetir prova já
      registrada.
- [ ] Envelope real do catálogo publicado ANTES da sessão (pré-requisito, não
      parte dela): `ordaxsystems/ordax-apps`, trust `runtime-components`,
      chave `ordax-runtime-components-v1`, sequência/hash/source commit
      registrados.
- [ ] Flags/origin do catálogo efetivos: `component_publish_allowed` ligado e
      origin HTTPS configurado, valores registrados sem segredos.
- [ ] Conta de teste pronta, login real e quota livre (<64 Spaces próprios)
      para o #2007.
- [ ] Ambiente isolado preparado e estado prévio registrado (instalação/
      perfil/USB pessoais intactos ao final).

## Bloco 1 — #2252 Native: capacidades 503, host seguro, E2E físico
Molde: [`gate-2252.md`](gate-2252.md) §§0–8.
- [ ] §1 Instalação (NSIS) em ambiente isolado e subida: Electron + Native
      Surface no candidato registrado; caminho, prompts/erros e base local
      anotados.
- [ ] §2.1 Matriz anônima (sem token, processo externo): `session` e
      `files?path=%2F` = 401; `network-management`, `keyboard-layout`,
      `power-status` registrados (código × duração × corpo resumido).
- [ ] §2.2 Controles sem regressão: `network-status`, `metrics`, `update`,
      `update-history`, `/__ordax/desktop/recovery`.
- [ ] §2.3 Sessão autorizada pelo fluxo real da UI, só via Electron
      confiável; ação privilegiada representativa exercitada sem expor token.
- [ ] §2.4 Negação a localhost não autorizado: leitura de `session`/arquivos
      e ação privilegiada negadas 401/403, inclusive token forjado (aceito =
      vermelho crítico de segurança).
- [ ] §3 `power-status` em cold start repetido (número aceito confirmado
      antes): 200 em todos; 503 em qualquer um = vermelho, sem aumentar
      timeout às cegas.
- [ ] §4 Estado honesto das capacidades: rede (broker real OU WLAN read-only
      declarada indisponível), teclado (troca+digitação OU porta nula
      declarada), áudio/display (adaptador real OU indisponível-declarado);
      200 fictício = vermelho.
- [ ] §5 Reabertura com sessão/estado preservados e ambiente intacto;
      desinstalação só se autorizada, resíduo registrado.
- [ ] §6 Matriz final gate a gate: provado / indisponível-declarado /
      pendente com owner, sem item sem marcação.
- [ ] §§7–8 Inventário do pacote com hashes e veredito da rodada sem
      reinterpretar (verde/amarelo/vermelho/inconclusivo).
- Amarelo esperado: rede só read-only e/ou teclado/áudio
  indisponíveis-declarados com decisão de escopo pendente → BLOCKER aberto só
  pelo resíduo nomeado.

## Bloco 2 — #2251 Aura local offline no .exe instalado
Molde: [`gate-2251.md`](gate-2251.md) §§0–12.
- [ ] §0 Escopo declarado (mínimo/completo) e `[CONFIRMAR]` resolvidos antes
      de abrir o app.
- [ ] §§1–2 Pacote/modelo conferidos: `Qwen3.5-0.8B-Q4_0.gguf`,
      563036064 bytes, SHA-256 completo contra o lock do candidato
      (divergência registra-se, não se corrige em silêncio).
- [ ] §3 Rede externa cortada antes de abrir o app e mantida na inferência;
      exatamente um `llama-server.exe` com listener loopback, sem
      duplicado/órfão.
- [ ] §4 Apoio (não fecha o gate): `/__ordax/native/local-ai/health` 200
      `status ok`; `/v1/models` sem credencial 401, só origem confiável.
- [ ] §5 Passo central: prompt real pela Aura com rede cortada; prompt +
      resposta completa + horário/duração registrados; sem mock/eco. Só
      `/health` 200 = vermelho.
- [ ] §5 Zero rede externa e zero download de modelo em runtime/primeiro
      uso, pelo método aprovado registrado.
- [ ] §6 Cancelamento pela via oficial sem travar; 2º prompt curto responde.
- [ ] §7 Reinício (obrigatório se escopo completo): instância única e prompt
      curto offline após reabrir.
- [ ] §8 Modelo ausente fail-closed: só a IA degrada com erro claro, sem
      download automático, boot/Files/Internet livres; restaurar e
      reconferir hash.
- [ ] §9 Modelo corrupto fail-closed: idem §8, com backup e restauração
      verificada.
- [ ] §10 Update Dev atômico (se escopo completo/autorizado): modelo
      preservado (hash igual) e Aura responde offline; não executado =
      pendente declarado, não verde.
- [ ] §§11–12 Inventário de evidências e veredito calculado (PASS/FAIL por
      item obrigatório; incompleto = não-verde).
- Limite do verde: fecha o resíduo de inferência E2E, não promove MVP
  público (pacote Dev unsigned, `signed_release_artifact_required: true`
  pendente).

## Bloco 3 — #2351 Catálogo verificado da Loja `ready`
Molde: [`gate-2351.md`](gate-2351.md) §§0–7.
- [ ] §§0–2 Identificação da sessão, envelope publicado (Bloco 0) e
      configuração resultante registrados sem segredos.
- [ ] §3 Prova positiva no Windows/Electron instalado:
      `GET /__ordax/native/store-catalog` com sucesso (não 503),
      `state:"ready"`, `entries` reais, `authority:"none"`, sequência/hash
      iguais aos do envelope; resposta completa salva (campos `schema`,
      `state`, `sequence`, `catalogSha256`, `source{repository,commit}`,
      `trust{domain,keyId}`, `entries[]`, `reason`, `authority`).
- [ ] Loja aberta no mesmo host reflete detalhes/lifecycle reais com
      catálogo `ready` (capturas); só endpoint paralelo = vermelho.
- [ ] §4.1 Prova negativa sem envelope (meio seguro/reversível):
      `state:"unavailable"`, `entries:[]`, `authority:"none"`, motivo
      canônico quando exposto; nunca 503/fixture/sucesso simulado; resposta
      completa salva.
- [ ] §4.2 Envelope inválido/replay só se houver meio seguro:
      `unavailable` fail-closed, sem rollback de sequência; sem meio seguro
      = não executado declarado.
- [ ] §4.3 Restauração da configuração e repetição da prova positiva
      `ready` (host íntegro após o negativo).
- [ ] §§5–7 Veredito por item (sem evidência = fail/inconclusivo, nunca
      pass por omissão), inventário do pacote e veredito da sessão sem
      reinterpretar.
- Nota: sequência aceita pelo watermark não é despublicável para host que já
  a viu; republicação exige sequência maior.

## Bloco 4 — #2007 Spaces: E2E Desktop + lifecycle em produção
Molde: [`gate-2007.md`](gate-2007.md) §§0–9. Por último: muta produção.
- [ ] §0 Identificação e autorizações antes de começar; restrições vivas
      confirmadas.
- [ ] §1 Linha de base de produção (leitura, sem mutação): ledger
      `space_owner_ssot_creation_fix_v1` (`20261031052348` ou sucessor), RPC
      `ordax_create_space_v1` SECURITY DEFINER sem INSERT em members, CHECK
      `admin/member/viewer`, gateway ACTIVE + rota
      `POST /account/spaces/create`; saída bruta salva. Nunca reaplicar a
      correção nem inserir role `owner`.
- [ ] §1.1 Sub-gate B: presença/ausência uma a uma de
      `ordax_policy.can_admin_space`, `ordax_mutate_space_lifecycle_v1`,
      `ordax_mutate_space_membership_v1`,
      `ordax_get_space_actor_capability_v1`, sem aplicar migration; ausência
      sem decisão registrada do dono = sub-gate B vermelho mesmo com E2E
      verde.
- [ ] §2 Desktop no SHA corrente registrado (atualizar só com autorização)
      e linha de base da Conta (Spaces próprios antes, para provar +1
      exato).
- [ ] §3 Criação pela UX única (Surface #33) com Conta de teste e nome
      único; capturas sem credencial. Chamada direta à rota não substitui a
      UX.
- [ ] §3 Recibo de criação: id, `created=true`/HTTP 201, nome,
      `profilePack:null` esperado.
- [ ] §3 Seleção na UX e persistência após fechar/reabrir (listado e
      selecionável).
- [ ] §4 Replay idempotente (mesma requisição/mesma idempotency key): mesmo
      id, `created=false`/HTTP 200, sem duplicar; sem mecanismo autorizado =
      sub-gate A incompleto, nunca simular.
- [ ] §4 Conflito de idempotência (mesma key, conteúdo alterado): negado com
      `space-create-idempotency-conflict`.
- [ ] §4 Contagem pós-teste: exatamente +1 Space vs. linha de base.
- [ ] §5 Conferência em produção (leitura): `ordax_spaces.owner_user_id` =
      Conta de teste, nenhuma membership `role='owner'`, um único Space do
      recibo; saída mascarada.
- [ ] §§6–9 Inventário com hashes SHA-256, veredito pela regra (não pela
      impressão), pós-gate só com a palavra do dono e assinatura da sessão.

## Bloco 5 — Fechamento da sessão
- [ ] Um recibo por gate (4) + esta folha da sessão, auditável e repetível
      sem memória.
- [ ] Estado final conferido: instalação/perfil/USB intactos, modelo
      restaurado e hash reconferido.
- [ ] Veredito do canal: verde só com os 4 gates verdes (ou resíduo
      formalmente aceito por decisão registrada do dono onde o roteiro
      prevê); amarelo/misto mantém o BLOCKER aberto só pelo resíduo nomeado.
- [ ] Recibos apresentados ao dono; fechar/reescrever issue, comentar ou
      publicar só com a palavra dele.
- [ ] Vermelho em qualquer bloco: preservar o recibo da falha, não repetir
      em loop nem forçar verde ajustando o ambiente; corrigir com candidato
      novo identificado e repetir o bloco inteiro.

## Decisões do dono (pendentes; nenhuma presumida por este checklist)
- [ ] Autorizar a sessão física no Windows, o instalador canônico e qual
      candidato (build/commit) vale para os 4 blocos.
- [ ] Escopo do Desktop MVP: teclado, áudio e rede gerenciada (broker WLAN)
      como "entregar" ou "fora do escopo"; nº de cold starts de
      `power-status` aceito como prova.
- [ ] Autorizar publicação do envelope no `ordax-apps`, ligar
      `component_publish_allowed` e definir o origin HTTPS de produção.
- [ ] Escopo do recibo da Aura (mínimo/completo), prompt padrão e método de
      provar zero rede externa.
- [ ] Conta de teste dedicada, destino do Space de teste após o gate e, se
      as 4 funções de lifecycle seguirem ausentes, reconciliar na #2007 ou
      abrir issue filha.
- [ ] Autorizar leitura de metadados de produção e reconfirmação de estado
      no GitHub das 4 issues; destino final dos recibos e qualquer
      publicação/comentário/fechamento.
