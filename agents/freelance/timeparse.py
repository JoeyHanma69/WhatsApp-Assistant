"""
agents/freelance/timeparse.py
Small stdlib parser for the dates and times people type into WhatsApp.

parse_date("next tuesday", today) -> (date, leftover_text)
parse_time("2:30 pm")             -> (14, 30) | "morning" | "afternoon" | "evening" | "any" | None
parse_datetime(text, today)       -> (date | None, time-result | None)

Dates are Australian style: 3/12 is 3 December.
"""

import re
from datetime import date, timedelta

MONTHS = {"jan": 1, "feb": 2, "mar": 3, "apr": 4, "may": 5, "jun": 6, "jul": 7, "aug": 8,
          "sep": 9, "oct": 10, "nov": 11, "dec": 12}
_MONTH_RE = r"(jan(?:uary)?|feb(?:ruary)?|mar(?:ch)?|apr(?:il)?|may|june?|july?|aug(?:ust)?|sept?(?:ember)?|oct(?:ober)?|nov(?:ember)?|dec(?:ember)?)"

WEEKDAYS = {"monday": 0, "mon": 0, "tuesday": 1, "tues": 1, "tue": 1, "wednesday": 2, "wed": 2,
            "thursday": 3, "thurs": 3, "thur": 3, "thu": 3, "friday": 4, "fri": 4,
            "saturday": 5, "sat": 5, "sunday": 6, "sun": 6}
_WD_RE = "(" + "|".join(sorted(WEEKDAYS, key=len, reverse=True)) + ")"
_ORD = r"(?:st|nd|rd|th)?"


def _mk(y, m, d):
    try:
        return date(y, m, d)
    except ValueError:
        return None


def _year(y):
    if y is None:
        return None
    y = int(y)
    return y + 2000 if y < 100 else y


def _roll(d_m, today, year):
    """Build a date; if no year given and it's already passed, use next year."""
    m, d = d_m
    if year:
        return _mk(year, m, d)
    out = _mk(today.year, m, d)
    if out and out < today:
        out = _mk(today.year + 1, m, d)
    return out


def parse_date(text: str, today: date):
    t = (text or "").lower()

    m = re.search(r"\b(\d{4})-(\d{1,2})-(\d{1,2})\b", t)
    if m:
        return _mk(int(m[1]), int(m[2]), int(m[3])), t[:m.start()] + t[m.end():]

    m = re.search(r"\b(\d{1,2})/(\d{1,2})(?:/(\d{2,4}))?\b", t)
    if m:
        return _roll((int(m[2]), int(m[1])), today, _year(m[3])), t[:m.start()] + t[m.end():]

    m = re.search(r"\b(\d{1,2})" + _ORD + r"\s+(?:of\s+)?" + _MONTH_RE + r"\b(?:,?\s+(\d{4})\b)?", t)
    if m:
        return _roll((MONTHS[m[2][:3]], int(m[1])), today, _year(m[3])), t[:m.start()] + t[m.end():]

    m = re.search(r"\b" + _MONTH_RE + r"\s+(\d{1,2})" + _ORD + r"\b(?:,?\s+(\d{4})\b)?", t)
    if m:
        return _roll((MONTHS[m[1][:3]], int(m[2])), today, _year(m[3])), t[:m.start()] + t[m.end():]

    for pat, days in ((r"\bday after (?:tomorrow|tmrw|tmr)\b", 2), (r"\btoday\b", 0),
                      (r"\b(?:tomorrow|tmrw|tmr|tomoz)\b", 1)):
        m = re.search(pat, t)
        if m:
            return today + timedelta(days=days), t[:m.start()] + t[m.end():]

    m = re.search(r"\bnext week\b", t)
    if m:
        return today + timedelta(days=7 - today.weekday()), t[:m.start()] + t[m.end():]

    m = re.search(r"\b(?:(next|this|coming|on)\s+)?" + _WD_RE + r"\b", t)
    if m:
        delta = (WEEKDAYS[m[2]] - today.weekday()) % 7
        if delta == 0 and m[1] != "this":
            delta = 7
        return today + timedelta(days=delta), t[:m.start()] + t[m.end():]

    return None, t


def parse_time(text: str):
    t = (text or "").lower().strip()

    if re.search(r"\b(noon|midday|lunch ?time)\b", t):
        return (12, 0)

    m = re.search(r"\b(\d{1,2})(?:[:.](\d{2}))?\s*(a\.?m\.?|p\.?m\.?)(?![a-z])", t)
    if m:
        h, mi = int(m[1]), int(m[2] or 0)
        if not (1 <= h <= 12 and mi < 60):
            return None
        if m[3].startswith("p") and h != 12:
            h += 12
        if m[3].startswith("a") and h == 12:
            h = 0
        return (h, mi)

    m = re.search(r"\b([01]?\d|2[0-3])[:.]([0-5]\d)\b", t)
    if m:
        h, mi = int(m[1]), int(m[2])
        if 1 <= h <= 7:  # "2:30" during business hours means the afternoon
            h += 12
        return (h, mi)

    m = re.fullmatch(r"(?:at\s+|about\s+|around\s+|say\s+)?(\d{1,2})\s*(?:o'?clock|ish)?", t)
    if m:
        h = int(m[1])
        if not 1 <= h <= 12:
            return None
        return (h + 12 if h <= 7 else h, 0)

    if re.search(r"\b(morning|mornings)\b", t):
        return "morning"
    if re.search(r"\b(afternoon|arvo)\b", t):
        return "afternoon"
    if re.search(r"\b(evening|tonight|night)\b", t):
        return "evening"
    if re.search(r"\b(any ?time|whenever|earliest|first available|soonest|asap|any)\b", t):
        return "any"
    return None


def parse_datetime(text: str, today: date):
    d, rest = parse_date(text, today)
    rest = re.sub(r"\b(on|at|the|please|pls|maybe|how about|what about|can we do|could we do|works?)\b", " ", rest)
    rest = re.sub(r"[?!,]", " ", rest)
    rest = re.sub(r"\s+", " ", rest).strip()
    return d, (parse_time(rest) if rest else None)
