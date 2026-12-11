# MT7662U firmware - prova de runtime (checklist, dev-network R4)

Status: NAO RODADO. Este checklist e o script
`prove_mt76x2u_firmware.sh` sao artefatos verificaveis por leitura,
preparados na rodada 4. Nada abaixo foi executado: o clone da lane
foi sinalizado pelo check de risco de execucao do runtime e nenhum
build, boot QEMU ou teste foi rodado nesta rodada.

## O que e provado

- Fase A (offline, host de build): o `mt76x2u.ko` construido declara
  exatamente `mt7662.bin` + `mt7662_rom_patch.bin` (`modinfo -F
  firmware`), e os dois arquivos resolvem sob
  `<rootfs>/lib/firmware` (nome simples, aliases WHENCE, alternativa
  `.zst`) para arquivos regulares nao vazios.
- Fase B (ao vivo, base bootada, `--live`): o modulo carrega, o
  kernel nao reporta falha de carga de firmware `mt7662*`, e existe
  uma interface wireless. Sem interface wireless a fase ao vivo e
  SKIP (exit 2), nao PASS.

## O que NAO e provado

- Associacao com access point, DHCP sobre Wi-Fi, throughput, ou
  qualquer outro adaptador. Isso e coberto pelo `ordax-network` e
  pelo boot QEMU.
- O build em si: a Fase A exige um rootfs owner-development
  construido (ver pre-requisitos).

## Pre-requisitos

- Um rootfs owner-development construido (perfil Buildroot
  `owner-development`; o `post-build.sh` ja roda
  `firmware_policy.py prune` e embute o recibo de cobertura, entao a
  Fase A e um segundo check independente sobre o mesmo artefato,
  nao um substituto).
- `modinfo` (kmod) na maquina que roda a Fase A.
- Para a Fase B: a base bootada em hardware (ou QEMU com
  passthrough USB) com um adaptador MediaTek MT7662U conectado.

## Fase A - comandos e saida esperada

```sh
sh bootstrap/independent-base/prove_mt76x2u_firmware.sh <rootfs>
```

Saida esperada (o caminho do modulo varia com o build; o caminho
`<rootfs>/lib/modules/...` abaixo e o layout canonico):

```
PASS: single mt76x2u.ko found: <rootfs>/lib/modules/6.6.158/kernel/drivers/net/wireless/mediatek/mt76/mt76x2/mt76x2u.ko
PASS: modinfo -F firmware mt76x2u = mt7662.bin, mt7662_rom_patch.bin
PASS: firmware file resolves: mt7662.bin
PASS: firmware file resolves: mt7662_rom_patch.bin
ALL APPLICABLE CHECKS PASSED
```

Aceite: exit status 0 E todas as linhas acima presentes, em ordem.
Qualquer linha `FAIL: ...` ou exit nao-zero significa que a prova
falhou: o modulo declara outro conjunto, ou um arquivo de firmware
esta ausente ou dangling.

## Fase B - comandos e saida esperada

Na base bootada (o checkout do Dev USB fica em `/workspace/ordax`;
rodar no maintenance shell):

```sh
sh /workspace/ordax/bootstrap/independent-base/prove_mt76x2u_firmware.sh --live
```

Saida esperada (o nome da interface e o que a base atribuir;
`wlan0` abaixo e so um exemplo):

```
PASS: mt76x2u loaded
PASS: no failed mt7662* firmware load in dmesg
PASS: wireless interface present: wlan0
PASS: firmware files present in booted rootfs
ALL APPLICABLE CHECKS PASSED
```

Aceite: exit status 0 E todas as linhas acima presentes, em ordem.

Se nao existir interface wireless, o script imprime (stderr) e
sai com exit 2:

```
SKIP: no wireless interface on this boot; firmware load not proven live
```

Isso NAO e um pass: significa que nao havia hardware presente para
provar a carga. Rodar novamente com o adaptador conectado.

## Notas

- O script e POSIX sh (`set -eu`), fail-closed: qualquer check com
  falha sai com exit 1 imediato e uma linha `FAIL:`. Ele nunca
  escreve no rootfs; so le.
- A Fase A nao substitui o check/prune do `firmware_policy.py` no
  `post-build.sh`; e uma confirmacao independente orientada a
  runtime (modinfo no modulo construido + resolucao dos arquivos)
  sobre o mesmo artefato.
- O script nao esta ligado a nenhum build ou CI nesta rodada: o
  coordenador o roda manualmente apos um build (ver REPORT-R4.md).
