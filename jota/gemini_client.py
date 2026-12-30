"""Gemini access for the autonomous pipeline. A thin guard over jota/gemini.py.

Free tier only. The model list comes from governance config and must be a subset of the free models in gemini.MODELS.
A paid fallback is refused outright. The key is read by jota/gemini.py, sent in a header, never logged or returned.
"""
from __future__ import annotations

from . import gemini

GeminiError = gemini.GeminiError


class PaidFallbackRefused(RuntimeError):
    pass


def allowed_models(cfg: dict) -> list[str]:
    """Configured models that this build knows to be free-tier. Anything else is dropped, never substituted."""
    if cfg["models"].get("paid_fallback"):
        raise PaidFallbackRefused("paid_fallback is not supported. Remove it from governance_config.yaml.")
    return [m for m in cfg["models"]["allowed"] if m in gemini.MODELS]


def available(cfg: dict) -> tuple[bool, str]:
    if not gemini.ready():
        return False, "No Gemini key is set."
    try:
        if not allowed_models(cfg):
            return False, "No allowed free-tier model is configured."
    except PaidFallbackRefused as exc:
        return False, str(exc)
    return True, ""


def call(parts: list[dict], cfg: dict, *, temperature: float = 0.3, client=None) -> gemini.Reply:
    """One request. Raises GeminiError (key, video, quota, network, blocked, incomplete, server)."""
    return gemini.generate(parts, max_tokens=int(cfg["models"]["max_output_tokens"]), temperature=temperature,
                           client=client, models=allowed_models(cfg))
