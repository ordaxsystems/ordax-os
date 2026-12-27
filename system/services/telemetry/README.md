# OrdaX operational telemetry relay

This service is observability-only. It must never become a remote-control path.

The Native host reads `relay.json`, creates one anonymous persistent device id under
`/var/lib/ordax/telemetry-device-id`, and sends a bounded heartbeat to the configured
HTTPS Edge Function. The heartbeat may contain only operational runtime state such as
the checked-out SHA, update/apply state, health acknowledgement, boot id and the last
bounded rescue generation/action.

The Supabase publishable key in `relay.json` is intentionally public and is not
treated as a device secret. Database tables remain inaccessible to anon/authenticated
roles. The Edge Function validates the payload and uses its own server-side secret to
call the internal ingestion RPC.

Telemetry failure is fail-soft: it cannot prevent Surface boot, local HTTP, update
rollback, Files, Account, power actions or the independent Git rescue channel.

A second host-base telemetry agent is installed under `/state/ordax/telemetry/`.
It starts before the graphical runtime and, once that runtime is mounted, reports a separate `:base` device row
using the same anonymous persistent device identity. That row exists specifically so
checkout/update state remains observable even when Cage, Barkery or the Native HTTP
host never reaches readiness (the runtime itself must still mount). The base agent is observation-only and has no process,
Git-reset, power or rescue-control operations.

The static host base has no TLS client, so the base agent posts with the `curl` of the
verified graphical runtime (chroot), with certificate validation on and HTTPS only.
Until that runtime is mounted, `last-result` is `no-tls-client` and the agent looks
again within 30 seconds; a failed post is `offline` and an accepted one is `ok`.

The updater also emits a bounded transaction context: target SHA, phase,
attempt id and last diagnostic. The relay stores the latest state in
`ordax_os.device_state` and records changes in `ordax_os.device_events`.
The host-base heartbeat forwards the updater's `checkedAt` value as
`supervisorCheckedAt` and also reports the filesystem mtime of the updater state as
`supervisorStateEpoch`. The mtime is the robust liveness signal: the supervisor
rewrites that state file as it checks for updates, while the base telemetry process
has an independent lifetime. A fresh relay `last_seen_at` paired with a stale
`supervisorStateEpoch` therefore identifies a stalled supervisor without adding a
second supervisor timer or control path.

Heartbeat repetition does not create journal rows; only meaningful operational
transitions do. This history is observational and never authorizes an action.

Repository identity and rendered-runtime identity are deliberately separate.
`sourceSha` is the checked-out Git HEAD, while `runtimeSurfaceSha` is the last
commit whose runtime-affecting Surface activation completed successfully.
Documentation-only or otherwise runtime-neutral updates may advance `sourceSha`
without changing `runtimeSurfaceSha`. Remote UI-staleness detection must compare
`surfaceSourceSha` against `runtimeSurfaceSha`, not blindly against Git HEAD.

Control remains separate:

- normal product/update path: Git `main`;
- bounded recovery control: Git `ordax-rescue`;
- observation only: Supabase telemetry relay.

The relay configuration is a replaceable file so the temporary Supabase project can
be migrated later without changing the telemetry contract or device identity.
