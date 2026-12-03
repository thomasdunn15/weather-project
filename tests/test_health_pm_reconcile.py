import os
import sys
from datetime import datetime, timezone
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import check_pipeline_health as h  # noqa: E402


def utc(d, hh, mm):
    return datetime(2026, 12, d, hh, mm, tzinfo=timezone.utc)


@pytest.mark.parametrize("now,last_ok,alert", [
    (utc(4, 16, 0), utc(4, 13, 13), False),    # this afternoon's run worked
    (utc(4, 16, 0), utc(3, 20, 13), True),     # 13:12 run crashed or never started
    (utc(4, 16, 0), None, True),               # never succeeded
    (utc(4, 13, 20), utc(3, 20, 13), False),   # 13:12 run still inside its grace period
    (utc(4, 5, 0), utc(3, 20, 13), False),     # after midnight, last due run is yesterday's
    (utc(4, 5, 0), utc(3, 13, 13), True),      # ...and that one crashed
])
def test_pm_reconcile_check(tmp_path, monkeypatch, now, last_ok, alert):
    f = tmp_path / "ok"
    if last_ok:
        f.touch()
        os.utime(f, (last_ok.timestamp(),) * 2)
    monkeypatch.setattr(h, "PM_RECONCILE_OK", f)
    alerts = []
    h.check_pm_reconcile(now, alerts)
    assert bool(alerts) is alert


def test_marker_path_matches_the_job():
    import reconcile_pm_trades
    assert reconcile_pm_trades.OK_MARKER == h.PM_RECONCILE_OK
