"""Thin Polymarket gamma-api client with local disk caching.

Public APIs only:
  - gamma-api.polymarket.com  — markets, events, tags
  - clob.polymarket.com        — order books, trades
"""
from __future__ import annotations

import json
import time
from pathlib import Path
from typing import Any

import requests
from tenacity import retry, stop_after_attempt, wait_exponential

GAMMA = "https://gamma-api.polymarket.com"
CLOB = "https://clob.polymarket.com"
DATA = Path(__file__).resolve().parents[1] / "data" / "polymarket"
CACHE = DATA / "_cache"
CACHE.mkdir(parents=True, exist_ok=True)

_session = requests.Session()
_session.headers.update({"User-Agent": "trading-ideas-research/0.1"})
_last_call = [0.0]
_MIN_GAP = 1.0  # seconds between calls — be polite


def _throttle() -> None:
    dt = time.time() - _last_call[0]
    if dt < _MIN_GAP:
        time.sleep(_MIN_GAP - dt)
    _last_call[0] = time.time()


@retry(stop=stop_after_attempt(3), wait=wait_exponential(min=1, max=10))
def _get(url: str, params: dict | None = None) -> Any:
    _throttle()
    r = _session.get(url, params=params, timeout=20)
    r.raise_for_status()
    return r.json()


def _cache_key(url: str, params: dict | None) -> Path:
    import hashlib

    s = url + json.dumps(params or {}, sort_keys=True)
    return CACHE / (hashlib.sha1(s.encode()).hexdigest() + ".json")


def cached_get(url: str, params: dict | None = None, ttl_s: float = 86400) -> Any:
    p = _cache_key(url, params)
    if p.exists() and (time.time() - p.stat().st_mtime) < ttl_s:
        return json.loads(p.read_text())
    data = _get(url, params)
    p.write_text(json.dumps(data))
    return data


def events_by_tag(tag_slug: str, closed: bool, limit: int = 20, **extra) -> list[dict]:
    """Fetch events by tag. Returns list of event dicts."""
    params = {
        "tag_slug": tag_slug,
        "closed": str(closed).lower(),
        "limit": limit,
        "order": "endDate",
        "ascending": "false" if closed else "true",
        **extra,
    }
    return cached_get(f"{GAMMA}/events", params=params)


def markets_for_event(event_id: str) -> list[dict]:
    """Markets attached to an event id."""
    data = cached_get(f"{GAMMA}/events/{event_id}")
    return data.get("markets", [])


def orderbook(token_id: str) -> dict:
    """CLOB order book for a token id (bids/asks)."""
    # clob books are live — short cache
    return cached_get(f"{CLOB}/book", params={"token_id": token_id}, ttl_s=300)


def price_history(token_id: str, interval: str = "max") -> dict:
    """Historical price series for a CLOB token."""
    return cached_get(
        f"{CLOB}/prices-history",
        params={"market": token_id, "interval": interval, "fidelity": 60},
        ttl_s=86400,
    )
