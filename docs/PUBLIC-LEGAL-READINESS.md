# OrdaX — prontidão jurídica pública e Conta

Este documento descreve os gates da publicação pública. A autoridade dos valores executáveis continua em docs/contracts/public-legal-readiness.json, no owner de Identity/Platform e nos workflows de ativação. A aprovação humana permanece em docs/legal/review/APROVACAO-E-ATIVACAO.md.

## Fronteiras independentes

1. **Desenvolvimento e integração:** podem avançar sem aprovação jurídica externa; testes locais e previews não ativam cadastro.
2. **Autenticação:** login, cadastro e recuperação obedecem ao gateway e à política autoritativa do servidor. A UI não pode fabricar aceite, versão legal ou readiness.
3. **Conta completa:** sincronização, recuperação, exportação, encerramento, revogações e demais capacidades só podem ser anunciadas após seus próprios contratos e provas.
4. **Publicação jurídica:** exige documentos aprovados, identidade/canais confirmados, bytes publicados idênticos aos aprovados e ativação explícita no owner de Identity/Platform.

Uma falha no gate jurídico não deve bloquear desenvolvimento, boot offline ou aplicações locais. Também não pode ser contornada por flags de frontend, hashes reescritos ou políticas paralelas.

## Estado público observado em 2026-12-01

> Frescor: esta é uma observação datada (2026-12-01), não um fato permanente.
> Revalidar antes de qualquer decisão de ativação e registrar aqui o novo
> resultado de `tools/public-site/prove_deployment.py`; até lá, tratar o
> estado abaixo como histórico. Semântica do contrato: em
> `docs/contracts/public-legal-readiness.json`, `documents.*.final=true` e os
> flags booleanos `identity_activation_requirements.*=true` (exceto
> `account_lifecycle_contract`, que é o caminho do contrato de ciclo de
> vida, não um flag) significam apenas source/fluxo presentes
> ("source-ready"), **não** aprovação jurídica humana nem fluxo habilitado
> em produção. O valor `account_activation_ready=false` nesse contrato,
> zero snapshots aprovados em `docs/contracts/public-legal-snapshots.json`
> (`status=no-approved-snapshots`, observado em 2026-12-21) e esta revisão
> humana pendente mantêm a ativação fechada; a autoridade continua sendo o
> contrato, o owner de Identity/Platform e o workflow de ativação. Fluxo
> existir em source (ex.: encerramento) não implica switch ligado no gateway.

- O endpoint de política em produção informa active=true, mas registrationEnabled=false e publicRegistrationEnabled=false. Portanto, cadastro público permanece fechado.
- A política publicada referencia a versão 2026.10.09 para privacidade e termos.
- Os bytes servidos em /privacidade/ e /termos/ não correspondem aos SHA-256 registrados na política. A prova tools/public-site/prove_deployment.py --origin https://ordax.com.br falha com public-legal-integrity:published-legal-document-hash-mismatch:privacy.
- A revisão humana em docs/legal/review/APROVACAO-E-ATIVACAO.md continua pendente: identidade e canal oficial do controlador, contato de privacidade, mapeamento LGPD, fornecedores/regiões, retenção, público/idade, regras comerciais, direitos dos titulares e aprovação dos textos finais.
- O contrato técnico docs/contracts/public-legal-readiness.json não é aprovação jurídica humana. Não inferir que campos técnicos final ou migrações aplicadas substituem a revisão e a aprovação pendentes.
- Não alterar os hashes da política histórica para fazê-los coincidir com o HTML atual. Não habilitar cadastro, não executar workflow de ativação e não declarar a Conta integral pronta.

## Sequência segura para futura ativação

1. Concluir e registrar as decisões pendentes no roteiro de aprovação, sem inventar dados do operador.
2. Aprovar os textos finais e criar snapshots legais versionados e imutáveis no owner do Site.
3. Registrar os bytes exatos e seus hashes no contrato de snapshots; preservar políticas e recibos históricos.
4. Publicar os snapshots e verificar os bytes efetivamente servidos em HTTPS.
5. Executar o workflow oficial de ativação, que atualiza a política no owner de Identity/Platform e emite recibo.
6. Provar cadastro, aceite server-side, confirmação de e-mail, login/logout, recuperação e ciclo de vida da Conta contra produção.
7. Só então habilitar os switches correspondentes no deploy homologado. Cada capacidade da Conta continua sujeita ao próprio gate.

## Desenvolvimento, site e distribuição

- O source do Site permanece em ordax-os/site/; Vercel ordax-os-public publica a partir do monorepo.
- O deploy READY não prova aprovação legal, cadastro habilitado nem Conta integral.
- Creator e o writer/instalador físico foram aposentados. A proposta de imagem oficial + Rufus em docs/proposals/ORDAX-OS-OFFICIAL-IMAGE-AND-RUFUS.md é futura, não implementada e não é gate atual de desenvolvimento.
- Nenhuma prova QEMU ou seed RAW deve ser anunciada como imagem oficial completa. Não realizar gravação física sem um fluxo de distribuição aprovado e prova específica.

## Comandos de verificação

Na raiz do repositório:
- python tools/public-site/prove_deployment.py --origin https://ordax.com.br
- python tools/public-site/auth_activation_preflight.py check
- python tools/public-site/auth_activation_preflight.py require-ready

O primeiro verifica a publicação real; os dois seguintes verificam os gates locais. Um resultado local positivo não substitui a prova HTTP nem a aprovação humana.

## Autoridades

O workflow `.github/workflows/public-legal-policy-activation.yml`: **único** fluxo autorizado para ativar a política jurídica pública; não executar em PRs ou previews.

- Revisão humana: docs/legal/review/APROVACAO-E-ATIVACAO.md
- Contrato de readiness: docs/contracts/public-legal-readiness.json
- Snapshots imutáveis: docs/contracts/public-legal-snapshots.json e tools/public-site/legal_snapshots.py
- Arquitetura pública: docs/PUBLIC-SITE.md
- Site e publicação: site/, tools/public-site/ e workflows .github/workflows/public-legal-*
- `.github/workflows/public-legal-policy-activation.yml`: **único** workflow manual autorizado a ativar a política jurídica; exige execução na `main`, confirmação explícita e credencial server-only. Sua existência não substitui a aprovação humana nem libera a ativação enquanto os gates jurídicos permanecerem pendentes.

Não criar uma segunda política de cadastro ou um novo registro de status.
