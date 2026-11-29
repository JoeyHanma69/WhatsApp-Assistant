"""
agents/freelance/agent.py
WhatsApp assistant for Joey's freelance business.

The booking flow is a plain state machine (no LLM). The LLM, when enabled,
is only used to answer questions from the FACTS block in config.py.
"""

import re
from datetime import date, datetime

from core import llm, notify, store

from . import booking
from . import config as cfg
from .timeparse import parse_date, parse_datetime

A = cfg.AGENT_NAME
B = cfg.BUSINESS_NAME
J = cfg.OWNER_NAME

NON_TEXT = "Sorry, I can only read text messages for now. Could you type it out for me?"

YES = {"yes", "y", "yep", "yeah", "yea", "yup", "sure", "ok", "okay", "confirm", "correct", "sounds good",
       "perfect", "great", "go ahead", "do it", "yes please", "that works", "all good"}
NO = {"no", "n", "nope", "nah", "not really", "change", "different time", "another time", "no thanks"}
STOP = {"cancel", "stop", "quit", "exit", "nevermind", "never mind", "forget it", "start over", "restart"}

RE_GREETING = re.compile(r"^(hi|hey|hello|hiya|heya|g'?day|good (morning|afternoon|evening)|yo|howdy|morning)\b")
RE_THANKS = re.compile(r"^(thanks|thank you|thx|ty|cheers|ta|ok|okay|cool|great|awesome|no worries|all good|"
                       r"sounds good|perfect|nice)\b[ a-z]*$")
RE_HUMAN = re.compile(r"\b(human|real person|actual person|someone real|(speak|talk|chat) (to|with) (joey|someone|a person)|"
                      r"call me|ring me|complain|complaint|urgent|urgently|emergency|not happy|unhappy|disappointed|"
                      r"terrible|angry|refund|manager)\b")
RE_UPSET = re.compile(r"\b(complain|complaint|not happy|unhappy|disappointed|terrible|angry|refund)\b")
RE_URGENT = re.compile(r"\b(urgent|urgently|emergency)\b")
RE_CANCEL_BOOKING = re.compile(r"\bcancel\b.*\b(booking|appointment|call|meeting)\b")
RE_MY_BOOKING = re.compile(r"\b(my|our) (booking|appointment|call|meeting)\b(?! system)|when is (my|the) call|"
                           r"\bdo i have (a|an) (booking|appointment|call)\b")
RE_RESCHEDULE = re.compile(r"\b(reschedule|re-schedule|rebook|move|change)\b.*\b(booking|appointment|call|meeting|time)\b|"
                           r"^reschedule\b")
RE_BOOK = re.compile(r"\bbook\b|\bmake a booking\b|\bappointment\b|\b(schedule|arrange|set up|organise|organize|have|"
                     r"want|like|keen on|get) (a|the) (free )?(discovery )?(call|chat|meeting)\b")


# ---------------- helpers ----------------

def _norm(text):
    return re.sub(r"\s+", " ", text.lower()).strip(" .!")


def _first(name):
    return (name or "").strip().split(" ")[0] if name else ""


def _phone(wa_id):
    return f"+{wa_id}" if wa_id.isdigit() else wa_id


def _reset(state):
    """Drop the current flow but keep the 'greeted' flag and the name we learned."""
    return {k: state[k] for k in ("greeted", "known_name") if k in state}


def _clear_flow(state):
    """Reset the flow in place (keeps greeted / known_name)."""
    keep = _reset(state)
    state.clear()
    state.update(keep)


def _save(wa_id, state):
    store.set_state(A, wa_id, state)


def _who(state, name):
    return state.get("name") or state.get("known_name") or name or "Unknown"


def _menu():
    return "Reply 1 for services, 2 for common questions, or 3 to book a free 30-min call with Joey."


def _intro(name):
    hi = f"Hi {_first(name)}, thanks" if name else "Hi, thanks"
    return (f"{hi} for getting in touch with {B}.\n"
            f"I'm Joey's assistant. Joey builds websites, web apps and booking systems for small businesses in Melbourne.\n"
            f"{_menu()}")


def _services_text():
    lines = "\n".join(f"- {s}" for s in cfg.fact("services").splitlines())
    return f"Here's what Joey does:\n{lines}\n\nWant to talk it through? Reply 3 to book a free 30-min call."


def _faq_menu():
    return ("Ask me anything. Common ones:\n"
            "- How much does it cost?\n"
            "- How does it work?\n"
            "- How long does a website take?\n"
            "- What have you built?")


# ---------------- questions ----------------

def _system_prompt():
    return (
        f"You are the WhatsApp assistant for {B}, Joey's freelance web development business.\n"
        "Answer ONLY from the facts below. Never make up prices, timelines, payment terms or anything else.\n"
        "If the facts don't answer the question, reply with exactly the word UNKNOWN and nothing else.\n"
        "Write like a normal person texting: short (1-3 sentences), plain words, no markdown headers, "
        "no sales talk, no emoji. If they want to book a call, tell them to reply 3.\n\n"
        f"FACTS:\n{cfg.facts_text()}"
    )


def _match_faq(t):
    for key, words in cfg.FAQ_KEYWORDS:
        if any(w in t for w in words) and cfg.fact(key):
            return key
    return None


def _canned(key):
    if key == "services":
        return _services_text()
    text = cfg.fact(key)
    if key == "pricing":
        text += "\nIf you'd like a quote, reply 3 to book the call."
    elif key == "timelines":
        text += "\nThe free discovery call is the quickest way to get a proper answer. Reply 3 to book."
    elif key == "work":
        text += f"\nThat was {J}'s first client project with {B}."
    return text


def _clean_llm(out):
    out = re.sub(r"^\s*#+\s*", "", out, flags=re.M)
    return out.replace("**", "*").strip()


def _unknown(wa_id, text, state, name):
    notify.notify_owner(A, f"Question I couldn't answer from {_who(state, name)} ({_phone(wa_id)}): {text}")
    return f"I'm not sure on that one, so I've passed it to {J}. He'll get back to you here."


def answer_question(wa_id, text, state, name):
    t = _norm(text)
    if llm.enabled():
        hist = [m for m in store.history(A, wa_id)]
        if not hist or hist[-1]["role"] != "user" or hist[-1]["content"] != text:
            hist.append({"role": "user", "content": text})
        while hist and hist[0]["role"] != "user":
            hist.pop(0)
        out = llm.chat(_system_prompt(), hist)
        if out:
            if out.strip().upper().startswith("UNKNOWN"):
                return _unknown(wa_id, text, state, name)
            return _clean_llm(out)
    key = _match_faq(t)
    if key:
        return _canned(key)
    return _unknown(wa_id, text, state, name)


def _escalate(wa_id, text, state, name):
    t = _norm(text)
    tag = "URGENT" if RE_URGENT.search(t) else ("COMPLAINT" if RE_UPSET.search(t) else "Wants a person")
    notify.notify_owner(A, f"{tag}: {_who(state, name)} ({_phone(wa_id)}) said: {text}")
    if RE_UPSET.search(t):
        return f"Sorry to hear that. I've flagged it with {J} and he'll reply to you personally as soon as he can."
    return f"No worries, I've let {J} know. He'll reply to you personally here as soon as he can."


# ---------------- booking flow ----------------

def _ask_service(first):
    opts = "\n".join(f"{i}. {s}" for i, s in enumerate(cfg.SERVICES, 1))
    lead = f"Thanks {first}. " if first else ""
    return f"{lead}What do you need help with?\n{opts}\nReply with a number, or describe it in a few words."


def _ask_date():
    return ("What day suits for the call? Calls are Mon-Fri, 9am-5pm Melbourne time.\n"
            "You can say things like tomorrow, next tuesday or 3 Dec.")


def _ask_time(d):
    return (f"What time on {booking.fmt_day(d)}? e.g. 10am or 2:30pm.\n"
            "Or say morning or afternoon and I'll list what's free.")


def _offer(state, slots, lead):
    if not slots:
        state["offered"] = []
        return f"{lead} I couldn't find any free times in the next {cfg.MAX_DAYS_AHEAD} days. {J} will sort it out with you."
    state["offered"] = [s.isoformat() for s in slots]
    opts = "\n".join(f"{i}. {booking.fmt_dt(s)}" for i, s in enumerate(slots, 1))
    nums = " or ".join(str(i) for i in range(1, len(slots) + 1))
    if len(slots) > 2:
        nums = ", ".join(str(i) for i in range(1, len(slots))) + f" or {len(slots)}"
    return f"{lead}\nFree times:\n{opts}\nReply {nums}, or send another day or time."


def _summary(state, start):
    state["start"] = start.isoformat()
    state["step"] = "confirm"
    state.pop("offered", None)
    head = "Here's the new time:" if state.get("resched_id") else "Here's what I've got:"
    return (f"{head}\n"
            f"Name: {state['name']}\n"
            f"Service: {state['service']}\n"
            f"When: {booking.fmt_dt(start)} ({cfg.CALL_MIN} min, Melbourne time)\n\n"
            "Reply YES to confirm, or NO to pick a different time.")


def _pick_offer(state, t):
    m = re.fullmatch(r"(?:option |number |no\.? ?|#)?(\d)", t)
    offered = state.get("offered") or []
    if m and 1 <= int(m[1]) <= len(offered):
        return datetime.fromisoformat(offered[int(m[1]) - 1]).astimezone(cfg.TZ)
    return None


def _try_slot(state, start):
    excl = state.get("resched_id")
    reason = booking.check_slot(start, exclude_id=excl)
    if reason:
        return _offer(state, booking.free_slots(max(start, cfg.now()), 3, excl), reason)
    return _summary(state, start)


def _window_slots(state, d, window):
    excl = state.get("resched_id")
    if window == "evening":
        return _offer(state, booking.free_slots(d, 3, excl),
                      f"Calls run {cfg.OPEN_HOUR}am to {cfg.CLOSE_HOUR - 12}pm Melbourne time.")
    w = None if window == "any" else window
    slots = booking.day_free(d, excl, w)[:6]
    if not slots:
        lead = f"Nothing free {'that ' + window if w else 'that day'}, sorry."
        return _offer(state, booking.free_slots(d, 3, excl), lead)
    state["offered"] = [s.isoformat() for s in slots]
    opts = "\n".join(f"{i}. {booking.fmt_time(s)}" for i, s in enumerate(slots, 1))
    return f"Free on {booking.fmt_day(d)}:\n{opts}\nReply with a number, or send another time."


def _step_date(wa_id, text, t, state, name):
    pick = _pick_offer(state, t)
    if pick:
        return _try_slot(state, pick)
    excl = state.get("resched_id")
    today = cfg.now().date()
    d, tm = parse_datetime(t, today)
    if d is None:
        if tm == "any":
            return _offer(state, booking.free_slots(cfg.now(), 3, excl), "No problem.")
        if "?" in text:
            return answer_question(wa_id, text, state, name) + "\n\nAnyway, " + _ask_date()[0].lower() + _ask_date()[1:]
        return "Sorry, I didn't catch the day. Try something like tomorrow, friday or 3 Dec."
    if d < today:
        return _offer(state, booking.free_slots(today, 3, excl), "That date has already gone.")
    if (d - today).days > cfg.MAX_DAYS_AHEAD:
        return _offer(state, booking.free_slots(today, 3, excl), f"I can only book up to {cfg.MAX_DAYS_AHEAD} days ahead.")
    if d.weekday() not in cfg.WORKDAYS:
        return _offer(state, booking.free_slots(d, 3, excl),
                      f"{booking.fmt_day(d)} is a weekend. Calls are Monday to Friday only.")
    if isinstance(tm, tuple):
        return _try_slot(state, datetime(d.year, d.month, d.day, tm[0], tm[1], tzinfo=cfg.TZ))
    if not booking.day_free(d, excl):
        return _offer(state, booking.free_slots(d, 3, excl), f"{booking.fmt_day(d)} is fully booked, sorry.")
    state["date"] = d.isoformat()
    state["step"] = "time"
    state.pop("offered", None)
    if tm:
        return _window_slots(state, d, tm)
    return _ask_time(d)


def _step_time(wa_id, text, t, state, name):
    pick = _pick_offer(state, t)
    if pick:
        return _try_slot(state, pick)
    d_new, _ = parse_date(t, cfg.now().date())
    if d_new:
        return _step_date(wa_id, text, t, state, name)
    d = date.fromisoformat(state["date"])
    _, tm = parse_datetime(t, d)
    if isinstance(tm, tuple):
        return _try_slot(state, datetime(d.year, d.month, d.day, tm[0], tm[1], tzinfo=cfg.TZ))
    if tm:
        return _window_slots(state, d, tm)
    if "?" in text:
        return answer_question(wa_id, text, state, name) + "\n\n" + _ask_time(d)
    return "Sorry, what time? e.g. 10am, 2:30pm or 14:00. Or say morning or afternoon."


def _step_confirm(wa_id, t, state, name):
    if t in YES or t.startswith("yes"):
        start = datetime.fromisoformat(state["start"]).astimezone(cfg.TZ)
        rid = state.get("resched_id")
        if rid:
            old = booking.get(rid)
            if not booking.move(rid, start):
                state["step"] = "date"
                return _offer(state, booking.free_slots(start, 3, rid), "Sorry, that time just got taken.")
            old_dt = datetime.fromisoformat(old["start_at"]).astimezone(cfg.TZ)
            notify.notify_owner(A, f"Rescheduled: {state['name']} ({_phone(wa_id)}), {state['service']}. "
                                   f"Was {booking.fmt_dt(old_dt)}, now {booking.fmt_dt(start)}.")
            _clear_flow(state)
            return f"Done, your call is now {booking.fmt_dt(start)}. {cfg.CALL_METHOD} then."
        appt_id = booking.create(wa_id, state["name"], state["service"], start)
        if not appt_id:
            state["step"] = "date"
            return _offer(state, booking.free_slots(start, 3), "Sorry, that time just got taken.")
        notify.notify_owner(A, f"New discovery call booked: {state['name']} ({_phone(wa_id)}), "
                               f"{state['service']}, {booking.fmt_dt(start)}.")
        booked_name = state["name"]
        _clear_flow(state)
        state["known_name"] = booked_name
        return (f"You're booked in, {_first(booked_name)}. {cfg.CALL_METHOD} on {booking.fmt_dt(start)} (Melbourne time).\n"
                "If you need to change it, just message 'reschedule' or 'cancel my booking'.")
    if t in NO or t.startswith("no"):
        state["step"] = "date"
        state.pop("start", None)
        return "No worries. What day would suit instead?"
    return "Reply YES to confirm, or NO to pick a different time."


def _start_booking(wa_id, state, name):
    existing = booking.upcoming(wa_id)
    if existing:
        return (f"You've already got a call booked for {booking.fmt_dt(existing['start'])}.\n"
                "Reply 'reschedule' to move it, or 'cancel my booking' to cancel it.")
    state = _reset(state)
    state["flow"] = "book"
    known = state.get("known_name") or name
    if known:
        state["step"] = "name_confirm"
        state["profile_name"] = known
        _save(wa_id, state)
        return f"Sure. Should I put the booking under {known}? Reply yes, or send the name you'd like."
    state["step"] = "name"
    _save(wa_id, state)
    return "Sure. What's your name?"


def _clean_name(text):
    n = re.sub(r"^(my name is|my name's|name is|i'm|im|i am|it's|its|this is|call me)\s+", "", text.strip(), flags=re.I)
    return n.strip(" .!")[:60]


def _match_service(text, t):
    if t.isdigit() and 1 <= int(t) <= len(cfg.SERVICES):
        return cfg.SERVICES[int(t) - 1]
    hints = [("booking or ordering", ["booking", "ordering", "order", "reservation"]),
             ("chatbot", ["chatbot", "chat bot", "whatsapp", "ai", "bot"]),
             ("automation", ["automat", "spreadsheet", "admin", "workflow"]),
             ("fixes", ["fix", "broken", "maintenance", "maintain", "update"]),
             ("web app", ["web app", "app", "portal", "dashboard"]),
             ("website", ["website", "site", "web page", "landing page"])]
    for frag, words in hints:
        if any(w in t for w in words):
            svc = next(s for s in cfg.SERVICES if frag in s.lower())
            return svc if len(text) <= len(svc) + 3 else f"{svc} ({text.strip()[:80]})"
    return text.strip()[:80]


def _flow(wa_id, text, t, state, name):
    step = state.get("step")
    if step == "cancel_confirm":
        if t in YES or t.startswith("yes"):
            appt = booking.get(state["appt_id"])
            booking.cancel(state["appt_id"])
            when = booking.fmt_dt(datetime.fromisoformat(appt["start_at"]).astimezone(cfg.TZ))
            notify.notify_owner(A, f"Cancelled: {appt['name']} ({_phone(wa_id)}), {appt['service']}, was {when}.")
            _clear_flow(state)
            return "Done, your call is cancelled. If you want to book another time, just reply 3."
        _clear_flow(state)
        return "Okay, I've left your booking as it is."

    if step == "name_confirm":
        if t in YES or t.startswith("yes"):
            state["name"] = state["profile_name"]
        else:
            state["name"] = _clean_name(text) or state["profile_name"]
        state["step"] = "service"
        return _ask_service(_first(state["name"]))
    if step == "name":
        if "?" in text:
            return answer_question(wa_id, text, state, name) + "\n\nWhat name should I put the booking under?"
        n = _clean_name(text)
        if not n:
            return "What name should I put the booking under?"
        state["name"] = n
        state["step"] = "service"
        return _ask_service(_first(n))
    if step == "service":
        if "?" in text and not t.isdigit():
            return answer_question(wa_id, text, state, name) + "\n\n" + _ask_service("")
        state["service"] = _match_service(text, t)
        state["step"] = "date"
        return _ask_date()
    if step == "date":
        return _step_date(wa_id, text, t, state, name)
    if step == "time":
        return _step_time(wa_id, text, t, state, name)
    if step == "confirm":
        return _step_confirm(wa_id, t, state, name)
    # unknown step: start over
    _clear_flow(state)
    return _menu()


# ---------------- entry point ----------------

def handle_message(wa_id: str, text: str, name=None) -> str:
    text = (text or "").strip()
    if not text:
        return NON_TEXT
    state = store.get_state(A, wa_id)
    t = _norm(text)
    prefix = ""
    if not state.get("greeted"):
        state["greeted"] = True
        _save(wa_id, state)
        if RE_GREETING.match(t) and len(t.split()) <= 4:
            return _intro(name)
        prefix = f"Hi{' ' + _first(name) if name else ''}, thanks for messaging {B}.\n"
    reply = _route(wa_id, text, t, state, name)
    return prefix + reply


def _route(wa_id, text, t, state, name):
    in_flow = bool(state.get("flow"))

    if in_flow and t in STOP:
        was_cancel = state.get("step") == "cancel_confirm"
        _save(wa_id, _reset(state))
        if was_cancel:
            return "Okay, I've left your booking as it is."
        return "No problem, I've stopped that. Reply 3 any time to book, or just ask me a question."

    if RE_CANCEL_BOOKING.search(t) or (t == "cancel" and not in_flow):
        appt = booking.upcoming(wa_id)
        if not appt:
            _save(wa_id, _reset(state))
            return "You don't have a call booked at the moment. Reply 3 if you'd like to book one."
        state = _reset(state)
        state.update(flow="cancel", step="cancel_confirm", appt_id=appt["id"])
        _save(wa_id, state)
        return f"You're booked for {booking.fmt_dt(appt['start'])}. Want me to cancel it? Reply YES to cancel."

    if RE_MY_BOOKING.search(t) and not RE_RESCHEDULE.search(t):
        appt = booking.upcoming(wa_id)
        if not appt:
            return "You don't have a call booked at the moment. Reply 3 if you'd like to book one."
        return (f"Your call with {J} is {booking.fmt_dt(appt['start'])} (Melbourne time), about: {appt['service']}.\n"
                "Reply 'reschedule' to move it or 'cancel my booking' to cancel.")

    if RE_RESCHEDULE.search(t):
        appt = booking.upcoming(wa_id)
        if not appt:
            return "You don't have a call booked at the moment. Reply 3 if you'd like to book one."
        state = _reset(state)
        state.update(flow="book", step="date", resched_id=appt["id"], name=appt["name"], service=appt["service"])
        _save(wa_id, state)
        return f"Sure. Your call is currently {booking.fmt_dt(appt['start'])}.\n" + _ask_date()

    if RE_HUMAN.search(t):
        reply = _escalate(wa_id, text, state, name)
        _save(wa_id, _reset(state))
        return reply

    if in_flow:
        reply = _flow(wa_id, text, t, state, name)  # mutates state in place
        _save(wa_id, state)
        return reply

    if RE_GREETING.match(t) and len(t.split()) <= 4:
        who = f" {_first(name)}" if name else ""
        return f"Hi{who}, good to hear from you again. {_menu()}"
    if t in {"1", "services", "service"}:
        return _services_text()
    if t in {"2", "faq", "faqs", "questions"}:
        return _faq_menu()
    if t in {"3", "book", "book a call"} or RE_BOOK.search(t):
        return _start_booking(wa_id, state, name)
    if RE_THANKS.match(t) and "?" not in text:
        return "No worries. If anything else comes up, just message here."
    if t in {"menu", "help", "start", "options"}:
        return _menu()
    return answer_question(wa_id, text, state, name)
