# Distribuição futura do OrdaX OS por imagem oficial + Rufus
Imagem oficial completa do OrdaX OS para USB: direção futura, ainda sem imagem publicada.

**Status:** PROPOSTA FUTURA — NÃO IMPLEMENTADA, NÃO É GATE DE LANÇAMENTO E NÃO AUTORIZA GRAVAÇÃO FÍSICA.

## Decisão atual

O produto OrdaX Creator foi retirado do source ativo. Não existe aplicativo Windows próprio, Core de preparação, gravador OrdaX, publicador físico, canal de atualização do Creator ou fluxo de instalação Native dependente desse produto.

A distribuição pretendida é uma imagem oficial do OrdaX OS, escrita pelo usuário com o **Rufus**, sem manter um segundo instalador OrdaX. O Rufus será uma ferramenta externa de gravação de imagem; não será parte do OS, não será incorporado ao repositório e não assumirá as responsabilidades de confiança, integridade, boot, atualização ou recuperação do OrdaX.

Esta proposta é apenas o registro estrutural da direção futura. Não deve gerar implementação, workflow, pacote, interface, release ou fila paralela até existir decisão explícita de retomada.

## Limite entre a ferramenta de gravação e o sistema

**Rufus / ferramenta externa**
- recebe a imagem oficial publicada pelo OrdaX;
- grava os bytes da imagem no pendrive escolhido pelo usuário;
- não compõe o sistema, não escolhe versões de componentes e não substitui a verificação de releases assinadas;
- não é dependência de execução do OrdaX depois do primeiro boot.

**OrdaX OS**
- produz uma imagem reproduzível e identificada por revisão;
- publica manifesto, hashes, tamanho e proveniência verificáveis;
- contém o layout de boot e os dados necessários a uma instalação funcional;
- verifica a identidade e integridade do conteúdo antes de ativá-lo;
- mantém o Supervisor como único owner de atualização, saúde, ativação, rollback e recuperação depois do boot.

## Requisitos para uma futura imagem completa

A imagem não poderá ser apenas o seed atual de bootstrap. O seed de duas partições é um artefato mínimo de bootstrap e não deve ser anunciado como instalação completa.

Uma futura imagem de distribuição deverá:

1. conter o boot UEFI e os artefatos do OrdaX necessários à primeira inicialização;
2. materializar um layout final coerente com o contrato de armazenamento escolhido;
3. incluir a release verificável e o estado inicial necessários ao primeiro boot, sem depender de Creator, de uma segunda aplicação ou de downloads não documentados;
4. suportar pendrives de capacidades diferentes sem truncar dados nem deixar espaço inacessível silenciosamente;
5. definir expansão segura de partições/filesystems no primeiro boot, com validação, idempotência, recuperação e preservação dos dados;
6. possuir hashes, tamanhos, manifesto, assinatura e proveniência vinculados à mesma revisão;
7. manter uma cópia conhecida e um caminho offline de recuperação quando o desenho de release exigir;
8. ser testada por gravação de imagem em mídia descartável, readback, boot UEFI real, cold health, reboot offline e recuperação.

O Portable USB v2 pode servir como referência de layout durante o desenho, mas sua prova descartável não equivale a layout físico homologado ou imagem completa publicada.

## Limites atuais que impedem a imagem completa

O código de prova Portable v2 não é um gerador de distribuição:

- tools/portable-release-image/build.py produz somente o system.erofs imutável a partir do bundle normalizado.
- bootstrap/portable-v2/qemu_boot.py monta um disco RAW descartável de tamanho fixo, definido pelo contrato de teste (3 GiB), com ESP FAT32 e dados exFAT. O runner QEMU e o runner UEFI removem o disco ao terminar; não publicam nem preservam uma imagem.
- O release usado na prova QEMU é assinado com chave efêmera de CI. Essa assinatura comprova o caminho de boot do candidato, mas não substitui a assinatura oficial vinculada à custódia canônica.
- O código atual contém expansão online do ext4 usado pelo estado persistente, mas não contém um responsável pela expansão da partição e do filesystem exFAT de dados. Assim, uma imagem fixa não pode prometer uso seguro de pendrives maiores nem deixar o espaço excedente implicitamente inacessível.

Consequências: não reutilizar stage_disk como escritor de release, não publicar o RAW de QEMU como imagem oficial e não declarar capacidade variável concluída. A implementação da imagem completa depende de um desenho verificável de expansão exFAT e do fechamento da validação de assinatura com a chave canônica. O Rufus continua externo; nenhuma dessas etapas autoriza gravação física.

## Fluxo futuro pretendido

ordax-os/main
  -> build determinístico da imagem completa
  -> manifesto + hashes + assinatura + proveniência
  -> publicação de um único artefato oficial
  -> usuário grava a imagem com Rufus
  -> OrdaX verifica a release e inicia
  -> Supervisor assume atualização, health, rollback e recovery

## Critério para recriar uma ferramenta própria

Uma ferramenta OrdaX só poderá ser proposta novamente se uma necessidade concreta não puder ser atendida pelo fluxo de imagem oficial + Rufus. A proposta deverá demonstrar o problema, comparar a alternativa externa, delimitar uma única responsabilidade e provar que não cria um segundo updater, publicador, executor, autoridade de integridade ou caminho de instalação paralelo.

Até lá, Creator permanece aposentado. Não restaurar código, workflows, contratos executáveis, versões, instalação Windows ou referências operacionais antigas. A proveniência histórica continua disponível no Git.
