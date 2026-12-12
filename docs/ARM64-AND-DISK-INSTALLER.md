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
| Defconfigs Buildroot | variantes arm64 renderizadas de `arch_profiles.py` (identidade + troca Mesa nomeada) | ✅ resolvidos sem quedas no Buildroot 2026.08 pinado (minimal 14, owner 72, Surface 124 linhas; gate `arm64_resolved.py`) |
| Kernel | `bootstrap/kernel/config/ordax-arm64.fragment` (PL011 `ttyAMA0`, virtio-mmio/net/blk, GPU arm64) | ✅ resolvido sem quedas no 6.6.158 pinado (293 linhas, `merge_config`+`olddefconfig`); compilar/bootar é a fase 3 |
| Boot UEFI | perfil (`efiFallbackName`/`systemdBootName`); ESP builder cross via Meson cross-file | ✅ `BOOTAA64.EFI`/`systemd-bootaa64.efi` no job dispatch de imagem; prova de boot é a fase 3 |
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
   variantes arm64, cross-compilam ELF aarch64 estático sob
   qemu-aarch64 user e — desde 12/12/2026 — resolvem minimal/owner/
   Surface + fragmento de kernel arm64 contra as fontes pinadas
   (sha256 conferido), falhando em qualquer símbolo caído
   (`bootstrap/arch/arm64_resolved.py`). Causa raiz medida: render só
   de identidade perdia silenciosamente os drivers Mesa x86
   (i915/crocus/radeonsi `depends BR2_i386 || BR2_x86_64`) e 24 de 292
   linhas do fragmento x86 no kernel arm64.
   **Imagem dispatch-only implementada** (job `arm64-image` do mesmo
   workflow): kernel cross (`bootstrap/kernel/build.py --arch arm64
   --allow-planned-arch`, fragmento arm64, `Image`), initramfs cross
   estático (`bootstrap/initramfs/build.py`, BusyBox aarch64 provado
   sob qemu-user, ELF machine conferida, UAPI `ARCH=arm64`), ESP
   `BOOTAA64.EFI` (`boot/esp/build.py`, Meson cross-file) e montagem
   GPT (`bootstrap/arch/arm64_image.py`: ESP FAT32 256 MiB
   `ORDAX-ESP` + ext4 512 MiB `ORDAX` vazia de propósito — sem
   rootfs/Surface arm64 ainda; serial `ttyAMA0`). Arch `planned`
   só builda com opt-in explícito `--allow-planned-arch`
   (`require_buildable`); consumidores continuam recusando via
   `require_implemented`. Recibo nomeia `boot_proven: false`.
   Isso **não** é suporte, boot nem hardware provados.
3. **Prova QEMU virt**: argv pronto (`qemu_virt_argv`: virt, PL011,
   virtio, AAVMF pflash opcional) e probe nomeado de
   qemu-system-aarch64/AAVMF no dispatch; boot da imagem da fase 2
   até marcadores do PID 1 (recovery nomeada, sem rootfs) é o
   próximo passo; Surface headless espera rootfs/Surface arm64;
   falha nomeada, nunca `continue-on-error` verde.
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
3. **Trava anti-troca (TOCTOU)** — o token (plano `/2`) amarra caminho +
   major:minor + serial + tamanho do disco + sha256/tamanho da imagem.
   Na execução o disco é re-probado, a imagem é re-hasheada do mesmo fd
   que será transmitido, o dispositivo é aberto `O_NOFOLLOW|O_EXCL`
   (montado/segurado recusa o open), o fd aberto é provado ser o disco
   probado (`S_ISBLK`, `st_rdev` e `BLKGETSIZE64` conferidos) e o disco
   é re-probado com o fd aberto — qualquer divergência recusa antes do
   primeiro byte. Abrir só pelo pathname deixaria symlink/node trocado
   redirecionar a escrita para disco nunca probado. Probe falha fechado:
   mounts/removable ilegível recusa; montagem via device-mapper
   (slaves), swap e holders contam como disco em uso. Recusas nomeadas:
   `boot-disk`, `disk-mounted`, `disk-in-use`, `disk-too-small`,
   `removable-needs-flag`, `serial-unknown`, `device-identity-unknown`,
   `device-path-invalid`, `disk-probe-incomplete`, `phrase-mismatch`,
   `token-required`, `plan-drift`, `device-open-failed`.
4. **Escrita + prova** — stream de exatamente o tamanho planejado (sem
   editar tabela de partição por conta própria; escrita curta é
   repetida, imagem que cresce/encolhe/muda no meio é nomeada), `fsync`,
   leitura de volta da região escrita com sha256 conferido, recibo JSON
   0600 `O_EXCL`. Falha de escrita/readback é reportada com contagem de
   bytes como disco não confiável; sem rollback fingido — o contrato é
   disco descartável.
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
   é disco descartável. Imagem vazia recusa (`image-empty`, nunca sucesso
   falso); disco 4Kn recebe o último bloco completado com zeros (a
   imagem oficial de 4 GB decimais não alinha a 4096); disco maior que a
   imagem tem a cauda final zerada para o backup GPT/assinaturas do
   sistema antigo não ressuscitarem; o readback invalida o buffer cache
   (`BLKFLSBUF`) para verificar a mídia, não a RAM. O inventário guarda
   todas as montagens de cada partição (bind mount não esconde o disco
   de boot) e expõe o serial para identificação inequívoca.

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
