from __future__ import annotations

import time
from dataclasses import dataclass
from typing import Callable, Optional, Dict, Any, Tuple

# Simple Response contract for transports used in tests and by callers
@dataclass
class Response:
    status_code: int
    body: Any = None


class TransportError(Exception):
    pass


class PaymentClient:
    """Lightweight payment client with configurable retry policy.

    Design decisions aligned with repo policies:
    - No external HTTP dependency; caller provides a transport callable.
    - Respects max_retries and retry_backoff_seconds (linear backoff) passed in.
    - Only retries on network errors or on retryable status codes (5xx, 429).
    - For non-idempotent operations (charge -> POST), retries are allowed only
      when an idempotency_key is provided to avoid duplicate side-effects.
    - Public API: charge(amount, currency, idempotency_key=None) preserved.
    """

    # Status codes considered safe to retry when idempotent
    _RETRYABLE_STATUS = {429, 500, 502, 503, 504}

    def __init__(
        self,
        transport: Callable[[str, str, Dict[str, str], Dict[str, Any]], Response],
        *,
        max_retries: int = 1,
        retry_backoff_seconds: int = 1,
    ) -> None:
        self._transport = transport
        if max_retries < 0:
            raise ValueError("max_retries must be non-negative")
        self.max_retries = max_retries
        if retry_backoff_seconds < 0:
            raise ValueError("retry_backoff_seconds must be non-negative")
        self.retry_backoff_seconds = retry_backoff_seconds

    def charge(
        self, amount: int, currency: str, idempotency_key: Optional[str] = None
    ) -> Tuple[Response, int]:
        """Attempt to create a charge.

        Returns: (Response, attempts)
        """
        url = "/charges"
        method = "POST"
        headers: Dict[str, str] = {}
        if idempotency_key:
            headers["Idempotency-Key"] = idempotency_key
        payload = {"amount": amount, "currency": currency}

        attempts = 0
        last_exc: Exception | None = None
        for attempt in range(self.max_retries + 1):
            attempts = attempt + 1
            try:
                resp = self._transport(method, url, headers, payload)
            except (ConnectionError, TimeoutError, TransportError) as exc:
                last_exc = exc
                # network-level errors: can retry regardless of idempotency
                if attempt < self.max_retries:
                    time.sleep(self.retry_backoff_seconds * (attempt + 1))
                    continue
                raise

            # If succeeded or client cancelled, return immediately
            if 200 <= resp.status_code < 300:
                return resp, attempts

            # For non-success responses: determine whether safe to retry
            if resp.status_code in self._RETRYABLE_STATUS:
                # Retry only if operation is idempotent or caller supplied key
                if idempotency_key is None:
                    # Do not retry non-idempotent POST without key: return immediately
                    return resp, attempts
                if attempt < self.max_retries:
                    time.sleep(self.retry_backoff_seconds * (attempt + 1))
                    continue
                # exhausted retries
                return resp, attempts
            # Non-retryable status: return immediately
            return resp, attempts

        # If loop exits (shouldn't normally), raise last exception or return last response
        if last_exc:
            raise last_exc
        raise RuntimeError("charge failed without response")
