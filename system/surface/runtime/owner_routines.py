"""Owner routines/automation: simple JSON in state, no gates.

Routine: {id, name, enabled, time:"HH:MM", days:[0-6 Mon..Sun]|null,
action:{type:"speak"|"command"|"backup"|"update-check", text?, command?}}
run_due executes each routine at most once per day (last_run_date in the
same JSON), with a catch-up window: the supervisor polls about once a
minute but its poll wait can stretch to 300s and the machine can suspend,
so an exact-minute match silently dropped routines. A routine is due
from its scheduled minute until CATCH_UP_MINUTES later the same day.
The supervisor calls the CLI below through the runtime chroot, so UI
routines actually run unattended (previously only a manual button did,
and only inside the exact minute). Owner-direct: command runs as owner
shell. A corrupt routines file is never overwritten by upsert/delete.
"""
from __future__ import annotations
import json, os, re, subprocess, sys, tempfile, time
from datetime import datetime, timedelta
from pathlib import Path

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
    return data

CATCH_UP_MINUTES = 120
_TIME_RE = re.compile(r"^([01]\d|2[0-3]):[0-5]\d$")


def _invalid(state_root):
    return load(state_root).get("reason") == "routines-file-invalid"


def save(state_root, data):
    f = _file(state_root); f.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(dir=str(f.parent), prefix=".routines-")
    with os.fdopen(fd, "w", encoding="utf-8") as h:
        json.dump(data, h, ensure_ascii=False, indent=2)
        h.flush(); os.fsync(h.fileno())
    os.chmod(tmp, 0o600); os.replace(tmp, f)
    return data

def upsert(state_root, routine):
    if not isinstance(routine, dict) or not isinstance(routine.get("id"), str) \
            or not routine["id"].strip():
        return {"ok": False, "reason": "routine-id-required"}
    if not _TIME_RE.match(str(routine.get("time", ""))):
        return {"ok": False, "reason": "routine-time-invalid"}
    days = routine.get("days")
    if days is not None and (not isinstance(days, list) or not days
                             or any(not isinstance(d, int) or isinstance(d, bool)
                                    or d < 0 or d > 6 for d in days)):
        return {"ok": False, "reason": "routine-days-invalid"}
    action = routine.get("action") or {}
    if action.get("type") not in {"speak", "command", "backup", "update-check"}:
        return {"ok": False, "reason": "routine-action-invalid"}
    if action["type"] == "speak" and not str(action.get("text", "")).strip():
        return {"ok": False, "reason": "routine-text-required"}
    if action["type"] == "command" and not str(action.get("command", "")).strip():
        return {"ok": False, "reason": "routine-command-required"}
    if _invalid(state_root):
        # load() reports [] for a corrupt file; saving over it would
        # silently destroy every routine the owner had.
        return {"ok": False, "reason": "routines-file-invalid"}
    data = load(state_root)
    data["routines"] = [r for r in data["routines"] if r.get("id") != routine["id"]] + [routine]
    save(state_root, data)
    return {"ok": True, "routines": data["routines"]}

def delete(state_root, routine_id):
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
    if not _TIME_RE.match(str(routine.get("time", ""))):
        return False
    days = routine.get("days")
    if days is not None and now.weekday() not in days:
        return False
    if routine.get("last_run_date") == now.strftime("%Y-%m-%d"):
        return False
    hour, minute = (int(part) for part in routine["time"].split(":"))
    scheduled = now.replace(hour=hour, minute=minute, second=0, microsecond=0)
    return scheduled <= now <= scheduled + timedelta(minutes=CATCH_UP_MINUTES)

def run_due(state_root, now=None, speak_fn=None, backup_fn=None):
    now = now or datetime.now()
    # One runner at a time: supervisor CLI and the UI button can overlap
    # and would double-run commands / lose each other's last_run_date.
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
    data = load(state_root)
    results = []
    for routine in data["routines"]:
        if not _due(routine, now):
            continue
        action = routine.get("action") or {}
        try:
            if action["type"] == "speak":
                result = speak_fn(state_root, action.get("text", "")) if speak_fn else {"ok": False, "reason": "speak-unavailable"}
            elif action["type"] == "command":
                r = subprocess.run(["/bin/sh", "-c", action.get("command", "")],
                                   capture_output=True, text=True,
                                   errors="replace", timeout=300)
                result = {"ok": r.returncode == 0, "exit": r.returncode, "stdout": r.stdout[-1000:]}
            elif action["type"] == "backup":
                result = backup_fn(state_root) if backup_fn else {"ok": False, "reason": "backup-unavailable"}
            else:
                result = {"ok": True, "note": "update-check handled by supervisor watcher"}
        except Exception as exc:  # routine failure never breaks the loop
            result = {"ok": False, "reason": f"{type(exc).__name__}:{exc}"[:200]}
        routine["last_run_date"] = now.strftime("%Y-%m-%d")
        routine["last_result"] = result
        results.append({"id": routine["id"], "result": result})
    if results:
        save(state_root, data)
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
