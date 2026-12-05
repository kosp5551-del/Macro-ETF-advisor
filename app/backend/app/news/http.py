"""news 모듈의 외부 호출 공통부 (절대 규칙 5: 타임아웃, 재시도, 속도 제한, 캐시)."""

import threading
import time
import urllib.robotparser
from collections.abc import Callable
from urllib.parse import urlsplit

import httpx

USER_AGENT = "invest-workstation-news/0.1 (personal feed reader)"
ROBOTS_AGENT = "invest-workstation-news"
TIMEOUT = httpx.Timeout(20.0, connect=10.0)
RETRY_DELAYS = (1.0, 3.0)
DEFAULT_MIN_INTERVAL = 1.0
# SEC 공정 접근 정책은 초당 10회까지다 (sec.gov/about/developer-resources, 2026-11-26 확인).
# 여기서는 훨씬 느리게 부른다.
MIN_INTERVAL = {"data.sec.gov": 0.5, "www.sec.gov": 0.5, "opendart.fss.or.kr": 0.3}


class FetchError(Exception):
    """외부 호출 실패. 수집기는 이 예외를 잡아 그 출처만 건너뛴다."""

    def __init__(self, message: str, status: int | None = None):
        super().__init__(message)
        self.status = status


class HttpFetcher:
    """GET 요청 하나를 예의 바르게 보낸다: 타임아웃, 재시도, 호스트별 최소 간격, 짧은 캐시.

    - 재시도: 네트워크 오류·5xx·429 일 때 2번까지, 1초 → 3초 간격
    - 캐시: 같은 요청을 cache_seconds 안에 다시 부르면 저장해 둔 응답을 돌려준다
    - 테스트는 transport 에 httpx.MockTransport 를 넣는다 (실제 네트워크 호출 금지)
    """

    def __init__(
        self,
        transport: httpx.BaseTransport | None = None,
        sleep: Callable[[float], None] = time.sleep,
    ) -> None:
        self._transport = transport
        self._sleep = sleep
        self._lock = threading.Lock()
        self._last_call: dict[str, float] = {}
        self._cache: dict[tuple, tuple[float, httpx.Response]] = {}
        self._robots: dict[str, tuple[float, urllib.robotparser.RobotFileParser]] = {}

    def get(
        self,
        url: str,
        *,
        params: dict | None = None,
        headers: dict | None = None,
        cache_seconds: float = 0,
    ) -> httpx.Response:
        """200 응답을 돌려준다. 그 밖에는 FetchError."""
        key = (url, tuple(sorted((params or {}).items())))
        if cache_seconds:
            hit = self._cache.get(key)
            if hit and hit[0] > time.monotonic():
                return hit[1]

        host = urlsplit(url).netloc
        merged = {"User-Agent": USER_AGENT, **(headers or {})}
        last_error = ""
        for attempt in range(len(RETRY_DELAYS) + 1):
            if attempt:
                self._sleep(RETRY_DELAYS[attempt - 1])
            self._wait_turn(host)
            try:
                with httpx.Client(
                    timeout=TIMEOUT, follow_redirects=True, transport=self._transport
                ) as client:
                    res = client.get(url, params=params, headers=merged)
            except httpx.HTTPError as e:
                last_error = f"{type(e).__name__}: {e}"
                continue
            if res.status_code == 200:
                if cache_seconds:
                    self._cache[key] = (time.monotonic() + cache_seconds, res)
                return res
            last_error = f"HTTP {res.status_code}"
            if res.status_code != 429 and res.status_code < 500:
                # 키 오류·권한 없음 같은 응답은 다시 불러도 같다
                raise FetchError(f"{host}: {last_error} {res.text[:200]!r}", res.status_code)
        raise FetchError(f"{host}: {last_error} (재시도 {len(RETRY_DELAYS)}번 후 포기)")

    def allowed_by_robots(self, url: str) -> bool:
        """그 사이트의 robots.txt 가 이 주소를 허용하는지 (절대 규칙 6). 하루 동안 기억한다.

        robots.txt 가 없으면(404 등) 허용으로 본다. 받다가 실패하면 이번에는 막힌 것으로 본다.
        """
        parts = urlsplit(url)
        origin = f"{parts.scheme}://{parts.netloc}"
        cached = self._robots.get(origin)
        if cached is None or cached[0] < time.monotonic():
            parser = urllib.robotparser.RobotFileParser()
            try:
                res = self.get(origin + "/robots.txt")
                parser.parse(res.text.splitlines())
            except FetchError as e:
                if e.status is not None and 400 <= e.status < 500:
                    parser.parse([])  # robots.txt 없음 = 제한 없음
                else:
                    return False
            cached = (time.monotonic() + 86400, parser)
            self._robots[origin] = cached
        return cached[1].can_fetch(ROBOTS_AGENT, url)

    def _wait_turn(self, host: str) -> None:
        gap = MIN_INTERVAL.get(host, DEFAULT_MIN_INTERVAL)
        with self._lock:
            wait = self._last_call.get(host, 0.0) + gap - time.monotonic()
            self._last_call[host] = time.monotonic() + max(wait, 0.0)
        if wait > 0:
            self._sleep(wait)
