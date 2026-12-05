"""rates 테스트 공통: 실제 ECOS/FRED 를 부르지 않는다.

FakeSources 는 httpx 전송 계층 자리에 끼우는 가짜 출처다.
응답 모양은 실제 응답(2026-11-26)에서 땄다.
서비스는 생성자에 가짜 전송·시계·알림을 넣어 조립한다 (CLAUDE.md 코딩 규칙).
"""

from datetime import date, datetime, timedelta

import httpx
import pytest

from app.core import config
from app.rates import catalog
from app.rates.client import EcosClient, FredClient, RetryingHttp
from app.rates.collector import RatesCollector
from app.rates.repository import RatesRepository
from app.rates.service import KST, RatesService

TODAY = date(2026, 11, 26)  # 목요일
NOW = datetime(2026, 11, 26, 16, 0, tzinfo=KST)
SHORT_BACKFILL_DAYS = 500


def business_days(start: date, end: date) -> list[date]:
    days = []
    day = start
    while day <= end:
        if day.weekday() < 5:
            days.append(day)
        day += timedelta(days=1)
    return days


class FakeSources:
    """ECOS · FRED 를 흉내 내는 httpx 전송 계층."""

    def __init__(self) -> None:
        self.data: dict[str, dict[date, float | None]] = {}
        self.requests: list[httpx.Request] = []
        self.fail: dict[str, object] = {}  # 출처 -> HTTP 상태 코드 | 예외 | ECOS RESULT dict

    def set(self, series_id: str, points: dict[date, float | None]) -> None:
        self.data.setdefault(series_id, {}).update(points)

    def fill(self, start: date, end: date = TODAY) -> None:
        """모든 지표에 평일마다 값을 채운다. 값은 지표마다 다르고 날짜에 따라 조금씩 변한다."""
        for n, s in enumerate(catalog.SERIES):
            if s.frequency == "M":
                days = sorted({d.replace(day=1) for d in business_days(start, end)})
            else:
                days = business_days(start, end)
            base = 1300.0 if s.unit == "원" else 2.0 + n * 0.1
            self.set(s.id, {d: round(base + i * 0.001, 3) for i, d in enumerate(days)})

    def count(self, source: str) -> int:
        host = "ecos.bok.or.kr" if source == "ECOS" else "api.stlouisfed.org"
        return sum(1 for r in self.requests if r.url.host == host)

    def __call__(self, request: httpx.Request) -> httpx.Response:
        self.requests.append(request)
        source = "ECOS" if request.url.host == "ecos.bok.or.kr" else "FRED"
        failure = self.fail.get(source)
        if isinstance(failure, Exception):
            raise failure
        if isinstance(failure, int):
            return httpx.Response(failure, text="upstream error")
        if isinstance(failure, dict):
            return httpx.Response(200, json=failure)
        return self.ecos(request) if source == "ECOS" else self.fred(request)

    def ecos(self, request: httpx.Request) -> httpx.Response:
        parts = request.url.path.strip("/").split("/")
        # api/StatisticSearch/{key}/json/kr/{first}/{last}/{stat}/{cycle}/{start}/{end}/{item}
        first, last, stat, cycle, start, end, item = parts[5:12]
        series = next(s for s in catalog.SERIES if s.ecos == (stat, cycle, item))
        fmt = "%Y%m%d" if cycle == "D" else "%Y%m"
        lo = datetime.strptime(start, fmt).date()
        hi = datetime.strptime(end, fmt).date()
        rows = [
            {
                "STAT_CODE": stat,
                "ITEM_CODE1": item,
                "ITEM_NAME1": series.label,
                "UNIT_NAME": "연%",
                "TIME": d.strftime(fmt),
                "DATA_VALUE": f"{v:g}",
            }
            for d, v in sorted(self.data.get(series.id, {}).items())
            if lo <= d <= hi and v is not None
        ]
        page = rows[int(first) - 1 : int(last)]
        if not page:
            body = {"RESULT": {"CODE": "INFO-200", "MESSAGE": "해당하는 데이터가 없습니다."}}
            return httpx.Response(200, json=body)
        return httpx.Response(
            200, json={"StatisticSearch": {"list_total_count": len(rows), "row": page}}
        )

    def fred(self, request: httpx.Request) -> httpx.Response:
        params = request.url.params
        if not params.get("api_key"):
            return httpx.Response(
                400,
                json={
                    "error_code": 400,
                    "error_message": "Bad Request.  Variable api_key is not set.",
                },
            )
        series = next(s for s in catalog.SERIES if s.fred == params["series_id"])
        lo = date.fromisoformat(params["observation_start"])
        hi = date.fromisoformat(params["observation_end"])
        if series.frequency == "M":
            # 실제 FRED 처럼 시작일이 속한 달의 1일 값부터 준다 (2026-11-26 실제 응답).
            lo = lo.replace(day=1)
        observations = [
            {"date": d.isoformat(), "value": "." if v is None else f"{v:g}"}
            for d, v in sorted(self.data.get(series.id, {}).items())
            if lo <= d <= hi
        ]
        return httpx.Response(200, json={"observations": observations})


class Clock:
    """바꿔 끼울 수 있는 시계."""

    def __init__(self, now: datetime = NOW) -> None:
        self.now = now

    def __call__(self) -> datetime:
        return self.now


def make_http(source: str, fake: FakeSources) -> RetryingHttp:
    return RetryingHttp(source, transport=httpx.MockTransport(fake), sleep=lambda _s: None)


def make_service(
    fake: FakeSources,
    *,
    notified: list[str] | None = None,
    clock: Clock | None = None,
    backfill_days: int = SHORT_BACKFILL_DAYS,
    ecos_page_size: int = 1000,
) -> RatesService:
    repository = RatesRepository()
    collector = RatesCollector(
        clients=[
            EcosClient(make_http("ECOS", fake), page_size=ecos_page_size),
            FredClient(make_http("FRED", fake)),
        ],
        repository=repository,
        notify=(lambda text, _file: notified.append(text)) if notified is not None else None,
        backfill_days=backfill_days,
    )
    return RatesService(collector=collector, repository=repository, clock=clock or Clock())


@pytest.fixture
def fake() -> FakeSources:
    return FakeSources()


@pytest.fixture
def keys():
    """ECOS · FRED 키가 둘 다 있는 설정."""
    config.set_settings(
        config.get_settings().model_copy(
            update={"ecos_api_key": "ECOS-SECRET", "fred_api_key": "FRED-SECRET"}
        )
    )


@pytest.fixture
def notified() -> list[str]:
    return []


@pytest.fixture
def svc(fake, notified) -> RatesService:
    return make_service(fake, notified=notified)


@pytest.fixture
def start() -> date:
    """가짜 출처에 값을 채우기 시작하는 날 (처음 채우는 기간과 같다)."""
    return TODAY - timedelta(days=SHORT_BACKFILL_DAYS)
