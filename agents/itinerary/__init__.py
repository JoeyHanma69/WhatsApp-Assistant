"""
agents/itinerary — WhatsApp concierge for Southern Compass Itineraries (Melbourne).

Contract used by app.py:
    AGENT_NAME, init(), handle_message(wa_id, text, name), send_due_reminders(now=None)
"""

import os

from agents.itinerary import data
from agents.itinerary.bot import handle_message

AGENT_NAME = "itinerary"


def init() -> None:
    """Create tables and seed demo trips. Safe to call every start-up.
    Set ITINERARY_SEED=false to skip the demo data."""
    data.init_db()
    if os.getenv("ITINERARY_SEED", "true").lower() != "false":
        data.seed()


def send_due_reminders(now=None) -> list:
    """Send 24h / 2h / 30m reminders that are due. See reminders.py."""
    from agents.itinerary import reminders
    return reminders.send_due_reminders(now)


__all__ = ["AGENT_NAME", "init", "handle_message", "send_due_reminders"]
