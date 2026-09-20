"""A 4xx from Kalshi must carry the response body into the exception message.

`raise_for_status()` reports only the status line. Kalshi puts the actual reason
(bad field, shard routing, risk check) in the body, so the 09-17 and 09-20 order
rejections logged as a bare "400 Bad Request" and could not be diagnosed.
"""
from __future__ import annotations

import httpx
import pytest

from weather_markets.kalshi_api import KalshiAuthError, KalshiClient


def _client_with(handler) -> KalshiClient:
    client = KalshiClient()
    client._http = httpx.Client(transport=httpx.MockTransport(handler))
    return client


def test_4xx_message_includes_body():
    body = {"error": {"code": "invalid_parameters", "message": "price is not on the tick"}}
    client = _client_with(lambda req: httpx.Response(400, json=body))

    with pytest.raises(httpx.HTTPStatusError) as exc:
        client._request("POST", "/portfolio/events/orders", json={"ticker": "X"})

    msg = str(exc.value)
    assert "400" in msg
    assert "/portfolio/events/orders" in msg
    assert "invalid_parameters" in msg, f"body was dropped: {msg}"
    assert "price is not on the tick" in msg


def test_auth_errors_still_raise_kalshi_auth_error():
    client = _client_with(lambda req: httpx.Response(403, text="forbidden"))
    with pytest.raises(KalshiAuthError):
        client._request("GET", "/portfolio/balance")


def test_success_still_returns_json():
    client = _client_with(lambda req: httpx.Response(200, json={"balance": 123}))
    assert client._request("GET", "/portfolio/balance") == {"balance": 123}
