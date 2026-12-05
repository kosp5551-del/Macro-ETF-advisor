"""portfolio 모듈의 창구: 백테스트, 국면, 비중 제안 기록을 조립해 화면에 넘긴다.

규칙: app.core 만 import 한다. 다른 모듈(news/rates 등)을 직접 import 하지 않는다.
"""

import threading
from collections.abc import Callable
from dataclasses import dataclass
from datetime import date, datetime
from typing import Any, ClassVar
from zoneinfo import ZoneInfo

import numpy as np
import pandas as pd

from app.core.config import ROOT, get_settings
from app.core.module import ModuleService
from app.portfolio import rules, signals
from app.portfolio.analysis import BacktestAnalyzer, BacktestOutput
from app.portfolio.daily import DailyIndicator, DailyIndicatorCalculator
from app.portfolio.dataset import DatasetMissing, DatasetStore
from app.portfolio.demo import DemoBaseline, DemoRunner
from app.portfolio.demo_cases import CASES
from app.portfolio.demo_schemas import (
    MAX_TITLES,
    DemoCaseView,
    DemoRequest,
    DemoResult,
    DemoSetup,
)
from app.portfolio.records import ProposalRecordStore
from app.portfolio.schemas import BacktestView, DayRange, ProposalView, RegimeView
from app.portfolio.strategies import equal_weight
from app.portfolio.views import BacktestPresenter, ProposalPresenter, RegimePresenter


def seoul_today() -> date:
    return datetime.now(ZoneInfo("Asia/Seoul")).date()


class RecordNotFound(LookupError):
    """요청한 날짜의 제안 기록이 없다."""


class DemoBusy(RuntimeError):
    """다른 데모가 실행 중이다."""


@dataclass(frozen=True)
class Computed:
    """한 번 계산해 두고 다시 쓰는 결과."""

    output: BacktestOutput
    holdout: pd.DataFrame


class PortfolioService(ModuleService):
    """백테스트 결과와 제안 기록을 화면에 제공한다. 주문 기능은 없다."""

    name: ClassVar[str] = "portfolio"
    features: ClassVar[dict[str, list[str]]] = {}

    def __init__(
        self,
        analyzer: BacktestAnalyzer | None = None,
        records: ProposalRecordStore | None = None,
        demo_runner: DemoRunner | None = None,
        today: Callable[[], date] = seoul_today,
    ) -> None:
        self._today = today
        self.analyzer = analyzer or BacktestAnalyzer(DatasetStore())
        self.daily = DailyIndicatorCalculator(self.analyzer.store)
        self._records = records
        self.backtest_presenter = BacktestPresenter()
        self.regime_presenter = RegimePresenter()
        self.proposal_presenter = ProposalPresenter()
        self.demo_runner = demo_runner or DemoRunner()
        self.demo_lock = threading.Lock()  # Claude 를 한 번에 하나만 부른다
        self._lock = threading.Lock()
        self._computed: Computed | None = None

    @property
    def records(self) -> ProposalRecordStore:
        if self._records is not None:
            return self._records
        # 상대 경로는 저장소 루트 기준으로 푼다
        return ProposalRecordStore((ROOT / get_settings().macro_etf_dir).resolve())

    def status(self) -> dict[str, Any]:
        return super().status() | {"implemented": True, "records": self.records.available()}

    def backtest(self) -> BacktestView:
        done = self._compute()
        return self.backtest_presenter.backtest(done.output, done.holdout)

    def days(self) -> DayRange:
        """고를 수 있는 날짜: 첫 기록부터 오늘까지."""
        log = self._log()
        recorded = list(log["date"])
        backfilled = list(log.loc[log["mode"] == "backfill", "date"])
        return DayRange(
            first=recorded[0], latest=recorded[-1], recorded=recorded, backfilled=backfilled
        )

    def regime(self, day: date | None = None) -> RegimeView:
        """하루의 국면. 기록이 없는 날은 그날까지 발표된 지표로 계산한다."""
        history = self._compute().output.regimes
        if day is None and self.records.log().empty:
            return self.regime_presenter.regime(history, "", None)
        row = self._row(self._log(), day)
        target = day.isoformat() if day else row["date"]
        if row["date"] == target:
            rec = self.records.analysis(target) or {}
            current = self.regime_presenter.recorded(row, rec)
        else:
            found = self._daily(target)
            current = self.regime_presenter.calculated(target, found) if found else None
        return self.regime_presenter.regime(history, target, current)

    def proposal(self, day: date | None = None) -> ProposalView:
        """하루치 제안. 기록이 없는 날은 직전 제안 비중을 유지한 것으로 보여준다."""
        log = self._log()
        row = self._row(log, day)
        if day is not None and row["date"] != day.isoformat():
            return self.proposal_presenter.held(log, row, day.isoformat())
        return self.proposal_presenter.proposal(log, row, self.records.analysis(row["date"]))

    def _log(self) -> pd.DataFrame:
        log = self.records.log()
        if log.empty:
            raise RecordNotFound("제안 기록이 없습니다. MACRO_ETF_DIR 설정을 확인하세요.")
        return log

    def _row(self, log: pd.DataFrame, day: date | None) -> pd.Series:
        """그날까지의 가장 최근 기록. 나중의 기록은 쓰지 않는다. day 가 없으면 마지막 기록."""
        if day is None:
            return log.iloc[-1]
        first = log.iloc[0]["date"]
        if not first <= day.isoformat() <= self._today().isoformat():
            raise RecordNotFound(f"{first}부터 오늘까지의 날짜만 볼 수 있습니다.")
        return log[log["date"] <= day.isoformat()].iloc[-1]

    def _daily(self, day: str) -> DailyIndicator | None:
        """그날까지 발표된 지표로 계산한 국면. 저장된 지표가 없으면 None."""
        history = self._compute().output.regimes
        try:
            return self.daily.calculate(day, history)
        except DatasetMissing:
            return None

    def demo_setup(self) -> DemoSetup:
        return DemoSetup(
            cases=[
                DemoCaseView(id=c.id, name=c.name, purpose=c.purpose, titles=list(c.titles))
                for c in CASES
            ],
            max_titles=MAX_TITLES,
            min_articles=rules.NEWS_MIN_ARTICLES,
            threshold=rules.NEWS_THRESHOLD,
        )

    def demo(self, request: DemoRequest) -> DemoResult:
        """입력한 기사로 한 번 실행한다. 제안 기록은 읽기만 하고 결과는 저장하지 않는다."""
        if not self.demo_lock.acquire(blocking=False):
            raise DemoBusy("다른 데모가 실행 중입니다. 끝난 뒤 다시 실행하세요.")
        try:
            base = self._demo_baseline(request.start, request.day)
            return self.demo_runner.run(request.titles, base)
        finally:
            self.demo_lock.release()

    def _demo_baseline(self, start: str, day: date | None) -> DemoBaseline:
        """고른 날까지의 기록과 지표에서 출발한다. 나중의 기록은 쓰지 않는다.

        기록이 하나도 없으면 저장된 마지막 월말 국면과 동일비중을 쓴다.
        """
        log = self.records.log()
        row = None if log.empty else self._row(log, day)
        indicator, asof = self._demo_indicator(row, day)
        if row is None or start == "equal":
            weights = equal_weight(len(rules.TICKERS))
            return DemoBaseline(indicator, asof, weights, "동일비중 (각 10%)")
        weights = np.array([float(row[f"proposed_{t}"]) for t in rules.TICKERS])
        label = f"{row['date']} 제안 비중"
        return DemoBaseline(indicator, asof, weights / weights.sum(), label)

    def _demo_indicator(
        self, row: pd.Series | None, day: date | None
    ) -> tuple[signals.IndicatorState, str]:
        """지표 국면과 기준일. 그날의 기록, 그날 계산한 값, 직전 기록, 마지막 월말 순서로 찾는다."""
        target = day.isoformat() if day else None
        if row is not None and target not in (None, row["date"]):
            calculated = self._daily(target)
            if calculated is not None:
                return calculated.state, target
        rec = (self.records.analysis(row["date"]) or {}) if row is not None else {}
        found, asof = rec.get("indicator"), rec.get("date", "")
        if found is None:
            regimes = self._compute().output.regimes
            found, asof = regimes.iloc[-1], f"{regimes.index[-1]:%Y-%m-%d}"
        state = signals.IndicatorState(
            regime=str(found["regime"]),
            growth_up=bool(found["growth_up"]),
            inflation_up=bool(found["inflation_up"]),
        )
        return state, asof

    def _compute(self) -> Computed:
        """스냅샷이 고정돼 있으므로 앱을 켠 뒤 한 번만 계산한다."""
        with self._lock:
            if self._computed is None:
                ctx = self.analyzer.context()
                self._computed = Computed(self.analyzer.run(ctx), self.analyzer.holdout(ctx))
            return self._computed
