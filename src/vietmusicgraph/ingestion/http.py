"""Small injectable HTTP layer; no response bodies, URLs or credentials in logs."""

import logging
import random
import time
from datetime import UTC, datetime
from email.utils import parsedate_to_datetime
from urllib.parse import urlparse

import requests

log = logging.getLogger(__name__)


class APIError(RuntimeError):
    def __init__(self, category, status=None, *, host=None, retry_after_seconds=None):
        self.category, self.status = category, status
        self.host, self.retry_after_seconds = host, retry_after_seconds
        super().__init__(f"{category}" + (f" (HTTP {status})" if status else ""))


def retry_seconds(value):
    try:
        return max(0.0, float(value))
    except (TypeError, ValueError):
        try:
            return max(0.0, (parsedate_to_datetime(value) - datetime.now(UTC)).total_seconds())
        except (TypeError, ValueError, OverflowError):
            return None


class HTTPClient:
    def __init__(
        self,
        session=None,
        *,
        timeout=15,
        retries=3,
        max_wait=30,
        sleep=time.sleep,
        request_budget=None,
        before_request=None,
    ):
        self.session = session or requests.Session()
        self.timeout, self.retries, self.max_wait, self.sleep = timeout, retries, max_wait, sleep
        self.stats = {"requests": 0, "successful_http": 0, "rate_limits": 0, "retries": 0}
        self.request_budget = request_budget
        self.before_request = before_request

    def json(self, method, url, **kwargs):
        for attempt in range(self.retries + 1):
            if self.request_budget is not None and self.stats["requests"] >= self.request_budget:
                raise APIError("pilot_request_budget_exhausted")
            if self.before_request:
                self.before_request()
            self.stats["requests"] += 1
            try:
                response = self.session.request(
                    method, url, timeout=self.timeout, allow_redirects=False, **kwargs
                )
            except requests.exceptions.SSLError:
                raise APIError("tls_error") from None
            except requests.exceptions.Timeout:
                if attempt == self.retries:
                    raise APIError("timeout") from None
                response = None
            except requests.exceptions.ProxyError:
                raise APIError("proxy_error") from None
            except requests.exceptions.ConnectionError:
                if attempt == self.retries:
                    # Could be DNS, proxy, routing, firewall, sandbox: do not guess.
                    raise APIError("connection_error") from None
                response = None
            if response is not None:
                status = response.status_code
                if status == 429:
                    self.stats["rate_limits"] += 1
                    try:
                        quota_exceeded = response.json().get("error", {}).get("reason") == "QUOTA_EXCEEDED"
                    except (ValueError, AttributeError):
                        quota_exceeded = False
                    if quota_exceeded:
                        raise APIError("quota_exceeded", status)
                if 200 <= status < 300:
                    self.stats["successful_http"] += 1
                    try:
                        data = response.json()
                    except ValueError:
                        raise APIError("invalid_json", status) from None
                    if not isinstance(data, dict):
                        raise APIError("schema_error", status)
                    return data
                if status not in {429, 500, 502, 503, 504}:
                    category = {
                        400: "bad_request",
                        401: "authentication_error",
                        403: "permission_error",
                        404: "not_found",
                    }.get(status, "http_error")
                    raise APIError(category, status)
                if attempt == self.retries:
                    raise APIError(
                        "rate_limited" if status == 429 else "server_error",
                        status,
                        host=urlparse(url).hostname if status == 429 else None,
                        retry_after_seconds=retry_seconds(response.headers.get("Retry-After"))
                        if status == 429
                        else None,
                    )
            wait = retry_seconds(response.headers.get("Retry-After")) if response is not None else None
            if wait is not None and wait > self.max_wait:
                # Fail and resume later; never truncate Retry-After and hammer the API.
                raise APIError(
                    "retry_after_exceeds_budget",
                    response.status_code,
                    host=urlparse(url).hostname,
                    retry_after_seconds=wait,
                )
            if wait is None:
                wait = min(self.max_wait, 2**attempt + random.uniform(0, 0.25))
            self.stats["retries"] += 1
            log.info("Retrying transient API failure after %.1fs (%d/%d)", wait, attempt + 1, self.retries)
            self.sleep(wait)
        raise AssertionError("unreachable")
