# Recovery

`entrypoint` is the maintenance environment reached from the initramfs
(cmdline recovery mode, or an ORDAX filesystem that fails its health
check): the partition is mounted read-only and the operator lands in a
respawning maintenance shell. Owner/Development USB additionally tries
network, `ordax-pull` and `ordax-run` automatically, fail-soft.

## Guided recovery (`guided-recovery`, issue #2005)

An opt-in, fail-closed state machine for restoring from a locally
carried signed package when the ORDAX ext4 is damaged. It never writes
to the damaged device, never activates or promotes a release, and
reaches materialization only through two gates, in order:

```text
detectado -> diagnosticado -> backup-verificado -> consentido
          -> materializado -> readback-ok
```

- **diagnosticado**: read-only evidence from the Native diagnostics
  SSOT (`ordax-diagnose`); nothing is mounted read-write, nothing is
  repaired automatically.
- **backup-verificado**: full read of the damaged device into the
  backup directory (which must live on distinct media, never inside
  the damaged root), re-read and SHA-256-verified before anything else
  may happen.
- **consentido**: the operator types `RESTAURAR <expected-commit>` at
  the moment of the write; the consent, the backup hash and the
  package envelope hash are recorded in the audit log
  (`guided-recovery-audit.log`, kept with the backup).
- **materializado**: exclusively the canonical
  `ordax-release-agent` with `--local-bundle` (Ed25519 envelope,
  manifest and artifact hashes preflighted, exact-commit pin). An
  invalid package aborts before touching the materialization root,
  which in this first step lives inside the backup directory.
- **readback-ok**: the materialized `release-envelope.json` is
  re-read and its SHA-256 must equal the consented package envelope;
  an optional `verify-*-exact` subcommand can be required via
  `ORDAX_GR_VERIFY`.

Enable it with the kernel command line token
`ordax.recovery=guided`: the initramfs forwards it to the recovery
entrypoint as `ORDAX_GUIDED_RECOVERY=1`. Without the token, recovery
behavior is unchanged. Configuration is by `ORDAX_GR_*` environment
variables, documented in the header of `guided-recovery`.

Limits: this same flow source also ships inside the fixed initramfs
(`bootstrap/initramfs/build.py` installs it as
`/sbin/ordax-guided-recovery`; contract block `guided_recovery` in
`bootstrap/initramfs/source.json`), so the initramfs `rescue()` path
reaches it even when the ext4 cannot be probed or mounted read-only
at all. PID 1 provisions only the damaged device it discovered
(`ORDAX_GR_DEVICE`); every other input keeps the `ORDAX_GR_*`
contract above. The release agent is deliberately not embedded in
the initramfs (a 7,278,752-byte binary with its own pinned delivery
boundary, `system/services/base-update/release-agent-refresh.json`),
so when the partition is unreadable the materialization states still
require the agent, the trust anchor and the diagnostics to be
reachable from operator-carried media; absent any of them the flow
aborts closed and named, before any write. Copying a verified
materialization back onto a device is a separate follow-up gate, as
is any activation of the materialized release (owned by the
base-update flow, not by recovery).

## QEMU proof of the rescue path

`bootstrap/initramfs/prove_guided_recovery_qemu.py` proves the
unreadable-ext4 scenario end to end in QEMU (direct-kernel boot of
the real fixed initramfs, disposable GPT USB disk, no physical
device). The ORDAX partition is built clean and then given ONE
named, host-verified corruption -- `gdesc0-checksum-flip`, the
`bg_checksum` of group descriptor 0 XORed with `0xFFFF`: `blkid`
still proves `LABEL="ORDAX"`/`TYPE="ext4"` while `dumpe2fs` reports
the stored group 0 checksum differing from the expected one, and
the guest kernel's read-only probe must refuse the mount. The proof
requires on serial: `rescue()` reached through that failed-probe
branch (not through device-not-found), the embedded flow executed
and failed closed and named at `detectado` (PID 1 provisions only
`ORDAX_GR_DEVICE`, so the backup input is the named absence), the
maintenance shell afterwards, and -- host-side -- both partition
regions byte-identical before and after the boot.

The same harness also carries the field-kit completion and the
power-loss matrix as opt-in scenarios. `--scenario field-kit`
builds a second disposable GPT disk -- vfat `ORDAX-KIT` (the
signed bundle, the pinned release agent, the trust anchor and
`ordax-diagnose`) plus an empty ext4 `ORDAX-BACKUP` -- and drives
the exact operator procedure over a bidirectional serial console
(`-serial unix:...,server,nowait`): identify the kit by `blkid`
label (never by presuming a device name), mount it, export the
`ORDAX_GR_*` inputs, re-run `/sbin/ordax-guided-recovery`, type
the consent on the console at the prompt, and require the six
states in order to `readback-ok`, followed by host-side assertions
on the backup partition (backup image byte-identical to the
damaged partition, sidecar matching, audit's final run the
complete ordered sequence, materialized envelope identical to the
consented bundle's, damaged disk untouched). `--scenario
field-kit-power-loss --kill-point K1|K2|K3` SIGKILLs QEMU at the
named serial markers -- K1 during the backup `dd`, K2 at the
consent prompt, K3 during materialization -- checks the named
partial-state expectations on the surviving backup partition (a
backup only counts with its post-`dd` SHA-256 sidecar AND its
audit state; nothing partial is ever a release), and then
REQUIRES the whole procedure to be redone on the same disks to
`readback-ok`.

The field-kit scenarios refuse to run without those operator
inputs sharing one trust anchor: the bundle must be signed by the
release-acquisition pipeline and the agent/trust must be that
pipeline's pinned pair. The harness never fabricates a bundle and
never stubs the agent -- without the inputs it fails closed,
named, before building any disk. Producing them is a CI step of
the release pipeline (its Go fixtures sign bundles with the
test/dev anchor); the CI wiring is a dispatch-only step in the
Development Base Channel after the image build, passing
`--kit-bundle-dir/--kit-agent/--kit-trust/--kit-diagnose/
--kit-expected-commit` from the pipeline's own artifacts.
