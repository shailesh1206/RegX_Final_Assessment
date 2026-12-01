"""SQLite working set for invoices, sessions, proposals, and the approval audit."""

from __future__ import annotations

import hashlib
import json
import sqlite3
import threading
import uuid
from contextlib import contextmanager
from datetime import datetime, timezone

from app.config import COLUMNS, csv_path, db_path

_LOCK = threading.Lock()


def _now() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat()


def row_hash(row: dict) -> str:
    payload = "|".join(str(row.get(column) or "") for column in COLUMNS)
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()


@contextmanager
def connect():
    path = db_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    with _LOCK:
        connection = sqlite3.connect(path)
        connection.row_factory = sqlite3.Row
        try:
            yield connection
            connection.commit()
        except Exception:
            connection.rollback()
            raise
        finally:
            connection.close()


def init_db() -> None:
    with connect() as connection:
        connection.executescript(
            """
            CREATE TABLE IF NOT EXISTS records (
                uid INTEGER PRIMARY KEY AUTOINCREMENT,
                record_id TEXT,
                invoice_id TEXT,
                customer_id TEXT,
                invoice_date TEXT,
                due_date TEXT,
                currency TEXT,
                quantity TEXT,
                unit_price TEXT,
                tax_rate TEXT,
                subtotal TEXT,
                tax_amount TEXT,
                total_amount TEXT,
                payment_status TEXT,
                notes TEXT
            );
            CREATE TABLE IF NOT EXISTS sessions (
                id TEXT PRIMARY KEY,
                title TEXT,
                created_at TEXT,
                last_uids TEXT,
                last_record_ids TEXT,
                last_proposal_id TEXT,
                context TEXT
            );
            CREATE TABLE IF NOT EXISTS messages (
                id TEXT PRIMARY KEY,
                session_id TEXT,
                role TEXT,
                content TEXT,
                payload TEXT,
                created_at TEXT
            );
            CREATE TABLE IF NOT EXISTS proposals (
                id TEXT PRIMARY KEY,
                session_id TEXT,
                uid INTEGER,
                record_id TEXT,
                mode TEXT,
                status TEXT,
                payload TEXT,
                row_hash TEXT,
                created_at TEXT,
                resolved_at TEXT
            );
            CREATE TABLE IF NOT EXISTS approvals (
                id TEXT PRIMARY KEY,
                proposal_id TEXT,
                uid INTEGER,
                record_id TEXT,
                action TEXT,
                before_json TEXT,
                after_json TEXT,
                created_at TEXT
            );
            CREATE TABLE IF NOT EXISTS meta (
                key TEXT PRIMARY KEY,
                value TEXT
            );
            """
        )
        columns = {row[1] for row in connection.execute("PRAGMA table_info(sessions)")}
        if "context" not in columns:
            connection.execute("ALTER TABLE sessions ADD COLUMN context TEXT")
        # The supplied CSV stays on disk. It is loaded only from Reload sample or an upload.


def _read_csv(path) -> list[dict]:
    import csv

    if not path.is_file():
        raise FileNotFoundError(f"Invoice CSV was not found at {path}")
    with path.open(newline="", encoding="utf-8-sig") as handle:
        return _rows_from_reader(csv.DictReader(handle))


def read_upload(file_bytes: bytes) -> list[dict]:
    import csv
    import io

    try:
        text = file_bytes.decode("utf-8-sig")
    except UnicodeDecodeError as exc:
        raise ValueError("CSV must be UTF-8.") from exc
    return _rows_from_reader(csv.DictReader(io.StringIO(text)))


def _rows_from_reader(reader) -> list[dict]:
    """Map known header names onto the invoice columns and reject anything else."""
    import re

    aliases = {
        "record number": "record_id",
        "record id": "record_id",
        "invoice number": "invoice_id",
        "invoice id": "invoice_id",
        "customer code": "customer_id",
        "customer id": "customer_id",
        "invoice date": "invoice_date",
        "due date": "due_date",
        "currency code": "currency",
        "currency": "currency",
        "qty": "quantity",
        "quantity": "quantity",
        "unit price": "unit_price",
        "tax rate": "tax_rate",
        "sub total": "subtotal",
        "subtotal": "subtotal",
        "tax amount": "tax_amount",
        "grand total": "total_amount",
        "total amount": "total_amount",
        "payment status": "payment_status",
        "comments": "notes",
        "notes": "notes",
    }
    mapped: list[tuple[str, str]] = []
    unsupported: list[str] = []
    for name in reader.fieldnames or []:
        key = re.sub(r"[\s_]+", " ", name.strip().lower())
        canonical = aliases.get(key)
        if canonical is None:
            unsupported.append(name)
            continue
        mapped.append((name, canonical))
    if unsupported:
        raise ValueError(f"CSV has unsupported columns: {', '.join(unsupported)}")
    present = {canonical for _, canonical in mapped}
    missing = [column for column in COLUMNS if column not in present]
    if missing:
        raise ValueError(f"CSV is missing columns: {', '.join(missing)}")
    rows = []
    for raw in reader:
        row = {}
        for original, canonical in mapped:
            value = raw.get(original) or ""
            row[canonical] = value if canonical == "notes" else value.strip()
        rows.append(row)
    if not rows:
        raise ValueError("CSV has a header and no invoice rows.")
    return rows


def replace_rows(rows: list[dict]) -> int:
    with connect() as connection:
        return _replace_unlocked(connection, rows)


def reset_from_sample() -> int:
    return replace_rows(_read_csv(csv_path()))


def _replace_unlocked(connection: sqlite3.Connection, rows: list[dict]) -> int:
    connection.execute("DELETE FROM records")
    connection.execute("DELETE FROM proposals")
    connection.execute("DELETE FROM approvals")
    for row in rows:
        connection.execute(
            f"INSERT INTO records ({', '.join(COLUMNS)}) VALUES ({', '.join('?' for _ in COLUMNS)})",
            [row.get(column) or "" for column in COLUMNS],
        )
    connection.execute(
        "INSERT INTO meta (key, value) VALUES ('generation', ?) ON CONFLICT(key) DO UPDATE SET value = excluded.value",
        (str(uuid.uuid4()),),
    )
    return len(rows)


def list_rows() -> list[dict]:
    with connect() as connection:
        found = connection.execute("SELECT uid, " + ", ".join(COLUMNS) + " FROM records ORDER BY uid").fetchall()
    return [_record(row) for row in found]


def get_row(uid: int) -> dict | None:
    with connect() as connection:
        found = connection.execute(
            "SELECT uid, " + ", ".join(COLUMNS) + " FROM records WHERE uid = ?",
            (uid,),
        ).fetchone()
    return _record(found) if found else None


def update_row(uid: int, changes: dict[str, str]) -> dict | None:
    allowed = {key: value for key, value in changes.items() if key in COLUMNS}
    if not allowed:
        return get_row(uid)
    assignments = ", ".join(f"{column} = ?" for column in allowed)
    with connect() as connection:
        connection.execute(
            f"UPDATE records SET {assignments} WHERE uid = ?",
            [*allowed.values(), uid],
        )
        found = connection.execute(
            "SELECT uid, " + ", ".join(COLUMNS) + " FROM records WHERE uid = ?",
            (uid,),
        ).fetchone()
    return _record(found) if found else None


def _record(row: sqlite3.Row) -> dict:
    payload = {column: row[column] if row[column] is not None else "" for column in COLUMNS}
    payload["uid"] = row["uid"]
    if payload["notes"]:
        payload["notes"] = str(payload["notes"]).strip()
    return payload


def create_session(title: str = "New chat") -> dict:
    session_id = str(uuid.uuid4())
    created = _now()
    with connect() as connection:
        connection.execute(
            "INSERT INTO sessions (id, title, created_at, last_uids, last_record_ids, last_proposal_id, context) VALUES (?, ?, ?, '[]', '[]', NULL, '{}')",
            (session_id, title, created),
        )
    return get_session(session_id)


def list_sessions() -> list[dict]:
    with connect() as connection:
        found = connection.execute(
            """
            SELECT sessions.*, (
                SELECT COUNT(*) FROM messages WHERE messages.session_id = sessions.id
            ) AS message_count
            FROM sessions
            ORDER BY created_at DESC
            """
        ).fetchall()
    sessions = []
    for row in found:
        item = _session(row)
        item["message_count"] = row["message_count"]
        sessions.append(item)
    return sessions


def get_session(session_id: str) -> dict | None:
    with connect() as connection:
        found = connection.execute("SELECT * FROM sessions WHERE id = ?", (session_id,)).fetchone()
    return _session(found) if found else None


def update_session(session_id: str, **fields) -> None:
    allowed = {}
    if "title" in fields and fields["title"]:
        allowed["title"] = fields["title"]
    if "last_uids" in fields:
        allowed["last_uids"] = json.dumps(fields["last_uids"])
    if "last_record_ids" in fields:
        allowed["last_record_ids"] = json.dumps(fields["last_record_ids"])
    if "last_proposal_id" in fields:
        allowed["last_proposal_id"] = fields["last_proposal_id"]
    if "context" in fields:
        allowed["context"] = json.dumps(fields["context"] or {})
    if not allowed:
        return
    assignments = ", ".join(f"{key} = ?" for key in allowed)
    with connect() as connection:
        connection.execute(
            f"UPDATE sessions SET {assignments} WHERE id = ?",
            [*allowed.values(), session_id],
        )


def _session(row: sqlite3.Row) -> dict:
    return {
        "id": row["id"],
        "title": row["title"],
        "created_at": row["created_at"],
        "last_uids": json.loads(row["last_uids"] or "[]"),
        "last_record_ids": json.loads(row["last_record_ids"] or "[]"),
        "last_proposal_id": row["last_proposal_id"],
        "context": json.loads(row["context"] or "{}") if "context" in row.keys() else {},
    }


def add_message(session_id: str, role: str, content: str, payload: dict | None = None) -> dict:
    message_id = str(uuid.uuid4())
    created = _now()
    encoded = json.dumps(payload or {})
    with connect() as connection:
        connection.execute(
            "INSERT INTO messages (id, session_id, role, content, payload, created_at) VALUES (?, ?, ?, ?, ?, ?)",
            (message_id, session_id, role, content, encoded, created),
        )
    return {
        "id": message_id,
        "session_id": session_id,
        "role": role,
        "content": content,
        "payload": payload or {},
        "created_at": created,
    }


def list_messages(session_id: str) -> list[dict]:
    with connect() as connection:
        found = connection.execute(
            "SELECT * FROM messages WHERE session_id = ? ORDER BY created_at, rowid",
            (session_id,),
        ).fetchall()
        proposals = {
            row["id"]: row["status"]
            for row in connection.execute("SELECT id, status FROM proposals").fetchall()
        }
    messages = []
    for row in found:
        payload = json.loads(row["payload"] or "{}")
        blocks = payload.get("blocks") or []
        for block in blocks:
            proposal = block.get("proposal") if isinstance(block, dict) else None
            if proposal and proposal.get("id") in proposals:
                proposal["status"] = proposals[proposal["id"]]
                proposal["approve_enabled"] = proposal["status"] == "pending" and proposal.get("mode") == "auto"
        messages.append(
            {
                "id": row["id"],
                "session_id": row["session_id"],
                "role": row["role"],
                "content": row["content"],
                "payload": payload,
                "created_at": row["created_at"],
            }
        )
    return messages


def save_proposal(session_id: str | None, row: dict, proposal: dict, digest: str) -> dict:
    existing = find_open_proposal(row["uid"], digest)
    if existing and existing["mode"] == proposal["mode"]:
        return existing
    proposal_id = str(uuid.uuid4())
    created = _now()
    stored = {**proposal, "id": proposal_id}
    with connect() as connection:
        connection.execute(
            """
            INSERT INTO proposals (id, session_id, uid, record_id, mode, status, payload, row_hash, created_at, resolved_at)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, NULL)
            """,
            (
                proposal_id,
                session_id,
                row.get("uid"),
                proposal.get("record_id"),
                proposal.get("mode"),
                proposal.get("status"),
                json.dumps(stored),
                digest,
                created,
            ),
        )
    return get_proposal(proposal_id)


def find_open_proposal(uid: int, digest: str) -> dict | None:
    with connect() as connection:
        found = connection.execute(
            """
            SELECT * FROM proposals
            WHERE uid = ? AND row_hash = ? AND status IN ('pending', 'manual', 'none')
            ORDER BY created_at DESC LIMIT 1
            """,
            (uid, digest),
        ).fetchone()
    return _proposal(found) if found else None


def get_proposal(proposal_id: str) -> dict | None:
    with connect() as connection:
        found = connection.execute("SELECT * FROM proposals WHERE id = ?", (proposal_id,)).fetchone()
    return _proposal(found) if found else None


def set_proposal_status(proposal_id: str, status: str) -> None:
    with connect() as connection:
        connection.execute(
            "UPDATE proposals SET status = ?, resolved_at = ? WHERE id = ?",
            (status, _now(), proposal_id),
        )
        row = connection.execute("SELECT payload FROM proposals WHERE id = ?", (proposal_id,)).fetchone()
        if row:
            payload = json.loads(row["payload"])
            payload["status"] = status
            payload["approve_enabled"] = False
            connection.execute("UPDATE proposals SET payload = ? WHERE id = ?", (json.dumps(payload), proposal_id))


def _proposal(row: sqlite3.Row | None) -> dict | None:
    if row is None:
        return None
    payload = json.loads(row["payload"])
    payload["status"] = row["status"]
    payload["approve_enabled"] = row["status"] == "pending" and payload.get("mode") == "auto"
    payload["row_hash"] = row["row_hash"]
    payload["session_id"] = row["session_id"]
    return payload


def record_approval(proposal_id: str, uid: int, record_id: str, action: str, before: dict, after: dict | None) -> None:
    with connect() as connection:
        connection.execute(
            """
            INSERT INTO approvals (id, proposal_id, uid, record_id, action, before_json, after_json, created_at)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                str(uuid.uuid4()),
                proposal_id,
                uid,
                record_id,
                action,
                json.dumps(before),
                json.dumps(after) if after is not None else None,
                _now(),
            ),
        )


def approved_uids() -> set[int]:
    with connect() as connection:
        found = connection.execute(
            "SELECT DISTINCT uid FROM approvals WHERE action = 'approve' AND uid IS NOT NULL"
        ).fetchall()
    return {row["uid"] for row in found}
