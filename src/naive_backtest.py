"""Step 4 & 5 — Naive signal check + basis correlation, A_macro and B_policy.

Polymarket's public /prices-history endpoint returns empty for resolved
tokens (verified — see data/polymarket/_cache for the probe results). But
resolved market records preserve `lastTradePrice`, `oneWeekPriceChange`,
`oneMonthPriceChange`, and `outcomePrices`. We back-compute the YES price
at T-1wk and T-1mo from those fields.

Limitation: "T-1wk" here means 7 days before the market's last update, not
exactly 24h before resolution as the brief specified. Documented in REPORT.

For each event we additionally pull:
  - ES=F daily close around event end date (primary policy hedge)
  - FRED DFEDTARU/DFF around event end date (rate macro hedge proxy, since
    ZQ is not in FRED)
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

import numpy as np
import pandas as pd
import yfinance as yf
from scipy import stats

sys.path.insert(0, str(Path(__file__).resolve().parent))

from polymarket import events_by_tag  # noqa: E402

FAMILIES = {
    "A_macro": {
        "tags": ["fomc", "fed-rates"],
        "n_events": 40,  # generous — we'll drop ones w/ missing fields
    },
    "B_policy": {
        "tags": ["tariffs", "iran", "trump", "geopolitics"],
        "n_events": 40,
    },
}


def unpack_event(ev: dict, family: str) -> list[dict]:
    """Extract per-market rows with preserved price-change fields."""
    rows = []
    end = pd.to_datetime(ev.get("endDate")).tz_localize(None)
    for m in ev.get("markets", []):
        # Only keep YES/NO binary markets
        outcomes = m.get("outcomes")
        if isinstance(outcomes, str):
            try:
                outcomes = json.loads(outcomes)
            except Exception:
                outcomes = None
        if not outcomes or len(outcomes) != 2:
            continue
        op = m.get("outcomePrices")
        if isinstance(op, str):
            try:
                op = json.loads(op)
            except Exception:
                op = None
        if not op or len(op) != 2:
            continue
        # YES final = op[0] if outcomes[0] == 'Yes' else 1 - op[0]
        try:
            yes_final = float(op[0])
        except Exception:
            continue

        last_px = m.get("lastTradePrice")  # in [0,1] on whatever outcome is index 0
        one_week = m.get("oneWeekPriceChange")
        one_month = m.get("oneMonthPriceChange")
        if last_px is None:
            continue

        # "lastTradePrice" is typically the YES-side. We verify by checking
        # outcomes ordering — if outcomes[0] != "Yes" we flip.
        yes_last = last_px if outcomes[0] == "Yes" else (1 - last_px)
        yes_1w_chg = one_week if outcomes[0] == "Yes" else (-one_week if one_week is not None else None)
        yes_1m_chg = one_month if outcomes[0] == "Yes" else (-one_month if one_month is not None else None)

        rows.append({
            "family": family,
            "event_id": ev["id"],
            "event_title": ev.get("title"),
            "market_id": m.get("id"),
            "market_question": m.get("question"),
            "end_date": end,
            "yes_outcome": yes_final,
            "yes_last_price": yes_last,
            "yes_1wk_chg": yes_1w_chg,
            "yes_1mo_chg": yes_1m_chg,
            "yes_1wk_ago": (yes_last - yes_1w_chg) if yes_1w_chg is not None else None,
            "yes_1mo_ago": (yes_last - yes_1m_chg) if yes_1m_chg is not None else None,
            "market_volume": m.get("volumeNum"),
            "market_vol_1wk": m.get("volume1wk"),
        })
    return rows


def collect_family(family: str, cfg: dict) -> pd.DataFrame:
    by_id: dict[str, dict] = {}
    for slug in cfg["tags"]:
        for ev in events_by_tag(slug, closed=True, limit=50):
            by_id.setdefault(ev["id"], ev)
    ranked = sorted(by_id.values(), key=lambda e: (e.get("volume") or 0), reverse=True)
    picked = ranked[: cfg["n_events"]]
    rows = []
    for ev in picked:
        rows.extend(unpack_event(ev, family))
    df = pd.DataFrame(rows)
    print(f"[{family}] {len(by_id)} events; {len(df)} markets with usable fields")
    return df


# ---------- Futures / rates data ----------

def spx_daily() -> pd.DataFrame:
    cache = Path(__file__).resolve().parents[1] / "data" / "yfinance" / "spx_daily.parquet"
    cache.parent.mkdir(parents=True, exist_ok=True)
    stale = cache.exists() and (
        pd.Timestamp.now() - pd.Timestamp.fromtimestamp(cache.stat().st_mtime)
    ).days > 1
    if not cache.exists() or stale:
        hist = yf.download("ES=F", start="2022-01-01", end="2026-04-21",
                            auto_adjust=False, progress=False)
        if isinstance(hist.columns, pd.MultiIndex):
            hist.columns = hist.columns.get_level_values(0)
        hist = hist.reset_index()
        hist.to_parquet(cache, index=False)
    return pd.read_parquet(cache)


def fred_series(series_id: str) -> pd.DataFrame:
    cache = Path(__file__).resolve().parents[1] / "data" / "fred" / f"{series_id.lower()}.parquet"
    cache.parent.mkdir(parents=True, exist_ok=True)
    if not cache.exists():
        url = f"https://fred.stlouisfed.org/graph/fredgraph.csv?id={series_id}"
        df = pd.read_csv(url)
        df.columns = ["date", series_id]
        df["date"] = pd.to_datetime(df["date"])
        df[series_id] = pd.to_numeric(df[series_id], errors="coerce")
        df.to_parquet(cache, index=False)
    return pd.read_parquet(cache)


def spx_return_around(end_dt: pd.Timestamp, spx: pd.DataFrame) -> float | None:
    spx["Date"] = pd.to_datetime(spx["Date"])
    d = end_dt.normalize()
    before = spx[spx["Date"] < d].tail(1)
    after = spx[spx["Date"] > d].head(1)
    if before.empty or after.empty:
        return None
    pre = float(before["Close"].iloc[0])
    post = float(after["Close"].iloc[0])
    return (post - pre) / pre


def dff_change_around(end_dt: pd.Timestamp, dff: pd.DataFrame) -> float | None:
    d = end_dt.normalize()
    before = dff[dff["date"] < d].tail(1)
    after = dff[dff["date"] >= d + pd.Timedelta(days=2)].head(1)
    if before.empty or after.empty:
        return None
    return (float(after["DFF"].iloc[0]) - float(before["DFF"].iloc[0])) * 100  # bp


# ---------- Analysis ----------

def bayes_hit_rate(k: int, n: int) -> tuple[float, float, float]:
    if n == 0:
        return (float("nan"), float("nan"), float("nan"))
    a, b = 0.5 + k, 0.5 + (n - k)
    mean = a / (a + b)
    lo, hi = stats.beta.ppf([0.025, 0.975], a, b)
    return (float(mean), float(lo), float(hi))


def analyze_signal(df: pd.DataFrame, col: str = "yes_1wk_ago") -> pd.DataFrame:
    """Hit rate + P&L of 'follow the favorite' at T-col."""
    results = []
    for fam, grp in df.groupby("family"):
        grp = grp.dropna(subset=[col, "yes_outcome"]).copy()
        # Drop degenerate (already at 0 or 1): no signal to trade
        grp = grp[(grp[col] > 0.02) & (grp[col] < 0.98)]
        n = len(grp)
        if n == 0:
            continue
        fav_correct = (
            ((grp[col] > 0.5) & (grp["yes_outcome"] > 0.5))
            | ((grp[col] < 0.5) & (grp["yes_outcome"] < 0.5))
        ).sum()
        mean, lo, hi = bayes_hit_rate(int(fav_correct), n)

        pnl = []
        for _, r in grp.iterrows():
            p, y = r[col], r["yes_outcome"]
            pnl.append((1 - p) if (p > 0.5 and y > 0.5) else
                       ((1 - p) * 0 - p) if (p > 0.5 and y < 0.5) else
                       (p) if (p < 0.5 and y < 0.5) else
                       (-(1 - p)))
        pnl = np.array(pnl, dtype=float)
        rho, p_val = (stats.spearmanr(grp[col], grp["yes_outcome"])
                      if n >= 3 else (np.nan, np.nan))

        results.append({
            "family": fam,
            "entry": col,
            "n_events": n,
            "hit_rate_mean": round(mean, 3),
            "hit_rate_ci95_lo": round(lo, 3),
            "hit_rate_ci95_hi": round(hi, 3),
            "avg_pnl_per_event": round(float(pnl.mean()), 4),
            "pnl_std": round(float(pnl.std()), 4),
            "sharpe_per_event": round(
                float(pnl.mean() / pnl.std() * np.sqrt(n)) if pnl.std() > 0 else 0, 3
            ),
            "worst_pnl": round(float(pnl.min()), 3),
            "spearman_rho": round(float(rho), 3) if not pd.isna(rho) else None,
            "spearman_p": round(float(p_val), 4) if not pd.isna(p_val) else None,
        })
    return pd.DataFrame(results)


def basis(df: pd.DataFrame) -> pd.DataFrame:
    df = df.copy()
    df = df.dropna(subset=["yes_1wk_ago", "yes_outcome", "end_date"])
    df["poly_payoff"] = df["yes_outcome"] - df["yes_1wk_ago"]
    spx = spx_daily()
    try:
        dff = fred_series("DFF")
    except Exception:
        dff = pd.DataFrame({"date": [], "DFF": []})
    df["spx_ret"] = [spx_return_around(d, spx) for d in df["end_date"]]
    df["dff_chg_bp"] = [
        dff_change_around(d, dff) if not dff.empty else None for d in df["end_date"]
    ]
    out = []
    for fam, grp in df.groupby("family"):
        g = grp.dropna(subset=["poly_payoff", "spx_ret"])
        rho_spx, p_spx = (stats.pearsonr(g["poly_payoff"], g["spx_ret"])
                          if len(g) >= 5 else (np.nan, np.nan))
        g2 = grp.dropna(subset=["poly_payoff", "dff_chg_bp"])
        rho_dff, p_dff = (stats.pearsonr(g2["poly_payoff"], g2["dff_chg_bp"])
                          if len(g2) >= 5 else (np.nan, np.nan))
        out.append({
            "family": fam,
            "n_events_total": len(grp),
            "n_with_spx": len(g),
            "corr_poly_vs_spx": round(float(rho_spx), 3) if not pd.isna(rho_spx) else None,
            "corr_poly_vs_spx_p": round(float(p_spx), 4) if not pd.isna(p_spx) else None,
            "n_with_dff": len(g2),
            "corr_poly_vs_dff": round(float(rho_dff), 3) if not pd.isna(rho_dff) else None,
            "corr_poly_vs_dff_p": round(float(p_dff), 4) if not pd.isna(p_dff) else None,
        })
    return pd.DataFrame(out), df


def main() -> None:
    frames = []
    for fam, cfg in FAMILIES.items():
        frames.append(collect_family(fam, cfg))
    df = pd.concat(frames, ignore_index=True)
    out = Path(__file__).resolve().parents[1] / "data" / "polymarket"
    df.to_parquet(out / "event_snapshots.parquet", index=False)

    print(f"\nTotal usable market-rows: {len(df)}")

    signal_1w = analyze_signal(df, "yes_1wk_ago")
    signal_1m = analyze_signal(df, "yes_1mo_ago")
    signal = pd.concat([signal_1w, signal_1m], ignore_index=True)
    signal.to_parquet(out / "event_signal.parquet", index=False)
    print("\n=== STEP 4: NAIVE SIGNAL CHECK ===")
    with pd.option_context("display.width", 220, "display.max_columns", None):
        print(signal.to_string(index=False))

    basis_df, enriched = basis(df)
    basis_df.to_parquet(out / "event_basis.parquet", index=False)
    enriched.to_parquet(out / "event_with_returns.parquet", index=False)
    print("\n=== STEP 5: BASIS CORRELATION ===")
    with pd.option_context("display.width", 220, "display.max_columns", None):
        print(basis_df.to_string(index=False))


if __name__ == "__main__":
    main()
