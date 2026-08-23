"""Token cost estimation driven by a configuration file, not by inline constants.

If a provider/model pair is absent from the table the cost is ``None`` and the UI
renders "Cost unavailable" - it never invents a number.
"""

from __future__ import annotations

from functools import lru_cache
from pathlib import Path
from typing import Any

import yaml

from app.config import get_settings
from app.logging_config import get_logger

log = get_logger(__name__)


@lru_cache
def load_pricing(path_str: str | None = None) -> dict[str, Any]:
    path = Path(path_str) if path_str else get_settings().pricing_path
    if not path.exists():
        log.warning("pricing_file_missing", path=str(path))
        return {}
    with path.open("r", encoding="utf-8") as fh:
        return yaml.safe_load(fh) or {}


def estimate_cost(
    provider: str, model: str, prompt_tokens: int, completion_tokens: int
) -> float | None:
    """USD estimate, or None when pricing for this provider/model is unknown."""
    table = load_pricing()
    provider_table = table.get(provider)
    if not isinstance(provider_table, dict):
        return None
    entry = provider_table.get(model)
    if entry is None:
        # Allow one level of prefix matching (e.g. "gemini-2.5-flash-002").
        for key, value in provider_table.items():
            if isinstance(key, str) and model.startswith(key):
                entry = value
                break
    if not isinstance(entry, dict):
        return None
    try:
        inp = float(entry["input_per_1m"])
        out = float(entry["output_per_1m"])
    except (KeyError, TypeError, ValueError):
        return None
    return round((prompt_tokens / 1_000_000) * inp + (completion_tokens / 1_000_000) * out, 6)


def reset_pricing_cache() -> None:
    load_pricing.cache_clear()
