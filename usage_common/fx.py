"""Live USD -> BRL exchange rate lookup with 6-hour disk/memory caching."""

from __future__ import annotations

import json
import os
import threading
import time
import urllib.request
from contextlib import suppress
from pathlib import Path

CACHE_PATH = Path(os.path.expanduser("~/.usage/usd_brl_cache.json"))
CACHE_TTL_SECONDS = 6 * 3600
FALLBACK_RATE = 5.80
_TIMEOUT_SECONDS = 3.0

_lock = threading.Lock()
_mem_rate: float | None = None
_mem_fetched_at: float = 0.0


def _read_disk_cache() -> tuple[float, float] | None:
    try:
        data = json.loads(CACHE_PATH.read_text(encoding="utf-8"))
        rate = float(data["rate"])
        fetched_at = float(data["fetched_at"])
        if 1.0 < rate < 20.0:
            return rate, fetched_at
    except (OSError, KeyError, TypeError, ValueError, json.JSONDecodeError):
        pass
    return None


def _write_disk_cache(rate: float, fetched_at: float) -> None:
    with suppress(OSError):
        CACHE_PATH.parent.mkdir(parents=True, exist_ok=True)
        tmp = CACHE_PATH.with_suffix(".tmp")
        tmp.write_text(
            json.dumps({"rate": rate, "fetched_at": fetched_at}),
            encoding="utf-8",
        )
        os.replace(tmp, CACHE_PATH)


def _fetch_json(url: str) -> dict:
    req = urllib.request.Request(url, headers={"User-Agent": "usage-fx/1.0"})
    with urllib.request.urlopen(req, timeout=_TIMEOUT_SECONDS) as resp:
        return json.loads(resp.read().decode("utf-8"))


def _fetch_live_rate() -> float | None:
    try:
        data = _fetch_json("https://economia.awesomeapi.com.br/json/last/USD-BRL")
        rate = float(data["USDBRL"]["bid"])
        if 1.0 < rate < 20.0:
            return rate
    except Exception:
        pass
    try:
        data = _fetch_json("https://open.er-api.com/v6/latest/USD")
        rate = float(data["rates"]["BRL"])
        if 1.0 < rate < 20.0:
            return rate
    except Exception:
        pass
    return None


def get_usd_brl_rate() -> float:
    """Return the cached USD/BRL rate, refreshing from live APIs every 6 hours."""
    global _mem_rate, _mem_fetched_at
    now = time.time()
    with _lock:
        if _mem_rate is not None and (now - _mem_fetched_at) < CACHE_TTL_SECONDS:
            return _mem_rate

        disk = _read_disk_cache()
        if disk is not None:
            rate, fetched_at = disk
            _mem_rate, _mem_fetched_at = rate, fetched_at
            if (now - fetched_at) < CACHE_TTL_SECONDS:
                return rate

        live = _fetch_live_rate()
        if live is not None:
            _mem_rate, _mem_fetched_at = live, now
            _write_disk_cache(live, now)
            return live

        if _mem_rate is not None:
            return _mem_rate
        if disk is not None:
            return disk[0]
        return FALLBACK_RATE


def _fmt_brl(amount: float) -> str:
    formatted = f"{amount:,.2f}"
    # Convert en-US separators (1,234.56) to pt-BR (1.234,56).
    return formatted.replace(",", "_").replace(".", ",").replace("_", ".")


def format_usd_brl(
    cost: float | None,
    *,
    missing: str = "--",
    sub_dollar_4dp: bool = False,
) -> str:
    """Format a USD cost together with its converted BRL value."""
    if cost is None:
        return missing
    usd_str = f"${cost:,.4f}" if (sub_dollar_4dp and 0 < cost < 1) else f"${cost:,.2f}"
    brl_str = _fmt_brl(cost * get_usd_brl_rate())
    return f"{usd_str} / R$ {brl_str}"
