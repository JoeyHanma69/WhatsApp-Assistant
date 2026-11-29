"""
core/notify.py
Ping Joey (the owner) on WhatsApp when something needs a human:
a new booking, an escalation, an urgent issue.

notify_owner(agent, text) sends from that agent's number to OWNER_WA_ID.
Every alert is also kept in an in-memory list so tests and /alerts can see it.
"""

import logging
import os

from core import whatsapp

logger = logging.getLogger(__name__)
SENT = []  # recent alerts, newest last


def notify_owner(agent: str, text: str) -> None:
    SENT.append({"agent": agent, "text": text})
    del SENT[:-200]
    owner = os.getenv("OWNER_WA_ID", "")
    prefix = {"itinerary": "ITINERARY", "freelance": "FREELANCE"}.get(agent, agent.upper())
    body = f"[{prefix}] {text}"
    if not owner:
        logger.info("[OWNER ALERT] %s", body)
        return
    pnid = os.getenv(f"{agent.upper()}_PHONE_NUMBER_ID") or os.getenv("WHATSAPP_PHONE_NUMBER_ID", "")
    token = os.getenv(f"{agent.upper()}_ACCESS_TOKEN") or os.getenv("WHATSAPP_ACCESS_TOKEN", "")
    whatsapp.send_text(pnid, owner, body, token)
