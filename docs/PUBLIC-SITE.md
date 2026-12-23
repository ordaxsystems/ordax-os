# OrdaX Public Site

Roteamento público do OrdaX Web: `https://web.ordax.com.br/`. Os links da
landing usam o subdomínio diretamente; `/web/` no portal é compatibilidade
legada com redirecionamento permanente. Referências à apresentação em `/web/`
abaixo descrevem o artefato preservado, não uma etapa exigida de acesso.
**Existir rota/subdomínio não prova OrdaX Web habilitado:** no snapshot
auditado, `product.web.enabled=false` e `product.web.entry_url=null` em
`site/public/config/public-site.json`, e o destino do redirecionamento não
tinha prova viva registrada. Não inferir disponibilidade de sessão a partir
da rota.

Este documento descreve **arquitetura, ownership e invariantes atuais** do site público OrdaX.

> **Gates que limitam este doc:** a jornada web-conta segue limitada pelos
> quatro BLOCKERs do canal no snapshot auditado — #805 (cadastro/login real),
> #974 (Account Cloud Readiness), #1639 (consentimento OAuth 2.1 para MCP) e
> #2404 (Conta MCP: devices/authority/revogação). A arquitetura descrita aqui
> não habilita essas capacidades, e verde em um bloco isolado não autoriza
> anunciar "Conta pronta". #917 e #1731 são coordenação, fora do aceite
> bloqueante; cutover da Conta React no meio de uma rodada de aceite
> invalidaria os recibos do deployment.

**Fonte de apresentação:** `ordaxsystems/ordax-os/main:site/`, com frontend em `site/public/`, builder em `site/scripts/` e APIs compartilhadas de Conta/OAuth em `api/` e `lib/` do mesmo commit. `docs/contracts/public-site-source.json` fixa essa autoridade. A produção `ordax.com.br` é servida pelo projeto Vercel `ordax-os-public`, conectado ao monorepo. O staging Vercel histórico `ordax-site` foi pausado em 2026-11-22: seus domínios `vercel.app` respondem `DEPLOYMENT_PAUSED`; o Git antigo `ordaxsystems/ordax-site` contém apenas histórico. Deploy não autoriza cadastro, Conta integral nem releases.
Ele não é um diário de deploy nem substitui contratos machine-readable ou evidências datadas.

## Autoridades canônicas

A ordem de autoridade é:

1. contratos machine-readable em `docs/contracts/`;
2. código e testes que implementam esses contratos;
3. evidências datadas em `docs/evidence/`;
4. este documento, como explicação humana da arquitetura vigente.

Estado histórico não deve ser copiado para cá como se ainda fosse atual. Quando uma prova de runtime muda, preserve a evidência em `docs/evidence/` e atualize o contrato proprietário correspondente.

Contratos principais:

- `docs/contracts/public-site.json` — superfície, rotas e capacidades do portal;
- `docs/contracts/public-site-deployment.json` — hosting, domínio, roteamento e observações de deploy;
- `docs/contracts/public-identity.json` — fronteira pública de identidade;
- `docs/contracts/public-auth-hardening.json` — endurecimento e evidências do owner de Conta;
- `docs/contracts/public-legal-readiness.json` — gates legais;
- `docs/contracts/public-release-catalog.json` — catálogo de releases públicas;
- `docs/contracts/release-compliance.json` — conformidade de distribuição.

## Fronteiras de produto

O site público é uma superfície de entrega independente do runtime do OrdaX OS e do produto OrdaX Web.

```text
ordax.com.br
  ├─ site público / marketing / download
  ├─ entrada pública de identidade
  ├─ portal autenticado /conta/
  └─ entrada do produto /web/ quando autorizada
```

O portal apresenta o **Stable/MVP** ao usuário final. Operações Owner/Development, Git, branches, PRs e mecanismos internos não fazem parte da experiência pública normal.

Uma mudança apenas no site não deve reconstruir kernel, bootstrap, Surface compartilhada ou release Native.

## Ownership de rotas

| Família | Rotas principais | Owner de apresentação | Owner funcional |
| --- | --- | --- | --- |
| Landing/marketing | `/` | `ordaxsystems/ordax-os/site/public/` + assets próprios | public-site |
| Download | `/download/` | `assets/download.css` | catálogo público de releases |
| Identidade pública | `/login/`, `/cadastro/`, `/recuperar/`, `/recuperar/nova-senha/` | **`assets/account.css`** | `assets/site.js` + gateway público de Identity |
| Conta autenticada | `/conta/` e subrotas autorizadas | implementação canônica de Conta vigente | `GET /auth/session` + APIs server-side autorizadas |
| Legal | `/privacidade/`, `/termos/`, `/licencas/` | public-site | contratos legais e de compliance |
| Produto Web | `/web/` | Surface Web quando habilitada | owner do OrdaX Web |

### Família pública de identidade

Login, cadastro e recuperação são uma única família visual e usam o mesmo owner:

```text
ordaxsystems/ordax-os/site/public/assets/account.css
```

Não existem owners visuais independentes `login.css` ou `cadastro.css`, e recuperação não pertence a `portal.css`.
As quatro rotas usam primitives `account-*` compartilhados e mantêm o fluxo mobile **task-first**: acesso/formulário antes do conteúdo institucional.

`assets/site.js` continua sendo o owner do comportamento de readiness, navegação autenticada, política de registro, Turnstile e habilitação dos formulários. CSS não decide disponibilidade de autenticação.

As quatro telas de identidade podem ser vistas localmente com `?preview=layout`: `/login/`, `/cadastro/`, `/recuperar/` e `/recuperar/nova-senha/`, apenas em loopback (`127.0.0.1`, `localhost` ou `[::1]`). O mesmo formulário nativo é apresentado com `inert`, controles desabilitados e sem `action`, identificado como somente leitura. Esse modo não libera autenticação, não carrega Turnstile e não inicia sessão; a navegação do cabeçalho mantém seu owner de sessão existente. Fora desse modo local explícito, os gates reais continuam mantendo o formulário oculto/desabilitado até readiness; não existe um segundo formulário de demonstração. No cadastro, o mesmo bloco legal é mostrado de forma inerte, sem fabricar versão de política, marcar aceite ou liberar registro. Recuperação e nova senha usam o mesmo modo somente leitura, sem enviar e-mail, validar links ou alterar credenciais. A navegação entre essas quatro rotas preserva `preview=layout` somente nesse contexto local explícito; links legais, serviços e navegação pública normal não são alterados.

### `/conta/` é um portal, não um formulário de entrada

`/conta/` pertence ao mesmo modelo de Conta OrdaX, mas é uma superfície autenticada de aplicação. Ela não deve ser fundida artificialmente ao CSS dos formulários públicos apenas por compartilhar o conceito de Conta.

A apresentação continua em `assets/account-dashboard.css` e `assets/account-portal.js`, consumindo os tokens Meridian da Surface pelo mesmo bridge de marca. `/conta/?preview=layout` é uma apresentação local em loopback: navegação, busca e filtros podem ser explorados, mas nenhuma sessão autenticada, plano, cobrança ou consumo é fabricado. O menu de sessão e as alterações de conta ficam bloqueados; as capacidades e seus estados pendentes permanecem visíveis. A abertura normal de `/conta/` mantém o cliente e a leitura de sessão oficiais.

A composição da Conta agrupa a navegação por assunto e concentra a visão geral em perfil, serviços, consumo e segurança. As telas internas separam a tarefa principal do inventário de integrações; assinatura e faturamento usam estados indisponíveis explícitos, e os filtros de consumo mudam somente a apresentação enquanto a medição não estiver conectada. Preços e capacidades de referência dos planos e adicionais vêm do catálogo canônico injetado pelo build por `docs/contracts/public-site.json`, reutilizado na landing e na Conta. A apresentação é somente leitura, informa preparação e não ativa billing, checkout, assinaturas ou cotas. Os planos continuam vindo do catálogo canônico injetado pelo build: a prévia de source sem esse catálogo exibe o estado pendente, sem duplicar preços ou benefícios. As opções do catálogo usam os nomes gerados por esse owner, sem presumir um plano contratado. A visão geral e os limites da assinatura reutilizam a mesma apresentação de recursos; capacidade, cobrança e renovação permanecem indisponíveis até seus serviços estarem conectados. Pagamentos separa o resumo de cobrança, os documentos e a identificação fiscal; os campos e as ações mantêm os mesmos componentes da Conta e explicam sua indisponibilidade sem presumir ausência de cobranças ou métodos cadastrados.

O catálogo de apresentação em `account-portal.js` usa IDs estáveis de capacidades, compartilhados pela busca, pelo inventário de integrações e pelos indicadores dos controles, incluindo as categorias de consumo. Cabeçalhos, campos, linhas de configuração e estados sem dados usam os mesmos renderizadores; as descrições dos campos são vinculadas por IDs estáveis. Dados pessoais separa foto, identificação e contato, mantendo o e-mail da sessão em somente leitura. Segurança e dispositivos usam o mesmo cartão de sessão: a verificação deste navegador não confirma senha, verificação em duas etapas ou outros acessos. Estados de proteção e ações de exportação, exclusão e revogação vêm dos mesmos IDs de capacidades. Dispositivos, faturas e conexões compartilham a tabela de registros indisponíveis; indisponibilidade não é tratada como lista vazia confirmada. A disponibilidade de sessão/e-mail deriva exclusivamente do snapshot de `OrdaXPublicAccount`; idioma e aparência são apresentados como locais a este navegador, e as demais capacidades continuam pendentes. Esse catálogo descreve a UI e não implementa readiness, autorização, persistência ou outro backend de conta. Os atalhos contextuais e as respostas de ajuda apontam para o mesmo catálogo de seções da navegação. A navegação móvel usa o mesmo catálogo de seções, e o atalho de acessibilidade mantém a seção atual sem substituir a rota. A visão geral não presume tipo de conta nem dados cadastrais sem consulta oficial. A busca global e a busca de ajuda compartilham o controle com opção de limpar e contagem acessível. A busca global também permite navegar pelos resultados com as setas e abrir uma área com Enter; os rótulos do menu compacto acompanham o estado e o idioma. A busca de ajuda filtra o conteúdo local; o histórico indisponível não equivale a ausência de eventos, e a entrada de atendimento preserva o estado pendente sem enviar solicitações.

A implementação atualmente promovida na `main` continua sendo a autoridade até uma substituição **atômica** ser aprovada. O candidato React/Lovable do PR `#1596` não é fonte de verdade enquanto permanecer draft/bloqueado; não mantenha duas UIs de Conta ativas no produto depois de uma eventual promoção.

## Identity boundary

O navegador não implementa um provedor de identidade e não armazena senha, access token, refresh token, session ID ou segredo de serviço.

A fronteira é same-origin:

```text
browser
  -> /auth/* no domínio público canônico
  -> adapter/gateway OrdaX
  -> owner real de Identity
```

Invariantes:

- formulários nativos permanecem ocultos/desabilitados até o serviço autoritativo declarar readiness;
- `site.js` não lê valores de senha;
- cookies de sessão são responsabilidade server-side e devem respeitar os contratos de segurança;
- nenhuma rota pública pode criar uma conta apenas no navegador;
- nenhum provider externo é exposto como API privilegiada direta do browser;
- sessão anônima, política legal e disponibilidade de recuperação são gates distintos.

### Auth-only não é Full Account

O rollout público pode admitir login/cadastro em modo `auth-only` sem declarar a Conta/Cloud completa pronta.

`legal.auth_only_source_enabled` e `legal.account_activation_ready` têm responsabilidades diferentes. Uma sessão anônima válida ou uma política de registro ativa não prova recovery, sync, exportação, fechamento de conta, revogação global ou demais funções de Cloud.

Recuperação permanece **fail-closed** enquanto `recovery_url` / `recovery_complete_url` e as provas E2E correspondentes não estiverem configuradas e aprovadas. As páginas podem existir e explicar o estado, mas o formulário não pode ser habilitado por apresentação ou mock.

### Jornada web-conta — onde quebra hoje (snapshot auditado)

A tabela abaixo é um retrato datado da jornada mapeada, **não** uma segunda
fonte de estado: antes de agir, reconferir as flags no gateway
(`infra/supabase/functions/ordax-account-gateway/index.ts`), a config pública
(`site/public/config/public-site.json`) e os contratos proprietários. A ordem
de destravamento é legal/ativação → nuvem → OAuth/MCP.

| Passo do usuário | Estado no snapshot auditado | Prova que falta |
| --- | --- | --- |
| Explorar landing, demo, download e legal sem conta | Apresentação navegável; conta é opcional para uso local e "Continuar sem conta" é caminho de primeira classe | Confirmar "Continuar sem conta" em perfil limpo no E2E |
| Criar conta em `/cadastro/` | **Fechado:** `PUBLIC_WEB_REGISTRATION_ENABLED=false` e `ACCOUNT_REGISTRATION_ENABLED=false` no gateway; formulário só libera com sessão verificada e hashes dos documentos legais publicados conferindo. Legal público e minutas divergiam (vigente × não vigente) e `account_activation_ready=false` | Legal final imutável versionado, pré-voo de flags/provider/rate-limit e virada autorizada só do cadastro (#805) |
| Confirmar e-mail e ativar sessão | Não exercitável enquanto o cadastro estiver fechado; confirmação é política do provider a conferir, não fato provado | E2E feliz completo e negativos (senha curta, repetido, rate-limit, same-origin) |
| Logout e novo login em `/login/` | Login habilitado **em source** (`PUBLIC_WEB_AUTH_ENABLED=true`, `auth_only_source_enabled=true`); formulário oculto/desabilitado se gateway/sessão não verificar. Source habilitado ≠ login funcionando | Prova viva de sessão, logout com revogação (sessão antiga não reautentica) e novo login; decisão manter/reverter a flag |
| Recuperar senha em `/recuperar/` | **Desligado nas duas pontas:** `recovery_url`/`recovery_complete_url` nulos e flags de recuperação do gateway desligadas; páginas exibem indisponibilidade temporária | Gate próprio, um a um, após #805; verde do cadastro/login não prova recuperação |
| Usar Minha Conta em `/conta/` | Seções existem, mas `PUBLIC_SITE_ACCOUNT_ENABLED=false` força edição de perfil, exportação, idioma e comunicações desligados para o site público; vários painéis são placeholder de indisponibilidade e `ACCOUNT_CLOSE_ENABLED=false` (encerrar conta não existe para o usuário) | Sessão real provada no portal; exportação e encerramento são gates seguintes, separados |
| Abrir OrdaX Web em `/web/` | **Desligado:** `product.web.enabled=false`, `entry_url=null`; sem entry válido a página mostra estado pendente e não convida a logar | Habilitar entry e provar sessão→espaço, com prova própria |
| Usar a conta em dois clientes (sync) | Sync público desligado; Two Client Proof nunca executada com conta real no snapshot — é 1 dos 17 gates do #974 | Execução credenciada única com recibo sanitizado e artefato baixado dentro da retenção; os demais gates (recovery, revogação de sessão, Cloud Memory, storage, quota, export/close, offline) seguem |
| Consentir cliente MCP em `/oauth/consent` | Rota/rewrite existem; fluxo vivo não provado (deploy de produção, issuer canônico e DCR público a confirmar) | Discovery, fail-closed sem `authorization_id`, E2E aprovar/negar, refresh/revogação; consentimento não pareia nem libera PC automaticamente (#1639) |
| Gerenciar dispositivos MCP em Minha Conta | UI e rotas em source (`/account/mcp/devices`, `authority`, `device-activate`, `device-revoke`); gates Owner desligados por padrão e E2E real ausente. A rota proibida `POST /account/mcp/revoke` deve seguir inexistente | Inventário/authority, fail-closed sem sessão, revogação real device-wide de PC descartável com o outro PC intacto; ativação é gate à parte (#2404) |

Decisões do dono pendentes nesta jornada — registradas aqui **sem** serem
tomadas por esta documentação: aprovar/publicar o legal final (ou rebaixar o
HTML público para aviso de preparação) e autorizar a virada do cadastro;
contas/dispositivos de prova dedicados por bloco; habilitar DCR público e
confirmar issuer/URLs de produção; autorizar revogação real destrutiva de PC
de prova e a promoção dos gates Owner; e decidir se OrdaX Web entra no MVP
ou fica rotulado "em breve", e se o portal mostra seções placeholder ou só o
que funciona.

## Turnstile

Cloudflare Turnstile é a única dependência JavaScript remota permitida nessa fronteira e deve ser carregada apenas quando exigida pelos fluxos públicos protegidos.

O sitekey é configuração pública. O secret nunca pertence ao repositório ou ao browser. O token do widget não concede acesso sozinho: o servidor precisa validar Siteverify, hostname e action antes de encaminhar a operação.

Falha de configuração, timeout, token inválido/expirado/reutilizado ou mismatch de hostname/action deve falhar fechado.

## Brand e design SSOT

A linguagem visual pública deriva dos tokens canônicos da Surface através do pipeline de brand. O bundle público recebe `assets/ordax-design-tokens.css`; páginas públicas não devem manter uma segunda paleta literal concorrente.

Para identidade pública:

```text
ordax-os/main:system/surface/ui/tokens.css
  -> docs/contracts/surface-source.json (mesma revisão Git)
  -> tools/brand/build.py (tokens da fonte canônica)
  -> site/scripts/canonical_artifacts.py (inventário SHA-256)
  -> ordax-design-tokens.css
  -> account.css
  -> login / cadastro / recuperação
```

O path `system/surface/ui/tokens.css` é versionado exclusivamente no `ordax-os`. O Site usa os CSS derivados por `tools/brand/build.py`, conferidos pelo SHA do commit Git, sem criar uma paleta ou repositório concorrente.

`account.css` pode definir aliases semânticos locais, mas não pode se tornar uma segunda autoridade de cor, raio, tipografia ou estado.

O portal autenticado `/conta/` pode ter composição própria de aplicação, desde que continue consumindo os mesmos tokens e contratos. Compartilhar identidade visual não significa compartilhar markup ou CSS monolítico.

## Localização

O owner de localização do portal é:

```text
ordaxsystems/ordax-os/site/public/i18n/
```

PT-BR é locale fonte/default e en-US deve manter paridade de chaves e placeholders para o escopo declarado como bilíngue.

Locale altera somente apresentação. Ele nunca altera:

- readiness de Identity;
- política legal;
- autorização de release;
- same-origin policy;
- gates fail-closed.

Não crie um segundo dicionário dentro de componentes React ou páginas isoladas. Novas implementações da Conta devem consumir o catálogo oficial antes de alegar paridade en-US.

## Download e execução USB

O site nunca hardcodeia uma release como “latest” nem fabrica disponibilidade.

`/download/` consome o catálogo same-origin gerado deterministicamente a partir do owner de publicações. Sem release explicitamente autorizada, o catálogo válido permanece vazio e a UI não apresenta download inventado.

Fluxo público do MVP:

```text
site público
  -> release oficial completa, depois de homologada
  -> imagem assinada e verificada pelo OS
  -> ferramenta externa (ex.: Rufus) grava a imagem
  -> boot e execução direta do USB
```

Conta online não é requisito para download público autorizado nem para o primeiro uso do MVP. Instalação em disco interno permanece fora do MVP enquanto o owner de produto não mudar esse contrato.

## Medição MCP na Conta — observacional e fechada por padrão

A experiência `Consumo e limites` possui a apresentação para as **chamadas
MCP observadas**, separadas de armazenamento, IA, assinatura e valores a
pagar. A única fonte numérica é o agregado privado do
`ordax-platform` (`ordax_get_product_mcp_usage_v1`), acessado pela
projeção assinada `GET /v3/product/usage`; nenhum catálogo paralelo
atribui saldos, franquias ou direitos.

O navegador solicita somente `GET /account/usage/mcp` com cookies
HttpOnly same-origin, pelo transporte público existente (Vercel →
Public Account Gateway → Account Gateway). A allowlist compartilhada
`account_transport_admission.mjs` admite essa rota exata, mas **não**
a libera antes da ativação pública da Conta. O gateway de identidade
verifica a sessão e envia o JWT unicamente **server-side** à URL HTTPS
canônica fixa da Platform, sem repassá-lo à Surface. A implementação
Python mantém a mesma fronteira para a composição correspondente;
a rota Edge TypeScript é a autoridade de produção, sem segundo medidor.

A leitura remota precisa da flag separada
`ORDAX_MCP_USAGE_READ_ENABLED=1`, desligada por padrão. Isso é
independente da flag de **coleta** MCP e nunca ativa billing. Quando
indisponível, anônima, desconectada ou em prévia de layout, a interface
mostra indisponibilidade, não zero. Mesmo com resposta real,
`coverage=partial_observational` e `billable=false` impedem
confundir amostras por mês UTC com franquia completa ou fatura.
A UI invalida os dados em logout/troca de sessão; nenhuma amostra é
persistida no browser.

Testes de fonte, bridge/isolamento, validação de respostas e
apresentação fazem parte do Public Site Candidate. Isso **não**
comprova implantação, ativação das flags, coleta real nem E2E público.

## Console MCP de dispositivos na Conta

A administração remota de dispositivos MCP é uma superfície autenticada da Conta. A apresentação permanece no Site; sessão, autorização e revogação permanecem no gateway/Platform. Não existe uma segunda autoridade no navegador.

Rotas públicas permitidas pelo bridge (todas exigem sessão da Conta; mutações exigem ainda contexto same-origin/CSRF e confirmação explícita):

| Método | Rota | Responsabilidade |
| --- | --- | --- |
| GET | /account/mcp/devices | Inventário dos computadores vinculados |
| GET | /account/mcp/authority?device_id=UUID | Apps/clientes e autoridade do computador exato |
| POST | /account/mcp/device-activate | Ativar o conjunto de capacidades de computador para o DEV selecionado |
| POST | /account/mcp/device-revoke | Revogar o computador exato e suas concessões |

A ativação é uma única decisão explícita do Owner para um computador DEV ativo. Ela só considera clientes OAuth que já deram consentimento para aquele dispositivo; a Platform continua sendo a única autoridade que emite grants e a ativação exige leitura posterior exata para ser confirmada. A repetição de uma ativação já concluída é idempotente. Não há endpoint público para criar grants por app, perfil ou projeto.

A tela apresenta nome, estado Online/Offline, apps conectados e o estado de ativação. Ativar ou revogar exige confirmação explícita. A revogação valida o UUID solicitado, confere o recibo do Owner e confirma por nova leitura que o dispositivo deixou o inventário. Expiração de consentimento não equivale a revogação.

Os caminhos antigos /account/mcp/revoke, /account/mcp/reauthorize, /account/mcp/device-grants, /account/mcp/central-targets, /account/mcp/project-onboarding e /account/mcp/github/repository-candidates não pertencem ao contrato público atual e devem permanecer não suportados. Não recriar seletores, proxies ou telas para esses fluxos no portal. Contratos internos da Platform não são automaticamente endpoints públicos.

A prova negativa de release testa as rotas de inventário, autoridade, ativação e revogação nos dois gateways sem enviar sessão, cookie, identificador real ou payload válido. Ela comprova apenas que as rotas chegam à barreira correta; não substitui E2E autenticado de Owner no navegador nem comprova que uma ativação real foi concluída.
## Build e validação

O source e o builder do Site vivem apenas em `ordax-os/main:site/`. Os artefatos DEV de Marca e Meridian são gerados da **mesma revisão Git do OS** pelo produtor canônico, sob `site/contracts/dev-artifact-lock.json` v3, conferindo origem Git, hashes e inventário; não clonar ou baixar releases do repositório histórico. Na raiz do monorepo:

```bash
python3 site/scripts/build.py check
python3 -m unittest discover -s site/tests -q
node --test site/tests/*.mjs
```

A produção `ordax-os-public` compõe o Site no mesmo commit via `tools/vercel/build.py`. O antigo staging `ordax-site` está **pausado** e não constitui outra autoridade ativa. Se voltar a ser necessário, reconectar primeiro a `ordax-os/main`, configurar corretamente origem/Identity e somente depois despausar. Não reconstruir kernel ou imagem USB por mudança exclusiva do Site.

Um bundle público válido não habilita Conta integral, cadastro, downloads nem promoção Stable; os gates de segurança e identidade são independentes. Estado operacional e provas reais: `site/docs/HANDOFF.md`.

Para provar o domínio real sem credenciais:

```bash
python tools/public-site/prove_deployment.py --origin https://ordax.com.br
```

Uma prova anônima verde não substitui E2E credenciado de login, cadastro, logout, expiração, recovery ou outras mutações de Conta.

## Deployment canônico

Há um único projeto oficial de produção do site público:

```text
Vercel team:    ordaxsystems
Project:        ordax-os-public
Git repository: ordaxsystems/ordax-os
Production:     main
Domain:         https://ordax.com.br
```

Não crie segundo projeto Vercel, domínio alternativo ou proxy paralelo para contornar quota, proteção, OIDC ou indisponibilidade temporária.

PRs são validados pelo `Public Site Candidate`. Deploy Git automático deve ficar restrito à `main`; previews automáticos de branches não são owner de validação.

**Merge não significa deploy.** O domínio só pode ser declarado atualizado depois que o deployment da `main` estiver `READY` e a prova externa confirmar o conteúdo esperado.

### Estado operacional observado em 2026-10-13 (histórico — não é o estado atual)

> Registro datado preservado como evidência do bloqueio da época. Sem prova
> externa posterior de deployment `READY` registrada aqui, **não** conclua a
> partir desta seção se a produção está ou não atrás da `main` hoje; o estado
> operacional corrente pertence a `site/docs/HANDOFF.md` e a
> `docs/contracts/public-site-deployment.json`.

Após a consolidação da família pública de identidade, a Vercel registrou no commit da `main`:

```text
Deployment rate limited — retry in 24 hours.
```

Isso é um bloqueio externo de publicação, não autorização para criar hosting paralelo. A `main` continua sendo a fonte de código; produção pode permanecer temporariamente atrás dela até um deployment canônico concluir.

Detalhes operacionais e observações de runtime pertencem a `docs/contracts/public-site-deployment.json` e às evidências datadas, não devem ser duplicados indefinidamente aqui.

## Segurança

Invariantes permanentes do portal:

- nenhum private key, service-role key, password ou bearer token em `site/` nem nos artefatos públicos;
- nenhum token de sessão legível pelo JavaScript público;
- nenhum acesso browser direto a storage privilegiado;
- Identity e Sync same-origin por padrão;
- state changes exigem as proteções de origem/CSRF declaradas pelo gateway;
- responses de Conta/Sync sensíveis permanecem `no-store`;
- `Set-Cookie` só pode atravessar adapters conforme allowlist e atributos do contrato;
- disponibilidade de Conta e download falham fechado;
- fixtures, playgrounds e mocks nunca contam como prova de runtime;
- conteúdo legal aceito é versionado e ligado a digest; não reescreva receipts históricos.

## Regras para evolução

Ao alterar o site:

1. identifique o owner existente antes de criar arquivo, stylesheet, catálogo ou serviço novo;
2. reutilize o owner quando o conceito for o mesmo;
3. se uma nova superfície tiver responsabilidade distinta, documente a fronteira em vez de compartilhar estado implicitamente;
4. não use CSS/JS para contornar um gate server-authoritative;
5. não duplique estado do contrato em documentação narrativa;
6. preserve evidência histórica em `docs/evidence/`, mas mantenha este arquivo descrevendo somente a arquitetura vigente;
7. não promova `/conta/` React ou qualquer substituição grande sem remoção atômica da implementação anterior e gates equivalentes ou mais fortes;
8. não declare produção atualizada sem prova do deployment canônico.

## Referências

- `MVP.md`
- `docs/BRAND-SSOT.md`
- `docs/RELEASE-COMPLIANCE.md`
- `docs/contracts/public-site.json`
- `docs/contracts/public-site-deployment.json`
- `docs/contracts/public-identity.json`
- `docs/contracts/public-auth-hardening.json`
- `docs/contracts/public-legal-readiness.json`
- `docs/contracts/public-release-catalog.json`
- `docs/contracts/release-compliance.json`
- `docs/evidence/`
