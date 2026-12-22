# Release notes do OrdaX — rascunho interno

> **Estado deste documento: rascunho interno, ainda não publicado.**
> Nenhuma versão nova foi publicada, não há download novo e nenhuma
> data está prometida. Os marcadores `<versão>`, `<data>`, `<canal>` e
> `<público>` só são preenchidos com a palavra do dono e prova do
> canal correspondente. Até lá, nada aqui é anúncio de lançamento.

Este documento guarda o modelo das notas de uma publicação real e o
rascunho do que poderá ser dito ao usuário. Ele complementa
[`CHANGELOG-USUARIO.md`](CHANGELOG-USUARIO.md), que registra em
linguagem de usuário o que foi preparado e revisado; as release notes
são uma entrada por publicação real, nunca por leva interna de
trabalho.

## Modelo da nota para o usuário (preencher só na publicação real)

> ## OrdaX `<versão>` — `<data>` (`<canal: Web/Desktop/OS>`)
>
> Quem recebe: `<público>`. Como atualizar: `<instrução curta, só
> após prova do canal>`.
>
> *Estado honesto: o OrdaX segue em desenvolvimento/homologação.
> Esta versão só existe quando número, data e canal acima forem
> preenchidos com uma publicação real — até lá, nada aqui é anúncio
> de lançamento.*
>
> ### Novidades (preparadas e revisadas; confirmar na versão publicada)
>
> - **Sua conta, mais protegida:** avisos de entrar/criar Conta OrdaX
>   traduzidos (pt/en), erros explicados do jeito certo e permissão
>   nunca aprovada no escuro — se os detalhes do pedido falharem, o
>   botão de aprovar fica bloqueado.
> - **Site e idioma:** página de demonstração reforçada contra
>   conteúdo digitado virar código na página de outra pessoa;
>   catálogo de versões com checagens de consistência.
> - **No computador (Desktop):** tela inicial mais acessível (título,
>   idioma declarado, estrutura para leitores de tela) e menus Editar
>   e Exibir.
> - **Bastidores (resumido e rotulado):** trava contra apagar a pasta
>   errada nas ferramentas de inicialização, falhas da tela de
>   abertura registradas em vez de silenciosas, vigilância automática
>   contra vazamento de senhas/chaves no código e documentação
>   corrigida para dizer o que existe, o que está em preparação e o
>   que é plano.
>
> ### Correções
>
> - `<preencher a partir do changelog técnico da versão publicada —
>   não copiar defeitos internos sem tradução para o efeito percebido
>   pela pessoa>`
>
> ### Conhecido / ainda não
>
> - Nenhuma versão nova foi publicada e não há download novo; nenhuma
>   mudança acima chegou ao seu aparelho ou à sua conta.
> - As provas em aparelho de verdade (ligar pelo pendrive, atualizar,
>   recuperar de um erro) continuam pendentes e são obrigatórias
>   antes do lançamento.
> - Desconfie de qualquer página que ofereça "baixar o OrdaX" em nome
>   do projeto enquanto não houver anúncio oficial com número, data e
>   instruções.

## Notas técnicas (interno)

- **Identidade atual:** `OrdaX Prototype v0.1.0`,
  `maturity=prototype`, `stableRelease=false`
  (`system/contracts/product-version.mjs`). Avanço de versão só por
  intenção deliberada de composição/candidato, SemVer estritamente
  maior, sem regressão; merge isolado não prova nem exige nova
  versão (ver [`VERSION-GOVERNANCE.md`](VERSION-GOVERNANCE.md)). Não
  derivar versão de número de PR/Entrega.
- **Canais e gates:** esta nota não declara nenhum canal pronto.
  Canal Stable/MVP é o canal oficial assinado de commit exato, nunca
  `main` não revisada (ver [`RELEASE-CHANNEL.md`](RELEASE-CHANNEL.md)).
- **Upgrade/rollback:** `<preencher por canal com a prova
  correspondente>` — só instruir atualização com recibo do canal
  citado.
- **Trava editorial:** não afirmar lançamento, versão, data,
  download ou disponibilidade sem publicação real decidida pelo
  dono; não afirmar que algo "funciona" ou ficou "mais rápido" sem
  execução no ambiente oficial; recurso futuro só como pendência.

## Checklist de preenchimento (antes de publicar)

1. O dono decide número de versão (avanço SemVer deliberado em
   `system/contracts/product-version.mjs`), canal e público.
2. Publicação real do canal comprovada com recibo citado.
3. CI/testes executados no ambiente oficial sobre o commit publicado.
4. Cada item de "Novidades/Correções" conferido contra o que de fato
   entrou na versão publicada — não contra o estoque local inteiro
   ainda não publicado.
5. Instrução de atualização/rollback testada no canal; limitações
   conhecidas atualizadas, removendo só o que ganhou prova.
6. Identificadores internos removidos de qualquer texto derivado de
   diff antes de exposição pública.
7. Publicar a nota junto da publicação real — nunca antes dela.
