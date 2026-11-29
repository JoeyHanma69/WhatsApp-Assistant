# Freelance agent (Linao Tec)

WhatsApp assistant for Joey's freelance web dev business. It:

- greets new contacts and offers: 1 services, 2 FAQs, 3 book a call
- answers questions from the FACTS block only (LLM if USE_AI_REPLIES=true, keyword-matched canned answers if not)
- passes anything it can't answer to Joey (owner alert) instead of guessing
- books free 30-min discovery calls with a fixed step-by-step flow (no LLM): name, service, day, time, YES to confirm
- handles "my booking", "reschedule", "cancel my booking", and "cancel" to stop mid-flow
- alerts Joey on new bookings, reschedules, cancellations, and when someone wants a person, complains or says it's urgent

## Files

- config.py: business name, call hours, services list, FACTS. This is the file to edit.
- booking.py: appointments table, free_slots(), slot checks
- timeparse.py: date/time parser (stdlib only)
- agent.py: handle_message() and the booking state machine

## Editing facts and hours

Everything is in config.py.

- Business name: set the BUSINESS_NAME env var (defaults to "Linao Tec").
- FACTS: one dict of sections. Any line containing "TBC" is a placeholder and is never sent to customers or the LLM. Fill in the real value and delete "TBC" to make it live. The timelines, payment terms and email lines are TBC right now.
- FAQ_KEYWORDS: phrases that map a question to a FACTS section when AI is off.
- Hours: OPEN_HOUR, CLOSE_HOUR, WORKDAYS, SLOT_MIN, CALL_MIN, MIN_NOTICE_MIN (default 60), MAX_DAYS_AHEAD (default 60). All Melbourne time.
- CALL_METHOD: what the confirmation says about how the call happens.

There's no public-holiday list yet. Joey can cancel/reschedule by hand if someone books one.

## Date input it understands

today, tomorrow, day after tomorrow, monday / next tuesday / this friday, 3/12, 3/12/2026, 3 Dec, Dec 3, 3rd of December, 2026-12-03. Times: 2pm, 2:30 pm, 14:00, noon, "at 3", morning, afternoon/arvo. Both can come in one message ("next tue 2pm").

Notes: 3/12 is 3 December. A plain weekday or "next X" means the next one coming up (on a Monday, "monday" means next week). Bare "2:30" or "3" is read as afternoon. The summary always shows the actual date before YES.

## Testing

    cd /home/claude/whatsapp-assistant
    DRY_RUN=true python -m pytest tests/test_freelance.py -q

Tests freeze the clock with freelance.set_now(datetime(...)) and use a temp DB via DB_PATH.

## Sample conversation

    > hi
    Hi Sam, thanks for getting in touch with Linao Tec.
    I'm Joey's assistant. Joey builds websites, web apps and booking systems for small businesses in Melbourne.
    Reply 1 for services, 2 for common questions, or 3 to book a free 30-min call with Joey.
    > how much does it cost?
    Every job is quoted, there's no fixed price list. ...
    > 3
    Sure. Should I put the booking under Sam Lee? Reply yes, or send the name you'd like.
    > yes
    Thanks Sam. What do you need help with? 1. Website ... 7. Something else
    > 1
    What day suits for the call? Calls are Mon-Fri, 9am-5pm Melbourne time.
    > saturday
    Sat 5 Dec is a weekend. Calls are Monday to Friday only.
    Free times: 1. Mon 7 Dec, 9:00am  2. Mon 7 Dec, 9:30am  3. Mon 7 Dec, 10:00am
    > tomorrow 2pm
    Here's what I've got: Name: Sam Lee / Service: Website / When: Tue 1 Dec, 2:00pm ... Reply YES to confirm
    > yes
    You're booked in, Sam. Joey will call you on this number on Tue 1 Dec, 2:00pm (Melbourne time).
