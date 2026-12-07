"""Thin wrapper over the Anthropic SDK: one place for the model, fallback and refusal handling."""
from __future__ import annotations

import logging
from typing import Any

from .. import config

log = logging.getLogger("dashboard")

MODEL = "claude-sonnet-5-5"
FALLBACK_BETA = "server-side-fallback-2026-07-01"
TIMEOUT_SECONDS = 30.0


class AiUnavailable(RuntimeError):
    """No key, a refusal, or an API error. Callers fall back to the rule-based output."""


def make_client(timeout: float = TIMEOUT_SECONDS) -> Any | None:
    key = config.get_secret("ANTHROPIC_API_KEY", required=False)
    if not key:
        return None
    import anthropic  # imported lazily: the rule-based paths never need it

    return anthropic.Anthropic(api_key=key, timeout=timeout, max_retries=1)


def create(client: Any, **params: Any) -> Any:
    """messages.create with server-side fallback on refusals; raises AiUnavailable on failure."""
    import anthropic

    try:
        response = client.beta.messages.create(
            model=MODEL,
            betas=[FALLBACK_BETA],
            fallbacks="default",
            **params,
        )
    except anthropic.APIError as exc:  # typed SDK errors only: rate limit, 5xx, network, bad request
        log.warning("claude call failed (%s)", type(exc).__name__)
        raise AiUnavailable(type(exc).__name__) from None
    if response.stop_reason == "refusal":
        category = getattr(response.stop_details, "category", None) if response.stop_details else None
        log.warning("claude refused (%s)", category)
        raise AiUnavailable("refusal")
    return response


def text_of(response: Any) -> str:
    return "".join(b.text for b in response.content if getattr(b, "type", "") == "text").strip()
