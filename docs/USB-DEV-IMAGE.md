# OrdaX USB Dev images

Status: owner dos artefatos internos de desenvolvimento; revisão documental 2026-12-21. Não é release Stable/pública.

This document covers two **internal development** artifacts. Neither is a Stable/public release. CI assembles regular image files only; it never writes to a physical USB device.

> Channel: owner-dev-usb. Artifacts: Owner Development image + Portable v2 candidate. Allowed claim: QEMU-proven dev candidate; not allowed: Stable/signed/physically-proven current candidate. Neighbours: [DEV-USB-GIT](DEV-USB-GIT.md) · [MINIMAL-USB-BOOTSTRAP](MINIMAL-USB-BOOTSTRAP.md) · [PHYSICAL-MEDIA](PHYSICAL-MEDIA.md) · [SECURE-BOOT](SECURE-BOOT.md) · [CURRENT-STATE](CURRENT-STATE.md).

## Artifact map (do not confuse)

Summary only — the canonical artifact map (with channel column) is in [MINIMAL-USB-BOOTSTRAP](MINIMAL-USB-BOOTSTRAP.md); if the two ever disagree, that table wins and this summary must be fixed.

| Artifact | Size / ESP | Seeded content | Claim |
|---|---|---|---|
| Bootstrap seed ([MINIMAL-USB-BOOTSTRAP](MINIMAL-USB-BOOTSTRAP.md)) | capacity-independent; ESP 256 MiB | No Surface, no preseeded checkout | bootstrap input only |
| Owner Development image (this doc) | 4 GB decimal; ESP 256 MiB | Clean `main` checkout, Base slot A, Surface EROFS, first-run `completed`, seeded credentials | internal dev candidate, unsigned |
| Portable v2 candidate (below) | 3 GiB; ESP 512 MiB | `ORDAX-DATA` exFAT layout | QEMU candidate, `bootable_proven:false` |
| ARM64 dispatch image ([ARM64-AND-DISK-INSTALLER](ARM64-AND-DISK-INSTALLER.md)) | ESP 256 MiB + ext4 512 MiB empty | No rootfs/Surface arm64 | build/smoke only, `boot_proven:false` |

## Owner Development image

The Owner Development artifact is named `ordax-owner-usb-dev.img` and is attached to an owner-authorized `dev-base-channel` workflow run as `ordax-owner-usb-dev-<commit>`. It is retained for **1 day only**: the image carries the seeded owner MCP key (and GitHub token when provisioned), so download it promptly, verify `SHA256SUMS`, and delete the artifact after flashing. Do not treat the artifact as storage; dispatch a fresh run when it has expired. The image and its QEMU proof are uploaded even when the disposable QEMU/OVMF USB-UEFI boot proof fails (so the failure stays diagnosable), but the workflow run then fails at the boot-proof gate: only a green run, whose proof reached the Owner Dev handoff, selected Base slot A, verified the preseeded local `main` checkout and launched the Surface without it dying in the proof window, is a flashable candidate. The proof also fails when the serial log carries a fatal Surface token anywhere in the window (`Surface falhou`, `sessao grafica encerrada`, `surface-web-process-terminated`, `surface-boot-probe-unavailable` or `segfault`), even if every positive marker appeared; when a WebKit segfault is present, the proof additionally records an advisory attribution marker (module and ELF file offset, resolved from the same boot's exec map) that never changes the verdict. A fatal Surface token also triggers a bounded rescue of the guest crash cores the dev image's PID 1 leaves on the state partition (core_pattern `/state/ordax/crash/core-%p`, RLIMIT_CORE capped at 512 MiB): each core is extracted from the disposable disk before it is deleted, capped per file, and named in the failing boot's receipt record (`crash_cores`, with guest size, extracted size, SHA-256 and a truncation flag) for host-side symbolication; the rescued core files themselves are uploaded with the run's proof evidence — the diagnostics artifact for the main proof, and each boot's directory of the loop artifact when the loop runs — under the same relative names the receipt records, retained for 7 days. Cores are evidence only and never change the verdict. A manual dispatch can also set `qemu_loop_boots` (10, 15 or 20) to repeat the identical proof against the same image and source commit — every boot keeps its own serial log and any failed boot fails the run — for hunting intermittent boot failures. A manual dispatch can also set `framebuffer_capture` to `1` to pass `--framebuffer` to the same proof: a QMP screendump series anchored to the graphics-transition serial marker is attached to the proof receipt as an annex and the frames are uploaded with the image artifact, with `guest_health_inferred` always false — the annex is pixel evidence only and never changes the gate verdict. A manual dispatch can also arm the issue #2613 graphics matrix, one cell per dispatch: `qemu_graphics_probe` assembles the image with `--graphics-probe on` (the build receipt records the variant as `graphics_probe`), which puts `ordax.owner_qemu_graphics_probe=1` on the dev entry's cmdline so the guest's WebKit crash-attribution instrumentation (exec maps, DRM identity evidence) is actually emitted, and `qemu_graphics` (`std`, `virtio-vga` or `virtio-gpu`) selects the display device QEMU presents to the proof and to every boot of the loop, with the proof and loop receipts recording the device. With the defaults (probe off, `std`) a dispatch is byte-equivalent to the historical run, and the probe token never ships on the owner's physical stick. The run summary publishes the structured markers and measured boot timing; a dispatch that assembled no image (superseded or an earlier build failure) skips the gate by name instead of inventing a verdict.

A manual dispatch can also set `qemu_oobe_proof` to prove the other half of the first boot. The default image is seeded with a completed first-run receipt and boots straight to the desktop, so the required proof above cannot distinguish that boot from a guest that sat at the Welcome/OOBE flow. With the opt-in set, the same candidate is assembled a second time with `--first-run-seed pending` (no first-run receipt seeded; the build receipt records the variant as `first_run_seed`) and `prove_oobe.py` boots that variant in QEMU. Its required markers are the shared boot chain plus the evidence only the OOBE state produces: the Supervisor's persisted boot witness held at `first-run-pending`, no first-run receipt present on the disposable disk after the boot, and the network broker's link-state summary persisted in a guest with no network device at all -- the offline first-run journey reached, not stalled. The `pending` variant is a **QEMU proof variant only**: it is not published as a flashable/downloadable image artifact, so the physical Welcome/OOBE journey is not observable from it until the owner decides a route (publish a flashable `pending` image, re-arm First Run, or keep Welcome QEMU-only with the decision recorded — gate #1932). The OOBE proof is a separate receipt (`owner-usb-dev-qemu-oobe-proof.json`, schema `prototype-ordax.owner-usb-dev-oobe-qemu-proof/1`) with its own gate; the desktop gate is unchanged. The OOBE proof step also passes `--framebuffer`, attaching the advisory QMP screendump annex, so the rendered Welcome screen gets pixel evidence that never feeds the verdict.

A manual dispatch can also set `qemu_recovery_proof` to prove the guided-recovery rescue path of issue #2005 against the same candidate. This proof does not boot the assembled image: `bootstrap/initramfs/prove_guided_recovery_qemu.py` boots the candidate's kernel and fixed initramfs directly in QEMU (direct-kernel, `-net none`) against a synthetic, disposable GPT USB disk whose ORDAX ext4 carries one named, host-verified corruption — `gdesc0-checksum-flip`, the `bg_checksum` of group descriptor 0 XORed with `0xFFFF`, so `blkid` still proves `LABEL="ORDAX"`/`TYPE="ext4"` while `dumpe2fs` shows the stored checksum differing from the expected one and the guest kernel's read-only probe must refuse the mount. The proof requires, on the serial log, `rescue()` reached through that failed-probe branch (not through device-not-found), the embedded guided flow executed and failed closed and named at `detectado` (PID 1 provisions only `ORDAX_GR_DEVICE`, so the backup input is the named absence), and the maintenance shell afterwards — and, host-side, both partition regions byte-identical before and after the boot: the damaged device is never written. It is a separate receipt (`guided-recovery-qemu-proof.json`, schema `prototype-ordax.guided-recovery-qemu-proof/1`) with its own gate and its own evidence artifact (`ordax-owner-usb-dev-qemu-recovery-<commit>`, 7 days); the desktop gate is unchanged and still required. It does not prove the field-kit completion to `readback-ok` or power loss mid-flow; those remain named follow-ups in `bootstrap/recovery/README.md`.

A manual dispatch can also set `qemu_recovery_field_kit` to prove that field-kit completion, and can additionally select `qemu_recovery_kill_point` (`K1`, `K2` or `K3`) to run the power-loss matrix instead. The field-kit scenarios refuse to run without five inputs no other step produces — a signed local bundle, the pinned release agent, its trust file, the diagnostics command and the bundle's exact commit — so a producer step first chains the house tools, all built in-run: `tools/release-signing` and `tools/release-manifest` assemble a schema `/1` bundle (`release-envelope.json`, `release-manifest.json` and a fixture `system.tar` whose recipe names it a CI fixture inside the signed bytes) under a fresh Ed25519 anchor generated inside the run itself (`ordax-ci-field-kit-ephemeral`), alongside the compiled `bootstrap/release-acquisition` agent and `bootstrap/dev-base/ordax-diagnose` copied from the checkout. The producer rehearses the whole chain on the host — envelope verification plus a throwaway `materialize` with the same agent, including the readback rule — before any QEMU boot, and the ephemeral private key never leaves the runner temp directory, never enters any artifact and dies with the runner. The harness then builds the disposable `ORDAX-KIT`/`ORDAX-BACKUP` media itself and drives the embedded operator procedure on serial: verified backup of the damaged disk, consent `RESTAURAR <commit>`, materialization onto the backup media only, and `readback-ok`, with the damaged disk byte-identical afterwards; with a kill point selected, QEMU is SIGKILLed at the named serial marker mid-procedure and the redone procedure on the same disks must still reach `readback-ok`. It is a separate receipt (`guided-recovery-qemu-field-kit-proof.json`) with its own gate and its own evidence artifact (`ordax-owner-usb-dev-qemu-recovery-kit-<commit>`, 7 days); the desktop gate is unchanged. The ephemeral anchor proves the mechanism — signed bundle, pinned agent and one shared trust driven to `readback-ok` — not a real field kit: the canonical release anchor (`ordax-prototype-release-v1`) is operator-custodied outside this repository, a real field kit is signed in an operator ceremony outside CI, and no physical device is touched.

A manual dispatch can also set `fast_dev_image` to `true` — the one exception to the proof rule above. With it set, the required QEMU boot proof step does not run at all: the image is assembled and uploaded exactly as in a normal dispatch, but no `owner-usb-dev-qemu-boot-proof.json` is produced, and the boot-proof gate records the skip by name instead of a verdict — its output reads `status=skipped-fast-dev-image`, and the run summary carries a `FAST DEV (QEMU proofs skipped)` section stating that the image was assembled and uploaded **without** the QEMU boot proof. The default is `false`; with the default, a dispatch is byte-equivalent to the historical run. A fast-dev image is a development image only: it must never be presented, recorded or relied on as a proven or validated image, and it carries no boot evidence of any kind. Use it only when the owner needs an image of an exact commit on physical hardware quickly — the owner's own development and diagnosis, where the physical boot itself is the test. Never use it for an image that will be described as validated, handed over as a known-good candidate, or cited as evidence that a commit boots: for those, dispatch without `fast_dev_image` and require the green proof gate as usual.

The required proof boots the image twice on the same disposable disk — the second boot is the sustained one, carrying the first boot's state — and both boots' serial logs are uploaded with the image artifact (`owner-usb-dev-qemu-serial.log` and `owner-usb-dev-qemu-serial-boot2.log`), next to the proof receipt that names each boot's log. When the proof fails, both serial logs are also preserved for 7 days in the diagnostics artifact, so a failure that only happens on the sustained boot stays readable from the run's own artifacts instead of surviving only as markers the runner computed.

The image is bound to one exact source commit and has this layout:

| Partition | Format | Contents |
| --- | --- | --- |
| `ORDAX-ESP` | FAT32, 256 MiB | Pinned systemd-boot, kernel, initramfs, Owner Dev and recovery entries |
| `ORDAX` | ext4, remaining image | Versioned Base slot A, clean Git workspace, persistent state, home and versions |

There is **no third data partition**. The image is 4 GB (decimal), intended for a USB drive of at least 4 GB; check the drive's actual capacity before writing. The default boot profile is Owner Development. The workspace is seeded on `main`, clean, with the canonical `https://github.com/ordaxsystems/ordax-os.git` origin. The Base and workspace are pinned to the same commit. The image contains `ordax-pull` for Git-first updates; network access is needed when fetching updates, not to verify the preseeded checkout on first boot. The verified graphical Surface runtime EROFS is seeded at `state/ordax/runtime/native-surface/offline/native-surface-runtime.erofs` with its `owner-surface-runtime.sha256` pin; the initramfs verifies the pin, composes the EROFS/overlay runtime and hands `ORDAX_SURFACE_RUNTIME_*` to the Surface before the versioned rootfs pivot.

### Agent credentials are never in the image

The repository is public, so any signed-in GitHub account can download
the image artifact. The workflow therefore builds it without any
credential: the receipt must show `seeded_credentials.mcp_key: false`
and `.github_token: false`. Boot, Surface and `ordax-pull` need neither
(the origin is read anonymously over HTTPS).

To enable the optional MCP agent or `commit_and_push` on one stick, write
the value on that stick only, mode 0600: `state/ordax/mcp/key` for the
agent and `state/ordax/mcp/github-token` for push (a fine-grained token,
only `ordaxsystems/ordax-os`, Contents read/write, 90 days or less).
Absent files keep the agent off and make `commit_and_push` fail on auth.
A local, private build may still seed both through the
`ORDAX_STICK_MCP_KEY` / `ORDAX_STICK_GITHUB_TOKEN` environment of
`tools/owner-usb-dev-image/build.py`; never publish that image.

### Clean, fast boot

The normal entry boots quiet: systemd-boot shows its menu for 1 second,
and the kernel command line carries `quiet loglevel=3`, so the physical
screen shows errors only instead of a kernel log dump. Serial
(`ttyS0`) stays first on the command line for diagnostics; the QEMU
proof markers are userspace echoes to the serial port and are not
affected by kernel loglevel. The recovery entry stays verbose
(`loglevel=7`) on purpose: it is the explicitly chosen diagnostic path.

Where boot time goes, in order. Per-stage timing is measured, not
estimated: the guest persists raw `/proc/uptime` stamps (seconds since
kernel start, so firmware/loader time is excluded) per stage in
`state/ordax/boot-timing.tsv` (`ordax.boot-timing/1`: initramfs start,
resume checked, USB discovered, root mounted, Surface runtime verify,
Surface runtime hash start/end (only on a verify-cache miss,
bracketing the single full SHA-256 pass) with a
`surface_runtime_cache` hit|miss token line, Surface runtime
ready, initramfs handoff, dev-init start, rootfs selected, swap
provisioned, checkout verified, network hardware init, optional
hardware init, Surface handoff, plus a `complete` line with mode/SHA/
end epoch written at handoff, then the Surface-side stages the
handoff used to leave unmeasured -- Surface start, native server
ready, browser launched and page load finished -- appended by the
Surface processes themselves -- and desktop ready, appended by the
native host server at the first accepted Surface health ack). A boot that dies mid-way leaves an
incomplete record naming the last stage reached. Page load finished
is the end of the composition page's fetch+parse stretch, not first
paint: no always-on paint observable exists on physical boots, so
the remaining stretch to the visible desktop is still only bounded
by external measurement. `ordax-diagnose` exposes it validated
as `boot.timing.*_ms` plus `boot.last.*` from `boot-last.tsv`, and the
QEMU proof records host monotonic time from QEMU launch to each
required marker alongside the guest stages. No physical-hardware stage
numbers are claimed here until measured on the device:

1. Firmware/UEFI and USB enumeration, then the 1-second loader menu
   (was 3 seconds).
2. Kernel start and initramfs: device probing, including Wi-Fi dongle
   firmware load (for example the Realtek USB dongle seen on the
   owner's notebook). Quiet boot also removes the slow physical-console
   writes of the full kernel log.
3. Initramfs handoff: mounting the `ORDAX` partition and verifying /
   composing the graphical Surface runtime EROFS (about 1 GiB). The
   full SHA-256 verification is cached by size+mtime in state, so an
   unchanged image skips the hash pass; a changed image or pin always
   re-verifies.
4. Versioned rootfs pivot, checkout verification, network bring-up and
   Surface start. Clock correction (NTP) and update checks happen
   after the Surface is up and do not block first paint.

To measure on hardware: run `ordax-diagnose` after boot and read
`boot.timing.*_ms` (kernel-start based; add firmware/loader time
separately), and record the stick model and USB port speed with any
number, since both change the result.

### NVIDIA

The Surface runtime ships the open Mesa driver (`nouveau`). `ordax-dev-init` loads its kernel half before the splash, only for the cards it runs at full clock without NVIDIA-signed firmware: Kepler and first Maxwell (GeForce GTX 600, 700, 745, 750), and only when the runtime in use lists the driver in `/usr/share/ordax/graphics-drivers`.

`/state/ordax/nvidia-display` holds `<kernel> <level> <starts not yet proven>`. A start is proven when `system/supervisor` sees the desktop healthy. After two unproven starts in a row the next level is used: `fast` (highest clock, fixed), `plain` (the card's starting clock), `off` (firmware display, as before). A new kernel starts over; deleting the file does too.

Other NVIDIA cards keep the firmware display (`simpledrm`): one screen at the firmware resolution, no GPU acceleration. `ordax.nouveau=1` on the kernel command line loads `nouveau` for them, for diagnosis only. Not physically proven.

### Rufus installation

One named candidate (exact commit + receipt/`SHA256SUMS`) must run through
the whole journey: proof from another commit does not count, and a partial
green is not rounded up. Before flashing, the owner decisions that gate the
physical session — separate authorizations per act (dispatch, QEMU, flashing
+ real notebook with Secure Boot off, offline signed-bundle rehearsal,
publishing receipts) and the Welcome/OOBE route below — must already be
recorded; this document does not make those decisions.

1. Download the image, receipt, `SHA256SUMS`, and `owner-usb-dev-qemu-boot-proof.json` from the successful workflow artifact, within its 1-day retention (loop/OOBE/core evidence: 7 days). An expired artifact means a fresh dispatch, not a substitute image.
2. Verify the image and receipt against `SHA256SUMS`. Confirm the receipt's `source_commit` is the named candidate, the two-partition layout, and `physical_write_authorized=false`; confirm the proof reports QEMU USB-UEFI boot success. Any mismatch stops the journey before flashing.
3. Open Rufus and select the exact removable USB you intend to erase. Check its model and capacity carefully — if the target device is ambiguous, stop; never write to an internal disk.
4. Select `ordax-owner-usb-dev.img` and write in **DD mode** if prompted. This erases the selected USB.
5. Read back the first 4,000,000,000 bytes of the stick and compare their SHA-256 with the image hash in `SHA256SUMS`; a divergent readback (after one reflash / another stick) means untrusted media — do not boot it for acceptance. Then delete the downloaded image artifact: it carries seeded credentials (presence only is ever recorded, never a value).
6. Boot it from the machine's UEFI boot menu, network disconnected for the first (offline) boot. Secure Boot is not proven/claimed, and physical USB boot of the **current named candidate** is not yet proven (gate #1932 with named SHA; the transitional Owner/Development boot path was historically proven on the target notebook — see [MINIMAL-USB-BOOTSTRAP](MINIMAL-USB-BOOTSTRAP.md)); disable Secure Boot for this development test (see [Secure Boot](#secure-boot)). With Secure Boot enforcing, firmware may refuse the unsigned image before any OrdaX code runs, so no product error screen is expected in that case.
7. Expect the desktop directly, **not** Welcome/OOBE: the default image is seeded first-run `completed`, and the `pending` variant is QEMU-proof-only, not a flashable artifact (see `qemu_oobe_proof` above). The physical Welcome journey is therefore not observable today until the owner decides a route — publish a flashable `pending` image, re-arm First Run on the stick (existence to confirm), or keep Welcome QEMU-only with that decision recorded in the receipt (gate #1932). Do not improvise a route during the session.
8. After first use, verify persistence before trusting the stick: create an observable marker in the UI, reboot from the Surface booting from the USB (Welcome must not repeat; marker and settings must survive), and shut down cleanly from the UI. Repeating Welcome or losing the marker means "initial boot proven, sustained boot not" — a new candidate and a repeated physical phase, not a partial pass.

Do not flash an image from a failed workflow or without its receipt and QEMU proof — the image is uploaded even on a red run, for diagnosis only. The sole exception is a deliberate `fast_dev_image` dispatch (see above): its run is green with the gate recording `skipped-fast-dev-image` and no QEMU proof file exists — flashable only as the owner's own development image, never as a validated one. The build and proof use only disposable regular files; no physical device is accessed by CI. If a physical step fails, preserve the evidence (photo/state, exact step, candidate SHA) and stop: do not improvise a fix, format, or repair in-session, and never write to an internal disk as a workaround.

## Swap, hibernação e WireGuard (boot stock)

Antes de tudo, `provision_compressed_swap` liga a memória comprimida (zram com
LZ4): metade da RAM em páginas paradas, ocupando no máximo um quarto dela
(`zram_max_memory_ratio`), sem nada gravado em disco. Sem ela no kernel, o boot
segue igual.

Sem digitar nada: no boot normal o `ordax-dev-init` provisiona um
swapfile em `state/ordax/swapfile` (metade da RAM, entre 1–16 GiB,
limitado ao espaço livre menos 512 MiB de reserva; um swapfile
existente menor que isso cresce, buracos são preenchidos), ativa o
swap, grava `ordax-resume.tsv` (PARTUUID + offset) na ESP **do mesmo
disco** (partição irmã, nunca a primeira `ORDAX-ESP` que aparecer) e arma
`/sys/power/resume{,_offset}`. No boot seguinte o initramfs lê esse
registro e tenta retomar a imagem de hibernação **antes** de montar o
ext4 — um filesystem hibernado nunca é montado read-write pelo kernel
novo; registro e partição de resume precisam ser irmãos no mesmo
disco. Tudo fail-soft e nomeado: sem espaço, sem ESP ou sem suporte do
kernel/hardware, o boot segue normal e hibernar simplesmente não é
anunciado na Surface — inclusive quando o swap livre não comporta a
imagem (`hibernate-swap-too-small`) ou o swap ativo não está no
dispositivo de resume. O modo Recovery nunca retoma.

O rootfs host carrega `wg` + `wg-quick` (com bash e iptables, que o
wg-quick exige) e o adaptador `ordax-resolvconf` para o DNS do túnel.
Importar/ativar/desativar é pela Surface
(`POST /__ordax/native/owner-wireguard`, ações `import|up|down`);
hooks de script na config são recusados na importação.

## Disco do Windows (NTFS) dentro do OrdaX

Dono do comportamento: `owner_external_disks.py` (abrir, gravar, soltar),
`owner_windows_disk.py` (o que conferir antes) e `owner_disk_copy.py` (cópia e
resgate). Os dados do OrdaX continuam no pendrive: não há imagem de disco nem
partição do OrdaX dentro do NTFS, porque um trecho ruim estragaria tudo.

- **Nada espera pelo disco interno.** O initramfs só lê o meio de onde iniciou;
  o resto corre ao lado, com limite de 8 segundos para a tela e de 15 segundos,
  com uma nova tentativa, para o kernel. Antes disso o kernel ainda lê a tabela
  de partições de todo disco ligado: esse trecho não tem como ser limitado aqui.
- **Disco saudável** abre sozinho, só para copiar. Gravar só depois de
  `Permitir gravar`; a decisão fica guardada por disco.
- **Gravar é recusado**, sem opção de forçar: Windows em pausa (Inicialização
  Rápida ou hibernação), disco marcado para conferência ou qualquer sinal de
  defeito (contagem do próprio disco, erro ou travamento visto pelo kernel desde
  que o computador ligou). Para os dois primeiros, a saída é ligar o Windows e
  escolher **Reiniciar**, não Desligar.
- **Disco com defeito** não abre sozinho e só é lido. Copiar uma pasta dele para
  outro lugar vira **Resgatar**: pula o que não lê, anota em `Não copiados.txt`,
  para depois de 25 falhas seguidas e, repetido na mesma pasta, continua.
- **Primeiro erro enquanto grava**: volta a só leitura e esquece a decisão. Se um
  arquivo estiver sendo gravado, tenta de novo a cada 5 segundos.
- **Ao desligar, reiniciar ou hibernar** o OrdaX solta o disco. Com o disco em
  uso, desligar o deixa só leitura, e hibernar não acontece.
- BitLocker é reconhecido e não é aberto. NVMe interno ainda não é listado.

## Secure Boot

The current Owner Development and Portable v2 images are **not signed for Secure Boot**: the pinned systemd-boot and kernel carry no signature the firmware trusts, and no shim or MOK (Machine Owner Key) enrolment is shipped. On a machine with Secure Boot enforcing, the firmware may refuse the USB before any OrdaX code runs (a security-violation message, or the entry never appearing). For this development test, disable Secure Boot in the machine's UEFI/BIOS settings. That is the documented support policy for now; Secure Boot support is explicitly **not claimed** (`secure-boot` stays in `not_claimed_for_mvp` and in the target notebook's `does_not_prove` list in `docs/contracts/hardware-support-matrix.json`).

Once the system is up, `system/surface/runtime/secure_boot_status.py` reports the firmware state read-only from the efivars `SecureBoot`/`SetupMode` variables as `enabled`, `disabled` (including Setup Mode, where signatures are not enforced) or `unknown` (legacy BIOS, missing efivars, unreadable or malformed variable), with pt-BR guidance: disable Secure Boot for the current unsigned image, or enrol the OrdaX key/MOK when one exists. It is fail-soft by contract: it never writes a firmware variable, never enrols a key and never blocks boot (`blocksBoot` is always `false`, and the CLI exits 0 even for `unknown`). Because a Secure Boot refusal happens in firmware before OrdaX starts, this check can only explain the state after a successful boot; it cannot fix a refused one.

Future path, in order, before Secure Boot can be claimed (full design:
[SECURE-BOOT.md](SECURE-BOOT.md)):

1. Ship a shim signed through the Microsoft UEFI CA (shim-review) chain and an OrdaX MOK the user enrols with physical presence in MokManager. Writing PK/KEK/`db` directly is explicitly out of the design (brick risk).
2. Sign the second stage and a UKI (kernel+initrd+cmdline) with the MOK (`sbsign` or equivalent) in the reproducible image build, and handle `dbx`/SBAT revocation updates. The fail-soft ESP layout planner/installer for this (`boot/esp/secure_boot.py`, wired optionally into `install_loader`) is implemented and tested, as are the signing producer `boot/esp/sign.py` (sbsign/ukify/sbverify), the image-build flags (`--shim/--mok-*/--uki/...`) and the CI signing proof (`secure-boot-signing-proof.yml`, ephemeral MOK/distro shim) — see [SECURE-BOOT](SECURE-BOOT.md), the single owner of that design; this document only states the policy. Any missing/unsigned piece degrades to today's unsigned layout with named reasons and never claims Secure Boot (`secure_boot_proven:false`).
3. Prove boot on physical hardware with Secure Boot enforcing, and only then move `secure-boot` out of the hardware matrix's not-claimed list. No such physical proof exists today.

## Portable v2 image

The separate Portable v2 raw-disk candidate uses the canonical `ORDAX-ESP` + `ORDAX-DATA` layout. Download it only from a successful manual [Portable v2 QEMU Boot Proof](https://github.com/ordaxsystems/ordax-os/actions/workflows/portable-v2-qemu-boot-proof.yml) run. It is not the Owner Development image and does not provide the Owner Dev `ordax-pull` workflow. Its target device is 3 GiB (binary, `docs/contracts/portable-usb-v2.json`), a separate MVP target, not this 4 GB (decimal) Owner Development image.

## Limits

- QEMU/OVMF USB-UEFI boot is proven by CI; physical USB boot of the current named candidate is not yet proven (gate #1932). Historical proof of the transitional Owner/Development path on the target notebook does not transfer to a new candidate/SHA. A single green boot also does not refute the intermittent WebKitWebProcess segfault (#2613): stability needs the loop (`qemu_loop_boots`, historically the `virtio-gpu` cell with the graphics probe on) green on the same candidate.
- The physical Welcome/OOBE first use is not observable from the default image (first-run `completed` → desktop) nor from the QEMU-only `pending` variant, until the owner decides the route in step 7 above.
- Online update after First Run (#2032) and offline signed-bundle recovery/activation on hardware (#2005) have mechanisms and QEMU instrumentation, but no green receipt on the current candidate: a stale Supervisor poll can fail silently (Surface online, no update, no error), and guided recovery has no proven physical end-to-end journey a user can follow alone today. Do not describe either as proven, and do not substitute a manual fetch or a parallel updater for the Supervisor's normal polling.
- Complementary physical proofs are still pending and are not part of this channel's acceptance until harvested separately: pre-Surface splash on hardware (#1587) and persistent session across cold reboot (#2110 — a short PIN deliberately does not persist the online session on a copyable USB; the strong-password (≥16) vault path exists in code/contract with `physical_proof: pending`).
- Secure Boot is not proven and not claimed: the images are unsigned, so disable Secure Boot for development boot (see [Secure Boot](#secure-boot)).
- The Owner Development image is an internal candidate, not a trusted Stable update channel or public release. A green journey on one notebook/stick/SHA does not promote any Stable, Secure Boot, other-hardware, or zero-crash-rate claim.
- By CI/these images, no Creator, legacy physical writer, or automated physical-device write is used (the owner-dev disposable-disk executor is a separate local CLI, see [ARM64-AND-DISK-INSTALLER](ARM64-AND-DISK-INSTALLER.md)).
