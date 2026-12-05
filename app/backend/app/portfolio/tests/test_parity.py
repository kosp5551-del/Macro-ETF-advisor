"""옮긴 계산이 Macro-ETF 원본 결과(golden/)와 같은지 확인한다. 저장된 데이터만 쓴다."""

from pathlib import Path

import pandas as pd
import pytest

from app.portfolio.analysis import MEAN_VARIANCE, REGIME, RISK_PARITY, BacktestAnalyzer
from app.portfolio.dataset import DatasetStore

GOLDEN = Path(__file__).parent / "golden"
TOLERANCE = 1e-6


def golden(name: str, **kwargs) -> pd.DataFrame:
    return pd.read_csv(GOLDEN / f"{name}.csv", index_col=0, encoding="utf-8-sig", **kwargs)


@pytest.fixture(scope="module")
def analyzer():
    return BacktestAnalyzer(DatasetStore())


@pytest.fixture(scope="module")
def ctx(analyzer):
    return analyzer.context()


@pytest.fixture(scope="module")
def out(analyzer, ctx):
    return analyzer.run(ctx)


@pytest.mark.parametrize(
    ("period", "name"),
    [
        ("전체", "metrics_all"),
        ("설계 기간", "metrics_design"),
        ("검증 기간", "metrics_validation"),
    ],
)
def test_metrics_match_original(out, period, name):
    expected = golden(name)
    actual = out.metrics[period]
    assert list(actual.index) == list(expected.index)
    assert list(actual.columns) == list(expected.columns)
    assert abs(actual.to_numpy() - expected.to_numpy()).max() < TOLERANCE


def test_regime_history_matches_original(out):
    expected = golden("regimes", parse_dates=True)
    assert list(out.regimes.index) == list(expected.index)
    assert list(out.regimes["regime"]) == list(expected["regime"])
    assert list(out.regimes["signal"]) == list(expected["signal"])


@pytest.mark.parametrize(
    ("strategy", "name"),
    [
        (REGIME, "weights_regime"),
        (RISK_PARITY, "weights_risk_parity"),
        (MEAN_VARIANCE, "weights_mean_variance"),
    ],
)
def test_weights_match_original(out, strategy, name):
    expected = golden(name, parse_dates=True)
    actual = out.targets[strategy]
    assert list(actual.index) == list(expected.index)
    assert list(actual.columns) == list(expected.columns)
    assert abs(actual.to_numpy() - expected.to_numpy()).max() < TOLERANCE


def test_daily_curve_matches_original(out):
    expected = golden("curve", parse_dates=True)
    assert list(out.curve.index) == list(expected.index)
    difference = out.curve.to_numpy() - expected[out.curve.columns].to_numpy()
    assert abs(difference).max() < TOLERANCE


def test_holdout_matches_original(analyzer, ctx):
    actual = analyzer.holdout(ctx)
    expected = golden("holdout")
    for name, flag in (("최초 규칙", "최초규칙"), ("현재 규칙", "현재규칙")):
        row = expected[expected[flag]].iloc[0]
        assert actual.loc[name, "샤프지수"] == pytest.approx(row["샤프"], abs=TOLERANCE)
        assert actual.loc[name, "연수익률"] == pytest.approx(row["연수익률"], abs=TOLERANCE)
        assert actual.loc[name, "최대낙폭"] == pytest.approx(row["최대낙폭"], abs=TOLERANCE)
