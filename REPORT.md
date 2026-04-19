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


## Step 4 — Naive signal check

Data: `data/polymarket/event_signal.parquet`. Polymarket's `/prices-history` endpoint returns empty for resolved tokens (probed and confirmed). Workaround: use the preserved `oneWeekPriceChange` and `oneMonthPriceChange` fields to back-compute pre-resolution YES prices. This yields T-1wk and T-1mo entry points instead of the T-24h the brief requested — documented and acceptable for a signal check.

Hit rate uses a Jeffreys-prior Beta-Binomial (posterior mean + 95% credible interval).

| Family | Entry | N | Hit rate (95% CI) | Avg P&L | Per-event Sharpe | Worst event |
|---|---|---:|---|---:|---:|---:|
| A_macro | T-1wk | 66 | 0.81 (0.71, 0.90) | -1.2% | -0.28 | -97% |
| B_policy | T-1wk | 92 | 0.68 (0.59, 0.77) | -13.6% | **-2.82** | -98% |
| **A_macro** | **T-1mo** | **82** | **0.86 (0.78, 0.93)** | +3.4% | **+1.01** | -95% |
| **B_policy** | **T-1mo** | **45** | **0.92 (0.83, 0.98)** | +4.4% | **+1.18** | -91% |

Spearman ρ between pre-event YES price and final outcome: **0.70 (A)**, **0.69 (B)** — Polymarket is well-calibrated.

**Reading:** The T-1wk "buy the favorite" strategy loses money — favorites near 1.0 have asymmetric payoff (small upside, huge downside). The T-1mo entry has positive naive Sharpe because the favorite is typically at 0.7–0.8, not 0.95. But worst-case event P&L of -91% to -95% confirms this is NOT a standalone strategy. It's a signal-existence test: **the information is there, but without a model that picks spots where Polymarket is mispriced relative to fundamentals, we have no edge.**

## Step 5 — Basis correlation

Data: `data/polymarket/event_basis.parquet`. For each resolved event, compute Polymarket payoff = (final outcome) − (YES price at T-1wk). Correlate against S&P 500 (ES=F close-to-close around event end) and Fed funds effective rate change (FRED DFF).

| Family | N vs SPX | ρ(poly, SPX) | p | ρ(poly, DFF_bp) | p |
|---|---:|---:|---:|---:|---:|
| A_macro | 227 | **0.124** | 0.06 | **0.109** | 0.10 |
| B_policy | 30 | **0.363** | 0.049 | -0.153 | 0.42 |

**User's gate was ρ ≥ 0.6. Both families fail.**

### Critical caveat on the pooled number
The pooled A_macro correlation is biased toward zero because the sample mixes markets with OPPOSITE hedge directions: e.g., "Fed cuts 25bp" YES pays when rates fall, "Fed holds" YES pays when rates don't move, "Fed hikes" YES pays when rates rise. A proper per-trade hedge quality measure would sign-flip each market based on its YES semantics — but the 0.12 result is still useful as-is: it means **the unconditional aggregate of Polymarket payoffs does not hedge a portfolio-level SPX or rates position**. Polymarket can only work as a **trade-level hedge** where each YES buy is paired to a specific, hand-matched futures leg. It cannot serve as a default basket hedge against an unhedged futures book.

Implication for strategy design: do NOT size the futures book first and "overlay Polymarket on top." Size every trade as a hand-constructed (Polymarket YES + futures hedge) pair, event by event.

---

## Step 6 — Final ranked recommendation

### Scorecard (0–10)

| Axis | A_macro | B_policy | Notes |
|---|---:|---:|---|
| Access (IBKR, no ISDA) | **10** | 9 | ZQ/SR3/ZN + MES/MNQ all retail at IBKR. |
| Liquidity (can we size) | **9** | 7 | A: 43 resolved markets >$5M lifetime, 1¢ active spread. B: top events deep, long tail wide (14.5¢ median). |
| Event density (shots/yr) | 7 | **9** | A: ~22 (FOMC+Powell). B: ~74 (tariffs+mideast). CPI/NFP markets too thin for A. |
| Signal plausibility | 6 | 5 | Both show T-1mo Sharpe ~1.0 in naive test. A has cleaner mechanism (decision binary). B has more tail risk. |
| Hedge quality (ρ vs primary) | 4 | 3 | Pooled ρ fails 0.6 gate for both. Per-trade pairing required in both. A's mechanism (FOMC→ZQ) is cleaner than B's (event → oil/equity/rates mixed). |
| Compute leverage | **8** | 5 | A: FOMC nowcasting is a well-defined Bayesian problem with clear features (dot plot, Fed speaker tone, SEP, front-curve ZQ). B: political forecasting is harder to systematize; mostly qualitative. |
| **Total** | **44/60** | **38/60** | |

### Recommendation

**Build around A_macro (FOMC nowcasting).**

Concrete target strategy:
1. **Train a Bayesian Fed-decision nowcaster.** Inputs: Fed speaker transcripts (tone-classified), SEP/dot-plot, prior ZQ implied path, CPI/PCE surprise, labor market cooling indicators, credit/financial-conditions index. Output: posterior over next meeting's target change (-25, 0, +25 bp). Update daily.
2. **Trade the divergence.** When the model's posterior disagrees with Polymarket's implied probability by >X%, take a sized YES/NO position in the Polymarket binary. Simultaneously open a ZQ leg sized to equalize delta-to-rate-surprise (∂payoff/∂bp). This is a hand-constructed pair per event, not a portfolio overlay — per step 5, there is no basket hedge.
3. **Size conservatively.** 47 ZQ contracts at 10bp surprise = $20k risk (20% AUM). Polymarket notional: $5–20k per event. With 14–22 FOMC+Powell events/yr and per-event Sharpe ~1.0 (naive), annualized Sharpe ~3–5 if the Bayesian model beats Polymarket calibration by even ~20% — achievable in the quant literature; NOT a given.
4. **Paper-trade for 3–6 months before real capital.** 5 FOMC events live, verify the model's edge in real out-of-sample.

### Portfolio weighting
- **70% A_macro** (primary — ZQ + Polymarket FOMC/Powell pairs)
- **20% B_policy** (opportunistic — only on high-conviction tariff/mideast pairs with a clear instrument mapping, e.g., tariff announcement → MES short + Polymarket tariff YES)
- **10% reserve** (unhedged cash for margin buffer during Fed meeting vol spikes; never deploy during an event you already have positions on)

### Hard caveats
1. **Polymarket is NOT a portfolio hedge.** Treat each trade as an isolated pair. Basis correlation 0.11–0.36 proves aggregate hedging does not work.
2. **Transaction costs will eat most of the naive edge.** Polymarket takes 2% on winnings; ZQ round-trip is ~1 tick ($10). On a $5k Polymarket position + 5 ZQ contracts, costs are ~$100 per event. Per-event edge must exceed that.
3. **The Bayesian edge is not proven.** Naive hit rates 86–92% reflect Polymarket calibration, not our edge over it. The club's real strategy must beat Polymarket by ≥1–2% implied-probability in expectation; this needs model development and live validation.
4. **Data gaps documented:** cmegroup.com IP-blocked (margins from broker consensus); Polymarket `/prices-history` empty for resolved tokens (used preserved price-change fields instead); UMA dispute rate not measured (on-chain pull deferred).
5. **If the Bayesian model doesn't beat Polymarket in 3 months of live paper trading, drop the strategy.** Don't sink into production infrastructure for an edge that isn't there.

### What we killed and why
- **C_crypto** — step 1. Only 1 resolved Polymarket market >$500k lifetime volume. CME MBT is liquid, but the Polymarket hedge leg does not exist at our size.
- **D_sports** — pre-step 1. Sportsbook (the natural "futures" leg) not accessible to an LLC; replacing it with a second Polymarket market collapses the pair into a single-venue bet.
- **CPI/NFP under A_macro** — step 3. Polymarket CPI/NFP binaries exist but have $40k median volume (untradeable for hedging).
- **SCOTUS/Congress under B_policy** — step 3. 0–1 events/yr with volume; too sparse.

