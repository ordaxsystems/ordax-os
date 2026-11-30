# OrdaX Development USB — Git-first

Status: GUIA OPERACIONAL PARA MÍDIAS OWNER/DEVELOPMENT JÁ PROVISIONADAS

## Escopo

Este documento cobre somente um OrdaX Development USB que já inicia e possui o checkout de trabalho preparado. Ele não descreve a fabricação de uma nova mídia, reinstalação, regravação ou distribuição pública.

O OrdaX Creator, o Core de preparação, o gravador físico e o pipeline de produção de mídia Owner/Development foram aposentados. Não existe atualmente um gravador OrdaX ou uma imagem completa pronta para Rufus.

A direção futura de distribuição é uma única imagem oficial, assinada e completa, gravada por ferramenta externa como Rufus. Ela continua sem implementação e está registrada apenas em docs/proposals/ORDAX-OS-OFFICIAL-IMAGE-AND-RUFUS.md. O seed de bootstrap atual não é uma instalação completa.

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

O resultado deve ser confirmado no dispositivo: SHA ativo, recibo do Supervisor, estado de saúde e ausência de transação pendente. Download, commit no GitHub ou CI verde não comprovam ativação física.

## Preservação e recuperação

- Alterações locais rastreadas e não rastreadas são preservadas; conflitos interrompem a troca.
- Rollback usa o mecanismo existente e não apaga dados do usuário.
- Uma revisão anterior conhecida permanece identificável pelo estado mantido em /state/ordax.
- Problemas de rede, origem, integridade, espaço ou ancestralidade devem ser reportados como fase específica; não regravar mídia para mascarar uma falha recuperável do Pull.

## O que não faz mais parte do fluxo

Não existe workflow de criação de ZIP/RAW Owner/Development via Creator, instalador Windows, writer RAW, descoberta de disco por app, nem comando de atualização paralelo. Não reinstalar Creator nem reativar scripts ou contracts históricos.

Uma nova mídia só volta a ser distribuída depois de existir uma imagem oficial completa, reproduzível, assinada e validada, com layout, expansão, readback, boot UEFI e recovery demonstrados. Até lá, esta operação limita-se às mídias que já foram provisionadas.
