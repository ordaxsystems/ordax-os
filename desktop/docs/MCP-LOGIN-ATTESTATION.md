# Login do Desktop como atestado do MCP (D2)

**Status:** implementado atrás de flag; a flag `PRODUCT_DESKTOP_LOGIN_REQUIRED`
segue desligada por padrão. Ligá-la é decisão do dono (D2).

## O que é

O Desktop atesta o próprio login — conta autenticada e PIN desbloqueado — e
publica o atestado em `desktop-health.json`. O Runtime o transporta no
heartbeat/presence. O gateway o armazena, o projeta em `ordax_targets` e,
só com a flag ligada, o exige antes de enfileirar qualquer ação de dispositivo.

## Forma canônica — `ordax.desktop-session/1`

```json
{
  "schema": "ordax.desktop-session/1",
  "accountAuthenticated": true,
  "pinUnlocked": true,
  "subjectFingerprint": "<sha256 do subject da conta, ou null>",
  "attestedAt": "2026-12-07T22:30:00.000Z"
}
```

SSOT do schema e da validação: `desktop/desktop-session.cjs`. O bloco vive
dentro do snapshot `ordax.desktop-health/1` (`desktop/desktop-health.cjs`,
chave `session`, `null` no boot até o primeiro refresh).

## Regras

- **Sem PII e sem credencial:** o subject vira SHA-256; o email nunca sai do
  Desktop; os tokens do loopback nunca são escritos no snapshot. O validador
  rejeita qualquer chave com cara de credencial no detalhe dos estágios e
  qualquer campo fora dos 5 do schema.
- **Fail-closed:** host Native fora do ar, resposta não-200, corpo malformado
  ou timeout (5 s) → `accountAuthenticated:false, pinUnlocked:false,
  subjectFingerprint:null`. Um PIN ilegível é travado, nunca assumido
  desbloqueado.
- **Cadência:** refresh no boot (após o host Native pronto), a cada 60 s e no
  `show` da janela. Um logout vira `accountAuthenticated:false` em no máximo
  60 s no arquivo; o gateway só aceita atestados com no máximo 10 min no
  enqueue (flag ligada).
- **Sem quebra:** com a flag desligada (padrão) nada muda no MCP. O atestado
  é só observação (`ordax_targets` passa a mostrar `desktop_session`).

## Cadeia completa

| Elo | Dono | Arquivo |
|---|---|---|
| Produzir | Desktop | `desktop/desktop-session.cjs` + `desktop/main.cjs` |
| Publicar | Desktop | `desktop/desktop-health.cjs` (`session`) |
| Transportar | Runtime | lê `desktop-health.json`, inclui `desktop_session` no heartbeat/presence — PR de follow-up, ver abaixo |
| Armazenar/projetar | Gateway | migration `*_product_desktop_session_attestation_v1.sql`, `product_device_presence.ts`, `product_device_transport.ts`, `product_postgres_store.ts`, `mcp_http.ts` (`sanitizeTargets`) |
| Fiscalizar | Gateway | `product_mcp_attested_device_action.ts` (flag `PRODUCT_DESKTOP_LOGIN_REQUIRED=enabled`) + `product_desktop_session.ts` (validador canônico) |

## Follow-up obrigatório — Runtime

Sem ele o atestado nunca chega ao gateway: o Runtime precisa ler o bloco
`session` de `%APPDATA%\OrdaX OS Desktop Dev\desktop-health.json` e incluí-lo
como `desktop_session` no heartbeat e no presence POST, como está, sem
inventar valores; ausente/inválido → `null`. Fica fora deste PR de propósito:
o caminho de presence do Runtime está sendo mexido agora pelo PR do P0 #4
(`feat/mcp-catalog-ssot-desktop-instance`); juntar os dois evita conflito de
merge. O leitor do Runtime deve tolerar a chave `session` no snapshot (e as
demais chaves futuras) — nunca validar o snapshot por contagem exata de chaves.

## Decisões pendentes do dono

1. Ligar `PRODUCT_DESKTOP_LOGIN_REQUIRED` (login passa a ser pré-requisito)?
2. Janela de frescor no enqueue: 10 min (proposto) ou outra?
3. O PIN travado bloqueia o MCP junto com a conta deslogada, ou só a conta?
4. O atestado vale para leituras também, ou só para writes? (MVP: todas as
   device actions passam pelo handler atestado; discovery continua aberto.)
