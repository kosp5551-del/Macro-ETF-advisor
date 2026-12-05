"""하루의 지표 국면을 그날까지 발표된 값으로 계산한다 (Macro-ETF signals.indicator_regime).

일일 실행이 없던 날을 보여줄 때만 쓴다. 당시에 남긴 기록이 아니라 나중에 계산한 값이다.
"""

from dataclasses import dataclass

import pandas as pd

from app.portfolio import regime, rules
from app.portfolio.dataset import DatasetStore
from app.portfolio.signals import IndicatorState

MONTHS = 25  # 확인 기간과 직전 판단을 이어 가려고 최근 월말부터 계산한다


@dataclass(frozen=True)
class DailyIndicator:
    """하루의 지표 국면과 그 근거."""

    state: IndicatorState
    directions: dict[str, float]
    votes: dict[str, int]
    last_observation: str


class DailyIndicatorCalculator:
    """저장된 발표 당시 값으로 하루의 국면을 계산한다. 값이 없으면 DatasetMissing 을 낸다."""

    def __init__(self, store: DatasetStore) -> None:
        self.store = store

    def calculate(self, day: str, history: pd.DataFrame) -> DailyIndicator:
        """history 는 백테스트의 월말 국면 이력이다. 불감대는 그중 설계 기간만으로 정한다."""
        asof = pd.Timestamp(day)
        month_ends = pd.date_range(end=asof, periods=MONTHS, freq="BME")
        dates = pd.DatetimeIndex([d for d in month_ends if d < asof] + [asof])
        rule = rules.REGIME_RULE
        raw = regime.raw_directions(dates, self.store.vintage, rule["short"], rule["long"])
        last = regime.apply_rule(raw, self._thresholds(history), rule["confirm"]).iloc[-1]
        return DailyIndicator(
            state=IndicatorState(
                regime=str(last["regime"]),
                growth_up=bool(last["growth_up"]),
                inflation_up=bool(last["inflation_up"]),
            ),
            directions={n: round(float(last[f"d_{n}"]), 3) for n in regime.INDICATORS},
            votes={n: int(last[f"v_{n}"]) for n in regime.INDICATORS},
            last_observation=f"{pd.Timestamp(last['last_obs']):%Y-%m}",
        )

    @staticmethod
    def _thresholds(history: pd.DataFrame) -> pd.Series | None:
        if not rules.REGIME_RULE["deadband"]:
            return None
        raw = history[[f"d_{n}" for n in regime.INDICATORS]]
        raw = raw.rename(columns={f"d_{n}": n for n in regime.INDICATORS})
        split = pd.Timestamp(rules.SPLIT_DATE)
        return regime.deadband_thresholds(raw, rules.DEADBAND_PCT, split)
