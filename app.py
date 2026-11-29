"""
app.py — one Flask server, one webhook, two WhatsApp agents.

Routing: Meta sends every message with the phone_number_id it arrived on.
    ITINERARY_PHONE_NUMBER_ID -> agents.itinerary   (itinerary company)
    FREELANCE_PHONE_NUMBER_ID -> agents.freelance   (Linao Tec)
If you only have ONE number, set DEFAULT_AGENT and the other agent is
reachable by the customer typing "#itinerary" or "#freelance".

Run:   python app.py
Test without WhatsApp:
    curl -X POST localhost:5000/test/freelance -H 'Content-Type: application/json' \
         -d '{"wa_id":"61400000000","text":"hi"}'
"""

import logging
import os
import threading

from dotenv import load_dotenv
from flask import Flask, jsonify, request

load_dotenv()

from core import notify, store, whatsapp  # noqa: E402
from agents import freelance, itinerary  # noqa: E402

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
log = logging.getLogger("app")

AGENTS = {"itinerary": itinerary, "freelance": freelance}
_seen_ids = set()  # Meta retries webhooks; don't answer twice

app = Flask(__name__)
store.init()
for _a in AGENTS.values():
    if hasattr(_a, "init"):
        _a.init()


def pick_agent(phone_number_id: str, wa_id: str, text: str) -> str:
    t = (text or "").strip().lower()
    if t.startswith("#itinerary"):
        store.set_state("router", wa_id, {"agent": "itinerary"})
    elif t.startswith("#freelance"):
        store.set_state("router", wa_id, {"agent": "freelance"})
    for name in AGENTS:
        if phone_number_id and phone_number_id == os.getenv(f"{name.upper()}_PHONE_NUMBER_ID"):
            return name
    return store.get_state("router", wa_id).get("agent") or os.getenv("DEFAULT_AGENT", "freelance")


def run_agent(agent: str, wa_id: str, text: str, name=None) -> str:
    mod = AGENTS[agent]
    store.add_message(agent, wa_id, "user", text or "[non-text message]")
    try:
        reply = mod.handle_message(wa_id, text, name)
    except Exception:
        log.exception("agent %s crashed", agent)
        reply = "Sorry, something went wrong on our side. A real person will get back to you shortly."
        notify.notify_owner(agent, f"Agent error on chat with {wa_id}. Last message: {text!r}")
    store.add_message(agent, wa_id, "assistant", reply)
    return reply


@app.get("/webhook")
def verify():
    mode = request.args.get("hub.mode", "")
    got = (request.args.get("hub.verify_token") or "").strip()
    expected = (os.getenv("WHATSAPP_VERIFY_TOKEN") or "").strip()
    if mode == "subscribe" and expected and got == expected:
        return request.args.get("hub.challenge", ""), 200
    # Say why, so setup problems are easy to spot (the expected token is never shown)
    if not expected:
        why = "WHATSAPP_VERIFY_TOKEN is empty on the server. Check .env and restart app.py."
    elif mode != "subscribe":
        why = f"hub.mode was {mode!r}, expected 'subscribe'."
    else:
        why = (f"token mismatch: received {got!r} ({len(got)} chars), "
               f"server expects {len(expected)} chars. Check .env and restart app.py.")
    log.warning("Webhook verify failed: %s", why)
    return f"forbidden: {why}", 403


@app.post("/webhook")
def inbound():
    if not whatsapp.verify_signature(request.get_data(), request.headers.get("X-Hub-Signature-256", "")):
        return "bad signature", 401
    for msg in whatsapp.parse_inbound(request.get_json(silent=True) or {}):
        if msg["message_id"] in _seen_ids:
            continue
        _seen_ids.add(msg["message_id"])
        threading.Thread(target=_process, args=(msg,), daemon=True).start()
    return "ok", 200  # answer Meta fast, reply in the background


def _process(msg):
    agent = pick_agent(msg["phone_number_id"], msg["wa_id"], msg["text"])
    reply = run_agent(agent, msg["wa_id"], msg["text"], msg["name"])
    token = os.getenv(f"{agent.upper()}_ACCESS_TOKEN") or os.getenv("WHATSAPP_ACCESS_TOKEN", "")
    whatsapp.send_text(msg["phone_number_id"], msg["wa_id"], reply, token)


@app.post("/test/<agent>")
def test_agent(agent):
    if agent not in AGENTS:
        return jsonify(error=f"unknown agent, use one of {list(AGENTS)}"), 404
    body = request.get_json(force=True)
    reply = run_agent(agent, body.get("wa_id", "test-user"), body.get("text", ""), body.get("name"))
    return jsonify(agent=agent, reply=reply)


@app.get("/alerts")
def alerts():
    return jsonify(notify.SENT[-50:])


@app.get("/health")
def health():
    return jsonify(ok=True, agents=list(AGENTS))


if __name__ == "__main__":
    app.run(host="0.0.0.0", port=int(os.getenv("PORT", "5000")))
