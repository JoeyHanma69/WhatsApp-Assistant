Itinerary agent: Southern Compass Itineraries (Melbourne, VIC)
===============================================================

What it does
------------
WhatsApp concierge for a fictional company that runs a client's whole trip once
it's booked: hotel check-ins, taxis/transfers, restaurant bookings, event
tickets. Everything is time-locked: miss it and it's gone. So the bot's job is
keeping people on time and catching problems early.

Same three tiers as TourDesk:
  Automated  greeting, itinerary lookups, confirm, FAQ from the facts
  Assisted   change/cancel requests and unknown questions: saved to
             itin_requests, Joey pinged, nothing promised
  Escalate   running late, missed, driver no-show, locked out, lost, medical,
             safety. Keyword safety net, checked FIRST (before verification,
             unlike TourDesk). Replies with the urgent line, how long the vendor
             holds, and pings Joey with client, item and time left. Medical or
             danger words get "call 000" first and no booking talk.

Verify before reveal: booking ref + full name (every part, whole words) must
match before anything is shown or a number gets linked. Wrong name and fake ref
get the identical reply. 3 failed tries locks the number out and pings Joey.
Once verified, the wa_id is linked in itin_links and gets reminders.

Files
-----
  facts.py      FACTS: the ONLY place business facts live. Hours, phone lines,
                grace windows, 24h rule, reminder stages, policy lines (fed to
                the LLM), canned FAQ answers (used when AI is off).
  data.py       tables (itin_*), SEED demo data, time helpers, queries
  bot.py        handle_message() and the keyword lists
  reminders.py  send_due_reminders() + CLI

Editing facts
-------------
Change FACTS in facts.py. The LLM prompt, canned answers, escalation text and
grace windows all read from it. Phone numbers are ACMA fiction numbers, swap
them for real ones.

Editing seed data
-----------------
SEED in data.py. Each item time is either minutes from now (int) or
(days from today, "HH:MM") in Melbourne time. Demo trips are rebuilt around the
current time when all their items are in the past. ITINERARY_SEED=false skips
seeding. Seeded test numbers: SCI1001 Mia Thompson 61400000101,
SCI1002 Daniel Nguyen 61400000102, SCI1004 Tom O'Connor 61400000104.
SCI1003 Aisha Rahman isn't linked, use it to demo verification.

Reminders
---------
24h, 2h and 30 min before each item, once per stage per number. If the cron
missed a window only the tightest due stage is sent. Unconfirmed at 30 min
pings Joey. A bare "yes"/"confirm" after a reminder confirms that item.

  python -m agents.itinerary.reminders

Cron (every 5 min):
  */5 * * * * cd /path/to/whatsapp-assistant && .venv/bin/python -m agents.itinerary.reminders >> data/reminders.log 2>&1

Needs ITINERARY_PHONE_NUMBER_ID and ITINERARY_ACCESS_TOKEN (or
WHATSAPP_ACCESS_TOKEN). DRY_RUN=true just logs.

Heads up for going live: WhatsApp only allows free-form text within 24h of the
client's last message. Reminders to someone who hasn't messaged recently need an
approved message template, which core/whatsapp.py doesn't send yet.

Tests
-----
  cd /home/claude/whatsapp-assistant && DRY_RUN=true python -m pytest tests/test_itinerary.py -q

Sample conversation (real output, times depend on when you run it)
------------------------------------------------------------------
  Client: SCI1001
  Bot:    Thanks. To protect your trip details, what's the full name on booking SCI1001?
  Client: Mia Thompson
  Bot:    Thanks Mia, you're verified for SCI1001 (Melbourne & Great Ocean Road, 4 nights)...
          Next up: Airport transfer to hotel, today 6:55pm at Melbourne Airport T2, arrivals door 4.
  Client: confirm
  Bot:    Done, Airport transfer to hotel today 6:55pm is confirmed. Remember the driver waits
          10 min, then leaves.
  Client: can I move dinner to 8pm?
  Bot:    Got it, I've passed that to the team... it's less than 24 hours away, so a change
          usually isn't possible. Until you hear back, treat it as still booked.
  Client: I'm stuck in traffic, going to miss my dinner
  Bot:    Call our 24/7 urgent line now on 0491 570 156... They hold the table for 15 min,
          so you have until 7:45pm, that's 1h 38m from now.
