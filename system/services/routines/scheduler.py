#!/usr/bin/env python3
"""Owner routines scheduler: run-due, sem barreiras.

State lives in ``<state-dir>/routines/routines.json``::

    {"schema": "ordax.routines/1", "routines": [
      {"id": "backup-diario", "enabled": true,
       "intervalSeconds": 86400, "nextRunAt": 1765500000,
       "command": ["/bin/sh", "-c", "..."], "timeoutSeconds": 300}]}

``intervalSeconds: null`` is a one-shot: it runs once and disables itself.
The supervisor calls ``run-due`` about once a minute; a lock file keeps
overlapping calls from double-running, each command is bounded by its
timeout, output tails land in ``routines/history.jsonl`` (trimmed), and
the state file is rewritten atomically (0600) after every run so a power
cut never loses the schedule or replays a finished one-shot silently --
``lastRunAt``/``lastExitCode`` are recorded before ``nextRunAt`` moves.
No account, no grant, no catalog authority: the owner's file is the law.
Failure is named in the receipt, never faked as success. One malformed
routine never starves the others: it is quarantined (never run, named
in a ``routine-invalid:...`` receipt, raw entry preserved verbatim in
the file) while the valid routines keep their schedule.
"""
import argparse
import json
import os
import subprocess
import sys
import threading
import time

SCHEMA = "ordax.routines/1"
MAX_ROUTINES = 128
MAX_HISTORY_LINES = 200
OUTPUT_TAIL = 4096


class RoutineError(ValueError):
    pass


def _validate(routine):
    if not isinstance(routine, dict):
        raise RoutineError("routine-not-object")
    rid = routine.get("id")
    if not isinstance(rid, str) or not rid.strip() or len(rid) > 80 or "\0" in rid:
        raise RoutineError("routine-id-invalid")
    command = routine.get("command")
    if (not isinstance(command, list) or not command or len(command) > 64
            or any(not isinstance(part, str) or not part or "\0" in part for part in command)):
        raise RoutineError(f"routine-command-invalid:{rid}")
    interval = routine.get("intervalSeconds")
    if interval is not None and (not isinstance(interval, int) or isinstance(interval, bool)
                                 or interval < 60 or interval > 31_536_000):
        raise RoutineError(f"routine-interval-invalid:{rid}")
    next_run = routine.get("nextRunAt")
    if not isinstance(next_run, (int, float)) or isinstance(next_run, bool) or next_run < 0:
        raise RoutineError(f"routine-next-run-invalid:{rid}")
    timeout = routine.get("timeoutSeconds", 300)
    if not isinstance(timeout, int) or isinstance(timeout, bool) or timeout < 1 or timeout > 3600:
        raise RoutineError(f"routine-timeout-invalid:{rid}")
    # Preserve owner fields this schema does not know (name, notes):
    # validating must not silently strip them on the next save.
    preserved = {k: v for k, v in routine.items() if k not in {
        "id", "enabled", "intervalSeconds", "nextRunAt", "command",
        "timeoutSeconds", "lastRunAt", "lastExitCode"}}
    return {
        **preserved,
        "id": rid.strip(),
        "enabled": routine.get("enabled", True) is True,
        "intervalSeconds": interval,
        "nextRunAt": int(next_run),
        "command": list(command),
        "timeoutSeconds": timeout,
        "lastRunAt": routine.get("lastRunAt"),
        "lastExitCode": routine.get("lastExitCode"),
    }


def _load_payload(path):
    if not os.path.exists(path):
        return []
    with open(path, "r", encoding="utf-8") as handle:
        payload = json.load(handle)
    if not isinstance(payload, dict) or payload.get("schema") != SCHEMA:
        raise RoutineError("routines-schema-invalid")
    routines = payload.get("routines")
    if not isinstance(routines, list) or len(routines) > MAX_ROUTINES:
        raise RoutineError("routines-list-invalid")
    return routines


def load_routines(path):
    validated = [_validate(item) for item in _load_payload(path)]
    ids = [item["id"] for item in validated]
    if len(set(ids)) != len(ids):
        raise RoutineError("routine-id-duplicated")
    return validated


def load_entries(path):
    """Tolerant per-routine load for run-due.

    Structural problems (bad schema, corrupt JSON, duplicate ids among
    valid routines) still fail closed for the whole file. A single
    malformed routine, though, must not starve every other routine
    forever: it is quarantined -- never run, named in a receipt -- and
    its raw entry is preserved verbatim on every save so the owner can
    fix it instead of losing it silently.
    Returns a list of {"raw", "routine", "error"} entries in file order.
    """
    entries = []
    seen_ids = set()
    for raw in _load_payload(path):
        try:
            routine = _validate(raw)
        except RoutineError as exc:
            entries.append({"raw": raw, "routine": None, "error": str(exc)})
            continue
        if routine["id"] in seen_ids:
            raise RoutineError("routine-id-duplicated")
        seen_ids.add(routine["id"])
        entries.append({"raw": raw, "routine": routine, "error": None})
    return entries


def _entries_state(entries):
    return [entry["routine"] if entry["routine"] is not None else entry["raw"]
            for entry in entries]


def save_routines(path, routines):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    tmp = f"{path}.tmp.{os.getpid()}"
    with open(tmp, "w", encoding="utf-8") as handle:
        json.dump({"schema": SCHEMA, "routines": routines}, handle,
                  ensure_ascii=False, indent=1)
        handle.write("\n")
        handle.flush()
        os.fsync(handle.fileno())  # power-cut claim needs the flush
    os.chmod(tmp, 0o600)
    os.replace(tmp, path)


def _append_history(path, receipt, *, dedupe_consecutive=False):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    lines = []
    if os.path.exists(path):
        with open(path, "r", encoding="utf-8") as handle:
            lines = handle.read().splitlines()
    if dedupe_consecutive and lines:
        # A quarantined routine is reported on every run-due call; the
        # history names it once per episode, not once per minute. The
        # episode ends when that routine runs again (a run receipt for
        # the same id), which lets a later re-break be named anew.
        for line in reversed(lines):
            try:
                past = json.loads(line)
            except (ValueError, TypeError):
                continue
            if not isinstance(past, dict) or past.get("id") != receipt.get("id"):
                continue
            if "startedAt" in past:
                break
            if past.get("error") == receipt.get("error"):
                return
    lines.append(json.dumps(receipt, ensure_ascii=False))
    tmp = f"{path}.tmp.{os.getpid()}"
    with open(tmp, "w", encoding="utf-8") as handle:
        handle.write("\n".join(lines[-MAX_HISTORY_LINES:]) + "\n")
        handle.flush()
        os.fsync(handle.fileno())
    os.chmod(tmp, 0o600)
    os.replace(tmp, path)


def run_due(state_dir, *, now=None, runner=None):
    """Run every due routine once. Returns the list of receipts."""
    now = int(time.time()) if now is None else int(now)
    runner = runner or subprocess.run
    routines_dir = os.path.join(state_dir, "routines")
    path = os.path.join(routines_dir, "routines.json")
    if not os.path.exists(path):
        return []
    os.makedirs(routines_dir, exist_ok=True)
    lock_path = os.path.join(routines_dir, "run-due.lock")
    try:
        lock_fd = os.open(lock_path, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600)
    except FileExistsError:
        # A stale lock (crashed runner) must not silence routines forever,
        # but a live runner must never have its lock stolen: several
        # 3600s routines legitimately hold it past the stale window.
        # The heartbeat below keeps mtime fresh; pid liveness is the
        # second proof before stealing.
        try:
            stale = now - int(os.path.getmtime(lock_path)) > 3900
        except OSError:
            stale = False
        if stale:
            try:
                with open(lock_path, encoding="ascii") as handle:
                    owner_pid = int(handle.read().strip() or 0)
            except (OSError, ValueError):
                owner_pid = 0
            if owner_pid > 0:
                try:
                    os.kill(owner_pid, 0)
                    stale = False  # owner alive: not ours to steal
                except ProcessLookupError:
                    pass
                except PermissionError:
                    stale = False
        if not stale:
            return [{"id": None, "skipped": "already-running"}]
        os.unlink(lock_path)
        lock_fd = os.open(lock_path, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600)
    receipts = []
    heartbeat_stop = threading.Event()

    def _heartbeat():
        while not heartbeat_stop.wait(60):
            try:
                os.utime(lock_path, None)
            except OSError:
                return

    heartbeat = threading.Thread(target=_heartbeat, daemon=True)
    try:
        os.write(lock_fd, f"{os.getpid()}\n".encode())
        heartbeat.start()
        entries = load_entries(path)
        history_path = os.path.join(routines_dir, "history.jsonl")
        for entry in entries:
            if entry["routine"] is None:
                raw = entry["raw"]
                receipt = {
                    "id": raw.get("id") if isinstance(raw, dict) else None,
                    "error": f"routine-invalid:{entry['error']}",
                }
                _append_history(history_path, receipt, dedupe_consecutive=True)
                receipts.append(receipt)
                continue
            routine = entry["routine"]
            if not routine["enabled"] or routine["nextRunAt"] > now:
                continue
            receipt = {"id": routine["id"], "startedAt": now}
            try:
                completed = runner(
                    routine["command"], capture_output=True, text=True,
                    errors="replace",
                    timeout=routine["timeoutSeconds"], check=False)
                receipt["exitCode"] = completed.returncode
                receipt["stdoutTail"] = (completed.stdout or "")[-OUTPUT_TAIL:]
                receipt["stderrTail"] = (completed.stderr or "")[-OUTPUT_TAIL:]
            except subprocess.TimeoutExpired as exc:
                receipt["exitCode"] = None
                receipt["error"] = "timeout"
                for key, value in (("stdoutTail", exc.stdout),
                                   ("stderrTail", exc.stderr)):
                    if value:
                        receipt[key] = (value.decode("utf-8", "replace")
                                        if isinstance(value, bytes) else value)[-OUTPUT_TAIL:]
            except (OSError, UnicodeDecodeError) as exc:
                # A command printing non-UTF8 must not poison the loop:
                # before errors="replace" this raised out of run_due,
                # nextRunAt never moved, and every later routine starved
                # behind it every minute.
                receipt["exitCode"] = None
                receipt["error"] = f"spawn-failed:{getattr(exc, "errno", None) or exc.__class__.__name__}"
            routine["lastRunAt"] = now
            routine["lastExitCode"] = receipt["exitCode"]
            if routine["intervalSeconds"] is None:
                routine["enabled"] = False
            else:
                # Skip missed periods instead of bursting catch-up runs.
                # Arithmetic, not a loop: nextRunAt=0 with a 60s interval
                # is ~29M iterations of pure hang.
                interval = routine["intervalSeconds"]
                missed = (now - routine["nextRunAt"]) // interval + 1
                routine["nextRunAt"] += missed * interval
            save_routines(path, _entries_state(entries))
            _append_history(history_path, receipt)
            receipts.append(receipt)
        return receipts
    finally:
        heartbeat_stop.set()
        os.close(lock_fd)
        try:
            os.unlink(lock_path)
        except OSError:
            pass


def main(argv=None):
    parser = argparse.ArgumentParser(prog="ordax-routines")
    sub = parser.add_subparsers(dest="action", required=True)
    run = sub.add_parser("run-due")
    run.add_argument("--state-dir", required=True)
    run.add_argument("--now", type=int, default=None)
    listing = sub.add_parser("list")
    listing.add_argument("--state-dir", required=True)
    args = parser.parse_args(argv)
    try:
        if args.action == "run-due":
            receipts = run_due(args.state_dir, now=args.now)
            print(json.dumps({"schema": "ordax.routines-run/1", "ran": receipts},
                             ensure_ascii=False))
        else:
            path = os.path.join(args.state_dir, "routines", "routines.json")
            print(json.dumps({"schema": SCHEMA, "routines": load_routines(path)},
                             ensure_ascii=False))
    except (RoutineError, OSError, json.JSONDecodeError) as exc:
        print(json.dumps({"schema": "ordax.routines-run/1", "ran": [],
                          "error": str(exc)}), file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
