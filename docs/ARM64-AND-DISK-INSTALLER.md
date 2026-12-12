# ARM64 (caminho) e instalador em disco descartável (desenho + executor)

Estado honesto: **x86_64 é o único alvo implementado e provado**. ARM64 é
`planned` em `bootstrap/arch/arch_profiles.py`; nada aqui autoriza anunciar
suporte ARM64. O executor de disco é ferramenta do dono (owner-dev), **não**
é instalador/gravador de distribuição: a distribuição canonical continua
imagem assinada + ferramenta externa (Rufus), como manda o `AGENTS.md`.
Nenhuma escrita física é autorizada por este documento.

## ARM64 — onde o x86_64 está cravado hoje

Auditoria reproduzível: `python3 bootstrap/arch/arch_profiles.py --audit`.
Bloqueadores conhecidos (base desta frente):

| Área | Hoje | Port |
|---|---|---|
| Defconfigs Buildroot | `BR2_x86_64=y` (surface-runtime, independent-base) | variante `BR2_aarch64=y` gerada do mesmo fragmento, símbolo confirmado na fonte pinada |
| Kernel | fragmento com `CONFIG_X86_*`, ACPI de notebook x86, serial 8250 | fragmento arm64 próprio: EFI stub, serial PL011 (`ttyAMA0`), virtio p/ QEMU; cada símbolo verificado no Kconfig 6.6.158 pinado, gate `verify_resolved_config` |
| Boot UEFI | `EFI/BOOT/BOOTX64.EFI`, `systemd-bootx64.efi` cravados em `tools/owner-usb-dev-image/build.py` e `bootstrap/portable-v2/uefi_boot.py` | ler `efiFallbackName`/`systemdBootName` do perfil (`BOOTAA64.EFI`/`systemd-bootaa64.efi`) |
| Prova QEMU | `qemu-system-x86_64` | `qemu-system-aarch64 -machine virt`, firmware AAVMF; mesma disciplina de marcadores, sem verde falso |
| Mesa/GPU | drivers Intel/AMD/Nouveau x86 | Panfrost/Freedreno/lavapipe conforme hardware-alvo; símbolo só com fonte pinada |
| Windows-compat, local-ai | binários/modelos x86_64 | fora do escopo ARM64 inicial; capacidade ausente nomeada, nunca fingida |
| Matriz de hardware | `architecture: x86_64` | entrada arm64 `pending` até prova física no alvo |

### Fases do port (ordem, sem pular prova)

1. **Parametrizar** ✅: builders/provas/workflows leem
   `arch_profiles.py` (`ORDAX_ARCH`, padrão x86_64); auditoria
   `--audit` zerada fora de perfis/testes e dos dados arch-owned
   nomeados (defconfigs/fragmento/contratos da instância x86_64).
   x86_64 continua idêntico (render é no-op, regressão em teste).
   `ORDAX_ARCH=arm64` recusa nomeado nos builders/provas — nunca
   constrói/prova constantes x86_64 com rótulo arm64.
2. **Build arm64 no CI** (smoke, sem hardware): workflow dispatch-only
   `arm64-build.yml` + `bootstrap/arch/arm64_ci_smoke.py` renderizam as
   variantes arm64 dos defconfigs (só símbolos de identidade mudam),
   cross-compilam ELF aarch64 estático e rodam sob qemu-aarch64 user.
   Isso **não** é imagem/kernel/bootloader arm64. Falta: fragmento de
   kernel arm64 com símbolos verificados no Kconfig pinado, defconfig
   arm64 resolvido pelo Buildroot pinado (`verify_resolved_config`
   como gate), imagem dispatch-only.
3. **Prova QEMU virt**: boot até Surface headless com marcadores
   estruturados; falha nomeada, nunca `continue-on-error` verde.
4. **Hardware-alvo**: escolher 1 alvo UEFI arm64 real (notebook ARM ou
   SBC com UEFI), prova física igual à do notebook x86; só então a matriz
   promove de `planned`/`pending`.
5. **Distribuição**: artefato arm64 separado, nomeado por arquitetura;
   nunca imagem "universal" fingida.

Riscos nomeados: firmware Wi-Fi/GPU arm64 varia por SoC (sem alvo físico,
driver presente ≠ suporte); Secure Boot arm64 segue a mesma política
fail-soft atual; tamanho de imagem e tempo de build dobram com 2 arches —
CI por matriz, cache por arch.

## Instalador em disco descartável — desenho seguro

Três camadas, só a última escreve:

1. **Plano (somente leitura)** — inventário + `installer_plan` (frente
   devices): recusa disco de boot, removível sem flag, pequeno demais;
   frase de confirmação `INSTALAR /dev/<disco>`.
2. **Executor** — `system/surface/runtime/owner_disk_installer.py`, CLI
   local, **não exposto via HTTP** de propósito: superfície destrutiva não
   ganha endpoint loopback novo. Dry-run é o padrão e imprime plano +
   token. Escrever exige, juntos: `--execute`, frase exata nomeando o
   disco e o token do plano revisado.
3. **Trava anti-troca (TOCTOU)** — o token amarra caminho + serial +
   tamanho do disco + sha256/tamanho da imagem. Na execução o disco é
   re-probado e a imagem re-hasheada; qualquer divergência recusa antes
   do primeiro byte. Recusas nomeadas: `boot-disk`, `disk-mounted`,
   `disk-too-small`, `removable-needs-flag`, `serial-unknown`,
   `phrase-mismatch`, `plan-drift`.
4. **Escrita + prova** — stream da imagem inteira (sem editar tabela de
   partição por conta própria), `fsync`, leitura de volta da região
   escrita com sha256 conferido, recibo JSON 0600. Falha de readback é
   reportada como disco não confiável; sem rollback fingido — o contrato
   é disco descartável.

Uso (quando o dono decidir, com disco descartável conectado):

```sh
python3 owner_disk_installer.py --device /dev/sdX --image ordax.img
# revisar plano/token, então:
python3 owner_disk_installer.py --device /dev/sdX --image ordax.img \
  --execute --phrase 'INSTALAR /dev/sdX' --token <token-do-plano>
```

Fora de escopo deliberado: dual-boot/particionamento ao lado de outro SO,
cifra de disco, instalador gráfico. Cada um exige frente própria e, no
caso de escrita real, autorização destrutiva explícita do dono no momento
+ disco descartável — nunca por este documento.
