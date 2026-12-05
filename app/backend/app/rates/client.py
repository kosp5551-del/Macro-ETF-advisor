"""ECOS · FRED 와의 통신.

클래스별 역할:
- RetryingHttp : 한 출처에 보내는 GET 한 번 (타임아웃, 재시도, 속도 제한). 응답 내용은 모른다.
- EcosClient   : 한국은행 ECOS StatisticSearch 호출과 응답 해석.
- FredClient   : FRED series/observations 호출과 응답 해석.

절대 규칙 5: 타임아웃, 재시도, 속도 제한을 둔다 (캐시는 RatesRepository 의 DB 가 맡는다).
인증키는 오류 메시지와 로그에 남기지 않는다.

확인 출처 (2026-11-26, 실제 응답):
  - ECOS StatisticSearch 주소 형식과 응답:
      {base}/StatisticSearch/{키}/json/kr/{시작행}/{끝행}/{통계표}/{주기}/{시작일}/{종료일}/{항목}
      정상  {"StatisticSearch": {"list_total_count": n, "row": [{"TIME": "20261126",
            "DATA_VALUE": "3.25", ...}]}}
      없음  {"RESULT": {"CODE": "INFO-200", "MESSAGE": "해당하는 데이터가 없습니다."}}
      키오류 {"RESULT": {"CODE": "INFO-100", "MESSAGE": "인증키가 유효하지 않습니다. ..."}}
  - FRED series/observations 는 키 없이 호출하면 HTTP 400 과
      {"error_code": 400, "error_message": "Bad Request.  Variable api_key is not set. ..."}
    를 돌려준다. 정상 응답 형식({"observations": [{"date": "YYYY-MM-DD", "value": "4.91"}]},
    결측은 ".")과 매개변수(series_id, api_key, file_type, observation_start, observation_end)는
    공식 문서 https://fred.stlouisfed.org/docs/api/fred/series_observations.html 기준이며,
    키가 없어 실제 호출로는 아직 확인하지 못했다.
  - 호출 한도는 확인하지 못했으므로 출처별로 초당 2회 이하로 스스로 제한한다.
  - ECOS 한 번에 받는 행 수(page_size)는 실제 키로 확인하지 못했다. sample 키는 10행까지다.
"""

import logging
import threading
import time
from collections.abc import Callable
from datetime import date, datetime

import httpx

from app.core.config import get_settings
from app.rates.catalog import Point, Series

# httpx 는 INFO 로 요청 주소 전체를 남긴다. ECOS 는 주소에 인증키가 들어가므로 끈다.
for _name in ("httpx", "httpcore"):
    logging.getLogger(_name).setLevel(logging.WARNING)

ECOS_BASE = "https://ecos.bok.or.kr/api"
FRED_OBSERVATIONS = "https://api.stlouisfed.org/fred/series/observations"


class SourceError(Exception):
    """외부 출처 호출 실패. 메시지는 화면에 그대로 보여도 되는 내용만 담는다."""


class RetryingHttp:
    """한 출처에 보내는 GET 한 번: 타임아웃, 재시도, 속도 제한."""

    def __init__(
        self,
        source: str,
        *,
        transport: httpx.BaseTransport | None = None,
        sleep: Callable[[float], None] = time.sleep,
        timeout: float = 15.0,
        attempts: int = 3,
        backoff: float = 1.5,
        min_interval: float = 0.5,
    ) -> None:
        self.source = source
        self.attempts = attempts
        self._transport = transport
        self._sleep = sleep
        self._timeout = timeout
        self._backoff = backoff
        self._min_interval = min_interval
        self._lock = threading.Lock()
        self._last_call = 0.0

    def get(self, url: str, params: dict[str, str] | None = None) -> httpx.Response:
        """4xx(429 제외)는 재시도하지 않고 응답을 그대로 돌려준다."""
        last = "알 수 없는 오류"
        for attempt in range(1, self.attempts + 1):
            self._throttle()
            try:
                with httpx.Client(timeout=self._timeout, transport=self._transport) as client:
                    res = client.get(url, params=params)
            except httpx.TimeoutException:
                last = f"응답 시간 초과 ({self._timeout:.0f}초)"
            except httpx.HTTPError as exc:
                # 예외 문자열에는 주소(인증키 포함)가 들어갈 수 있어 종류만 남긴다.
                last = f"연결 실패 ({type(exc).__name__})"
            else:
                if res.status_code != 429 and res.status_code < 500:
                    return res
                last = f"HTTP {res.status_code}"
            if attempt < self.attempts:
                self._sleep(self._backoff * attempt)
        raise SourceError(f"{self.source} 호출 실패: {last} ({self.attempts}회 시도)")

    def get_json(self, url: str, params: dict[str, str] | None = None) -> tuple[int, dict]:
        res = self.get(url, params)
        try:
            data = res.json()
        except ValueError as exc:
            raise SourceError(
                f"{self.source} 응답을 읽을 수 없습니다 (HTTP {res.status_code})"
            ) from exc
        if not isinstance(data, dict):
            raise SourceError(f"{self.source} 응답 형식이 예상과 다릅니다")
        return res.status_code, data

    def _throttle(self) -> None:
        with self._lock:
            delay = self._last_call + self._min_interval - time.monotonic()
            if delay > 0:
                self._sleep(delay)
            self._last_call = time.monotonic()


class EcosClient:
    """한국은행 ECOS Open API 에서 한 지표의 값을 받아 온다."""

    source = "ECOS"

    def __init__(
        self,
        http: RetryingHttp | None = None,
        api_key: Callable[[], str] | None = None,
        page_size: int = 1000,
    ) -> None:
        self.http = http or RetryingHttp(self.source)
        self._api_key = api_key or (lambda: get_settings().ecos_api_key)
        self.page_size = page_size

    @property
    def enabled(self) -> bool:
        return bool(self._api_key().strip())

    def fetch(self, series: Series, start: date, end: date) -> list[Point]:
        assert series.ecos, series.id
        stat, cycle, item = series.ecos
        fmt = "%Y%m%d" if cycle == "D" else "%Y%m"
        key = self._api_key().strip()
        points: dict[date, float] = {}
        first = 1
        while True:
            last = first + self.page_size - 1
            url = (
                f"{ECOS_BASE}/StatisticSearch/{key}/json/kr/{first}/{last}/"
                f"{stat}/{cycle}/{start.strftime(fmt)}/{end.strftime(fmt)}/{item}"
            )
            _, data = self.http.get_json(url)
            if "RESULT" in data:
                code = str(data["RESULT"].get("CODE", ""))
                if code == "INFO-200":  # 해당하는 데이터가 없습니다
                    break
                message = str(data["RESULT"].get("MESSAGE", "")).strip()
                raise SourceError(f"ECOS {code}: {message}")
            body = data.get("StatisticSearch")
            if not isinstance(body, dict):
                raise SourceError("ECOS 응답 형식이 예상과 다릅니다")
            for row in body.get("row", []):
                raw = row.get("DATA_VALUE")
                if raw in (None, ""):
                    continue
                try:
                    points[self._parse_time(str(row["TIME"]))] = float(raw)
                except (KeyError, ValueError) as exc:
                    raise SourceError(f"ECOS 값 형식이 예상과 다릅니다: {raw!r}") from exc
            if last >= int(body.get("list_total_count", 0)):
                break
            first = last + 1
        return [Point(d, v) for d, v in sorted(points.items())]

    @staticmethod
    def _parse_time(text: str) -> date:
        if len(text) == 8:
            return datetime.strptime(text, "%Y%m%d").date()
        if len(text) == 6:
            return datetime.strptime(text, "%Y%m").date()
        raise ValueError(text)


class FredClient:
    """미 세인트루이스 연준 FRED API 에서 한 지표의 값을 받아 온다."""

    source = "FRED"

    def __init__(
        self, http: RetryingHttp | None = None, api_key: Callable[[], str] | None = None
    ) -> None:
        self.http = http or RetryingHttp(self.source)
        self._api_key = api_key or (lambda: get_settings().fred_api_key)

    @property
    def enabled(self) -> bool:
        return bool(self._api_key().strip())

    def fetch(self, series: Series, start: date, end: date) -> list[Point]:
        assert series.fred, series.id
        params = {
            "series_id": series.fred,
            "api_key": self._api_key().strip(),
            "file_type": "json",
            "observation_start": start.isoformat(),
            "observation_end": end.isoformat(),
        }
        status_code, data = self.http.get_json(FRED_OBSERVATIONS, params)
        if status_code != 200 or "error_message" in data:
            message = str(data.get("error_message", "")).strip() or f"HTTP {status_code}"
            raise SourceError(f"FRED {series.fred}: {message}")
        observations = data.get("observations")
        if not isinstance(observations, list):
            raise SourceError("FRED 응답 형식이 예상과 다릅니다")
        points: dict[date, float] = {}
        for obs in observations:
            raw = obs.get("value")
            if raw in (None, "", "."):  # "." 은 휴일 등 결측
                continue
            try:
                points[date.fromisoformat(obs["date"])] = float(raw)
            except (KeyError, ValueError) as exc:
                raise SourceError(f"FRED 값 형식이 예상과 다릅니다: {raw!r}") from exc
        return [Point(d, v) for d, v in sorted(points.items())]
