# s5 → BTC cash-and-carry on Kalshi perps: advocate's brief (tdunn-e1, 2026-09-16)

Data: local `perp_funding_snapshots`, venue=kalshi, symbol=BTC, **301 finalized 8h windows,
2026-06-03 → 2026-09-11** (local DB predates the Ashburn cutover; the live box holds the tail
to 09-16). That is ~2.4× the 42-day window in the brief, which is what makes the
structural-vs-transient test possible.

## 1. Concede first: s5 as designed is dead
- The collector's `*-PERP-INTX` legs are **Coinbase International** (offshore), not the
  US-regulated CDE venue, whose perp-style futures expose no funding rate on this endpoint.
  The US-legal leg is unmeasured.
- Kalshi **alt** funding is ~0 in the window, so the measured "alt spread" is just INTX's own
  funding. The August "alt longs get paid" mechanism doesn't appear here.

## 2. Conventions verified (every number below depends on these)
| convention | status |
|---|---|
| Kalshi interval = 8h, ×1095/yr | **verified** — every gap between windows is exactly `08:00:00` |
| rate is a per-8h *fraction* | consistent — mean 0.0000706/8h ≈ 7.7%/yr, normal perp magnitude |
| positive = **longs pay shorts** | per the Aug-05 assessment (BTC "longs paid ~4.1%/yr") |
| zero-threshold funding | documented; explains zeros. **Averages include zeros** — correct for realized income; nonzero-only would overstate |
| `mark_price` unit | ⚠️ ranges **5.857–8.177** for BTC — consistent with price/10,000. Anyone sizing notional from it directly is off by 10⁴ |
| INTX ×8760 (1h) | per collector comment; **unverified**. Direction of the Kalshi–INTX gap is robust to it, magnitude is not |
| collateral yield on posted margin | **unverified** — 3.25% is on cash balance; whether perp margin earns it is unknown |

## 3. Structural sign, cyclical intensity
    month   ann%   zero%   ann% when nonzero   %positive of nonzero
    2026-06  5.66   59        13.6                 97
    2026-07  2.74   82        15.0                100
    2026-08 11.75   40        19.5                 98
    2026-09 15.64   21        19.9                100

- **Sign is structural:** nonzero windows are 97–100% positive in *every* month, including
  July at 2.74%/yr. P(next nonzero same sign) = **0.970**, n=132.
- **The headline rate is mostly the zero-threshold frequency**, not the rate when paid:
  when funding clears the threshold it runs ~14–20%/yr throughout; what swings is how often.
- **Both prior numbers reproduce exactly:** pre-08-05 = **4.14%** (August's 4.1%),
  post-08-05 = **13.63%** (brief's 13.71%). Nothing was mis-measured — the rate rose.

**Is it just the BTC bull run?**
    corr(funding, BTC level)          = 0.309
    corr(funding, ~2.3-day momentum)  = 0.033
    windows with FALLING 7-window momentum:  9.48%/yr, 0.7% negative
    windows with RISING  7-window momentum:  5.72%/yr, 0.6% negative

Funding is **higher during down-legs than up-legs** and essentially never negative in either.
Longs keep paying through dips — sticky US retail positioning, not momentum-chasing.
Using INTX as a market-wide *measurement* control: Kalshi 13.71% − INTX 3.34% =
**~10.4%/yr attributable to the venue.**

⚠️ **But:** the level correlates 0.31 with price, and the entire sample is **one bull market**
(mark +26%, 6.26→7.88). "Falling" windows are dips inside an uptrend. **No sustained bear
regime is in the data**, so the structural claim is supported in a bull market and untested
in a drawdown.

## 4. Capital efficiency — return on TOTAL capital (spot notional + Kalshi margin)
    L (perp lev)  capital/N   @13.63% post   @7.73% full   excess vs T-bill ~4.1% (post)
         1          2.00         8.44%          5.49%          4.34%
         2          1.50        10.17%          6.24%          6.07%
         3          1.33        11.04%          6.61%          6.93%
         5          1.20        11.90%          6.98%          7.80%

Collateral yield stacks only on the margin slice, and only if margin earns it (unverified).
**The case is sensitive to which rate persists:** on the full Jun–Sep average the excess
over T-bills falls to ~1.4–2.9%.

**Fees — the spot leg dominates, and there's a cheap fix already in the book:**
    Kalshi 24bps + BTC spot ETF via IBKR (~8bps)   clears in  8.6d @13.6% | 15.1d @7.7%
    Kalshi 24bps + Coinbase spot maker (~80bps rt) clears in 27.9d @13.6% | 49.1d @7.7%
    Kalshi 24bps + Coinbase spot taker (~120bps)   clears in 38.6d @13.6% | 68.0d @7.7%

A spot BTC ETF in the IBKR account he already runs cuts the dominant cost ~10×.
⚠️ The ETF doesn't trade weekends while perp funding accrues 24/7 — a weekend hedge gap.

## 5. Sharpe — at the bar, and unconfirmable on this sample
Per-window iid Sharpe is meaningless (regimes autocorrelate at 0.97). Using **months** as the unit:
    gross         ann Sharpe 5.32
    excess vs T-bill  ann Sharpe 2.88    <- right at the 2.5 bar
    SE from 4 months ≈ 1.73 → 95% CI roughly ±3.4

Plus a **peso problem**: every month was positive, so the loss regime is absent from the sample
and the sample Sharpe overstates. By [[project_sharpe_bar_confirmation_time]] a strategy at the
bar needs ~1.25yr to confirm; this has ~3.5 months.

## 6. Depth and the CME lawsuit
- **Depth is not the constraint at this size.** ~$1.5–3k notional against ~$7M BTC OI at a 1.4bp
  spread. Small is an advantage here.
- **Lawsuit voiding perps:** the spot leg survives, the hedge doesn't — you'd be left long BTC
  unhedged and need an immediate unwind. Bounded at this size, but not quantified.

## 7. Stability evidence required before this is more than a hypothesis
1. Rolling 30-day mean above T-bill + amortized cost for **3 consecutive months**.
2. Nonzero-sign persistence staying **≥0.95**.
3. Zero-share not reverting toward July's **82%**.
4. **One observed bear/drawdown regime** — the only way to size the tail.
5. Split-half of the post-08-05 window agreeing in sign and rough level.

---

# Round 1 revision — the structural case mostly does not survive (tdunn-e1)

## Critic's points, each verified
1. **CDE does expose funding.** `BIP-20DEC30-CDE` ("nano BTC Perp Futures"): top-level
   `future_product_details.funding_rate='0'`, `funding_interval='3600s'`, while
   `perpetual_details.funding_rate=''`. I relayed a false premise from the brief. The US-legal
   leg is measurable; the collector reads the wrong (nested, empty) field.
2. **"Rate when paid is 14–20%" is the clamp.** Smallest positive rate = **1.0004 bp/8h**,
   largest negative = **−1.0026 bp/8h** — a symmetric ±1bp dead-zone, so no paid rate can fall
   below ~11%/yr. 65 of 131 positive windows sit within 1.5× of the floor. Withdrawn.
3. **W34 is real, not an artifact** — checked against an independent venue: Kalshi mark
   6.30→7.89 (+25%) vs INTX $63,008→$79,476 (+26%), spread across many windows. It also pins
   the unit: **mark × 10,000 = BTC price** (contract = 0.0001 BTC; OI $14.0M, not ~$7M).
   The **L≈2 leverage ceiling** from surviving a +22–24% week without a cash transfer stands.

## Self-inflicted: the level is momentum, at the horizon I didn't test
    segment                        n    ann%   zero%
    06-03 .. 08-04               187    4.14    71
    08-05 .. pre-rally 08-19      44    9.46    52
    post-rally 08-19 .. 09-11     70   16.26    19

    corr(funding, trailing 1d)  = -0.086
    corr(funding, trailing 7d)  =  0.076
    corr(funding, trailing 21d) =  0.303

~~Funding follows sustained rallies with a ~3-week lag.~~ **WITHDRAWN in round 2 — the daily
tape contradicts it:**

    date   fund%/yr  BTC since 08-08
    08-10    10.9       -0.5
    08-11    21.1       -1.6
    08-14    27.0       -3.1   <- pre-rally funding peak, BTC at its low
    08-17     5.1       -1.9
    08-18    -3.7       -1.0   <- dips negative at the turn
    08-19     0.0       +1.1   <- rally starts
    08-22    28.1      +19.5
    08-25    16.0      +22.4

Funding averaged **19.61%/yr over 08-10..08-16 while BTC fell** — a week *before* the rally.
It led or coincided with the move; it did not lag it. The 21d correlation (0.30) is carried
by the post-rally stretch having both high funding and high trailing momentum. Two process
errors: with one rally in the sample the effective n for any timing claim is ~1 episode, and
I picked 21d out of {1, 7, 21} after seeing all three results.

It also means my withdrawal of "funding higher in falling windows" gave the wrong reason: the
largest falling/high-funding episode is pre-rally, so "confounded by post-rally dips" doesn't
apply to it. Not reinstated (n≈1 episode), but not for the reason I gave.

**Mechanism now: episodic leverage demand, not a lagged echo of price. The bottom line is
unchanged:** July ran 2.74%, the baseline is 4.14%, and at baseline the carry loses to T-bills.

## Consequence at the L=2 ceiling (return on total capital, before 0.25%/yr ETF expense)
    4.14% baseline  -> 3.84%   BELOW T-bills (~4.1%)
    9.46%           -> 7.39%   excess +3.3%    (~$77/yr on $3.5k)
    16.26% regime   -> 11.9%   excess +7.8%    (~$182/yr on $3.5k)

**At the structural baseline — the longest segment, 187 windows — the carry loses to T-bills.**
The August assessment's "BTC carry at 4.1% < T-bills" was right about the baseline.
It only wins in a post-rally regime, which is the transient.

The verdict flips across the plausible range, so (per the sweep-before-pinning gate) the
persistent level IS worth measuring.

## What survives
- **Sign.** Paid windows positive 97–100% in every regime, against a *symmetric* dead-zone.
  A real long bias — small in magnitude (~4%/yr baseline).
- **A venue-specific amplification, not a constant premium.** Through the same rally INTX
  stayed at 3.34% while Kalshi went to 16%. Kalshi retail responds to rallies far harder.
  (INTX is the wrong control — CDE is the right one — so this needs re-measuring.)

## Next step — agreed with the critic, and one measurement answers two questions
Record CDE funding hourly for two weeks. We are ~4 weeks past the rally, so the same window
also observes whether Kalshi's elevation **decays** as trailing 21-day momentum fades.
(a) CDE ≈ Kalshi → broad leverage demand, no venue differential.
(b) ~~Kalshi decays as momentum fades~~ — mechanism-laden, withdrawn. **Pre-register the gate
mechanism-free instead:** at L=2, return on total capital = (F + 1.625%)/1.5 net of ~0.17%
ETF drag; clearing T-bills (~4.1%) by ≥3% needs **Kalshi funding F ≥ 9.28%/yr** sustained over
the window (**≥ 7.78%** for a bare 2% excess — computed with the ETF drag; an earlier ~7.5% omitted it). For perp-vs-perp the gate is on **Kalshi − CDE**.
Funding staying elevated after momentum fades would be *consistent* with the pre-rally
episode, not a refutation. No live probe before this.

Dollar ceiling even in the best regime: ~$75–180/yr on this book.
