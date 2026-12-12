# Surface

The canonical visual source is committed in this repository under
system/surface/ui/ and system/surface/workspace/. The visual modules
and Native host share the same OS Git SHA, with no external visual source
or independent source-pin revision.

The same product Surface serves every applicable execution mode:

```text
Web
Mobile (Android / iOS)
Desktop
USB
Native disk
```

Those modes may host/render the Surface differently, but they do not own separate screens, CSS, design systems or application policy.

## Visual source

The editable graphical modules are verified against the committed OS
Git blobs by tools/surface-source/materialize.py. Release packaging uses
a disposable tree and never modifies the running OS checkout.

`surface-state.mjs` keeps interaction state independent from DOM rendering. `surface.mjs` mounts the shared UI against the platform-neutral `ordax.surface-host/1` contract. Design tokens and responsive behavior remain shared CSS.

Environment wiring is intentionally outside the Surface under `system/composition/`. The Web composition combines the shared Surface with `system/adapters/web/runtime.mjs`; Desktop/Mobile/native composition roots may select different adapters without copying the UI.

## Stable native boundary

The native verified-release handoff remains intentionally layered:

```text
system/entrypoint          # stable guardian
 -> system/supervisor      # Git/update + Surface lifetime
 -> system/surface/entrypoint
 -> system/surface/bin/ordax-surface
```

`system/entrypoint` owns the child Supervisor lifetime and heartbeat watchdog. `system/supervisor` owns bounded Git update discovery/application, candidate preflight, update transaction state, health acknowledgement, rollback and Surface restart/reload decisions. `system/surface/entrypoint` remains the stable graphical launch boundary. These layers do not create a second visual implementation.

The graphical runtime has one canonical producer: `bootstrap/surface-runtime/build.py`, governed by `bootstrap/surface-runtime/source.json` and `bootstrap/surface-runtime/configs/ordax_surface_defconfig`. It uses the pinned Buildroot source from `bootstrap/independent-base/source.json`, targets x86_64/musl and emits `native-surface-runtime.erofs` (EROFS/LZ4). The source contract owns the runtime ABI and forbids Alpine/APK paths, a runtime package manager and package installation during boot. There is no dynamic Alpine runtime under `/state`, APK provisioning path or second Surface-runtime builder.

The runtime is delivered as a signed, content-addressed release component. `bootstrap/initramfs/portable_init.sh` and the development-base handoff select and verify the exact runtime before starting Surface, then supply `ORDAX_SURFACE_RUNTIME_MODE=verified-erofs-overlay`, the fixed runtime root and its SHA-256 identity. `system/surface/bin/ordax-surface` fails closed unless the verified mode, fixed root and digest shape are present; the boot/release owner authenticates the selected artifact. The runtime uses a read-only EROFS lower layer with an ephemeral OverlayFS upper under `/run`, as defined by `docs/contracts/portable-boot-handoff.json`.

Cage and the Barkery/WebKitGTK host execute inside that verified runtime. The launcher binds required host resources and the shared `system/` tree, starts the loopback-only HTTP origin and graphical session, and falls back to a maintenance console if the verified runtime or a host prerequisite is unavailable. First boot does not need network access to install graphical packages. `ordax-pull` updates development OS source through the Supervisor; it is not an APK/package installer and does not mutate the immutable EROFS runtime.

**Promotion boundary:** `bootstrap/surface-runtime/source.json` currently marks this artifact `candidate-not-promotable`; physical-artifact authorization and Stable promotion remain false. A passing build or QEMU proof does not authorize USB writing, physical boot, release signing or Stable promotion.

The physical rendering/input evidence dated 2026-09-17 in `docs/evidence/physical-native-surface-2026-09-17.md` records an earlier native-host iteration. It does not prove the current Buildroot EROFS candidate, a current physical boot or Stable readiness.

A reflash/base update is reserved for the bootstrap boundary: kernel, initramfs, hardware/driver/firmware support, or the minimal network/Git/acquisition substrate. Ordinary shared Surface source and Supervisor changes use their existing update owners.

The development profile also has separate resilience paths: `ordax-rescue` consumes a closed, target-bound rescue protocol, while host-base telemetry reports to an observation-only relay. Neither changes the shared Surface source or provides a generic remote shell.

Do not add a plugin/launcher framework merely to prepare for runtime replacement; the stable entrypoint already supplies the required indirection.

## Capability rule

Environment differences are consumed through platform-neutral contracts under `system/contracts/` and implemented by `system/adapters/`.

Shared Surface code may react to capability availability. It must not import concrete Web/Mobile/Desktop/native adapter implementations or branch on platform identity when the difference can be expressed as a capability.

The machine-readable boundaries are:

- `docs/contracts/product-capabilities.json`;
- `docs/contracts/module-boundaries.json`;
- `docs/contracts/runtime-configuration.json`.

Destination rule: every navigation destination target must resolve to a real section or app. A destination without a section or host data on this shell (for example Native Devices, which has no account section) renders disabled with the unavailable reason on the control and carries no launch target; it must never fall through to another section. The Web shell owns its honest devices page.

## Multimedia runtime

The Buildroot package selection is owned by `bootstrap/surface-runtime/configs/ordax_surface_defconfig`; the runtime ABI and required/forbidden paths are owned by `bootstrap/surface-runtime/source.json`. There is no separate `runtime/packages.txt` authority. GStreamer Base/Good and libav support the formats exposed by File Space (including MP3, WAV, FLAC, MP4 and WebM). PipeWire, WirePlumber, Pulse-compatible controls, ALSA compatibility and the GStreamer PipeWire plugin are part of the same immutable runtime candidate.

`system/surface/runtime/media_runtime_probe.py` is the bounded software probe for validating the immutable multimedia payload. It checks plugin discovery and encode/decode round trips for WAV, WebM, MP4, PNG and JPEG using temporary files and `fakesink`; it does not prove physical playback, capture, GPU decoding or hardware acceleration. The verified EROFS runtime is immutable and offline. Missing multimedia payload is fixed by producing and verifying a new runtime artifact, never by installing packages at boot or mutating a mounted artifact.

The native session starts D-Bus, PipeWire and WirePlumber alongside Cage and stops only processes it started in its private audio runtime directory, preserving the established Wayland `XDG_RUNTIME_DIR`. Native Settings routes physical ALSA or Bluetooth sinks, migrates active playback streams, and changes output volume or mute through one session-token-protected host provider. A failed stream migration restores the previous default route and any streams already moved. If the service or a physical output is absent, Settings reports that state and the graphical Surface still starts.

Image, media and PDF previews share one bounded streaming reader in the Native File Space adapter. It validates MIME before consuming bytes, checks advertised length, enforces the limit while receiving unknown-length bodies, cancels failed transfers and rejects truncated responses. Supported formats describe preview input, not a guarantee that a particular host can decode every codec profile.

Player and Image Viewer remain app-owned in `ordax-apps`, consuming the public File Space ports and verified app lifecycle. No second player/viewer is embedded in the OS. Physical speaker/headphone output, microphone/camera permission, GPU decoding and actual playback still need independent device validation. Camera and microphone requests remain denied until a user-facing permission flow is connected; installing capture-capable plugins does not activate capture.

## Rendering/runtime technology

The owner/development USB currently uses Cage + Barkery/WebKitGTK as the native host candidate because that keeps the graphical host replaceable while reusing the same Surface source. That host choice is not architectural authority: it may be replaced if physical evidence shows a better runtime.

Framework/runtime selection must satisfy the shared capability/module contracts and remain replaceable. Product/domain semantics belong to shared OrdaX source, not to a UI framework or host shell.

No target-specific visual fork is allowed.
