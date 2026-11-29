"""
agents/itinerary/facts.py
Everything the bot is allowed to "know" about the business lives in FACTS.
Edit this dict and the canned answers, the LLM prompt, the escalation text and
the grace windows all change with it. The LLM is told to answer ONLY from here.

Phone numbers below are from ACMA's ranges reserved for fiction. Swap them for
real ones before going live.
"""

FACTS = {
    "name": "Southern Compass Itineraries",
    "city": "Melbourne, VIC",
    "office_hours": "Mon-Fri 8:30am-6pm, Sat 9am-1pm (Melbourne time). Closed Sundays and public holidays.",
    "office_line": "(03) 5550 1200",
    "urgent_line": "0491 570 156",
    "email": "hello@southerncompass.example",
    "reply_promise_min": 10,  # how fast a human replies after an escalation

    # How long each vendor holds after the booked time. After that it's gone.
    # Hotel is special: the room is held until HOTEL_HOLD_HOUR on check-in day
    # (or 60 min past an arranged late arrival time).
    "grace_minutes": {"taxi": 10, "restaurant": 15, "event": 0, "hotel": 60},
    "hotel_hold_hour": 18,

    "change_notice_hours": 24,
    "reminder_stages": [("24h", 24 * 60), ("2h", 120), ("30m", 30)],

    # Plain-English policy lines. Fed to the LLM word for word.
    "policies": [
        "Once a client books a trip, we manage the whole itinerary: hotel check-ins, taxi and airport transfers, restaurant reservations and event tickets.",
        "Every item is time-locked. If you miss a pickup, check-in window, reservation or event, it's forfeited. No refund and no guaranteed rebook.",
        "Taxis and transfers: the driver waits 10 minutes past the pickup time, then leaves. The transfer is forfeited after that.",
        "Restaurants hold your table for 15 minutes past the booking time, then give it away.",
        "Hotels: check-in is from 2pm. If you'll arrive after 6pm, you must tell us before 6pm on check-in day or the hotel can release the room as a no-show.",
        "Event tickets are named and non-transferable. Doors close at the listed start time and late entry isn't guaranteed.",
        "Changes and cancellations need at least 24 hours notice and go through our team. We'll try, but can't guarantee any change.",
        "Inside 24 hours, changes usually aren't possible and the item stays as booked.",
        "We send WhatsApp reminders 24 hours, 2 hours and 30 minutes before each item. Reply CONFIRM so we know you're on track.",
        "Urgent line (24/7) for anything time-critical: running late, driver not there, locked out, lost. Office line for everything else during office hours.",
        "In a medical emergency or if you're in danger, call 000 first, then our urgent line.",
        "We strongly recommend travel insurance, since missed items aren't refunded.",
    ],

    # Canned answers used when AI is off. First list whose keyword appears wins.
    "faq": [
        (("office hours", "opening hours", "open", "hours", "closed"),
         "Our office is open Mon-Fri 8:30am-6pm and Sat 9am-1pm, Melbourne time. "
         "The urgent line 0491 570 156 is answered 24/7."),
        (("phone number", "call you", "contact", "email", "speak to someone", "talk to someone", "human", "real person"),
         "Office: (03) 5550 1200 (Mon-Fri 8:30am-6pm, Sat 9am-1pm). "
         "Anything time-critical, call the 24/7 urgent line on 0491 570 156."),
        (("taxi wait", "driver wait", "transfer wait", "pickup wait", "how long will the driver", "how long does the taxi", "how long will my taxi", "how long does the driver"),
         "The driver waits 10 minutes past your pickup time, then leaves. After that the transfer is gone, "
         "so if you're running late, call 0491 570 156 straight away."),
        (("table", "restaurant hold", "late for dinner", "how long do they hold", "hold my table"),
         "Restaurants hold your table for 15 minutes past the booking time, then give it away. "
         "No refund after that, so call 0491 570 156 if you're running behind."),
        (("late check", "check in", "check-in", "checkin", "arrive after 6", "arrive late"),
         "Hotel check-in is from 2pm. If you'll get there after 6pm, tell us before 6pm on the day "
         "or the hotel can release the room as a no-show."),
        (("ticket", "transfer my", "give my", "someone else"),
         "Event tickets are named and can't be transferred. Doors close at the start time and late entry "
         "isn't guaranteed, so aim to be there early."),
        (("refund", "money back", "missed", "miss it", "forfeit"),
         "Every item is time-locked. If it's missed it's forfeited, with no refund and no guaranteed rebook. "
         "That's why we remind you and why travel insurance is worth having."),
        (("notice", "24 hours", "how far in advance", "change policy", "cancellation policy"),
         "Changes and cancellations need at least 24 hours notice and go through our team. "
         "We'll try, but can't guarantee it. Inside 24 hours it usually stays as booked."),
        (("reminder", "remind"),
         "We send reminders 24 hours, 2 hours and 30 minutes before each item. Reply CONFIRM to any of them "
         "so we know you're on track."),
        (("insurance",),
         "We strongly recommend travel insurance, since missed items aren't refunded."),
        (("what do you do", "what can you do", "who are you", "what is this", "services"),
         "We manage your whole trip once it's booked: hotel check-ins, taxi and airport transfers, "
         "restaurant bookings and event tickets. Our main job is keeping you on time, because missed items are gone."),
    ],
}


def facts_text() -> str:
    f = FACTS
    lines = [
        f"BUSINESS: {f['name']}, based in {f['city']}.",
        f"Office hours: {f['office_hours']}",
        f"Office line: {f['office_line']}. Urgent line (24/7): {f['urgent_line']}. Email: {f['email']}.",
        "POLICIES:",
    ] + [f"- {p}" for p in f["policies"]]
    return "\n".join(lines)
