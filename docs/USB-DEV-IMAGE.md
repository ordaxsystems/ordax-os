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
