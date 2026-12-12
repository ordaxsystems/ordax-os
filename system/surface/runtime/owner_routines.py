"""Owner routines/automation: simple JSON in state, no gates.

Routine: {id, name, enabled, time:"HH:MM", days:[0-6 Mon..Sun]|null,
action:{type:"speak"|"command"|"backup"|"update-check", text?, command?}}
run_due executes each routine at most once per day (last_run_date in the
same JSON), with a catch-up window: a routine is due from its scheduled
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
"""
from __future__ import annotations
import json, os, re, subprocess, sys, tempfile, threading, time
from datetime import datetime
from pathlib import Path

CATCH_UP_MINUTES = 180
MAX_ROUTINES = 128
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
        # Day marker/result belong to the stored routine, never to the
        # caller's payload; rescheduling re-arms for the new time.
        if existing is not None and existing.get("time") == clean["time"] \
                and existing.get("days") == clean["days"]:
            for key in ("last_run_date", "last_result"):
                if key in existing:
                    clean[key] = existing[key]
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

def _due(routine, now):
    if not routine.get("enabled", True):
        return False
    match = _TIME_RE.match(str(routine.get("time") or ""))
    if not match:
        return False
    days = routine.get("days")
    if days is not None and now.weekday() not in days:
        return False
    if routine.get("last_run_date") == now.strftime("%Y-%m-%d"):
        return False
    scheduled = int(match.group(1)) * 60 + int(match.group(2))
    current = now.hour * 60 + now.minute
    return 0 <= current - scheduled <= CATCH_UP_MINUTES

def run_due(state_root, now=None, speak_fn=None, backup_fn=None):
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
        return _run_due_locked(state_root, now, speak_fn, backup_fn)
    finally:
        os.close(lock_fd)
        lock_path.unlink(missing_ok=True)


def _run_due_locked(state_root, now, speak_fn, backup_fn):
    # Claim phase under the module lock: mark every due routine for
    # today and persist before any action runs (at-most-once on crash,
    # no double-run between the host thread and the manual button).
    # Execution happens outside the module lock so upsert/delete never
    # wait on a long command.
    with _RUN_LOCK:
        data = load(state_root)
        due = [r for r in data["routines"] if _due(r, now)]
        if not due:
            return {"ok": True, "ran": []}
        for routine in due:
            routine["last_run_date"] = now.strftime("%Y-%m-%d")
        save(state_root, data)
        claimed = [dict(r) for r in due]
    results = []
    for routine in claimed:
        action = routine.get("action") or {}
        try:
            if action.get("type") == "speak":
                result = speak_fn(state_root, action.get("text", "")) if speak_fn else {"ok": False, "reason": "speak-unavailable"}
            elif action.get("type") == "command":
                r = subprocess.run(["/bin/sh", "-c", action.get("command", "")],
                                   capture_output=True, text=True,
                                   errors="replace", timeout=300)
                result = {"ok": r.returncode == 0, "exit": r.returncode, "stdout": r.stdout[-1000:]}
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
        results.append({"id": routine["id"], "result": result})
    return {"ok": True, "ran": results}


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
    print(json.dumps(run_due(state_root, speak_fn=voice_speak), ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
