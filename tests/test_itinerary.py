"""
Tests for agents/itinerary. Run:
    cd /home/claude/whatsapp-assistant && DRY_RUN=true python -m pytest tests/test_itinerary.py -q
"""

import os
import sys
from datetime import timedelta

import pytest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from core import notify, store  # noqa: E402
import agents.itinerary as it  # noqa: E402
from agents.itinerary import data  # noqa: E402

MIA = "61400000101"      # linked to SCI1001 in the seed
STRANGER = "61499990000"  # not linked to anything


@pytest.fixture(autouse=True)
def fresh_db(tmp_path, monkeypatch):
    monkeypatch.setenv("DB_PATH", str(tmp_path / "test.db"))
    monkeypatch.setenv("DRY_RUN", "true")
    monkeypatch.setenv("USE_AI_REPLIES", "false")
    monkeypatch.delenv("OWNER_WA_ID", raising=False)
    store.init()
    it.init()
    notify.SENT.clear()
    yield


def say(wa_id, text, name=None):
    store.add_message("itinerary", wa_id, "user", text)
    reply = it.handle_message(wa_id, text, name)
    store.add_message("itinerary", wa_id, "assistant", reply)
    return reply


def _item(ref, kind):
    return next(i for i in data.items(ref) if i["kind"] == kind)


def test_contract():
    assert it.AGENT_NAME == "itinerary"
    it.init()  # idempotent
    with store.get_conn() as c:
        assert c.execute("SELECT COUNT(*) n FROM itin_trips").fetchone()["n"] == 4
        assert c.execute("SELECT COUNT(*) n FROM itin_items WHERE ref='SCI1001'").fetchone()["n"] == 5


def test_seed_has_upcoming_items():
    for ref in ("SCI1001", "SCI1002", "SCI1003", "SCI1004"):
        assert data.upcoming(ref), ref


def test_empty_text():
    assert "only read text" in say(STRANGER, "")


def test_greeting_intro():
    r = say(STRANGER, "hi", "Sam Lee")
    assert "Southern Compass" in r and "booking ref" in r


def test_wrong_name_reveals_nothing():
    real = say(STRANGER, "SCI1001 John Smith")
    fake = say("61499990001", "SCI9999 John Smith")
    assert real == fake  # can't tell a real ref from a fake one
    for secret in ("Mia", "Thompson", "Larkspur", "Airport", "Ember"):
        assert secret not in real
    assert data.trip_for(STRANGER) is None
    # and lookups stay locked
    r = say(STRANGER, "what's next")
    assert "booking ref" in r and "Airport" not in r


def test_ref_alone_asks_for_name_same_for_fake():
    a = say(STRANGER, "SCI1003")
    b = say("61499990001", "SCI9998")
    assert "full name" in a and a.replace("SCI1003", "X") == b.replace("SCI9998", "X")


def test_verify_two_step_then_whats_next():
    say(STRANGER, "SCI1003")
    r = say(STRANGER, "aisha rahman")
    assert "verified" in r and data.trip_for(STRANGER)["ref"] == "SCI1003"
    r = say(STRANGER, "what's next")
    assert data.upcoming("SCI1003")[0]["title"] in r


def test_verify_one_message_and_name_with_apostrophe():
    r = say(STRANGER, "hey it's SCI1004, Tom OConnor")
    assert "verified" in r and data.trip_for(STRANGER)["ref"] == "SCI1004"


def test_partial_name_does_not_verify():
    r = say(STRANGER, "SCI1001 Mia")
    assert "verified" not in r and data.trip_for(STRANGER) is None


def test_lockout_after_failed_attempts():
    for _ in range(3):
        say(STRANGER, "SCI1001 Wrong Person")
    r = say(STRANGER, "SCI1001 Mia Thompson")
    assert "verified" not in r and data.trip_for(STRANGER) is None
    assert any("failed booking verification" in a["text"] for a in notify.SENT)


def test_when_is_my_taxi():
    r = say(MIA, "when is my taxi?")
    assert "Airport transfer" in r and "10 min" in r


def test_itinerary_and_today():
    r = say(MIA, "send me my itinerary")
    assert "Airport transfer" in r and "Laneway Comedy Night" in r


def test_confirm_marks_next_item():
    nxt = next(i for i in data.upcoming("SCI1001") if i["status"] == "booked")
    r = say(MIA, "confirm")
    assert "confirmed" in r
    assert data.get_item(nxt["id"])["status"] == "confirmed"
    # second confirm moves on to the following item
    say(MIA, "confirm")
    assert sum(i["status"] == "confirmed" for i in data.items("SCI1001")) == 2


def test_confirm_requires_verification():
    assert "booking ref" in say(STRANGER, "confirm")


def test_running_late_escalates_with_grace_window():
    r = say(MIA, "I'm running late for my taxi")
    assert "0491 570 156" in r and "10 min" in r
    alert = notify.SENT[-1]
    assert alert["agent"] == "itinerary"
    assert "URGENT" in alert["text"] and "SCI1001" in alert["text"] and "Mia Thompson" in alert["text"]
    assert "Airport transfer" in alert["text"] and "left" in alert["text"]


def test_taxi_no_show_escalates_even_unverified():
    r = say(STRANGER, "my driver didn't show up")
    assert "0491 570 156" in r
    assert "Unverified" in notify.SENT[-1]["text"]
    assert "Airport" not in r


def test_medical_escalation_says_000():
    r = say(MIA, "my partner collapsed, need an ambulance")
    assert "000" in r and "EMERGENCY" in notify.SENT[-1]["text"]


def test_change_request_is_assisted():
    r = say(MIA, "can I change my dinner to a later time?")
    assert "24 hours" in r and "passed that to the team" in r
    assert "CHANGE REQUEST" in notify.SENT[-1]["text"]
    with store.get_conn() as c:
        row = c.execute("SELECT * FROM itin_requests WHERE ref='SCI1001' AND kind='change'").fetchone()
    assert row and row["item_id"] == _item("SCI1001", "restaurant")["id"]
    # nothing actually changed
    assert _item("SCI1001", "restaurant")["status"] == "booked"


def test_policy_question_is_not_a_change_request():
    r = say(MIA, "what's your cancellation policy?")
    assert "24 hours" in r and not any("CHANGE REQUEST" in a["text"] for a in notify.SENT)


def test_faq_canned_and_unknown_handoff():
    assert "15 minutes" in say(MIA, "how long do restaurants hold the table?")
    assert "can't be transferred" in say(STRANGER, "can I give my ticket to someone else")
    r = say(STRANGER, "do you sell gift vouchers?")
    assert "passed it to the team" in r
    assert "QUESTION FOR A HUMAN" in notify.SENT[-1]["text"]


def test_faq_uses_llm_when_enabled(monkeypatch):
    from core import llm
    seen = {}

    def fake_chat(system, history):
        seen["system"], seen["history"] = system, history
        return "Office is open Mon-Fri 8:30am-6pm."
    monkeypatch.setattr(llm, "chat", fake_chat)
    r = say(STRANGER, "are you open on weekdays?")
    assert r == "Office is open Mon-Fri 8:30am-6pm."
    assert "ONLY the facts" in seen["system"] and seen["history"][-1]["role"] == "user"

    monkeypatch.setattr(llm, "chat", lambda s, h: "HANDOFF")
    assert "passed it to the team" in say(STRANGER, "what's the wifi password at the lodge?")


def test_reminders_once_per_stage():
    taxi = _item("SCI1001", "taxi")  # airport transfer, first taxi
    start = taxi["starts"]

    def mine(sent):
        return [s for s in sent if s["item_id"] == taxi["id"]]

    # 3 hours out: 24h stage
    s1 = mine(it.send_due_reminders(start - timedelta(hours=3)))
    assert [s["stage"] for s in s1] == ["24h"] and s1[0]["wa_id"] == MIA
    txt = s1[0]["text"]
    assert "Airport transfer" in txt and "Melbourne Airport" in txt and "it's gone" in txt
    assert mine(it.send_due_reminders(start - timedelta(hours=2, minutes=55))) == []
    # 90 min out: 2h stage, once
    assert [s["stage"] for s in mine(it.send_due_reminders(start - timedelta(minutes=90)))] == ["2h"]
    assert mine(it.send_due_reminders(start - timedelta(minutes=85))) == []
    # 20 min out: 30m stage, once, and owner warned it's unconfirmed
    notify.SENT.clear()
    assert [s["stage"] for s in mine(it.send_due_reminders(start - timedelta(minutes=20)))] == ["30m"]
    assert any("UNCONFIRMED" in a["text"] for a in notify.SENT)
    assert mine(it.send_due_reminders(start - timedelta(minutes=10))) == []
    # after it starts, nothing
    assert mine(it.send_due_reminders(start + timedelta(minutes=1))) == []


def test_reminder_skips_wider_stage_if_late_and_confirm_targets_it():
    taxi = _item("SCI1001", "taxi")
    sent = [s for s in it.send_due_reminders(taxi["starts"] - timedelta(minutes=25)) if s["item_id"] == taxi["id"]]
    assert [s["stage"] for s in sent] == ["30m"]
    assert [s for s in it.send_due_reminders(taxi["starts"] - timedelta(minutes=20))
            if s["item_id"] == taxi["id"]] == []
    say(MIA, "yes")
    assert data.get_item(taxi["id"])["status"] == "confirmed"


def test_unlinked_trip_gets_no_reminders():
    for i in data.items("SCI1003"):
        sent = it.send_due_reminders(i["starts"] - timedelta(minutes=20))
        assert not [s for s in sent if s["ref"] == "SCI1003"]


def test_reminders_after_verification_link():
    say(STRANGER, "SCI1003 Aisha Rahman")
    hotel = _item("SCI1003", "hotel")
    sent = it.send_due_reminders(hotel["starts"] - timedelta(minutes=20))
    assert any(s["wa_id"] == STRANGER and s["item_id"] == hotel["id"] for s in sent)


def test_stale_demo_is_rebuilt():
    later = data.now_utc() + timedelta(days=10)
    data.seed(later)
    assert data.upcoming("SCI1001", later)
    assert data.trip_for(MIA)["ref"] == "SCI1001"
