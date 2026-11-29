"""
core/llm.py
Shared LLM helper. Same provider switch as tourdesk: ollama (local) or anthropic.

    chat(system_prompt, history) -> str | None

history is a list of {"role": "user"|"assistant", "content": str}.
Returns None if AI is off or the call fails, so every agent MUST have a
non-AI fallback reply. The app runs fine with USE_AI_REPLIES=false.
"""

import os
import logging
from typing import Optional

logger = logging.getLogger(__name__)
_clients = {}


def enabled() -> bool:
    return os.getenv("USE_AI_REPLIES", "false").strip().lower() in ("1", "true", "yes", "on")


def _provider() -> str:
    return os.getenv("AI_PROVIDER", "ollama").strip().lower()


def chat(system_prompt: str, history: list) -> Optional[str]:
    if not enabled():
        return None
    try:
        if _provider() == "anthropic":
            return _anthropic(system_prompt, history)
        return _ollama(system_prompt, history)
    except Exception as e:  # never let the LLM take the bot down
        logger.warning("LLM call failed: %s", e)
        return None


def _ollama(system_prompt, history):
    if "ollama" not in _clients:
        import ollama
        _clients["ollama"] = ollama.Client(host=os.getenv("OLLAMA_HOST", "http://localhost:11434"))
    resp = _clients["ollama"].chat(
        model=os.getenv("OLLAMA_MODEL", "llama3.2"),
        messages=[{"role": "system", "content": system_prompt}] + history,
        options={
            "temperature": float(os.getenv("OLLAMA_TEMPERATURE", "0.3")),
            "num_predict": int(os.getenv("OLLAMA_MAX_TOKENS", "300")),
        },
        keep_alive=os.getenv("OLLAMA_KEEP_ALIVE", "10m"),
    )
    msg = resp["message"]["content"] if isinstance(resp, dict) else resp.message.content
    return (msg or "").strip() or None


def _anthropic(system_prompt, history):
    if "anthropic" not in _clients:
        import anthropic
        _clients["anthropic"] = anthropic.Anthropic()
    resp = _clients["anthropic"].messages.create(
        model=os.getenv("AI_MODEL", "claude-sonnet-5-5"),
        max_tokens=int(os.getenv("AI_MAX_TOKENS", "400")),
        system=system_prompt,
        messages=history,
    )
    text = "".join(b.text for b in resp.content if getattr(b, "type", "") == "text")
    return text.strip() or None
