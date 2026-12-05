"""하루의 지표 국면 계산. 저장된 발표 당시 값만 쓴다."""

import pytest

from app.portfolio.analysis import BacktestAnalyzer
from app.portfolio.daily import DailyIndicatorCalculator
from app.portfolio.dataset import DatasetMissing, DatasetStore


@pytest.fixture(scope="module")
def history():
    analyzer = BacktestAnalyzer(DatasetStore())
    return analyzer.run(analyzer.context()).regimes


@pytest.mark.parametrize("day", [f"2026-11-{d}" for d in range(25, 31)] + ["2026-12-01"])
def test_every_day_since_the_first_record_can_be_calculated(history, day):
    result = DailyIndicatorCalculator(DatasetStore()).calculate(day, history)
    # 기록이 있는 11/25, 27, 30, 12/1 의 일일 기록도 "회복"이고 지표 표도 같다
    assert result.state.regime == "회복"
    assert (result.state.growth_up, result.state.inflation_up) == (True, False)
    assert result.votes == {"INDPRO": 0, "PAYEMS": 1, "UNRATE": 0, "CPIAUCSL": 0}
    assert result.last_observation == "2026-10"


def test_day_without_saved_values_is_not_guessed(history):
    with pytest.raises(DatasetMissing):
        DailyIndicatorCalculator(DatasetStore()).calculate("2027-01-04", history)
