"""Owner routines/automation: simple JSON in state, no gates.

Routine: {id, name, enabled, time:"HH:MM", days:[0-6 Mon..Sun]|null,
action:{type:"speak"|"command"|"backup"|"update-check", text?, command?}}
run_due executes each routine at most once per day (marker file), records
last result in the same JSON. Owner-direct: command runs as owner shell.
"""
from __future__ import annotations
import json, os, subprocess, tempfile
from datetime import datetime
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

def save(state_root, data):
    f = _file(state_root); f.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(dir=str(f.parent), prefix=".routines-")
    with os.fdopen(fd, "w", encoding="utf-8") as h:
        json.dump(data, h, ensure_ascii=False, indent=2)
    os.chmod(tmp, 0o600); os.replace(tmp, f)
    return data

def upsert(state_root, routine):
    if not isinstance(routine, dict) or not routine.get("id"):
        return {"ok": False, "reason": "routine-id-required"}
    action = routine.get("action") or {}
    if action.get("type") not in {"speak", "command", "backup", "update-check"}:
        return {"ok": False, "reason": "routine-action-invalid"}
    data = load(state_root)
    data["routines"] = [r for r in data["routines"] if r.get("id") != routine["id"]] + [routine]
    save(state_root, data)
    return {"ok": True, "routines": data["routines"]}

def delete(state_root, routine_id):
    data = load(state_root)
    before = len(data["routines"])
    data["routines"] = [r for r in data["routines"] if r.get("id") != routine_id]
    save(state_root, data)
    return {"ok": True, "deleted": before - len(data["routines"])}

def _due(routine, now):
    if not routine.get("enabled", True):
        return False
    if routine.get("time") != now.strftime("%H:%M"):
        return False
    days = routine.get("days")
    if days is not None and now.weekday() not in days:
        return False
    return routine.get("last_run_date") != now.strftime("%Y-%m-%d")

def run_due(state_root, now=None, speak_fn=None, backup_fn=None):
    now = now or datetime.now()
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
                                   capture_output=True, text=True, timeout=300)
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
