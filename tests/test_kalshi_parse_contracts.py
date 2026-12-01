from weather_markets.kalshi import parse_contracts


def test_parse_contracts_without_expiration_time():
    # Kalshi stopped sending expiration_time around 2026-11-18.
    m = {"ticker": "KXHIGHMIA-26DEC02-B84.5", "strike_type": "between",
         "floor_strike": 84, "cap_strike": 85, "close_time": "2026-12-02T06:00:00Z",
         "latest_expiration_time": "2026-12-08T15:00:00Z"}
    row = parse_contracts([m], station_id="KMIA")[0]
    assert row[7].isoformat() == "2026-12-08T15:00:00+00:00"
