"""rates 모듈의 비즈니스 로직. 한국·미국 금리 대시보드.

규칙: app.core 만 import 한다. 다른 모듈(news 등)을 직접 import 하지 않는다.

역할별 클래스 (RatesService 가 조립한다):
- client.EcosClient / FredClient : 외부 API 통신
- repository.RatesRepository     : DB 읽기·쓰기
- collector.RatesCollector       : 출처에서 받아 저장하는 갱신 한 바퀴
- calc.DashboardBuilder          : 저장된 값 -> 화면용 숫자 (순수 계산)
- calc.RefreshSchedule           : 정기 갱신 슬롯 판단 (순수 계산)
- calc.PolicyChangeDetector      : 기준금리 변경 알림 문장 (순수 계산)

조회(overview / series)는 DB 만 읽는다. 외부 호출이 실패해도 저장된 값은 계속 보인다.
"""

import threading
import time
from collections.abc import Callable
from dataclasses import asdict
from datetime import UTC, datetime, timedelta
from typing import Any
from zoneinfo import ZoneInfo

from app.core import scheduler
from app.core.config import get_settings
from app.core.module import ModuleService
from app.rates import catalog
from app.rates.calc import DashboardBuilder, RefreshSchedule, months_ago
from app.rates.collector import RatesCollector
from app.rates.repository import RatesRepository
from app.rates.views import (
    OverviewView,
    RefreshReport,
    RefreshStart,
    SeriesErrorView,
    SeriesLineView,
    SeriesView,
    SourceSyncView,
    SyncView,
)

KST = ZoneInfo("Asia/Seoul")


class RatesService(ModuleService):
    """금리 탭의 창구: 갱신을 언제 돌릴지 정하고, 저장된 값을 화면용으로 내준다."""

    name = "rates"
    features = {
        "한국 금리 (ECOS)": ["ecos_api_key"],
        "미국 금리 (FRED)": ["fred_api_key"],
    }

    TICK_MINUTES = 5  # 스케줄러가 tick() 을 부르는 간격
    BACKFILL_RETRY_MINUTES = 30  # 처음 채우기가 실패했을 때 다시 시도하기까지
    MANUAL_COOLDOWN_SECONDS = 30
    RANGES = {"1M": 1, "6M": 6, "1Y": 12, "5Y": 60}
    MAX_SERIES_PER_REQUEST = 6
    OVERVIEW_DAYS = 430  # 1년 전 곡선까지 계산하는 데 필요한 기간

    def __init__(
        self,
        collector: RatesCollector | None = None,
        repository: RatesRepository | None = None,
        builder: DashboardBuilder | None = None,
        schedule: RefreshSchedule | None = None,
        clock: Callable[[], datetime] | None = None,
    ) -> None:
        self.repository = repository or RatesRepository()
        self.collector = collector or RatesCollector(repository=self.repository)
        self.builder = builder or DashboardBuilder()
        self.schedule = schedule or RefreshSchedule()
        self._clock = clock or (lambda: datetime.now(KST))
        self._lock = threading.Lock()
        self._running = False
        self._last_finished: float | None = None

    # ── 갱신 ────────────────────────────────────────────

    def refresh(self, trigger: str = "manual") -> RefreshReport:
        """지금 바로 갱신한다 (끝날 때까지 기다린다)."""
        if not self.collector.enabled_series():
            return RefreshReport(ran=False, reason="no_keys")
        if not self._try_begin():
            return RefreshReport(ran=False, reason="busy")
        return self._run(trigger)

    def start_refresh(self) -> RefreshStart:
        """수동 새로고침: 백그라운드로 갱신을 시작하고 바로 돌아온다."""
        if not self.collector.enabled_series():
            return RefreshStart(
                False,
                "no_keys",
                ".env 에 ECOS_API_KEY 또는 FRED_API_KEY 가 없어 갱신할 수 없습니다.",
            )
        if self._running:
            return RefreshStart(False, "busy", "이미 갱신 중입니다.")
        if self._last_finished is not None:
            wait = self.MANUAL_COOLDOWN_SECONDS - (time.monotonic() - self._last_finished)
            if wait > 0:
                return RefreshStart(
                    False, "cooldown", f"방금 갱신했습니다. {int(wait) + 1}초 뒤에 다시 시도하세요."
                )
        if not self._try_begin():
            return RefreshStart(False, "busy", "이미 갱신 중입니다.")
        self._spawn(lambda: self._run("manual"), "rates-refresh")
        return RefreshStart(True, None, "갱신을 시작했습니다.")

    def tick(self) -> RefreshReport | None:
        """스케줄러가 몇 분마다 부른다. 비어 있으면 처음 채우고, 슬롯이 지났으면 증분 갱신한다."""
        if not self.collector.enabled_series():
            return None
        if self._needs_backfill():
            return self.refresh("initial")
        slot = self.schedule.due_slot(self._clock())
        if slot and self.repository.get_meta("last_schedule_slot") != slot:
            return self.refresh("schedule")
        return None

    def start_background(self) -> None:
        """앱이 뜰 때 한 번: 스케줄러에 등록하고 첫 확인을 바로 돌린다."""
        scheduler.add_interval_job(self.tick, job_id="rates.refresh", minutes=self.TICK_MINUTES)
        self._spawn(self.tick, "rates-first-tick")

    def _spawn(self, target: Callable[[], Any], name: str) -> None:
        threading.Thread(target=target, daemon=True, name=name).start()

    def _try_begin(self) -> bool:
        with self._lock:
            if self._running:
                return False
            self._running = True
            return True

    def _run(self, trigger: str) -> RefreshReport:
        """_try_begin 에 성공한 뒤에만 부른다."""
        try:
            now = self._clock()
            report = self.collector.run(now.date(), trigger)
            if report.ok:
                self.repository.set_meta("last_refresh_at", now.isoformat(timespec="seconds"))
            slot = self.schedule.due_slot(now)
            if slot:  # 어떤 갱신이든 이미 지난 슬롯의 몫을 한 것으로 본다
                self.repository.set_meta("last_schedule_slot", slot)
            return report
        finally:
            self._last_finished = time.monotonic()
            self._running = False

    def _needs_backfill(self) -> bool:
        """값이 하나도 없는 지표가 있고, 최근에 시도하지 않았으면 True."""
        counts = self.repository.counts()
        states = self.repository.states()
        cutoff = datetime.now(UTC).replace(tzinfo=None) - timedelta(
            minutes=self.BACKFILL_RETRY_MINUTES
        )
        for series in self.collector.enabled_series():
            if counts.get(series.id):
                continue
            state = states.get(series.id)
            if state is None or state.last_attempt_at is None or state.last_attempt_at < cutoff:
                return True
        return False

    # ── 조회 ────────────────────────────────────────────

    def overview(self) -> OverviewView:
        """상단 카드 + 수익률 곡선 + 지표 목록."""
        today = self._clock().date()
        ids = list(catalog.DISPLAY_ORDER)
        data = self._points(ids, today - timedelta(days=self.OVERVIEW_DAYS))
        return OverviewView(
            today=today,
            cards=[self.builder.card(i, data[i], today) for i in ids],
            curves=self.builder.curves(data),
            indicators=[self.builder.indicator(i) for i in ids],
            inversion_labels=catalog.INVERSION_LABELS,
        )

    def series(self, ids: list[str], range_key: str) -> SeriesView:
        """선택한 지표의 시계열과 장단기 역전 구간. 입력이 잘못되면 ValueError."""
        unknown = [i for i in ids if not self.builder.is_known(i)]
        if unknown:
            raise ValueError(f"알 수 없는 지표: {', '.join(unknown)}")
        if range_key not in self.RANGES:
            raise ValueError(f"기간은 {', '.join(self.RANGES)} 중 하나여야 합니다")
        if not 1 <= len(ids) <= self.MAX_SERIES_PER_REQUEST:
            raise ValueError(f"지표는 1~{self.MAX_SERIES_PER_REQUEST}개를 고르세요")
        today = self._clock().date()
        start = months_ago(today, self.RANGES[range_key])
        spreads = catalog.INVERSION_SPREADS
        data = self._points(list(dict.fromkeys([*ids, *spreads.values()])), start)
        return SeriesView(
            range=range_key,
            start=start,
            end=today,
            series=[
                SeriesLineView(**vars(self.builder.indicator(i)), points=list(data[i])) for i in ids
            ],
            inversions={
                country: self.builder.inversions(data[spread])
                for country, spread in spreads.items()
            },
        )

    def _points(self, ids: list[str], start):
        stored = self.repository.load(
            self.builder.stored_ids(ids), start - timedelta(days=self.builder.LOOKBACK_DAYS)
        )
        return self.builder.resolve(ids, stored, start)

    def status(self) -> dict[str, Any]:
        """키 유무, 갱신 상태, 출처별 오류. 화면의 '키 없음' / '갱신 실패' 표시가 이것을 쓴다."""
        result = super().status()
        result["implemented"] = True
        result["sync"] = asdict(self._sync_view())
        return result

    def _sync_view(self) -> SyncView:
        settings = get_settings()
        states = self.repository.states()
        counts = self.repository.counts()
        sources = {}
        for source, field in catalog.SOURCE_KEY_FIELD.items():
            members = [s for s in catalog.SERIES if s.source == source]
            successes = [
                states[s.id].last_success_at
                for s in members
                if s.id in states and states[s.id].last_success_at
            ]
            sources[source] = SourceSyncView(
                label=catalog.SOURCE_LABEL[source],
                enabled=not settings.missing(field),
                missing=settings.missing(field),
                series_total=len(members),
                series_with_data=sum(1 for s in members if counts.get(s.id)),
                last_success_at=(
                    max(successes).replace(tzinfo=UTC).isoformat() if successes else None
                ),
                errors=[
                    SeriesErrorView(s.id, s.label, states[s.id].last_error or "")
                    for s in members
                    if s.id in states and states[s.id].last_error
                ],
            )
        return SyncView(
            refreshing=self._running,
            last_refresh_at=self.repository.get_meta("last_refresh_at"),
            has_data=bool(counts),
            schedule=self.schedule.text,
            sources=sources,
        )
