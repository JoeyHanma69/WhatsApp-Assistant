"""
agents/freelance/config.py
Everything Joey might want to edit lives here: business name, call hours,
the services list and the FACTS block the bot answers from.

Any line in FACTS containing "TBC" is a placeholder. It is never sent to a
customer or shown to the LLM. Fill it in and delete "TBC" to make it live.
"""

import os
from datetime import datetime
from zoneinfo import ZoneInfo

AGENT_NAME = "freelance"
BUSINESS_NAME = os.getenv("BUSINESS_NAME", "Linao Tec")
OWNER_NAME = "Joey"
TZ = ZoneInfo("Australia/Melbourne")

# Discovery call hours (Melbourne time)
OPEN_HOUR = 9          # first call can start 9:00
CLOSE_HOUR = 17        # last call must finish by 17:00
WORKDAYS = {0, 1, 2, 3, 4}  # Mon-Fri
SLOT_MIN = 30          # calls start on the hour / half hour
CALL_MIN = 30          # discovery call length
MIN_NOTICE_MIN = 60    # don't book anything sooner than this from now
MAX_DAYS_AHEAD = 60    # how far ahead people can book

# What the confirmation says about how the call happens
CALL_METHOD = "Joey will call you on this number"

# Shown as a numbered list in the booking flow. Last one is the catch-all.
SERVICES = [
    "Website",
    "Web app",
    "Booking or ordering system",
    "AI chatbot / WhatsApp assistant",
    "Small business automation",
    "Fixes or maintenance",
    "Something else",
]

# ---- FACTS: the only things the bot is allowed to say about the business ----
FACTS = {
    "about": (
        f"{BUSINESS_NAME} is Joey's freelance software business. Sole trader, ABN registered, based in Melbourne VIC.\n"
        "Joey is a Computer Science graduate from Swinburne and builds websites and web apps for small businesses."
    ),
    "services": (
        "Websites\n"
        "Web apps\n"
        "Booking and ordering systems\n"
        "AI chatbots and WhatsApp assistants\n"
        "Small business automation (cutting down repetitive admin)\n"
        "Fixes and maintenance for existing sites"
    ),
    "who": (
        "Small businesses, sole traders and local services that want a website, online bookings or ordering, "
        "or to save time with some automation. You don't need to be technical."
    ),
    "process": (
        "1. Free 30-minute discovery call to talk through what you need\n"
        "2. Joey sends you a quote\n"
        "3. Build\n"
        "4. Launch\n"
        "5. Support after launch"
    ),
    "pricing": (
        "Every job is quoted, there's no fixed price list.\n"
        "The 30-minute discovery call is free, and Joey sends a quote after it based on what you actually need."
    ),
    "timelines": (
        "Timelines depend on the job and Joey confirms them in your quote.\n"
        "TBC: simple website roughly [X] weeks\n"
        "TBC: web app or booking system roughly [X] weeks"
    ),
    "payment": (
        "Payment terms are set out in your quote.\n"
        "TBC: [X]% deposit to start, balance on launch"
    ),
    "work": (
        "Recent project: a website for a Mandarin tutoring business, qemandarin.com.au"
    ),
    "support": (
        "Joey can look after fixes, updates and maintenance after launch, including sites he didn't build. "
        "What's included is worked out in the quote."
    ),
    "contact": (
        "Message here on WhatsApp, or book a free call.\n"
        "TBC: email [your email]"
    ),
    "hours": (
        "Calls are Monday to Friday, 9am to 5pm Melbourne time."
    ),
}

# Keyword phrases that map a question to a FACTS section (first match wins).
FAQ_KEYWORDS = [
    ("pricing", ["how much", "cost", "price", "pricing", "quote", "rate", "charge", "budget", "expensive", "cheap", "fee"]),
    ("timelines", ["how long", "timeline", "turnaround", "how quick", "how fast", "how soon", "weeks", "take to build"]),
    ("payment", ["payment", "pay ", "deposit", "invoice", "instalment", "upfront"]),
    ("process", ["how does it work", "how it works", "how do you work", "process", "steps", "what happens"]),
    ("work", ["portfolio", "example", "past work", "previous work", "qemandarin", "done before", "built before",
              "what have you built", "projects", "clients"]),
    ("support", ["maintenance", "maintain", "broken", "fix", "update my", "support", "look after", "hosting"]),
    ("who", ["who do you work", "who is it for", "who's it for", "who for", "small business", "what kind of business"]),
    ("contact", ["contact", "email", "phone number", "reach you", "get in touch"]),
    ("hours", ["hours", "open", "what time", "when are you", "available"]),
    ("services", ["services", "what do you do", "what do you offer", "what can you", "website", "web app", "chatbot",
                  "whatsapp", "automation", "automate", "booking system", "ordering system", "online store", "ecommerce"]),
    ("about", ["who are you", "about you", "who is joey", "about joey", "abn", "where are you", "based", "located",
               "melbourne", "swinburne", "qualified", "experience"]),
]

# ---- clock (injectable for tests) ----
_fixed_now = None


def set_now(dt=None):
    """Freeze "now" for tests. Pass None to go back to the real clock. Naive datetimes are treated as Melbourne time."""
    global _fixed_now
    if dt is not None and dt.tzinfo is None:
        dt = dt.replace(tzinfo=TZ)
    _fixed_now = dt


def now() -> datetime:
    return _fixed_now.astimezone(TZ) if _fixed_now else datetime.now(TZ)


def fact(key: str) -> str:
    """A FACTS section with placeholder (TBC) lines removed."""
    lines = [ln for ln in FACTS.get(key, "").splitlines() if "TBC" not in ln]
    return "\n".join(lines).strip()


def facts_text() -> str:
    return "\n\n".join(f"{k.upper()}:\n{fact(k)}" for k in FACTS if fact(k))
