# 2026-11-30 — Kalshi risk brakes: settled daily loss + drawdown kill

## Problem
Both brakes in `scripts/live_trade.py` were blind through the Sep 2026 blowup
(account $3,123 → $457, no halt ever written for KMIA):

1. **Daily-loss limit** summed `realized_pnl_cents` for `target_date = today`. The
   decision runs at 15:30 UTC, before today settles, so it always read $0.00.
2. **Cumulative kill** compared *lifetime net* P&L to the limit. Earlier gains hid
   later losses: KMIA's lifetime net still reads −$144.79.

## Change
- **Daily loss** now uses **yesterday's settled** P&L (the 12:00 reconcile has run
  by 15:30). If any of yesterday's fills are still unsettled, it **fails closed**
  (no trading that day). It skips one day only; it writes no halt file.
- **Cumulative kill** is now **max drawdown from peak** of settled daily P&L since
  `DRAWDOWN_SINCE` (2026-12-01). If it's breached, a halt file is written, the same
  as before.
- Dollar limits are unchanged: KMIA/aggregate $150 daily, $500 drawdown.

## Replay on KMIA live history from 2026-08-17
- The drawdown kill would have fired after 2026-08-24 (a $660 drawdown).
- The daily brake would have skipped 12 days.
- The real account had −$2,167 of drawdown with nothing halting it.

## Known ceiling
At 500 contracts per signal, one bad day can lose more than $500 (the worst day
was −$565.73), so **a single day can trip the kill**. Either sizing or the limit
should be revisited before re-funding.

## Re-arming after a halt
Move `DRAWDOWN_SINCE` forward to the re-fund date and delete `halt/<city>` and
`halt/ALL`. Do both on purpose; neither happens on its own.
