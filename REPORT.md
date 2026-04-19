# Ranked report — ML + Polymarket-hedged strategy for $100K college fund

**Status:** Step 1 complete. Steps 2–6 in progress. This file is written
incrementally.

## Scope decisions (locked)
- Dropped Family D (sports): hedge leg is a sportsbook, not retail-accessible to an LLC.
- Family B reframed from "elections" (mostly dormant in April 2026) to short-horizon policy/geopolitical catalysts: SCOTUS rulings, Congressional votes, tariff decisions, ceasefire deadlines, Fed chair confirmation votes.
- "Order-book depth at ±2% from mid" requested in the brief is not publicly reconstructable for resolved markets — Polymarket does not preserve `volume24hr` / `volume1wk` once a market closes. We substitute **lifetime `volumeNum`** as the primary liquidity metric for resolved markets, and **live book depth ±2¢ of mid** on a sample of currently-active markets as a liquidity cross-check.

---

## Step 1 — Polymarket depth audit

Data: `data/polymarket/{markets,events,books,summary}.parquet`. Pulled 20
resolved + 10 active events per family from gamma-api, flattened to
per-market rows. Live books on top-10 active by 24h volume.

### Headline numbers

| Family | resolved mkts | lifetime vol $>500k | lifetime vol $>5M | resolved median vol | active spread median | active "liquidity" median |
|---|---:|---:|---:|---:|---:|---:|
| **A_macro** (fomc, fed-rates, powell, econ-policy) | 138 | **87** | **43** | $1.16M | 1.0¢ | $19.8k |
| **B_policy** (trump, iran, geopolitics, tariffs, politics) | 349 | **180** | **68** | $573k | 14.5¢ | $3.0k |
| ~~C_crypto~~ (btc, eth, solana) | 22 | 1 | 0 | $110k | 0.1¢ | $310k |

### Verdict for Step 1

- **C_crypto killed.** Of 22 resolved crypto markets, only one had >$500k lifetime volume and none exceeded $5M. Polymarket's crypto vertical is dominated by "Bitcoin up/down by X PM ET" micro-markets that never build depth. This is the opposite of what we need: for crypto, CME futures (MBT/MET) have deep liquidity, while Polymarket binaries do not. The hedge leg would not work.
- **A_macro proceeds.** 43 resolved markets exceeded $5M lifetime volume. Spreads on active markets are 1¢ (0.1–1% of price) — tight. The market series is recurring (monthly FOMC, monthly CPI, monthly NFP) which gives consistent catalyst density.
- **B_policy proceeds.** 68 resolved markets exceeded $5M lifetime — even thicker than macro in raw resolved count. But the spread picture is more bimodal: a few huge events (Iran/Israel, Trump personal) drive most of the volume with tight spreads, while the long tail of tariff/SCOTUS/procedural votes has wider spreads (14.5¢ median). Need to be selective at step 3 about which subcategory to target.

### Known data limitations (documented for honesty)
- `volume24hr` / `volume1wk` are NULL on resolved markets — no way to measure "pre-resolution 24h volume" from public API.
- Live book depth on active markets is a lower bound: for near-settled binaries where YES ≈ 0 or 1, Polymarket's AMM posts liquidity across the full probability range, and my top-token sampling sometimes pulls the out-of-the-money side with a wide 99¢ spread. Non-degenerate book counts from my sample are 0 for all three families; in the final design we'll pre-filter for `spread < 5¢` at the gamma-api level.

---

## Step 2 — [pending] Primary instrument access + sizing
## Step 3 — [pending] Event calendar density
## Step 4 — [pending] Naive backtest on A and B
## Step 5 — [pending] Basis correlation
## Step 6 — [pending] Final ranked recommendation
