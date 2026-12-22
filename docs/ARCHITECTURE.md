# Architecture

Status: CANONICAL FOR PROTOTYPE

## Goal

Prove a minimal, reproducible OrdaX that boots independently, reaches the selected acquisition channel, and composes one product across Web, Mobile, Desktop and USB from a **verified multi-repository source graph** with one owner per responsibility.

## Core invariant

```text
GIT_SOURCE_AUTHORITY_PER_OWNER=YES
BASE_UPDATE_CONTROL_FROM_GIT=YES
DEV_BASE_HELPERS_FROM_GIT=YES
RUNNING_KERNEL_SELF_REPLACEMENT=NO
USB_SOURCE_AUTHORITY=NO
NOTEBOOK_SOURCE_AUTHORITY=NO
BOOTSTRAP_SEED_PARTITIONS=2
PREPARED_USB_WRITER=NONE
SEPARATE_HOME_PARTITION=NO
ONE_PRODUCT_FIVE_MODES=YES
SINGLE_SURFACE_SOURCE=YES
SINGLE_APPLICATION_SOURCE=YES
DIRECT_DEPENDENCY_PINS=YES
CROSS_REPO_SOURCE_COPY=NO
PLATFORM_POLICY_FORKS=FORBIDDEN
CAPABILITY_ADAPTERS=REQUIRED
WSL_REQUIRED=NO
QEMU_REQUIRED=NO
SSH_REQUIRED=NO
REMOTE_CONTROL_REQUIRED=NO
CUSTOM_CRYPTO_ALLOWED=NO
```

`SINGLE_SURFACE_SOURCE=YES` and `SINGLE_APPLICATION_SOURCE=YES` mean **one canonical owner/source per component**, not that those bytes must be tracked in `ordax-os` or share the same Git HEAD.

`BOOTSTRAP_SEED_PARTITIONS=2` and `PREPARED_USB_WRITER=NONE` describe different artifacts and are not contradictory:

- the capacity-independent bootstrap seed contains only `ORDAX-ESP` + `ORDAX`;
- the former three-partition Creator-prepared USB is retired and remains historical evidence only;
- the future Portable v2 target uses `ORDAX-ESP` + `ORDAX-DATA`, but no complete canonical/distribution image or physical writer is available today. Scope note: this does not deny the owner-development artifacts that exist outside the canonical distribution path — the recordable Owner Development USB image (`docs/USB-DEV-IMAGE.md`) and the disposable-disk owner executor (`system/surface/runtime/owner_disk_installer.py`, `docs/ARM64-AND-DISK-INSTALLER.md`), which only writes under explicit destructive authorization. Neither is a canonical installer, a Stable release, or public distribution; see `docs/CURRENT-STATE.md`.
- `/ordax/home` remains a logical path inside `ORDAX`; there is no separate HOME partition.

The machine-readable contracts describe the two-partition bootstrap seed (`docs/contracts/physical-media.json`) and the intended two-partition Portable v2 data layout (`docs/contracts/portable-usb-v2.json`). Neither contract provides a canonical/distribution physical writer or authorizes media writes (owner-development artifacts are scoped in the note above).

## Acquisition profiles

OrdaX has two intentionally distinct acquisition profiles. They share the same source authority and boot substrate but must not be conflated.

### Owner/development Git-first profile

Purpose: rapid development on the owner's USB without reflashing for ordinary `system/` changes.

```text
UEFI
 -> kernel/initramfs
 -> development base
 -> drivers/firmware
 -> network
 -> Git
 -> partial+sparse checkout of ordax-os/main into /workspace/ordax
 -> verify direct component locks and materialize exact external revisions
    into disposable staging (Surface visual is same-commit in system/surface/ui/)
 -> /workspace/ordax/system/entrypoint
 -> OrdaX
```

Rules:

- Git is physically present in the development base;
- a complete source checkout is never preseeded into the USB image;
- an already provisioned Owner/Development checkout may reuse verified local runtime/control cache; the canonical update path remains `ordax-pull`;
- when no valid preload exists, first acquisition uses a partial+sparse clone of runtime source plus the bounded Base-update/helper control plane;
- later updates validate the remote fast-forward, prepare a clean checkout and switch the disposable Git-controlled tree atomically;
- local checkout modifications are diagnosed and replaced by a clean validated cache instead of becoming source authority;
- unexpected origin/branch state fails closed;
- rollback pins the previous commit across reboot until an explicit `ordax-pull` releases the pin;
- ordinary `system/` changes do not require USB reflash or kernel rebuild;
- external component changes do not enter a running product merely because their owner `main` advanced; `ordax-os` must adopt the exact compatible revision through its direct-dependency contract/lock before composition;
- the fixed development helpers and recovery entrypoint are refreshed from their Git-owned sources after the runtime bridge is available;
- kernel/initramfs changes use exact-commit Base candidates and activate only on a later boot;
- development-rootfs/package changes use the same exact-commit candidate identity and materialize a versioned rootfs; the selector is slot-coupled and ready for the matching one-shot A/B boot, while wiring the development candidate into ESP staging/arming remains an explicit physical gate;
- the seed development Base remains the local known-good fallback; the UEFI fallback loader remains a separate physical self-update gap.

This profile is a development mechanism and may use explicitly marked ephemeral prototype trust for development-source provenance. It does not replace canonical release trust.

### Canonical signed-release profile

Purpose: production-style acquisition and activation with an immutable verified release.

```text
UEFI
 -> kernel/initramfs
 -> minimal bootstrap
 -> network when needed
 -> acquire signed release
 -> verify release
 -> /ordax/releases/<commit>
 -> atomic /ordax/current switch
 -> OrdaX runtime
```

Canonical trust remains fail-closed. Ephemeral CI/development keys never satisfy the canonical release-trust gate.

## Source/product shape

```text
system/surface/ui ─ visual same-commit ┐
ordax-apps ───── removable apps ──────┤
ordax-os/system/intelligence ────────┤
                                      v
ordax-os/
  boot/                 # boot media definition
  bootstrap/            # boot/base/recovery producers
  system/
    contracts/          # public/system contracts
    surface/            # OS host/runtime + visual SSOT same-commit (ui/, workspace/)
    apps/               # catalogs/projections/integration, not app product source
    services/           # OS/domain services and lifecycle
    adapters/           # capability implementations
    composition/        # verified wiring/assembly
  tools/                # OS producers/verifiers
  docs/contracts/       # locks, ownership and release contracts
                                      |
                                      v
                          verified OrdaX candidate
                           |
                    ordax-os/desktop/
                    Windows host/NSIS
```

There must not be separate Web, Mobile, Desktop or native forks of Surface/application logic. **Single source means one canonical owner for each component, not one Git repository.** Downstream consumers pin only direct dependencies and record the transitive provenance supplied by the composed candidate.

## Product modes

```text
OrdaX Web
  -> OrdaX Mobile (Android / iPhone)
  -> OrdaX Desktop
  -> OrdaX USB
  -> OrdaX Native (SSD/HD)
```

They share compatible account/service contracts and consume the same canonical Surface/app owners through composition. USB and native-disk share the native adapter when their capability is genuinely identical; Desktop consumes the composed OrdaX/OS candidate rather than pinning Surface/apps independently.

`docs/contracts/product-capabilities.json` is the machine-readable boundary for how modes gain capabilities without forking the product.

### Capability evolution

**Distinção de contratos (2026-11-04):** os capability IDs de modo do produto
em `docs/contracts/product-capabilities.json` definem **compatibilidade de
ambiente**. Eles não são a projeção semântica dinâmica
`ordax.capability-discovery/1` do [Capability Fabric](CAPABILITY-FABRIC.md),
que agrega metadados verificados do Host/Store/Personal, sem grants ou tools.
A lista executável de um Device MCP pertence ao Runtime e às permissões
atestadas da Platform. Não unir esses três contratos nem derivar autorização
remota de uma capacidade de modo ou de uma descoberta da Aura.

Shared code depends on stable capability IDs, not platform-name conditionals. The compatibility rules are deliberately asymmetric:

- adding a new capability definition is backward-compatible;
- adding an optional capability to a mode is backward-compatible;
- adding a new required capability to an existing mode requires an explicit migration;
- changing the meaning of an existing capability requires a new capability ID or a contract major version;
- removing a capability is breaking;
- an unknown optional capability may be ignored;
- an unknown required capability fails closed;
- privileged/destructive capabilities require an explicit security boundary and user authorization where applicable.

This lets future features such as delta updates, new hardware integrations, richer mobile APIs or remote-management capabilities grow through adapters and contracts instead of forcing a rewrite of shared product code.

## Background execution and resource ownership

Background work is part of the runtime contract, not an incidental UI detail.
Every periodic task must have one named owner, a reason to run when inactive,
a bounded cadence/concurrency policy and a tested teardown path.

| Concern | Sole execution/authority owner | Boundary |
| --- | --- | --- |
| Owner/Development Git discovery, activation and Surface boot health | `system/supervisor` | Other processes consume its status and logs; they do not poll provisioning or recreate health policy |
| Base/ESP staging and optional signed Aura acquisition | `system/services/base-update/agent.sh` with its canonical orchestrator | Optional download must yield to Base and recovery |
| Local Aura process start/stop/retry on Owner USB | `bootstrap/dev-base/ordax-run` delegating to `system/services/local-ai/owner-dev-runtime.sh` | No second model server, no second update agent; the Native probe is health/read-only |
| Local AI backend CPU scheduling in Dev + Stable | `system/services/local-ai/run-low-priority.sh` | Shared optional positive niceness before exec; no second daemon, memory policy or separate backend |
| Surface network status | Native network adapter/tray | Settings may request additional details only while its Network view is active; no permanent duplicate inactive polling |
| Native Surface entrypoint dependencies | `system/composition/native/main.mjs` | Eager imports must have real runtime consumers; nonparticipating adapters remain in their canonical modules but are not loaded by the boot entrypoint |

Never add a second polling loop for an observation already owned by one of these
components. Prefer an existing state/receipt/subscription and stop inactive UI
timers rather than reducing an interval without removing redundant work.
Long-running children must be stopped and reaped together with their owner.
These rules do not authorize suppressing security, boot/recovery or data
integrity gates. Performance claims require an exact source revision and
measured CPU, RSS, I/O and cold-boot data on supported hardware; tests of
source structure alone do not prove a physical speedup.

## Layers

### 1. ESP

Role: only UEFI boot material.

Expected contents are bounded to bootloader/configuration plus the kernel/initramfs payloads required for boot. ESP must not become a general application filesystem.

### 2. Minimal bootstrap substrate

Role: do only enough work to reach the selected acquisition mechanism and recover when it fails.

Mandatory common responsibilities:

- kernel + initramfs;
- minimal userspace needed for boot;
- minimal network bring-up;
- recovery/maintenance path.

Profile-specific responsibilities:

- owner/development: Git client + HTTPS CA trust + partial/sparse checkout management;
- canonical release: signed release acquisition over standard HTTPS + authenticity/integrity verification.

Not mandatory in the common bootstrap:

- SSH;
- OrdaX Remote Core;
- Control Plane;
- stable device identity service;
- Surface/desktop;
- normal applications;
- complete repository checkout;
- build toolchain.

If future evidence shows Remote Core, Control Plane or a persistent device identity is actually necessary, add it through a new recorded architectural decision and capability contract. Do not preinstall it speculatively.

### 3. Runtime materialization

Owner/development materialization:

```text
/workspace/ordax/.git
/workspace/ordax/system/
```

The checkout is persistent on the `ORDAX` filesystem and is intentionally sparse. It is not source authority; `main` remains source authority.

Canonical release materialization:

```text
/ordax/releases/<commit>/
/ordax/current -> releases/<commit>
```

A canonical release is immutable after verification. Activation changes the pointer, not existing release contents. Rollback selects a previously verified release.

The first full canonical release is acquired after boot. Once verified and activated, at least one known-good release remains local so ordinary boot does not require the network.

Release protocol evolution is versioned. Current `release-manifest/1` intentionally contains one `system.tar`; future formats such as deltas or additional artifacts must enter through a new version/contract path rather than silently changing v1 semantics.

### 4. Universal Surface and component ownership

There is exactly one canonical **visual Surface owner**: `ordaxsystems/ordax-os/main:system/surface/`. Removable first-party application source is owned separately by `ordaxsystems/ordax-apps`; OS structural UI/services remain in `ordax-os`.

A product candidate verifies one OS source revision and materializes the visual tree at release-layout paths under `system/surface/{ui,workspace}`. Those staged paths are consumed by the applicable Web, Desktop, USB and Native compositions; they do not create a second source owner.

1. hosted/local Web consumes the verified composed Surface;
2. mobile clients consume compatible public contracts and the shared visual owner where applicable;
3. Desktop host consumes the OrdaX/OS composition rather than a separate Surface pin;
4. OrdaX USB consumes the verified Native composition;
5. OrdaX native-disk runtime consumes the same Native product contracts when enabled.

Copied CSS, copied screens, copied app source and separate mode-specific Surface forks are forbidden. Capability differences belong behind contracts/adapters; repository separation changes ownership and release cadence, not product identity.

### 5. Persistent state

Persistent mutable device state lives under:

```text
/ordax/state/
```

The owner/development base currently exposes the same persistent device storage through `/state/ordax` after `switch_root`; this stores current/previous/pinned Git commit state.

Only state that cannot or should not be reconstructed belongs there. Private keys and secrets never belong in Git.

### 6. User data

System-visible user/workspace data lives logically under:

```text
/ordax/home/
```

It is not a separate HOME physical partition. The prepared USB may additionally expose `ORDAX-DATA` as an exFAT portable-data partition for host interoperability; this does not change the logical `/ordax/home` rule.

## Boot and evolution chain

Owner/development:

```text
UEFI
  -> ESP
  -> kernel/initramfs
  -> development base
  -> network when needed
  -> partial+sparse Git clone/pull
  -> /workspace/ordax/system/entrypoint
  -> OrdaX runtime
```

Canonical release:

```text
UEFI
  -> ESP
  -> kernel/initramfs
  -> minimal bootstrap
  -> network when needed
  -> acquire signed release
  -> verify release
  -> /ordax/releases/<commit>
  -> atomic current switch
  -> OrdaX runtime
  -> shared Surface
```

Client modes begin from the same source graph without the native boot boundary:

```text
verified component owners
  -> ordax-os composition / public contracts
  -> capability adapter or host
  -> Web / Mobile / Desktop
```

## Update semantics

Owner/development USB:

```text
edit the owning repository
 -> test/integrate there
 -> adopt the exact revision in the direct consumer when needed
 -> boot or run ordax-pull
 -> fast-forward sparse checkout
 -> ordax-run
```

No reflash is required for ordinary runtime changes. `ordax-rollback` pins the previous commit; boot will not silently undo the rollback. An explicit `ordax-pull` returns the device to tracking `main`.

Canonical release:

```text
edit the owning repository
 -> test/integrate there
 -> compose/adopt exact compatible revisions
 -> CI builds/verifies affected targets
 -> publish signed release
 -> device acquires matching verified release
 -> verify
 -> activate
```

No SSH session, remote shell or Control Plane is required for either normal path.

Changes to boot/kernel/initramfs remain separately gated and may require a staged base update/reboot.

## Host independence

No canonical operation may depend exclusively on WSL, QEMU, PowerShell, Bash or one desktop operating system.

Thin host adapters are allowed only where operating systems expose different raw-disk/elevation APIs. Product policy remains shared.

## Optional remote/control capability

Remote management is intentionally **not** a bootstrap dependency or daily-development dependency.

If a later product requirement appears for remote device management, diagnostics or recovery, an OrdaX-owned Remote Core may be added as a normal release capability using mature standard transport/cryptography. SSH remains unnecessary unless explicitly justified later.

## Runtime footprint and ownership discipline

Performance is an architectural contract, not a reason to invent a second
runtime, disable diagnostics, or weaken integrity/recovery. The canonical owner
of each responsibility must be identified before an optimization:

- **Boot and Base:** `bootstrap/` and the existing Base-update owner. Only
  boot-critical work may block Surface readiness. Signed acquisition and
  rollback retain their integrity gates.
- **Native composition:** `system/composition/native/main.mjs` wires the
  shared ports, not independent implementations of polling, account, network,
  memory or update policy. Independent, read-only Profile component inventory
  discovery starts alongside optional Host probes rather than awaiting unrelated
  Intelligence/Personal composition; its existing fail-soft session fallback is
  preserved. The optional Device Profile is probed once alongside the other
  read-only ports, but its result is awaited only by First Run after the real
  shared Surface has been mounted and its health acknowledged. A slow or
  missing device-profile endpoint cannot prevent the initial shell health gate;
  device rename still requires the validated original port and never a guessed
  identity. Bundled Profile taxonomy is fetched only if the canonical bundled
  Profile catalog loaded successfully; that read is overlapped with unrelated
  Native probes while category validation and ungrouped fallback remain owned
  by the same composition.
- **Bundled Profile catalog:** `system/services/profile-packs/bundled-source.mjs`
  is the sole loader of same-origin versioned Profile manifests. After validating
  the catalog index, read independent manifests in batches of at most four
  concurrent GET requests (currently four bundled manifests). Preserve index
  order, exact identity/path checks, immutable normalized results and fail-closed
  policy even when responses complete out of order. No additional worker,
  scheduler, catalog authority or background polling is created.
- **Surface rendering:** the visual modules at `system/surface/ui/` (and `system/surface/workspace/`) are the same-commit SSOT in `ordax-os/main` per `docs/contracts/surface-source.json` (`source_ref: same-commit`, no external visual repository); they own their presentation lifecycle, and platform adapters expose capabilities. An unopened/minimized window must
  not keep performing its own optional network discovery.
- **Always-visible indicators:** a single mounted tray owner may observe a
  capability at a bounded interval; a Settings panel should refresh on entry
  and only poll while actively visible, without competing with the tray.
  The battery tray retains its canonical 30-second read-only observation
  cadence, but repeated *validated* percent, charging state and external power
  do not repaint an unchanged indicator. The last-success timestamp still
  advances for stale reporting; a first failure, transition to stale,
  recovery, locale or regional time-zone change must repaint. The same
  existing tray owner performs these comparisons without a timer, cache,
  competing battery poller or Native Host change.
- **Inactive window rendering:** the existing `SurfaceRenderLifecycle.subscribeRender`
  is the sole focus/restore notification for System and Settings panels. A
  minimized or inactive window remains mounted, but state/locale/preference
  changes mark its current view dirty instead of reconstructing its DOM.
  On the next foreground Surface render, the canonical owner flushes exactly
  one repaint with the latest state; section changes, first mount, keyboard
  editing and System focus/scroll restoration retain their current contracts.
  No extra observer, timer, event queue, parallel UI state or background
  process may be added for this optimization. Active windows still repaint
  immediately on changes and every owner unsubscribes on destroy.
- **File Space after Files remove-first:** `system/services/files/` and
  `system/contracts/file-space.mjs` remain OS-owned services for authorized
  local files, Recents, Projects and continuity. The bundled Files panel,
  CSS and `files-component-runtime.mjs` were removed; no Files window or
  renderer remains to optimize inside the OS. Native binds typed workspace
  capabilities through `system/composition/native/component-workspace-ports.mjs`
  only after verifying the exact signed `current` slot. The reusable
  `component-pending-host.mjs` supplies a separate isolated pending probe,
  not installed-app authority. A future Files UI belongs exclusively to
  `ordax-apps` and requires a separately verified package and activation.
  No physical installation or measured performance gain is implied.
- **On-demand optional panels:** `system/surface/ui/system-overview-controls.mjs`
  only fetches metrics for a visible active Overview/Storage/Diagnostics
  section and history/recovery for a visible active Updates section. First
  entry is read once; a newly applied update invalidates history, which is
  fetched only when Updates is visible. Manual refreshes remain explicit and
  functional. `system/surface/ui/settings-overview-controls.mjs` reads live
  keyboard layout only upon first entry to a visible active Regional section;
  the Native capability probe remains authoritative. Minimized/background
  windows do not fetch either panel's optional information at cold boot.
  Both owners use the existing Surface render lifecycle rather than adding
  a second watcher, timer, cache or data authority.
- **Native boot capability probes:** `system/adapters/native/boot-probe-reader.mjs`
  owns the single-use, at-most-3-second reuse of the first validated response
  for the read-only network, power, system metrics and recovery adapters.
  Each port still probes its actual Native Host endpoint before capability
  publication: missing/invalid results fail as before. Only the immediately
  following read may reuse that response; subsequent reads always contact
  the Host. A request with an AbortSignal never reuses the initial sample.
  No additional polling, global cache or UI-specific transport is introduced.
- **Native bootstrap session:** `system/adapters/native/session-read.mjs` is
  the sole GET transport owner for simultaneous startup session reads by
  native Power, Network Management, Display Outputs and Client Diagnostics
  adapters. Their permission/token validation and authenticated mutations
  remain independent. The reader deduplicates only a promise **while in
  flight for the same window**; it never retains successful tokens, HTTP
  errors, rejected JSON or authorization across completed requests. Session
  refresh following a denied power command therefore always contacts the
  Native Host again. Other explicit privileged workflows retain their own
  fresh-session semantics. No background process, timer or credential store
  is introduced.
- **Native update status:** `system/adapters/native/update-runtime.mjs` is the
  sole Surface watcher for the host update endpoint. Preserve its fast 750 ms
  cadence during active update transactions/manual checks, use a slower
  3-second cadence for an observed idle host, and publish only changes to the
  fully validated status contract. Pending asynchronous reads must not publish
  after disposal; health-acknowledgement and rollback gates remain intact.
  These are client-side polling budgets, not the interval of Git fetches.
- **Intelligence:** local model acquisition and inference are subordinate to
  Base/ESP maintenance; optional background work must never block a usable
  desktop or recovery. The single `createLocalAiProbeSupervisor` is composed
  with Intelligence ports but must not start its read-only Aura discovery or
  retry timer until `bootScreen.ready()`, the real Surface health request
  and the Native heartbeat startup have occurred. The existing 2s-to-60s
  bounded retry and `pagehide` disposal remain owned by that supervisor;
  moving the first probe does not create another worker or relax health
  acknowledgement/rollback.
- **Personal/background work:** use the existing bounded background runtime;
  creating another scheduler or independent work queue requires an explicit
  architectural decision and lifecycle tests.

For every new timer, daemon or watcher, require: a named canonical owner,
documented necessity and activation condition, non-overlapping requests,
bounded failure/backoff, teardown on close/shutdown, and a regression test.
Prefer events/subscriptions to repeated reads where the source provides
reliable change notifications. Cache derived presentation objects by the
preferences they depend on, invalidating them when those preferences change.
Never claim a lower CPU/RAM/boot footprint solely from fewer source files or
fewer timers: compare measurements on the same hardware/build before and
after, including boot-to-ready, resident memory, idle CPU and active polling.
Existing signed-release and physical-write gates remain unchanged.

## Failure model

Integrity, canonical release verification, unknown required capabilities, Git checkout invariants and physical-target selection fail closed. Loss of network must not make the machine unbootable once a known-good canonical release or a valid local development checkout exists.

## First milestone

For the owner/development profile:

```text
boot
 -> network
 -> clone/pull main
 -> run system/entrypoint
 -> later update without USB reflash
```

For the canonical release profile:

```text
boot
 -> network when required
 -> acquire verified release
 -> activate
 -> boot that release offline later
```

Everything else must justify its presence instead of entering the bootstrap by default.

## Personal OrdaX orchestration

The long-term personal system is composed above existing domain owners rather than implemented as a
parallel agent runtime.

```text
Identity / Workspace / Spaces / Projects
              |
       Memory + Intelligence
              |
        Personal OrdaX
              |
     work + visible activity
              |
 existing grants / Action Gateway
              |
       bounded execution
```

`Personal OrdaX` owns orchestration semantics only. It does not own identity, Memory, inference,
platform adapters or privilege policy. Future local/Edge/cloud workers and specialist workers must
preserve the same work/activity/approval contracts and cannot create parallel Memory or permission
systems. The current public MVP does not enable background agent execution.

See `docs/PERSONAL-ORDAX.md` and `docs/contracts/personal-ordax.json`.
\n