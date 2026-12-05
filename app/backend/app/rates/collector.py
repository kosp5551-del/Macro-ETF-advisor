"""출처에서 값을 받아 저장하는 갱신 한 바퀴."""

from collections.abc import Callable
from datetime import date, timedelta
from pathlib import Path
from typing import Protocol

from app.core import notify as core_notify
from app.core.logging import get_logger
from app.rates import catalog
from app.rates.calc import PolicyChangeDetector
from app.rates.catalog import Point, Series
from app.rates.client import EcosClient, FredClient, SourceError
from app.rates.repository import RatesRepository
from app.rates.views import RefreshReport

log = get_logger(__name__)


class SourceClient(Protocol):
    """ECOS · FRED 클라이언트가 공통으로 갖는 모양."""

    source: str

    @property
    def enabled(self) -> bool: ...

    def fetch(self, series: Series, start: date, end: date) -> list[Point]: ...


class RatesCollector:
    """키가 있는 출처의 지표를 받아 저장한다. 한 지표가 실패해도 나머지는 계속한다.

    저장된 값이 없는 지표는 5년치를, 있는 지표는 마지막 기준일 직전부터(정정 반영) 받는다.
    정책금리가 바뀌었으면 core.notify 로 알린다.
    """

    BACKFILL_DAYS = 5 * 366 + 35  # 5년 + 5Y 화면의 첫 구간이 비지 않을 여유
    OVERLAP_DAYS = 10  # 증분 갱신 때 다시 받아 정정을 반영하는 기간
    # 한 출처가 연달아 이만큼 실패하고 성공이 없으면 그 출처의 나머지 지표는 건너뛴다.
    GIVE_UP_AFTER = 2

    def __init__(
        self,
        clients: list[SourceClient] | None = None,
        repository: RatesRepository | None = None,
        detector: PolicyChangeDetector | None = None,
        notify: Callable[[str, str | Path | None], None] | None = None,
        backfill_days: int | None = None,
    ) -> None:
        self.clients: dict[str, SourceClient] = {
            c.source: c for c in (clients or [EcosClient(), FredClient()])
        }
        self.repository = repository or RatesRepository()
        self.detector = detector or PolicyChangeDetector()
        self._notify = notify or core_notify.notify
        self.backfill_days = backfill_days or self.BACKFILL_DAYS

    def enabled_series(self) -> list[Series]:
        return [s for s in catalog.SERIES if self.clients[s.source].enabled]

    def run(self, today: date, trigger: str) -> RefreshReport:
        ok: dict[str, int] = {}
        errors: dict[str, str] = {}
        failures: dict[str, int] = {}
        succeeded: set[str] = set()
        for series in self.enabled_series():
            source = series.source
            dead = failures.get(source, 0) >= self.GIVE_UP_AFTER and source not in succeeded
            try:
                if dead:
                    # 출처가 통째로 죽었으면(키 오류, 네트워크) 지표마다 재시도하며 기다리지 않는다.
                    raise SourceError(self._last_error(errors, source))
                ok[series.id] = self._sync(series, today)
                succeeded.add(source)
                failures[source] = 0
            except SourceError as exc:
                errors[series.id] = str(exc)
            except Exception:
                log.exception("금리 수집 중 예상하지 못한 오류: %s", series.id)
                errors[series.id] = "내부 오류 (logs/app.log 참고)"
            if series.id in errors:
                failures[source] = failures.get(source, 0) + 1
                self.repository.record_failure(series.id, errors[series.id])
        log.info(
            "금리 갱신(%s): 성공 %d개, 실패 %d개, 새 기준일 %d건",
            trigger, len(ok), len(errors), sum(ok.values()),
        )  # fmt: skip
        return RefreshReport(ran=True, trigger=trigger, ok=ok, errors=errors)

    @staticmethod
    def _last_error(errors: dict[str, str], source: str) -> str:
        own = [e for sid, e in errors.items() if catalog.SERIES_BY_ID[sid].source == source]
        return own[-1]

    def _sync(self, series: Series, today: date) -> int:
        latest = self.repository.latest(series.id)
        start = (
            latest.date - timedelta(days=self.OVERLAP_DAYS)
            if latest
            else today - timedelta(days=self.backfill_days)
        )
        points = self.clients[series.source].fetch(series, start, today)
        added = self.repository.save(series, points, start)
        # 처음 채울 때(latest 없음)는 과거 변경을 알리지 않는다.
        if latest and self.detector.is_policy(series):
            fed_lower = lambda day: self.repository.value_on("US_FF_LOWER", day)  # noqa: E731
            for text in self.detector.messages(series, latest, points, fed_lower):
                self._notify(text, None)
        return added
