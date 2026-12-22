# OrdaX localization

Status: **ACTIVE MVP POLICY**

OrdaX must separate three things that are often incorrectly called “language
support”:

1. locale accepted and persisted by the system;
2. first-use/OOBE translation;
3. complete Surface/application translation.

## MVP language set

The public Native/USB MVP selectors expose:

- `pt-BR` — Portuguese (Brazil), source/default language;
- `en-US` — English;
- `es-ES` — Spanish;
- `de-DE` — German;
- `fr-FR` — French.

All five locales have complete first-run/OOBE catalogs and complete shared
Surface catalogs (exact key-set identity, measured by
`surfaceCatalogCoverage`), so all five are offered by the public MVP
selectors, including the welcome selector and resume
(`FIRST_RUN_PUBLIC_MVP_LOCALES` in `system/contracts/first-run-state-store.mjs`).

Catalog coverage and launch-complete status are different claims. Only
`pt-BR` and `en-US` are launch-complete Surface locales
(`SURFACE_COMPLETE_LOCALES` in `system/services/i18n/surface.mjs`, mirrored by
`public_complete_locales` in `docs/contracts/localization.json` and
`docs/contracts/localization-packs.json`). Spanish, German and French have
exact catalog coverage after their tables load, but they are lazy locales
(`SURFACE_LAZY_LOCALES`), not launch-complete; see "Lazy locales" below.
Promoting them to launch-complete is a separate decision that must change
code, contracts and tests together, not this document alone.

Note: `docs/contracts/localization-packs.json` currently also declares
`surface_selector_only_lists_surface_complete_locales: true`, which does not
match the five-locale public selector above. That contradiction is recorded
here until the contract or the selector is reconciled by its owner; this
document does not resolve it by assertion.

## Expansion order

Current state, in the order the work was sequenced:

1. PT-BR and English are launch-complete across the shared Surface and
   first-party apps;
2. Spanish, German and French have complete OOBE catalogs and exact Surface
   catalog coverage as lazy locales;
3. next step for those three is a launch-complete promotion decision (with
   layout/translation evidence), not more catalog completion;
4. add further languages only when the shared i18n owner can keep them tested.

This order is about engineering sequence, not the importance of a language or
its speakers. PT-BR remains fully supported as the source language throughout.

## Current implementation status

The shared Surface owns a provider-neutral localization runtime
(`ordax.localization/2`) driven directly by the persisted `regional.locale`
preference. Locale metadata is represented by `ordax.locale-profile/1`, so locale,
language, script, region and writing direction come from one canonical profile
instead of being inferred independently by UI surfaces. PT-BR remains the source
catalog. The shared desktop shell, launcher, window chrome, workspace labels,
connectivity copy, first-party app titles and fallback panel metadata have explicit
English catalog entries.

`en-US` is now a complete Surface locale for the public MVP. Files covers
navigation, search, locale-aware sorting, listing, selection, deep create/copy/move/
rename/project/import/export flows, Recents, recoverable Trash, preview and Files → Notes
presentation through the same owner. Projects, Settings, System, Account, Notes and Internet cover
their primary and deep first-party journeys in English. The Native local-session lock,
Home continuation/pending cards, power controls, global update accelerator, desktop clock,
boot screen, network/battery trays and quick panels, and Notification Center also consume
the shared owner. First-party async feedback that must survive repaint stores semantic
message identity instead of already-rendered Portuguese text. First-party update
notifications likewise persist bounded semantic presentation identity so stored history
can rerender when the locale changes; generic producer text remains untouched by design.
Spanish, German and French have complete OOBE catalogs (key parity with the
source catalog is measured by `tests/test_first_run_i18n.mjs`; no absolute key
count is claimed here because it changes with every new string) and complete
shared Surface catalogs, and are offered by the public MVP selectors
alongside Portuguese and English.

### Lazy locales

The Spanish, German and French Surface tables live in
`system/services/i18n/surface-locale-tables.mjs` behind dynamic `import()`,
so a `pt-BR`/`en-US` boot never parses them. Selecting a lazy locale renders
the `pt-BR` source text until its table arrives, then the Surface
re-renders in that locale. A failed load is named and retried on the next
request; it never blocks boot or leaves the shell without strings. Exact
coverage after load is measured separately from launch-complete policy by
`tests/test_surface_localization.mjs`, and the eager-bundle budget and
fallback-then-swap behavior are fixed by `tests/test_i18n_locale_split.mjs`.

The block below is a dated source-status snapshot, not a gate output: no
test or contract currently emits or checks these `*_PASS_SOURCE` markers
(`tests/test_surface_docs_truth.mjs` validates cited paths/links, not status
values), so treat each line as a claim to re-verify against the owners named
above, not as proof. `RETAINED_COMPATIBLE_LOCALES=` is empty: no retained
compatible locales are claimed.

```text
SURFACE_LOCALIZATION_OWNER=PASS_SOURCE
SURFACE_SOURCE_LOCALE=pt-BR
SURFACE_SHARED_SHELL_EN_US=PASS_SOURCE
FILES_PRIMARY_JOURNEY_EN_US=PASS_SOURCE
FILES_FORMS_SORT_EXPORT_PREVIEW_EN_US=PASS_SOURCE
SETTINGS_SYSTEM_NAV_EN_US=PASS_SOURCE
SYSTEM_OVERVIEW_SUMMARY_EN_US=PASS_SOURCE
SETTINGS_NOTIFICATIONS_EN_US=PASS_SOURCE
SETTINGS_SECURITY_EN_US=PASS_SOURCE
LOCAL_SESSION_LOCK_EN_US=PASS_SOURCE
ACCOUNT_EN_US=PASS_SOURCE
PROJECTS_PRIMARY_JOURNEY_EN_US=PASS_SOURCE
NOTES_PRIMARY_JOURNEY_EN_US=PASS_SOURCE
INTERNET_PRIMARY_JOURNEY_EN_US=PASS_SOURCE
NETWORK_TRAY_QUICK_PANEL_EN_US=PASS_SOURCE
BATTERY_TRAY_QUICK_PANEL_EN_US=PASS_SOURCE
NOTIFICATION_CENTER_EN_US=PASS_SOURCE
FIRST_PARTY_UPDATE_NOTIFICATION_HISTORY_EN_US=PASS_SOURCE
FILES_DEEP_EN_US=PASS_SOURCE
FILES_SEMANTIC_OPERATIONAL_MESSAGES=PASS_SOURCE
SETTINGS_DEEP_EN_US=PASS_SOURCE
NOTES_DEEP_EN_US=PASS_SOURCE
INTERNET_DEEP_EN_US=PASS_SOURCE
SHELL_DEEP_EN_US=PASS_SOURCE
MVP_PUBLIC_LOCALES=pt-BR,en-US,es-ES,de-DE,fr-FR
RETAINED_COMPATIBLE_LOCALES=
SURFACE_COMPLETE_LOCALES=pt-BR,en-US
SURFACE_LAZY_COMPLETE_LOCALES=es-ES,de-DE,fr-FR
SURFACE_EN_US_APP_CONTROLS=PASS_SOURCE
SURFACE_ES_ES=PASS_SOURCE
SURFACE_DE_DE=PASS_SOURCE
SURFACE_FR_FR=PASS_SOURCE
```

## Terminology glossary

One canonical term per concept and locale, shared by the first-run catalog
(`system/services/i18n/first-run.mjs`) and the shared Surface catalog
(`system/services/i18n/surface.mjs`). `tests/test_terminology_consistency.mjs`
rejects the divergent variants listed below.

| Concept | pt-BR | en-US | es-ES | de-DE | fr-FR |
| --- | --- | --- | --- | --- | --- |
| Settings destination | Ajustes | Settings | Ajustes | Einstellungen | Paramètres |
| Store destination | Loja | Store | Tienda | Store | Boutique |
| Files destination | Arquivos | Files | Archivos | Dateien | Fichiers |
| Account | Conta OrdaX | OrdaX Account | Cuenta OrdaX | OrdaX-Konto | Compte OrdaX |
| Assistant | Aura | Aura | Aura | Aura | Aura |
| Intelligence surface | Inteligência / OrdaX Intelligence | Intelligence / OrdaX Intelligence | Inteligencia / OrdaX Intelligence | Intelligenz / OrdaX Intelligence | Intelligence / OrdaX Intelligence |
| Search action | Buscar | Search | Buscar | Suchen / Suche | Rechercher / Recherche |
| Network scan action | Procurar redes | Find networks | Buscar redes | Netzwerke suchen | Rechercher des réseaux |
| Wireless network | Wi-Fi | Wi-Fi | Wi-Fi | WLAN | Wi-Fi |
| Sign in / sign out | Entrar / Sair | Sign in / Sign out | Iniciar sesión / Cerrar sesión | Anmelden / Abmelden | Se connecter / Se déconnecter |
| Trash | Lixeira | Trash | Papelera | Papierkorb | Corbeille |

Rules:

- The brand is always `OrdaX`, never `Ordax`. Pending states use the single
  ellipsis character `…`, never three dots.
- French settings is `Paramètres` everywhere, including first-run prose;
  `Réglages` is rejected. Portuguese settings is `Ajustes`; `Configurações`
  is rejected (`configuração` remains valid for a saved configuration, and
  `Preferências` for the preference content inside Ajustes).
- Portuguese search is `Buscar`; `Pesquisar` is rejected. `Procurar redes`
  is the distinct network-scan action, not search.
- `Space`/`Spaces` is the untranslated product term in Surface prose and
  titles in every locale. The pt-BR destination label is `Espaços` and the
  first-run journey explains the concept as `Espaço`/`Espaços` (es `Espacio`,
  de `Bereich`, fr `Espace`); lowercase `espaço` in prose and storage copy
  (`Espaço livre`, `Espaço do usuário`) is the generic noun, not the concept.
- `Aura` is the assistant; `Intelligence` (pt `Inteligência` as a section
  label) is the surface/capability name. Do not use them interchangeably for
  the same destination.
- Formal labels use `aplicativos`/`applications`/`aplicaciones`/
  `Anwendungen`/`applications`; `apps`/`Apps` is the prose and count form.
  Both registers are intentional.
- `dispositivo`/`device` is the generic term; `computador`, `notebook` and
  `celular` name specific form factors. `perfil`/`profile` is a usage
  profile, distinct from the account.

## Architecture

Translations belong to shared product owners, never platform forks:

```text
shared message identity/catalog
 -> locale profile and locale selection
 -> Surface/apps/services
 -> Web/Mobile/Desktop/USB/Native adapters only where platform formatting differs
```

Do not copy screens per language. Dynamic state such as Wi-Fi status must be
translated as structured pieces rather than concatenated Portuguese strings.

Message-table resolution falls back deterministically: exact locale table,
then the table for the same language (`en`, `es-MX` and `EN-US` resolve to
`en-US`/`es-ES`), then the `pt-BR` source text for a known message id. An
unknown message id fails closed instead of rendering the raw id or blank.

Locale and keyboard layout stay separate. Choosing English does not silently
change a Brazilian physical keyboard, and choosing German/French does not
invent an unproven XKB layout. Physical keyboard support remains governed by
`docs/contracts/keyboard-layout.json`.

## Direction and RTL

Writing direction is part of the canonical locale profile. Surfaces consume the
profile and synchronize both document `lang` and `dir`; they do not maintain a
second hardcoded list of RTL languages. Explicit script subtags take precedence
over a language default, so a locale such as `az-Arab-AZ` is RTL while
`az-Latn-AZ` is LTR.

Layout CSS must use logical properties for directional spacing, borders and
alignment wherever direction matters (`inline-start`, `inline-end`, `text-align:
start`, and equivalent logical declarations). Direction changes presentation only:
they never change action ids, permissions, capabilities or update authority.

User data rendered directly (Space, account, member and prompt text in the
Native surface and the React workspace alike) goes through
`isolateDisplayText` from `system/services/i18n/interpolation.mjs`: bidi and
non-printable controls are removed from the rendered string only, and strong
RTL values are wrapped in FSI/PDI. Stored values, ids and action targets stay
byte-identical.

## Engineering pseudo-locales

`en-XA` and `ar-XB` are engineering-only pseudo-locales used to expose clipping,
expansion, bidi and direction defects before a real locale is launched. They are
not public selector options, are not persisted as user product preferences and are
not release-catalog locales.

Pseudo-localization is deterministic, expands visible copy, preserves interpolation
placeholder identity exactly and isolates RTL test output. The canonical machine-
readable rules live in `docs/contracts/localization.json`.

## Locale-aware formatting

`system/services/i18n/formatting.mjs` is the shared formatting owner for new and
migrated surfaces. It consumes `ordax.localization/2` directly and resolves the
active locale/profile at call time, so locale changes do not create a second cached
locale state. Each options bag is snapshotted for the call instead of becoming
shared mutable formatter state.

The foundation covers date/time, numbers, percentages, currencies, units, lists,
relative time, plural selection and localized display names through the platform
`Intl` primitives. Generic number formatting is decimal-only: percent, currency and
unit semantics must use their explicit helpers, and conflicting semantic options are
rejected rather than silently ignored. Currency, unit and relative-time meaning is
never inferred from the locale.

Identifiers such as currency/unit/display-name type must be strings; the formatter
does not stringify arbitrary objects. List item text is validated but preserved
verbatim rather than trimmed or rewritten. Date formatting accepts an explicit
`Date` object or finite epoch-millisecond number, avoiding coercions such as
`null -> epoch` or implementation-dependent free-form date parsing.

Formatting is presentation only and never changes message IDs, action IDs,
permissions, capabilities or authority.

Existing surfaces may still contain local `Intl` calls while they are migrated.
Migration should happen opportunistically when those surfaces are changed, rather
than creating a broad risky rewrite solely for formatting consolidation.

## Component-scoped app locales

The system locale is the default for first-party apps, but localization availability is component-scoped. A component may declare optional locales and may allow an explicit per-app locale override without advertising that locale as complete for the whole Surface.

Locale selection for an app is deterministic: compatible explicit app override, then compatible system locale, then that component's source locale. Only bundled locales and optional locales that are both declared and installed participate. If an optional override disappears, the app falls back to the system locale before source rather than rendering a partial mixture.

Translation content and release authority are separate contracts. `prototype-ordax.localization-pack/1` contains the component-owned message catalog; `prototype-ordax.localization-pack-release/1` is an authority-free signed release descriptor used by the authorized update path. A language-pack release cannot declare permissions, capabilities, an entrypoint or executable payload.

Detailed language-pack architecture and security rules: `docs/LOCALIZATION-PACKS.md`. Machine-readable policies: `docs/contracts/localization.json` and `docs/contracts/localization-packs.json`.

## Out of scope for this document

This document governs the device/Surface localization policy above. It is not
a claim of total product coverage:

- The public site is a separate owner with its own catalog
  (`site/public/i18n/catalog.js`, currently `pt-BR` and `en-US` only) and does
  not import the Surface runtime.
- The account `preferred_locale` (migration, gateway and sync under
  `infra/supabase/` and `site/`) is owned by the account side. How it relates
  to the device-persisted `regional.locale` — which one wins and whether they
  sync — is not defined here and must be recorded by that owner before either
  side claims precedence.
- Intelligence response language, Store catalog copy and CLI copy have their
  own owners and are not covered by the Surface catalog claims above.
