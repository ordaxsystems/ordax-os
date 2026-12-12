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
timeout, output tails land in ``routines/history.jsonl`` (trimmed and
readable back through ``read_history`` / the ``history`` CLI action --
a receipt nobody can read is not an audit trail), and
the state file is rewritten atomically (0600) after every run so a power
cut never loses the schedule or replays a finished one-shot silently --
``lastRunAt``/``lastExitCode`` are recorded before ``nextRunAt`` moves.
No account, no grant, no catalog authority: the owner's file is the law.
Failure is named in the receipt, never faked as success. One malformed
routine never starves the others: it is quarantined (never run, named
in a ``routine-invalid:...`` receipt, raw entry preserved verbatim in
the file) while the valid routines keep their schedule. A routine that
fails ``MAX_CONSECUTIVE_FAILURES`` runs in a row is quarantined: it is
disabled with ``quarantined`` set in its state, the tripping receipt
names the quarantine, and it stays off until the owner re-enables it in
the file (a re-enabled routine gets one probationary run: success
clears the counter and the flag, another failure re-quarantines it).

Commands run in their own process group: a timeout terminates the whole
group (SIGTERM, a grace watched by the group's existence, then SIGKILL),
so no grandchild survives a routine that was reported as timed out, and
the partial stdout/stderr captured up to the kill is kept in the receipt
next to ``timeoutSeconds``. Command output is decoded as UTF-8 with
replacement, so bytes in another encoding can never crash ``run_due``
and poison the schedule for every following routine.
"""
import argparse
import json
import os
import signal
import subprocess
import sys
import threading
import time

SCHEMA = "ordax.routines/1"
HISTORY_SCHEMA = "ordax.routines-history/1"
MAX_ROUTINES = 128
MAX_HISTORY_LINES = 200
MAX_CONSECUTIVE_FAILURES = 5
OUTPUT_TAIL = 4096
KILL_GRACE_SECONDS = 5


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
    failures = routine.get("consecutiveFailures", 0)
    if not isinstance(failures, int) or isinstance(failures, bool) or failures < 0:
        raise RoutineError(f"routine-failures-invalid:{rid}")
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
        "consecutiveFailures": failures,
        "quarantined": routine.get("quarantined", False) is True,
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


def read_history(state_dir, *, limit=None, routine_id=None):
    """Read back the receipts ``run_due`` appended to ``history.jsonl``.

    Entries come back oldest-first, optionally filtered to one routine;
    ``limit`` keeps only the most recent entries (default and ceiling:
    ``MAX_HISTORY_LINES``, all the writer ever keeps). A line that does
    not parse as a receipt object -- a hand edit, a torn copy -- is
    skipped and counted in ``corruptLines`` instead of making the whole
    audit unreadable; a missing history file is an empty history.
    """
    if limit is None:
        limit = MAX_HISTORY_LINES
    if not isinstance(limit, int) or isinstance(limit, bool) or limit < 1:
        raise RoutineError("history-limit-invalid")
    limit = min(limit, MAX_HISTORY_LINES)
    path = os.path.join(state_dir, "routines", "history.jsonl")
    entries = []
    corrupt = 0
    if os.path.exists(path):
        with open(path, "r", encoding="utf-8") as handle:
            for line in handle:
                line = line.strip()
                if not line:
                    continue
                try:
                    receipt = json.loads(line)
                except json.JSONDecodeError:
                    corrupt += 1
                    continue
                if not isinstance(receipt, dict):
                    corrupt += 1
                    continue
                if routine_id is not None and receipt.get("id") != routine_id:
                    continue
                entries.append(receipt)
    return {"schema": HISTORY_SCHEMA, "entries": entries[-limit:],
            "corruptLines": corrupt}


def _group_alive(pgid):
    try:
        os.killpg(pgid, 0)
    except ProcessLookupError:
        return False
    except PermissionError:
        return True
    return True


def _kill_process_group(proc):
    """Terminate proc's whole group: SIGTERM, grace, then SIGKILL.

    The grace is watched by the group's existence, not by the leader's
    exit: a member that ignores SIGTERM outlives the leader and would
    hold the output pipes (and keep running, invisible) otherwise.
    """
    try:
        pgid = os.getpgid(proc.pid)
    except OSError:
        pgid = proc.pid
    try:
        os.killpg(pgid, signal.SIGTERM)
    except OSError:
        pass
    deadline = time.monotonic() + KILL_GRACE_SECONDS
    while time.monotonic() < deadline:
        proc.poll()  # reap the leader: its zombie would hold the group open
        if not _group_alive(pgid):
            break
        time.sleep(0.05)
    if _group_alive(pgid):
        try:
            os.killpg(pgid, signal.SIGKILL)
        except OSError:
            pass


def _run_command(command, *, timeout=None, **_ignored):
    """Default routine runner: own process group, bounded, group-killed.

    Mirrors the ``subprocess.run(..., capture_output=True, text=True,
    check=False)`` call shape the scheduler always used, but the timeout
    ends the whole process group instead of only the direct child, the
    partial output rides the ``TimeoutExpired`` instead of being lost,
    and undecodable bytes are replaced instead of raising.
    """
    proc = subprocess.Popen(
        command, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
        text=True, errors="replace", start_new_session=True)
    try:
        stdout, stderr = proc.communicate(timeout=timeout)
    except subprocess.TimeoutExpired:
        _kill_process_group(proc)
        try:
            stdout, stderr = proc.communicate(timeout=10)
        except subprocess.TimeoutExpired:
            stdout, stderr = "", ""
        raise subprocess.TimeoutExpired(
            command, timeout, output=stdout, stderr=stderr)
    return subprocess.CompletedProcess(command, proc.returncode, stdout, stderr)


def _output_tail(value):
    if value is None:
        return ""
    if isinstance(value, bytes):
        value = value.decode("utf-8", "replace")
    return value[-OUTPUT_TAIL:]


def run_due(state_dir, *, now=None, runner=None):
    """Run every due routine once. Returns the list of receipts."""
    now = int(time.time()) if now is None else int(now)
    runner = runner or _run_command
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
                receipt["timeoutSeconds"] = routine["timeoutSeconds"]
                receipt["stdoutTail"] = _output_tail(exc.output)
                receipt["stderrTail"] = _output_tail(exc.stderr)
            except (OSError, UnicodeDecodeError) as exc:
                # A command printing non-UTF8 must not poison the loop:
                # before errors="replace" this raised out of run_due,
                # nextRunAt never moved, and every later routine starved
                # behind it every minute.
                receipt["exitCode"] = None
                receipt["error"] = f"spawn-failed:{getattr(exc, "errno", None) or exc.__class__.__name__}"
            routine["lastRunAt"] = now
            routine["lastExitCode"] = receipt["exitCode"]
            if receipt["exitCode"] == 0:
                routine["consecutiveFailures"] = 0
                routine["quarantined"] = False
            else:
                # Exit != 0, timeout and spawn failure all count: a
                # routine that can never succeed must not run (and
                # flood the trimmed history) at every interval forever.
                routine["consecutiveFailures"] += 1
                if routine["consecutiveFailures"] >= MAX_CONSECUTIVE_FAILURES:
                    routine["quarantined"] = True
                    routine["enabled"] = False
                    receipt["quarantined"] = "consecutive-failures"
            receipt["consecutiveFailures"] = routine["consecutiveFailures"]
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
    history = sub.add_parser("history")
    history.add_argument("--state-dir", required=True)
    history.add_argument("--limit", type=int, default=None)
    history.add_argument("--routine", default=None)
    args = parser.parse_args(argv)
    try:
        if args.action == "run-due":
            receipts = run_due(args.state_dir, now=args.now)
            print(json.dumps({"schema": "ordax.routines-run/1", "ran": receipts},
                             ensure_ascii=False))
        elif args.action == "history":
            print(json.dumps(read_history(args.state_dir, limit=args.limit,
                                          routine_id=args.routine),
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
