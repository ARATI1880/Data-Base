#!/usr/bin/env python3
"""Shared Gemini call helper that respects 429 rate limits.

Parses the retryDelay from RESOURCE_EXHAUSTED errors and sleeps accordingly,
with exponential backoff for other transient failures (503, 504).
"""
import json
import re
import time


class QuotaExhausted(Exception):
    """Raised when the daily request quota is exhausted."""


def is_daily_quota(exc: Exception) -> bool:
    text = str(exc).lower()
    return (
        "requests per day" in text
        or "perday" in text
        or "per day" in text
        or ("quota" in text and "day" in text)
    )


def retry_delay(exc: Exception) -> int | None:
    text = str(exc)
    m = re.search(r"retryDelay['\"]?\s*[:=]\s*['\"]?(\d+)", text)
    if m:
        return int(m.group(1))
    m = re.search(r"retry in (\d+)", text)
    if m:
        return int(m.group(1))
    return None


def generate_json(client, model, contents, config, attempts: int = 6,
                  base_sleep: float = 2.0):
    """Call generate_content and return parsed JSON, retrying on failures."""
    last: Exception | None = None
    for attempt in range(1, attempts + 1):
        try:
            resp = client.models.generate_content(
                model=model, contents=contents, config=config
            )
            return json.loads(resp.text)
        except Exception as exc:  # noqa: BLE001
            if is_daily_quota(exc):
                raise QuotaExhausted(str(exc)) from exc
            last = exc
            delay = retry_delay(exc)
            if delay is None:
                delay = base_sleep * attempt
            delay = min(delay, 90)
            print(f"  [retry {attempt}/{attempts}] {str(exc)[:90]} (sleep {delay}s)")
            time.sleep(delay)
    raise last  # type: ignore[misc]
