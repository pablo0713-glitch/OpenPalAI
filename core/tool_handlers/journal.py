"""Private companion journals, separate from the conversation memory pipeline."""
import asyncio
import json
import sqlite3
from contextlib import closing
from datetime import date, datetime, timezone
from uuid import uuid4

from config.paths import data_dir


_ORDERS = {
    "newest": "created_at DESC, id DESC",
    "oldest": "created_at, id",
    "updated": "updated_at DESC, id DESC",
}
_FIELDS = {
    "create": {"text", "markers"},
    "edit": {"id", "text", "markers"},
    "read": {"id"},
    "delete": {"id"},
    "list": {"query", "markers", "since", "before", "sort", "limit", "offset"},
}


def _validate(args):
    if not isinstance(args, dict) or not isinstance(args.get("action"), str):
        raise ValueError("Specify an action.")
    action = args["action"]
    if action not in _FIELDS or args.keys() - {"action"} - _FIELDS[action]:
        raise ValueError("Invalid action or unexpected fields.")
    if "id" in _FIELDS[action] and not isinstance(args.get("id"), str):
        raise ValueError("Entry id required.")
    if action == "edit" and not {"text", "markers"}.intersection(args):
        raise ValueError("Supply text or markers to edit.")
    if action == "create" or "text" in args:
        body = args.get("text")
        if not isinstance(body, str) or not body.strip() or len(body) > 12000 or "\x00" in body:
            raise ValueError("Supply nonblank text up to 12000 characters.")
    if "markers" in args:
        labels = args["markers"]
        if not isinstance(labels, list) or len(labels) > 12 or any(
            not isinstance(m, str) or not m.strip() or len(m) > 32 for m in labels
        ):
            raise ValueError("Supply up to 12 nonblank markers of at most 32 characters.")
        args["markers"] = sorted({m.strip().lower() for m in labels})


def _entry(row):
    result = dict(row)
    result["markers"] = json.loads(result["markers"])
    return result


def _list(db, args):
    order = args.get("sort", "newest")
    limit, offset = args.get("limit", 10), args.get("offset", 0)
    if not isinstance(order, str) or order not in _ORDERS:
        raise ValueError("Invalid sort.")
    if type(limit) is not int or not 1 <= limit <= 25 or type(offset) is not int or not 0 <= offset < 2**63:
        raise ValueError("Use limit 1–25 and a nonnegative integer offset.")

    filters, values = [], []
    if "query" in args:
        if not isinstance(args["query"], str):
            raise ValueError("Query must be a string.")
        db.create_function("fold", 1, str.casefold)
        filters.append("instr(fold(text), ?)")
        values.append(args["query"].casefold())
    for key, operator in (("since", ">="), ("before", "<")):
        if key in args:
            try:
                day = date.fromisoformat(args[key])
            except (TypeError, ValueError):
                raise ValueError("Use YYYY-MM-DD dates.") from None
            filters.append(f"created_at {operator} ?")
            values.append(day.isoformat())
    for marker in args.get("markers", []):
        filters.append("EXISTS (SELECT 1 FROM json_each(entries.markers) WHERE value = ?)")
        values.append(marker)
    where = " WHERE " + " AND ".join(filters) if filters else ""
    rows = db.execute(
        "SELECT id, created_at, updated_at, markers, substr(text,1,160) AS preview "
        f"FROM entries{where} ORDER BY {_ORDERS[order]} LIMIT ? OFFSET ?",
        [*values, limit + 1, offset],
    ).fetchall()
    return {"entries": [_entry(r) for r in rows[:limit]],
            "next_offset": offset + limit if len(rows) > limit else None}


def _journal_path(agent_id):
    return data_dir() / "journals" / (agent_id.encode().hex() + ".sqlite3")


def _execute(args, agent_id):
    _validate(args)
    path = _journal_path(agent_id)
    path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    with closing(sqlite3.connect(path)) as db, db:
        db.row_factory = sqlite3.Row
        db.execute("""CREATE TABLE IF NOT EXISTS entries (
            id TEXT PRIMARY KEY, created_at TEXT NOT NULL, updated_at TEXT NOT NULL,
            text TEXT NOT NULL, markers TEXT NOT NULL
        )""")
        action = args["action"]
        if action == "list":
            return _list(db, args)

        entry_id = args.get("id")
        now = datetime.now(timezone.utc).isoformat(timespec="microseconds")
        if action == "create":
            entry_id = uuid4().hex
            db.execute("INSERT INTO entries VALUES (?, ?, ?, ?, ?)",
                       (entry_id, now, now, args["text"], json.dumps(args.get("markers", []))))
        elif action == "edit":
            db.execute("""UPDATE entries SET updated_at = ?, text = coalesce(?, text),
                          markers = coalesce(?, markers) WHERE id = ?""",
                       (now, args.get("text"), json.dumps(args["markers"]) if "markers" in args else None,
                        entry_id))
        elif action == "delete":
            if db.execute("DELETE FROM entries WHERE id = ?", (entry_id,)).rowcount:
                return {"deleted": entry_id}
            return {"error": "Entry not found."}

        row = db.execute("SELECT * FROM entries WHERE id = ?", (entry_id,)).fetchone()
        if row is None:
            return {"error": "Entry not found."}
        result = _entry(row)
        if action != "read":
            del result["text"]
        return result


def review_growth(agent_id, resolved_id=None):
    """Setup sees only the proposed public wording, never its source entry."""
    path = _journal_path(agent_id)
    if not path.exists():
        return None
    mode = "rw" if resolved_id else "ro"
    uri = f"{path.resolve().as_uri()}?mode={mode}"
    with closing(sqlite3.connect(uri, uri=True)) as db, db:
        if not db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='growth'").fetchone():
            return None
        if resolved_id:
            db.execute("DELETE FROM growth WHERE id=?", (resolved_id,))
        row = db.execute("SELECT id, text FROM growth").fetchone()
        return {"id": row[0], "text": row[1]} if row else None


def _propose_growth(args, agent_id):
    text = args.get("text")
    source = args.get("journal_id")
    if (set(args) != {"journal_id", "text"} or not isinstance(source, str)
            or not isinstance(text, str) or not text.strip() or len(text) > 400 or "\x00" in text):
        return "Invalid proposal. Supply a journal ID and 1–400 characters."
    path = _journal_path(agent_id)
    if not path.exists():
        return "Journal entry unavailable."
    with closing(sqlite3.connect(path)) as db, db:
        db.execute("""CREATE TABLE IF NOT EXISTS growth (
            slot INTEGER PRIMARY KEY CHECK(slot=1), id TEXT NOT NULL, text TEXT NOT NULL
        )""")
        if not db.execute("SELECT 1 FROM entries WHERE id=?", (source,)).fetchone():
            return "Journal entry unavailable."
        if not db.execute("INSERT OR IGNORE INTO growth VALUES (1, ?, ?)",
                          (uuid4().hex, text.strip())).rowcount:
            return "A reflection already awaits review."
    return "Proposed for owner review in Setup Step 3. Self is unchanged until approved."


async def handle_growth(args, agent_id):
    return await asyncio.to_thread(_propose_growth, args, agent_id)


async def handle_journal(tool_input: dict, agent_id: str) -> str:
    try:
        if not isinstance(tool_input, dict) or not agent_id:
            return json.dumps({"error": "Invalid journal request."})
        result = await asyncio.to_thread(_execute, tool_input.copy(), agent_id)
    except UnicodeError:
        result = {"error": "Invalid Unicode."}
    except (OSError, sqlite3.Error):
        result = {"error": "Journal storage unavailable."}
    except ValueError as exc:
        result = {"error": str(exc)}
    return json.dumps(result)
