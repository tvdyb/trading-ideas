"""Step 2 — Primary instrument specs + sizing at $100K AUM.

All fields cited; data-limited flags where no authoritative source was
reachable. Sources are listed per-contract in the `source` column.
"""
from __future__ import annotations

from pathlib import Path

import pandas as pd

SPECS = [
    {
        "family": "A_macro",
        "symbol": "ZQ",
        "name": "30-Day Fed Funds Futures (CBOT)",
        "contract_notional_usd": 5_000_000 * 30 / 360,  # $416,667 duration-weighted
        "tick_size_price": 0.0025,
        "tick_value_usd": 10.4175,
        "bp_move_usd": 41.67,  # 1 bp = $41.67
        "typical_rth_spread_ticks": 1,
        "span_initial_margin_usd": 700,  # broker-reported consensus; data-limited
        "margin_source": "broker consensus (AMP/Optimus/Cannon Trading) — CME CSV blocked",
        "ibkr_available": True,
        "catalyst": "FOMC (8/yr), Powell speeches (~8-12/yr)",
        "source": "Barchart ZQ*0 profile; KIS Futures FactCard",
    },
    {
        "family": "A_macro",
        "symbol": "SR3",
        "name": "3-Month SOFR Futures (CME)",
        "contract_notional_usd": 2500 * 9600,  # IMM index ~96.00 → notional ≈ $24M
        "tick_size_price": 0.0025,
        "tick_value_usd": 6.25,
        "bp_move_usd": 25.0,  # 1 bp = $25
        "typical_rth_spread_ticks": 1,
        "span_initial_margin_usd": 1000,  # broker-reported; data-limited
        "margin_source": "broker consensus",
        "ibkr_available": True,
        "catalyst": "FOMC, SOFR fixings, QT updates",
        "source": "CME education PDF (SOFR/FF spreads); Eris Futures spec page",
    },
    {
        "family": "A_macro",
        "symbol": "ZN",
        "name": "10-Year T-Note Futures (CBOT)",
        "contract_notional_usd": 100_000,
        "tick_size_price": 1/64,  # half of 1/32
        "tick_value_usd": 15.625,
        "bp_move_usd": 70.0,  # ~$70-80 per bp at current 10Y duration
        "typical_rth_spread_ticks": 1,
        "span_initial_margin_usd": 4200,  # Ironbeam Apr 2026
        "margin_source": "Ironbeam Apr 2026",
        "ibkr_available": True,
        "catalyst": "CPI (12/yr), NFP (12/yr), Treasury refunding (4/yr)",
        "source": "Ironbeam ZN spec KB; Barchart ZN*0",
    },
    {
        "family": "B_policy",
        "symbol": "MES",
        "name": "Micro E-mini S&P 500 (CME)",
        "contract_notional_usd": 5 * 6600,  # ~$33k at 6600
        "tick_size_price": 0.25,
        "tick_value_usd": 1.25,
        "bp_move_usd": None,  # not a rate contract
        "typical_rth_spread_ticks": 1,
        "span_initial_margin_usd": 2700,  # ~110% of $2,455 maintenance
        "margin_source": "QuantVPS 2026; initial estimated at 110% of maintenance",
        "ibkr_available": True,
        "catalyst": "tariffs, SCOTUS, FOMC, NFP, geopolitics (broad)",
        "source": "QuantVPS MES Tick Value; Futureshive 2026",
    },
    {
        "family": "B_policy",
        "symbol": "MNQ",
        "name": "Micro E-mini Nasdaq-100 (CME)",
        "contract_notional_usd": 2 * 23000,  # ~$46k at 23,000
        "tick_size_price": 0.25,
        "tick_value_usd": 0.50,
        "bp_move_usd": None,
        "typical_rth_spread_ticks": 1,
        "span_initial_margin_usd": 1825,
        "margin_source": "CME via QuantVPS Dec 2025",
        "ibkr_available": True,
        "catalyst": "AI policy, antitrust, tariffs, tech earnings, CPI",
        "source": "QuantVPS MNQ Tick Value",
    },
]


def size_for_event(spec: dict, aum: float, max_risk_frac: float, adverse_move_pct: float) -> dict:
    """Given a spec and a hypothetical adverse-move assumption, compute max
    size that keeps a single-trade loss below `max_risk_frac * aum`.

    For rate contracts (ZQ/SR3/ZN) interpret `adverse_move_pct` as basis
    points. For equity micros interpret as percent of price.
    """
    risk_budget = aum * max_risk_frac
    if spec["bp_move_usd"] is not None:
        pnl_per_contract_adverse = spec["bp_move_usd"] * adverse_move_pct  # bps
    else:
        # equity: contract notional * move%
        pnl_per_contract_adverse = spec["contract_notional_usd"] * (adverse_move_pct / 100.0)
    max_contracts = risk_budget / pnl_per_contract_adverse if pnl_per_contract_adverse > 0 else 0
    margin_total = max_contracts * spec["span_initial_margin_usd"]
    return {
        "symbol": spec["symbol"],
        "assumed_adverse_move": adverse_move_pct,
        "pnl_per_contract_adverse_usd": round(pnl_per_contract_adverse, 2),
        "max_contracts_risk_bound": int(max_contracts),
        "margin_usd_at_max_size": round(margin_total, 0),
        "margin_fraction_of_aum": round(margin_total / aum, 2),
    }


def main() -> None:
    df = pd.DataFrame(SPECS)

    # Sizing at $100K AUM, 20% max risk per trade
    # ZQ/SR3/ZN: assume 10bp adverse move (typical FOMC surprise)
    # MES/MNQ: assume 1% adverse move (typical policy-event intraday)
    sizing_rows = []
    for spec in SPECS:
        if spec["bp_move_usd"] is not None:
            for adverse_bp in (5, 10, 25):
                r = size_for_event(spec, 100_000, 0.20, adverse_bp)
                r["family"] = spec["family"]
                r["move_units"] = "bp"
                sizing_rows.append(r)
        else:
            for adverse_pct in (0.5, 1.0, 2.0):
                r = size_for_event(spec, 100_000, 0.20, adverse_pct)
                r["family"] = spec["family"]
                r["move_units"] = "%"
                sizing_rows.append(r)
    sizing = pd.DataFrame(sizing_rows)

    out = Path(__file__).resolve().parents[1] / "data" / "cme_specs"
    out.mkdir(parents=True, exist_ok=True)
    df.to_parquet(out / "specs.parquet", index=False)
    sizing.to_parquet(out / "sizing.parquet", index=False)

    print("=== SPECS ===")
    with pd.option_context("display.width", 220, "display.max_columns", None):
        print(df[[
            "symbol", "name", "contract_notional_usd", "tick_value_usd",
            "bp_move_usd", "span_initial_margin_usd", "catalyst"
        ]].to_string(index=False))
    print("\n=== SIZING AT $100K AUM, 20% MAX RISK PER TRADE ===")
    with pd.option_context("display.width", 220, "display.max_columns", None):
        print(sizing.to_string(index=False))


if __name__ == "__main__":
    main()
