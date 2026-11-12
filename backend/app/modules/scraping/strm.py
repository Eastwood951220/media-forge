"""Adapt backend scraping configuration to the external STRM service."""
from __future__ import annotations

from collections.abc import Mapping
from typing import Any

import httpx

from shared.integrations.strm.client import StrmRunResult, run_strm_generation as _run_strm_generation


def run_strm_generation(
    config: Mapping[str, Any],
    *,
    transport: httpx.BaseTransport | None = None,
) -> StrmRunResult:
    return _run_strm_generation(
        str(config.get("base_url") or ""),
        str(config.get("api_key") or ""),
        config.get("directory_id"),
        transport=transport,
    )
