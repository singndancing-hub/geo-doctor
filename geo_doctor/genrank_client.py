"""GenRank API v2 서버 전용 클라이언트.

- 이 모듈은 서버(Flask 프로세스 및 스냅샷 배치 스크립트)에서만 사용한다.
- API 키는 Authorization 헤더에만 쓰고 로그·응답·예외 메시지에 절대 담지 않는다.
- 응답은 ETag 와 함께 메모리 캐시한다(/runs 60초, 그 외 300초).
- 캐시 키는 경로·쿼리를 정규화(공백 정리·정렬)해 같은 요청은 한 번만 호출한다(B8).
- 429 RATE_LIMITED 는 Retry-After 헤더를 기준으로 한 지수 백오프로 재시도한다(B8).
  QUOTA_EXCEEDED(일/월 한도 소진)는 기다려도 풀리지 않으므로 재시도하지 않는다.
"""
from __future__ import annotations

import threading
import time

try:  # requests는 requirements.txt에 포함
    import requests
except Exception:  # pragma: no cover
    requests = None  # type: ignore


class GenRankError(Exception):
    def __init__(self, message: str, status: int | None = None, code: str | None = None):
        super().__init__(message)
        self.status = status
        self.code = code


def _norm_query_value(value):
    """캐시 키 정규화: 브랜드명 검색어(q)·entity 의 앞뒤/중복 공백을 정리한다."""
    if isinstance(value, str):
        return " ".join(value.split())
    return value


def _header_retry_after(resp) -> float | None:
    headers = getattr(resp, "headers", None)
    if headers is None:
        return None
    raw = None
    try:
        raw = headers.get("Retry-After")
        if raw is None:
            raw = headers.get("retry-after")
    except Exception:
        raw = None
    if raw is None:
        return None
    try:
        val = float(str(raw).strip())
    except (TypeError, ValueError):
        return None
    return max(0.0, val)


class GenRankClient:
    BASE_URL = "https://www.genrank.com/api/v2"
    MAX_RETRY_WAIT = 120.0

    def __init__(self, api_key: str, base_url: str | None = None, timeout: int = 20,
                 session=None, cache_ttl: int = 300, max_retries: int = 2,
                 retry_base: float = 1.0, sleep_fn=None):
        if not api_key:
            raise GenRankError("GENRANK_API_KEY is empty", code="NO_KEY")
        self.__api_key = api_key
        self.base_url = (base_url or self.BASE_URL).rstrip("/")
        self.timeout = timeout
        self.cache_ttl = cache_ttl
        self.max_retries = max(0, int(max_retries))
        self.retry_base = max(0.0, float(retry_base))
        self._sleep = sleep_fn or time.sleep
        self._session = session
        self._cache: dict[tuple, tuple[float, str | None, dict]] = {}
        self._lock = threading.Lock()
        self.requests_made = 0
        self.retries_made = 0

    def __repr__(self) -> str:  # 키가 repr로 새지 않게
        return f"<GenRankClient base={self.base_url} key=***>"

    @property
    def key_configured(self) -> bool:
        return bool(self.__api_key)

    def _http_get(self, url: str, params: dict, headers: dict):
        if self._session is not None:
            return self._session.get(url, params=params, headers=headers, timeout=self.timeout)
        if requests is None:  # pragma: no cover
            raise GenRankError("requests is not installed", code="NO_HTTP")
        return requests.get(url, params=params, headers=headers, timeout=self.timeout)

    @staticmethod
    def _error_info(resp, status) -> tuple[str | None, str]:
        code = None
        message = f"HTTP {status}"
        try:
            body = resp.json()
            if isinstance(body, dict):
                code = body.get("code")
                message = body.get("error") or message
        except Exception:
            pass
        return code, message

    def _retry_delay(self, resp, attempt: int) -> float:
        """Retry-After 헤더를 우선 존중하고, 없으면 base × 2^attempt 로 늘린다."""
        backoff = self.retry_base * (2 ** attempt)
        retry_after = _header_retry_after(resp)
        delay = max(backoff, retry_after or 0.0)
        return min(delay, self.MAX_RETRY_WAIT)

    def get(self, path: str, params: dict | None = None) -> dict:
        q = {"language": "ko"}
        if params:
            for k, v in params.items():
                if v is not None:
                    q[k] = _norm_query_value(v)
        cache_key = (path, tuple(sorted(q.items())))
        ttl = 60 if path == "/runs" else self.cache_ttl
        now = time.time()
        with self._lock:
            hit = self._cache.get(cache_key)
            if hit and now - hit[0] < ttl:
                return hit[2]
        url = f"{self.base_url}{path}"
        headers = {"Authorization": f"Bearer {self.__api_key}", "Accept": "application/json"}
        if hit and hit[1]:
            headers["If-None-Match"] = hit[1]
        attempt = 0
        while True:
            try:
                resp = self._http_get(url, q, headers)
            except GenRankError:
                raise
            except Exception as exc:  # 네트워크 오류
                raise GenRankError(f"request failed: {type(exc).__name__}", code="NETWORK") from exc
            self.requests_made += 1
            status = getattr(resp, "status_code", None)
            if status == 304 and hit:
                with self._lock:
                    self._cache[cache_key] = (time.time(), hit[1], hit[2])
                return hit[2]
            if status == 200:
                data = resp.json()
                etag = resp.headers.get("ETag") if hasattr(resp, "headers") else None
                with self._lock:
                    self._cache[cache_key] = (time.time(), etag, data)
                return data
            code, message = self._error_info(resp, status)
            # 429 RATE_LIMITED(또는 코드 없는 429)만 재시도. QUOTA_EXCEEDED 는 즉시 실패.
            retryable = status == 429 and (code == "RATE_LIMITED" or code is None)
            if retryable and attempt < self.max_retries:
                delay = self._retry_delay(resp, attempt)
                attempt += 1
                self.retries_made += 1
                self._sleep(delay)
                continue
            raise GenRankError(message, status=status, code=code)
