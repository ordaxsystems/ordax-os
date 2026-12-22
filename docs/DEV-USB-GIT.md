# OrdaX Development USB — Git-first

Status: GUIA OPERACIONAL PARA MÍDIAS OWNER/DEVELOPMENT JÁ PROVISIONADAS

> Canal: owner-dev-usb (mídia já provisionada). Artefato: checkout existente. Claim permitido: atualização Git-first; não permitido: fabricação/distribuição. Vizinhos: [USB-DEV-IMAGE](USB-DEV-IMAGE.md) · [MINIMAL-USB-BOOTSTRAP](MINIMAL-USB-BOOTSTRAP.md) · [PHYSICAL-MEDIA](PHYSICAL-MEDIA.md) · [CURRENT-STATE](CURRENT-STATE.md).

## Escopo

Este documento cobre somente um OrdaX Development USB que já inicia e possui o checkout de trabalho preparado. Ele não descreve a fabricação de uma nova mídia, reinstalação, regravação ou distribuição pública.

O OrdaX Creator, o Core de preparação e o gravador OrdaX próprio foram aposentados (ADR-032). Isso **não** significa que não exista imagem gravável: a imagem **Owner Development** atual é gravável via Rufus em modo DD (ver [USB-DEV-IMAGE](USB-DEV-IMAGE.md)) — é o canal interno do dono, não assinada, com Secure Boot desligado e retenção de 1 dia por carregar chave semeada. O que não existe é gravador OrdaX próprio nem imagem **Stable/oficial assinada** pronta para distribuição.

A direção futura de distribuição é uma única imagem oficial, assinada e completa, gravada por ferramenta externa como Rufus. Ela continua sem implementação e está registrada apenas em docs/proposals/ORDAX-OS-OFFICIAL-IMAGE-AND-RUFUS.md. O seed de bootstrap atual não é uma instalação completa nem é a imagem Owner Dev (ver tabela de artefatos em [MINIMAL-USB-BOOTSTRAP](MINIMAL-USB-BOOTSTRAP.md)).

## Atualização de uma mídia existente

O mecanismo de execução do Pull é bootstrap/dev-base/ordax-pull. O Watcher de recuperação e o Supervisor alternam a propriedade do Pull sem concorrência: com o Supervisor ativo, o Watcher delega o refresh ao Supervisor; sem Supervisor, o Watcher assume o Pull. O Supervisor continua sendo a autoridade única de staging, ativação, health e rollback; não existe um segundo updater por host.

Fluxo normal:

    checkout Owner/Development existente
      -> ordax-pull
      -> obter e validar ordax-os/main
      -> staging transacional
      -> verificação e promoção pelo Supervisor
      -> health
      -> current-commit atualizado

O Pull usa main como source authority, exige ancestralidade válida e preserva alterações locais. Se o checkout estiver modificado, não força descarte nem usa git reset --hard como recuperação silenciosa.

Comandos disponíveis no sistema em execução:

- ordax-pull: solicita atualização explícita a partir da main.
- ordax-rollback: executa o rollback canônico pela entrada existente ordax-pull --rollback, sem criar outro mecanismo.
- ordax-run: inicia a composição do OS depois de a revisão estar pronta.
- ordax-pull --status: estado legível por máquina do Pull e do checkout (HEAD, main em cache, dirty, última fase, lock, transação); só leitura, sem rede nem escrita.
- ordax-pull --acquire-candidate SHA: materializa os blobs do payload sparse do candidato já buscado no banco de objetos local, sem tocar checkout, estado nem lock. O fetch num clone parcial `blob:none` traz só commits e árvores; o Supervisor roda este modo logo após o fetch, e só então o candidato está de fato em cache para o handoff aplicar mesmo se a rede cair.
- ordax-commit: confirma (`commit -m MENSAGEM [--all]`) ou guarda (`stash [-m MENSAGEM] [--all]`) as edições locais que travam boot e Pull; nunca descarta, reseta ou limpa nada.

O resultado deve ser confirmado no dispositivo: SHA ativo, recibo do Supervisor, estado de saúde e ausência de transação pendente. Download, commit no GitHub ou CI verde não comprovam ativação física.

## Preservação e recuperação

- Alterações locais rastreadas e não rastreadas são preservadas; conflitos interrompem a troca.
- Edições locais podem ser resolvidas com `ordax-commit commit -m MENSAGEM` (vira commit local e desbloqueia o boot verificado; o Pull seguinte exige o push para `origin/main`) ou `ordax-commit stash` (guarda as edições e deixa o checkout limpo). `ordax-pull --status` mostra o estado antes de decidir.
- Um boot com checkout sujo registra `recovery-dirty-checkout` em `boot-last.tsv` (e não `recovery-no-checkout`, reservado a checkout ausente ou inconsistente); o diagnóstico pós-boot distingue o caso recuperável por `commit`/`stash`.
- Um checkout com metadados inválidos e commit local fora da main remota não é perdido: o Pull conclui a troca e preserva o checkout antigo em `.ordax-interrupted.<pid>` (com o commit e seus objetos); copie ou envie o commit a partir de lá antes de apagar.
- Numa mídia já provisionada sem `ordax-commit` instalado, a recusa por checkout sujo extrai o helper do candidato já disponível para `/state/ordax/ordax-commit` e indica o caminho; o próximo Pull bem-sucedido instala o helper pelo caminho canônico.
- Rollback usa o mecanismo existente e não apaga dados do usuário.
- Uma revisão anterior conhecida permanece identificável pelo estado mantido em /state/ordax.
- Problemas de rede, origem, integridade, espaço ou ancestralidade devem ser reportados como fase específica; não regravar mídia para mascarar uma falha recuperável do Pull.

## O que não faz mais parte do fluxo

Não existe workflow de criação de ZIP/RAW Owner/Development via Creator, instalador Windows, writer RAW de distribuição/app, descoberta de disco por app, nem comando de atualização paralelo (o executor owner-dev em disco descartável é CLI local separada, ver [ARM64-AND-DISK-INSTALLER](ARM64-AND-DISK-INSTALLER.md), não workflow/app deste fluxo). Não reinstalar Creator nem reativar scripts ou contracts históricos.

Uma nova mídia **de distribuição** só volta a ser distribuída depois de existir uma imagem oficial completa, reproduzível, assinada e validada, com layout, expansão, readback, boot UEFI e recovery demonstrados. Até lá, esta operação limita-se às mídias Owner/Development já provisionadas (fabricação de mídia dev nova: [USB-DEV-IMAGE](USB-DEV-IMAGE.md)).
