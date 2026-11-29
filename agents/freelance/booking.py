"""
agents/freelance/booking.py
Appointments table, free-slot search and slot validation for discovery calls.
"""

import threading
from datetime import date, datetime, time, timedelta

from core import store

from . import config as cfg

_lock = threading.Lock()


def init() -> None:
    with _lock, store.get_conn() as c:
        c.execute("""CREATE TABLE IF NOT EXISTS appointments (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            wa_id TEXT NOT NULL,
            name TEXT,
            service TEXT,
            start_at TEXT NOT NULL,
            duration_min INTEGER NOT NULL DEFAULT 30,
            status TEXT NOT NULL DEFAULT 'booked',
            notes TEXT,
            created_at TEXT)""")
        c.execute("CREATE INDEX IF NOT EXISTS idx_appt_wa ON appointments (wa_id, status)")


# ---- formatting ----

def fmt_time(dt: datetime) -> str:
    h = dt.hour % 12 or 12
    return f"{h}:{dt.minute:02d}{'am' if dt.hour < 12 else 'pm'}"


def fmt_dt(dt: datetime) -> str:
    return f"{dt:%a} {dt.day} {dt:%b}, {fmt_time(dt)}"


def fmt_day(d: date) -> str:
    return f"{d:%a} {d.day} {d:%b}"


# ---- reads ----

def _rows(sql, args=()):
    with store.get_conn() as c:
        return [dict(r) for r in c.execute(sql, args).fetchall()]


def _booked(exclude_id=None):
    out = []
    for r in _rows("SELECT id, start_at, duration_min FROM appointments WHERE status='booked'"):
        if exclude_id and r["id"] == exclude_id:
            continue
        s = datetime.fromisoformat(r["start_at"]).astimezone(cfg.TZ)
        out.append((s, s + timedelta(minutes=r["duration_min"] or cfg.CALL_MIN)))
    return out


def get(appt_id: int):
    rows = _rows("SELECT * FROM appointments WHERE id=?", (appt_id,))
    return rows[0] if rows else None


def upcoming(wa_id: str):
    """The person's next booked appointment (dict with start as datetime), or None."""
    now = cfg.now()
    best = None
    for r in _rows("SELECT * FROM appointments WHERE wa_id=? AND status='booked'", (wa_id,)):
        r["start"] = datetime.fromisoformat(r["start_at"]).astimezone(cfg.TZ)
        if r["start"] > now and (best is None or r["start"] < best["start"]):
            best = r
    return best


# ---- slots ----

def _day_slots(d: date):
    t = datetime.combine(d, time(cfg.OPEN_HOUR), cfg.TZ)
    end = datetime.combine(d, time(cfg.CLOSE_HOUR), cfg.TZ)
    while t + timedelta(minutes=cfg.CALL_MIN) <= end:
        yield t
        t += timedelta(minutes=cfg.SLOT_MIN)


def _clashes(start, booked):
    end = start + timedelta(minutes=cfg.CALL_MIN)
    return any(start < b_end and b_start < end for b_start, b_end in booked)


def _earliest():
    return cfg.now() + timedelta(minutes=cfg.MIN_NOTICE_MIN)


def _last_day():
    return cfg.now().date() + timedelta(days=cfg.MAX_DAYS_AHEAD)


def day_free(d: date, exclude_id=None, window=None):
    """Free slots on one day. window: None/'any', 'morning' (before 12) or 'afternoon' (12 onwards)."""
    if d.weekday() not in cfg.WORKDAYS or d > _last_day():
        return []
    booked, earliest = _booked(exclude_id), _earliest()
    out = []
    for s in _day_slots(d):
        if window == "morning" and s.hour >= 12:
            continue
        if window == "afternoon" and s.hour < 12:
            continue
        if s >= earliest and not _clashes(s, booked):
            out.append(s)
    return out


def free_slots(start, n: int = 3, exclude_id=None):
    """Next n free slots on or after `start` (a date or datetime), searching up to MAX_DAYS_AHEAD."""
    if isinstance(start, datetime):
        start_dt = start if start.tzinfo else start.replace(tzinfo=cfg.TZ)
        d = start_dt.astimezone(cfg.TZ).date()
    else:
        d = start
        start_dt = datetime.combine(d, time(0), cfg.TZ)
    d = max(d, cfg.now().date())
    out = []
    while d <= _last_day() and len(out) < n:
        out += [s for s in day_free(d, exclude_id) if s >= start_dt][: n - len(out)]
        d += timedelta(days=1)
    return out


def check_slot(dt: datetime, exclude_id=None):
    """None if the slot is bookable, otherwise a short reason to show the customer."""
    if dt < _earliest():
        return "That time has already passed or is too soon for me to book."
    if dt.date() > _last_day():
        return f"I can only book up to {cfg.MAX_DAYS_AHEAD} days ahead."
    if dt.weekday() not in cfg.WORKDAYS:
        return "Calls are Monday to Friday only."
    open_t = datetime.combine(dt.date(), time(cfg.OPEN_HOUR), cfg.TZ)
    close_t = datetime.combine(dt.date(), time(cfg.CLOSE_HOUR), cfg.TZ)
    if dt < open_t or dt + timedelta(minutes=cfg.CALL_MIN) > close_t:
        return f"Calls run {cfg.OPEN_HOUR}am to {cfg.CLOSE_HOUR - 12}pm Melbourne time."
    if dt.minute % cfg.SLOT_MIN or dt.second:
        return "Calls start on the hour or half hour."
    if _clashes(dt, _booked(exclude_id)):
        return "Sorry, that time is already taken."
    return None


# ---- writes ----

def create(wa_id, name, service, start: datetime, notes=None):
    """Insert a booking. Returns the new id, or None if the slot got taken in the meantime."""
    with _lock:
        if check_slot(start):
            return None
        with store.get_conn() as c:
            cur = c.execute(
                "INSERT INTO appointments (wa_id, name, service, start_at, duration_min, status, notes, created_at) "
                "VALUES (?,?,?,?,?,?,?,?)",
                (wa_id, name, service, start.isoformat(), cfg.CALL_MIN, "booked", notes, store.now()))
            return cur.lastrowid


def move(appt_id: int, start: datetime) -> bool:
    with _lock:
        if check_slot(start, exclude_id=appt_id):
            return False
        with store.get_conn() as c:
            c.execute("UPDATE appointments SET start_at=? WHERE id=?", (start.isoformat(), appt_id))
        return True


def cancel(appt_id: int) -> None:
    with _lock, store.get_conn() as c:
        c.execute("UPDATE appointments SET status='cancelled' WHERE id=?", (appt_id,))
