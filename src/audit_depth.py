"""Step 1 — Polymarket depth audit across A (macro), B (policy), C (crypto).

Produces data/polymarket/{markets,events,books,summary}.parquet and prints a
summary table. All numbers come from the public gamma-api + clob endpoints.

Public-API data limitations we accept (all documented in REPORT):
  * volume24hr / volume1wk are NULL on closed markets (Polymarket does not
    preserve these aggregates on close). Lifetime `volumeNum` is preserved
    and used as the resolved-market liquidity metric.
  * Historical order-book snapshots (±2% depth) are NOT reconstructable from
    public endpoints. We substitute: live book depth + spread on currently
    active markets as the best available proxy.
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parent))

from polymarket import events_by_tag, orderbook, DATA  # noqa: E402

FAMILIES: dict[str, list[str]] = {
    # Tag slugs confirmed productive in scope_tags.py. Keep the union tight;
    # dedupe happens at the event-id level so overlapping tags don't inflate.
    "A_macro": ["fomc", "fed-rates", "economic-policy", "jerome-powell"],
    "B_policy": ["trump", "geopolitics", "iran", "tariffs", "politics"],
    "C_crypto": ["bitcoin", "ethereum", "solana"],
}

N_RESOLVED_PER_FAMILY = 20
N_ACTIVE_PER_FAMILY = 10
N_BOOKS_PER_FAMILY = 10  # live books to pull (respecting rate limit)


def _flatten_event(ev: dict, family: str) -> list[dict]:
    """Return one row per market inside the event."""
    rows = []
    for m in ev.get("markets", []):
        outcomes = m.get("outcomes")
        prices = m.get("outcomePrices")
        token_ids = m.get("clobTokenIds")
        if isinstance(outcomes, str):
            outcomes = json.loads(outcomes)
        if isinstance(prices, str):
            prices = json.loads(prices)
        if isinstance(token_ids, str):
            token_ids = json.loads(token_ids)
        rows.append({
            "family": family,
            "event_id": ev.get("id"),
            "event_title": ev.get("title"),
            "event_end_date": ev.get("endDate"),
            "event_volume": ev.get("volume"),
            "event_volume24hr": ev.get("volume24hr"),
            "market_id": m.get("id"),
            "question": m.get("question"),
            "closed": m.get("closed"),
            "closed_time": m.get("closedTime"),
            "volume_lifetime": m.get("volumeNum"),
            "volume_24hr": m.get("volume24hr"),
            "volume_1wk": m.get("volume1wk"),
            "liquidity_num": m.get("liquidityNum"),
            "best_bid": m.get("bestBid"),
            "best_ask": m.get("bestAsk"),
            "spread": m.get("spread"),
            "outcomes": outcomes,
            "outcome_prices": prices,
            "token_ids": token_ids,
            "uma_bond": m.get("umaBond"),
            "uma_reward": m.get("umaReward"),
            "uma_resolution_statuses": m.get("umaResolutionStatuses"),
        })
    return rows


def collect_family(family: str, tag_slugs: list[str]) -> tuple[pd.DataFrame, pd.DataFrame]:
    """Fetch resolved + active events for one family. Returns (markets, events)."""
    print(f"\n[{family}] collecting tags: {tag_slugs}")

    # Dedupe events by id across overlapping tags
    resolved_by_id: dict[str, dict] = {}
    active_by_id: dict[str, dict] = {}
    for slug in tag_slugs:
        for ev in events_by_tag(slug, closed=True, limit=50):
            resolved_by_id.setdefault(ev["id"], ev)
        for ev in events_by_tag(slug, closed=False, limit=50):
            active_by_id.setdefault(ev["id"], ev)

    # Rank by event-level lifetime volume and take top N
    def _rank(events_dict: dict) -> list[dict]:
        return sorted(
            events_dict.values(),
            key=lambda e: (e.get("volume") or 0),
            reverse=True,
        )

    resolved_top = _rank(resolved_by_id)[:N_RESOLVED_PER_FAMILY]
    active_top = _rank(active_by_id)[:N_ACTIVE_PER_FAMILY]

    print(f"  resolved: {len(resolved_by_id)} unique → top {len(resolved_top)}")
    print(f"  active:   {len(active_by_id)} unique → top {len(active_top)}")

    market_rows = []
    for ev in resolved_top:
        market_rows.extend(_flatten_event(ev, family))
    for ev in active_top:
        market_rows.extend(_flatten_event(ev, family))

    event_rows = []
    for ev in resolved_top + active_top:
        event_rows.append({
            "family": family,
            "event_id": ev.get("id"),
            "title": ev.get("title"),
            "slug": ev.get("slug"),
            "end_date": ev.get("endDate"),
            "closed": ev.get("closed"),
            "volume_total": ev.get("volume"),
            "volume_24hr": ev.get("volume24hr"),
            "volume_1wk": ev.get("volume1wk"),
            "tags": [t.get("label") for t in (ev.get("tags") or [])],
            "n_markets": len(ev.get("markets", [])),
        })

    return pd.DataFrame(market_rows), pd.DataFrame(event_rows)


def collect_books(markets_df: pd.DataFrame, family: str) -> pd.DataFrame:
    """Pull live order books for top active markets in the family.

    Pick markets that are (a) active, (b) have non-degenerate mid in [0.05, 0.95]
    (i.e. not already near-decided), and (c) have a reasonable live spread
    (<5%). This is the population a hedger would realistically be trading.
    """
    active = markets_df[
        (markets_df["family"] == family) & (~markets_df["closed"].astype(bool))
    ].copy()
    # Sort by 24h volume — markets with live flow have tighter books than
    # dormant near-settled markets with huge lifetime volume.
    active = active.sort_values(
        ["volume_24hr", "volume_lifetime"], ascending=False, na_position="last"
    )

    rows = []
    picked = 0
    attempts = 0
    for _, row in active.iterrows():
        if picked >= N_BOOKS_PER_FAMILY or attempts >= N_BOOKS_PER_FAMILY * 4:
            break
        attempts += 1
        print(f"  [{family}] book {attempts}: {row['question'][:55]!r}", flush=True)
        tokens = row.get("token_ids")
        if tokens is None or (isinstance(tokens, float) and pd.isna(tokens)):
            continue
        if not isinstance(tokens, list):
            # sometimes arrives as JSON string
            try:
                tokens = json.loads(tokens)
            except Exception:
                continue
        if not tokens:
            continue
        token_yes = tokens[0]  # first outcome token
        try:
            book = orderbook(token_yes)
        except Exception as e:
            print(f"  book failed for {row['question'][:40]}: {e}")
            continue
        bids = book.get("bids", [])
        asks = book.get("asks", [])

        def _depth_usd(levels, side: str, ref: float, pct: float) -> float:
            """Depth within ±pct relative to mid (requested metric)."""
            if not levels or ref is None:
                return 0.0
            total = 0.0
            for lv in levels:
                p, s = float(lv["price"]), float(lv["size"])
                if side == "bid" and p >= ref * (1 - pct):
                    total += p * s
                elif side == "ask" and p <= ref * (1 + pct):
                    total += p * s
            return total

        def _depth_abs(levels, side: str, ref: float, abs_band: float) -> float:
            """Depth within an absolute price band (cents). Probabilities live
            in [0,1] so absolute bands are more meaningful than pct when mid is
            small."""
            if not levels or ref is None:
                return 0.0
            total = 0.0
            for lv in levels:
                p, s = float(lv["price"]), float(lv["size"])
                if side == "bid" and p >= ref - abs_band:
                    total += p * s
                elif side == "ask" and p <= ref + abs_band:
                    total += p * s
            return total

        # Polymarket book format: bids sorted desc, asks sorted asc. Mid = (best_bid+best_ask)/2
        best_bid = float(bids[0]["price"]) if bids else None
        best_ask = float(asks[0]["price"]) if asks else None
        mid = (best_bid + best_ask) / 2 if best_bid and best_ask else None

        spread_abs = best_ask - best_bid if best_bid and best_ask else None
        # "Degenerate" = no real two-sided book near fair value. Spread >10c
        # means top-of-book bid/ask are separated by >10% of the probability
        # range, so there is effectively no hedging depth here.
        is_degenerate = (
            mid is None or spread_abs is None or spread_abs > 0.10
            or mid < 0.02 or mid > 0.98
        )
        is_wide = spread_abs is None or spread_abs > 0.05

        rows.append({
            "family": family,
            "market_id": row["market_id"],
            "question": row["question"],
            "token_yes": token_yes,
            "best_bid": best_bid,
            "best_ask": best_ask,
            "mid": mid,
            "spread_abs": spread_abs,
            "bid_depth_2pct_usd": _depth_usd(bids, "bid", mid, 0.02) if mid else 0,
            "ask_depth_2pct_usd": _depth_usd(asks, "ask", mid, 0.02) if mid else 0,
            "bid_depth_2c_usd": _depth_abs(bids, "bid", mid, 0.02) if mid else 0,
            "ask_depth_2c_usd": _depth_abs(asks, "ask", mid, 0.02) if mid else 0,
            "n_bid_levels": len(bids),
            "n_ask_levels": len(asks),
            "is_degenerate": is_degenerate,
            "is_wide": is_wide,
        })
        picked += 1
    return pd.DataFrame(rows)


def summarize(markets: pd.DataFrame, books: pd.DataFrame) -> pd.DataFrame:
    rows = []
    for fam in markets["family"].unique():
        m = markets[markets["family"] == fam]
        resolved = m[m["closed"].astype(bool)]
        active = m[~m["closed"].astype(bool)]
        b = books[books["family"] == fam] if not books.empty else pd.DataFrame()
        rows.append({
            "family": fam,
            "n_resolved_markets": len(resolved),
            "n_active_markets": len(active),
            "resolved_vol_lifetime_median": resolved["volume_lifetime"].median(),
            "resolved_vol_lifetime_p75": resolved["volume_lifetime"].quantile(0.75),
            "resolved_vol_lifetime_p90": resolved["volume_lifetime"].quantile(0.90),
            "n_resolved_vol_gt_500k": int((resolved["volume_lifetime"] > 500_000).sum()),
            "n_resolved_vol_gt_5m": int((resolved["volume_lifetime"] > 5_000_000).sum()),
            "active_spread_median": active["spread"].median(),
            "active_liquidity_median": active["liquidity_num"].median(),
            "n_live_books_sampled": len(b),
            "n_books_nondegenerate": int((~b["is_degenerate"]).sum()) if not b.empty else 0,
            "live_book_2pct_depth_median_usd": (
                ((b["bid_depth_2pct_usd"] + b["ask_depth_2pct_usd"]) / 2).median()
                if not b.empty else None
            ),
            "live_book_2c_depth_median_usd": (
                ((b["bid_depth_2c_usd"] + b["ask_depth_2c_usd"]) / 2).median()
                if not b.empty else None
            ),
            "live_book_spread_median_nondeg": (
                b.loc[~b["is_degenerate"], "spread_abs"].median()
                if not b.empty and (~b["is_degenerate"]).any() else None
            ),
            "live_book_2c_depth_median_usd_nondeg": (
                ((b.loc[~b["is_degenerate"], "bid_depth_2c_usd"] +
                  b.loc[~b["is_degenerate"], "ask_depth_2c_usd"]) / 2).median()
                if not b.empty and (~b["is_degenerate"]).any() else None
            ),
        })
    return pd.DataFrame(rows)


def main() -> None:
    all_markets, all_events = [], []
    for fam, slugs in FAMILIES.items():
        m, e = collect_family(fam, slugs)
        all_markets.append(m)
        all_events.append(e)

    markets = pd.concat(all_markets, ignore_index=True)
    events = pd.concat(all_events, ignore_index=True)

    # Collect live books BEFORE we JSON-serialize token_ids
    all_books = []
    for fam in FAMILIES:
        bs = collect_books(markets, fam)
        all_books.append(bs)
    books = pd.concat(all_books, ignore_index=True) if all_books else pd.DataFrame()

    # Persist JSON-unsafe columns as strings for parquet safety
    for col in ["outcomes", "outcome_prices", "token_ids", "uma_resolution_statuses"]:
        if col in markets.columns:
            markets[col] = markets[col].apply(
                lambda v: json.dumps(v) if v is not None else None
            )
    events["tags"] = events["tags"].apply(lambda v: json.dumps(v) if v is not None else None)

    out = DATA
    markets.to_parquet(out / "markets.parquet", index=False)
    events.to_parquet(out / "events.parquet", index=False)
    if not books.empty:
        books.to_parquet(out / "books.parquet", index=False)

    summary = summarize(markets, books)
    summary.to_parquet(out / "summary.parquet", index=False)

    print("\n=== SUMMARY ===")
    with pd.option_context("display.max_columns", None, "display.width", 220, "display.float_format", lambda x: f"{x:,.0f}" if abs(x) > 100 else f"{x:.4f}"):
        print(summary.to_string(index=False))


if __name__ == "__main__":
    main()
