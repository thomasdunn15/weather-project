"""Alert when Miami's paper edge looks real again — the signal to re-fund Kalshi.

Trailing WINDOW_DAYS of settled `EMOS combined 00Z Miami` paper signals, 1 contract
each, taker fee, held to settlement (same rules as export_pt_dataset.py). Alerts
when mean >= MIN_CENTS_PER_TRADE AND t >= MIN_T. On 2026-11-30 it read
+2.7c, t=+0.56 over 65 trades.

    uv run python scripts/check_miami_edge.py
"""
from __future__ import annotations

import statistics
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent / "analysis"))
from export_pt_dataset import _QUERY, trade_net_cents  # noqa: E402

from weather_markets.alerts import send_alert  # noqa: E402
from weather_markets.db import get_connection  # noqa: E402

MODEL_SOURCE = "EMOS combined 00Z Miami (rolling 45d)"
WINDOW_DAYS = 42
MIN_CENTS_PER_TRADE = 5.0   # roughly Miami's lifetime +6.3c, minus a margin
MIN_T = 2.0                 # distinguishable from zero, not just positive
MIN_TRADES = 30


def edge_stats(nets: list[int]) -> tuple[float, float]:
    """(mean cents/trade, t-stat of the mean)."""
    mean = statistics.mean(nets)
    sd = statistics.stdev(nets)
    return mean, (mean / (sd / len(nets) ** 0.5) if sd else 0.0)


def main() -> int:
    conn = get_connection()
    with conn.cursor() as cur:
        cur.execute(_QUERY.replace("%", "%%") + " AND pt.model_source = %s AND pt.target_date >= current_date - %s",
                    (MODEL_SOURCE, WINDOW_DAYS))
        rows = cur.fetchall()
    conn.close()
    nets = [r[1] for row in rows
            if (r := trade_net_cents(row[3], row[4], row[5], *row[7:12])) is not None]
    if len(nets) < MIN_TRADES:
        print(f"Miami edge: only {len(nets)} settled trades in {WINDOW_DAYS}d; no verdict")
        return 0
    mean, t = edge_stats(nets)
    msg = (f"Miami paper edge {WINDOW_DAYS}d: {mean:+.1f}c/trade, t={t:+.2f}, n={len(nets)} "
           f"(alert at >= {MIN_CENTS_PER_TRADE:+.1f}c and t >= {MIN_T})")
    print(msg)
    if mean >= MIN_CENTS_PER_TRADE and t >= MIN_T:
        send_alert(f"MIAMI EDGE BACK — consider re-funding Kalshi. {msg}",
                   severity="warn", source="check_miami_edge")
    return 0


if __name__ == "__main__":
    assert edge_stats([10, 10, 10, 11])[0] == 10.25
    assert edge_stats([-5, 5])[1] == 0.0
    raise SystemExit(main())
