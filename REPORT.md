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

## Step 2 — Primary instrument access + sizing

Data: `data/cme_specs/{specs,sizing}.parquet`. CME scraping blocked — specs cited from Barchart, Ironbeam, QuantVPS, CME education PDFs; initial-margin fields partly data-limited.

### Sizing at $100K AUM, 20% max risk per trade

| Symbol | Notional | Tick $ | $/bp (rates) | Init margin | Max contracts @ 10bp / 1% adverse | Margin @ that size | Verdict |
|---|---:|---:|---:|---:|---:|---:|---|
| **ZQ** | $417k duration | $10.42 | $41.67 | ~$700 | **47 @ 10bp** | $33.6k (34% AUM) | **Primary macro.** Light margin, clean FOMC payoff. |
| SR3 | $24M index | $6.25 | $25.00 | ~$1,000 | 80 @ 10bp | $80k (80% AUM) | Secondary. Cap at 30 contracts. |
| ZN | $100k | $15.63 | $70.00 | ~$4,200 | 28 @ 10bp | $120k (>AUM) | Too big; only 5–10 contracts usable. |
| MES | $33k | $1.25 | n/a | ~$2,700 | 60 @ 1% | $164k (>AUM) | **Primary policy** but only 10–15 contracts fit (2% adverse). |
| MNQ | $46k | $0.50 | n/a | ~$1,825 | 43 @ 1% | $79k (79% AUM) | Secondary policy. |

All five are available at IBKR Pro (retail). No ISDA or institutional KYC required.

### Sizing verdict
- **Macro**: build around ZQ. Adequate margin headroom, one clear event mechanism (FOMC).
- **Policy**: build around MES at 10–15 contracts per trade. Smaller absolute P&L per event than macro.
- **ZN stays out** until AUM grows. Good hedge concept, too much notional for $100k.

Data-limited: SPAN initial margin for ZQ/SR3 could not be pulled directly from CME (IP-blocked). Numbers cited are broker consensus from AMP/Optimus/Cannon.


## Step 3 — Event calendar density

Data: `data/polymarket/{catalyst_events,catalyst_density}.parquet`. Regex-classified 234 resolved macro events + 154 resolved policy events over the last ~2 years, bucketed into catalyst types.

### Last 12 months, events with a Polymarket binary

| Family | Catalyst | Events | Median event vol | Liquid enough? |
|---|---|---:|---:|---|
| **A_macro** | FOMC | 16 | $1.47M | **Yes, primary.** |
| A_macro | Powell speech/press | 6 | $705k | Yes, secondary. |
| A_macro | NFP/Jobs report | 17 | $44k | **No — markets exist but untradeable depth.** |
| A_macro | CPI | 1 | $40k | **No.** |
| **B_policy** | Tariffs | 40 | $350k | Yes, recurring. |
| **B_policy** | Mideast (Iran/Israel) | 34 | $468k | Yes, but highly correlated with oil rather than equity. |
| B_policy | Russia/Ukraine | 4 | $73k | Thin. |
| B_policy | SCOTUS / Congress votes | ≤1 | $26k | **No.** |

### Key takeaway
CPI/NFP binaries **exist** on Polymarket but don't attract volume. A macro strategy collapses to **FOMC + Powell events (~14–22/yr)**, not the full CPI/NFP/FOMC trifecta originally envisioned. This shrinks the shots-per-year budget but is still well above the 10/yr minimum.

B_policy has more events/yr, but ~90% of its volume concentrates in tariffs + Mideast. These tend to move oil and risk assets respectively; the MES correlation assumption for Mideast events needs verification in step 5.

Both families pass step 3.


## Step 4 — [pending] Naive backtest on A and B
## Step 5 — [pending] Basis correlation
## Step 6 — [pending] Final ranked recommendation
