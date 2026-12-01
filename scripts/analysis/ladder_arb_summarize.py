"""Summarize ladder_arb_scan.sql per-day outputs against the 2026-12-01 pre-registration.

uv run python scripts/analysis/ladder_arb_summarize.py <dir with *_cand.csv / *_events.csv>
"""
import glob
import sys

import pandas as pd

d = sys.argv[1]
ev = pd.concat(pd.read_csv(f) for f in glob.glob(f"{d}/*_events.csv"))
cand = pd.concat(pd.read_csv(f, parse_dates=["snapshot_at"]) for f in glob.glob(f"{d}/*_cand.csv"))

# events span two calendar days of snapshots -> combine
g = ev.groupby(["series", "target_date"])
events = g[["runs", "runs_6tickers", "runs_full_a", "gross_a_runs", "gross_b_runs"]].sum()
events["min_sum_ask"] = g.min_sum_ask.min()
events["max_sum_bid"] = g.max_sum_bid.max()
# run-weighted medians are approximated by the per-day medians weighted by runs
ev["w_ask"] = ev.med_sum_ask * ev.runs_full_a
ev["w_bid"] = ev.med_sum_bid * ev.runs
events["med_sum_ask"] = g.w_ask.sum() / events.runs_full_a
events["med_sum_bid"] = g.w_bid.sum() / events.runs
analysable = events[events.runs >= 20]
N = len(analysable)


def flags(fee: str) -> pd.DataFrame:
    sfx = "" if fee == "order" else "_pc"
    c = cand.copy()
    c["A"] = (c.a_legs == 6) & (c["a_profit" + sfx] > 0)
    c["B"] = c["b_profit" + sfx] > 0
    c["qA"] = c.A & (c.n >= 5) & (c["a_profit" + sfx] >= 100)
    c["qB"] = c.B & (c.n >= 5) & (c["b_profit" + sfx] >= 100)
    return c


def persistent_events(es: pd.DataFrame, col: str) -> set:
    hit = set()
    s = es[es[col]].sort_values("snapshot_at")
    for key, grp in s.groupby(["series", "target_date"]):
        gaps = grp.snapshot_at.diff().dt.total_seconds()
        if (gaps <= 600).any():
            hit.add(key)
    return hit


out = []
p = out.append
for fee in ("order", "contract"):
    c = flags(fee)
    es = c.groupby(["snapshot_at", "series", "target_date"])[["A", "B", "qA", "qB"]].any().reset_index()
    pA, pB = persistent_events(es, "qA"), persistent_events(es, "qB")
    hits = {k for k in pA | pB if k in analysable.index}
    p(f"\n## fee rounding = per {fee}")
    p(f"event-snapshots with any fee-adjusted profit >0 (n>=1): A={es.A.sum()} B={es.B.sum()}")
    p(f"qualifying (>=$1 at n>=5): A={es.qA.sum()} B={es.qB.sum()}")
    p(f"event-days with persistent qualifying opp: {len(hits)} / {N} = {len(hits)/max(N,1):.2%}")
    p(f"event-days with ANY qualifying snapshot: {es[es.qA|es.qB].groupby(['series','target_date']).ngroups}")
    p(f"event-days with ANY profit>0 snapshot: {es[es.A|es.B].groupby(['series','target_date']).ngroups}")
    if fee == "order":
        pos = c[(c.A & (c.a_profit > 0)) | (c.B & (c.b_profit > 0))].copy()
        pos["profit"] = pos[["a_profit", "b_profit"]].where(pos[["A", "B"]].values).max(axis=1)
        best = pos.sort_values("profit").groupby(["snapshot_at", "series", "target_date"]).tail(1)
        p("\nbest (size, profit c) per profitable event-snapshot:")
        p(best[["n", "profit"]].describe().to_string())
        p(best.n.value_counts().sort_index().to_string())
        best["hour"] = best.snapshot_at.dt.hour
        best["dtt"] = (pd.to_datetime(best.target_date) - best.snapshot_at.dt.tz_localize(None).dt.normalize()).dt.days
        p("\nby series:\n" + best.groupby("series").agg(snaps=("n", "size"), max_profit=("profit", "max")).to_string())
        p("\nby hour UTC:\n" + best.hour.value_counts().sort_index().to_string())
        p("\nby days-to-target:\n" + best.dtt.value_counts().sort_index().to_string())
        p("\nall profitable rows (top 40 by profit):\n" + pos.sort_values("profit", ascending=False).head(40).to_string())

p("\n## gross (pre-fee) top-of-book overround")
p(f"events={len(events)} analysable(runs>=20)={N}")
p(f"event-snapshots={events.runs.sum()} with 6 tickers={events.runs_6tickers.sum()} all 6 YES asks={events.runs_full_a.sum()}")
p(f"gross sum_ask<100 runs={events.gross_a_runs.sum()}  gross sum_bid>100 runs={events.gross_b_runs.sum()}")
ser = analysable.groupby("series").agg(
    events=("runs", "size"), runs=("runs", "sum"), full_a=("runs_full_a", "sum"),
    med_ask=("med_sum_ask", "median"), med_bid=("med_sum_bid", "median"),
    min_ask=("min_sum_ask", "min"), max_bid=("max_sum_bid", "max"),
    gross_a=("gross_a_runs", "sum"), gross_b=("gross_b_runs", "sum"))
p(ser.to_string())
print("\n".join(out))
