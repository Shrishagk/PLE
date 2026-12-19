"""Configurable token-cost lookup for monitoring and evaluation plots.

Rates are USD per 1M tokens. Override via `PLE_MODEL_PRICING_JSON` env var
or pass `pricing_table` explicitly when official pricing updates.
"""

from __future__ import annotations

import json
import os
from typing import Any

# Placeholder reference rates (USD / 1M tokens) — verify against official
# Google Cloud Model Garden / partner pricing before publishing Writeup numbers.
DEFAULT_PRICING: dict[str, tuple[float, float, float]] = {
    # model_substring: (input_per_1m, output_per_1m, cached_input_per_1m)
    "gemini-3.8-flash": (0.15, 0.60, 0.0375),
    "gemini-3.1-pro": (1.25, 10.00, 0.3125),
    "gemini-4-carbon": (2.00, 12.00, 0.50),
    "gemini-4-neon": (1.50, 9.00, 0.375),
    "gemini-4-hydrogen": (0.50, 3.00, 0.125),
    "gemini-4-argon": (1.25, 8.00, 0.3125),
    "claude-opus-5-5": (5.00, 25.00, 0.50),
    "gemma-4-26b": (0.10, 0.30, 0.05),
    "gpt-oss-120b": (0.40, 1.20, 0.20),
    "glm-5.2": (0.50, 1.80, 0.25),
    "llama-4-maverick": (0.35, 1.00, 0.175),
}


def _load_table() -> dict[str, tuple[float, float, float]]:
    table = dict(DEFAULT_PRICING)
    raw = os.environ.get("PLE_MODEL_PRICING_JSON")
    if raw:
        try:
            custom: dict[str, Any] = json.loads(raw)
            for k, v in custom.items():
                if isinstance(v, (list, tuple)) and len(v) >= 2:
                    cached = float(v[2]) if len(v) >= 3 else float(v[0]) * 0.25
                    table[k.lower()] = (float(v[0]), float(v[1]), cached)
        except (ValueError, json.JSONDecodeError):
            pass
    return table


def estimate_cost_usd(
    model: str,
    tokens_in: int,
    tokens_out: int,
    cached_tokens: int = 0,
    *,
    pricing_table: dict[str, tuple[float, float, float]] | None = None,
) -> float:
    """Estimate USD cost for a single LLM call or aggregated token counts."""
    table = pricing_table or _load_table()
    model_l = (model or "").lower()
    rates = (0.50, 2.00, 0.125)  # conservative fallback if unknown model
    for key, val in table.items():
        if key in model_l:
            rates = val
            break
    r_in, r_out, r_cached = rates
    cached = max(0, min(int(cached_tokens or 0), int(tokens_in or 0)))
    uncached = max(0, int(tokens_in or 0) - cached)
    cost = (uncached * r_in + cached * r_cached + max(0, int(tokens_out or 0)) * r_out) / 1_000_000.0
    return round(cost, 8)
