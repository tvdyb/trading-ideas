"""Step 3 — event calendar density: how many tradeable catalysts per year
have BOTH a primary instrument move AND a Polymarket binary?
"""
from __future__ import annotations

import re
import sys
from collections import defaultdict
from pathlib import Path

import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parent))

from polymarket import events_by_tag  # noqa: E402

# --- Catalyst templates: regex on event titles ---
CATALYSTS = {
    "A_macro": {
        "FOMC": [
            r"\bFed decision\b", r"\bFOMC\b", r"Fed (rate|rates?|cut|cuts|hike|pause)",
            r"Will the Fed (increase|decrease|raise|cut|hold|keep|change)",
        ],
        "CPI": [r"\bCPI\b", r"inflation rate", r"core inflation", r"consumer price"],
        "NFP/Jobs": [r"\bNFP\b", r"jobs report", r"nonfarm", r"unemployment rate"],
        "Powell speech": [r"Powell (say|said|will say|speech|press|bingo|word)"],
    },
    "B_policy": {
        "Tariffs": [r"tariff", r"trade war"],
        "Mideast/Iran/Israel": [
            r"Iran", r"Israel", r"Hezbollah", r"Gaza", r"ceasefire",
            r"regime fall", r"Kharg Island",
        ],
        "Russia/Ukraine": [r"Russia", r"Ukraine", r"Putin", r"Zelenskyy", r"Kyiv", r"Kostyantynivka"],
        "SCOTUS": [r"SCOTUS", r"Supreme Court", r"will the court"],
        "Congress votes": [
            r"pass (the )?(bill|House|Senate)", r"confirmed as",
            r"confirmation vote", r"(House|Senate) vote",
        ],
        "Trump admin actions": [
            r"Trump (fire|visit|sign|veto|pardon|nominate)",
            r"Trump out as", r"Trump impeach",
        ],
    },
}


def fetch_resolved_events(family_tags: list[str]) -> list[dict]:
    """Fetch all resolved events across given tag slugs, deduped by id."""
    by_id = {}
    for slug in family_tags:
        for ev in events_by_tag(slug, closed=True, limit=50):
            by_id.setdefault(ev["id"], ev)
    return list(by_id.values())


FAMILIES_TAGS = {
    "A_macro": [
        "fomc", "fed-rates", "economic-policy", "jerome-powell",
        "cpi", "inflation", "jobs-report", "unemployment", "economy",
    ],
    "B_policy": ["trump", "geopolitics", "iran", "tariffs", "politics"],
}


def classify(title: str, family: str) -> str | None:
    for label, patterns in CATALYSTS[family].items():
        for pat in patterns:
            if re.search(pat, title, re.IGNORECASE):
                return label
    return None


def _parse_date(s: str | None):
    if not s:
        return None
    try:
        return pd.to_datetime(s).tz_localize(None)
    except Exception:
        return None


def main() -> None:
    rows = []
    for fam, tags in FAMILIES_TAGS.items():
        print(f"\n[{fam}] fetching resolved events across {tags}...")
        evs = fetch_resolved_events(tags)
        print(f"  {len(evs)} unique resolved events")
        for ev in evs:
            label = classify(ev.get("title") or "", fam)
            if not label:
                continue
            rows.append({
                "family": fam,
                "catalyst": label,
                "event_id": ev["id"],
                "title": ev.get("title"),
                "end_date": _parse_date(ev.get("endDate")),
                "volume_total": ev.get("volume") or 0,
                "n_markets": len(ev.get("markets", [])),
            })

    df = pd.DataFrame(rows)
    df = df.dropna(subset=["end_date"])

    # Annualize: count events in last 12 months, and in last 24 months / 2
    cutoff_12 = pd.Timestamp.now().normalize() - pd.Timedelta(days=365)
    cutoff_24 = pd.Timestamp.now().normalize() - pd.Timedelta(days=730)

    density_rows = []
    for (fam, cat), grp in df.groupby(["family", "catalyst"]):
        last12 = grp[grp["end_date"] >= cutoff_12]
        last24 = grp[grp["end_date"] >= cutoff_24]
        density_rows.append({
            "family": fam,
            "catalyst": cat,
            "total_events_pulled": len(grp),
            "events_last_12mo": len(last12),
            "events_last_24mo": len(last24),
            "annualized_24mo": round(len(last24) / 2, 1),
            "median_vol_last_12mo": last12["volume_total"].median() if len(last12) else None,
            "total_vol_last_12mo": last12["volume_total"].sum() if len(last12) else 0,
        })
    density = pd.DataFrame(density_rows).sort_values(
        ["family", "events_last_12mo"], ascending=[True, False]
    )

    out = Path(__file__).resolve().parents[1] / "data" / "polymarket"
    out.mkdir(parents=True, exist_ok=True)
    df.to_parquet(out / "catalyst_events.parquet", index=False)
    density.to_parquet(out / "catalyst_density.parquet", index=False)

    print("\n=== CATALYST DENSITY ===")
    with pd.option_context("display.width", 200, "display.max_columns", None,
                            "display.float_format", lambda x: f"{x:,.0f}" if x > 100 else f"{x:.1f}"):
        print(density.to_string(index=False))

    print("\n=== Totals per family (last 12mo) ===")
    fam_tot = density.groupby("family").agg(
        n_events_12mo=("events_last_12mo", "sum"),
        total_vol_12mo=("total_vol_last_12mo", "sum"),
    )
    print(fam_tot.to_string())


if __name__ == "__main__":
    main()
