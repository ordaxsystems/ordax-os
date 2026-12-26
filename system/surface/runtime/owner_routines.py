"""Owner routines/automation: simple JSON in state, no gates.

Routine: {id, name, enabled, time:"HH:MM", days:[0-6 Mon..Sun]|null,
action:{type:"speak"|"command"|"backup"|"update-check", text?, command?}}
run_due executes each routine at most once per day (last_run_date in the
same JSON) and appends a receipt to the audit history
(ordax/routines-history.jsonl, trimmed to MAX_HISTORY_LINES, readable
back through history() -- last_result alone is overwritten by the next
run and dies with the routine on delete, so it is not an audit trail).
It runs with a catch-up window: a routine is due from its scheduled
minute until CATCH_UP_MINUTES later the same day (sleep, restart, a busy
host or a stretched supervisor poll must not silently drop it). Two
triggers poll it: the host background thread (no screen open) and the
supervisor CLI below through the runtime chroot. The day marker is
claimed and persisted *before* the action runs, so a crash mid-action
never replays it; a module lock keeps concurrent in-process polls
(thread + manual button) from double-running and a lock file keeps the
supervisor CLI and the host from double-running across processes.
Owner-direct: command runs as owner shell. A corrupt routines file is
never overwritten by upsert/delete.

Catch-up is measured from the occurrence's real datetime, so the
window crosses midnight (a 23:50 routine whose machine wakes at 00:20
still fires, marked with the occurrence's date, and the weekday filter
names the occurrence's day). A stored routine whose schedule fields
are malformed never runs and never crashes the poll: it is named in
the result's ``skipped`` list as routine-schedule-invalid. Each
routine is re-read and revalidated at its own turn (the owner may
delete, disable or reschedule it while an earlier routine runs), and
every effective execution appends one receipt to the audit history
(ordax/routines-history.jsonl, see history()).

Command contract: the command runs in its own process group and
run_due owns its whole lifecycle -- a timeout terminates the group
(SIGTERM, then SIGKILL after a grace period), never just the shell,
so a timed-out routine leaves no orphaned grandchildren. The result
carries the tails of both stdout and stderr.
"""
from __future__ import annotations
import json, os, re, signal, subprocess, sys, tempfile, threading, time
from datetime import datetime, timedelta
from pathlib import Path

CATCH_UP_MINUTES = 180
MAX_ROUTINES = 128
HISTORY_SCHEMA = "ordax.owner-routines-history/1"
MAX_HISTORY_LINES = 200
COMMAND_TIMEOUT_SECONDS = 300
# The supervisor CLI is the fallback runner: the host thread polls every
# 30s inside the audio session, so it gets the first minutes of every
# occurrence and the CLI only claims what the host left behind.
SUPERVISOR_GRACE_SECONDS = 120
_COMMAND_KILL_GRACE_SECONDS = 5
_OUTPUT_TAIL = 1000
_TIME_RE = re.compile(r"^([01]\d|2[0-3]):([0-5]\d)$")
_RUN_LOCK = threading.Lock()

def _file(state_root):
    return Path(state_root) / "ordax" / "routines.json"

def load(state_root):
    f = _file(state_root)
    if not f.is_file():
        return {"schema": "ordax.owner-routines/1", "routines": []}
    try:
        data = json.loads(f.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return {"schema": "ordax.owner-routines/1", "routines": [], "reason": "routines-file-invalid"}
    if not isinstance(data, dict) or not isinstance(data.get("routines"), list):
        return {"schema": "ordax.owner-routines/1", "routines": [], "reason": "routines-file-invalid"}
    # Sanitize entries at the store boundary: every consumer below assumes
    # dict entries with a usable id (r.get("id"), routine["id"]), so one
    # malformed stored entry (hand edit, partial write, older writer) used
    # to brick upsert/delete/run_due with an unnamed AttributeError.
    # Keep dicts with a non-empty string id, first occurrence per id;
    # dropped entries are counted and named, never silently vanished.
    kept, seen, dropped = [], set(), 0
    for entry in data["routines"]:
        rid = entry.get("id") if isinstance(entry, dict) else None
        if not isinstance(rid, str) or not rid.strip() or rid in seen:
            dropped += 1
            continue
        seen.add(rid)
        kept.append(entry)
    data["routines"] = kept
    if dropped:
        data["reason"] = "routines-entries-invalid"
        data["droppedEntries"] = dropped
    return data

def _invalid(state_root):
    if load(state_root).get("reason") != "routines-file-invalid":
        return False
    # Preserve the corrupt bytes next to the original for manual
    # recovery before any caller refuses the write by name.
    f = _file(state_root)
    backup = f.with_name(f.name + ".corrupt")
    try:
        if f.is_file() and not backup.exists():
            backup.write_bytes(f.read_bytes())
    except OSError:
        pass
    return True


def save(state_root, data):
    f = _file(state_root); f.parent.mkdir(parents=True, exist_ok=True)
    # droppedEntries/reason are load-time bookkeeping for the caller, not
    # store state: never persist them, or a cleaned file would report the
    # drop forever.
    data = {k: v for k, v in data.items() if k != "droppedEntries"
            and not (k == "reason" and v == "routines-entries-invalid")}
    fd, tmp = tempfile.mkstemp(dir=str(f.parent), prefix=".routines-")
    with os.fdopen(fd, "w", encoding="utf-8") as h:
        json.dump(data, h, ensure_ascii=False, indent=2)
        h.flush(); os.fsync(h.fileno())
    os.chmod(tmp, 0o600); os.replace(tmp, f)
    return data

def _validate(routine):
    """Return (clean_routine, None) or (None, reason)."""
    if not isinstance(routine, dict):
        return None, "routine-not-object"
    rid = routine.get("id")
    if not isinstance(rid, str) or not rid.strip() or len(rid) > 80 or "\0" in rid:
        return None, "routine-id-required"
    action = routine.get("action") or {}
    if not isinstance(action, dict) or action.get("type") not in {"speak", "command", "backup", "update-check"}:
        return None, "routine-action-invalid"
    if action["type"] == "speak" and not str(action.get("text") or "").strip():
        return None, "routine-text-required"
    if action["type"] == "command" and not str(action.get("command") or "").strip():
        return None, "routine-command-required"
    time_value = routine.get("time")
    if not isinstance(time_value, str) or not _TIME_RE.match(time_value):
        return None, "routine-time-invalid"
    days = routine.get("days")
    if days is not None:
        if (not isinstance(days, list) or not days
                or any(not isinstance(d, int) or isinstance(d, bool) or d < 0 or d > 6 for d in days)):
            return None, "routine-days-invalid"
        days = sorted(set(days))
    name = routine.get("name")
    clean = {
        "id": rid.strip(),
        "name": name.strip()[:120] if isinstance(name, str) else rid.strip(),
        "enabled": routine.get("enabled", True) is True,
        "time": time_value,
        "days": days,
        "action": {k: action[k] for k in ("type", "text", "command") if k in action},
    }
    return clean, None

# Execution state is written only by run_due. An edit/toggle upsert echoes
# the record as it was rendered (or omits these fields entirely), so it
# must never regress what the host has already recorded: the stored pair
# wins whenever it is not older than the caller's echo. Two exceptions
# keep the marker honest: a brand-new routine has no stored state to
# protect, so an echoed marker is a spoof and is dropped; and a changed
# schedule re-arms the routine for its new time.
_EXECUTION_FIELDS = ("last_run_date", "last_result")

def _preserve_execution_state(existing, routine):
    merged = dict(routine)
    if not existing:
        for field in _EXECUTION_FIELDS:
            merged.pop(field, None)
        return merged
    if existing.get("time") != routine.get("time") \
            or existing.get("days") != routine.get("days"):
        for field in _EXECUTION_FIELDS:
            merged.pop(field, None)
        return merged
    stored_date = existing.get("last_run_date")
    if not isinstance(stored_date, str) or not stored_date:
        return merged
    echoed_date = routine.get("last_run_date")
    if isinstance(echoed_date, str) and echoed_date > stored_date:
        return merged
    for field in _EXECUTION_FIELDS:
        if field in existing:
            merged[field] = existing[field]
        else:
            merged.pop(field, None)
    return merged

def upsert(state_root, routine):
    clean, reason = _validate(routine)
    if clean is None:
        return {"ok": False, "reason": reason}
    with _RUN_LOCK:
        if _invalid(state_root):
            # load() reports [] for a corrupt file; saving over it would
            # silently destroy every routine the owner had.
            return {"ok": False, "reason": "routines-file-invalid"}
        data = load(state_root)
        existing = next((r for r in data["routines"] if r.get("id") == clean["id"]), None)
        if existing is None and len(data["routines"]) >= MAX_ROUTINES:
            return {"ok": False, "reason": "routines-limit"}
        # The validator strips execution state from the clean record;
        # re-attach the caller's echo so _preserve_execution_state can
        # arbitrate it against the stored pair.
        candidate = dict(clean)
        for field in _EXECUTION_FIELDS:
            if isinstance(routine, dict) and field in routine:
                candidate[field] = routine[field]
        clean = _preserve_execution_state(existing, candidate)
        # Replace in place: editing a routine must not move it to the
        # end of the owner's ordered list.
        if existing is not None:
            idx = next(i for i, r in enumerate(data["routines"]) if r.get("id") == clean["id"])
            data["routines"][idx] = clean
        else:
            data["routines"] = data["routines"] + [clean]
        save(state_root, data)
    return {"ok": True, "routines": data["routines"]}

def delete(state_root, routine_id):
    with _RUN_LOCK:
        if _invalid(state_root):
            return {"ok": False, "reason": "routines-file-invalid", "deleted": 0}
        data = load(state_root)
        before = len(data["routines"])
        data["routines"] = [r for r in data["routines"] if r.get("id") != routine_id]
        save(state_root, data)
    return {"ok": True, "deleted": before - len(data["routines"])}

def _history_file(state_root):
    return Path(state_root) / "ordax" / "routines-history.jsonl"

def _append_history(state_root, receipt):
    f = _history_file(state_root)
    f.parent.mkdir(parents=True, exist_ok=True)
    lines = []
    if f.is_file():
        lines = [ln for ln in f.read_text(encoding="utf-8").splitlines() if ln.strip()]
    lines.append(json.dumps(receipt, ensure_ascii=False))
    lines = lines[-MAX_HISTORY_LINES:]
    fd, tmp = tempfile.mkstemp(dir=str(f.parent), prefix=".routines-history-")
    with os.fdopen(fd, "w", encoding="utf-8") as h:
        h.write("\n".join(lines) + "\n")
    os.chmod(tmp, 0o600); os.replace(tmp, f)

def history(state_root, limit=None, routine_id=None):
    """Read back the receipts run_due appended to the audit history.

    Entries come back oldest-first, optionally filtered to one routine;
    ``limit`` keeps only the most recent entries (default and ceiling:
    MAX_HISTORY_LINES, all the writer ever keeps). A line that does not
    parse as a receipt object -- a hand edit, a torn copy -- is skipped
    and counted in ``corruptLines`` instead of making the whole audit
    unreadable; a missing history file is an empty history. Receipts
    belong to the history file, not to the routine record, so deleting
    a routine never erases the evidence that it ran.
    """
    if limit is None:
        limit = MAX_HISTORY_LINES
    if not isinstance(limit, int) or isinstance(limit, bool) or limit < 1:
        return {"ok": False, "reason": "history-limit-invalid"}
    limit = min(limit, MAX_HISTORY_LINES)
    entries = []
    corrupt = 0
    f = _history_file(state_root)
    if f.is_file():
        for line in f.read_text(encoding="utf-8").splitlines():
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

def _schedule_invalid(routine):
    """True when the stored schedule fields cannot ever match a real day.

    The store is plain JSON the owner (or an older writer) can edit by
    hand, so types are not guaranteed: a ``days`` string/int used to make
    ``_due`` raise TypeError outside run_due's per-routine guard, taking
    every other routine down with it on every poll. Malformed means
    never due -- and run_due names the entry instead of crashing.
    """
    time_value = routine.get("time")
    if not isinstance(time_value, str) or not _TIME_RE.match(time_value):
        return True
    days = routine.get("days")
    if days is None:
        return False
    return (not isinstance(days, list) or not days
            or any(not isinstance(d, int) or isinstance(d, bool)
                   or d < 0 or d > 6 for d in days))

def _due_occurrence(routine, now):
    """The scheduled occurrence that is due at ``now``, or None.

    The catch-up window is measured from the occurrence's real datetime,
    not from minutes inside ``now``'s calendar day: a 23:50 routine whose
    machine wakes at 00:20 is 30 minutes late, not a day early, and the
    ``days`` filter names the occurrence's weekday (Monday 23:50 is a
    Monday routine even when it fires on Tuesday). The day marker belongs
    to the occurrence too: claiming yesterday's occurrence must not mark
    today as run, or today's own occurrence would be suppressed. A
    malformed schedule (_schedule_invalid) is never due.
    """
    if not routine.get("enabled", True):
        return None
    if _schedule_invalid(routine):
        return None
    match = _TIME_RE.match(routine.get("time") or "")
    days = routine.get("days")
    last_run = routine.get("last_run_date")
    for days_ago in (0, 1):
        day = (now - timedelta(days=days_ago)).date()
        if days is not None and day.weekday() not in days:
            continue
        if last_run == day.strftime("%Y-%m-%d"):
            continue
        occurrence = datetime(day.year, day.month, day.day,
                              int(match.group(1)), int(match.group(2)),
                              tzinfo=now.tzinfo)
        if timedelta(0) <= now - occurrence <= timedelta(minutes=CATCH_UP_MINUTES):
            return occurrence
    return None

def _due(routine, now):
    return _due_occurrence(routine, now) is not None

def _process_group_alive(pgid):
    try:
        os.killpg(pgid, 0)
        return True
    except ProcessLookupError:
        return False
    except PermissionError:
        return True  # exists but not ours to signal; treat as alive

def _kill_process_group(proc):
    """Terminate proc's whole group: SIGTERM, grace, then SIGKILL.

    The command was started in its own session, so its pid is the group
    id and every child it spawned (that did not setsid itself) is in the
    group. Signalling only the shell would leave those children running
    as orphans after run_due already reported the routine timed out.
    The group -- not the leader -- decides when we are done: a member
    that ignores SIGTERM outlives the shell and keeps the output pipes
    open, so the grace watch is on the group's existence.
    """
    for sig in (signal.SIGTERM, signal.SIGKILL):
        try:
            os.killpg(proc.pid, sig)
        except (ProcessLookupError, PermissionError):
            return
        deadline = time.monotonic() + _COMMAND_KILL_GRACE_SECONDS
        while time.monotonic() < deadline:
            proc.poll()  # reap the leader so its zombie leaves the group
            if not _process_group_alive(proc.pid):
                return
            time.sleep(0.05)

def _run_command(command, timeout=COMMAND_TIMEOUT_SECONDS):
    proc = subprocess.Popen(["/bin/sh", "-c", command],
                            stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                            text=True, errors="replace", start_new_session=True)
    try:
        stdout, stderr = proc.communicate(timeout=timeout)
    except subprocess.TimeoutExpired:
        _kill_process_group(proc)
        stdout, stderr = proc.communicate()
        return {"ok": False, "reason": "routine-command-timeout",
                "timeoutSeconds": timeout,
                "stdout": (stdout or "")[-_OUTPUT_TAIL:],
                "stderr": (stderr or "")[-_OUTPUT_TAIL:]}
    return {"ok": proc.returncode == 0, "exit": proc.returncode,
            "stdout": (stdout or "")[-_OUTPUT_TAIL:],
            "stderr": (stderr or "")[-_OUTPUT_TAIL:]}

def _trigger_identity(routine):
    """What makes a stored routine the one a pass decided to fire:
    its schedule (time + days) and the action it would execute."""
    return (routine.get("time"), routine.get("days"), routine.get("action"))


def _revalidate(routine, state_root, occurrence_date):
    """Re-read a due routine at its own turn. Returns (fresh, None) when
    the stored routine is still the one the pass snapshotted, or
    (None, reason) when the owner's newer word must win instead."""
    fresh = next((r for r in load(state_root)["routines"]
                  if isinstance(r, dict) and r.get("id") == routine.get("id")), None)
    if fresh is None:
        return None, "routine-removed-before-run"
    if not fresh.get("enabled", True):
        return None, "routine-disabled-before-run"
    if fresh.get("last_run_date") == occurrence_date:
        return None, "routine-already-run-today"
    if _trigger_identity(fresh) != _trigger_identity(routine):
        return None, "routine-changed-before-run"
    return fresh, None

def run_due(state_root, now=None, speak_fn=None, backup_fn=None,
            command_timeout=COMMAND_TIMEOUT_SECONDS, min_late_seconds=0):
    now = now or datetime.now()
    # One runner at a time across processes: the supervisor CLI and the
    # host thread/button can overlap and would double-run commands /
    # lose each other's last_run_date (the module lock alone cannot
    # stop the CLI, a separate process).
    lock_path = _file(state_root).parent / "routines-run.lock"
    lock_path.parent.mkdir(parents=True, exist_ok=True)
    try:
        lock_fd = os.open(lock_path, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600)
    except FileExistsError:
        try:
            stale = time.time() - lock_path.stat().st_mtime > 3900
        except OSError:
            stale = False
        if not stale:
            return {"ok": True, "ran": [], "skipped": "already-running"}
        lock_path.unlink(missing_ok=True)
        lock_fd = os.open(lock_path, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600)
    try:
        os.write(lock_fd, f"{os.getpid()}\n".encode())
        return _run_due_locked(state_root, now, speak_fn, backup_fn,
                               command_timeout, min_late_seconds)
    finally:
        os.close(lock_fd)
        lock_path.unlink(missing_ok=True)


def _run_due_locked(state_root, now, speak_fn, backup_fn, command_timeout,
                    min_late_seconds=0):
    # Per-routine flow over a snapshot: revalidate at the routine's own
    # turn (the owner may have deleted/disabled/rescheduled it while an
    # earlier routine ran), claim its occurrence marker and persist
    # *before* its action runs (at-most-once on crash), execute outside
    # the module lock so upsert/delete never wait on a long command,
    # then record the result into freshly loaded state -- never by
    # saving this pass's stale snapshot back (that would resurrect a
    # routine deleted mid-pass and clobber edits made mid-pass) -- and
    # append exactly one history receipt per effective execution.
    with _RUN_LOCK:
        snapshot = load(state_root)["routines"]
    results, skipped = [], []
    for routine in snapshot:
        if not isinstance(routine, dict):
            continue
        if routine.get("enabled", True) and _schedule_invalid(routine):
            # Enabled but un-runnable: name it on every poll until fixed;
            # it is never executed and never marked as run.
            skipped.append({"id": routine.get("id"),
                            "reason": "routine-schedule-invalid"})
            continue
        occurrence = _due_occurrence(routine, now)
        if occurrence is None:
            continue
        if now - occurrence < timedelta(seconds=min_late_seconds):
            continue  # left unclaimed for the primary runner
        occurrence_date = occurrence.strftime("%Y-%m-%d")
        fresh, reason = _revalidate(routine, state_root, occurrence_date)
        if fresh is None:
            skipped.append({"id": routine.get("id"), "reason": reason})
            continue
        routine = fresh
        with _RUN_LOCK:
            if _invalid(state_root):
                continue
            data = load(state_root)
            claimed = False
            for stored in data["routines"]:
                if stored.get("id") == routine["id"]:
                    stored["last_run_date"] = occurrence_date
                    claimed = True
            if not claimed:
                continue
            save(state_root, data)
        action = routine.get("action") or {}
        try:
            if action.get("type") == "speak":
                result = speak_fn(state_root, action.get("text", "")) if speak_fn else {"ok": False, "reason": "speak-unavailable"}
            elif action.get("type") == "command":
                result = _run_command(action.get("command", ""),
                                      timeout=command_timeout)
            elif action.get("type") == "backup":
                result = backup_fn(state_root) if backup_fn else {"ok": False, "reason": "backup-unavailable"}
            else:
                result = {"ok": True, "note": "update-check handled by supervisor watcher"}
        except Exception as exc:  # routine failure never breaks the loop
            result = {"ok": False, "reason": f"{type(exc).__name__}:{exc}"[:200]}
        with _RUN_LOCK:
            if not _invalid(state_root):
                data = load(state_root)
                for stored in data["routines"]:
                    if stored.get("id") == routine["id"]:
                        stored["last_result"] = result
                save(state_root, data)
        try:
            _append_history(state_root, {
                "id": routine["id"],
                "at": now.isoformat(timespec="seconds"),
                "date": occurrence_date,
                "action": action.get("type"),
                "result": result,
            })
        except Exception:
            pass  # audit append never breaks execution; last_result still records it
        results.append({"id": routine["id"], "result": result})
    out = {"ok": True, "ran": results}
    if skipped:
        out["skipped"] = skipped
    return out


def _backup(state_root):
    """Same archive the host thread writes; imported only when it runs."""
    from owner_state_backup import export_owner_state, suggested_backup_name
    destination = Path(state_root) / "ordax" / "backups" / suggested_backup_name()
    destination.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
    return export_owner_state(Path(state_root), destination, overwrite=True)


def main(argv=None):
    """Supervisor entry: run-due --state-root <state> (chroot path)."""
    argv = list(sys.argv[1:] if argv is None else argv)
    if len(argv) != 3 or argv[0] != "run-due" or argv[1] != "--state-root":
        print(json.dumps({"ok": False, "reason": "usage: run-due --state-root <dir>"}),
              file=sys.stderr)
        return 2
    state_root = argv[2]
    try:
        from owner_voice import speak as voice_speak
    except ImportError:
        voice_speak = None
    print(json.dumps(run_due(state_root, speak_fn=voice_speak, backup_fn=_backup,
                             min_late_seconds=SUPERVISOR_GRACE_SECONDS),
                     ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
