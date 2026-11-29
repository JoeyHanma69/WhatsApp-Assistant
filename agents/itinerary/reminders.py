"""
agents/itinerary/reminders.py
Sends "starting soon" reminders at 24h, 2h and 30 min before each item.

Each (item, stage, number) goes out once. If the cron was down and an item is
already inside the 2h window, only the 2h reminder goes (the skipped 24h one is
marked done so it never arrives late). If an item is still unconfirmed at the
30 min stage, Joey gets a heads-up too.

Run once:   python -m agents.itinerary.reminders
Cron:       */5 * * * * cd /path/to/whatsapp-assistant && .venv/bin/python -m agents.itinerary.reminders >> data/reminders.log 2>&1
"""

import os

from core import notify, store, whatsapp
from agents.itinerary import data
from agents.itinerary.facts import FACTS

AGENT = "itinerary"


def _text(item, stage, now, first_name) -> str:
    mins = (item["starts"] - now).total_seconds() / 60
    when = data.fmt_when(item["starts"], now)
    rule = data.hold_rule(item)
    lines = [
        f"Hi {first_name}, reminder from {FACTS['name']}: *{item['title']}* is {when} "
        f"(in {data.fmt_minutes(mins)}).",
        f"Where: {item['location']}." + (f" {item['details']}" if item.get("details") else ""),
        f"Be on time: {rule}. If you miss it, it's gone. No refund and no rebook.",
    ]
    if item["status"] == "confirmed":
        lines.append(f"You've already confirmed, thanks. Running late? Call {FACTS['urgent_line']} now.")
    else:
        lines.append(f"Reply CONFIRM if you're on track. Running late? Call {FACTS['urgent_line']} now.")
    return "\n".join(lines)


def send_due_reminders(now=None) -> list:
    now = data.to_utc(now or data.now_utc())
    stages = sorted(FACTS["reminder_stages"], key=lambda s: s[1])  # smallest window first
    pnid = os.getenv("ITINERARY_PHONE_NUMBER_ID") or os.getenv("WHATSAPP_PHONE_NUMBER_ID", "")
    token = os.getenv("ITINERARY_ACCESS_TOKEN") or os.getenv("WHATSAPP_ACCESS_TOKEN", "")
    sent = []

    with store.get_conn() as c:
        names = {r["ref"]: r["full_name"] for r in c.execute("SELECT ref, full_name FROM itin_trips")}

    for item in data.all_live_items(now, max(s[1] for s in stages)):
        mins = (item["starts"] - now).total_seconds() / 60
        due = next((s for s in stages if mins <= s[1]), None)  # tightest window we're in
        if not due:
            continue
        stage = due[0]
        bigger = [s[0] for s in stages if s[1] > due[1]]
        for wa_id in data.linked_numbers(item["ref"]):
            if data.reminder_sent(item["id"], stage, wa_id):
                continue
            first = names.get(item["ref"], "there").split()[0]
            body = _text(item, stage, now, first)
            template = os.getenv("ITINERARY_REMINDER_TEMPLATE", "")
            if template:  # approved template: {{1}} name, {{2}} item, {{3}} when, {{4}} where, {{5}} urgent line
                ok = whatsapp.send_template(pnid, wa_id, template,
                                            [first, item["title"], data.fmt_when(item["starts"], now),
                                             item["location"], FACTS["urgent_line"]], token)
            else:
                ok = whatsapp.send_text(pnid, wa_id, body, token)
            if not ok:
                continue  # try again next run
            data.mark_reminder(item["id"], stage, wa_id, now)
            for b in bigger:  # don't send an older, wider reminder after this one
                data.mark_reminder(item["id"], b, wa_id, now)
            # So a bare "yes"/"confirm" targets the soonest reminded item.
            st = store.get_state(AGENT, wa_id)
            prev = data.get_item(st["last_reminded_item"]) if st.get("last_reminded_item") else None
            if (not prev or prev["status"] != "booked" or prev["hold_until"] < now
                    or prev["starts"] > item["starts"]):
                st["last_reminded_item"] = item["id"]
                store.set_state(AGENT, wa_id, st)
            sent.append({"item_id": item["id"], "ref": item["ref"], "wa_id": wa_id, "stage": stage, "text": body})
            if stage == stages[0][0] and item["status"] != "confirmed":
                notify.notify_owner(AGENT, f"UNCONFIRMED, {data.fmt_minutes(mins)} out: "
                                           f"{names.get(item['ref'])} ({item['ref']}, wa {wa_id}) "
                                           f"{item['title']} {data.fmt_when(item['starts'], now)}.")
    return sent


def main():
    from dotenv import load_dotenv
    load_dotenv()
    from agents.itinerary import init
    store.init()
    init()
    sent = send_due_reminders()
    print(f"{data.iso(data.now_utc())} sent {len(sent)} reminder(s)")
    for s in sent:
        print(f"  {s['stage']:>3} {s['ref']} item {s['item_id']} -> {s['wa_id']}")


if __name__ == "__main__":
    main()
