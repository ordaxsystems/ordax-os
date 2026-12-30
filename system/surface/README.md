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

## High contrast rule

High contrast has two sources and one policy: the saved
`accessibility.contrast` preference and the operating system asking for
more contrast (`prefers-contrast: more`) apply the same token values in
every token owner. Focus is a two-tone ring, selected state carries an
inset `currentColor` ring, and disabled controls keep an opacity floor;
none of them may rely on a translucent background or a shadow alone.
Forced colors remain a separate system policy owned by the token
remapping.

## Help and discovery rule

Help, hints and announced shortcuts must name only destinations and input paths that exist in the mounted Surface. A capability that is not connected (for example voice input in first run) is either absent or explicitly labelled unavailable at its own control; copy must never invite the user to use it. Every announced keyboard shortcut has a live handler in the same shell that announces it.

## Lock rule

The local session lock is a document-wide security boundary. While locked,
the lock overlay sits above every other Surface layer (including First Run)
and every other body-level element is inert and hidden from assistive
technology, including siblings mounted after locking; unlocking restores
each element's prior state. Shielding only the Surface root is not enough,
because First Run, boot and portal content live outside it. There is no
automatic-lock timeout preference: locking is manual ("Lock now") or the
configured credential starting the next Surface locked, and no copy may
promise a timeout that no owner implements.

## Global search rule

The Ctrl+K navigation search and the launcher index the same app identity:
localized title plus localized description (and canonical id where the owner
already exposes it), so an app findable in one is findable in the other.
Filtering decides membership; Enter opens the best-ranked visible result
(exact/prefix label before a word-prefix, an incidental substring, or a
description-only match), never merely the first rendered row. The Web menu
follows the same Enter/arrow behavior as the Native menu, with the IME
composition guard on Enter.

## Settings search rule

Every canonical Settings section is findable by its localized name in the
navigation search and opens Settings on that section. The section list has
one owner (`system/services/surface/settings-sections.mjs`) shared by the
Settings view and the navigation menu, so a section can never exist without
being findable, or be indexed without opening a real section.

## Name normalization rule

A user-typed name that becomes identity (Space name, device name) is normalized by the single owner `system/services/surface/name-normalization.mjs` before it is stored or sent: NFC composition, whitespace runs (including NBSP and pasted newlines) collapsed to one space, zero-width characters removed, edges trimmed. Visually identical variants must never become distinct records. Content text (memory items, prompts) and host identifiers whose spacing is significant (for example Wi-Fi SSIDs) are not display names and keep their exact bytes.

## Search highlight rule

A filtered search result shows where the query matched: the matched span of
the visible label (and description, when the filter indexes it) is wrapped
in `<mark class="ordax-search-match">` by the single owner
`ui/search-highlight.mjs`, folding accents and case exactly like the filter
owners. Highlighting never changes the text or the accessible name, an
id-only hit stays honestly unhighlighted, and re-applying the same
text+query is a no-op so a re-render never collapses a selection. The mark
style lives with the token owners (`tokens.css`, `meridian.tokens.css`, and
the standalone Store presentation sheet), including `Highlight`/
`HighlightText` under forced colors.

## Capability rule

Environment differences are consumed through platform-neutral contracts under `system/contracts/` and implemented by `system/adapters/`.

Shared Surface code may react to capability availability. It must not import concrete Web/Mobile/Desktop/native adapter implementations or branch on platform identity when the difference can be expressed as a capability.

**Wired/VPN rule:** network status is read-only observability
(`ordax.network-status/1`: wifi/ethernet/other). There is no VPN port or
promise; tunnels report as generic `other` and are named as such, never as a
VPN state. The 64-interface contract bound in every provider selects by
state/kind (connected first, ethernet/wifi before other), never by
enumeration order, so a connected cable cannot hide behind virtual
interfaces and read as disconnected.

The machine-readable boundaries are:

- `docs/contracts/product-capabilities.json`;
- `docs/contracts/module-boundaries.json`;
- `docs/contracts/runtime-configuration.json`.

Unavailable-feature rule: a control gated by a missing host capability or service stays disabled with the reason on the control itself (accessible name or described-by hint), never as a clickable promise, a raw port error, or a faked success.

Destination rule: every navigation destination target must resolve to a real section or app. A destination without a section or host data on this shell (for example Native Devices, which has no account section) renders disabled with the unavailable reason on the control and carries no launch target; it must never fall through to another section. The Web shell owns its honest devices page.

## Unsaved-exit rule

Text the user typed but has not saved yet belongs to its draft owner: a re-render, a section switch, or an owner round trip must not silently discard it, and closing or reloading the page with unsaved text asks first through the single guard in `system/services/surface/unsaved-exit-guard.mjs`. Saving, sending, or clearing the draft removes the warning; a clean exit never warns. Secrets are never registered with the guard: passwords and PINs are cleared on purpose when leaving, not preserved.

## Snapshot cache rule

A presentation cache over a snapshot port re-reads the port when a listener subscribes and notifies that listener if the snapshot changed. Creation and subscription are separate moments (React creates during render and subscribes after commit), so a mutation in between emits to nobody; without the re-read the cache presents the old snapshot as current until the next emission. Stale values kept after a failed read are labelled with their received time, never as current.

## File drop rule

The Surface has no file drop target, so a dropped file — or a link/image dragged in from another window (`text/uri-list`) — must never navigate the host away from the running Surface. `system/surface/ui/file-drop-guard.mjs` owns that guard: it blocks navigation drags with `dropEffect: "none"`, keeps text drags and links into editable fields working, and both composition entries install it before boot, first-run, lock or workspace mount. A future real drop target handles its own drop and declares itself against this rule instead of adding a second guard.

## Permission-state rule

An action gated by role or permission is never silently absent. Where the
server projection grants a manager no action on a row, the row says so; where
the session is read-only or suspended, the surface names who can grant access
(an owner or administrator of the Space) instead of only refusing. The reason
comes from the server projection, never inferred from a role label, and no
request-access service is implied where none exists.

## Double-submit rule

A mutating or sending action holds a synchronous in-flight guard in its owner, claimed before the first await or timer and released when the action settles. Pending state or a disabled button alone is not a guard: two clicks or Enters in the same tick both read the old state and would duplicate the action. Where the host can accept a write before confirmation, retry reuses the same idempotency key and re-reads instead of repeating the mutation.

## Space switch rule

Switching the active Space remounts Space-scoped content, but each Space keeps
its own presentation layout (open windows and view) for the signed-in subject:
switching back restores it, and a different subject or sign-out drops every
cached layout. Focus destroyed by the remount lands on a visible control (the
restored window pane, else the Space picker), never silently on `<body>`. A
deleted or archived Space is never presented as the active indicator.

## Command menu rule

The Ctrl+K command menu is an index of principal destinations, not a second
registry: every structural app and principal section reachable from the rail,
dock or home (including Account and its Memory/Sync sections) is findable in
the menu by its localized name and canonical app/target ids, each item opens
exactly what its label promises, and a disabled item names the unavailable
reason on the control itself. Installed component-slot items keep the
title/aria their renderer set during shell localization sync.
## Number and unit rule

Byte sizes are displayed by the single owner `system/services/i18n/byte-format.mjs`. Divisors are binary (1024), so labels are the binary units (KiB/MiB/GiB/TiB), never the decimal names for a binary value. Rounding never leaves a size at the unit ceiling: a value that rounds to 1024 of one unit is shown as 1 of the next. Invalid sizes render as unavailable, never as NaN or a negative unit.

## Multimedia runtime

The Buildroot package selection is owned by `bootstrap/surface-runtime/configs/ordax_surface_defconfig`; the runtime ABI and required/forbidden paths are owned by `bootstrap/surface-runtime/source.json`. There is no separate `runtime/packages.txt` authority. GStreamer Base/Good and libav support the formats exposed by File Space (including MP3, WAV, FLAC, MP4 and WebM). PipeWire, WirePlumber, Pulse-compatible controls, ALSA compatibility and the GStreamer PipeWire plugin are part of the same immutable runtime candidate.

`system/surface/runtime/media_runtime_probe.py` is the bounded software probe for validating the immutable multimedia payload. It checks plugin discovery and encode/decode round trips for WAV, WebM, MP4, PNG and JPEG using temporary files and `fakesink`; it does not prove physical playback, capture, GPU decoding or hardware acceleration. The verified EROFS runtime is immutable and offline. Missing multimedia payload is fixed by producing and verifying a new runtime artifact, never by installing packages at boot or mutating a mounted artifact.

The native session starts D-Bus, PipeWire and WirePlumber alongside Cage and stops only processes it started in its private audio runtime directory, preserving the established Wayland `XDG_RUNTIME_DIR`. Native Settings routes physical ALSA or Bluetooth sinks, migrates active playback streams, and changes output volume or mute through one session-token-protected host provider. A failed stream migration restores the previous default route and any streams already moved. If the service or a physical output is absent, Settings reports that state and the graphical Surface still starts.

Peripheral rule: a resolved device action is not proof the device reached the requested state. Audio route/volume/mute and display preview/confirm/revert results must show the requested end state for the requested output (`validateAudioOutputActionResult` / `validateDisplayOutputActionResult`); a readback that does not is an unconfirmed action with a named failure, never a silent success. Device option labels come from the single `device-option-labels` owner: host-reported names are sanitized of bidi overrides and control characters, duplicate names gain an ordinal so two devices never look like one, and a name that sanitizes to nothing falls back to the device id so no device disappears unnamed. Peripherals without a port (printer, camera/microphone capture, gamepad, USB enumeration) are not promised in the Surface; capture remains denied until a user-facing permission flow is connected.

Image, media and PDF previews share one bounded streaming reader in the Native File Space adapter. It validates MIME before consuming bytes, checks advertised length, enforces the limit while receiving unknown-length bodies, cancels failed transfers and rejects truncated responses. Supported formats describe preview input, not a guarantee that a particular host can decode every codec profile.

Player and Image Viewer remain app-owned in `ordax-apps`, consuming the public File Space ports and verified app lifecycle. No second player/viewer is embedded in the OS. Physical speaker/headphone output, microphone/camera permission, GPU decoding and actual playback still need independent device validation. Camera and microphone requests remain denied until a user-facing permission flow is connected; installing capture-capable plugins does not activate capture.

## Clipboard rule

Workspace components never touch `navigator.clipboard` directly: the API only exists in secure contexts, so a direct `.writeText` access throws synchronously where it is absent and the user gets no feedback. Copying and pasting go through the single owner `workspace/lib/clipboard.mjs` (`copyText`/`pasteText`): copy tries the async Clipboard API, falls back to legacy selection copy when the API is missing or denied, restores focus, and reports honestly whether the copy happened so success is only announced when it is true; paste has no legacy fallback and reports `null` when unavailable or denied. Diagnostic copy keeps its own contracted port (`ordax.diagnostic-copy/1`) with the same honesty: unavailable or denied copy surfaces as a visible failure, never as success.

## Success feedback rule

A completed action says so: visible, announced (`role=status` via `markSurfaceFeedback` or the host toast), only after host proof, and persistent until the next relevant action — never gated on state the action itself removes. Closing the account keeps its confirmation across the sign-out it causes (it is cleared only for a different signed-in account), resolving the last memory conflict still shows its confirmation, and a readback failure after a confirmed mutation never rewrites success as failure. `tests/test_surface_success_feedback.mjs` traps these owners.

## Rendering/runtime technology

The owner/development USB currently uses Cage + Barkery/WebKitGTK as the native host candidate because that keeps the graphical host replaceable while reusing the same Surface source. That host choice is not architectural authority: it may be replaced if physical evidence shows a better runtime.

Framework/runtime selection must satisfy the shared capability/module contracts and remain replaceable. Product/domain semantics belong to shared OrdaX source, not to a UI framework or host shell.

No target-specific visual fork is allowed.

## Email identity rule

One owner (`normalizeIdentityEmail` in the identity-credentials contract)
decides email shape for sign-in, registration, the remembered login email
and the session snapshot: surrounding whitespace is trimmed, the domain is
lowercased, the address is NFC, and the local part keeps its case. Inner
whitespace, a second `@`, empty labels and dot/hyphen label edges are
refused everywhere, never sent to the gateway as a generic failure.

## Settings hung action rule

Every awaited host action or read in Settings — connector status/configure,
keyboard-layout read/configure, network status, management status and
actions, local-session configure/remove/lock, and the audio/display device
controls mounted by Settings — runs through the `settings-action-deadline`
presentation deadline. A hung action names the existing failure for that
control and returns the controls for another attempt instead of trapping
Settings in a pending state with disabled controls and no retry; the
deadline never claims the host applied or saved nothing, a late settle
cannot repaint over the named failure, and the host operation itself is
never cancelled by the presentation deadline.

## Workspace hung action rule

Every awaited action or read in the workspace — Space members list,
capability reads and membership actions, the account panel identity
actions and connection refresh, the Spaces connection refresh, the
profile catalog reads, and the lazy Store/Settings/compact-actions
resource loads — runs through the `workspace/lib/action-deadline`
presentation deadline. A hung action names the existing failure for
that owner and returns the controls for a new attempt; the host
operation is never cancelled and a timeout never claims nothing was
applied. A late settle never repaints over the named failure.

## Two instances rule

Two live Surface instances may share the workspace and preference stores (second root, second tab, remount). A mount on a root that already has a live instance replaces it: the old instance is destroyed first and becomes inert. Before a persist or preference write, an instance re-reads the store and adopts a record another instance saved (`workspace.restore` / `preferences.restore`) instead of overwriting it with its stale snapshot; `destroy()` likewise never overwrites a newer external record, is idempotent, and restores document locale/scale only when it is the last live instance in the document. Adoption happens on write, not as live sync: an idle instance keeps its current view until it acts.

## Aura conversation rule

The Aura transcript is session-only Surface memory, isolated by account and
Space scope in its store owner: changing scope clears it, and a late answer
from a previous scope is refused by the store itself, never recorded or sent
as context in the current one. Only confirmed answers enter the transcript
and the next request context; partial streamed text stays visible labelled
unconfirmed after stop, error, timeout or mid-flight unavailability, and is
never recorded. Context excerpts are code-point safe and mark their cut.
The visible/context turn bounds are exported by the store and disclosed in
the presentation; a prompt beyond the contract bound is named before
sending instead of failing as a generic retryable error.

## Callback listener rule

State is committed before it is published to independent callbacks. A throwing listener must neither block later listeners nor make the committed operation report failure: publishing goes through the single owner `ui/callback-listeners.mjs`, which isolates each listener, reports the failure, and isolates a throwing reporter too. A subscribe whose immediate first call throws removes the subscription before rethrowing, so no listener leaks without an unsubscribe handle.

## Error boundary rule

Every React region renders inside the shared `SurfaceErrorBoundary`
(`workspace/components/central/error-boundary.tsx`), the single boundary
owner: Central home, desktop shortcuts, navigation, the example dialog, each
window header, each window's content, compact actions, and the Web root as
last resort. A render failure stays inside its region, the fallback names
the failed area in an alert, and retry remounts only that subtree. A failure
that cannot be retried in place must offer the honest recovery instead of a
retry button: cached lazy-resource failures offer a page reload with the
unsaved-draft warning, and compact actions offer expanding the window. No
region may fall through to a bare root fallback without a recovery action.

## Error state rule

A failure the user must act on is never a plain paragraph and never a
polite announcement. Native error states go through the shared feedback
owner (`markSurfaceFeedback`) with the attention tone, mixed-tone messages
carry their tone from the outcome that set them, and a failure rendered
into a status node escalates that node to an alert. The recovery action
(refresh, retry, reopen) stays beside the error; loading and unavailable
states keep their own honest copy and are not announced as failures.

## Success state rule

A success confirmation is shown only after the owning port confirms the
outcome. Preference persistence has four states — `not-written`, `pending`,
`saved`, and `session-only` — and only `saved` may claim the change was
saved; `pending` says the write is awaiting confirmation, `not-written`
stays neutral (no status line), and `session-only` says the change holds
for this session only. Native Settings and Web Settings share the
`settings.preference.persistence.*` messages for the three non-neutral
states, and favorite shortcuts mirror the same mapping, so a repaint
never upgrades an unconfirmed write into a success message.

## Focus order rule

Sequential focus order is DOM order: no positive `tabindex`, no CSS `order`
or reverse flex direction reordering focusable content away from its visual
place. A non-modal transient layer (launcher, Ctrl+K navigation, area menu,
power menu, tray quick panels, store sidebar) closes when sequential focus
leaves the layer and its trigger — it never stays open covering the control
focus moved to while `aria-expanded` still claims it is the current context.
Closing on focus departure never restores focus; it already sits where the
user put it. Focus landing on the layer's own trigger keeps it open. Modal
layers keep their trap instead; an armed destructive power confirmation is
such a modal decision and focus departure does not dismiss it. The space
switcher already followed this rule and is the model.

## Form submit rule

A mounted form never navigates and never lets the host validation bubble
speak for the Surface. The owner `preventDefault`s its own submit before
any pending or guard return, so a submit during pending cannot fall
through to native navigation. Fields carrying native validation
attributes (`required`, `minLength`) live in a `noValidate` form: the
attributes keep their semantics, while the custom, localized feedback
(live region, `aria-invalid`/`aria-describedby`) is the only validation
message — the host bubble speaks the host locale, is not announced, and
would make the localized message unreachable.

## Window activation rule

Keyboard focus is window activation in every shell: tabbing into a background window raises it and makes it the active window, exactly as clicking it does. Focus must never rest inside a hidden, minimized or closed window; minimizing or closing any window — active or not — returns focus to the window that becomes active, or to the dock/home when none remains. Closing or minimizing the active window activates the most recently used remaining visible window.

## Scroll restore rule

A repaint that rebuilds a slot inside a persistent scrollable window body
must decide the deliberate scroll position explicitly through the
`ui/scroll-restore.mjs` owner: repainting the same place restores it,
opening a detail from a list saves the list position and lands at the top,
and returning to the list restores the saved position before refocusing the
card, so focus never lands off-screen. Arrival at a different view or
section is owned by section navigation, not by scroll restore. Never rely
on the browser clamping the position while content is replaced, and never
pair `focus({ preventScroll: true })` on return with an unrestored scroll
position.

## Memory use rule

Creating a memory reveals it: a successful create clears the review search
and returns to the first page, so "saved" never leaves the new item hidden
behind a filter or a later page. Memory search folds accents and ignores
punctuation attached to query tokens. Empty create/edit content is a field
validation state (`aria-invalid` plus focus), never a persistence failure.

## About rule

The About section shows the technical commit whenever the host reports one: its copy states the SHA identifies the exact build, so a delivery number alone is not the whole identity. "Delivery not reported" appears only when neither a delivery number nor a commit is reported. Every host snapshot the System view renders, including the initial component snapshot, is validated through its contract before display.

## Accent-color rule

Native accent-painted controls (checkbox, radio, range, progress) inherit the theme accent from one owner per sheet — `accent-color: var(--ordax-accent)` on `:root` in `ui/tokens.css`, `var(--md-accent)` on `[data-meridian]` in `ui/meridian.tokens.css`, and the same Meridian value on `body` in the standalone Store sheet — never the host UA default and never a hard-coded color. A local `accent-color` is only for a semantic token that differs from the theme accent (for example the spaces meter); redeclaring the theme accent per control is redundant. Accent tokens keep at least 3:1 against canvas/surface in both schemes, and the check glyph ink (`--md-accent-text` / `--ordax-accent-ink`) keeps at least 4.5:1 against the accent. Forced-colors remains the host's policy.

## Asset failure rule

A failed image never leaves a broken-image glyph or suppresses its
fallback. Decorative images (empty `alt`) are hidden on failure and their
asset host is marked `data-asset-state="failed"` so CSS restores the
non-image fallback (art, gradient, adjacent label); informative images
stay in place because their alt text is the fallback. Markup-string
owners use `watchAssetImages` from `ui/asset-fallback.mjs` (capture-phase,
already-failed scan after each render); workspace owners use the shared
`AssetImage` component, whose failure is keyed to the failed `src` so a
new source retries. CSS background assets keep a color/gradient layer
under the image, `@font-face` keeps `font-display: swap` over a system
font stack, and inline SVG icons keep a known-glyph fallback.

## Badge and dot rule

A count badge is decorative text: it is `aria-hidden`, its count is announced
once by the owning control's label, and the count itself is bounded by the
notification contract (`MAX_NOTIFICATIONS`), so the badge never needs a
display cap. Badge geometry is in `rem` so it scales with the text it carries.

Ink tokens pair with the fill they sit on. `--ordax-accent-ink` is the ink on
an `--ordax-accent` fill (unread badge, primary quick action) and resolves to
`--accent-ink` in the standard palette, never to `--primary-foreground`,
which belongs on the `--primary` fill; pairing the two dark inks measured
1.40:1 in the light palette. Status dots are decorative, keep their shape
(`flex: none` or a fixed grid column), and never carry state by color alone:
the adjacent copy names the state.

## Blur and glass rule

Text-bearing glass keeps at least 85% alpha in its canonical owner token
(`--ordax-concept-glass` in `tokens.css`, consumed through the `--ct-glass`
and `--fr-glass` aliases), so muted text clears 4.5:1 even over a bright wallpaper or photo behind the blur; glass alpha is never tuned for looks below that floor. Backdrop blur radius is capped at 20px and saturate at 125% in mounted sheets, because several glass surfaces stack over the same backdrop and cost scales with area and radius. Reduced-transparency and forced-colors handling belong to their own owners and override this material.

## Border and divider rule

A border that identifies a control — field, select, textarea, search box,
rail trigger — uses the strong token of its owner
(`--ordax-border-strong`, `--md-border-strong`, `--border-strong`, or the
glass-line tokens on glass) and clears 3:1 against every surface it can sit
on, in light, dark, and high contrast. The plain border tokens
(`--ordax-border`, `--md-border`, `--border`) are hairlines for cards and
dividers only; a field rule never borders itself with one. Decorative
dividers keep a visible floor instead of vanishing: the soft/line tokens
(`--ordax-border-soft`, the canonical concept lines
`--ordax-concept-glass-line`/`--ordax-concept-line`/`--ordax-concept-panel-line`
— aliased as `--ct-*`/`--fr-*` — and `--chip-border`) composite to at least about 1.8:1 on their surface.
Dividers are single hairlines owned by the row or section, with the
last-child removal where a list ends; there is no `hr` element and no
doubled container-plus-row divider.

## Breadcrumb and back rule

A breadcrumb is a labelled `nav` containing an ordered trail: ancestors are
links, separators are `aria-hidden`, and the current page carries
`aria-current="page"` — including on narrow layouts, where only the current
crumb stays visible instead of the whole trail disappearing. Detail pages keep
their parent section in the trail. A back control names the destination it
actually returns to (the recorded return context, e.g. search or the section
the user came from), never a fixed label the handler does not honor; the
return itself goes through the route history so scroll and focus restore.

## Card rule

A card is a container, not a control: an article card that reacts to hover must react the same way to focus-within, so keyboard focus inside the card is as visible as the pointer over it, and the card itself never takes a click target its inner actions do not perform. A card title stays a heading outside any button (the button may live inside the heading), and card titles wrap long user names with overflow-wrap:anywhere instead of clipping them. Selected card state is named in copy or aria-current/aria-pressed on its action, never carried by border or fill alone.

## Caret rule

The text caret follows the field ink with one owner per sheet:
`ui/tokens.css` sets `caret-color: currentColor` (and the text cursor on
textual fields) for the document, `ui/meridian.tokens.css` does the same
inside `[data-meridian]`, and the standalone Store sheet mirrors it. Host
`auto` caret color must never decide insertion visibility: chosen from the
document color-scheme it can land black on a dark field (first-run concept,
lock screen) or white on a light one, while the field ink is already
contrast-audited against its surface in every theme.

## Carousel and gallery rule

A gallery that swaps one item in place (the Intelligence photo gallery is the mounted owner) must announce the swap: a single polite live status names the current item and its position (`alt — 2/4`), the visible caption shows the same position and is `aria-hidden` so it never duplicates the image alt, and every thumbnail/grid/lightbox label carries its position. `aria-current` is rendered only on the current item, never as `aria-current="false"` on the rest. Arrow keys move through the gallery (mirrored in RTL, `Home`/`End` jump to the ends) without stealing modified shortcuts, and they never act while the lightbox is open. Wrap-around is allowed only because the position is announced. The compact-window carousel in `components/web/` is not mounted; if it is ever mounted it must meet this same rule before shipping.

## Casting and remote-access rule

The Surface has no screen casting/mirroring or remote-control port. Local owner screen capture/recording (`ui/owner-media-controls.mjs`, `getDisplayMedia` into a local canvas/`MediaRecorder` with no transport, no account or entitlement) is not casting and stays available. The only remote surface is the discovery-only Product Connector in Settings: its copy names OAuth consent, explicit grants and an attested Runtime, and it grants no remote control. Connector status re-reads and configure results are validated against the product-connector contract at the consumer, and a configure result must reach the requested end state — a disable that resolves still-enabled is an unconfirmed action with the previous state preserved, never a silent success. A failed status re-read keeps the last known snapshot so an enabled discovery can always be turned off.

## Checkbox and switch rule

A switch off-track is a state, not a hairline: it uses the
`--md-switch-off-track` / `--ordax-switch-off-track` token (muted at 75%
over surface/panel), which clears 3:1 against the panel and against the
thumb in light and dark themes. The border token measures 1.33:1 (light)
and 1.55:1 (dark) against the panel and must not paint a switch track.
The thumb rests at the inline start and travels toward the inline end, so
RTL mirrors the travel (`[dir="rtl"]` negative `translateX`, or the
Tailwind `rtl:` variant) instead of leaving the on state at the reading
start. Native checkboxes and radios have one owner per sheet
(`ui/tokens.css`, `ui/meridian.tokens.css`, the standalone store sheet):
1.125rem floor, no UA margin, `flex-shrink:0`, themed `accent-color`,
pointer cursor, `not-allowed` when disabled. Site rules may enlarge a
checkbox; none may shrink it below the owner floor or reintroduce the UA
margin. Every switch keeps `role="switch"` with `aria-checked` in sync
with the painted state.

## Chip and tag rule

A tag is a label, never a control: it does not take focus, press or removal affordances it cannot perform, and its text clears 4.5:1 on its own fill in both themes (the neutral tag mixes muted toward ink; tone fills keep their paired ink). A disclosure tag (demo, simulation, fictional data) is never hidden at narrow widths — it shrinks the prompt beside it instead. Tag type is in rem so it follows text scale.

## CJK rule

The shipped Inter is a latin subset: its `unicode-range` excludes every
CJK codepoint, so Chinese, Japanese and Korean text the user types (Space
names, memories, prompts, file names) renders only through fallback.
Every canonical font stack therefore names `"Noto Sans CJK SC"`,
`"Noto Sans CJK TC"`, `"Noto Sans CJK JP"`, `"Noto Sans CJK KR"`,
`"PingFang SC"`, `"PingFang TC"`, `"Hiragino Sans"`, `"Microsoft YaHei"`,
`"Microsoft JhengHei"` and `"Malgun Gothic"` after the text families and
before the generic `sans-serif`, instead of trusting the host default —
the document language is never a CJK language, so without named families
the host picks the Han variant (or tofu, on the native runtime, which
ships only DejaVu). Input is never filtered for CJK text, and IME
composition is never submitted early.

## Click target rule

A text-only or decorative overlay never intercepts a click. Toasts, hints,
captions, counts, gradient scrims and aria-hidden artwork positioned over
content declare `pointer-events: none` in their owning sheet, so the click
reaches the control underneath. A layer container that only positions
interactive children is `pointer-events: none` with `pointer-events: auto`
restored on the interactive child itself (window layer, quick-panel layer,
the Store toast's dismiss button).

## Color choice rule

Choosing a color theme is one exclusive choice with one owner
(`selectColorTheme` in `system/services/preferences/color-palette.mjs`).
Settings, the Central appearance panel and the rail theme toggle all go
through that owner; no surface writes the appearance and palette
preferences as separate observable writes. One choice applies as one
snapshot, one save and one notification round, so a failed save never
persists half a choice. The option list is a radio group: the selected
option is `aria-checked`, only it is in the tab order, and arrow keys
move and select. A preview swatch paints the option it names, never the
currently applied theme.

## Combining marks rule

Accented text arrives both precomposed (NFC) and decomposed (NFD —
macOS file names, some IMEs and pasted text): `café` may be `e` plus
U+0301, `São` may be `a` plus U+0303. The shipped Inter subset carries
combining grave, acute, tilde, macron, diaeresis, hook above and dot
below glyphs with GPOS mark attachment, so both `@font-face` owners
(tokens and the standalone Store preview) declare exactly those marks
in `unicode-range` (`U+0300-0301, U+0303-0304, U+0308-0309, U+0323`).
Excluding a mark the file contains forces per-character fallback: the
base letter renders in Inter and the accent in another font, losing
mark attachment. The range never claims a mark the subset lacks
(combining circumflex U+0302 and cedilla U+0327 are not in the file;
shipping them is a font-subset/provenance decision, and until then
those two marks fall back). Input is never filtered for accents, and
IME composition (dead keys included) is never submitted early.
## Copy button rule

A copy action confirms on its own control, not only in an expiring toast: while copying it is guarded against double activation without dropping keyboard focus (never `disabled` under the user's focus; a repaint that disables the focused action retains the focus intent and returns focus when it re-enables, unless the user deliberately moved focus), success stays visible on the button until the next relevant action, and a result that lands after the user moved on is never announced as if it belonged to what is on screen. The outcome is announced through a live region that already exists before the text changes; failures use the attention tone. `tests/test_surface_copy_button.mjs` traps these owners.


## Corner and clip rule

A scroll rail clips at its padding box, so a focus ring drawn outside a
flush child (2px outline plus up to 4px offset) is cut at the rail edge.
Flush rails reserve `--ordax-focus-clip-room` (6px, `--md-focus-clip-room`
inside Meridian) of padding inside the clip box and compensate with an equal
negative margin, so layout does not move. Tab rails whose underline sits on
the clip edge instead draw the ring inside the tab (`outline-offset: -2px`),
where the tab's own padding gives it room. Rounded surfaces that carry
flush children (windows, cards, heroes) keep `overflow: hidden` so square
child corners never leak past the radius.

## Stylesheet failure rule

A composition that loads Surface sheets by `<link>` settles them through the single stylesheet-load owner (`ui/stylesheet-load.mjs`) before mounting: a failed sheet is retried once in its original cascade position, and a sheet that still fails fails the boot closed with the existing named boot failure instead of mounting a half-styled Surface whose hidden controls surface and overlays stop covering. The boot screen failure path applies a critical inline cover only when the linked sheets did not, so the failure itself stays covered and readable when the sheets are what failed. Bundler-imported sheets fail at build time and need no runtime owner. Sheets loaded lazily after first paint (e.g. first-run via `composition/native/lazy-screens.mjs`) keep their own named load failure and do not block boot.

## Cursor-affordance rule

The mouse cursor is owned, never per control class. Each sheet owner
(`ui/tokens.css` for the document, `ui/meridian.tokens.css` for the
standalone Meridian scope and the store presentation sheet for its
standalone document) declares the same policy once: enabled interactive
elements (`button`, `a[href]`, `summary`, `label[for]`, `select`,
checkbox/radio/range/file inputs and `role=button/tab/menuitem/option/switch`)
are `pointer`, text entry is `text`, an `aria-busy` region is `progress`,
and `disabled` or `aria-disabled` is `not-allowed` — the same state never
reads as `default` in one panel and `not-allowed` in another, and a new
button never falls back to the host arrow. The native window titlebar
drags the window, so it is `move`, `default` when maximized (it cannot
move) and `grabbing` while the host marks the live drag with
`data-dragging`; window action buttons keep `pointer`, never the
inherited `move`.

## Dark scheme rule

The resolved color appearance is projected onto the document element by the
single owner `ui/color-scheme.mjs`, in both hosts. Theme attributes on the
Surface root only reach its descendants; native controls, scrollbars, the
overscroll canvas and overlays appended to `<body>` (boot screen, first-run,
local-session lock, dialogs) follow the document element's `color-scheme`.
The owner sets `data-theme`, `data-ordax-theme`, `data-ordax-palette`, the
inline `color-scheme` and the `theme-color` meta (canvas color per scheme),
and restores the original document state on destroy/unmount. Scrollbar thumbs
are themed through `scrollbar-color` in `meridian.tokens.css`; no component
declares its own scheme or scrollbar color.

## Dictation rule

Dictated text is never silently dropped: the Surface never intercepts or
filters the text insertion an operating-system dictation service performs
into prose fields (no `beforeinput`/composition interception, no `pattern`
filter on prose), and dictated text is adopted through the same
`input`/`change` owners as typed text. There is no Surface-owned speech
recognizer (`SpeechRecognition`); microphone/camera capture
(`getUserMedia`, `mediaDevices`, `MediaRecorder`, `speechSynthesis`)
lives only in its named owners — the Aura voice conversation and the
owner media controls — started by explicit user action, with visible
recording state, a stop path that ends the tracks, and failures named
instead of silent. Voice is never promised where no port backs it:
microphone entries without a connected port stay disabled and named
unavailable, and copy may invite speaking only where a real voice owner
answers.

## Dock rule

Dock position is earned once, when a window opens, and never moves on focus
or minimize: window arrays are z-ordered, so both dock owners render running
windows through `orderDockWindows` in `system/services/surface/dock-navigation.mjs`
(Native by `placementOrdinal`, Web by `dockOrdinal`). Pinned entries keep
their catalog/preference order ahead of running windows. The running
indicator keys off open state (`data-open` on Web, `data-open-window` on
Native), never off pin membership, and the accessible name matches the
window state (restore only when minimized).

## Double-click rule

Titlebar double-click toggles maximize only for two unmoved primary-button
presses on the same window, through the shared
`system/services/surface/titlebar-double-click.mjs` guard in both hosts. A
press that dragged the window still emits `click` on release, so
drag-then-click must not maximize; non-primary buttons never maximize.
Titlebar text stays unselectable so a double-click selects nothing.

## Drawer and sheet rule

The mounted drawers are the non-modal quick panels (network, battery,
date/time, notifications), owned by `ui/system-tray-quick-panels.mjs`; there
is no separate drawer/sheet component. One panel can have several triggers
(home action, status row, tray item): every trigger carries
`aria-haspopup="dialog"` and the same `aria-expanded`, synced by the owner,
never only the first trigger found. Opening lands focus on the panel's first
real control, not only its close button. Closing by any path — toggle, close
button, outside click, switching panels, destroy — never leaves focus inside
the hidden panel; it returns to the opening trigger (or the workspace when
that trigger is gone). Sequential focus leaving the panel closes it without
stealing the focus the user just placed. Escape closes only while focus is
in the panel or on any of its triggers, so another overlay holding focus is
never robbed.

## Emoji rule

The Surface has no emoji picker and no emoji shortcut; emoji arrive only as
user text (system picker, keyboard, paste) and are never filtered, stripped
or pattern-rejected on entry. Every canonical font stack names the platform
emoji families (`"Noto Color Emoji"`, `"Apple Color Emoji"`,
`"Segoe UI Emoji"`) after the text families and before the generic
`sans-serif`, so an emoji in a Space name, memory or prompt renders as emoji
instead of falling through to a text font without the glyph. A stack that
names Inter must name the emoji families too; the executable inventory in
`tests/test_surface_emoji.mjs` enforces it. Shipping an emoji font inside
the native runtime image is owned by the surface-runtime defconfig, not by
this source tree.

## Files rule

Home continuation is one list ordered by real activity across projects and recent files, filling every slot; per-kind quotas must not hide recent files behind empty slots or rank an old project ahead of a file opened just now. A recent-file action shows the file in its Files folder and never invents direct file-open support, and an activity timestamp outside the representable Date range reads as unknown instead of crashing the render.

## First paint rule

Both composition hosts paint a critical canvas before any bundle loads, so first paint is never unstyled white: the Native host the ring ground (`#04161f`, then `--ordax-ring-ground`, the same in both themes), the Web host the Meridian canvas (`#eef3f1`, dark `#061a20`). The Native host paints from critical inline attributes on `html`/`body`/boot screen; the Web host delivers the same critical paint as external files — the boot sheet (`system/surface/ui/boot-screen.css`) carries the document/body/boot-screen declarations and two classic scripts (the Web `boot-theme.js` and the shared `system/surface/ui/boot-watchdog.js`) load before the entry module — because the public Content-Security-Policy forbids inline scripts and style attributes. The Web host also reads the persisted `appearance.theme` before first paint (in `boot-theme.js`). Critical paint must not set `display` on the boot screen (it would override `[hidden]`), and its colors are pinned to `--ordax-concept-bg` (Native) and `--md-canvas` (Web) by `tests/test_surface_first_paint.mjs`. Once the themed sheets are live, the boot owner clears the critical centering so the sheet grid centers the card, and the document color-scheme owner projects the resolved canvas background (restoring the original on destroy) so a later theme switch never leaves the light canvas behind.

## First-time rule

A first-time or empty screen names the next step or honestly names the
unconnected capability; a disabled control never stands alone as the
explanation. Example, demo, and illustrative content is labeled as such
where it renders, never presented as the user's real data.

## Scale rule

Text scale (`accessibility.text-scale`) and display scale (`display.scale`)
project through the single owner `applyScalePreferences`
(`system/services/preferences/scale.mjs`). Compositions apply the saved
scale as soon as the preference store is readable — before the workspace
mounts — so the boot screen and login gate do not flash at the standard
size. Surfaces outside the zoomed `#ordax-root` canvas (boot card,
body-portaled dialogs and toasts) follow the same display-scale factor;
a new portaled surface must either mount inside the canvas or join that
rule in `tokens.css`, never render at a different scale from the shell.

## Gesture rule

A surface that owns a pointer drag (window titlebar, resize grip) claims the gesture with `touch-action: pinch-zoom` alone, so the browser cannot steal a single touch or pen drag for scrolling, while a second finger hands pinch zoom to the browser and cancels the drag through `pointercancel` instead of fighting it (see the Pinch rule). The drag starts only on the primary button: right/middle clicks and pen barrel buttons never move or resize a window. Multi-finger swipe and trackpad pinch are owned by `ui/touchpad-gestures.mjs`, wired by the Native composition (workspace switch, overview, zoom); long-press and stylus gestures have no owner and no copy promise, and adding one requires an owner under this rule.

## Gradient rule

A gradient that carries text must keep that text legible at its weakest stop,
over the brightest (or darkest) image it can cover: image scrims floor at
74% dark (70% for the dark hero overlay, 94% surface for a Spaces cover),
space-card and ready-tile scrims reach 74% before the title zone, and tinted
radials stay at or below 18% accent (50% for journey soft tints) so muted
text keeps 4.5:1. Decorative gradients (grid, vignette, masks, progress,
brand fill) carry no text. `tests/test_surface_gradient.mjs` pins the floors
with computed contrast.
## Grouping rule

A set of related choice controls (`aria-pressed` options, network lists, segmented toggles, owner filters) is one named group: its container carries `role="group"` and an `aria-label` naming the question the set answers, reusing the visible heading or preference title where one exists. A heading next to the set does not name it for assistive technology, and a group label never covers unrelated actions beside the set. Single toggles and already-named navigation/filter groups keep their existing semantics.

## Handwriting rule

The Surface owns no ink surface, handwriting-recognition or signature-pad port. It must never promise handwriting, drawing or signing, never mount a canvas/contenteditable ink surface (an offscreen canvas that only rasterizes an existing photo or captured frame for export is not mounted and is not ink), and never intercept or filter the text insertion an operating-system handwriting IME performs into prose fields (no `beforeinput`/composition interception). Recognized text is adopted through the same `input`/`change` owners as typed text, and Enter never submits while an IME composition is in progress. An ink or recognition entry may only appear when a real port connects with consent, visible state and revocation; only then may copy invite writing by hand.

## Help content rule

Help and support copy may only point at destinations that exist. The account
portal serves the help center (`/conta/#suporte`) with static answers; the
support contact channel is not connected, so no Surface copy may promise
sending a request, a response time, or priority support. Every account
section declared in the workspace account model names its service owner and
status, and every portal section linked from the Surface must resolve to a
real portal section (`tests/test_surface_help_content.mjs`).
## Home cards rule

Every Home card renders from its service owner's current snapshot and opens
the destination its label names. A projection that anchors on shell markup
(the installed-apps tiles anchor on the Home add tile) requires that anchor
in the canonical shell markup; a missing anchor silently kills the card, so
the anchor and its render stay covered by the same trap.

## Icon size rule

Icon glyph and icon-box dimensions are `rem`, never `px`, and Lucide `size`
props are rem strings: `accessibility.text-scale` grows the root font-size,
so a px icon would freeze at the default size while its label grows. Width
and height are both declared (a width-only rule leaves the height at the
24px attribute default, letterboxing the glyph in a tall box). An icon
`svg` never flex-shrinks (`flex-shrink: 0` in `ui/tokens.css`,
`ui/meridian.tokens.css` and the standalone store sheet); the label beside
it truncates instead. First-run `--fr-u` container scaling stays its own
declared system.

## Image aspect rule

An image never distorts, overflows its container, or reserves a lying
aspect box. One owner per sheet — `ui/tokens.css` for the document,
`ui/meridian.tokens.css` inside `[data-meridian]`, and the standalone
Store sheet — sets `img { max-width: 100%; height: auto; object-fit:
cover; }`: width is capped by the container, height follows the
intrinsic ratio unless a class owner sets both dimensions, and a
doubly-constrained box crops instead of the UA `object-fit: fill`
stretch. Class owners that must show the whole mark (brand symbol,
orb, dock launcher) declare `object-fit: contain` and win on
specificity. Every `img` declares `width`/`height` matching the
shipped asset so the reserved box has the true ratio before load; the
only exception is a user image of unknown size filling its box by
class with `cover` (Spaces hero cover). Backgrounds and masks size by
keyword (`cover`/`contain`), never by a stretched `100% 100%` pair.
## Kerning and spacing rule

Kerning is always on and digits are tabular: `font-kerning: normal` and
`font-variant-numeric: tabular-nums`, declared by the token owners
(`ui/tokens.css` for the document and form controls,
`ui/meridian.tokens.css` for Meridian scopes, and the standalone store
presentation sheet for its preview). The embedded Inter subset ships
GPOS `kern` pairs and a `tnum` feature whose digits all advance the
same width, but the kerning default was the host's `auto` policy and
tabular digits were opt-in per spot, so live numbers danced wherever
nobody remembered — clocks, system values, counts, prices and
percentages changed width as they changed value. No sheet may turn
kerning off, switch digits back to proportional, or disable the
`kern`/`tnum` features. `letter-spacing` remains a per-role design
choice (tight titles, tracked eyebrows); an uppercase label always
carries tracking in its own rule, never bare uppercase.

## Keyboard layout rule

The keyboard indicator always names the layout applied to the current
session, never the configured layout waiting for the next Surface start:
password fields type with the applied layout. Settings re-reads the
keyboard owner on each arrival at the visible regional section, like the
display/audio owners read on mount, so a transient read failure or an
outside change never stays stale for the session.

## Label rule

The visible label is the accessible name: a control's name contains its visible text in every locale (label-in-name), a visible `<label>` is never overridden by a divergent `aria-label`, and no field is named by placeholder alone. A name only exists where naming is allowed — `aria-label`/`aria-labelledby` never sits on a generic `div`/`span` without a role; a real grouping carries `role="group"`. Row text next to a toggle acts as its label: clicking the title/detail activates the same control, with a pointer cursor. A switch is named by the setting it controls; an action named by its verb ("Ativar"/"Desativar") is a plain button, not a switch.

## Landmark and region rule

Landmarks name the surface's real structure, once each: the primary rail and taskbar/dock are chrome, not `complementary`/`contentinfo` — the rail is a plain container whose `nav` slot carries the navigation name, and the taskbar/dock is a named `group`. A headed section becomes a `region` only when it is a significant, named destination; a section that merely wraps the whole home does not duplicate `main`, and account chrome inside the rail is not a region. Every primary search field sits in a named `search` landmark, distinct when several searches coexist. Embedded presentations (the Store template inside a window) do not mint their own banner/contentinfo/complementary landmarks; their named `nav` and `search` remain. Repeated landmarks of one type always carry distinct names.

## Launcher rule

The app launcher grid and the navigation installed-apps slot are projections
of the runtime catalog: tile order always follows catalog order after a
catalog sync, and a reused tile syncs every catalog presentation field
(title, description and monogram). Reordering moves tiles only when the
catalog order actually changed and restores focus the move dropped.

## Layer stack rule

Within one stacking context the order is content and windows, then rails and
taskbars, then tooltips, then transient layers (launcher, navigation, quick
panels, power), then modal overlay and modal content. A tooltip never paints
over a transient or modal layer, and a modal overlay covers every rail,
taskbar and collapse control in its context: only the modal content sits
above it. Portals into an isolated context (for example the Central start
menu inside `.window-workspace`) must declare overlay and content layers in
that context's scale, not rely on the generic portal scale.
## Ligatures rule

Surface text reads literally: optional ligatures are disabled with
`font-variant-ligatures: none`, declared by the token owners
(`ui/tokens.css` for the document and form controls,
`ui/meridian.tokens.css` for Meridian scopes, and the standalone store
presentation sheet for its preview). The embedded Inter subset ships no
`liga`/`clig`/`dlig`, but its `calt` feature merges typed sequences such
as `->`, `=>` and `-->` into single arrow glyphs, and host fallback
families add their own common ligatures. A revealed secret, SSID,
capability id, file name or diagnostic string must show exactly the
characters it contains, in every host. Required shaping is not a
ligature option and stays untouched: Arabic joining, `ccmp` composition
and combining-mark attachment keep working. No sheet may re-enable a
ligature feature or bake a ligature codepoint (U+FB00–U+FB06) into copy;
want an arrow, write the arrow character.

## Line-break rule

Surface text never leaks out of its container: `overflow-wrap: anywhere`
is declared by the token owners (`ui/tokens.css` for the document and form
controls, `ui/meridian.tokens.css` for Meridian scopes, and the standalone
store presentation sheet for its preview), so unbounded user text — file
names, URLs, e-mail addresses, SSIDs — wraps instead of overflowing its
card or forcing a grid/flex track wider than the window. `anywhere` (not
`break-word`) is deliberate: its soft-wrap opportunities count in
min-content sizing. Prose paragraphs additionally declare `hyphens: auto`,
using the document language the locale owners sync (before that sync,
`lang="und"` simply does not hyphenate), so a long word in a narrow column
breaks with a visible hyphen instead of silently splitting into what reads
as two words. Identifiers in `code`/`pre`/`kbd`/`samp` declare
`hyphens: manual` and never gain a hyphen. No sheet may reintroduce
`word-break: break-all` or a weaker `overflow-wrap` value.

## List marker rule

A `ul`/`ol` whose marker is removed (`list-style: none`, a sheet-wide `ul`
reset, or the Tailwind preflight) keeps its list semantics with
`role="list"` on the list element; Safari/VoiceOver otherwise drops the
list role and the items read as loose text. A prose list that keeps its
marker (`disc`/`decimal`) reserves the marker room with
`padding-inline-start`, never `padding-left`, so the marker sits inside
the padding box in RTL instead of overflowing the inline-start edge. A
markerless step list names its current step with `aria-current="step"`.
## Long list rule

A list must never silently hide items behind a presentation cap. When the
contract bounds the collection, render every item inside a scrollable region
(the Wi-Fi lists render all contract-bounded networks; System history renders
every recorded delivery). A preview projection that intentionally shows fewer
items is only honest when it names the total or leads to the full list, and a
connected, saved, or selected item must never be the one a cap hides.

## Long-press rule

Chrome is not text: holding a control, navigation surface, window titlebar or image never selects its label, opens the vendor callout/selection menu, or starts a native image drag. The policy lives once in `ui/tokens.css` for both hosts and mirrored scoped in `ui/meridian.tokens.css` for the standalone store preview and store shadow DOM. Content text stays selectable; editable fields keep their long-press edit menu. No surface promises a long-press action or menu of its own.

## Main-thread rule

Constructing an `Intl` formatter costs orders of magnitude more than using
one (measured ~0.2-0.4 ms per `DateTimeFormat` construction versus ~0.002 ms
per format). A list render that formats one value per row must construct each
distinct formatter once and reuse it: the locale formatting owner caches
formatters by kind, active locale and exact options, and row presentations
create one formatter per presentation instead of one per row. The same
budget applies to other synchronous per-row work: collections rendered whole
must be bounded by contract, paged, or windowed, and search-as-you-type must
stay within a frame at the contract maximum collection size.
## Mouse wheel rule

The only wheel listeners in the Surface are the Native and Web docks, and both delegate to the shared owner `scrollDockFromWheel` in `system/services/surface/dock-navigation.mjs`. Ctrl/Meta wheel is pinch zoom and is never consumed. A vertical wheel is mapped onto the horizontal dock only while the dock can still move in that direction, so the page behind it scrolls again at either edge; sub-pixel precision deltas accumulate in the dock instead of chaining, and a substantial horizontal component pointing against the vertical one keeps its own direction. Line and page delta modes keep their native speed (16px per line, one dock width per page). Other horizontal strips keep native behavior: trackpad and Shift+wheel scroll them, a plain vertical wheel scrolls the page.
## Native control rule

Native form controls (`button`, `input`, `select`, `textarea`) inherit the Surface font, ink, and letter-spacing from their token owner (`ui/tokens.css`, `ui/meridian.tokens.css` under `[data-meridian]`, and the standalone Store sheet) instead of rendering in the host UA control font and field-text color. A bare button has no UA face, a textarea only resizes along the block axis, the host search-clear glyph keeps a pointer cursor, and host password-reveal/clear glyphs (`::-ms-reveal`, `::-ms-clear`) never duplicate Surface affordances. Themed class rules still win. A `summary` that hides the native disclosure marker must replace it with a visible state indicator.
## Notification settings rule

Notification policy has exactly two user controls — Do Not Disturb and
per-source enable — owned by the notifications runtime port; Settings and the
notification center are two views of that same port and must never diverge.
Every policy setter is idempotent in both directions: repeating the current
state is a no-op, never an error. Do Not Disturb silences only the attention
signal (tray badge/color and arrival announcement); history, unread state,
and the Home pending card stay truthful. Disabling a source suppresses only
future publications from that source and never erases existing history.
There is no notification sound setting and no copy may promise one. Toggle
buttons whose visible label is a bare Enable/Disable must carry an accessible
name identifying the toggle they flip.
## Number step rule

A discrete numeric stepper names its group, exposes the current value in a live `<output>` the step buttons describe, and marks the button that cannot move further `aria-disabled` with the limit named — never a silent no-op click, and never a native `disabled` that drops focus to the body when the limit is reached. The step and bounds live in named constants in the stepper owner, not as magic numbers in click handlers.
## Opacity rule

Text is never faded with `opacity`: a muted token at 0.72 opacity measures
about 3.4:1, below the 4.5:1 text floor, and the fade compounds over
translucent panels. De-emphasis uses the muted/ink color tokens at full
opacity; unavailable or pending state is named in text and marked with a
dashed border, not a fade. `opacity` remains for disabled controls,
decorative art, signal/battery glyphs, wallpaper and inactive windows.
`prefers-reduced-transparency: reduce` is honored by every material owner
(`ui/tokens.css`, `ui/meridian.tokens.css`, `ui/central.css` and the Store
standalone sheet): glass goes opaque, wallpaper drops out and backdrop blur
turns off, mirroring the high-contrast material.

## Orientation rule

Portrait and landscape are the same layout at different aspect ratios: no
owner branches on orientation. Full-screen centered overlays (boot, lock,
first-run) use safe centering with a scrollable overlay and a compact
short-height form, so rotating to a short landscape viewport never clips a
control out of reach; width/container breakpoints own the portrait collapse.

## Window switching rule

There is no Alt+Tab or window-overview surface; switching is the dock, the
Home running-windows list and Ctrl+K/launcher. A switch control's label must
name the end state its activation produces: the Native dock toggles the
active window to minimized, so its active button is labelled minimize (not
focus), a minimized window is labelled restore, and any other open window is
labelled focus. Home items only focus and keep the focus label. The Central
dock focuses an open window and restores a minimized one, and its label says
exactly that.

## Pinch rule

Pinch zoom is never opted out. Every `touch-action` declaration must keep
pinch available (`auto`, `manipulation`, or an explicit `pinch-zoom` token):
the dock pans horizontally *and* pinches (`pan-x pinch-zoom`), and window
drag/resize owners declare `pinch-zoom` alone so a second finger hands the
gesture to the browser, which cancels the drag through `pointercancel`
instead of fighting it. Viewport metas never disable scaling, and the dock
wheel handler ignores Ctrl/Meta wheel (trackpad pinch) so it never scrolls
the dock instead of zooming.

## Placeholder rule

Placeholder text is readable copy with one owner per sheet: `ui/tokens.css`
sets the muted token at full opacity for the document, `ui/meridian.tokens.css`
does the same inside `[data-meridian]`, and the standalone Store sheet mirrors
it. Host defaults must never decide placeholder contrast: dimmed UA opacity
or gray placeholder text on a dark surface drops it below readable contrast,
including in high contrast. Local `::placeholder` rules may refine color but
must not lower opacity, and a placeholder never replaces a field label.
## Popover rule

A floating surface names what it is and never strands the user. Every
trigger that opens a non-modal dialog popover (area menu, navigation menu,
quick panels) carries `aria-haspopup="dialog"`, `aria-controls`, and a
synced `aria-expanded`; the panel itself is `role="dialog"`
`aria-modal="false"` with an accessible name. Closing a popover by any
path — Escape, toggle, outside click, choosing an item — rescues focus to
the trigger when focus was inside the panel, so focus never sits in a
hidden subtree or drops to `<body>`; an outside click on another control
keeps that control's focus. The sidebar hint is a `role="tooltip"`
described-by its button: Escape or activation (Enter/Space) dismisses it,
and while shown it revalidates against rail expansion, disable, removal,
and title changes instead of floating stale text.

## Progress and meter rule

Native `progress` and `meter` elements are themed by the token owners
(`ui/tokens.css`, `ui/meridian.tokens.css`, and the standalone store sheet),
including WebKit and Mozilla value pseudos and the meter optimum,
suboptimum, and even-less-good states; a new bar never falls back to the
host UA palette. Values are clamped to their declared range before render,
and a changing percent readout never enters the accessible name. Custom
bars either expose `role="progressbar"`/`role="meter"` with
`aria-valuemin`/`aria-valuemax`/`aria-valuenow`/`aria-valuetext`, or are
`aria-hidden` when adjacent text already carries the value, or a named
`role="img"` when it must announce an unavailable state — an `aria-label`
on a role-less track announces nothing and an empty unavailable track
must not read as 0%.

## Range slider rule

Every `input[type="range"]` is owned by the token sheets (`ui/tokens.css`, `ui/meridian.tokens.css` under `[data-meridian]`, and the standalone store sheet): themed `accent-color`, a 1.5rem minimum target height, `cursor: pointer` (not-allowed when disabled), and a themed `:focus-visible` ring. A slider whose readout lives inside its wrapping label must pin a stable `aria-label` and announce its value with `aria-valuetext` in the displayed unit, so the accessible name never changes with the value and assistive technology never hears a bare number.

## Reduced motion rule

Reduced motion has two sources and either one wins: the saved Surface
preference (`accessibility.motion`, projected as
`data-ordax-motion="reduced"`) and the system
`prefers-reduced-motion: reduce` setting. CSS honors both through the
global policy and duration tokens in `ui/tokens.css` and
`ui/meridian.tokens.css` (`--ordax-motion-*` and `--md-duration` are
zeroed by either source). JavaScript that stages motion over time must
read through the single owner `ui/motion-preference.mjs`
(`prefersReducedMotion`) instead of querying `matchMedia` directly, so a
saved "reduced" choice is never ignored because the system setting is
off, or vice versa.
## Regional switch rule

Every Surface owner that renders a time, date or regionally formatted number
reads the live regional preference (`regional.locale` /
`regional.time-zone`) at render time and re-renders when it changes:
localization subscription for locale, preference subscription for time zone
(localization only notifies locale changes). A formatter default must never
pin a time zone or locale the user did not choose.

## Reload and restore rule

Reload restores only what a named owner persisted: the first-run cursor, preferences, and the verified owner's workspace record. When the verified workspace owner changes without a reload (sign-in, sign-out, account switch), the mounted Surface adopts the new owner's record through `reloadWorkspace()` before any persist action can run; the previous owner's windows never stay visible and are never saved into the new owner's partition. Adoption never saves first. Session-only state (Aura/Intelligence drafts and conversations, Central Web windows) is declared session-only and guarded on exit where it holds unsaved text; transient feedback restored from the back-forward cache re-arms its own dismissal instead of staying on screen.
## RTL script rule

The shipped Inter is a latin subset: its `unicode-range` excludes every
Arabic and Hebrew codepoint, so right-to-left text the user types (Space
names, memories, prompts, file names) renders only through fallback.
Every canonical font stack therefore names `"Noto Sans Arabic"`,
`"Noto Naskh Arabic"`, `"Noto Nastaliq Urdu"`, `"Noto Sans Hebrew"`,
`"Geeza Pro"`, `"Arial Hebrew"` and `Tahoma` after the text families and
before the generic `sans-serif`, instead of trusting the host default —
on the native runtime, which ships only DejaVu, an unnamed stack leaves
Arabic shaping and Hebrew glyphs to whatever the host picks. Document
direction itself comes from the locale profile (`ar`/`he`/`fa`/`ur`
resolve `rtl`), and user text is never filtered for RTL script.

## Scrollbar style rule

The scrollbar thumb is themed by one owner per sheet, never by the host:
`ui/tokens.css` sets `scrollbar-color: var(--ordax-faint) transparent` in
both schemes, `ui/meridian.tokens.css` sets
`scrollbar-color: var(--md-muted) transparent` inside `[data-meridian]`,
and the standalone Store sheet mirrors the Meridian value. The thumb token
must stay at least 3:1 against canvas and surface in every scheme: the
border tokens measure below that in light themes, and a host-auto thumb
ignores the saved theme and high-contrast choice entirely. The track stays
transparent so the surface shows through. Width and visibility stay with
the scroller owners (`thin` rails, hidden dock bar with its edge mask).
## Select dropdown rule

A native `select` keeps its host arrow: no `appearance: none` without a themed replacement glyph. Every select reserves at least 28px of inline-end padding so the chosen label ellipsizes instead of sliding under the arrow, in RTL as well as LTR (logical properties only). The opened list is themed by the token owners (`select option`/`optgroup` background and ink, muted when disabled); a select must never rely on the host popup palette, which can paint dark-theme ink on a light list. Long choices shrink (`min-width: 0`, `max-width: 100%`) instead of forcing their container wider.

## Shadow and elevation rule

Elevation is owned by the shadow tokens in `ui/tokens.css`,
`ui/meridian.tokens.css` and `ui/color-palettes.css`; components consume
them and never invent a per-surface shadow alpha. A black shadow on a
near-black canvas needs far more alpha than a tinted shadow on a light
canvas to read as elevation, so dark-canvas tokens carry the stronger
alpha and no panel/search shadow may be near-transparent. An inactive
window sits visibly lower than the active one. Every elevated surface
also carries a border, so separation never depends on shadow alone
(forced-colors and high-contrast policies may remove the shadow).
## Shortcut customization rule

Keyboard shortcuts are fixed by the Surface (for example Ctrl+K); there is no
rebind port, preference or Settings section promising customization, and none
may be added without a real owner that detects conflicts and can reset to the
defaults. The one customizable shortcut surface is the favorite-shortcut
selection, owned by `system/services/preferences/home-shortcuts.mjs`: its
selectable set is exactly what the edit dialog offers, so unchecking every
offered favorite reaches the empty selection and its empty state. Aura has
its own entry point and is never a selectable favorite; stored values that
still carry it canonicalize by dropping it, preserving every other choice
instead of resetting the selection to the default.
## Skeleton and spinner rule

A loading state announces once: the region that is loading carries
`aria-busy="true"` while it loads and a single `role="status"` (or one
`aria-live="polite"` summary) names what is loading. Per-row values inside
that region are not live regions of their own, so one load never becomes a
chorus of identical announcements. Skeleton placeholders are decorative
(`aria-hidden="true"`) with the loading text available to assistive
technology, are visibly distinct from the canvas (border plus a pulse), and
stop pulsing under reduced motion. A spinner is decorative next to its
loading text (`aria-hidden="true"`), uses a spin class defined by a mounted
stylesheet, and never spins without a named loading state beside it; an
indefinite spinner is not a substitute for a deadline or an error state.
## Sort control rule

A visible sort control names the current order in the active locale — never a hardcoded word from another language — and the result status line announces that order, so reordering is never silent. Wherever a chosen order is applied, its control stays visible: a list must not be reordered by a control rendered on another tab. Ordering is deterministic on ties (name, then id); undated items stay last under a most-recent order.
## Space management rule

Creating a Space and managing its members are the mounted management paths;
rename/archive/restore stay a dormant contract until a gateway route and
adapter exist, and no Surface copy may promise them before then. A member
management action is confirmed only by a result that reaches the end state
the action means — removed, suspended, active again, or holding the
requested role — for the same Space and member. A response that does not
reach that end state is an unconfirmed action, never a success notice;
`changed=false` with the end state already held is an honest idempotent
replay. Authority comes from the server projection
(`canManageMembers` and per-member actions), never inferred from a role.

## Spacing rule

Prose elements carry no UA margin. One owner per sheet — `ui/tokens.css`
for the document, `ui/meridian.tokens.css` inside `[data-meridian]`, and
the standalone Store sheet — sets `margin: 0` on `h1`–`h6`, `p`, `ul`,
`ol`, `dl`, `dd`, `figure`, and `blockquote`, and `padding-inline-start:
0` on `ul`/`ol`. Rhythm is owned by the container (`gap`/`padding`) or an
explicit class margin that wins on specificity; the host stylesheet never
doubles a gap, collapses margin through a parent, or indents a `dd`/`ul`
by its own 40px. Layout spacing in px scales with the display-scale zoom;
text scale is text-only, and the `--ordax-space-*`/`--md-space-*` token
scale is rem for spacing that must follow text.

## Special characters rule

The shipped Inter is a latin subset: its `unicode-range` excludes the
symbols the Surface renders literally (arrows, check, power, command,
geometric marks) and any special character the user types (math, Greek,
dingbats). Those glyphs render only through fallback, so every canonical
font stack names `"Noto Sans"`, `"Noto Sans Symbols 2"`,
`"Noto Sans Symbols"`, `"Segoe UI Symbol"`, `"Apple Symbols"` and
`"DejaVu Sans"` after the text families and before the generic
`sans-serif`. A new literal glyph outside the Inter subset is added to
the inventory in `tests/test_surface_special_chars.mjs` deliberately,
with fallback coverage. Input is never filtered for special characters.

## Spellcheck rule

Spell checking follows the field's content, declared explicitly as an attribute (hosts without `spellcheck` IDL reflection still honor it): prose the user writes — Memory create/edit, journey story text, Intelligence and Aura prompts — carries `spellcheck="true"` (a single-line prose input otherwise gets no checking by default), and proper names — Space name and device name — carry `spellcheck="false"` so an invented name is not underlined as a spelling error. Secrets, e-mail and search queries are never spell-checked. The checking language is the document language, which the locale owners keep synced to the selected locale; fields never pin their own `lang`.

## Stepper rule

Step numbering has one owner per flow and derives from the active journey,
never from a pinned literal: a filtered step (Desktop first run has no
network step) must not leave an eyebrow or count numbering a step the rail
does not show. The current step carries `aria-current="step"`; a completed
step is named for assistive tech (screen-reader-only "completed" text), not
only checked or colored. Step counts are catalog messages with
`{current}`/`{total}` placeholders in every locale, never a hardcoded
connector word.

## Sticky header rule

A sticky or fixed bar that stays over scrolling content must never cover the
focused or anchored element: the scroller it overlays declares
`scroll-padding-top`/`scroll-padding-bottom` at least the bar's height plus a
small gap, and end-of-scroll content gets matching bottom padding so it can
scroll clear of a fixed bottom bar. Side rails that reserve their own column
(a fixed sidebar with a matching content margin) need neither.

## Stylus rule

A pen is a primary pointer with hover, not a touch and not an ink surface.
Hover-only affordances (sidebar hints, `:hover` restyles, native `title`)
must treat pen hover like mouse hover: only `pointerType === "touch"` may be
suppressed, and no `(hover: …)` media gating or `cursor: none` may hide pen
hover. Window drag starts on the primary button only, so the barrel button
and eraser never drag; the barrel button follows the same context-menu owner
as a right click. There is no drawing surface (offscreen photo-export and screenshot
canvases take no pointer ink), so nothing consumes
`pressure`, `tiltX`/`tiltY` or `twist` and no copy promises stylus input;
adding a canvas requires an ink owner for those signals first.

## Table rule

Every data table carries a `<caption>` naming what it tabulates and `scope="col"`/`scope="row"` on every header cell, so assistive reading announces the header with each cell instead of reading values loose. A table wider than its container scrolls inside a focusable, labelled region (`tabindex="0"`, `role="region"`) with the header row and the row-header column sticky, so keyboard scrolling reaches every column and the attribute/model context never scrolls away. Numeric columns align to the inline end with tabular figures.

## Tap-highlight rule

Touch press feedback is owned, never the host flash. The vendor
`-webkit-tap-highlight-color` rectangle ignores border radius, theme and
high contrast, so each sheet owner (`ui/tokens.css` for the document,
`ui/meridian.tokens.css` for the standalone Meridian scope and the store
presentation sheet for its standalone document) sets it `transparent` once,
where it inherits to every control — not per element kind. Removing the
flash without replacing it leaves a tap with no feedback, and `:hover`
alone sticks after a touch tap, reporting a state the finger already left;
so the same owners declare one `:active` press overlay
(`inset 0 0 0 999px` of `currentColor` at 14%) for enabled interactive
elements (`button`, `a[href]`, `summary`, `role=button/tab/menuitem/option`),
which follows the control radius and the ink of every theme. Disabled and
`aria-disabled` controls never show press feedback. In forced colors, where
shadows are removed, the press state is a `Highlight` outline instead.

## Text-align rule

Alignment never makes content unreachable: a scrollable container that
centers or end-aligns its content declares the `safe` keyword
(`justify-content: safe center`, `align-items: safe center`,
`justify-content: safe flex-end`, `place-items: safe center`), so when the
content is taller or wider than the box it aligns to the start and the
remainder scrolls instead of clipping past the scroll origin. The same
applies to fixed-height centered stages (browser home, AI conversation,
studio idle, lightbox, hero), which also scroll. Justified text
(`text-align: justify`) is not used; prose aligns to the start, and
physical `left`/`right` alignment is converted to logical `start`/`end`
by the logical-properties owner so direction mirrors in RTL. Zoomed
content keeps its layout box equal to its visual box (the document sheet
compensates its transform scale with margins), so every edge stays
reachable by scrolling.

## Text-decoration rule

An inline text link or link-like text action is underlined at rest, never
signalled by accent color alone or only on hover (unavailable on touch);
card/row anchors keep `text-decoration: none` with their shape, icon or
chevron affordance. Underline quality is declared once by the token
owners (`ui/tokens.css`, `ui/meridian.tokens.css`, and the standalone
store presentation sheet): `text-underline-offset: 0.18em` clears
descenders, `text-decoration-thickness: max(1px, 0.07em)` stays visible
at small sizes, and `text-decoration-skip-ink: auto` breaks the line
around descenders instead of striking through them. Spelling and grammar
errors use the themed danger wavy underline (`::spelling-error` /
`::grammar-error`), not the host's unthemed red. There is no `:visited`
differentiation: a visited legal/external link must not leak or lie about
state. The only `line-through` state is a completed owner note title
(`data-done`), the conventional done affordance; no other Surface state is
shown as deleted/struck through.

## Text-transform rule

Eyebrow/kicker uppercase (`text-transform: uppercase`) is for static product
copy only. User text and identifiers rendered inside an eyebrow or card label
— Space name, repository full name, object id — keep their literal case and
normal tracking through the literal modifier of the owning label
(`meridian-eyebrow-literal`); Settings, System, Account and Store draw no
uppercase labels at all; the visual
transform must never rewrite a name or identifier being read (DOM text stays
intact either way, so copy is not proof the reading is right).

## Textarea rule

A mounted textarea grows with its content up to the max-height its stylesheet declares, then scrolls inside itself (`overflow-y: auto`, `overscroll-behavior: contain`). Native owners use `ui/textarea-grow.mjs`; the Intelligence composer applies the same algorithm in its draft effect. A fixed one-row box with a dead max-height, and an uncapped manual resize, are defects: the user must see what they wrote without the field escaping its window.

## Touch scroll rule

A touch swipe belongs to the scroller under the finger. The shell root
(`html`/`body`) declares `overscroll-behavior: none` so no swipe chains to
the browser (pull-to-refresh, back/forward navigation). Overlay scrollers —
quick panels, launcher, space switcher, dialogs, menus, search/overview
surfaces — declare `overscroll-behavior: contain` so reaching their end does
not scroll the window behind them. Horizontal rails (navigation, tabs, dock,
mode chips) declare `overscroll-behavior-x: contain` for the same reason on
the inline axis. A rail may hide its scrollbar (`scrollbar-width: none`)
only where a data-driven edge affordance replaces it (the dock scroll-edge
mask); every other rail keeps `scrollbar-width: thin` so clipped content is
discoverable without a first blind swipe. Drag surfaces keep their own
`touch-action` claim (gesture rule); scroll containers never claim
`touch-action: none`.

## Trackpad rule

Trackpad input is platform-owned: two-finger scroll arrives as wheel deltas
whose sign already encodes the user's natural-scroll setting, and pinch
arrives as ctrl/meta wheel. Surface code must never invert delta sign, add
its own gesture/inertia handling, or re-animate scrolling with
`scroll-behavior: smooth` over native momentum. The only wheel consumers are
the Native and Web docks, both delegating to the shared
`scrollDockFromWheel` owner, which applies pixel deltas 1:1, never consumes
pinch, and releases momentum at either edge instead of trapping it. The dock
contains inline overscroll so a horizontal swipe does not chain into browser
navigation.

## Virtual keyboard rule

Every host declares `interactive-widget=resizes-content` in its viewport meta, so opening a virtual keyboard shrinks the layout viewport (and `dvh`) instead of overlaying fixed or sticky bottom UI such as the first-run footer, the lock card, quick panels and the mobile navigation. Focused fields carry a block scroll margin so they clear sticky headers and footers when scrolled into view. On coarse pointers, text fields have a 16px font-size floor so mobile browsers do not auto-zoom on focus; an owner with a deliberately larger field size re-asserts it under the same media query. The standalone store preview loads no `tokens.css`, so its presentation sheet carries the same floor and scroll margin.

## Widget rule

Home widgets are fixed sections owned by their data owners; there is no
add/remove/customize widget system and no copy may promise one. A widget
re-reads and validates its authoritative snapshot at render time: a
subscription payload is only an invalidation signal, an unpublished
transition must still paint on the next render, and a snapshot the contract
rejects reads as unavailable, never as a healthy state.

## Window tiling rule

There is no snap/tiling promise in the Surface: no edge-snap, split-screen or
arrange-all port exists in the Native or Central shells, and copy must not
promise one. The real tiling owners are maximize/restore and compact panes
(Central `desktop-state.ts`, Web `system/surface/workspace/lib/web/windows.ts`, Native
`surface-state.mjs`). Restore returns to the mode the window came from:
entering compact, minimized or immersive records that return mode, transient
transitions never erase it, and restore never invents maximized. Compact-all
tiles visible windows only and never resurrects minimized windows. The Web
compact strip intentionally survives page navigation (carousel), so
show-desktop minimizes regular windows while compact panes remain.

## Zoom and scale rule

Browser zoom is never disabled (`user-scalable`/`maximum-scale` stay absent
from every host viewport meta). The display scale zooms the `#ordax-root`
canvas with a compensated viewport; every surface mounted outside that
canvas — first-run, the local-session lock and journey dialogs on `<body>`
(the canvas is inert while they are open) — follows the same factor from
`tokens.css` with compensated width/height, and viewport-unit heights
inside them use `--ordax-display-scale-viewport-height` instead of raw
`100dvh`, so large/automatic scale never leaves them at 1.0 or pushes
their primary action below the fold.
