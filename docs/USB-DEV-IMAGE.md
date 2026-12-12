# OrdaX USB Dev images

This document covers two **internal development** artifacts. Neither is a Stable/public release. CI assembles regular image files only; it never writes to a physical USB device.

## Owner Development image

The Owner Development artifact is named `ordax-owner-usb-dev.img` and is attached to a successful, owner-authorized `dev-base-channel` workflow run as `ordax-owner-usb-dev-<commit>`. It is retained for 7 days and is uploaded only after a disposable QEMU/OVMF USB-UEFI boot reaches the Owner Dev handoff, selects Base slot A, and verifies the preseeded local `main` checkout.

The image is bound to one exact source commit and has this layout:

| Partition | Format | Contents |
| --- | --- | --- |
| `ORDAX-ESP` | FAT32, 256 MiB | Pinned systemd-boot, kernel, initramfs, Owner Dev and recovery entries |
| `ORDAX` | ext4, remaining image | Versioned Base slot A, clean Git workspace, persistent state, home and versions |

There is **no third data partition**. The image is 4 GB (decimal), intended for a USB drive of at least 4 GB; check the drive's actual capacity before writing. The default boot profile is Owner Development. The workspace is seeded on `main`, clean, with the canonical `https://github.com/ordaxsystems/ordax-os.git` origin. The Base and workspace are pinned to the same commit. The image contains `ordax-pull` for Git-first updates; network access is needed when fetching updates, not to verify the preseeded checkout on first boot. The verified graphical Surface runtime EROFS is seeded at `state/ordax/runtime/native-surface/offline/native-surface-runtime.erofs` with its `owner-surface-runtime.sha256` pin; the initramfs verifies the pin, composes the EROFS/overlay runtime and hands `ORDAX_SURFACE_RUNTIME_*` to the Surface before the versioned rootfs pivot.

### Pre-provisioned agent credentials (zero typing)

The image seeds the stick MCP key from the `ORDAX_STICK_MCP_KEY` CI
secret into `state/ordax/mcp/key` (0600) and, the same way, a GitHub
token from the `ORDAX_STICK_GITHUB_TOKEN` CI secret into
`state/ordax/mcp/github-token` (0600), so the MCP `commit_and_push`
tool can push edits made on the stick without anyone typing a
credential on the notebook. Neither value is printed or written to
the receipt. If a secret is absent, the image simply ships without
it: no MCP key means the agent stays off, and no GitHub token means
`commit_and_push` fails honestly on auth. Creating/rotating the
secrets is done in the repository settings, never on the device.

### Clean, fast boot

The normal entry boots quiet: systemd-boot shows its menu for 1 second,
and the kernel command line carries `quiet loglevel=3`, so the physical
screen shows errors only instead of a kernel log dump. Serial
(`ttyS0`) stays first on the command line for diagnostics; the QEMU
proof markers are userspace echoes to the serial port and are not
affected by kernel loglevel. The recovery entry stays verbose
(`loglevel=7`) on purpose: it is the explicitly chosen diagnostic path.

Where boot time goes, in order (no per-stage hardware timing has been
measured yet, so no stage numbers are claimed here):

1. Firmware/UEFI and USB enumeration, then the 1-second loader menu
   (was 3 seconds).
2. Kernel start and initramfs: device probing, including Wi-Fi dongle
   firmware load (for example the Realtek USB dongle seen on the
   owner's notebook). Quiet boot also removes the slow physical-console
   writes of the full kernel log.
3. Initramfs handoff: mounting the `ORDAX` partition and verifying /
   composing the graphical Surface runtime EROFS (about 1 GiB). A full
   SHA-256 pass over that image on every boot is the known expensive
   step here; caching the verification by size+mtime is the identified
   next cut and is not done yet.
4. Versioned rootfs pivot, checkout verification, network bring-up and
   Surface start. Clock correction (NTP) and update checks happen
   after the Surface is up and do not block first paint.

To measure on hardware: capture the serial log with timestamps, or
compare `dmesg` timestamps against the Surface-ready marker; record
the stick model and USB port speed with any number, since both change
the result.

### Rufus installation

1. Download the image, receipt, `SHA256SUMS`, and `owner-usb-dev-qemu-boot-proof.json` from the successful workflow artifact.
2. Verify the image and receipt against `SHA256SUMS`. Confirm the receipt's `source_commit`, two-partition layout, and `physical_write_authorized=false`; confirm the proof reports QEMU USB-UEFI boot success.
3. Open Rufus and select the exact removable USB you intend to erase. Check its model and capacity carefully.
4. Select `ordax-owner-usb-dev.img` and write in **DD mode** if prompted. This erases the selected USB.
5. Boot it from the machine's UEFI boot menu. Secure Boot and physical USB boot are not yet proven; disable Secure Boot for this development test.

Do not flash an image from a failed workflow or without its receipt and QEMU proof. The build and proof use only disposable regular files; no physical device is accessed by CI.

## Portable v2 image

The separate Portable v2 raw-disk candidate uses the canonical `ORDAX-ESP` + `ORDAX-DATA` layout. Download it only from a successful manual [Portable v2 QEMU Boot Proof](https://github.com/ordaxsystems/ordax-os/actions/workflows/portable-v2-qemu-boot-proof.yml) run. It is not the Owner Development image and does not provide the Owner Dev `ordax-pull` workflow. Its target device is 3 GiB (binary, `docs/contracts/portable-usb-v2.json`), a separate MVP target, not this 4 GB (decimal) Owner Development image.

## Limits

- QEMU/OVMF USB-UEFI boot is proven by CI; physical USB boot is not yet proven.
- Secure Boot is not proven.
- The Owner Development image is an internal candidate, not a trusted Stable update channel or public release.
- No Creator, legacy physical writer, or automated physical-device write is used.
