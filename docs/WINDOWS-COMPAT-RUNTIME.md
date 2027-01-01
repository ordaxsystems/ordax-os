# OrdaX Windows Compatibility Runtime

Status: **PINNED SOURCE CANDIDATE — NOT BUILT — NOT ACTIVATABLE**

This document owns the first concrete runtime-engine candidate and its source proof for the Windows application compatibility architecture. It does not authorize Windows application execution. The execution design and machine-readable contract live in [`APPLICATION-COMPATIBILITY.md`](APPLICATION-COMPATIBILITY.md) and [`contracts/application-compatibility.json`](contracts/application-compatibility.json); game-specific expectations live in [`GAMES.md`](GAMES.md).

Last reviewed: 2026-12-21, against `bootstrap/windows-compat-runtime/source.json`, `bootstrap/windows-compat-runtime/runtime-unixlib-preload-source.json` and `docs/contracts/application-compatibility.json` in this repository.

## Candidate identity

The current Owner/Development candidate is Wine 11.0 from the upstream WineHQ source archive pinned by `bootstrap/windows-compat-runtime/source.json`. This is a candidate pinned for source proof only: the compatibility contract still records `windows.runtime.selected_engine: null` with `provider_must_be_explicit: true`, so no engine is selected until the build gate below and a proven sandbox adapter exist.

The source contract fixes:

- upstream source URL;
- exact archive size;
- exact SHA-256;
- expected archive root;
- expected `VERSION` content;
- Linux x86-64 / musl host intent;
- x86-64 + x86 Windows architecture intent through the new WoW64 architecture;
- `--enable-archs=x86_64,i386` as build intent only.

`build_intent` is not a build result. Until the recipe is reproduced successfully in a controlled Linux x86-64/musl build environment compatible with the canonical Buildroot/musl substrate, with all build inputs explicitly pinned, and the resulting runtime artifact is content-addressed, the candidate cannot enter the runtime inventory as `available=true` / `executionEnabled=true`.

## Source proof

`bootstrap/windows-compat-runtime/build.py` currently exposes only two operations:

```text
check
fetch-source
```

`check` validates the source/security/distribution contract. `fetch-source` performs a bounded download of the exact upstream archive and rejects:

- size drift;
- SHA-256 drift;
- archive member path traversal and links (symlinks/hardlinks) resolving outside the single expected `wine-11.0` root;
- members outside the expected source root, unsupported special objects, oversized member count or unpacked payload;
- missing, duplicated, redirected or oversized Wine `VERSION` identity (must be a bounded regular file).

Source-archive validation is a preparatory input-integrity boundary, **not** permission to extract the archive to disk, compile, install, activate or run Wine. The preload probe below reads selected members (Makefiles and loader anchor sources) from the archive in memory; that read is part of the proof, not an extraction or build step. Synthetic negative fixtures cover absolute and traversal links, unsafe hardlinks, duplicated VERSION, and resource limits.

The proof output explicitly states:

```text
build_performed=false
activation_authorized=false
execution_authorized=false
```

The CI workflow `.github/workflows/area-tests.yml (area: windows-compat-runtime-source-proof)` repeats this proof with an empty cache directory, so CI always downloads fresh upstream bytes. Locally, `fetch-source` may reuse a cached archive only when its exact size and SHA-256 match the pin; a mismatched cache entry is discarded and re-downloaded. Cache reuse never substitutes for the pinned size/SHA-256 identity.

## Source-derived unixlib preload probe

The same directory carries a second proof instrument: `bootstrap/windows-compat-runtime/runtime_unixlib_preload_source_probe.py` (operations `check` and `prove`), pinned by `bootstrap/windows-compat-runtime/runtime-unixlib-preload-source.json` with status `source-derived-dependency-attach-unixlib-preloads-not-runtime-complete`. CI runs `prove` over the downloaded archive in the same `windows-compat-runtime-source-proof` area.

What the probe proves, from source only: unixlib preload relations derived from the `dlls/*/Makefile.in` files of the pinned archive (for example `opengl32.so` requiring `win32u.so`), together with loader-semantics anchors in the pinned loader sources.

What it does **not** prove: the promotion block of `runtime-unixlib-preload-source.json` keeps `unixlib_preload_relations_runtime_verified`, `dynamic_load_inventory_complete`, `external_transitive_closure_verified`, `runtime_dependency_inventory_complete`, `runtime_package_content_hashes_pinned` and `binary_artifact_pinned` all `false`, with `activation_authorized=false`, `execution_authorized=false`, `wine_executed=false` and `windows_payload_executed=false`. Source-derived relations are not runtime verification.

## Why Wine 11.0

Per the upstream release page cited in `source.json` (`release_page`, an external reference, not local proof), Wine 11.0 is the first stable Wine release in which the new WoW64 architecture is considered fully supported. That makes it a technically appropriate candidate for an x86-64 OrdaX host that must eventually support both 64-bit and 32-bit Windows applications without making an old 32-bit Unix userspace a permanent system dependency.

The source contract fixes `new_wow64_required: true` and `pure_win32_prefixes_supported: false`: 32-bit applications are expected to run through the new WoW64 architecture inside a 64-bit prefix, and pure Win32 prefixes are **not** a supported configuration. Compatibility expectations must be set accordingly.

This choice is still a **candidate**, not a permanent Foundation dependency. Wine remains behind the OrdaX application-compatibility contract and may be replaced or complemented by another runtime class later.

## Owner/Development trial: the engine image

`bootstrap/windows-engine/` builds the same pinned Wine 11.0 source and proves that a real `.exe` runs. It follows the Forge engine (`bootstrap/browser-engine/`): glibc libraries of a dated Debian snapshot in one read-only EROFS image, because the Surface runtime is musl and that image never mixes with it. Wine is built without X11 (Wayland only) and with `i386,x86_64` (new WoW64), so it needs neither XWayland nor 32-bit Linux libraries.

- `system/surface/runtime/windows_launch.py` opens one program in a private mount namespace as an ordinary user. The program sees itself (read-only), its Windows disk `C:` and one shared folder, `Documentos/Programas do Windows`. It does see the network, the screen and the sound. What programs can write is prepared by root only through descriptors it opened without following a link (`reach()` in `forge_launch.py`), and a file of the owner's with a second name (hard link) is not opened up to the program; `smoke/prove_room.py` proves both.
- `system/surface/runtime/owner_windows.py` answers "Abrir" on a `.exe` or `.msi` in Files (`system/composition/native/owner-document-view.mjs`): only the first download is asked about. It checks the content, the space on the disk and the engine, and says in Portuguese what is missing.
- `system/surface/runtime/windows_programs.py` finds the installed programs, without Wine: it reads the shortcuts (`.lnk`) that installers leave in the Start Menu and on the Desktop, never follows a link of that disk, and keeps only the ones that lead to a real program inside `C:`. The host announces that list, the launcher ("Aplicativos") draws it after the apps, and one click opens a program from its own folder in `C:`. Shortcuts that uninstall are apart, under "Remover programas do Windows". A newer engine is fetched when the owner opens an installed program.
- Files opens a document in the installed program that said it opens that kind (`opens()` reads the registry as text, without Wine: who took the ending, or else who offered to open it; only counts programs of the list above; nothing that would run is a document). The program sees that one file, read-only, unless it lies in the shared folder.
- A web address a program opens goes to the desktop's own browser ("Internet"). Wine's `winebrowser` calls `xdg-open`; the launcher puts one there, run by the base's own BusyBox because the engine has no shell, that only writes `http(s)` addresses to a FIFO (`ORDAX_WINDOWS_LINKS`), which the room can write to and nothing else. The desktop takes whole lines of up to 2 KB, one a second and 20 for each start of a program, and opens only public pages (`allowed_external_uri`): nothing local, no file, no command. `mailto:` has no handler in OrdaX and is not passed on.
- `C:` is made, and brought up to date for a newer engine, by the launcher, unseen (the engine's Wine has no window for it): right after the download, or a minute after the desktop opened when a start was cut short.
- A `.msi` opens through Wine's `msiexec`, in the same room.
- `.github/workflows/windows-engine.yml` builds the image and runs a small program, 64 and 32 bits, through that launcher without a screen; then an installer and a `.msi`, and what they installed. Dispatched from `main`, it publishes the image, and only the one already pinned.

**Owner/Development only.** `system/surface/runtime/windows-engine.json` pins the image by its checksum, as the Forge engine is. It is first fetched only after the owner agrees in Files. For this trial, and nowhere else, that stands in for items 1 (a glibc image instead of a musl build), 11 (a pinned checksum instead of a signed component) and 13 (a download on request) of the gate below; the profile is one per computer, not one per program (item 12). The Stable channel keeps the whole gate and never reaches this code.

Drawing (Direct3D 8 to 11): the engine carries two and `windows_launch.py` picks one at each start with `/opt/direct3d/has-vulkan`. DXVK, pinned in `bootstrap/windows-engine/source.json`, runs where a real graphics card has a Vulkan driver new enough (Intel from the 9th graphics generation on, AMD, NVIDIA from the GTX 750 on, with Debian's newer Mesa inside the image); everywhere else it is Wine's own, on OpenGL. The proof draws a window with Direct3D 9 and 11, in 64 and 32 bits, with both, on the processor. No speed and no real card is proven by it. OpenGL programs may mix old and new words in one shader, as Windows' drivers let them (`force_compat_shaders` of Mesa).

Known limits: one program at a time; its windows open in the middle of the free area with their own size, and take turns with Forge and Chrome (Wine has no virtual desktop on Wayland, so the build gives all its windows one name); no Direct3D 12 on Vulkan, no video codecs, no game controllers, no printing, no .NET or embedded web pages; a program whose installer leaves no shortcut is not listed.

## Build gate still required

The next stage must prove all of the following before this source candidate can become a runtime artifact:

1. build in a controlled Linux x86-64/musl environment compatible with the canonical Buildroot/musl runtime substrate, without Alpine/APK as a build or runtime dependency;
2. exact build dependency lock, including the PE cross-compiler path required for `i386` + `x86_64`;
3. no network access after the build-input acquisition stage;
4. reproducible or otherwise explicitly pinned output identity;
5. runtime dependency inventory separate from build-only dependencies;
6. licenses/notices carried with the runtime artifact;
7. immutable, content-addressed packaging outside the Stable Base;
8. a descriptor that remains unavailable until the artifact bytes and sandbox adapter are both proven;
9. no boot, Recovery, ESP, Trust Root or signing authority;
10. no implicit access to user files, network, devices, audio or clipboard;
11. a signed component before any activation (`distribution.signed_component_required_before_activation: true` in `source.json`) — distinct from item 9, which denies the runtime any signing authority of its own;
12. profile isolation between compatibility profiles (`security.profile_isolation_required: true`), beyond the implicit-access ban in item 10;
13. no network download of the runtime at runtime and no committed runtime binary (`network_download_at_runtime_allowed: false`, `committed_binary_allowed: false`).

The Alpine/APK exclusion in item 1 is a settled decision, not an oversight: the retired APK lock must not be revived, and `tests/test_alpine_removal_boundary.py` is the executable guard of that boundary.

For item 6, the candidate is registered in the third-party inventory as `wine-windows-compat-runtime-source-candidate` in `platform/compliance/declared-inputs.json` (see also [`THIRD-PARTY-INVENTORY.md`](THIRD-PARTY-INVENTORY.md)), where its license is still `unresolved-in-this-inventory` with `spdx: null` and its `promotion_status` is `not-built-not-activatable`. That inventory status is a compliance axis and does not replace the `source-candidate-not-built-not-activatable` status owned by `source.json`; the license/SPDX record must be resolved before any artifact distribution.

A configure command succeeding is not sufficient proof. A Wine binary starting is not sufficient proof. Application execution remains blocked until sandboxing and capability mediation are implemented and tested.

## Product channel policy

The candidate is Owner/Development only. It must not be bundled into the Stable/MVP Base and must not become a required Surface dependency.

If the runtime is absent, corrupt, unsupported or unhealthy, OrdaX must continue to boot and operate normally. Compatibility is an optional failure domain.
