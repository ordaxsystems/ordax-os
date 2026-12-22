# Fechamento jurídico da Conta OrdaX — decisões para aprovação

**Estado: PENDENTE, não vigente.** Este é o único roteiro de revisão das
minutas em `docs/legal/review/`. Não altera os avisos públicos,
versões, data de vigência nem switches de cadastro.

| Decisão | Responsável | Estado |
| --- | --- | --- |
| Forma inicial de operação: **pessoa física sem empresa** | Operador | **DEFINIDO** (declarado pelo operador) |
| Nome civil do operador/controlador e canal oficial de suporte, com confirmação de identidade | Operador | PENDENTE |
| Contato público funcional de privacidade; endereço ou outros dados apenas se juridicamente necessários | Operador e jurídico | PENDENTE |
| Canal de privacidade/titulares e encarregado quando aplicável | Operador e jurídico | PENDENTE |
| Mapeamento real dos dados/fluxos e bases legais LGPD por finalidade | Produto e jurídico | PENDENTE |
| Fornecedores, regiões, compartilhamento e transferência internacional | Operação e jurídico | PENDENTE |
| Prazos e políticas de retenção, exclusão, logs e backups | Produto e jurídico | PENDENTE |
| Público-alvo/idade mínima e regras de menores | Produto e jurídico | PENDENTE |
| Regras de cobrança, apps, marketplace, conteúdos e suporte efetivamente lançados | Produto e jurídico | PENDENTE |
| Direitos, exportação, encerramento, suporte e exceções legais | Produto e jurídico | PENDENTE |
| Textos jurídicos completos, versão e data de vigência | Jurídico e operador | PENDENTE |
| Validação dos HTML publicados e ativação via workflow, com recibo sanitizado | Operação | BLOQUEADO ATÉ APROVAÇÃO |
| E2E de cadastro, confirmação e recuperação com aceite real e logs sanitizados | QA/Segurança | BLOQUEADO ATÉ APROVAÇÃO |

## Identificação e futura constituição de empresa

O único SSOT técnico do operador é `docs/contracts/public-legal-readiness.json`
no objeto `operator`. Nesta etapa, `legal_form=natural_person`, sem CNPJ.
Nome civil e e-mail público ainda não foram informados; não inferir
identidade a partir do GitHub ou do chat.

Não publicar CPF ou residência por padrão. Validar quais informações
jurídicas precisam constar nos documentos finais com o responsável
e o revisor. Se houver futura constituição de empresa, não fazer
substituição silenciosa no frontend nem reaproveitar recibos de aceite
para outra versão contratual; executar atualização jurídica/versionada,
comunicação adequada e revisão dos responsáveis pelo tratamento.

## Sequência de ativação sem bypass

1. Aprovar textos finais, identidade do controlador, canais e decisões de
   privacidade/comércio. Não substituir pendências por fatos presumidos.
2. Gerar HTML acessível, versionado e imutável a partir do source do Site
   em `site/public/privacidade/index.html` e `site/public/termos/index.html`
   e preparar o snapshot imutável para a rota pública versionada
   `legal/<version>/<privacidade|termos>/index.html` exigida por
   `docs/contracts/public-legal-snapshots.json`. Essa rota é a rota pública
   do contrato, não um caminho de filesystem do repositório: o destino em
   filesystem no owner do Site (hoje `site/public/legal/` não existe) deve
   ser confirmado com esse owner antes de criar qualquer diretório — não
   criar `legal/` na raiz nem em `docs/`. O snapshot deve ter SHA-256 e
   tamanho idênticos aos bytes-fonte aprovados, sem reescrita pelo builder
   (`sha256_and_size_must_match_exact_source_bytes=true`,
   `public_builder_may_rewrite_snapshot=false`). A página mutável
   `/privacidade/` e `/termos/` não substitui o snapshot versionado. A
   sequência completa (registrar hashes, publicar, verificar bytes servidos
   e ativar pelo workflow oficial) é a de `docs/PUBLIC-LEGAL-READINESS.md`
   e do passo 4 abaixo; este passo não a antecipa.
3. Atualizar de forma revisada `docs/contracts/public-legal-readiness.json`,
   com `final=true`, identificadores estáveis e datas efetivas. A marcação
   **não é** autorização para ativar toda a Conta.
4. Publicar no domínio canônico e comprovar os **bytes exatos** das duas
   páginas. O workflow manual compara o SHA-256 com a fonte e ativa a
   política PostgreSQL por RPC privilegiada no `ordax-platform`.
5. Verificar política ativa, intenção de cadastro válida e seu consumo
   em uma única transação com criação de conta/recibo legal.
6. Executar E2E de confirmação de e-mail, login, sessão e logout,
   recuperação, revogação, limites de abuso, exportação e encerramento;
   verificar redirecionamentos Supabase e fluxos Web/Native.
7. Ativar os switches de produção apenas no commit e deploy homologados;
   manter rollback e Guest Mode.

**Distinção legal importante:** o aceite obrigatório dos Termos de Uso não
é autorização genérica de tratamento de dados pessoais. As bases legais
devem ser fundamentadas separadamente.

SSOT de gate: `docs/contracts/public-legal-readiness.json`,
`docs/contracts/public-auth-hardening.json` e
`infra/supabase/product/account_destination_migration_plan.json`.
