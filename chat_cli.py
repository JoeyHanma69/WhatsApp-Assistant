"""
Talk to either agent in your terminal, no WhatsApp needed.

    python chat_cli.py freelance
    python chat_cli.py itinerary --phone 61400000001

Type /quit to exit, /alerts to see what would have been sent to you (the owner).
"""

import argparse
import os

os.environ.setdefault("DRY_RUN", "true")

from dotenv import load_dotenv  # noqa: E402

load_dotenv()

from app import AGENTS, run_agent  # noqa: E402
from core import notify  # noqa: E402


def main():
    p = argparse.ArgumentParser()
    p.add_argument("agent", choices=list(AGENTS))
    p.add_argument("--phone", default="61400000000", help="pretend WhatsApp number of the customer")
    p.add_argument("--name", default=None, help="pretend WhatsApp profile name")
    a = p.parse_args()
    print(f"Chatting with {a.agent} as {a.phone}. /quit to exit.\n")
    while True:
        try:
            text = input("you> ").strip()
        except (EOFError, KeyboardInterrupt):
            break
        if text == "/quit":
            break
        if text == "/alerts":
            for x in notify.SENT:
                print(f"  [owner <- {x['agent']}] {x['text']}")
            continue
        before = len(notify.SENT)
        print(f"bot> {run_agent(a.agent, a.phone, text, a.name)}\n")
        for x in notify.SENT[before:]:
            print(f"  (alert to you) {x['text']}\n")


if __name__ == "__main__":
    main()
