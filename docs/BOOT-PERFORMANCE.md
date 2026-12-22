# Boot e Surface — performance (medições e causas raiz)

Status: medições em VM (não prova física); revisão documental 2026-12-21.

> Canal: medição em VM (não é prova física). Artefato: medições de boot/Surface na VM de desenvolvimento (sem artefato de imagem). Claim permitido: comparação antes/depois no mesmo caminho/VM; não permitido: tempo de boot físico ou promessa para o notebook. Vizinhos: [USB-DEV-IMAGE](USB-DEV-IMAGE.md) · [CURRENT-STATE](CURRENT-STATE.md).

Números medidos na VM de desenvolvimento em 2026-12-12, sobre a `main`
anterior ao lazy-load de telas (não é o notebook; servem para comparar
antes/depois do mesmo caminho, não como promessa de tempo de boot físico).
Prova física continua sendo o boot no notebook com foto/medição. Tamanhos
correntes conferidos em `93a254e5e` (2026-12-12): checkout de 3.641
arquivos, CSS de `system/surface/ui/` somando 469.081 bytes, dos quais
`first-run.css` = 148.493 bytes — hoje carregado só com first-run pendente
(`system/composition/native/lazy-screens.mjs`), não mais a cada boot.

> **Duas medições de 2026-12-12 neste doc:** as seções iniciais (grafo 502 arquivos/4.025.459 B, CSS 432.087 B, `first-run.css` 143.207 B, checkout 3.362) foram **substituídas** pela seção final "Startup da Surface" (483 módulos/3.456.968 B, CSS bloqueante 357.848→261.300 B, `first-run.css` 148.493 B em `93a254e5e`, checkout 3.641). Não citar número das seções iniciais como atual; remedir antes de citar número novo.

## Causas raiz encontradas e corrigidas (medição inicial, substituída — ver nota acima)

| Gargalo | Antes | Depois |
| --- | --- | --- |
| Agentes opcionais (telemetry, rescue, MCP, base-update) | `sleep 1` fixo em série = **4,0 s** antes da tela, mesmo com agente pronto em ~50 ms | poll da prova de vida a cada 50 ms, teto ~1 s por agente (pior caso igual) |
| Cópia dos agentes a cada boot | ~125 KiB recopilados (cp+chmod+mv) mesmo sem mudança | cópia só quando `cmp` prova mudança; modo reaplicado |
| Espera do servidor nativo | granularidade de 1 s (média +0,5 s após pronto) | poll de 100 ms |
| Módulos Wi-Fi | 19 `modprobe` cegos em série antes da Surface | coldplug por modalias: só dispositivo de rede presente e sem driver (tipicamente 1–3); lista cega só como fallback sem wireless, parando ao aparecer interface |
| Git no boot | `rev-parse` 4× + `status --porcelain` 2× (dev-init e ordax-run perguntando o mesmo) | 1× cada; dev-init entrega a resposta ao ordax-run por ambiente; ordax-run manual continua perguntando |
| Módulos da Surface | grafo de **502 arquivos / 4.025.459 bytes** + 432.087 bytes de CSS servidos em HTTP/1.0, uma conexão+thread por arquivo | HTTP/1.1 keep-alive **com** `TCP_NODELAY` |

## Medição HTTP (grafo real de módulos, 6 conexões, melhor de 3)

Servindo os 502 arquivos do grafo de `system/composition/native/main.mjs`
em loopback na VM:

- HTTP/1.0: **1,15–2,66 s** (varia com cache)
- HTTP/1.1 keep-alive **sem** `TCP_NODELAY`: **3,68 s** — Nagle + delayed
  ACK em muitas escritas pequenas de loopback; keep-alive sozinho piora.
- HTTP/1.1 keep-alive **com** `TCP_NODELAY`: **0,43 s** (~2,8× o HTTP/1.0
  da mesma rodada). Nunca ligar um sem o outro.

Respostas não-GET/HEAD continuam fechando a conexão: corpo não lido nunca
é reparseado como próxima requisição numa conexão reutilizada.

## Custos de referência (VM, checkout de 3.362 arquivos na medição de 2026-12-12; 3.641 em `93a254e5e`)

- `git status --porcelain`: ~0,24 s; `git rev-parse HEAD`: ~0,05 s. No
  pendrive USB esses custos são maiores; eliminar a duplicação é o ganho.

## O que continua grande (próxima frente, não escondido)

- Na medição de 2026-12-12 o grafo JS ansioso era ~4,0 MiB / 502 módulos
  e 432 KiB de CSS (`first-run.css` = 143.207 bytes então, 33% do CSS,
  mesmo com first-run já concluído), parseado a cada boot. O lazy-load de
  telas fora da primeira pintura (conta, loja, configurações, first-run)
  entrou depois dessa medição; remedir o grafo atual antes de citar novo
  número. Cache: a frase original (`no-store`) foi substituída pela seção
  final — hoje é `no-cache` + ETag forte com 304 sem corpo para estáticos
  (API/state seguem `no-store`); hot reload não serve código velho porque
  edição muda o ETag.
- i18n: catálogos es/de/fr saíram do grafo ansioso (lazy por locale em `surface-locale-tables.mjs`); pt-BR/en-US seguem ansiosos.
- Tempo físico de boot (firmware do dongle, hash EROFS, cage/WebKit) só se
  mede no notebook; os itens acima removem espera artificial do caminho.

## Startup da Surface — perfil medido e split/cache (12/12/2026)

Perfil do grafo ansioso a partir de `main.mjs` + `app-data-bootstrap.mjs`
(parse de imports estáticos, VM):

- **483 módulos / 3.456.968 bytes** ansiosos; profundidade máxima 5
  (163 no nível 1, 254 no nível 2). Maiores: catálogo i18n
  `meridian.mjs` 122.703 B, `surface.mjs` 98.833 B, `main.mjs` 93.955 B.
  Catálogos i18n somam 933.597 B no disco e entram ansiosos via
  `system/services/i18n/surface.mjs` — é a próxima alavanca (split por
  locale/tela com registro preguiçoso), não escondida.
- Telas fora da primeira pintura já eram lazy em JS (conta 133.789 B,
  configurações 215.143 B, sistema 132.915 B, loja 90.646 B de subgrafo
  dinâmico), mas o CSS delas continuava bloqueante: 30 folhas /
  357.848 B no `index.html`, todas aguardadas por
  `ensureStylesheetsLoaded` antes do mount.

Correções desta frente:

| Gargalo | Antes | Depois |
| --- | --- | --- |
| CSS de telas lazy | 11 folhas / 96.548 B bloqueando mount e pintura | `preload as=style fetchpriority=low` + ativação no lugar após a primeira pintura (mesma posição de cascata); CSS bloqueante 357.848 → **261.300 B (−27%)**, 30 → 19 folhas. Badge da bandeja, sidebar/brandbar e controles de janela continuam ansiosos de propósito |
| Cache estático | `no-store`: 513 arquivos / 3.814.816 B reenviados a cada boot/reload | `no-cache` + ETag forte (tamanho+`mtime_ns`): checkout inalterado responde **304 sem corpo** (502/502 medidos, 0 bytes), edição do mesmo tamanho no mesmo segundo muda o ETag e serve bytes novos — hot reload nunca roda código velho; API/state seguem `no-store` |

Medição HTTP do grafo ansioso + CSS bloqueante (6 conexões keep-alive,
loopback VM, melhor de 3): frio ~0,36–0,62 s / 3.721.162 B; revalidação
~0,31–0,51 s / **0 bytes de corpo**. No servidor Python o custo por
requisição domina o tempo de parede da revalidação; o ganho medido é
bytes não transferidos e a reutilização do cache de bytecode do motor,
que só se prova no notebook/WebKit. Prova visual do split (tela lazy
abrindo estilizada) idem: cascata é preservada por construção e
coberta por teste, screenshot real fica para o smoke do CI/notebook.
