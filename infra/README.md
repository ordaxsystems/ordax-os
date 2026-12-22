# Infraestrutura (infra/)

Mapa de entrada da infraestrutura versionada do OrdaX OS. Hoje o único
provider versionado aqui é o Supabase; não há Terraform, Docker, Kubernetes
nem `config.toml` neste diretório (auditoria documental).

## Onde fica o quê

- `supabase/product/` — schema do domínio de produto (migrations em
  `product/migrations/`, hoje 78 arquivos, a mais recente
  `20261118163000_account_export_preferences_v1.sql`). O README de
  `product/` contém seções históricas datadas; ele **não** é o runbook do
  deployment atual.
- `supabase/functions/` — Edge Functions de conta (gateway interno, gateway
  público, lifecycle) e código compartilhado em `functions/_shared/`.
- `supabase/development/`, `supabase/identity/`, `supabase/telemetry/` —
  superfícies de desenvolvimento/operador, identidade e telemetria.
- `.github/workflows/` (raiz do repo) — CI e os workflows manuais de
  deploy/publicação que operam esta infraestrutura.

## Autoridade do estado vigente

O estado operacional atual, os gates bloqueados e os owners ficam nos
contratos canônicos em `docs/contracts/` — em especial
`public-site-deployment.json`, `public-auth-hardening.json` e
`public-legal-readiness.json`. Se este README divergir de um contrato, o
contrato vence.

## Lacunas conhecidas (não inventar correção sem prova)

- **Configuração das Edge Functions fora do versionamento:** sem
  `config.toml` no repo, o `verify_jwt` real por função não é auditável a
  partir do código. Versionar essa configuração exige confirmar os valores
  vigentes no provider antes (decisão/prova do dono).
- **Migrations sem rollback:** não há down-migrations; reverter um deploy de
  schema exige escrever uma migration nova. Não editar migration já aplicada.
- **Service-role no caminho quente:** as Edge Functions de conta usam chave
  server-side por desenho (server-authoritative); qualquer bypass de
  autorização no gateway tem impacto total. Segredos vivem fora do repo —
  nunca commitar valor de segredo, só referenciar o nome.
- **Enforcement de CI:** required checks/ruleset da `main` e `environment:`
  com reviewers nos workflows de mutação de produção são configuração do
  GitHub, fora deste diretório, e dependem de decisão do dono.
