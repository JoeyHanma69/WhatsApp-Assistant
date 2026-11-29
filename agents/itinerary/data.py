"""
agents/itinerary/data.py
SQLite tables, demo seed data and time helpers for the itinerary agent.

Times are stored as UTC ISO strings (so string order == time order) and shown
to clients in Australia/Melbourne time.

Tables (all prefixed itin_ so they never clash with the other agent):
  itin_trips      one row per booked trip (ref like SCI1001 + client full name)
  itin_links      which WhatsApp numbers are verified for which trip
  itin_items      hotel / taxi / restaurant / event items, each time-locked
  itin_reminders  which reminder stage has gone out for which item
  itin_requests   change / cancel / handoff requests captured for the team
"""

import re
from datetime import datetime, timedelta, timezone
from zoneinfo import ZoneInfo

from core import store
from agents.itinerary.facts import FACTS

MEL = ZoneInfo("Australia/Melbourne")
KINDS = ("hotel", "taxi", "restaurant", "event")


# ── time helpers ─────────────────────────────────────────────────────────────
def now_utc() -> datetime:
    return datetime.now(timezone.utc)


def to_utc(dt: datetime) -> datetime:
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(timezone.utc)


def iso(dt: datetime) -> str:
    return to_utc(dt).isoformat(timespec="seconds")


def parse(s: str) -> datetime:
    return to_utc(datetime.fromisoformat(s))


def fmt_time(dt: datetime) -> str:
    """3:40pm"""
    d = dt.astimezone(MEL)
    h = d.hour % 12 or 12
    return f"{h}:{d.minute:02d}{'am' if d.hour < 12 else 'pm'}"


def fmt_when(dt: datetime, now: datetime = None) -> str:
    """'today 3:40pm', 'tomorrow 9:00am' or 'Mon 1 Dec, 7:30pm' (Melbourne time)."""
    d = dt.astimezone(MEL)
    today = (now or now_utc()).astimezone(MEL).date()
    if d.date() == today:
        return f"today {fmt_time(dt)}"
    if d.date() == today + timedelta(days=1):
        return f"tomorrow {fmt_time(dt)}"
    return f"{d.strftime('%a')} {d.day} {d.strftime('%b')}, {fmt_time(dt)}"


def fmt_minutes(mins: float) -> str:
    m = int(round(mins))
    if m < 60:
        return f"{m} min"
    if m < 24 * 60:
        h, r = divmod(m, 60)
        return f"{h}h {r}m" if r else f"{h}h"
    d, r = divmod(m, 24 * 60)
    h = r // 60
    return f"{d} day{'s' if d > 1 else ''}" + (f" {h}h" if h else "")


def hold_until(item: dict) -> datetime:
    """Last moment the vendor holds this item. After this it's forfeited."""
    start = item["starts"]
    if item["kind"] == "hotel":
        local = start.astimezone(MEL)
        cutoff = local.replace(hour=FACTS["hotel_hold_hour"], minute=0, second=0, microsecond=0)
        if local < cutoff:
            return to_utc(cutoff)
    return start + timedelta(minutes=FACTS["grace_minutes"].get(item["kind"], 0))


def hold_rule(item: dict) -> str:
    kind = item["kind"]
    g = FACTS["grace_minutes"].get(kind, 0)
    if kind == "hotel" and item["starts"].astimezone(MEL).hour >= FACTS["hotel_hold_hour"]:
        return f"your late arrival is flagged and the room is held until {fmt_time(hold_until(item))}"
    return {
        "taxi": f"the driver waits {g} min, then leaves",
        "restaurant": f"they hold the table for {g} min",
        "event": "doors close at the start time and late entry isn't guaranteed",
        "hotel": f"the room is held until {FACTS['hotel_hold_hour'] - 12}pm unless we've flagged a late arrival",
    }.get(kind, "")


# ── schema + seed ────────────────────────────────────────────────────────────
def init_db():
    with store._lock, store.get_conn() as c:
        c.executescript("""
        CREATE TABLE IF NOT EXISTS itin_trips (
            ref TEXT PRIMARY KEY, full_name TEXT NOT NULL, title TEXT,
            start_date TEXT, end_date TEXT, is_demo INTEGER DEFAULT 0);
        CREATE TABLE IF NOT EXISTS itin_links (
            wa_id TEXT PRIMARY KEY, ref TEXT NOT NULL, linked_at TEXT);
        CREATE TABLE IF NOT EXISTS itin_items (
            id INTEGER PRIMARY KEY AUTOINCREMENT, ref TEXT NOT NULL,
            kind TEXT NOT NULL, title TEXT NOT NULL, starts_at TEXT NOT NULL,
            location TEXT, details TEXT, status TEXT DEFAULT 'booked',
            confirmed_at TEXT);
        CREATE TABLE IF NOT EXISTS itin_reminders (
            item_id INTEGER, stage TEXT, sent_at TEXT, wa_id TEXT,
            PRIMARY KEY (item_id, stage, wa_id));
        CREATE TABLE IF NOT EXISTS itin_requests (
            id INTEGER PRIMARY KEY AUTOINCREMENT, ref TEXT, wa_id TEXT,
            kind TEXT, item_id INTEGER, text TEXT, created_at TEXT);
        CREATE INDEX IF NOT EXISTS itin_items_ref ON itin_items(ref, starts_at);
        """)


# Demo data, always built around "now" so the demo has upcoming items.
# Item time is either minutes from now (int), or (days from today, "HH:MM")
# in Melbourne time; a clock time that's already passed rolls to the next day.
# Edit freely: (ref, full name, trip title, linked wa_id or None, [items]).
SEED = [
    ("SCI1001", "Mia Thompson", "Melbourne & Great Ocean Road, 4 nights", "61400000101", [
        ("taxi", "Airport transfer to hotel", 45, "Melbourne Airport T2, arrivals door 4",
         "Driver holds a Southern Compass sign. Silver Toyota Camry."),
        ("hotel", "Check-in, The Larkspur Hotel", (0, "15:00"), "48 Little Bourke St, Melbourne", "2 nights, breakfast included."),
        ("restaurant", "Dinner at Ember & Vine", (0, "19:30"), "15 Hardware Lane, Melbourne", "Table for 2."),
        ("event", "Laneway Comedy Night", (1, "20:00"), "The Laneway Theatre, 9 Degraves St", "2 named tickets."),
        ("taxi", "Pickup for Great Ocean Road day tour", (2, "07:30"), "The Larkspur Hotel lobby", "Minibus, look for the green Southern Compass van."),
    ]),
    ("SCI1002", "Daniel Nguyen", "Melbourne food weekend, 2 nights", "61400000102", [
        ("restaurant", "Lunch at Tidewater Dumpling House", 90, "212 Russell St, Melbourne", "Table for 3."),
        ("event", "Night market food tour", (0, "18:00"), "Meet at the Queen Vic Market clock", "3 named tickets."),
        ("taxi", "Transfer to Yarra Valley winery", (1, "10:00"), "Hotel Ashgrove front entrance", "Black Kia Carnival."),
        ("hotel", "Check-in, Yarra Ridge Lodge", (2, "15:00"), "88 Ridge Rd, Healesville", "1 night."),
    ]),
    ("SCI1003", "Aisha Rahman", "Melbourne arts trip, 3 nights", None, [
        ("hotel", "Check-in, Hotel Ashgrove", (0, "15:00"), "301 Flinders Lane, Melbourne", "3 nights."),
        ("taxi", "Transfer to gallery tour", (1, "09:30"), "Hotel Ashgrove front entrance", "White Hyundai Ioniq."),
        ("event", "Contemporary dance, opening night", (1, "19:30"), "Southbank Arts Hall, Sturt St", "1 named ticket."),
    ]),
    ("SCI1004", "Tom O'Connor", "Melbourne sport weekend, 2 nights", "61400000104", [
        ("event", "Twilight tennis exhibition", 25, "Riverside Courts, Olympic Blvd", "2 named tickets, Gate C."),
        ("taxi", "Transfer to hotel after tennis", 180, "Riverside Courts, Gate C taxi rank", "Grey Toyota RAV4."),
        ("restaurant", "Dinner at The Gaslight Grill", (1, "19:00"), "77 Spring St, Melbourne", "Table for 2."),
    ]),
]


def _round_up(dt: datetime, minutes: int = 5) -> datetime:
    dt = dt.replace(second=0, microsecond=0)
    return dt + timedelta(minutes=(-dt.minute) % minutes)


def _seed_time(spec, now: datetime) -> datetime:
    if isinstance(spec, int):
        return _round_up(now) + timedelta(minutes=spec)
    days, hhmm = spec
    h, m = map(int, hhmm.split(":"))
    local_day = now.astimezone(MEL).date() + timedelta(days=days)
    dt = to_utc(datetime(local_day.year, local_day.month, local_day.day, h, m, tzinfo=MEL))
    if dt <= now + timedelta(minutes=60):
        dt += timedelta(days=1)
    return dt


def seed(now: datetime = None):
    """Insert demo trips once. If the demo items have all gone stale (every one
    is in the past), rebuild their times around now. Real trips are never touched."""
    now = to_utc(now or now_utc())
    with store._lock, store.get_conn() as c:
        demo = c.execute("SELECT COUNT(*) n FROM itin_trips WHERE is_demo=1").fetchone()["n"]
        if demo:
            latest = c.execute("SELECT MAX(i.starts_at) m FROM itin_items i JOIN itin_trips t "
                               "ON t.ref=i.ref WHERE t.is_demo=1").fetchone()["m"]
            if latest and latest > iso(now):
                return  # demo still has upcoming items, leave it alone
            refs = [r["ref"] for r in c.execute("SELECT ref FROM itin_trips WHERE is_demo=1")]
            q = ",".join("?" * len(refs))
            c.execute(f"DELETE FROM itin_reminders WHERE item_id IN (SELECT id FROM itin_items WHERE ref IN ({q}))", refs)
            c.execute(f"DELETE FROM itin_items WHERE ref IN ({q})", refs)
            c.execute(f"DELETE FROM itin_trips WHERE ref IN ({q})", refs)
        for ref, name, title, wa_id, items in SEED:
            times = [_seed_time(spec, now) for _, _, spec, _, _ in items]
            c.execute("INSERT OR REPLACE INTO itin_trips (ref, full_name, title, start_date, end_date, is_demo) "
                      "VALUES (?,?,?,?,?,1)",
                      (ref, name, title, min(times).astimezone(MEL).date().isoformat(),
                       max(times).astimezone(MEL).date().isoformat()))
            if wa_id:
                c.execute("INSERT OR IGNORE INTO itin_links (wa_id, ref, linked_at) VALUES (?,?,?)",
                          (wa_id, ref, iso(now)))
            for (kind, ititle, _, loc, details), when in zip(items, times):
                c.execute("INSERT INTO itin_items (ref, kind, title, starts_at, location, details) "
                          "VALUES (?,?,?,?,?,?)",
                          (ref, kind, ititle, iso(when), loc, details))


# ── queries ──────────────────────────────────────────────────────────────────
_REF_RE = re.compile(r"\bSCI[\s-]?(\d{3,6})\b", re.IGNORECASE)


def find_ref(text: str):
    m = _REF_RE.search(text or "")
    return f"SCI{m.group(1)}" if m else None


def _tokens(s: str) -> list:
    s = (s or "").lower().replace("’", "'").replace("'", "")
    return re.findall(r"[a-z0-9]+", s)


def verify(ref: str, text: str):
    """Trip dict only if the ref exists AND every part of its full name appears
    as a whole word in text. None otherwise; callers must not tell the two apart."""
    with store.get_conn() as c:
        row = c.execute("SELECT * FROM itin_trips WHERE ref=?", ((ref or "").upper(),)).fetchone()
    if not row:
        return None
    words = set(_tokens(_REF_RE.sub(" ", text or "")))
    need = _tokens(row["full_name"])
    return dict(row) if need and all(t in words for t in need) else None


def link(wa_id: str, ref: str):
    with store._lock, store.get_conn() as c:
        c.execute("INSERT INTO itin_links (wa_id, ref, linked_at) VALUES (?,?,?) "
                  "ON CONFLICT(wa_id) DO UPDATE SET ref=excluded.ref, linked_at=excluded.linked_at",
                  (wa_id, ref, iso(now_utc())))


def trip_for(wa_id: str):
    with store.get_conn() as c:
        row = c.execute("SELECT t.* FROM itin_links l JOIN itin_trips t ON t.ref=l.ref "
                        "WHERE l.wa_id=?", (wa_id,)).fetchone()
    return dict(row) if row else None


def _item(row) -> dict:
    d = dict(row)
    d["starts"] = parse(d["starts_at"])
    d["hold_until"] = hold_until(d)
    return d


def items(ref: str) -> list:
    with store.get_conn() as c:
        rows = c.execute("SELECT * FROM itin_items WHERE ref=? ORDER BY starts_at", (ref,)).fetchall()
    return [_item(r) for r in rows]


def get_item(item_id: int):
    with store.get_conn() as c:
        row = c.execute("SELECT * FROM itin_items WHERE id=?", (item_id,)).fetchone()
    return _item(row) if row else None


def upcoming(ref: str, now: datetime = None, kind: str = None) -> list:
    """Items not yet forfeited (still before their hold-until time), soonest first."""
    now = to_utc(now or now_utc())
    return [i for i in items(ref)
            if i["hold_until"] >= now and i["status"] != "cancelled" and (kind is None or i["kind"] == kind)]


def confirm(item_id: int):
    with store._lock, store.get_conn() as c:
        c.execute("UPDATE itin_items SET status='confirmed', confirmed_at=? WHERE id=?",
                  (iso(now_utc()), item_id))


def add_request(ref, wa_id, kind, item_id, text):
    with store._lock, store.get_conn() as c:
        c.execute("INSERT INTO itin_requests (ref, wa_id, kind, item_id, text, created_at) VALUES (?,?,?,?,?,?)",
                  (ref, wa_id, kind, item_id, text, iso(now_utc())))


def linked_numbers(ref: str) -> list:
    with store.get_conn() as c:
        return [r["wa_id"] for r in c.execute("SELECT wa_id FROM itin_links WHERE ref=?", (ref,))]


def reminder_sent(item_id: int, stage: str, wa_id: str) -> bool:
    with store.get_conn() as c:
        return c.execute("SELECT 1 FROM itin_reminders WHERE item_id=? AND stage=? AND wa_id=?",
                         (item_id, stage, wa_id)).fetchone() is not None


def mark_reminder(item_id: int, stage: str, wa_id: str, sent_at: datetime):
    with store._lock, store.get_conn() as c:
        c.execute("INSERT OR IGNORE INTO itin_reminders (item_id, stage, sent_at, wa_id) VALUES (?,?,?,?)",
                  (item_id, stage, iso(sent_at), wa_id))


def all_live_items(now: datetime, horizon_min: int) -> list:
    """Items starting between now and now+horizon, on trips with a linked number."""
    end = iso(now + timedelta(minutes=horizon_min))
    with store.get_conn() as c:
        rows = c.execute("SELECT * FROM itin_items WHERE starts_at > ? AND starts_at <= ? "
                         "AND status != 'cancelled' AND ref IN (SELECT ref FROM itin_links) "
                         "ORDER BY starts_at", (iso(now), end)).fetchall()
    return [_item(r) for r in rows]
