"""Notas e tarefas locais do dono (sem barreiras, sem conta).

O pendrive do dono é ferramenta direta: notas e tarefas vivem num único
arquivo JSON dentro do ``state/`` (``ordax/notes-tasks.json``), então o
backup do dono (``owner_state_backup``) já as inclui sem código extra.
A listagem anota cada tarefa com ``overdue`` calculado na leitura (data
pura só vence no dia seguinte ao prazo; datetime, no instante) — o campo
nunca é gravado no arquivo.
Nenhuma conta, entitlement ou rede é consultado; o host loopback é a
autoridade e falha é honesta e nomeada, nunca sucesso fingido nem
apagamento silencioso: arquivo corrompido levanta
``notes-store-corrupt`` e fica intacto no disco para o dono recuperar.

Escrita atômica (tmp + fsync do arquivo + ``os.replace`` + fsync do
diretório), arquivo 0600 e diretório 0700 — são dados pessoais do dono.
O fsync do diretório é o que torna o rename durável: sem ele, uma queda
de energia pode ressuscitar a versão anterior do arquivo (ou perdê-lo)
apesar do fsync do conteúdo, perdendo notas/tarefas em silêncio. Busca é case/acento-insensível sobre
título e corpo, com expansão das letras sem decomposição Unicode
(æ→ae, ø→o, ł→l, ı→i) dos dois lados. Export gera Markdown legível (tarefas com checkbox e
prazo, notas com corpo) e grava em ``ordax/exports/`` 0600.

Título precisa de conteúdo visível: título sem nenhum caractere
visível (só marcas combinantes ou caracteres de formato) é
``notes-title-required`` — na prática é um título vazio — e controle
bidirecional no título é ``notes-title-invalid``.
"""

from __future__ import annotations

import json
import os
import re
import threading
import unicodedata
import uuid
from datetime import date, datetime, timezone
from pathlib import Path
from typing import Any

NOTES_TASKS_SCHEMA = "ordax.owner-notes-tasks/1"
STORE_RELATIVE_PATH = Path("ordax") / "notes-tasks.json"
EXPORTS_RELATIVE_DIR = Path("ordax") / "exports"

MAX_TITLE_CHARS = 200
MAX_BODY_CHARS = 65_536
MAX_ITEMS = 10_000
MAX_QUERY_CHARS = 200

_ID_RE = re.compile(r"^[0-9a-f]{32}$")
_LOCK = threading.Lock()


class OwnerNotesError(Exception):
    """Erro nomeado do módulo; ``status`` é o HTTP que o host devolve."""

    def __init__(self, reason: str, status: int = 400):
        super().__init__(reason)
        self.reason = reason
        self.status = status


def store_path(state_root: str | Path) -> Path:
    return Path(state_root) / STORE_RELATIVE_PATH


def _now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


# Letras que o NFKD não decompõe: sem expansão explícita, 'Łódź' nunca
# casaria com 'lodz' nem 'København' com 'kobenhavn' — justamente as
# grafias que o dono digita no OSK, que não tem essas letras. Mesma
# tabela da regra de busca da Surface (search-match.mjs).
_FOLD_EXPANSIONS = {
    "ß": "ss", "ẞ": "ss",
    "æ": "ae", "Æ": "ae",
    "œ": "oe", "Œ": "oe",
    "ø": "o", "Ø": "o",
    "ł": "l", "Ł": "l",
    "đ": "d", "Đ": "d",
    "ð": "d", "Ð": "d",
    "þ": "th", "Þ": "th",
    "ŋ": "n", "Ŋ": "n",
    "ħ": "h", "Ħ": "h",
    "ŧ": "t", "Ŧ": "t",
    "ı": "i",
}
_FOLD_TABLE = str.maketrans(_FOLD_EXPANSIONS)


def _fold(text: str) -> str:
    """Case/acento-insensível: 'Reunião' casa com 'reuniao'.

    Além de remover marcas combinantes, expande as letras sem
    decomposição Unicode (æ→ae, ø→o, ł→l, ı→i, …) dos dois lados —
    consulta e texto — para a grafia digitável sempre encontrar a
    grafia gravada.
    """
    decomposed = unicodedata.normalize("NFKD", text.casefold())
    stripped = "".join(ch for ch in decomposed if not unicodedata.combining(ch))
    return stripped.translate(_FOLD_TABLE)


def _single_line(value: Any) -> str:
    """Título como valor de uma linha só na renderização do export.

    O título gravado pode conter quebra de linha/tab (só as bordas são
    aparadas na escrita); interpolado cru na linha do checkbox da tarefa
    ou no ``###`` da nota, ele injetaria estrutura Markdown falsa no
    arquivo exportado (heading inventado, até uma linha ``- [x]`` de
    tarefa concluída que nunca existiu). Colapsar qualquer sequência de
    whitespace num espaço só na renderização — o registro gravado nunca
    é reescrito.
    """
    if not isinstance(value, str):
        return ""
    return " ".join(value.split())


# Controles bidirecionais (embedding/override/isolate): invertem ou
# escondem a exibição do restante do título — spoofing num valor que a
# UI mostra como identidade do item (lista, aria-label, export).
_BIDI_CONTROLS = frozenset(
    chr(code) for code in (*range(0x202A, 0x202F), *range(0x2066, 0x206A))
)


def _has_visible_char(text: str) -> bool:
    """Visível = letra, número, pontuação ou símbolo.

    Marca combinante, caractere de formato (ZWSP, BOM, hífen suave) e
    separador não aparecem sozinhos na tela: um título feito só deles
    renderiza em branco — item indistinguível na lista, com aria-label
    vazio e inalcançável na busca (o fold apaga as marcas).
    """
    return any(unicodedata.category(ch)[0] in "LNPS" for ch in text)


def _clean_title(value: Any) -> str:
    if not isinstance(value, str) or not value.strip():
        raise OwnerNotesError("notes-title-required")
    # A newline in a title breaks the Markdown export heading and the
    # one-line list rows; collapse control whitespace to single spaces.
    title = " ".join(value.split())
    if len(title) > MAX_TITLE_CHARS or "\0" in title or any(
            ch in _BIDI_CONTROLS for ch in title):
        raise OwnerNotesError("notes-title-invalid")
    if not _has_visible_char(title):
        raise OwnerNotesError("notes-title-required")
    return title


def _clean_body(value: Any) -> str:
    if value is None:
        return ""
    if not isinstance(value, str) or len(value) > MAX_BODY_CHARS or "\0" in value:
        raise OwnerNotesError("notes-body-invalid")
    return value


def _clean_due(value: Any) -> str | None:
    """Prazo: data ISO (YYYY-MM-DD) ou datetime ISO; None limpa."""
    if value is None or value == "":
        return None
    if not isinstance(value, str) or len(value) > 64:
        raise OwnerNotesError("task-due-invalid")
    text = value.strip()
    try:
        return date.fromisoformat(text).isoformat()
    except ValueError:
        pass
    try:
        parsed = datetime.fromisoformat(text.replace("Z", "+00:00"))
    except ValueError:
        raise OwnerNotesError("task-due-invalid") from None
    return parsed.isoformat(timespec="seconds")


def _clean_id(value: Any) -> str:
    if not isinstance(value, str) or not _ID_RE.fullmatch(value):
        raise OwnerNotesError("notes-id-invalid")
    return value


def _empty() -> dict:
    return {"schema": NOTES_TASKS_SCHEMA, "notes": [], "tasks": []}


def _load(path: Path) -> dict:
    if path.is_symlink():
        # Following it on read but replacing the link on save would make
        # the real notes vanish from view; fail named, bytes untouched.
        raise OwnerNotesError("notes-store-corrupt", 500)
    if not path.exists():
        return _empty()
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, UnicodeDecodeError, json.JSONDecodeError):
        raise OwnerNotesError("notes-store-corrupt", 500) from None
    if (
        not isinstance(data, dict)
        or data.get("schema") != NOTES_TASKS_SCHEMA
        or not isinstance(data.get("notes"), list)
        or not isinstance(data.get("tasks"), list)
        or not all(isinstance(item, dict) for item in data["notes"] + data["tasks"])
        or not all(_valid_stored_item(item) for item in data["notes"] + data["tasks"])
    ):
        raise OwnerNotesError("notes-store-corrupt", 500)
    return data


def _valid_stored_item(item: dict) -> bool:
    """Field types the sort/render paths rely on; a hand-edited or
    half-written store fails named instead of crashing mid-render."""
    if not isinstance(item.get("id"), str) or not isinstance(item.get("title"), str):
        return False
    for key in ("body", "createdAt", "updatedAt", "completedAt"):
        if item.get(key) is not None and not isinstance(item.get(key), str):
            return False
    if item.get("due") is not None and not isinstance(item.get("due"), str):
        return False
    return item.get("done") is None or isinstance(item.get("done"), bool)


def _fsync_directory(directory: Path) -> None:
    """Durabilidade do diretório: sem fsync dele, o rename/criação que o
    ``os.replace``/``O_CREAT`` fez pode se perder numa queda de energia
    mesmo com o conteúdo fsyncado. Best-effort: filesystem sem suporte a
    fsync de diretório não pode derrubar a escrita já concluída."""
    try:
        fd = os.open(directory, os.O_RDONLY)
    except OSError:
        return
    try:
        os.fsync(fd)
    except OSError:
        pass
    finally:
        os.close(fd)


def _save(path: Path, data: dict) -> None:
    created_dir = not path.parent.exists()
    path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
    try:
        os.chmod(path.parent, 0o700)
    except OSError:
        pass
    temporary = path.with_name(f".{path.name}.tmp.{os.getpid()}.{threading.get_ident()}")
    payload = json.dumps(data, ensure_ascii=False, indent=2, sort_keys=True) + "\n"
    try:
        fd = os.open(temporary, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
        with os.fdopen(fd, "w", encoding="utf-8") as handle:
            handle.write(payload)
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(temporary, path)
        os.chmod(path, 0o600)
    except OSError:
        temporary.unlink(missing_ok=True)
        raise OwnerNotesError("notes-store-write-failed", 503) from None
    _fsync_directory(path.parent)
    if created_dir:
        # A entrada do diretório da store mora no pai: sem fsync dele, a
        # primeira gravação pode sumir inteira numa queda de energia.
        _fsync_directory(path.parent.parent)


def _due_instant(due: Any) -> datetime:
    """Sort key by real instant: lexical order puts 08:00Z before
    10:00+03:00 even though the latter is 07:00Z, an hour earlier."""
    fallback = datetime.max.replace(tzinfo=timezone.utc)
    if not isinstance(due, str) or not due:
        return fallback
    try:
        return datetime.combine(date.fromisoformat(due), datetime.min.time(),
                                tzinfo=timezone.utc)
    except ValueError:
        pass
    try:
        parsed = datetime.fromisoformat(due.replace("Z", "+00:00"))
    except ValueError:
        return fallback
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=timezone.utc)
    return parsed.astimezone(timezone.utc)


def _sorted_notes(notes: list[dict]) -> list[dict]:
    return sorted(notes, key=lambda n: n.get("updatedAt") or "", reverse=True)


def _task_overdue(task: dict, now: datetime) -> bool:
    """Prazo vencido de tarefa aberta, calculado na leitura (nunca gravado).

    Data pura (``YYYY-MM-DD``) é prazo do dia: só vence no dia seguinte
    (fim do dia local). Datetime vence no instante; sem fuso, vale a hora
    local do dono. Valor gravado ilegível nunca marca atrasada — a
    listagem não inventa estado que o dado não sustenta.
    """
    if task.get("done"):
        return False
    due = task.get("due")
    if not isinstance(due, str) or not due:
        return False
    try:
        return date.fromisoformat(due) < now.date()
    except ValueError:
        pass
    try:
        parsed = datetime.fromisoformat(due.replace("Z", "+00:00"))
    except ValueError:
        return False
    if parsed.tzinfo is None:
        parsed = parsed.astimezone()
    return parsed < now


def _sorted_tasks(tasks: list[dict]) -> list[dict]:
    # Abertas primeiro, prazo mais cedo primeiro (sem prazo por último),
    # feitas no fim. Empate: criação mais antiga primeiro.
    def key(task: dict):
        due = task.get("due")
        return (bool(task.get("done")), due is None, _due_instant(due),
                task.get("createdAt") or "")

    return sorted(tasks, key=key)


def _matches(item: dict, folded_query: str) -> bool:
    if not folded_query:
        return True
    haystack = _fold(f"{item.get('title') or ''}\n{item.get('body') or ''}")
    return all(term in haystack for term in folded_query.split())


def _view(data: dict, query: Any = None, kind: Any = None) -> dict:
    if query is not None and (not isinstance(query, str) or len(query) > MAX_QUERY_CHARS):
        raise OwnerNotesError("notes-query-invalid")
    if kind not in (None, "all", "notes", "tasks"):
        raise OwnerNotesError("notes-kind-invalid")
    folded = _fold(query.strip()) if isinstance(query, str) else ""
    notes = [n for n in _sorted_notes(data["notes"]) if _matches(n, folded)]
    now = datetime.now().astimezone()
    tasks = []
    for task in _sorted_tasks(data["tasks"]):
        if not _matches(task, folded):
            continue
        view_task = dict(task)  # cópia: `overdue` é da leitura, nunca do store
        view_task["overdue"] = _task_overdue(task, now)
        tasks.append(view_task)
    if kind == "notes":
        tasks = []
    elif kind == "tasks":
        notes = []
    return {
        "schema": NOTES_TASKS_SCHEMA,
        "notes": notes,
        "tasks": tasks,
        "counts": {
            "notes": len(data["notes"]),
            "tasks": len(data["tasks"]),
            "openTasks": sum(1 for t in data["tasks"] if not t.get("done")),
        },
    }


def list_notes_tasks(state_root: str | Path, query: Any = None, kind: Any = None) -> dict:
    with _LOCK:
        return _view(_load(store_path(state_root)), query, kind)


def _find(items: list[dict], item_id: str, reason: str) -> dict:
    for item in items:
        if item.get("id") == item_id:
            return item
    raise OwnerNotesError(reason, 404)


def _check_capacity(data: dict) -> None:
    if len(data["notes"]) + len(data["tasks"]) >= MAX_ITEMS:
        raise OwnerNotesError("notes-store-full", 413)


def create_note(state_root: str | Path, payload: dict) -> dict:
    if not isinstance(payload, dict):
        raise OwnerNotesError("notes-request-invalid")
    title, body = _clean_title(payload.get("title")), _clean_body(payload.get("body"))
    with _LOCK:
        path = store_path(state_root)
        data = _load(path)
        _check_capacity(data)
        now = _now()
        note = {"id": uuid.uuid4().hex, "title": title, "body": body,
                "createdAt": now, "updatedAt": now}
        data["notes"].append(note)
        _save(path, data)
        return {"schema": NOTES_TASKS_SCHEMA, "note": note, **_counts(data)}


def update_note(state_root: str | Path, payload: dict) -> dict:
    if not isinstance(payload, dict):
        raise OwnerNotesError("notes-request-invalid")
    item_id = _clean_id(payload.get("id"))
    title = _clean_title(payload["title"]) if "title" in payload else None
    body = _clean_body(payload["body"]) if "body" in payload else None
    if title is None and body is None:
        raise OwnerNotesError("notes-update-empty")
    with _LOCK:
        path = store_path(state_root)
        data = _load(path)
        note = _find(data["notes"], item_id, "note-not-found")
        if title is not None:
            note["title"] = title
        if body is not None:
            note["body"] = body
        note["updatedAt"] = _now()
        _save(path, data)
        return {"schema": NOTES_TASKS_SCHEMA, "note": note, **_counts(data)}


def delete_note(state_root: str | Path, payload: dict) -> dict:
    return _delete(state_root, payload, "notes", "note-not-found")


def create_task(state_root: str | Path, payload: dict) -> dict:
    title = _clean_title(payload.get("title"))
    body = _clean_body(payload.get("body"))
    due = _clean_due(payload.get("due"))
    with _LOCK:
        path = store_path(state_root)
        data = _load(path)
        _check_capacity(data)
        now = _now()
        task = {"id": uuid.uuid4().hex, "title": title, "body": body,
                "done": False, "due": due, "createdAt": now, "updatedAt": now,
                "completedAt": None}
        data["tasks"].append(task)
        _save(path, data)
        return {"schema": NOTES_TASKS_SCHEMA, "task": task, **_counts(data)}


def update_task(state_root: str | Path, payload: dict) -> dict:
    if not isinstance(payload, dict):
        raise OwnerNotesError("notes-request-invalid")
    item_id = _clean_id(payload.get("id"))
    fields: dict[str, Any] = {}
    if "title" in payload:
        fields["title"] = _clean_title(payload["title"])
    if "body" in payload:
        fields["body"] = _clean_body(payload["body"])
    if "due" in payload:
        fields["due"] = _clean_due(payload["due"])
    if "done" in payload:
        if not isinstance(payload["done"], bool):
            raise OwnerNotesError("task-done-invalid")
        fields["done"] = payload["done"]
    if not fields:
        raise OwnerNotesError("notes-update-empty")
    with _LOCK:
        path = store_path(state_root)
        data = _load(path)
        task = _find(data["tasks"], item_id, "task-not-found")
        task.update(fields)
        if "done" in fields:
            task["completedAt"] = _now() if fields["done"] else None
        task["updatedAt"] = _now()
        _save(path, data)
        return {"schema": NOTES_TASKS_SCHEMA, "task": task, **_counts(data)}


def delete_task(state_root: str | Path, payload: dict) -> dict:
    return _delete(state_root, payload, "tasks", "task-not-found")


def _delete(state_root: str | Path, payload: dict, bucket: str, reason: str) -> dict:
    if not isinstance(payload, dict):
        raise OwnerNotesError("notes-request-invalid")
    item_id = _clean_id(payload.get("id"))
    with _LOCK:
        path = store_path(state_root)
        data = _load(path)
        item = _find(data[bucket], item_id, reason)
        data[bucket].remove(item)
        _save(path, data)
        return {"schema": NOTES_TASKS_SCHEMA, "deleted": item_id, **_counts(data)}


def _counts(data: dict) -> dict:
    return {"counts": {
        "notes": len(data["notes"]),
        "tasks": len(data["tasks"]),
        "openTasks": sum(1 for t in data["tasks"] if not t.get("done")),
    }}


def render_markdown(data: dict) -> str:
    lines = ["# Notas e tarefas", "", f"Exportado em {_now()}.", "", "## Tarefas", ""]
    tasks = _sorted_tasks(data["tasks"])
    if not tasks:
        lines.append("_Nenhuma tarefa._")
    for task in tasks:
        mark = "x" if task.get("done") else " "
        line = f"- [{mark}] {_single_line(task.get('title'))}"
        if task.get("due"):
            line += f" (prazo: {task['due']})"
        lines.append(line)
        body = (task.get("body") or "").strip()
        if body:
            lines.extend(f"  {row}" if row else "" for row in body.splitlines())
    lines.extend(["", "## Notas", ""])
    notes = _sorted_notes(data["notes"])
    if not notes:
        lines.append("_Nenhuma nota._")
    for note in notes:
        lines.extend([f"### {_single_line(note.get('title'))}", ""])
        body = (note.get("body") or "").strip()
        if body:
            lines.extend([body, ""])
    return "\n".join(lines).rstrip() + "\n"


def export_markdown(state_root: str | Path) -> dict:
    """Grava o Markdown em ``ordax/exports/`` e devolve caminho + conteúdo."""
    with _LOCK:
        data = _load(store_path(state_root))
        markdown = render_markdown(data)
        exports = Path(state_root) / EXPORTS_RELATIVE_DIR
        created_dir = not exports.exists()
        exports.mkdir(parents=True, exist_ok=True, mode=0o700)
        stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
        destination = exports / f"notas-tarefas-{stamp}.md"
        counter = 1
        while destination.exists():
            counter += 1
            destination = exports / f"notas-tarefas-{stamp}-{counter}.md"
        try:
            fd = os.open(destination, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
            with os.fdopen(fd, "w", encoding="utf-8") as handle:
                handle.write(markdown)
                handle.flush()
                os.fsync(handle.fileno())
        except OSError:
            raise OwnerNotesError("notes-export-write-failed", 503) from None
        _fsync_directory(exports)
        if created_dir:
            _fsync_directory(exports.parent)
        return {
            "schema": NOTES_TASKS_SCHEMA,
            "path": str(destination),
            "markdown": markdown,
            **_counts(data),
        }


_ACTIONS = {
    "list": lambda root, payload: list_notes_tasks(root, payload.get("query"), payload.get("kind")),
    "create-note": create_note,
    "update-note": update_note,
    "delete-note": delete_note,
    "create-task": create_task,
    "update-task": update_task,
    "delete-task": delete_task,
    "export": lambda root, payload: export_markdown(root),
}


def handle_owner_notes_action(state_root: str | Path, payload: Any) -> dict:
    """Despacho único do endpoint: ``{action, ...}``, sem conta."""
    if not isinstance(payload, dict):
        raise OwnerNotesError("notes-request-invalid")
    action = payload.get("action", "list")
    handler = _ACTIONS.get(action) if isinstance(action, str) else None
    if handler is None:
        raise OwnerNotesError("notes-action-invalid")
    return handler(state_root, payload)
