# Secure Boot (shim + MOK) — desenho fail-soft, sem brickar

> Canal: owner-dev-usb / portable-v2 (imagens atuais não assinadas). Artefato: desenho/planner/produtor de assinatura (`boot/esp/secure_boot.py`, `boot/esp/sign.py`), sem imagem assinada publicada. Claim permitido: desenho fail-soft; não permitido: Secure Boot provado. Vizinhos: [USB-DEV-IMAGE](USB-DEV-IMAGE.md) · [CURRENT-STATE](CURRENT-STATE.md).

Estado honesto: **nenhuma imagem OrdaX atual é assinada para Secure Boot**
e Secure Boot continua não reivindicado (`secure-boot` em
`not_claimed_for_mvp`, `secure_boot_proven: false` no recibo da imagem).
Este documento é o desenho e o que já está implementado para chegar lá
sem nunca piorar o boot atual. Implementação: `boot/esp/secure_boot.py`
(planner/installer do layout da ESP), ligado opcionalmente em
`tools/owner-usb-dev-image/build.py` (`install_loader(secure_boot_inputs=...)`);
status somente-leitura em `system/surface/runtime/secure_boot_status.py`.
Produtor dos artefatos assinados: `boot/esp/sign.py` (sbsign do segundo
estágio e do kernel, UKI via ukify assinado com a MOK, `sbverify` de cada
PE contra o certificado MOK, certificado DER para enrolamento), com o
mesmo contrato fail-soft: ferramenta/input ausente ou verificação falha
degrada para `unsigned-fallback` com motivos nomeados, saídas parciais
removidas, chave privada nunca impressa/copiada/recibada e recusada se
legível por grupo/outros. O build da imagem do dono aceita o conjunto via
`--shim/--mok-manager/--second-stage/--mok-cert/--uki/--signed-kernel/
--expected-mok-sha256` e registra modo/motivos/`claim_ready` no recibo
(`secure_boot_proven` continua `false`). Prova de CI dispatch:
`.github/workflows/secure-boot-signing-proof.yml` — usa os segredos
`ORDAX_MOK_KEY_B64`/`ORDAX_MOK_CERT_B64` se provisionados, senão gera MOK
efêmera no runner (destruída ao fim, nunca enviada como artefato) e o
shim assinado do pacote da distro só para provar a mecânica; isso não é
a MOK de produção nem substitui o shim-review próprio.

## Por que shim+MOK (e não as alternativas)

- **Chave própria direto no `db` do firmware**: exige Setup Mode e mexer
  em PK/KEK/db. Errar aí pode deixar a máquina sem boot de nada
  (brick de firmware) e varia por fabricante. **Proibido neste desenho.**
- **Assinar tudo com chave OrdaX sem shim**: firmware com Secure Boot só
  executa o que está no `db` (Microsoft UEFI CA + fabricante). Assinatura
  própria sem enrolamento não é executada; enrolar sem shim é o item
  acima.
- **shim assinado pela Microsoft UEFI CA + MOK**: é o caminho de todas as
  distros. O firmware confia no shim; o shim confia no `db` **e** na
  lista MOK (Machine Owner Keys) enrolada pelo dono com presença física
  no MokManager. A chave privada MOK assina segundo estágio e kernel/UKI.
  Nada no firmware é substituído; remover a MOK desfaz tudo.

Obter o shim assinado é processo externo (shim-review + assinatura
Microsoft, com chave de vendor e revisão de código) — não é algo que o
repo possa gerar. Até lá, o layout abaixo só é instalado quando os
artefatos assinados forem fornecidos ao build; sem eles, degrada.

## Layout da ESP nos três modos

| Modo | `EFI/BOOT/BOOTX64.EFI` | Demais arquivos | Reivindica SB? |
|---|---|---|---|
| `unsigned-fallback` (atual) | systemd-boot pinado, sem assinatura | `EFI/systemd/systemd-bootx64.efi`, `ordax/vmlinuz`, `ordax/initrd.gz` | Não |
| `shim-mok` | shim assinado (MS UEFI CA) | `EFI/BOOT/grubx64.efi` = systemd-boot assinado com a MOK (nome padrão do segundo estágio do shim), `EFI/BOOT/mmx64.efi` (MokManager), `EFI/BOOT/ordax-mok.cer` (certificado público DER), kernel assinado | Não: initrd/cmdline separados não são verificados |
| `shim-mok-uki` | shim assinado | idem + `EFI/Linux/ordax.efi` (UKI: kernel+initrd+cmdline num PE assinado com a MOK) e entrada `ordax-dev-uki.conf` | Pronto para reivindicar, após prova física |

As entradas normais (`ordax-dev.conf`, recovery) permanecem em todos os
modos: com Secure Boot desligado, o mesmo pendrive boota como hoje.

## Regras anti-brick (implementadas e testadas)

1. **Degrada, nunca quebra**: qualquer peça ausente, sem tabela de
   assinatura Authenticode estruturalmente válida (entradas
   `WIN_CERTIFICATE` revisão 2.0/tipo PKCS_SIGNED_DATA — bytes
   anexados com ponteiro não contam como assinatura), sem seção `.sbat` (shim/segundo estágio),
   certificado DER inválido ou fingerprint divergente do esperado ⇒
   layout `unsigned-fallback` idêntico ao atual, motivos nomeados no
   plano, build da imagem segue e sai 0. Shim sem assinatura **nunca**
   vira `BOOTX64.EFI`.
2. **Nunca escreve variável de firmware**: sem PK/KEK/db/dbx, sem
   enrolamento automático, sem `mokutil` silencioso. Enrolar MOK é ação
   do dono, com presença física e senha de uso único no MokManager —
   automatizar isso anularia o propósito do Secure Boot.
3. **Instalação em estágios com rollback**: arquivos vão para diretório
   temporário na própria ESP, hashes reconferidos, depois movidos um a
   um com backup dos anteriores; qualquer falha restaura o estado
   anterior bootável. Nunca sobra ESP pela metade.
4. **Sem reivindicação falsa**: `secureBootProven` é sempre `false` no
   código; `secureBootClaimReady` só com UKI assinado, e mesmo assim a
   reivindicação pública exige boot provado em hardware real com Secure
   Boot impondo. Presença de assinatura é conferida no PE; a verificação
   criptográfica é do firmware/shim no boot, não reimplementada aqui.
5. **Status somente-leitura**: `secure_boot_status.py` lê
   `SecureBoot`/`SetupMode` e a presença de `ShimVersion`/`MokListRT`
   (GUID do shim) nos efivars; `blocksBoot` sempre `false`.

## Enrolamento pelo dono (quando houver artefatos assinados)

1. Bootar pelo pendrive com Secure Boot ligado. Na primeira vez o shim
   não conhece a MOK e abre o MokManager (ou mostra "Verification
   failed"): escolher **Enroll key from disk** →
   `EFI/BOOT/ordax-mok.cer`.
2. Conferir o fingerprint SHA-256 do certificado com o publicado no
   recibo da imagem antes de confirmar. Divergiu: não enrolar.
3. Criar a senha de uso único quando pedida, confirmar, reiniciar.
4. No boot seguinte, shim verifica segundo estágio e UKI contra a MOK.
   Para desfazer: MokManager → **Delete key**, ou desativar o Secure
   Boot no firmware. Nenhum dos dois apaga dado do pendrive.

Zero digitação continua valendo para o uso normal; a senha do MokManager
é a única exceção, imposta pelo desenho do Secure Boot (presença
física), e só acontece uma vez por máquina.

## Revogação

- `.sbat` já vai no systemd-boot (`sbat-distro=ordax`, geração 1) e é
  exigido pelo planner no shim e no segundo estágio: revogar uma geração
  vulnerável é subir a geração e publicar atualização `dbx`/SBAT pelo
  canal normal, sem trocar chave.
- Chave MOK comprometida: gerar novo par, assinar novos artefatos,
  enrolar a nova e apagar a antiga no MokManager. A chave privada MOK
  nunca entra no repo nem na imagem; assinatura acontece no build com
  segredo de CI, como os demais segredos.

## O que falta (fora deste patch, em ordem)

1. Shim próprio via shim-review/Microsoft UEFI CA (processo externo,
   com revisão do código de boot; o shim de distro da prova de CI aceita
   MOK enrolada, mas revogação/SBAT de produção pedem shim próprio) e par
   de chaves MOK do OrdaX provisionado como segredo de CI
   (`ORDAX_MOK_KEY_B64`/`ORDAX_MOK_CERT_B64`). O produtor
   sbsign/ukify/sbverify já existe (`boot/esp/sign.py`); falta ligar o
   conjunto assinado no dispatch da imagem do dono quando os segredos e
   o shim existirem (ukify do build do systemd-boot segue
   `-Dukify=disabled`: quem gera a UKI é o ukify do runner de CI).
2. Kernel: só depois de assinar módulos, avaliar
   `CONFIG_MODULE_SIG` + `CONFIG_INTEGRITY_MACHINE_KEYRING` (módulos
   assinados com a MOK verificam contra a machine keyring) e lockdown.
   Ligar lockdown antes disso recusaria os módulos Wi-Fi/GPU atuais sem
   assinatura e quebraria o boot com Secure Boot — por isso **não**
   foi ligado aqui. Conferir cada símbolo no Kconfig pinado 6.6.158
   antes de entrar no fragmento.
3. Prova física: boot no notebook com Secure Boot impondo, enrolamento
   pelo MokManager, boot seguinte sem intervenção, e só então tirar
   `secure-boot` de `not_claimed_for_mvp`/`does_not_prove`.
