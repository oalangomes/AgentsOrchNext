import pytest

from payments.client import PaymentClient, Response, TransportError


def test_charge_success_first_try():
    calls = []

    def transport(method, url, headers, payload):
        calls.append((method, url, headers, payload))
        return Response(status_code=201, body={"id": "ch_123"})

    client = PaymentClient(transport, max_retries=2, retry_backoff_seconds=0)
    resp, attempts = client.charge(1000, "USD")
    assert attempts == 1
    assert resp.status_code == 201
    assert calls and calls[0][1] == "/charges"


def test_charge_retries_on_network_error_then_success(monkeypatch):
    calls = {"count": 0}

    def transport(method, url, headers, payload):
        calls["count"] += 1
        if calls["count"] == 1:
            raise ConnectionError("connect failed")
        return Response(status_code=200, body={"id": "ch_ok"})

    sleeps = []
    monkeypatch.setattr("time.sleep", lambda s: sleeps.append(s))

    client = PaymentClient(transport, max_retries=2, retry_backoff_seconds=0.5)
    resp, attempts = client.charge(500, "BRL")
    assert attempts == 2
    assert resp.status_code == 200
    assert sleeps == [0.5]


def test_charge_5xx_retries_with_idempotency_key(monkeypatch):
    attempts = {"count": 0}

    def transport(method, url, headers, payload):
        attempts["count"] += 1
        # First two attempts return 502, finally 201
        if attempts["count"] < 3:
            return Response(status_code=502)
        return Response(status_code=201, body={"id": "ch_retry"})

    sleep_calls = []
    monkeypatch.setattr("time.sleep", lambda s: sleep_calls.append(s))

    client = PaymentClient(transport, max_retries=3, retry_backoff_seconds=1)
    resp, used = client.charge(200, "USD", idempotency_key="key-1")
    assert used == 3
    assert resp.status_code == 201
    assert sleep_calls == [1, 2]


def test_charge_5xx_no_retry_without_idempotency_key(monkeypatch):
    calls = {"count": 0}

    def transport(method, url, headers, payload):
        calls["count"] += 1
        return Response(status_code=503)

    sleep_calls = []
    monkeypatch.setattr("time.sleep", lambda s: sleep_calls.append(s))

    client = PaymentClient(transport, max_retries=3, retry_backoff_seconds=1)
    resp, attempts = client.charge(300, "USD")
    # Should not retry because no idempotency key for POST
    assert attempts == 1
    assert resp.status_code == 503
    assert sleep_calls == []


def test_respects_max_retries_exhausted(monkeypatch):
    calls = {"count": 0}

    def transport(method, url, headers, payload):
        calls["count"] += 1
        # Always raise network error
        raise ConnectionError("down")

    sleep_calls = []
    monkeypatch.setattr("time.sleep", lambda s: sleep_calls.append(s))

    client = PaymentClient(transport, max_retries=2, retry_backoff_seconds=0.2)
    with pytest.raises(ConnectionError):
        client.charge(100, "USD")
    assert calls["count"] == 3  # initial + 2 retries
    assert sleep_calls == [0.2, 0.4]
