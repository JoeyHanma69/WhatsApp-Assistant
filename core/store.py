"""
core/store.py
Tiny SQLite helper shared by both agents.

- Conversation history per (agent, wa_id) for LLM context.
- A JSON "state" blob per (agent, wa_id) for multi-step flows (booking forms).
Agents create their own business tables via get_conn().
"""

import json
import os
import sqlite3
import threading
from datetime import datetime, timezone

_lock = threading.Lock()


def db_path() -> str:
    return os.getenv("DB_PATH", os.path.join(os.path.dirname(__file__), "..", "data", "assistant.db"))


def get_conn() -> sqlite3.Connection:
    conn = sqlite3.connect(db_path(), check_same_thread=False)
    conn.row_factory = sqlite3.Row
    return conn


def init():
    with _lock, get_conn() as c:
        c.execute("""CREATE TABLE IF NOT EXISTS messages (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            agent TEXT, wa_id TEXT, role TEXT, content TEXT, created_at TEXT)""")
        c.execute("""CREATE TABLE IF NOT EXISTS conv_state (
            agent TEXT, wa_id TEXT, state TEXT, PRIMARY KEY (agent, wa_id))""")


def now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def add_message(agent: str, wa_id: str, role: str, content: str):
    with _lock, get_conn() as c:
        c.execute("INSERT INTO messages (agent, wa_id, role, content, created_at) VALUES (?,?,?,?,?)",
                  (agent, wa_id, role, content, now()))


def history(agent: str, wa_id: str, limit: int = 12) -> list:
    with get_conn() as c:
        rows = c.execute("SELECT role, content FROM messages WHERE agent=? AND wa_id=? "
                         "ORDER BY id DESC LIMIT ?", (agent, wa_id, limit)).fetchall()
    return [{"role": r["role"], "content": r["content"]} for r in reversed(rows)]


def get_state(agent: str, wa_id: str) -> dict:
    with get_conn() as c:
        row = c.execute("SELECT state FROM conv_state WHERE agent=? AND wa_id=?", (agent, wa_id)).fetchone()
    return json.loads(row["state"]) if row else {}


def set_state(agent: str, wa_id: str, state: dict):
    with _lock, get_conn() as c:
        c.execute("INSERT INTO conv_state (agent, wa_id, state) VALUES (?,?,?) "
                  "ON CONFLICT(agent, wa_id) DO UPDATE SET state=excluded.state",
                  (agent, wa_id, json.dumps(state)))


def clear_state(agent: str, wa_id: str):
    set_state(agent, wa_id, {})
