# Boot e Surface — performance (medições e causas raiz)

Números medidos na VM de desenvolvimento (não é o notebook; servem para
comparar antes/depois do mesmo caminho, não como promessa de tempo de boot
físico). Prova física continua sendo o boot no notebook com foto/medição.

## Causas raiz encontradas e corrigidas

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

## Custos de referência (VM, checkout de 3.362 arquivos)

- `git status --porcelain`: ~0,24 s; `git rev-parse HEAD`: ~0,05 s. No
  pendrive USB esses custos são maiores; eliminar a duplicação é o ganho.

## O que continua grande (próxima frente, não escondido)

- O grafo JS ansioso de ~4,0 MiB / 502 módulos e 432 KiB de CSS (só
  `first-run.css` = 143.207 bytes, 33% do CSS, mesmo com first-run já
  concluído) é parseado a cada boot: cache é tmpfs por SHA e as respostas
  são `no-store` (necessário para hot reload não servir código velho).
  Lazy-load de telas fora da primeira pintura (conta, loja, configurações,
  first-run) é a próxima alavanca, com prova visual antes/depois.
- Tempo físico de boot (firmware do dongle, hash EROFS, cage/WebKit) só se
  mede no notebook; os itens acima removem espera artificial do caminho.
