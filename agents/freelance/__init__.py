"""Freelance agent (Linao Tec): FAQs from a facts block + discovery-call booking."""

from . import booking
from .agent import handle_message
from .booking import free_slots
from .config import AGENT_NAME, BUSINESS_NAME, now, set_now
from .timeparse import parse_date, parse_datetime, parse_time


def init() -> None:
    booking.init()


__all__ = ["AGENT_NAME", "BUSINESS_NAME", "init", "handle_message", "free_slots", "set_now", "now",
           "parse_date", "parse_time", "parse_datetime"]
