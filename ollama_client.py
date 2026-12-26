"""Small client for the optional local LLM."""
import json
import logging
import re
import time

import requests

logger = logging.getLogger(__name__)

_CHECK_TTL_SECONDS = 60
_last_check = (0.0, False)


def is_available():
    """Whether Ollama answers. Cached for a minute so a batch asks once."""
    global _last_check
    from config import OLLAMA_BASE_URL
    checked_at, available = _last_check
    if checked_at and time.monotonic() - checked_at < _CHECK_TTL_SECONDS:
        return available
    try:
        available = requests.get(f"{OLLAMA_BASE_URL}/api/tags", timeout=(0.5, 2)).status_code == 200
    except requests.RequestException:
        available = False
    _last_check = (time.monotonic(), available)
    return available


def generate_json(prompt, temperature=0.6, max_tokens=500, timeout=90):
    """Ask for a JSON object. Returns a dict, or None if anything went wrong."""
    from config import OLLAMA_BASE_URL, OLLAMA_MODEL
    if not is_available():
        return None
    try:
        resp = requests.post(
            f"{OLLAMA_BASE_URL}/api/generate",
            json={
                "model": OLLAMA_MODEL, "prompt": prompt, "stream": False, "format": "json",
                "options": {"temperature": temperature, "top_p": 0.9, "num_predict": max_tokens},
            },
            timeout=timeout,
        )
        if resp.status_code != 200:
            logger.warning("Ollama returned HTTP %s for model %s", resp.status_code, OLLAMA_MODEL)
            return None
        match = re.search(r"\{.*\}", resp.json().get("response", ""), re.DOTALL)
        parsed = json.loads(match.group(0)) if match else None
        return parsed if isinstance(parsed, dict) else None
    except (requests.RequestException, ValueError) as e:
        logger.warning("Ollama generation failed: %s", e)
        return None
