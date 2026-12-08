# Initramfs Provenance

Status: CLEAN-ROOM REIMPLEMENTATION IN PROGRESS

The legacy initramfs is evidence only. Its archive and manifest are not imported because they encoded the retired three-partition/storage and pre-Git service architecture.

## Canonical source

The prototype owns its initramfs recipe in this repository:

```text
bootstrap/initramfs/source.json
bootstrap/initramfs/root/init
bootstrap/initramfs/build.py
```

BusyBox source is downloaded from its upstream archive and accepted only when its pinned SHA-256 matches. The root filesystem is assembled from source, serialized as deterministic `newc` CPIO, then gzip-compressed with timestamp zero.

## Fixed-capsule boundary

The initramfs is intentionally smaller than the old implementation. Its job is only to:

```text
mount proc/sys/dev
 -> discover LABEL=ORDAX
 -> mount ORDAX
 -> hand off to /ordax/bootstrap/entrypoint
 -> provide a bounded local recovery shell if handoff is impossible
```

It does **not** own networking, SSH, Remote Core, Control Plane, Git checkout, compilers, desktop services or normal applications. Network and verified release acquisition are materialized under `/ordax/bootstrap` and can evolve independently of the fixed boot capsule.

Physical partitions understood by the clean initramfs are only:

```text
ORDAX-ESP
ORDAX
```

`ORDAX-HOME` and `ORDAX-PLATFORM` are forbidden legacy partition assumptions.

## Boot artifact provenance and release boundary

An initramfs CI candidate remains an immutable build output with its own SHA-256 and provenance. The canonical build/release pipeline consumes that exact artifact when assembling a candidate; no Creator payload assembler or physical-media writer exists after ADR-032.

```text
initramfs CI candidate
 -> candidate SHA-256 + provenance
 -> release assembly consumes exact artifact bytes
 -> signed release manifest binds artifact identity
 -> initramfs verifies the pinned bootstrap/runtime inputs
 -> disposable boot proof validates the selected kernel/initramfs pair
```

The pipeline may not silently rebuild or mutate the archive during assembly. If initramfs source changes, its own candidate pipeline must produce a new artifact and provenance first. A disposable boot proof is not a physical-media write or installation proof.

## Promotion gate

A successful CI build is still a candidate until the build environment is pinned and the resulting kernel + initramfs pair passes disposable boot tests. No OrdaX physical-media writer or destructive provisioning path exists after ADR-032.


## Shared boot-status console fan-out

Portable v2 PID1 and Stable Init use one source-controlled helper:
bootstrap/initramfs/boot_status.sh. The canonical initramfs builder installs
it as /sbin/ordax-boot-status. Portable PID1 copies those exact bytes to
/run/ordax/bootstrap-tools/ordax-boot-status before switch_root; Stable Init
consumes that retained copy rather than carrying a second logger.

The helper writes machine-readable boot markers to /dev/kmsg at notice
priority (5), which remains visible with the direct-QEMU console loglevel
of 6. Linux printk fans those messages out to registered consoles, so the
physical tty0 remains last and owns /dev/console, while serial ttyS0 remains
available to capture CI/QEMU proof markers. Portable PID1 keeps devtmpfs at
/dev until its final markers are emitted, then moves that same mount into
Stable Base immediately before switch_root. Failure to publish a marker is
reported to /dev/console and is non-boot-critical; QEMU/UEFI proof still fails
when required serial markers are absent.
