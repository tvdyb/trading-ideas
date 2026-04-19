# trading-ideas

Research for a $100K college trading club: identify the most viable ML + Polymarket-hedged strategy.

## Families under evaluation
- **A. Macro** — FOMC / CPI / NFP catalysts, hedged via ZQ/SR3/ZN
- **B. Policy** — SCOTUS / Congress / tariff / geopolitical event catalysts, hedged via ES/NQ + sector ETFs
- **C. Crypto** — BTC/ETH level markets and ETF/protocol events, hedged via MBT/MET/IBIT
- ~~D. Sports~~ — dropped (hedge leg not accessible to LLC)

## Layout
- `data/` — cached raw pulls, parquet, one subdir per source
- `notebooks/` — one notebook per step of the analysis
- `src/` — shared clients (Polymarket, FRED, yfinance)
- `REPORT.md` — final ranked recommendation

## Running
```
uv sync
uv run jupyter lab
```
