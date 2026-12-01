# Product Modes

Status: CANONICAL FOR PROTOTYPE

## One product, four user-facing modes and reserved runtime profiles

OrdaX is one product with one identity, one Surface, one application model and shared synchronized state.

```text
OrdaX Web
   -> OrdaX Mobile (Android / iPhone; Tablet por layout responsivo)
   -> OrdaX Desktop
   -> OrdaX OS — official USB image
```

These are capability targets, not separate products or forks. The user-facing modes are Web, Mobile, Desktop and one OrdaX OS. Internal runtime IDs remain `web`, `mobile`, `desktop`, `usb` and `native-disk`; `native-disk` is a reserved boot identity, not a separate edition or install option. The public names and version ownership are defined once in `system/contracts/product-family.mjs` (registered by `docs/contracts/branding.json`); the machine-readable capability policy stays in `docs/contracts/product-capabilities.json`.

**OrdaX OS** is the bootable operating system. It has one public distribution identity: the complete signed image, intended to be written to USB with an external tool when available. The internal native-disk marker remains only as a reserved technical boot profile; no installer or separate edition is offered. **OrdaX Mobile** is an Android/iOS client app, not a mobile operating system. **OrdaX Tablet** may be a responsive presentation of the same Mobile mode; it does not create a sixth mode or another app source. **OrdaX Studio** is an application distributed through the Apps owner, not an execution mode. The public portal is not OrdaX Web.

Version numbering is not inferred from platform names. The OS modes share the real prototype version from `system/contracts/product-version.mjs`. Web, Mobile and Desktop may advance their own package/deployment versions independently **when their actual verified artifacts exist**; this contract assigns no hypothetical APK, desktop installer or Web release version. Availability and public download authorization remain with the respective release owners, not branding.

## MVP integration scope versus enabled public modes

The integrated MVP includes capabilities owned by OS, Apps, Runtime and Platform. The Native Disk installer for SSD/NVMe/HDD was retired by ADR-032 and is not part of the current launch baseline.

```text
Current public-candidate execution: USB only (not yet public release)
Integrated MVP target:            current OS capabilities; no disk installer
Other initiated modes/capabilities: inventory, integrate, test and promote by capability
Currently unavailable:           Native disk installation, Mobile APK and public device runtime
```

Machine-readable `stable-mvp` describes **current activation**: USB-only, Native capability disabled and internal-disk destructive writes forbidden. The Native installer was retired by ADR-032. No later release may reactivate it implicitly; any future return requires a separate product decision and a complete signed distribution image.

### 1. OrdaX Web

Runs in a browser with the smallest native capability envelope. It is the zero-install entry point and must use the real shared Surface and app source.

### 2. OrdaX Mobile

Runs as a normally installed Android or iOS application and uses the same OrdaX account, shared application model and design system.

Mobile is not a reduced Desktop port. It is its own first-class capability target: stronger than Web for notifications, camera/media, secure device storage, biometrics and offline use, but intentionally without raw-disk, boot-media or arbitrary privileged-host authority.

Android- and iOS-specific behavior must remain behind the mobile capability adapter. The product Surface and app logic must not fork into separate Android/iPhone implementations unless a platform rule makes a thin native bridge unavoidable.

### 3. OrdaX Desktop

A normally installed desktop application for Windows first, with other host platforms allowed later. It is the intermediate tier between browser/mobile access and the bootable operating system.

It provides capabilities a browser cannot safely or reliably provide, including controlled local filesystem access, native notifications, background tasks where allowed, local application integration and signed application updates. Desktop does not contain an OS installer, USB writer or raw-disk preparation flow.

OrdaX Desktop is not the OrdaX operating system and must never own raw host hardware by default. Creator and its physical writer were retired under ADR-032. A future complete OS image may be written by an external tool such as Rufus, but that image does not exist yet; see `docs/proposals/ORDAX-OS-OFFICIAL-IMAGE-AND-RUFUS.md`.

### 4. OrdaX OS — USB

Boots the real OrdaX operating system from removable media. It owns the machine while booted and therefore has substantially broader capabilities than Web, Mobile or Desktop.

### Runtime mode identity

The USB-booted OS and the reserved `native-disk` runtime profile share the same signed `system.tar`, Surface source and Native adapter. The profile is a technical boot identity only: no disk installer, target selector or media writer is available. Execution mode is not inferred from bus type or filesystem layout.

The OS uses the same computer/notebook form factor across Central,
the desktop workspace and app windows. They must not switch to phone/tablet
navigation or replace the desktop sidebar and taskbar when viewport width
changes. A narrow host or app window may compact or scroll the existing desktop
composition while preserving its hierarchy. Phone-width browser layouts belong
to OrdaX Web; a future OrdaX Mobile client is a separate execution mode, never a
mobile rendering of the OS.

The bootstrap carries one explicit, hash-pinned marker:

```text
/ordax/bootstrap/config/product-mode
```

Allowed values are exactly:

```text
usb
native-disk
```

The bootstrap exports that value as `ORDAX_PRODUCT_MODE`; guardian, supervisor and Surface preserve it. In the currently active Stable/MVP profile, Native disk installation is unavailable and its installer was retired by ADR-032. No current release flow activates this mode.

The `native-disk` marker is reserved for a future distribution design. No current OrdaX tool writes it onto an installed target.

### Internal runtime profile — native-disk (not a public mode)

The native-disk marker is retained only for internal runtime compatibility and its source-level tests. It is not a product edition, installation target, public download, or launch gate. Creator and the whole-disk installer were removed under ADR-032.

## One account across all devices

The user has one OrdaX identity, not one account per device or product mode.

```text
one OrdaX account
  -> Web session
  -> Android phone/tablet
  -> iPhone/iPad
  -> Windows Desktop
  -> OrdaX USB
  -> future Native Disk runtime (not available)
```

When cross-device services are implemented, signing in on another supported device may restore the safe synchronized portion of the user's environment according to account entitlements and device capability.

For the MVP, Web, Mobile and synchronization are not active product promises; they may be shown only as **Coming soon / Em breve**. Account architecture stays ready for them without inventing billing or device limits now.

See `docs/ACCOUNT-SYNC-AND-PLANS.md`.

## Single-source components, multi-repository ownership

“Single-source” means **one canonical owner for each component**, not one Git tree for the whole product.

```text
ordax-surface        # canonical visual Surface source
ordax-apps           # canonical removable first-party app source
ordax-os/system/
  surface/           # OS host/runtime boundary; external visual bytes are staged here
  apps/              # catalogs, installed-state projection and structural integration
  services/          # shared OS/domain services and lifecycle
  adapters/          # environment capabilities only
  composition/       # verified direct-dependency assembly
ordax-os/desktop/    # Windows Electron/NSIS host, same-commit OS composition
```

Target adapters inside the OS remain `web`, `mobile`, `desktop` and `native`; they implement capabilities, not alternate source ownership. `mobile` owns Android/iOS capability differences; `native` is the runtime adapter used by the booted OS. It may be reused by a future installed mode, but no internal-disk installer exists.

A compatible visual/app change can integrate in its owner without immediately changing every consumer. A new product candidate explicitly adopts exact compatible revisions through contracts/locks/artifacts. Forbidden architecture includes copied app trees, duplicate Surface source, downstream transitive pins and mode-specific UI forks. Thin bridges are allowed only for genuine platform APIs and must not become a second product source.

## Capability adapters

Differences between execution environments live only behind capability interfaces. Examples include filesystem access, networking details, camera/media, biometrics, native notifications, background tasks, installer/update operations, raw removable-device access and boot-media creation.

The UI consumes capability contracts, not platform-specific APIs directly.

## Mobile Companion capability provider

OrdaX Mobile may expose selected phone/tablet capabilities to other authorized OrdaX clients.

```text
phone camera/microphone/location/sensors
 -> Android/iOS platform permission
 -> OrdaX capability consent
 -> short-lived grant
 -> encrypted transport / capability adapter
 -> authorized OrdaX app or device
```

Examples include using the phone camera as a future virtual webcam on Desktop/OS, using the
phone microphone as OrdaX Intelligence voice input, capturing documents directly into a Space and
finding account-owned devices with explicit location opt-in.

This is not unrestricted remote access to the phone. Camera/microphone cannot be activated silently,
location tracking is off by default, and the source phone must show active-session state and allow
revocation.

See `docs/MOBILE-COMPANION.md`.

## Mobile security boundary

Mobile clients must use platform secure storage for device-bound credentials/tokens where appropriate and must never receive release signing keys, device-private keys from another installation, raw disk authority or arbitrary privileged-command capabilities.

Biometric authentication may gate local access to a session or secret, but it does not replace the canonical account/authentication model.

## Desktop security boundary

The Desktop application separates its unprivileged UI/runtime from host integrations and consumes only bounded capabilities. **Raw removable-media access is not a Desktop capability.** Creator and the OrdaX physical writer were retired under ADR-032; Desktop has no target discovery, disk write or media-preparation path.

## Update model

All modes evolve from versioned source, but installation mechanics differ:

```text
Web       -> deployment refresh
Mobile    -> signed/store application update
Desktop   -> signed application update
USB       -> verified OrdaX release activation within the running OS
Native Disk -> no installer or distribution path is currently implemented
```

Client application updates and OrdaX OS releases are distinct delivery channels. Their candidates may reference compatible revisions from different canonical repositories; identical Git commits/HEADs are neither required nor meaningful across owners.

## Synchronization model

Safe, meaningful user state follows the user's OrdaX identity across modes. Examples include appearance, preferences, workspace metadata, app-state metadata and user-selected cloud content.

Device-local secrets never synchronize. Examples include private device keys, machine identity secrets, hardware drivers, raw disk state and ephemeral caches.

Sync must be offline-tolerant, server-authorized, encrypted in transit and have an explicit conflict-resolution model before production promotion.

## Operational realtime and remote device actions

All product modes share one operational domain model in addition to account synchronization.

```text
portable account/user state -> OrdaX Sync
live orders/jobs/telemetry -> OrdaX Operational Realtime
device mutation intent -> OrdaX Action Gateway -> Device Agent
```

Web and Mobile do not get separate order databases, printer queues or authorization rules.
They consume the same versioned events and action contracts as Desktop/Native according to
their capability envelope.

The current publicly eligible USB candidate remains USB-only. The broader MVP integration scope includes already-started Web/PWA/Mobile slices, to be enabled by separately proven capabilities without redesigning Account, Spaces or Device Agent.
There is currently **no released OrdaX APK and no public remote-device runtime**.

See `docs/OPERATIONAL-REALTIME.md`.

## OrdaX Edge Runtime — infrastructure role

OrdaX Edge Runtime is **not** a sixth product mode and does not add another Surface. It is a
headless infrastructure role used when a local physical device needs an always-on bridge.

```text
OrdaX Web / Mobile / Desktop / USB / future Native Disk
             |
             v
        OrdaX Cloud
             |
        Action Gateway
             |
      OrdaX Edge Runtime
             |
      local equipment
```

A user's notebook must not be the required production host. When equipment can run the connector
itself, use device-native execution. When it cannot, a dedicated low-power Edge host can keep the
integration alive while notebooks and normal clients are off.

Cloud-native services such as a future marketplace/order service do not need Edge at all for their
core availability. Edge is added only for local hardware integrations.

Loss of electrical power to local equipment is outside software availability. UPS/power recovery
may be supported as hardware capabilities, but the product must not claim that Cloud or Edge keeps
an unpowered device online.

## Plans and future monetization

The canonical commercial tier IDs and reference offers are defined in `docs/contracts/entitlements.json`. Billing, paid assignment and commercial capacity allocation remain disabled. No commercial device-count limit is defined.

The entitlement architecture remains prepared for future value-bearing services such as synchronization capacity, cloud storage, backup/restore, cross-device continuity, collaboration, premium compute and support. The product direction is to monetize ecosystem value, not to charge arbitrarily for a second device.

Device registration is a security/session boundary first. No current commercial device limit is defined, and no client-claimed entitlement is authoritative.


## Promotion path

A user can gain capability without changing product identity:

```text
OrdaX Web / Mobile
  -> sign in and restore synchronized environment
  -> optionally install OrdaX Desktop
  -> when available, obtain the complete signed OrdaX OS image
  -> write the image to USB with an external tool such as Rufus
  -> boot OrdaX OS from USB
  -> restore synchronized environment
```

The goal is continuity of identity, Surface, apps and safe synchronized user state across every tier while keeping each environment's authority boundary explicit.

## Canonical Web presentation cutover — 2026-10-10

The approved workspace presentation lives under system/surface/workspace and
uses the official Web build. One composition, one root dependency lock and
shared symbol/font sources remain, with no evaluation route or redirect.
Pending app interfaces are preserved. Real service wiring is the next phase:
presentation asserts no authenticated session, user files, inference, sync,
package installation or remote-device access. Native operational UI, services,
contracts and public Account are preserved. See docs/DESKTOP-IDENTITY.md and
migration ledger 007. This is a source/candidate change, not production activation.
