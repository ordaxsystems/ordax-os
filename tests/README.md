# Testes — `tests/`

Este diretório é o owner da suíte de testes do OrdaX OS: predominantemente
testes de contrato/fonte em Python (`unittest`) e Node (`node --test`), mais
provas SQL e alguns harnesses de plataforma (`.sh`, `.ps1`, `.c`).

Este README explica as convenções e como reproduzir localmente o que o CI
executa. Ele **não** é a fonte de verdade dos gates: em caso de divergência,
prevalecem os arquivos executáveis do CI —

- `.github/workflows/area-tests.yml` + `tools/ci/area-tests.json`
  (matriz de áreas, selecionada por `tools/ci/area_tests_select.py` e
  executada por `tools/ci/area_tests_run.py`);
- `.github/workflows/foundation.yml` (Foundation Contract, com seleção por
  impacto em `tools/ci/foundation_impact.py`);
- gate de segredos proposto (workflow secret-scan + `.gitleaks.toml`,
  ainda não presentes na main; sobre a árvore de trabalho quando
  publicado; ver o item 4 abaixo).

Gates de promoção (Stable/MVP, aceite físico) continuam em
[`docs/PROMOTION-GATES.md`](../docs/PROMOTION-GATES.md): teste verde aqui não
equivale a produto instalado nem a release aprovada.

## Estrutura e convenção de nomes

A suíte é plana de propósito: quase tudo vive na raiz de `tests/`, organizado
pelo prefixo do nome, sem subpastas por domínio.

| Padrão | Significado |
| --- | --- |
| `tests/test_<domínio>_<assunto>.py` | Teste Python (`unittest`). Ex.: `test_account_close_cleanup_reconvergence.py`. |
| `tests/test_<domínio>_<assunto>.mjs` | Teste Node (`node --test`). Ex.: `test_product_family.mjs`. |
| `tests/sql/test_<assunto>.sql` | Prova SQL executada via `psql` por uma área com banco. |
| `tests/sql/setup_*.sql`, `tests/sql/*_fixture.sql`, `tests/sql/fixtures/` | Preparação/fixture SQL — não são testes. |
| `tests/fixtures/` | Fixtures compartilhadas (ex.: `windows-pe.mjs`, `external-app/`). |
| `tests/support/` | Helpers compartilhados entre testes (ex.: `native-host-window.mjs`). |

Arquivos na raiz que **não** são `test_*` são infraestrutura da própria suíte,
não testes novos para copiar: `area_workflow.py` / `area_workflow.mjs`
(espelhos que renderizam entradas da matriz de áreas para testes de contrato),
`read-source-text.mjs` (normaliza CRLF em asserções de fonte),
`prove_aura_webkit_sandbox.py`, e os harnesses de plataforma citados abaixo.
`project-binding-review.test.mjs` é a exceção histórica ao padrão `test_*`
dentro de `tests/`; fora de `tests/` existem `*.test.mjs` e `*.test.cjs`
co-localizados com o código que testam (ex.: em `desktop/` e `tools/`) —
são exceção pontual, não o padrão para teste novo.

Ao criar um teste novo:

1. Use `test_<domínio>_<assunto>` com o domínio já usado pelos vizinhos
   (ex.: `surface`, `native`, `owner`, `account`), para o arquivo ser
   encontrável por prefixo.
2. Garanta um caminho de execução (ver "Índice arquivo → gate" abaixo):
   - `.py` com padrão `test_*.py` entra no `unittest discover` do modo
     `full` do Foundation;
   - `.mjs`, `.sql`, `.sh`, `.ps1` e `.c` **não** entram automaticamente em
     gate nenhum — precisam ser citados nominalmente nos `steps` de uma área
     em `tools/ci/area-tests.json` (ou, excepcionalmente, num step nomeado
     do `foundation.yml`).
3. Skip só para condição real de ambiente (plataforma, privilégio, serviço
   ausente), sempre com o motivo registrado no próprio teste. Não use
   `skip`, `xfail`/`expectedFailure` ou `.only(` para esconder vermelho:
   corrija a causa ou registre o defeito no owner existente.
4. Fixture com cara de segredo (token, chave, senha) deve ser obviamente
   falsa — prefixo `test`/`fake`/`example` — para não disparar o gate
   de segredos proposto (secret-scan). Nunca versione segredo real; se uma
   fixture sintética inevitavelmente casar com uma regra do scanner, a
   triagem fica registrada na allowlist explícita de `.gitleaks.toml`
   (caminho enumerado, com motivo), nunca como allowlist de diretório.

## Como rodar localmente

Não há runner local único: `package.json` não tem script `test` e não existe
`pytest.ini`/`pyproject.toml`/`conftest.py`. A suíte usa `unittest` e
`node --test` diretamente. Referências de versão do CI: Python 3.12
(`foundation.yml`) e Node `24.x` (`engines` do `package.json`).

Um arquivo por vez (o caminho normal durante o desenvolvimento):

```bash
# Python — um módulo
python -m unittest tests.test_account_close_cleanup_reconvergence -v
# ou, equivalente, via discover com padrão
python -m unittest discover -s tests -p 'test_account_close_cleanup_reconvergence.py' -v

# Node — um ou mais arquivos
node --test tests/test_product_family.mjs
node --test tests/test_update_transport_selection.mjs tests/test_update_status.mjs
```

Todos os testes Python alcançados pelo `discover` abaixo — hoje, os da raiz
de `tests/` (é o que o modo `full` do Foundation executa; se um dia houver
`test_*.py` em subpasta, o `discover` também o alcança):

```bash
python -m unittest discover -s tests -p 'test_*.py' -v
```

Não existe um comando "rodar todos os `.mjs`" equivalente a um gate: o CI
executa `.mjs` de forma seletiva (por área ou nomeados no Foundation), e
parte deles pressupõe serviços, variáveis de ambiente ou plataforma
específica definidos na área. Rodar a pasta inteira de uma vez não reproduz
nenhum gate e pode falhar por ambiente, não por defeito.

### Equivalente local de uma área

Cada entrada de `tools/ci/area-tests.json` declara `paths` (gatilhos de
seleção), `steps` (comandos verbatim), e quando aplicável `runs_on`, `db`
(Postgres), `python`/`node`, `env`, `timeout` e flags como `pr_only` /
`dispatch_only`. Para reproduzir uma área localmente:

1. Localize a área pelo nome do teste ou do assunto em
   `tools/ci/area-tests.json`.
2. Provisione o que a entrada declara (versões, banco descartável quando há
   `db`, variáveis de `env`, plataforma de `runs_on`).
3. Execute os `steps[].run` na ordem, sem "melhorar" os comandos: é isso que
   o CI roda.

`tools/ci/area_tests_run.py "<área>" <fase>` é o executor interno do
workflow (pressupõe as variáveis `AREA_*`, serviços e, em algumas áreas, um
segundo checkout); ele não é um runner local suportado. Para depuração local,
reproduza os `steps` diretamente.

Mudar a maquinaria da matriz (`area-tests.yml`, `area-tests.json`,
`area_tests_select.py`, `area_tests_run.py`, `tests/test_area_tests_matrix.py`)
re-roda todas as áreas no CI.

### Equivalente local do Foundation

O `foundation.yml` classifica o delta com `tools/ci/foundation_impact.py` em
três modos, fail-closed:

- `docs` — só arquivos da allowlist documental exata: roda apenas o contrato
  de ownership (`test_repository_ownership_contract.py`).
- `tests` — só módulos de teste existentes modificados
  (`tests/test_*.py|mjs`): roda somente esses módulos.
- `full` — qualquer outra mudança (source, contrato, workflow, teste
  adicionado/removido, delta não classificável): roda o `unittest discover`
  completo acima, os verificadores de `tools/verify/`, os checks de build
  sem compilar e os testes Node nomeados no workflow (hoje, entre outros,
  `test_product_connector_adapter.mjs`, `test_studio_runtime_source_lock.mjs`,
  `test_product_family.mjs`, `test_mcp_relay_timeout.mjs`,
  `test_update_transport_selection.mjs` e `test_update_status.mjs`).

O modo `full` também prepara a Surface externa, instala dependências com
`npm ci --ignore-scripts` e provisiona Go no runner; um `discover` local
verde, sozinho, não reproduz o Foundation inteiro.

## Índice arquivo → gate

Não existe um índice nominal completo arquivo → gate. A fonte é a combinação
de `tools/ci/area-tests.json` (áreas) com `.github/workflows/foundation.yml`.
Para descobrir onde um teste roda:

```bash
grep -F "tests/test_account_close_cleanup_reconvergence.py" tools/ci/area-tests.json .github/workflows/*.yml
```

Leia o resultado com cuidado:

- Citação em `paths` de uma área significa **gatilho**: mudar o arquivo
  seleciona a área. Quem prova execução é a citação nos `steps` da área
  (ou um glob/`discover` que o alcance).
- Ausência de citação nominal **não** prova que o teste está órfão:
  `unittest discover` e globs de área podem alcançá-lo — em especial os
  `.py`, cobertos pelo modo `full` do Foundation.
- Para `.mjs`/`.sql`/`.sh`/`.ps1`/`.c`, ausência de citação nos `steps` de
  alguma área (ou no `foundation.yml`) é sinal forte de teste sem caminho de
  execução: corrija registrando-o numa área, não apenas citando-o em `paths`.

## SQL (`.sql`)

- Provas SQL vivem em `tests/sql/` e rodam via `psql -v ON_ERROR_STOP=1 -f
  <arquivo>` dentro dos `steps` de uma área que declara `db` (Postgres
  descartável do CI). Rode localmente somente contra um banco descartável
  equivalente, provisionado para a prova — nunca contra banco real, remoto
  ou compartilhado, e sem credenciais de produção.
- `setup_*.sql`, `*_fixture.sql` e `tests/sql/fixtures/` são preparação:
  não os trate como prova nem os execute isoladamente como se fossem teste.
- Os arquivos `tests/sql/test_network_*_v2_prototype.sql` são **protótipos**,
  não contrato vigente: não os cite como autoridade de comportamento nem
  promova um protótipo a contrato sem a decisão registrada do owner/dono.
  O destino final deles (manter, mover ou aposentar) é decisão pendente.

## Harnesses de plataforma (`.sh`, `.ps1`, `.c`)

Cada harness depende de um step explícito de área, na plataforma certa; sem
esse registro ele simplesmente não roda em gate nenhum. Os atuais:

- `tests/test_service_quota_ledger_concurrency.sh` e
  `tests/test_storage_destination_migration_postgres.sh` — Bash, dentro de
  áreas com Postgres descartável (o segundo exige o ambiente sintético que a
  própria área declara; não rode fora dele).
- `tests/ci_component_trust_ceremony.ps1` — PowerShell (`pwsh -NoProfile
  -File ...`), em área Windows.
- `tests/portable_state_growth_rollback.c` — compilado e executado pelo step
  da área (`cc -std=c11 -Wall -Wextra -Werror -O2 ...`); não há build local
  canônico fora desse step.

Ao adicionar um harness novo, registre no mesmo change set: o arquivo, a
citação em `paths` **e** o step que o executa na área correspondente, com
`runs_on`/`db`/`env` declarados quando necessários.

## O que este README não prova

- Estado verde/vermelho do CI, estabilidade/flakiness ou required checks:
  isso só se confirma no CI vivo.
- Cobertura de linhas/branches: a suíte é majoritariamente de contrato/fonte.
- Aceite físico, boot, recovery ou promoção Stable/MVP: gates próprios em
  `docs/PROMOTION-GATES.md` e nos owners de cada canal.
