"""Cached-token helpers for the usage books.

The Meta API reports per-reply prompt caching as
usage.input_tokens_details.cached_tokens (observed live: 80-95% of input
cached from turn 4 on). These helpers read that count; 0 (or None for
the explicit variant) when the reply predates tracking.
"""
import math


def _number(value):
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return None
    if not math.isfinite(value):
        return None
    return value


def cached_tokens_or_none(usage):
    """Cached input tokens, or None when the usage predates tracking."""
    if not isinstance(usage, dict):
        return None
    direct = _number(usage.get('cached_input_tokens'))
    if direct is not None:
        return max(0, direct)
    details = usage.get('input_tokens_details')
    if isinstance(details, dict):
        found = _number(details.get('cached_tokens'))
        if found is not None:
            return max(0, found)
    return None


def cached_tokens(usage):
    """Cached input tokens in a usage dict (0 when not reported)."""
    return cached_tokens_or_none(usage) or 0
