"""
core/whatsapp.py
WhatsApp Cloud API: parse inbound webhooks, send text replies, verify signatures.
"""

import hashlib
import hmac
import logging
import os

import requests

logger = logging.getLogger(__name__)
GRAPH_VERSION = os.getenv("GRAPH_API_VERSION", "v23.0")


def verify_signature(raw_body: bytes, header: str) -> bool:
    """Check X-Hub-Signature-256. Skipped if WHATSAPP_APP_SECRET is unset (local dev)."""
    secret = os.getenv("WHATSAPP_APP_SECRET", "")
    if not secret:
        return True
    if not header or not header.startswith("sha256="):
        return False
    expected = hmac.new(secret.encode(), raw_body, hashlib.sha256).hexdigest()
    return hmac.compare_digest(expected, header[7:])


def parse_inbound(payload: dict) -> list:
    """Return a list of inbound text messages:
    [{"phone_number_id", "wa_id", "name", "text", "message_id"}]
    Non-text messages come through with text set to "" so agents can say they only read text.
    """
    out = []
    for entry in payload.get("entry", []):
        for change in entry.get("changes", []):
            value = change.get("value", {})
            pnid = value.get("metadata", {}).get("phone_number_id", "")
            names = {c.get("wa_id"): c.get("profile", {}).get("name") for c in value.get("contacts", [])}
            for m in value.get("messages", []):
                text = ""
                if m.get("type") == "text":
                    text = m.get("text", {}).get("body", "")
                elif m.get("type") == "interactive":
                    i = m.get("interactive", {})
                    text = (i.get("button_reply") or i.get("list_reply") or {}).get("title", "")
                elif m.get("type") == "button":
                    text = m.get("button", {}).get("text", "")
                out.append({"phone_number_id": pnid, "wa_id": m.get("from", ""),
                            "name": names.get(m.get("from")), "text": text,
                            "message_id": m.get("id", "")})
    return out


def send_template(phone_number_id: str, to: str, template: str, params: list, token: str,
                  lang: str = "en") -> bool:
    """Send an approved template (needed outside the 24h customer service window).
    params fill {{1}}, {{2}}, ... in the template body, in order."""
    if os.getenv("DRY_RUN", "false").lower() == "true" or not token:
        logger.info("[DRY_RUN] template %s to=%s params=%s", template, to, params)
        return True
    url = f"https://graph.facebook.com/{GRAPH_VERSION}/{phone_number_id}/messages"
    r = requests.post(url, timeout=15, headers={"Authorization": f"Bearer {token}"},
                      json={"messaging_product": "whatsapp", "to": to, "type": "template",
                            "template": {"name": template, "language": {"code": lang},
                                         "components": [{"type": "body", "parameters": [
                                             {"type": "text", "text": str(p)} for p in params]}]}})
    if r.status_code >= 300:
        logger.error("WhatsApp template send failed %s: %s", r.status_code, r.text)
        return False
    return True


def send_text(phone_number_id: str, to: str, body: str, token: str) -> bool:
    """Send a plain text message. Returns True on success. Logs instead of sending if DRY_RUN=true."""
    if os.getenv("DRY_RUN", "false").lower() == "true" or not token:
        logger.info("[DRY_RUN] to=%s via=%s: %s", to, phone_number_id, body)
        return True
    url = f"https://graph.facebook.com/{GRAPH_VERSION}/{phone_number_id}/messages"
    r = requests.post(url, timeout=15, headers={"Authorization": f"Bearer {token}"},
                      json={"messaging_product": "whatsapp", "to": to, "type": "text",
                            "text": {"preview_url": False, "body": body[:4096]}})
    if r.status_code >= 300:
        logger.error("WhatsApp send failed %s: %s", r.status_code, r.text)
        return False
    return True
