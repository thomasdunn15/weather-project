# Results: KXLOWTMIA two-sided market-making, exit cost included

Pre-registration: [2026-12-01-mm-lows-exit-cost-prereg.md](2026-12-01-mm-lows-exit-cost-prereg.md), written before any result.
Script: `scripts/analysis/mm_lows_exit_cost.py` (`selftest` passes: fee rounding, depth walk, settlement, P&L sign).
Run on 2026-12-01 at 14:41 UTC. It started early because the user overrode the 15:30 hold, and it ran under the heavy-analysis flock.

## Verdict: **FAIL**, and it is not close

The primary test (F-TRADE × X-CROSS) loses **−5.73¢/contract on H2 (OOS)** with a day-clustered t of −17.9. It loses −5.42¢ on H1. All 9 fill × exit combinations are negative in both halves. No rule was changed after the data was seen.

## Data
- 510 KXLOWTMIA contracts with target dates 2026-08-25..2026-11-17, and 177,180 book snapshots.
- 58,162 public trade prints, from historical + live trades, de-duplicated.
- Settlement uses KMIA `low_temp_f`, which covers all 510 contracts.

## Results (net ¢ per contract filled, after maker entry fee and exit costs)

| fill | exit | H1 ¢/ct | H1 n | H1 t | **H2 ¢/ct** | H2 n | H2 days | **H2 t** | H2 $ |
|---|---|---|---|---|---|---|---|---|---|
| **F-TRADE** | **X-CROSS (primary)** | −5.42 | 9,009 | −40.8 | **−5.73** | 5,461 | 41 | **−17.9** | −312.79 |
| F-TRADE | X-HOLD | −1.65 | 9,009 | −2.4 | −0.96 | 5,461 | 41 | −1.6 | −52.38 |
| F-TRADE | X-PASSIVE | −4.17 | 9,009 | −15.1 | −3.62 | 5,461 | 41 | −9.8 | −197.71 |
| F-THROUGH | X-CROSS | −5.63 | 8,576 | −40.4 | −5.98 | 5,146 | 41 | −18.4 | −307.47 |
| F-THROUGH | X-HOLD | −1.87 | 8,576 | −2.5 | −0.96 | 5,146 | 41 | −1.5 | −49.54 |
| F-THROUGH | X-PASSIVE | −4.67 | 8,576 | −16.3 | −4.18 | 5,146 | 41 | −11.5 | −214.93 |
| F-BOOK | X-CROSS | −8.63 | 2,706 | −18.7 | −9.27 | 1,260 | 39 | −14.6 | −116.74 |
| F-BOOK | X-HOLD | −5.76 | 2,706 | −4.4 | −1.39 | 1,260 | 39 | −1.2 | −17.52 |
| F-BOOK | X-PASSIVE | −9.28 | 2,706 | −17.0 | −8.39 | 1,260 | 39 | −12.0 | −105.72 |

Checks against the pre-registered rule:
1. H2 ≥ +1.0¢: −5.73. **Fails.**
2. t ≥ 2: −17.9. **Fails.**
3. H1 > 0: −5.42. **Fails.**
4. F-THROUGH H2 > 0: −5.98. **Fails.**

## How sensitive the verdict is to the fill assumption
It is not sensitive. The three fill models span the range from trusting the queue (a print at our level fills us) to the snapshot book having to cross our level. They give −5.7, −6.0 and −9.3¢ on the primary exit.

The informative detail is that **95% of F-TRADE fills (8,576 of 9,009 contracts in H1) are prints strictly *through* our improved level**. When a taker reaches a quote that is up to 5 minutes old, the market has usually already moved past it. A quote that lives for one snapshot interval gets filled mostly when it is stale. This is the fill-conditional adverse selection the 09-20 note warned about, and with a real exit it costs more than the whole spread.

The exit choice does not rescue it either:
- **Hold-to-settle** is the least bad, at −0.96¢ on H2 with t −1.6. It is still negative and is a directional bet, not market-making.
- **Passive maker exit** (the opposite quote rests for 60 min, then crosses) recovers about 2¢ against crossing and stays at −3.6¢.

## Why the 09-20 "+2.33¢" did not survive
That figure marked fills to the *mid* 15 minutes later. Exiting means crossing a ~5¢ lows book, which costs about half the spread plus a taker fee. On a 2-lot that fee is ceil(0.07·2·p(1−p)) ≈ 2¢/contract near 50¢ once Kalshi's per-order rounding is applied. On the 09-20 numbers, +2.5 − ~2.5 − ~1.5–2 is already about −2¢. Our simulation also fills at our own improved quote rather than at the print price, which adds the stale-quote loss, so it lands at −5.7¢.

## Caveats (none of them points toward a sign flip)
- **5-minute cadence.** Re-quoting faster would cut the stale-quote losses. That is the HFT gate the lerugi teardown already flagged, and it needs a persistent low-latency quoter that we do not have.
- **No fair-value skew.** An unbiased EMOS skew could cut adverse fills. However, [[project_miami_lows_finding]] (lows Sharpe −1.10) gives no reason to trust our lows fair value, and the gap to make up is about 6.7¢/contract.
- **Our quotes would change the flow.** That cuts both ways and cannot be signed from this data.

## Recommendation
Close KXLOWTMIA market-making. Do not build a quoter, and do not run a live probe. Re-opening would need a new mechanism, specifically sub-minute re-quoting with a validated, unbiased lows fair value. It should not be re-run on new data with the same design.
