"""Shared FDE gateway limits for every user and worker using the same key."""
import hashlib
import json
import math
import os
import time
from contextlib import contextmanager
from datetime import datetime, timedelta, timezone

from . import store

LIMIT_USD = 0.55
REQUESTS_PER_MINUTE = 30
COOLDOWN_SECONDS = 60


def initialize():
    with store.transaction() as execute:
        execute("""CREATE TABLE IF NOT EXISTS fde_budget (
                    key_id TEXT PRIMARY KEY, state TEXT NOT NULL)""")


@contextmanager
def _record(key, *, write):
    """Lock only while reserving or updating. Never hold a lock over an HTTP call."""
    key_id = hashlib.sha256(key.strip().encode()).hexdigest()
    postgres = bool(os.getenv("DATABASE_URL"))
    with store.transaction() as execute:
        if write:
            # SQLite takes its writer lock here, including on a conflicting insert.
            execute("""INSERT INTO fde_budget(key_id, state) VALUES (?, '{}')
                       ON CONFLICT(key_id) DO NOTHING""", (key_id,))
        lock = " FOR UPDATE" if postgres and write else ""
        row = execute("SELECT state FROM fde_budget WHERE key_id=?" + lock, (key_id,)).fetchone()
        state = json.loads(row[0]) if row else {}
        # Read the clock after obtaining the lock. PostgreSQL workers may run on different hosts.
        now = (float(execute("SELECT EXTRACT(EPOCH FROM clock_timestamp())").fetchone()[0])
               if postgres else time.time())
        month = datetime.fromtimestamp(now, timezone.utc).strftime("%Y-%m")
        if state.get("month") != month:
            state.update(month=month, remaining=None, checked=None, pending={}, accrued=0, syncError=False)
            state.pop("lastCheckAttempt", None)
        # The rolling window and cooldown continue across midnight and month boundaries.
        state["requests"] = [t for t in state.get("requests", []) if t > now - 60]
        state["pending"] = {k: v for k, v in state.get("pending", {}).items() if v[0] > now - 60}
        yield state, now
        if write:
            payload = json.dumps(state, separators=(",", ":"), allow_nan=False)
            if payload != row[0]:
                execute("UPDATE fde_budget SET state=? WHERE key_id=?", (payload, key_id))


def _block(state, now, usage=False):
    if state["remaining"] == 0 and not usage:
        start = datetime.fromtimestamp(now, timezone.utc).replace(
            day=1, hour=0, minute=0, second=0, microsecond=0)
        reset = (start + timedelta(days=32)).replace(day=1)
        return "monthly", math.ceil(reset.timestamp() - now)
    if state.get("until", 0) > now:
        return state["reason"], math.ceil(state["until"] - now)
    if len(state["requests"]) >= REQUESTS_PER_MINUTE:
        return "rate", math.ceil(min(state["requests"]) + 60 - now)
    return None, 0


def reserve(key, *, usage=False, min_interval=60, ticket=None, ceiling=0):
    """Return None for an allowed attempt, otherwise the reason to skip it."""
    if not key.strip():
        return "auth"
    with _record(key, write=True) as (state, now):
        if usage and "lastCheckAttempt" in state and now - state["lastCheckAttempt"] < min_interval:
            return "cached"
        reason, _ = _block(state, now, usage)
        if reason:
            return reason
        if ticket:
            if state["remaining"] is None:
                return "upstream"
            committed = state.get("accrued", 0) + sum(v[1] for v in state["pending"].values())
            if committed + ceiling > state["remaining"]:
                return "balance"
            state["pending"][ticket] = [now, ceiling]
        # Count even failed attempts. Concurrent balance checks reuse the last snapshot.
        state["requests"].append(now)
        if usage:
            state["lastCheckAttempt"] = now
    return None


def settle(key, ticket, cost):
    """Replace the in-flight upper estimate with the actual estimate when available."""
    with _record(key, write=True) as (state, _):
        hold = state["pending"].pop(ticket, None)
        if hold:
            state["accrued"] = state.get("accrued", 0) + (hold[1] if cost is None else cost)


def fail(key, reason, *, usage=False):
    """Share gateway backoff across workers. A monthly rejection lasts until reset."""
    if reason not in {"rate", "monthly", "upstream", "auth", "model"}:
        raise ValueError("Unknown gateway failure")
    with _record(key, write=True) as (state, now):
        if reason == "monthly":
            state.update(remaining=0.0, checked=now, syncError=False)
        else:
            state.update(reason=reason, until=now + COOLDOWN_SECONDS)
            if usage:
                state["syncError"] = True


def update_usage(key, remaining_usd):
    """Store only the confirmed USD balance, never gateway response bodies."""
    if isinstance(remaining_usd, bool) or not math.isfinite(remaining_usd):
        raise ValueError("Invalid gateway balance")
    with _record(key, write=True) as (state, now):
        # A delayed usage response must not undo a more recent monthly rejection.
        if state["remaining"] != 0:
            state.update(remaining=max(0.0, min(LIMIT_USD, float(remaining_usd))), checked=now,
                         accrued=0, syncError=False)


def status(key):
    """Read the last known balance without contacting the gateway or consuming quota."""
    with _record(key, write=False) as (state, now):
        reason, seconds = _block(state, now)
        checked = state["checked"]
        return {
            "limitUsd": LIMIT_USD,
            "remainingUsd": state["remaining"],
            "checkedAt": datetime.fromtimestamp(checked, timezone.utc).isoformat() if checked is not None else None,
            "blocked": reason,
            "syncError": state.get("syncError", False),
            "retryAfter": seconds,
            "requestsLastMinute": len(state["requests"]),
        }
