"""Probe candidate tag slugs across the three families and report counts."""
from __future__ import annotations

import sys
from collections import defaultdict

sys.path.insert(0, ".")
sys.path.insert(0, "src")

from polymarket import events_by_tag  # noqa: E402

FAMILIES: dict[str, list[str]] = {
    "A_macro": [
        "fed", "fed-rates", "fomc", "inflation", "cpi", "jobs-report",
        "economic-policy", "economy", "interest-rates", "unemployment",
        "powell", "jerome-powell", "recession",
    ],
    "B_policy": [
        "politics", "trump", "congress", "geopolitics", "supreme-court",
        "tariffs", "tariff", "scotus", "legal-cases", "international-affairs",
        "iran", "russia", "ukraine", "israel", "china", "federal-government",
        "ceasefire",
    ],
    "C_crypto": [
        "crypto", "bitcoin", "ethereum", "altcoins", "btc", "eth", "solana",
        "cryptocurrency", "defi",
    ],
}


def main() -> None:
    print(f"{'family':<10} {'slug':<25} {'active':>7} {'closed':>7}  {'total_vol24_active':>20}")
    print("-" * 80)
    best: dict[str, list[tuple[str, int, int, float]]] = defaultdict(list)
    for fam, slugs in FAMILIES.items():
        for slug in slugs:
            try:
                act = events_by_tag(slug, closed=False, limit=50)
                cls = events_by_tag(slug, closed=True, limit=50)
            except Exception as e:
                print(f"  {slug}: {e}")
                continue
            vol24 = sum((e.get("volume24hr") or 0) for e in act)
            print(f"{fam:<10} {slug:<25} {len(act):>7} {len(cls):>7}  ${vol24:>19,.0f}")
            best[fam].append((slug, len(act), len(cls), vol24))
    print("\n=== top 5 per family by (active + closed) ===")
    for fam, rows in best.items():
        rows.sort(key=lambda r: r[1] + r[2], reverse=True)
        print(f"\n{fam}:")
        for slug, a, c, v in rows[:5]:
            print(f"  {slug:<25} active={a:<3} closed={c:<3} vol24_active=${v:,.0f}")


if __name__ == "__main__":
    main()
