"""The numbers on different tabs must be the same numbers, and must not go stale."""
from datetime import date, datetime, timezone

import pytest


def test_activities_fetched_once_and_retried_on_429():
    import sys
    sys.path.insert(0, "scripts")
    from reconcile_pm_trades import fetch_activities

    calls, slept = [], []

    class C:
        def _request(self, m, path, params=None):
            calls.append(params)
            if len(calls) == 2:
                raise RuntimeError("429 Too Many Requests for x")
            if params is None:
                return {"activities": [1], "nextCursor": "b"}
            return {"activities": [2], "eof": True}

    assert fetch_activities(C(), sleep=slept.append) == [1, 2]
    assert calls == [None, {"cursor": "b"}, {"cursor": "b"}] and slept == [1.0, 15]


def test_activities_never_silently_truncated():
    import sys
    sys.path.insert(0, "scripts")
    from reconcile_pm_trades import fetch_activities

    class C:
        def _request(self, *a, **k):
            return {"activities": [1], "nextCursor": "more"}

    with pytest.raises(RuntimeError):
        fetch_activities(C(), max_pages=2, sleep=lambda s: None)


def test_unknown_fill_is_not_called_unfilled():
    from dashboard.pm_fills import true_fill
    t = date(2026, 12, 3)
    assert true_fill("a", 0, None, None, t, t, fills=lambda: None) == (0.0, None, False)
    assert true_fill("a", 0, None, None, t, t, fills=dict) == (0.0, None, True)
    assert true_fill("a", 0, None, None, t, t, fills=lambda: {"a": {"shares": 9.0, "avg_c": 26.0}}) == (9.0, 26.0, True)
    assert true_fill("a", 5, 20, None, t, t, fills=lambda: 1 / 0) == (5.0, 20.0, True)


def test_cron_times_and_job_failure(tmp_path):
    from dashboard.jobs import cron_times, log_state
    tab = "51 14 * * * cd x && uv run y.py --live\n#1 2 * * * y.py --live\n12 13,20 * * * z.py"
    assert cron_times("y.py --live", tab) == ["14:51"]
    assert cron_times("z.py", tab) == ["13:12", "20:12"]
    now = datetime.now(timezone.utc)
    f = tmp_path / "a.log"
    f.write_text("cumulative realized: $1\nTraceback (most recent call last):\nRuntimeError: 429\n<html>\n</html>\n")
    assert log_state(f, 25, now, "cumulative realized:")[0] == "error"
    f.write_text("Traceback (most recent call last):\nRuntimeError: 429\ncumulative realized: $1\n")
    assert log_state(f, 25, now, "cumulative realized:")[0] == "ok"
    assert log_state(tmp_path / "missing.log", 25, now)[0] == "warn"


def test_forecast_state_needs_todays_run_after_14z():
    from dashboard.data_live import forecast_state
    y, t = datetime(2026, 12, 2, tzinfo=timezone.utc), datetime(2026, 12, 3, tzinfo=timezone.utc)
    assert forecast_state({"gefs": y, "ifs": y}, t.replace(hour=13))["status"] == "ok"
    assert forecast_state({"gefs": t, "ifs": y}, t.replace(hour=15))["detail"] == "missing ECMWF"
    assert forecast_state({"gefs": t, "ifs": t}, t.replace(hour=15))["status"] == "ok"


def test_kalshi_hiccup_keeps_last_good(monkeypatch):
    import dashboard.data_live as dl
    monkeypatch.setattr("weather_markets.kalshi_api.KalshiClient", lambda: 1 / 0)
    dl._kalshi_account.cache_clear()
    monkeypatch.setattr(dl, "_KALSHI_GOOD", {})
    assert dl._kalshi_account()["cash"] is None          # never a made-up $0
    dl._kalshi_account.cache_clear()
    monkeypatch.setattr(dl, "_KALSHI_GOOD", {"cash": 5.0, "portfolio": 1.0, "orders": [],
                                            "positions": [], "fills": [], "at": 0})
    a = dl._kalshi_account()
    assert a["cash"] == 5.0 and a["error"]
    dl._kalshi_account.cache_clear()


def test_pm_position_sells_at_the_right_side_and_counts_its_fee():
    from dashboard.pm_account import position
    md = {"bestBid": {"value": "0.28"}, "bestAsk": {"value": "0.72"}}
    raw = {"netPositionDecimal": "-9", "cost": {"value": "2.60"}, "baseCost": {"value": "2.48"}, "fees": {"value": "0.12"}}
    no = position("s", raw, md)
    assert no["side"] == "NO" and round(no["value"], 2) == 2.52 and round(no["unreal"], 2) == -0.08
    yes = position("s", {**raw, "netPositionDecimal": "9"}, md)
    assert round(yes["value"], 2) == 2.52
    assert position("s", {**raw, "netPositionDecimal": "9"}, {})["value"] is None
    assert position("s", {**raw, "netPositionDecimal": "0"}, md) is None


def test_fresh_serves_old_value_while_refreshing_and_clear_wins():
    import threading, time as t
    from dashboard.ttl_cache import fresh
    n, gate = [0], threading.Event()
    @fresh(0.0, idle=60)
    def f():
        n[0] += 1
        if n[0] == 2:
            gate.wait(5)
        return n[0]
    assert f() == 1
    t0 = t.monotonic()
    assert f() == 1 and t.monotonic() - t0 < 1      # refresh 2 is stuck, reader is not
    f.cache_clear()
    gate.set()
    assert f() == 3                                 # 2 was read before the clear
