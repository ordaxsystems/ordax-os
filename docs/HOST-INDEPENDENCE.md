# Host Independence

Status: POLÍTICA CANÔNICA DE BUILD E RUNTIME
Revisado em: 2026-12-21 (auditoria documental; revisão documental, sem execução de código/CI).
Não prova: gravador/instalador próprio, imagem completa ou boot físico (limites no texto).

## Objetivo

O OrdaX não pode depender de WSL, QEMU, PowerShell, Bash, uma distribuição Linux específica ou um desktop específico como autoridade de código. Diferenças entre hosts devem ficar nos adapters necessários; source, contratos de produto, trust, integridade e comportamento pertencem aos owners canônicos.

## Build e runtime

O fluxo de build reproduzível permanece:

    ordax-os/main
      -> receita versionada
      -> ambiente de build fixado
      -> CI
      -> testes e provenance
      -> manifesto/hash/artefato

O host Windows, Linux ou macOS do desenvolvedor não se torna source authority. Ferramentas de build locais são opcionais quando existir suporte ao host. Kernel, initramfs, boot, Surface e composição Native não devem depender de estado manual ou de uma máquina específica.

## Distribuição inicial por USB

O OrdaX Creator e o gravador físico próprio foram aposentados. O OS não mantém Core de escrita de disco, app Windows de instalação, target-discovery de instalador ou updater de mídia.

A proposta futura é uma única imagem oficial completa e assinada, gravada com uma ferramenta externa como Rufus. Ela ainda não está implementada. O seed atual é bootstrap, não uma imagem completa de instalação. A estrutura futura está em docs/proposals/ORDAX-OS-OFFICIAL-IMAGE-AND-RUFUS.md.

A ferramenta externa de gravação será somente um mecanismo para escrever bytes em mídia. Não será owner de releases, signing, verificação, ativação ou recuperação. Depois do primeiro boot, o OrdaX continua usando o Supervisor como único owner de atualização, saúde, rollback e recuperação.

## QEMU e shell

QEMU é infraestrutura opcional de teste, não dependência do produto. Builds ou testes específicos de boot podem usá-lo quando forem causalmente necessários; isso não torna QEMU requisito da máquina do usuário.

Shell e PowerShell podem ser wrappers operacionais pequenos. Não podem se tornar a única implementação de política de produto, identidade, verificação de release ou atualização.

## Invariantes

- Uma responsabilidade possui um único owner.
- Não criar app instalador, gravador ou updater próprio em paralelo.
- Não assumir acesso a mídia física apenas porque o host é de desenvolvimento.
- Verificar integridade e proveniência antes de ativar qualquer release.
- Não anunciar uma imagem como pronta antes de comprovar o layout, boot, expansão, recovery e compatibilidade com capacidades de USB diferentes.
