"""
agents/itinerary/bot.py
handle_message() for Southern Compass Itineraries.

Order of checks (first match wins):
  1. non-text            -> "text only for now"
  2. urgent safety net   -> ESCALATE (always beats everything, even verification)
  3. verification flow   -> ref + full name must match before anything is shown
  4. greeting            -> intro
  5. change / cancel     -> ASSISTED (captured, owner pinged, nothing promised)
  6. confirm             -> mark the next item confirmed
  7. itinerary lookups   -> what's next / today / tomorrow / full plan / my taxi
  8. FAQ                 -> AUTOMATED (LLM from FACTS only, else canned keywords)
  9. anything else       -> handed to a human
"""

import re
from datetime import timedelta

from core import llm, notify, store
from agents.itinerary import data
from agents.itinerary.facts import FACTS, facts_text

AGENT = "itinerary"
MAX_VERIFY_FAILS = 3

# ── keyword sets ─────────────────────────────────────────────────────────────
EMERGENCY_WORDS = (
    "emergency", "ambulance", "hospital", "injured", "injury", "hurt", "bleeding",
    "accident", "unconscious", "collapsed", "chest pain", "can't breathe", "cant breathe",
    "allergic", "anaphylaxis", "seizure", "overdose", "medical", "doctor", "unwell",
    "sick", "danger", "dangerous", "unsafe", "threatened", "attacked", "assaulted",
    "robbed", "police", "fire", "sos", "help me",
)
URGENT_WORDS = (
    "running late", "run late", "i'm late", "im late", "i am late", "be late", "going to be late",
    "gonna be late", "late for", "miss my", "missed my", "about to miss", "going to miss",
    "gonna miss", "won't make it", "wont make it", "not going to make it", "can't make it",
    "cant make it", "stuck in traffic", "stuck", "delayed", "flight is late",
    "didn't show", "didnt show", "no show", "no-show", "not shown up", "hasn't shown",
    "hasnt shown", "hasn't turned up", "hasnt turned up", "didn't turn up", "didnt turn up",
    "hasn't arrived", "hasnt arrived", "driver isn't here", "driver isnt here", "driver not here",
    "no driver", "taxi isn't here", "taxi isnt here", "taxi not here", "no taxi",
    "where is my driver", "where's my driver", "wheres my driver", "left without",
    "locked out", "lost", "can't find", "cant find", "wrong address", "stranded",
    "urgent", "asap", "turned away", "won't let us in", "wont let us in", "room isn't ready",
    "no booking under", "no reservation",
)
GREETINGS = ("hi", "hello", "hey", "hiya", "g'day", "gday", "good morning", "good afternoon",
             "good evening", "start", "menu", "help", "yo")
CHANGE_RE = re.compile(r"\b(change|cancel|cancell?ation|reschedul\w*|postpone|rebook|move|push (it )?back|later (time|slot|booking)|"
                       r"bring (it )?forward|swap|different (time|day|date)|earlier|add (a|an|another)|"
                       r"upgrade|extra (night|person|guest))\b")
POLICY_RE = re.compile(r"\b(how long|wait|hold|policy|policies|refund|allowed|rules?|transferable|insurance|give|someone else|what if|do i need)\b")
ASK_POLICY_RE = re.compile(r"\b(policy|policies|rules|how far in advance|how much notice)\b")
CONFIRM_RE = re.compile(r"^\s*(?:(?:confirm(?:ed)?|yes|yep|yeah|yup|on track|on my way|omw|will be there)\b|👍)")
KIND_WORDS = {
    "taxi": ("taxi", "cab", "pickup", "pick up", "pick-up", "driver", "transfer", "uber", "car", "shuttle", "van"),
    "hotel": ("hotel", "check in", "check-in", "checkin", "room", "accommodation", "lodge", "stay"),
    "restaurant": ("restaurant", "dinner", "lunch", "breakfast", "table", "reservation", "booking at", "eat"),
    "event": ("event", "ticket", "show", "concert", "game", "match", "tour", "gig", "theatre", "tennis"),
}
LOOKUP_RE = re.compile(r"\b(what'?s next|next up|next|today|tonight|tomorrow|itinerary|schedule|plan|agenda|"
                       r"bookings|my trip|everything)\b")
KIND_LOOKUP_RE = re.compile(r"\b(my|when|what time|where|next|which)\b")


def _norm(text: str) -> str:
    return " " + re.sub(r"\s+", " ", (text or "").lower().replace("’", "'")) + " "


def _has(text: str, words) -> bool:
    t = _norm(text)
    return any(re.search(r"(?<![a-z])" + re.escape(w) + r"(?![a-z])", t) for w in words)


def _kind_in(text: str):
    for kind, words in KIND_WORDS.items():
        if _has(text, words):
            return kind
    return None


def _describe(item: dict, now, full: bool = True) -> str:
    when = data.fmt_when(item["starts"], now)
    s = f"*{item['title']}*, {when}"
    if item.get("location"):
        s += f" at {item['location']}"
    if full and item.get("details"):
        s += f". {item['details']}"
    if item["status"] == "confirmed":
        s += " (confirmed)"
    return s


def _short_line(item: dict, now) -> str:
    tick = " ✓" if item["status"] == "confirmed" else ""
    return f"{data.fmt_time(item['starts'])} {item['title']} ({item['location']}){tick}"


# ── entry point ──────────────────────────────────────────────────────────────
def handle_message(wa_id: str, text: str, name=None) -> str:
    text = (text or "").strip()
    now = data.now_utc()
    state = store.get_state(AGENT, wa_id)
    trip = data.trip_for(wa_id)

    if not text:
        return ("I can only read text messages for now. Please type your question. "
                f"If it's urgent, call {FACTS['urgent_line']} (24/7).")

    if _has(text, EMERGENCY_WORDS) or _has(text, URGENT_WORDS):
        return _escalate(wa_id, text, trip, now, emergency=_has(text, EMERGENCY_WORDS))

    verify_reply = _verification(wa_id, text, state, trip, now)
    if verify_reply:
        return verify_reply

    if _is_greeting(text):
        return _greeting(trip, name, now)

    if CHANGE_RE.search(_norm(text)) and not ASK_POLICY_RE.search(_norm(text)):
        return _change_request(wa_id, text, trip, now)

    if CONFIRM_RE.search(text.lower()):
        return _confirm(wa_id, text, trip, state, now)

    t = _norm(text)
    if not POLICY_RE.search(t) and (LOOKUP_RE.search(t) or (_kind_in(text) and KIND_LOOKUP_RE.search(t))):
        return _lookup(text, trip, now)

    return _faq(wa_id, text, trip)


def _is_greeting(text: str) -> bool:
    t = re.sub(r"[^a-z' ]", "", text.lower()).strip()
    return t in GREETINGS or any(t.startswith(g + " ") for g in GREETINGS) and len(t.split()) <= 4


# ── tiers ────────────────────────────────────────────────────────────────────
def _escalate(wa_id, text, trip, now, emergency: bool) -> str:
    urgent = FACTS["urgent_line"]
    item = None
    if trip:
        kind = _kind_in(text)
        live = data.upcoming(trip["ref"], now, kind) or data.upcoming(trip["ref"], now)
        item = live[0] if live else None

    if emergency:
        reply = [f"If anyone is hurt or in danger, call *000* now.",
                 f"Then call our 24/7 urgent line on {urgent}. I've alerted the team and someone "
                 f"will message you here within {FACTS['reply_promise_min']} min."]
    else:
        reply = [f"Call our 24/7 urgent line now on *{urgent}*. That's the fastest way to save your booking.",
                 f"I've alerted the team too, someone will message you here within {FACTS['reply_promise_min']} min."]

    timing = ""
    if item:
        to_start = (item["starts"] - now).total_seconds() / 60
        to_hold = (item["hold_until"] - now).total_seconds() / 60
        rule = data.hold_rule(item)
        when = data.fmt_when(item["starts"], now)
        if to_start > 0:
            timing = f"starts in {data.fmt_minutes(to_start)}"
        else:
            timing = f"started {data.fmt_minutes(-to_start)} ago"
        timing += f"; vendor holds until {data.fmt_time(item['hold_until'])}, {data.fmt_minutes(max(to_hold, 0))} left"
        if emergency:
            pass  # safety first: no booking talk in the client reply, the alert has the details
        elif to_start <= 180:
            line = f"Your {item['title']} is {when} at {item['location']}. {rule[0].upper() + rule[1:]}"
            if to_hold > 0 and item["hold_until"] > item["starts"]:
                line += f", so you have until *{data.fmt_time(item['hold_until'])}*, that's {data.fmt_minutes(to_hold)} from now."
            elif to_hold > 0:
                line += f". It starts in {data.fmt_minutes(to_start)}."
            else:
                line += "."
            reply.insert(1, line)
            reply.insert(2, "If you miss it, it's gone, no refund. So please call now rather than message.")
        else:
            reply.insert(1, f"Your next item is {item['title']} {when}, about {data.fmt_minutes(to_start)} away, "
                            f"so there's still time. {rule[0].upper() + rule[1:]}.")
    elif not trip:
        reply.append("If you can, send your booking ref (like SCI1234) and full name so we can find your trip faster.")

    who = f"{trip['full_name']} ({trip['ref']}, wa {wa_id})" if trip else f"Unverified number {wa_id}"
    alert = f"{'EMERGENCY' if emergency else 'URGENT'}: {who} says: \"{text}\""
    if item:
        alert += f"\nItem: {item['title']} {data.fmt_when(item['starts'], now)} at {item['location']} ({timing})."
    elif trip:
        alert += "\nNo upcoming items on this trip."
    notify.notify_owner(AGENT, alert)
    return "\n\n".join(reply)


def _verification(wa_id, text, state, trip, now):
    """Returns a reply if this message is part of the verify flow, else None."""
    ref = data.find_ref(text)
    pending = state.get("pending_ref")
    if not ref and pending and _looks_like_name(text):
        ref, attempt_text = pending, text
    elif ref:
        attempt_text = text
        if not data._tokens(data._REF_RE.sub(" ", text)):  # ref on its own, ask for the name
            state["pending_ref"] = ref
            store.set_state(AGENT, wa_id, state)
            return f"Thanks. To protect your trip details, what's the full name on booking {ref}?"
    else:
        if pending:  # they moved on, drop the half-finished verify
            state.pop("pending_ref", None)
            store.set_state(AGENT, wa_id, state)
        return None

    if state.get("verify_fails", 0) >= MAX_VERIFY_FAILS:
        return (f"I can't verify a booking here after a few tries. Please call {FACTS['office_line']} "
                f"(or {FACTS['urgent_line']} if it's urgent) and the team will sort it out.")

    found = data.verify(ref, attempt_text)
    if not found and ref != pending and not _looks_like_name(data._REF_RE.sub(" ", text).strip(" ,.-")):
        # ref plus chatter but no name: ask for the name (same reply for real and fake refs)
        state["pending_ref"] = ref
        store.set_state(AGENT, wa_id, state)
        return f"Thanks. To protect your trip details, what's the full name on booking {ref}?"
    state.pop("pending_ref", None)
    if not found:
        state["verify_fails"] = state.get("verify_fails", 0) + 1
        store.set_state(AGENT, wa_id, state)
        if state["verify_fails"] >= MAX_VERIFY_FAILS:
            notify.notify_owner(AGENT, f"{wa_id} failed booking verification {MAX_VERIFY_FAILS} times (last ref tried: {ref}).")
        # Same reply whether or not the ref exists: never leak which refs are real.
        return ("Sorry, I couldn't match those details. Please send your booking ref and the full name "
                "on the booking exactly as it appears on your confirmation, e.g. SCI1234 Jane Citizen.")

    state.pop("verify_fails", None)
    store.set_state(AGENT, wa_id, state)
    data.link(wa_id, found["ref"])
    first = found["full_name"].split()[0]
    up = data.upcoming(found["ref"], now)
    reply = f"Thanks {first}, you're verified for {found['ref']} ({found['title']}). I'll send reminders to this number."
    if up:
        reply += f"\n\nNext up: {_describe(up[0], now)}"
        reply += "\n\nAsk me \"today's plan\", \"my itinerary\" or \"when is my taxi\" any time."
    return reply


def _looks_like_name(text: str) -> bool:
    t = text.strip()
    return bool(re.fullmatch(r"[A-Za-z][A-Za-z'’\-\. ]{1,60}", t)) and 2 <= len(t.split()) <= 5


def _ask_to_verify() -> str:
    return ("I can help with that once I know which trip is yours. Please send your booking ref and "
            "full name, e.g. SCI1234 Jane Citizen. It's on your confirmation email.")


def _greeting(trip, name, now) -> str:
    if trip:
        first = trip["full_name"].split()[0]
        up = data.upcoming(trip["ref"], now)
        msg = f"Hi {first}, it's {FACTS['name']}."
        if up:
            msg += f" Next on your trip: {_describe(up[0], now, full=False)}."
        return msg + ("\n\nYou can ask \"what's next\", \"today's plan\", \"my itinerary\", reply CONFIRM, "
                      f"or tell me if you need a change. Running late? Call {FACTS['urgent_line']} straight away.")
    hello = f"Hi {name.split()[0]}" if name else "Hi"
    return (f"{hello}, this is {FACTS['name']} in {FACTS['city']}. We look after your whole trip once it's booked: "
            "hotel check-ins, taxis and transfers, restaurant bookings and event tickets.\n\n"
            "Everything is time-locked, so if something's missed it's gone. I'll help keep you on time.\n\n"
            "To see your plan, send your booking ref and full name, e.g. SCI1234 Jane Citizen. "
            f"Anything urgent, call {FACTS['urgent_line']} (24/7).")


def _change_request(wa_id, text, trip, now) -> str:
    if not trip:
        return _ask_to_verify()
    hours = FACTS["change_notice_hours"]
    kind = _kind_in(text)
    up = data.upcoming(trip["ref"], now, kind) if kind else []
    item = up[0] if up else None
    data.add_request(trip["ref"], wa_id, "change", item["id"] if item else None, text)

    lines = ["Got it, I've passed that to the team. They'll reply here once they've checked with the vendor."]
    if item:
        hrs_left = (item["starts"] - now).total_seconds() / 3600
        lines.append(f"That's about your {item['title']} ({data.fmt_when(item['starts'], now)}).")
        if hrs_left < hours:
            lines.append(f"Heads up: it's less than {hours} hours away, so a change usually isn't possible. "
                         "Until you hear back, treat it as still booked. If it's missed, it's forfeited.")
        else:
            lines.append(f"Changes need {hours} hours notice and we can't guarantee them. "
                         "Until you hear back, it stays as booked.")
    else:
        lines.append(f"Changes need {hours} hours notice and we can't guarantee them. "
                     "Until you hear back, everything stays as booked.")

    alert = f"CHANGE REQUEST: {trip['full_name']} ({trip['ref']}, wa {wa_id}): \"{text}\""
    if item:
        alert += (f"\nLikely item: {item['title']} {data.fmt_when(item['starts'], now)} "
                  f"(in {data.fmt_minutes((item['starts'] - now).total_seconds() / 60)}).")
    notify.notify_owner(AGENT, alert)
    return " ".join(lines)


def _confirm(wa_id, text, trip, state, now) -> str:
    if not trip:
        return _ask_to_verify()
    item = None
    last = state.get("last_reminded_item")
    kind = _kind_in(text)
    if last and not kind:
        cand = data.get_item(last)
        if cand and cand["ref"] == trip["ref"] and cand["hold_until"] >= now and cand["status"] == "booked":
            item = cand
    if not item:
        pool = data.upcoming(trip["ref"], now, kind)
        item = next((i for i in pool if i["status"] == "booked"), None)
    if not item:
        return "Everything coming up is already confirmed. Thanks, see you there."
    data.confirm(item["id"])
    state.pop("last_reminded_item", None)
    store.set_state(AGENT, wa_id, state)
    return (f"Done, {item['title']} {data.fmt_when(item['starts'], now)} is confirmed. "
            f"Remember {data.hold_rule(item)}. If anything changes, call {FACTS['urgent_line']}.")


def _lookup(text, trip, now) -> str:
    if not trip:
        return _ask_to_verify()
    t = _norm(text)
    kind = _kind_in(text)
    up = data.upcoming(trip["ref"], now)
    if not up:
        return "There's nothing else coming up on your trip. Hope it was a good one."

    today = now.astimezone(data.MEL).date()
    for word, day, label in (("tomorrow", today + timedelta(days=1), "Tomorrow"),
                             ("today", today, "Today"), ("tonight", today, "Today")):
        if word in t:
            day_items = [i for i in up if i["starts"].astimezone(data.MEL).date() == day]
            if not day_items:
                nxt = up[0]
                return f"Nothing booked {word}. Next up is {_describe(nxt, now, full=False)}."
            return f"{label}'s plan:\n" + "\n".join(_short_line(i, now) for i in day_items) + \
                "\n\nEach one is time-locked, so be early."

    if any(w in t for w in ("itinerary", "schedule", "everything", " all ", "my trip", "bookings", "agenda", " plan")):
        lines, cur = [], None
        for i in up:
            d = i["starts"].astimezone(data.MEL).date()
            if d != cur:
                cur = d
                day_label = data.fmt_when(i["starts"], now).rsplit(" ", 1)[0].rstrip(",")
                lines.append(f"\n*{day_label[0].upper() + day_label[1:]}*")
            lines.append(_short_line(i, now))
        return f"Your trip {trip['ref']}:" + "\n".join(lines) + "\n\nReply CONFIRM to confirm the next one."

    pool = [i for i in up if i["kind"] == kind] if kind else up
    if not pool:
        return f"You don't have another {kind} booked. Next up is {_describe(up[0], now, full=False)}."
    item = pool[0]
    mins = (item["starts"] - now).total_seconds() / 60
    when = f"in {data.fmt_minutes(mins)}" if mins > 0 else "now"
    return (f"Next{' ' + kind if kind else ''}: {_describe(item, now)}\n\n"
            f"That's {when}. {data.hold_rule(item)[0].upper() + data.hold_rule(item)[1:]}"
            ", and after that it's gone." + ("" if item["status"] == "confirmed" else " Reply CONFIRM if you're on track."))


# ── FAQ ──────────────────────────────────────────────────────────────────────
SYSTEM_PROMPT = (
    f"You answer WhatsApp messages for {FACTS['name']}, a Melbourne itinerary company.\n"
    "RULES:\n"
    "- Use ONLY the facts below. Never invent times, prices, names, bookings or policies.\n"
    "- You can't see the client's bookings. Don't guess about them.\n"
    "- If the facts don't answer it, reply with exactly: HANDOFF\n"
    "- Write like a real person texting. 1-3 short sentences. Plain words. No headers, no bullet lists, "
    "no 'I'd be happy to', no 'Great question', no emoji.\n\n"
    + facts_text()
)


def _faq(wa_id, text, trip) -> str:
    hist = store.history(AGENT, wa_id)
    if not hist or hist[-1]["role"] != "user" or hist[-1]["content"] != text:
        hist.append({"role": "user", "content": text})
    while hist and hist[0]["role"] != "user":
        hist.pop(0)
    ai = llm.chat(SYSTEM_PROMPT, hist)
    if ai and "HANDOFF" not in ai.upper():
        return ai
    if ai is None:
        for keywords, answer in FACTS["faq"]:
            if _has(text, keywords):
                return answer
    who = f"{trip['full_name']} ({trip['ref']}, wa {wa_id})" if trip else f"wa {wa_id} (not verified)"
    notify.notify_owner(AGENT, f"QUESTION FOR A HUMAN: {who} asked: \"{text}\"")
    if trip:
        data.add_request(trip["ref"], wa_id, "question", None, text)
    return (f"I'm not sure on that one, so I've passed it to the team. Someone will reply here, usually during "
            f"office hours ({FACTS['office_hours'].split('(')[0].strip()}). "
            f"If it's urgent, call {FACTS['urgent_line']}.")
