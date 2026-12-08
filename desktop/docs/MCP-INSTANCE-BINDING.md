# Desktop instance binding (MCP)

One Electron process is one Desktop instance. Each boot creates a fresh
instance, binds it to the canonical capability catalog, and records the
binding in the health snapshot and in an append-only ledger. This mirrors
the Forge binding principle (instance + catalog digest + ledger), adapted
to the Desktop — it does not copy Forge code.

## What is published

### `desktop-health.json` (in `%APPDATA%\OrdaX OS Desktop Dev\`)

```json
{
  "schema": "ordax.desktop-health/1",
  "app": "OrdaX OS Desktop Dev",
  "version": "0.1.0-alpha.21",
  "pid": 8024,
  "activeSha": "265747278c6e53807188cafe25f56b2a9ab00d02",
  "sourceSha": "265747278c6e53807188cafe25f56b2a9ab00d02",
  "host": { "url": "http://127.0.0.1:61030", "port": 61030, "mode": "installed", "pid": 9100 },
  "native": { "state": "ready" },
  "surface": { "state": "ready" },
  "window": { "hwnd": "0xE067E", "pid": 8024, "visible": true, "minimized": false,
    "maximized": false, "fullscreen": false, "focused": true,
    "bounds": { "x": 100, "y": 100, "width": 1350, "height": 820 },
    "normalBounds": { "x": 100, "y": 100, "width": 1350, "height": 820 } },
  "instance": {
    "instanceId": "123e4567-e89b-42d3-a456-426614174000",
    "catalogDigest": "aabbcc… (sha256, 64 hex)",
    "createdAt": "2026-12-07T10:00:00.000Z"
  },
  "stages": [ { "stage": "boot-start", "at": "2026-12-07T10:00:00.000Z" } ],
  "updatedAt": "2026-12-07T10:00:00.000Z"
}
```

- `instanceId`: UUID v4, new on every boot, never persisted across boots.
  A dead instance cannot be replayed as a live one.
- `catalogDigest`: SHA-256 of the canonical capability catalog
  (`desktop/desktop-instance.cjs`, `DESKTOP_CATALOG`). It changes whenever
  the claimed capability set changes.
- The file never carries a token, cookie, or credential — the recorder
  rejects any stage/detail key that looks like one, and the file is written
  atomically (temp + rename, mode 0600).

The Runtime 1.32.0 Desktop-health reader consumes this same file during the
existing authenticated Product heartbeat. It does not introduce a new action,
token, endpoint or window. It accepts only a fresh `updatedAt` snapshot and
extracts the allowlisted instance/session fields; stale or malformed data
becomes unknown without failing device heartbeat.

### `desktop-instance-ledger.jsonl` (same directory)

Append-only JSONL, one line per event:

| kind | when | detail |
|---|---|---|
| `instance-created` | boot | — |
| `host-bound` | Native host ready | `url`, `port`, `mode`, `pid` |
| `intelligence-consult` | Aura consult accepted / settled | `requestId`, `intent`, `state` (`accepted`/`completed`/`failed`), `outcome`, `durationMs`, `engineId`, `modelId` |
| `instance-ended` | shutdown | `reason` |

Each line carries `schema: ordax.desktop-instance-ledger/1`, `at`,
`instanceId`. Prompts and responses are never recorded — only ids,
outcome and duration, so a ledger line is a receipt anchor, not a
transcript. The file rotates once past 512 KiB (`.1` backup generation).
A write failure is logged, never thrown into the boot or the consult.

## The catalog (what the digest covers)

`desktop/desktop-instance.cjs` is the single owner. It claims only
capabilities with a versioned schema constant in this repo:

- `ordax.surface.status` — `ordax.desktop-surface-state/1`
- `ordax.surface.open` — `ordax.desktop-surface-command/1`
- `ordax.surface.project-links` — `ordax.desktop-project-links/1`
- `ordax.intelligence.respond` — `ordax.desktop-intelligence-request/1`
- `ordax.intelligence.snapshot` — `ordax.intelligence/1`
- `ordax.desktop.health` — `ordax.desktop-health/1`
- `ordax.desktop.instance` — `ordax.desktop-instance/1`

Files, the observation routes and Local AI are NOT in the digest: they
have no versioned schema in this repo (routes are paths, Files has no
schema, Local AI is OpenAI-compatible). The digest detects a change to
the claimed set; it does not certify the unclaimed surfaces. A cross-check
test (`tests/test_desktop_instance_catalog.mjs`) asserts the exported
schema ids still match their contract files.

## How the binding travels

1. Electron main creates the instance at boot (`desktop/main.cjs`) and
   publishes it in `desktop-health.json`.
2. `desktop/host.cjs` validates the binding (all three fields together or
   none — a half binding is a programming error) and passes it to the
   Native host child through the environment
   (`ORDAX_DESKTOP_INSTANCE_ID`, `ORDAX_DESKTOP_CATALOG_DIGEST`,
   `ORDAX_DESKTOP_INSTANCE_CREATED_AT`), the same way the per-launch
   tokens travel.
3. The Native host (`tools/windows-emulator/native-host.mjs`) reopens the
   ledger for that binding and hands a `recordLedgerEvent` callback to the
   Intelligence bridge. If the environment is absent or invalid (old
   build, emulator without an instance), the bridge works without a
   ledger — degraded, never broken.
4. The Intelligence bridge records `accepted` when a consult is accepted
   and `completed`/`failed` in `settle()`, the single choke point for all
   outcomes (200 completed, 503 failure, 504 timeout, dispose). The reply
   to the Runtime is itself the receipt
   (`{schema: ordax.desktop-intelligence-reply/1, requestId, outcome,
   response|error}`); the ledger line is the Desktop-side anchor for it,
   correlated by `requestId`.
5. The Runtime reads the fixed `%APPDATA%\OrdaX OS Desktop Dev\desktop-health.json`
   path, validates schema/freshness and forwards `instance_id` and
   `catalog_digest` with the Desktop session fields in the same authenticated
   heartbeat. It does not trust arbitrary paths or metadata supplied by MCP
   clients. The Platform's single canonical presence row is the SSOT for
   `ordax_targets`.

## What this is NOT

- Not authentication and not a grant. The instance id identifies a boot;
  it authorizes nothing. Grants still come from the Platform per client.
- Not a second Desktop catalog. The Runtime gateway owns the MCP tool
  catalog; this digest covers only what the Desktop itself implements.
  Device Agent 1.32.0 (`ordax-runtime` package 0.4.9) forwards
  `instanceId`/`catalogDigest` through the existing heartbeat. Platform PR
  #479 consolidated that identity with Desktop-session metadata and projects
  both in `ordax_targets`. These values are observations, never grants or
  authorization.

- Not a session. The instance dies with the process; the next boot is a
  new instance with a new id and the same digest (unless the catalog
  changed).

## Runtime and Platform status

- Device Agent minimum: `1.32.0` (`ordax-runtime` package `0.4.9`).
- The Runtime reader rejects stale/oversized/reparse-point snapshots and emits only the instance/session allowlist. Absence or invalid metadata is non-fatal to heartbeat.
- Platform PR #479 is merged and production deployed. It removed the duplicate PostgreSQL heartbeat overloads and restored the combined `ordax_targets` projection.
- The installed 1.31.0 agent remains compatible but does not publish these optional fields; the metadata appears after the 1.32.0 Runtime is released and installed.
