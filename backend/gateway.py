"""Alumnx Talent Hunt transport. The contest credential has one fixed destination."""
import os
import ssl
import uuid
from datetime import datetime, timezone
from functools import lru_cache

import httpx
import truststore
from google import genai
from google.genai import errors, types

from . import budget

ORIGIN = "https://fde-talent-hunt-geminikeys.onrender.com"
DEFAULT_MODEL = "gemini-3.5-flash-lite"
MAX_BODY_BYTES = 200_000
# Both tasks return short labels or IDs. This cap includes reasoning.
OUTPUT_TOKENS = 1024
# Standard USD per million text tokens (input, output, cached input).
# https://ai.google.dev/gemini-api/docs/pricing
PRICES = {
    DEFAULT_MODEL: (0.30, 2.50, 0.03),
    "gemini-3.1-flash-lite": (0.25, 1.50, 0.025),
    "gemini-3.6-flash": (1.50, 7.50, 0.15),
    "gemini-4-hydrogen": (1.50, 7.50, 0.075),
}


def prices(model):
    if model == "gemini-3.6-flash" and datetime.now(timezone.utc).year < 2027:
        return (0.75, 3.75, 0.075)
    return PRICES.get(model, (None, None, None))


def credential():
    return os.getenv("GEMINI_FDE_TALENT_HUNT_KEY", "").strip()


def model_name():
    return os.getenv("GEMINI_FDE_MODEL", "").strip() or DEFAULT_MODEL


@lru_cache(maxsize=1)
def _tls():
    return truststore.SSLContext(ssl.PROTOCOL_TLS_CLIENT)


def _reason(code, detail):
    # Convert provider diagnostics to fixed labels before returning to the app.
    if code in (401, 403) or "api key not valid" in detail.lower():
        return "auth"
    if code in (400, 404) and "model" in detail.lower():
        return "model"
    if code == 429:
        return "monthly" if "monthly" in detail.lower() or "budget" in detail.lower() else "rate"
    return "upstream"


def status():
    key = credential()
    if not key:
        return None
    data = budget.status(key)
    selected = model_name()
    if selected not in PRICES:
        data["blocked"] = "model"
    data["model"] = selected if selected in PRICES else None
    return data


def refresh():
    """Only the balance is retained. The response can also contain an account identifier."""
    key = credential()
    if not key:
        return None
    if budget.reserve(key, usage=True, min_interval=60):
        return status()
    try:
        response = httpx.get(
            ORIGIN + "/v1/usage", headers={"Authorization": "Bearer " + key},
            verify=_tls(), timeout=12, follow_redirects=False,
        )
        if response.is_success:
            amount = response.json()["remaining_usd"]
            if isinstance(amount, bool):
                raise ValueError("Invalid balance")
            budget.update_usage(key, float(amount))
        else:
            budget.fail(key, _reason(response.status_code, response.text), usage=True)
    except (httpx.HTTPError, OSError, ValueError, TypeError, KeyError, OverflowError):
        budget.fail(key, "upstream", usage=True)
    return status()


class Unavailable(Exception):
    """A local decision to skip the request before sending any bytes."""


def generate(key, model, prompt, stage, account):
    """Return (text, reason). Call account(metadata) exactly once per attempted generation."""
    if model not in PRICES:
        return None, "model"
    if stage not in {"Knowledge retrieval", "Sentiment"} or not prompt:
        return None, "upstream"
    if len(prompt.encode("utf-8")) > MAX_BODY_BYTES:
        return None, "size"
    balance = refresh()
    if not balance or balance["blocked"]:
        return None, balance["blocked"] if balance else "auth"
    if balance["remainingUsd"] is None or balance["syncError"]:
        return None, "upstream"

    url = f"{ORIGIN}/v1beta/models/{model}:generateContent"
    ticket = uuid.uuid4().hex
    sent = False
    metadata = None

    def check_request(request):
        nonlocal sent
        if sent or request.method != "POST" or str(request.url) != url:
            raise Unavailable("upstream")
        # Measure the SDK's complete serialized JSON, including escapes and config.
        size = len(request.content)
        if size > MAX_BODY_BYTES:
            raise Unavailable("size")
        rate_in, rate_out, _ = prices(model)
        ceiling = (size * rate_in + OUTPUT_TOKENS * rate_out) / 1_000_000
        blocked = budget.reserve(key, ticket=ticket, ceiling=ceiling)
        if blocked:
            raise Unavailable(blocked)
        sent = True

    try:
        with httpx.Client(verify=_tls(), follow_redirects=False,
                          event_hooks={"request": [check_request]}) as transport:
            options = types.HttpOptions(
                base_url=ORIGIN, api_version="v1beta", timeout=20_000,
                retry_options=types.HttpRetryOptions(attempts=1), httpx_client=transport,
            )
            with genai.Client(api_key=key, vertexai=False, http_options=options) as client:
                result = client.models.generate_content(
                    model=model, contents=prompt,
                    config=types.GenerateContentConfig(
                        max_output_tokens=OUTPUT_TOKENS, temperature=0.1,
                        automatic_function_calling=types.AutomaticFunctionCallingConfig(disable=True),
                    ),
                )
        if result.usage_metadata:
            metadata = result.usage_metadata.model_dump(by_alias=True, exclude_none=True)
        answer = (result.text or "").strip()
        if answer:
            return answer, None
        return None, "upstream"
    except Unavailable as exc:
        return None, exc.args[0]
    except errors.APIError as exc:
        reason = _reason(exc.code, str(exc.details))
    except (httpx.HTTPError, OSError, ValueError, KeyError, TypeError, AttributeError, RuntimeError):
        reason = "upstream"
    finally:
        if sent:
            estimate = account(metadata)
            budget.settle(key, ticket, estimate)
    budget.fail(key, reason)
    return None, reason
