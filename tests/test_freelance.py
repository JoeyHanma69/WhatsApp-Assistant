"""Tests for agents/freelance. Run: DRY_RUN=true python -m pytest tests/test_freelance.py -q"""

import os
from datetime import date, datetime

import pytest

os.environ.setdefault("DRY_RUN", "true")
os.environ["USE_AI_REPLIES"] = "false"

from core import notify, store  # noqa: E402
from agents import freelance  # noqa: E402
from agents.freelance import booking, config  # noqa: E402

TZ = config.TZ
NOW = datetime(2026, 11, 30, 10, 0, tzinfo=TZ)  # Monday 30 Nov 2026, 10am Melbourne
TODAY = NOW.date()
SAM = "61400111222"
ALEX = "61400333444"


@pytest.fixture(autouse=True)
def fresh(tmp_path, monkeypatch):
    monkeypatch.setenv("DB_PATH", str(tmp_path / "test.db"))
    monkeypatch.setenv("DRY_RUN", "true")
    monkeypatch.setenv("USE_AI_REPLIES", "false")
    store.init()
    freelance.init()
    freelance.init()  # idempotent
    freelance.set_now(NOW)
    notify.SENT.clear()
    yield
    freelance.set_now(None)


def say(wa_id, *msgs, name="Sam Lee"):
    reply = None
    for m in msgs:
        reply = freelance.handle_message(wa_id, m, name)
    return reply


def book(wa_id, day="tomorrow", at="2pm", name="Sam Lee"):
    return say(wa_id, "hi", "3", "yes", "1", day, at, "yes", name=name)


def appts():
    with store.get_conn() as c:
        return [dict(r) for r in c.execute("SELECT * FROM appointments ORDER BY id")]


# ---- greeting / FAQ ----

def test_contract():
    assert freelance.AGENT_NAME == "freelance"
    assert callable(freelance.handle_message) and callable(freelance.free_slots)


def test_greeting_uses_profile_name_and_offers_options():
    r = say(SAM, "hi")
    assert "Sam" in r and "Linao Tec" in r
    assert "1" in r and "2" in r and "3" in r and "book" in r.lower()
    assert "#" not in r


def test_first_message_question_gets_short_greeting_and_answer():
    r = say(SAM, "how much does a website cost?")
    assert r.startswith("Hi Sam")
    assert "quote" in r.lower() and "$" not in r


def test_faq_answer_from_facts():
    say(SAM, "hi")
    r = say(SAM, "How does it work?")
    assert "discovery call" in r.lower() and "quote" in r.lower()
    assert notify.SENT == []


def test_placeholder_facts_never_sent():
    say(SAM, "hi")
    r = say(SAM, "how long does it take?")
    assert "TBC" not in r and "[X]" not in r


def test_unknown_question_escalates():
    say(SAM, "hi")
    r = say(SAM, "Do you speak French?")
    assert "Joey" in r
    assert len(notify.SENT) == 1 and "French" in notify.SENT[0]["text"]


def test_human_request_notifies_owner():
    say(SAM, "hi")
    r = say(SAM, "this is urgent, can I talk to a real person")
    assert "personally" in r
    assert notify.SENT and notify.SENT[-1]["text"].startswith("URGENT")


def test_non_text_message():
    assert "text" in freelance.handle_message(SAM, "", "Sam").lower()


# ---- booking ----

def test_full_booking_happy_path_with_owner_alert():
    say(SAM, "hi")
    assert "Sam Lee" in say(SAM, "3")
    assert "What do you need" in say(SAM, "yes")
    assert "What day" in say(SAM, "1")
    assert "What time" in say(SAM, "tomorrow")
    summary = say(SAM, "2:30 pm")
    assert "Tue 1 Dec, 2:30pm" in summary and "YES" in summary
    done = say(SAM, "YES")
    assert "booked" in done.lower()

    rows = appts()
    assert len(rows) == 1
    a = rows[0]
    assert a["wa_id"] == SAM and a["name"] == "Sam Lee" and a["service"] == "Website"
    assert a["status"] == "booked" and a["duration_min"] == 30
    assert datetime.fromisoformat(a["start_at"]) == datetime(2026, 12, 1, 14, 30, tzinfo=TZ)

    alert = notify.SENT[-1]
    assert alert["agent"] == "freelance"
    for bit in ("Sam Lee", "+" + SAM, "Website", "Tue 1 Dec", "2:30pm"):
        assert bit in alert["text"]
    assert store.get_state("freelance", SAM).get("flow") is None


def test_typed_name_and_free_text_service():
    say(SAM, "hi", name=None)
    assert "name" in say(SAM, "book a call", name=None).lower()
    say(SAM, "my name is Priya", name=None)
    say(SAM, "I need a booking system for my cafe", name=None)
    say(SAM, "3 Dec 11am", name=None)
    say(SAM, "yes", name=None)
    a = appts()[0]
    assert a["name"] == "Priya" and a["service"].startswith("Booking or ordering system")


def test_weekend_rejected_with_slot_suggestions_and_pick():
    say(SAM, "hi", "3", "yes", "1")
    r = say(SAM, "saturday")
    assert "Monday to Friday" in r
    assert "1. Mon 7 Dec, 9:00am" in r and "3." in r
    summary = say(SAM, "1")
    assert "Mon 7 Dec, 9:00am" in summary


def test_after_hours_rejected_with_slot_suggestions():
    say(SAM, "hi", "3", "yes", "1", "tomorrow")
    r = say(SAM, "7pm")
    assert "9am to 5pm" in r and "1." in r and "2." in r and "3." in r
    assert appts() == []


def test_off_grid_time_rejected():
    say(SAM, "hi", "3", "yes", "1", "tomorrow")
    r = say(SAM, "2:15pm")
    assert "hour or half hour" in r
    assert "Tue 1 Dec, 2:30pm" in r


def test_past_time_rejected():
    say(SAM, "hi", "3", "yes", "1")
    r = say(SAM, "today 9am")
    assert "passed" in r


def test_morning_lists_free_slots():
    say(SAM, "hi", "3", "yes", "1", "tomorrow")
    r = say(SAM, "morning")
    assert "9:00am" in r and "11:30am" in r and "12:00pm" not in r
    assert "Tue 1 Dec, 9:30am" in say(SAM, "2")


def test_clash_detection_offers_next_free():
    book(SAM)
    r = say(ALEX, "hi", "3", "yes", "2", "tomorrow", "2pm", name="Alex")
    assert "taken" in r
    assert "Tue 1 Dec, 2:30pm" in r
    assert "Tue 1 Dec, 2:00pm" not in r
    assert len(appts()) == 1


def test_cancel_mid_flow():
    say(SAM, "hi", "3", "yes", "1")
    r = say(SAM, "cancel")
    assert "stopped" in r
    assert store.get_state("freelance", SAM).get("flow") is None
    assert store.get_state("freelance", SAM).get("greeted") is True
    assert appts() == []
    assert "don't have a call" in say(SAM, "my booking")


def test_my_booking_shows_upcoming():
    book(SAM)
    r = say(SAM, "when is my booking?")
    assert "Tue 1 Dec, 2:00pm" in r and "Website" in r


def test_book_again_points_to_existing():
    book(SAM)
    assert "already got a call" in say(SAM, "3")


def test_cancel_my_booking_notifies_owner():
    book(SAM)
    notify.SENT.clear()
    assert "Reply YES" in say(SAM, "cancel my booking")
    assert "cancelled" in say(SAM, "yes")
    assert appts()[0]["status"] == "cancelled"
    assert "Cancelled" in notify.SENT[-1]["text"] and "+" + SAM in notify.SENT[-1]["text"]
    # slot is free again
    assert datetime(2026, 12, 1, 14, 0, tzinfo=TZ) in freelance.free_slots(datetime(2026, 12, 1, 14, 0, tzinfo=TZ), 1)


def test_reschedule_moves_booking_and_notifies():
    book(SAM)
    notify.SENT.clear()
    assert "currently Tue 1 Dec, 2:00pm" in say(SAM, "reschedule")
    assert "Thu 3 Dec, 10:00am" in say(SAM, "thursday 10am")
    say(SAM, "yes")
    rows = appts()
    assert len(rows) == 1
    assert datetime.fromisoformat(rows[0]["start_at"]) == datetime(2026, 12, 3, 10, 0, tzinfo=TZ)
    assert "Rescheduled" in notify.SENT[-1]["text"]


def test_reschedule_to_same_slot_is_not_a_clash_with_itself():
    book(SAM)
    say(SAM, "reschedule")
    assert "taken" not in say(SAM, "tomorrow 2:30pm")


def test_confirm_no_goes_back_to_date():
    say(SAM, "hi", "3", "yes", "1", "tomorrow", "10am")
    assert "What day" in say(SAM, "no")
    assert appts() == []


# ---- free_slots ----

def test_free_slots_skips_weekend_and_booked():
    slots = freelance.free_slots(date(2026, 12, 4), 20)  # Friday
    assert slots[0] == datetime(2026, 12, 4, 9, 0, tzinfo=TZ)
    assert slots[-1].date() == date(2026, 12, 7)  # jumps Sat/Sun to Monday
    assert all(s.weekday() < 5 for s in slots)
    assert all(9 <= s.hour and (s.hour, s.minute) <= (16, 30) for s in slots)

    booking.create(ALEX, "Alex", "Website", datetime(2026, 12, 4, 9, 0, tzinfo=TZ))
    assert freelance.free_slots(date(2026, 12, 4), 1)[0] == datetime(2026, 12, 4, 9, 30, tzinfo=TZ)


def test_free_slots_respects_now_and_notice():
    # now is Mon 10:00 with 60 min notice -> first slot 11:00 today
    assert freelance.free_slots(TODAY, 1)[0] == datetime(2026, 11, 30, 11, 0, tzinfo=TZ)


# ---- parser ----

@pytest.mark.parametrize("text,expected", [
    ("today", date(2026, 11, 30)),
    ("tomorrow", date(2026, 12, 1)),
    ("day after tomorrow", date(2026, 12, 2)),
    ("monday", date(2026, 12, 7)),       # today is Monday -> next week
    ("this monday", date(2026, 11, 30)),
    ("next tuesday", date(2026, 12, 1)),
    ("Friday", date(2026, 12, 4)),
    ("thurs", date(2026, 12, 3)),
    ("3/12", date(2026, 12, 3)),
    ("3/12/2026", date(2026, 12, 3)),
    ("1/2", date(2027, 2, 1)),            # D/M, already passed this year -> next year
    ("3 Dec", date(2026, 12, 3)),
    ("3rd of december", date(2026, 12, 3)),
    ("Dec 3", date(2026, 12, 3)),
    ("2026-12-03", date(2026, 12, 3)),
    ("31/2", None),
    ("sometime soon", None),
])
def test_parse_date(text, expected):
    d, _ = freelance.parse_date(text, TODAY)
    assert d == expected


@pytest.mark.parametrize("text,expected", [
    ("2pm", (14, 0)),
    ("2 pm", (14, 0)),
    ("2:30 pm", (14, 30)),
    ("2.30pm", (14, 30)),
    ("14:00", (14, 0)),
    ("9:30", (9, 30)),
    ("2:30", (14, 30)),
    ("10am", (10, 0)),
    ("12pm", (12, 0)),
    ("noon", (12, 0)),
    ("at 3", (15, 0)),
    ("11", (11, 0)),
    ("morning", "morning"),
    ("in the arvo", "afternoon"),
    ("afternoon", "afternoon"),
    ("whenever", "any"),
    ("13pm", None),
    ("blah", None),
])
def test_parse_time(text, expected):
    assert freelance.parse_time(text) == expected


def test_parse_datetime_combined():
    assert freelance.parse_datetime("next tuesday at 2:30pm", TODAY) == (date(2026, 12, 1), (14, 30))
    assert freelance.parse_datetime("3 Dec 10am", TODAY) == (date(2026, 12, 3), (10, 0))
    assert freelance.parse_datetime("tomorrow morning", TODAY) == (date(2026, 12, 1), "morning")
    assert freelance.parse_datetime("friday", TODAY) == (date(2026, 12, 4), None)


# ---- LLM path (faked) ----

def test_llm_answer_used_and_unknown_escalates(monkeypatch):
    from core import llm
    seen = {}

    def fake_chat(system, history):
        seen["system"], seen["history"] = system, history
        return "UNKNOWN" if "french" in history[-1]["content"].lower() else "## Pricing\n**Quoted** after the free call."

    monkeypatch.setattr(llm, "enabled", lambda: True)
    monkeypatch.setattr(llm, "chat", fake_chat)
    say(SAM, "hi")
    r = say(SAM, "what do you charge?")
    assert r == "*Quoted* after the free call." or r.startswith("Pricing")
    assert "TBC" not in seen["system"] and "qemandarin.com.au" in seen["system"]
    assert seen["history"][-1] == {"role": "user", "content": "what do you charge?"}
    assert "passed it to Joey" in say(SAM, "do you speak french?")
    assert notify.SENT
