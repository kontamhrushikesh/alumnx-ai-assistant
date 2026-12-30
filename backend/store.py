"""Small relational store. A thread revision protects against concurrent chat writes."""
import json
import os
import sqlite3
import uuid
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path

from fastapi import HTTPException

ROOT = Path(__file__).resolve().parents[1]


def now():
    return datetime.now(timezone.utc).isoformat(timespec="microseconds")


@contextmanager
def transaction():
    url = os.getenv("DATABASE_URL")
    if url:
        import psycopg
        db = psycopg.connect(url, connect_timeout=6)
    else:
        path = Path(os.getenv("SQLITE_PATH", str(ROOT / "data" / "chat.sqlite3")))
        path.parent.mkdir(parents=True, exist_ok=True)
        db = sqlite3.connect(path, timeout=8)
        db.execute("PRAGMA foreign_keys=ON")
    try:
        def query(sql, values=()):
            return db.execute(sql.replace("?", "%s") if url else sql, values)
        yield query
        db.commit()
    except Exception:
        db.rollback()
        raise
    finally:
        db.close()


def initialize():
    with transaction() as execute:
        execute("""CREATE TABLE IF NOT EXISTS threads(
              id TEXT PRIMARY KEY, owner TEXT NOT NULL, title TEXT NOT NULL,
              updated TEXT NOT NULL, revision INTEGER NOT NULL DEFAULT 0)""")
        execute("CREATE INDEX IF NOT EXISTS threads_owner ON threads(owner,updated)")
        execute("""CREATE TABLE IF NOT EXISTS messages (
              id TEXT PRIMARY KEY, thread TEXT NOT NULL REFERENCES threads(id) ON DELETE CASCADE,
              position INTEGER NOT NULL, body TEXT NOT NULL, feedback TEXT,
              saved INTEGER NOT NULL DEFAULT 0, UNIQUE(thread,position))""")


def threads(owner, thread_id=None):
    with transaction() as execute:
        sql = """SELECT t.id,t.title,t.updated,t.revision,m.body,m.feedback,m.saved
                 FROM threads t JOIN messages m ON t.id=m.thread WHERE t.owner=?"""
        rows = execute(sql + (" AND t.id=?" if thread_id else "") +
                       " ORDER BY t.updated DESC,t.id,m.position",
                       (owner, thread_id) if thread_id else (owner,))
        out = {}
        for tid, title, updated, revision, msg, rating, saved in rows:
            thread = out.setdefault(tid, dict(id=tid, title=title, updatedAt=updated,
                                              revision=revision, messages=[]))
            thread["messages"].append(dict(json.loads(msg), feedback=rating, saved=bool(saved)))
        if thread_id and not out:
            raise HTTPException(404, "This conversation is unavailable.")
        return list(out.values())


def append(owner, thread, question, response, title):
    tid = thread["id"] if thread else uuid.uuid4().hex
    rev = thread["revision"] if thread else 0
    with transaction() as execute:
        if not thread:
            execute("INSERT INTO threads(id,owner,title,updated) VALUES(?,?,?,?)",
                    (tid, owner, title, now()))
        changed = execute("""UPDATE threads SET revision=revision+1,updated=?
                             WHERE id=? AND owner=? AND revision=?""", (now(), tid, owner, rev))
        if changed.rowcount != 1:
            raise HTTPException(409, "This chat changed. Refresh it and send again.")
        for i, message in enumerate([question, response]):
            message.update(id=uuid.uuid4().hex, createdAt=now())
            execute("INSERT INTO messages(id,thread,position,body) VALUES(?,?,?,?)",
                    (message["id"], tid, 2*rev+i, json.dumps(message, ensure_ascii=False)))
    return threads(owner, tid)[0]


def change(owner, tid, mid=None, field=None, value=None):
    with transaction() as execute:
        if not mid:
            result = execute("DELETE FROM threads WHERE owner=? AND id=?", (owner, tid))
        else:
            assert field in ("saved", "feedback")
            result = execute(f"""UPDATE messages SET {field}=? WHERE thread=? AND id=?
                                 AND position % 2=1
                                 AND thread IN (SELECT id FROM threads WHERE owner=?)""".replace(
                                     "position % 2=1", "mod(position,2)=1" if os.getenv("DATABASE_URL") else "position % 2=1"),
                             (value, tid, mid, owner))
        if result.rowcount != 1:
            raise HTTPException(404, "This conversation or reply is unavailable.")
