# Login do Desktop como atestado do MCP (D2)

**Status:** implementado atrás de flag; a flag `PRODUCT_DESKTOP_LOGIN_REQUIRED`
segue desligada por padrão. Ligá-la é decisão do dono (D2).

## O que é

O Desktop atesta o próprio login — conta autenticada e PIN desbloqueado — e
publica o atestado em `desktop-health.json`. O Device Agent 1.32.0 do
`ordax-runtime` lê o snapshot canônico e encaminha apenas os campos permitidos
no heartbeat autenticado já existente. O Platform armazena o estado na linha
canônica de presença e o projeta em `ordax_targets`. Ele continua sendo
observação: só vira pré-requisito de ação quando o dono habilita
`PRODUCT_DESKTOP_LOGIN_REQUIRED`.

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
  `show` da janela. Um logout vira `accountAuthenticated:false` no arquivo.
  O Runtime só lê snapshots com `updatedAt` de até 180 s; a sessão só é
  encaminhada quando `attestedAt` tem até 10 min. O gateway repete a validação
  de forma independente antes de qualquer uso.
- **Falha isolada:** arquivo ausente, stale ou inválido não derruba o heartbeat.
  Metadados inválidos viram `null`; um bloco válido não é descartado porque o
  outro bloco está inválido.
- **Sem quebra:** com a flag desligada (padrão) nada muda no MCP. O atestado
  é só observação (`ordax_targets` passa a mostrar `desktop_session`).

## Cadeia completa

| Elo | Dono | Arquivo |
|---|---|---|
| Produzir | Desktop | `desktop/desktop-session.cjs` + `desktop/main.cjs` |
| Publicar | Desktop | `desktop/desktop-health.cjs` (`session`) |
| Transportar | Runtime 1.32.0 | `ordax_dev_agent/desktop_health_metadata.py` lê o snapshot limitado e encaminha `desktop_session` no heartbeat autenticado existente |
| Armazenar/projetar | Platform | schema canônico único de heartbeat/presence e `ordax_targets`; PR #479 consolidou sessão + instância e removeu as assinaturas SQL concorrentes |
| Fiscalizar | Gateway | `product_mcp_attested_device_action.ts` (flag `PRODUCT_DESKTOP_LOGIN_REQUIRED=enabled`) + `product_desktop_session.ts` (validador canônico) |

## Runtime — integrado

O transporte está integrado em `ordax-runtime`:
- Device Agent mínimo: `1.32.0`.
- Distribuição Python: `0.4.9`.
- Leitor: `ordax_dev_agent/desktop_health_metadata.py`.
- O Runtime lê apenas o caminho fixo em `%APPDATA%`, limita o arquivo a 64 KiB,
  rejeita reparse points/links, JSON duplicado, schema incorreto e snapshots
  stale. Aceita chaves futuras no objeto raiz, mas só encaminha a allowlist.
- `instance_id`, `catalog_digest` e `desktop_session` seguem juntos no
  heartbeat autenticado existente; não há segundo endpoint, segundo SQL RPC,
  token novo ou fonte paralela de autorização.
- Runtime antigo, arquivo ausente ou metadados inválidos continuam operando:
  os campos ausentes ficam `null`, sem tornar o device offline.

A instalação da versão 1.32.0 é necessária para que os campos apareçam na
presença real do dispositivo; o servidor permanece compatível com 1.31.0.

## Decisões pendentes do dono

1. Ligar `PRODUCT_DESKTOP_LOGIN_REQUIRED` (login passa a ser pré-requisito)?
   Continua desligada por padrão.
2. O frescor efetivo está fixado em 10 min no gateway e no Runtime.
3. O gate atual exige `account_authenticated=true` e sessão fresca. O campo
   `pin_unlocked` é armazenado/projetado, mas ainda não é condição de bloqueio.
4. Com a flag ligada, o gate atual cobre as device actions que passam pelo
   handler atestado; discovery continua fora desse gate.
