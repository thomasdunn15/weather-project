# Early-exit GATE — results (2026-12-01)

Pre-registration: [2026-12-01-early-exit-prereg.md](2026-12-01-early-exit-prereg.md) (written before the run).
Script: `scripts/analysis/early_exit_gate.py` (read-only; ~10 min wall, 160 MB RSS, under the heavy-analysis lock).

## Verdict: **FAIL** at every threshold (0.05 / 0.075 / 0.10)

No exit rule picked on the first half beats hold-to-settle on the second half. Two of the three
thresholds pick the 40¢ stop-loss on the first half, which then *loses* to hold out of sample (−0.43 and
−0.45¢/trade). At 0.075 the first half picks SL30, which gains +0.34¢ (t 0.34), well short of the +1.5¢ / t 2.39 bar.
Of the 48 OOS rule × threshold cells, none beats hold by ≥ +1.5¢. The only cells with |t| ≥ 3.3 are
TIME21/TIME23, and they are significantly *worse* than holding (selling a decided winner at 99¢ pays a fee).

## Does an early exit let us take lower-edge trades? **No.**
At 0.05 the exit-managed strategy nets −0.04¢/trade OOS (t −0.01). At 0.075 it nets +1.33¢ (t 0.38).
Both are far from net-positive-with-t ≥ 2.39. Every profit-taking and edge-gone exit makes the lower
thresholds *worse* (−2 to −6¢/trade vs hold). Only wide stops (SL20–SL40) are roughly neutral (within ±0.7¢ of hold OOS).
An exit cannot create edge that the entry doesn't have: the low-edge trades lose roughly the same either way,
and the exit adds a second taker fee plus a half-spread.

## Why: the theory is confirmed by the diagnostic
Exiting is +EV only if `bid − exit_fee > true value`. The diagnostic below averages
`settle_value − (bid − exit_fee)` over held positions at each hour; a positive number means holding beat selling.

```
=== diagnostic (thr 0.05 trades): mean settle_value - (bid - exit_fee) at first snapshot >= hour h
 hourZ    n    all     t  n up     up     t  n dn     dn     t
    16   368   8.59  3.99   159  10.14  3.09   190   7.51  2.46
    17   345   9.53  4.66   158  10.54  3.70   180   8.55  2.88
    18   312   6.34  3.89   189   9.85  5.06   116   2.05  0.73
    19   275   4.78  3.61   193   7.59  5.32    79  -2.85 -1.02
    20   236   3.93  3.91   190   4.84  6.78    44  -0.48 -0.11
    21   206   2.27  4.04   194   2.49 11.23    12  -1.33 -0.14
    22   198   1.93 22.57   195   2.06 68.21     3  -6.33 -2.37
    23   197   1.92 19.80   195   2.05 55.96     2 -10.50   nan
```

- **Positive at every hour, t ≈ 3.6–4.7 (overall).** The position-side bid sits *below* the settlement value,
  so selling gives away the spread, the fee and the residual entry edge.
- **No overreaction to harvest.** Positions that are up vs entry ("up") are worth *more* than their bid
  (t 3–11), so taking profit is wrong. Positions that are down are not significantly over-valued by the
  market (t −1.0 at 19Z on n=79; −0.1 at 20–21Z); there is a weak hint that dumping late losers saves
  ~1–3¢, but it fails significance and is what SL20–40 already capture (≈ neutral OOS).
- From 22Z on, almost every position is effectively decided: winners trade at 98–99¢, and the losing side
  has no bid to sell into.

This agrees with the 2026-07-05 intraday-fair-value gate. The market prices Miami settlement well through
the afternoon, so there is no predictable intraday mispricing that a mechanical exit could capture.

## Tables (net ¢/trade, 1 contract, taker fee on entry and exit; t = day-clustered paired t)
IS = 2026-06-10..08-29 (selection), OOS = 2026-08-30..11-18. `dH` = rule minus hold. `10x` = exit price
walked through 10 contracts of depth (depth barely matters at this size). `%exit` = share of trades where the rule fired.


```
=== threshold 0.05: IS-selected rule = SL40
rule      IS n IS c/tr  IS dH OOS n OOS c/tr  t net  dHold   t dH    Shp 10x c/tr 10x dH %exit
HOLD       174    9.53   0.00   207     0.40   0.12   0.00    nan   0.25     0.40   0.00   0.0
TP5        174   -2.10 -11.63   207    -5.22  -3.15  -5.61  -1.98  -6.73    -5.31  -5.71  72.7
TP10       174   -2.54 -12.07   207    -4.14  -2.14  -4.54  -1.74  -4.58    -4.26  -4.66  58.5
TP15       174   -0.67 -10.20   207    -3.07  -1.48  -3.46  -1.41  -3.17    -3.23  -3.63  51.2
TP20       174    1.71  -7.83   207    -2.17  -0.95  -2.57  -1.15  -2.04    -2.30  -2.70  47.0
TP30       174    5.43  -4.11   207    -2.19  -0.83  -2.59  -1.62  -1.78    -2.25  -2.65  35.7
SL10       174    3.14  -6.40   207    -2.76  -1.31  -3.16  -1.16  -2.81    -2.83  -3.22  54.1
SL20       174    9.80   0.27   207     0.15   0.05  -0.24  -0.15   0.11     0.13  -0.27  33.3
SL30       174   10.65   1.11   207     0.79   0.25   0.40   0.37   0.53     0.77   0.37  19.7
SL40       174   10.70   1.16   207    -0.04  -0.01  -0.43  -0.57  -0.03    -0.05  -0.44  10.8
TIME17     174   -3.23 -12.76   207    -4.73  -2.61  -5.13  -1.81  -5.57    -4.86  -5.26  88.7
TIME19     174    4.84  -4.69   207    -1.97  -0.70  -2.36  -1.47  -1.49    -2.04  -2.43  69.0
TIME21     174    8.20  -1.34   207    -0.74  -0.23  -1.14  -4.36  -0.49    -0.74  -1.14  53.5
TIME23     174    8.39  -1.15   207    -0.46  -0.14  -0.86 -10.13  -0.30    -0.47  -0.86  51.7
EDGE0      174   -0.65 -10.18   207    -2.23  -0.99  -2.62  -1.21  -2.12    -2.32  -2.71  48.0
EDGE5      174   -0.34  -9.87   207    -3.95  -1.97  -4.35  -1.80  -4.21    -4.09  -4.49  62.7
EDGE10     174   -2.80 -12.33   207    -4.68  -2.63  -5.07  -1.97  -5.61    -4.81  -5.21  72.2
verdict@0.05: FAIL (OOS dHold -0.43 t -0.57; net -0.04 t -0.01)
```

```
=== threshold 0.075: IS-selected rule = SL30
rule      IS n IS c/tr  IS dH OOS n OOS c/tr  t net  dHold   t dH    Shp 10x c/tr 10x dH %exit
HOLD       143   10.44   0.00   183     0.99   0.27   0.00    nan   0.58     0.99   0.00   0.0
TP5        143   -1.09 -11.53   183    -5.22  -2.93  -6.21  -2.03  -6.26    -5.33  -6.31  73.0
TP10       143   -2.17 -12.62   183    -4.25  -2.05  -5.23  -1.91  -4.37    -4.38  -5.37  60.7
TP15       143   -0.53 -10.97   183    -3.16  -1.42  -4.15  -1.63  -3.04    -3.33  -4.32  53.1
TP20       143    2.25  -8.19   183    -2.08  -0.86  -3.07  -1.28  -1.84    -2.19  -3.18  49.4
TP30       143    6.17  -4.27   183    -2.08  -0.74  -3.07  -1.77  -1.59    -2.14  -3.13  37.4
SL10       143    3.31  -7.13   183    -2.89  -1.27  -3.87  -1.32  -2.71    -2.96  -3.94  55.5
SL20       143   10.48   0.03   183     0.36   0.11  -0.63  -0.38   0.23     0.33  -0.65  34.7
SL30       143   11.57   1.13   183     1.33   0.38   0.34   0.34   0.82     1.32   0.33  19.6
SL40       143   11.43   0.99   183     0.31   0.09  -0.68  -0.80   0.19     0.30  -0.69  11.3
TIME17     143   -2.80 -13.24   183    -4.86  -2.42  -5.85  -2.01  -5.16    -5.00  -5.99  89.0
TIME19     143    5.99  -4.45   183    -1.86  -0.60  -2.85  -1.71  -1.29    -1.92  -2.91  66.9
TIME21     143    9.13  -1.31   183    -0.18  -0.05  -1.17  -3.97  -0.11    -0.18  -1.17  52.8
TIME23     143    9.35  -1.09   183     0.13   0.04  -0.86  -9.10   0.08     0.12  -0.87  50.6
EDGE0      143    0.18 -10.26   183    -1.76  -0.70  -2.75  -1.23  -1.49    -1.86  -2.85  46.0
EDGE5      143    0.38 -10.06   183    -3.30  -1.48  -4.28  -1.67  -3.16    -3.41  -4.40  58.9
EDGE10     143   -1.95 -12.39   183    -4.58  -2.27  -5.57  -2.06  -4.85    -4.72  -5.71  68.7
verdict@0.075: FAIL (OOS dHold 0.34 t 0.34; net 1.33 t 0.38)
```

```
=== threshold 0.1: IS-selected rule = SL40
rule      IS n IS c/tr  IS dH OOS n OOS c/tr  t net  dHold   t dH    Shp 10x c/tr 10x dH %exit
HOLD       116   11.60   0.00   157     1.76   0.43   0.00    nan   0.92     1.76   0.00   0.0
TP5        116   -0.70 -12.30   157    -5.66  -2.82  -7.42  -2.23  -6.02    -5.77  -7.53  72.2
TP10       116   -1.53 -13.14   157    -5.34  -2.34  -7.10  -2.32  -4.99    -5.47  -7.22  62.3
TP15       116    0.81 -10.79   157    -3.64  -1.45  -5.40  -1.88  -3.09    -3.80  -5.56  54.6
TP20       116    3.56  -8.04   157    -2.55  -0.94  -4.31  -1.61  -2.00    -2.66  -4.42  50.5
TP30       116    7.64  -3.97   157    -2.23  -0.69  -3.99  -2.18  -1.48    -2.28  -4.04  38.5
SL10       116    3.93  -7.67   157    -1.73  -0.69  -3.48  -1.05  -1.48    -1.80  -3.56  55.3
SL20       116   11.07  -0.53   157     1.85   0.51   0.10   0.05   1.09     1.84   0.08  34.8
SL30       116   12.24   0.64   157     2.24   0.57   0.48   0.45   1.22     2.22   0.46  19.8
SL40       116   12.61   1.01   157     1.31   0.33  -0.45  -0.54   0.70     1.30  -0.46  11.7
TIME17     116   -1.75 -13.35   157    -4.10  -1.84  -5.85  -1.76  -3.94    -4.26  -6.01  89.7
TIME19     116    7.07  -4.53   157    -1.71  -0.50  -3.47  -1.77  -1.06    -1.78  -3.54  65.6
TIME21     116   10.31  -1.29   157     0.57   0.14  -1.19  -3.49   0.30     0.57  -1.19  52.4
TIME23     116   10.53  -1.07   157     0.92   0.23  -0.84  -8.31   0.49     0.91  -0.84  49.8
EDGE0      116    1.79  -9.81   157    -2.14  -0.75  -3.90  -1.60  -1.61    -2.25  -4.01  45.1
EDGE5      116    0.67 -10.93   157    -3.11  -1.23  -4.87  -1.79  -2.62    -3.23  -4.99  54.6
EDGE10     116   -1.50 -13.10   157    -4.69  -2.00  -6.45  -2.24  -4.27    -4.83  -6.59  63.7
verdict@0.1: FAIL (OOS dHold -0.45 t -0.54; net 1.31 t 0.33)
```

## Caveats
- Hold itself decayed: +9.5–11.6¢/trade IS → +0.4–1.8¢ OOS (t ≤ 0.43). This matches the 6-week paper
  recheck. Exits do not rescue this decline; they make it worse.
- Kalshi only. Polymarket books (miahigh, 122 days) were not tested; the same theory applies and the
  diagnostic gives no reason to expect otherwise.
- Entry here uses the 15:00–15:30Z orderbook snapshot, not the `prices` table, so absolute hold numbers
  differ slightly from the isolation harness. Book snapshots stop around 00Z, so the 01Z and 03Z rows are
  empty; by then everything is decided.
- Sizing is 1 contract. At 10 contracts the results do not change.
