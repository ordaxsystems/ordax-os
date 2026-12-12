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

## Multimedia runtime

The Buildroot package selection is owned by `bootstrap/surface-runtime/configs/ordax_surface_defconfig`; the runtime ABI and required/forbidden paths are owned by `bootstrap/surface-runtime/source.json`. There is no separate `runtime/packages.txt` authority. GStreamer Base/Good and libav support the formats exposed by File Space (including MP3, WAV, FLAC, MP4 and WebM). PipeWire, WirePlumber, Pulse-compatible controls, ALSA compatibility and the GStreamer PipeWire plugin are part of the same immutable runtime candidate.

`system/surface/runtime/media_runtime_probe.py` is the bounded software probe for validating the immutable multimedia payload. It checks plugin discovery and encode/decode round trips for WAV, WebM, MP4, PNG and JPEG using temporary files and `fakesink`; it does not prove physical playback, capture, GPU decoding or hardware acceleration. The verified EROFS runtime is immutable and offline. Missing multimedia payload is fixed by producing and verifying a new runtime artifact, never by installing packages at boot or mutating a mounted artifact.

The native session starts D-Bus, PipeWire and WirePlumber alongside Cage and stops only processes it started in its private audio runtime directory, preserving the established Wayland `XDG_RUNTIME_DIR`. Native Settings routes physical ALSA or Bluetooth sinks, migrates active playback streams, and changes output volume or mute through one session-token-protected host provider. A failed stream migration restores the previous default route and any streams already moved. If the service or a physical output is absent, Settings reports that state and the graphical Surface still starts.

Image, media and PDF previews share one bounded streaming reader in the Native File Space adapter. It validates MIME before consuming bytes, checks advertised length, enforces the limit while receiving unknown-length bodies, cancels failed transfers and rejects truncated responses. Supported formats describe preview input, not a guarantee that a particular host can decode every codec profile.

Player and Image Viewer remain app-owned in `ordax-apps`, consuming the public File Space ports and verified app lifecycle. No second player/viewer is embedded in the OS. Physical speaker/headphone output, microphone/camera permission, GPU decoding and actual playback still need independent device validation. Camera and microphone requests remain denied until a user-facing permission flow is connected; installing capture-capable plugins does not activate capture.

## Clipboard rule

Workspace components never touch `navigator.clipboard` directly: the API only exists in secure contexts, so a direct `.writeText` access throws synchronously where it is absent and the user gets no feedback. Copying and pasting go through the single owner `workspace/lib/clipboard.mjs` (`copyText`/`pasteText`): copy tries the async Clipboard API, falls back to legacy selection copy when the API is missing or denied, restores focus, and reports honestly whether the copy happened so success is only announced when it is true; paste has no legacy fallback and reports `null` when unavailable or denied. Diagnostic copy keeps its own contracted port (`ordax.diagnostic-copy/1`) with the same honesty: unavailable or denied copy surfaces as a visible failure, never as success.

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

Both composition hosts paint the Meridian canvas (`#f4f2ed`, dark `#202824`) from critical inline attributes on `html`/`body`/boot screen before any stylesheet or bundle loads, so first paint is never unstyled white or the wrong theme; the Web host also reads the persisted `appearance.theme` before first paint. Inline critical paint must not set `display` on the boot screen (it would override `[hidden]`), and its colors are pinned to `--md-canvas` by `tests/test_surface_first_paint.mjs`. Once the themed sheets are live, the boot owner clears the critical centering so the sheet grid centers the card, and the document color-scheme owner projects the resolved canvas background (restoring the original on destroy) so a later theme switch never leaves the inline light canvas behind.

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

A surface that owns a pointer drag (window titlebar, resize grip) claims the gesture with `touch-action: none` so the browser cannot steal touch or pen drags for scrolling or zoom and cancel them, and starts the drag only on the primary button: right/middle clicks and pen barrel buttons never move or resize a window. Multi-finger swipe and pinch are owned by `ui/touchpad-gestures.mjs`, wired by the Native composition (workspace switch, overview, zoom); long-press and stylus gestures have no owner and no copy promise, and adding one requires an owner under this rule.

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
