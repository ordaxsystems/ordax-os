# OrdaX USB Dev image

This document applies only to the internal Portable v2 raw-disk candidate produced by a manual QEMU/OVMF proof run. It is **not** a Stable/public release.

The candidate contains the canonical Portable v2 GPT layout (`ORDAX-ESP` and `ORDAX-DATA`) and is exported from the pristine disk before QEMU boot. The artifact receipt and SHA-256 bind it to one source commit.

## Rufus

1. Download the internal USB Dev raw-image artifact from the successful manual [Portable v2 QEMU Boot Proof](https://github.com/ordaxsystems/ordax-os/actions/workflows/portable-v2-qemu-boot-proof.yml) run. The artifact is retained for 7 days.
2. Verify `receipt.json` and the image SHA-256 before writing. The image must match the receipt's `source_commit`, `size_bytes`, and `sha256`.
3. Open Rufus, select the `.img` file, and select only the intended removable USB. Check the device capacity/model before proceeding.
4. Start the write. If Rufus asks for image mode, choose **DD mode**. This erases the selected USB.
5. Boot the USB using the machine's UEFI boot menu. Secure Boot has not been proven; disable it for this development test.

## Limits

- The current raw image is 3 GiB. It fits an 8 GB USB, but the extra capacity is not automatically expanded into `ORDAX-DATA`; the backup GPT header remains at the image end. Do not resize/expand manually until a supported expansion path is implemented.
- QEMU/OVMF boot is proven by the workflow; physical USB boot is not yet proven.
- The release trust key is generated for the CI proof and embedded in the candidate. The receipt sets `updates_authorized=false`; this is for controlled Dev testing only, not a trusted Stable update channel or public release.
- No Creator or legacy physical writer is used. CI never writes to a physical device.