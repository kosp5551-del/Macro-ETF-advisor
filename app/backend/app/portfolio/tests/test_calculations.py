"""계산 규칙 테스트 (Macro-ETF 의 tests/test_core.py 를 옮김)."""

import numpy as np
import pandas as pd
import pytest

from app.portfolio import backtest as bt
from app.portfolio import regime
from app.portfolio import rules as c
from app.portfolio import strategies as st


def _returns(n_days=60, n_assets=3, seed=0):
    rng = np.random.default_rng(seed)
    idx = pd.bdate_range("2020-01-01", periods=n_days)
    return pd.DataFrame(
        rng.normal(0, 0.01, (n_days, n_assets)), index=idx, columns=list("ABC")[:n_assets]
    )


def test_cap_weights_respects_cap_and_sum():
    w = st.cap_weights(np.array([10, 1, 1, 1, 1, 1, 1, 1, 1, 1.0]))
    assert w.sum() == pytest.approx(1.0)
    assert w.max() <= c.MAX_WEIGHT + 1e-12
    # 상한에 걸리지 않은 자산끼리는 원래 비율을 유지한다
    assert w[1] == pytest.approx(w[2])


def test_step_toward_limits_move_and_keeps_sum():
    cur = np.full(10, 0.1)
    for regime_name, target in c.REGIME_TARGETS.items():
        tgt = np.array(target) / 100
        assert tgt.sum() == pytest.approx(1.0), regime_name
        assert tgt.max() <= c.MAX_WEIGHT
        new = st.step_toward(cur, tgt)
        assert new.sum() == pytest.approx(1.0)
        assert np.abs(new - cur).max() <= c.MAX_STEP + 1e-12
        assert (new >= 0).all()


def test_step_toward_converges_to_target():
    w = np.full(10, 0.1)
    tgt = np.array(c.REGIME_TARGETS["침체"]) / 100
    for _ in range(50):
        w = st.step_toward(w, tgt)
    assert np.allclose(w, tgt, atol=1e-6)


def test_mean_variance_prefers_high_return_low_risk():
    rng = np.random.default_rng(1)
    n = 200
    good = rng.normal(0.004, 0.01, n)
    bad = rng.normal(-0.002, 0.03, n)
    df = pd.DataFrame({t: rng.normal(0.0, 0.02, n) for t in "ABCDEFGH"})
    df["good"], df["bad"] = good, bad
    w = pd.Series(st.mean_variance(df), index=df.columns)
    assert w.sum() == pytest.approx(1.0)
    assert w["good"] == pytest.approx(c.MAX_WEIGHT, abs=1e-6)
    assert w["bad"] == pytest.approx(0.0, abs=1e-6)


def test_simulate_uses_no_same_day_or_next_day_information():
    """판단일 d의 비중은 d+2 거래일 수익률부터 적용돼야 한다."""
    r = _returns()
    r.iloc[:, :] = 0.0
    d = r.index[10]
    targets = pd.DataFrame([[1.0, 0.0, 0.0]], index=[d], columns=r.columns)
    for offset, expected in [(0, 0.0), (1, 0.0), (2, 0.5)]:
        rr = r.copy()
        rr.iloc[10 + offset, 0] = 0.5
        res = bt.simulate(rr, targets, cost_rate=0.0)
        assert res["value"].iloc[-1] - 1 == pytest.approx(expected), offset


def test_simulate_matches_hand_calculation_with_cost():
    idx = pd.bdate_range("2020-01-01", periods=4)
    r = pd.DataFrame({"A": [0, 0, 0.10, 0.0], "B": [0, 0, -0.10, 0.0]}, index=idx)
    targets = pd.DataFrame({"A": [0.5, 0.5], "B": [0.5, 0.5]}, index=[idx[0], idx[1]])
    res = bt.simulate(r, targets, cost_rate=0.01)
    # 1일차 종가 매수(시작값 1) → 2일차: A +10%, B -10%
    # → 비중 0.55/0.45 → 0.5/0.5로 복귀(회전율 0.1)
    assert res["turnover"].iloc[1] == pytest.approx(0.10)
    assert res["value"].iloc[-1] == pytest.approx(1.0 * (1 - 0.10 * 0.01))


def test_metrics_on_known_path():
    idx = pd.bdate_range("2020-01-01", periods=5)
    value = pd.Series([1.0, 1.1, 0.88, 0.99, 1.2], index=idx)
    res = pd.DataFrame(
        {"value": value, "ret": value.pct_change().fillna(0), "turnover": 0.0, "cost": 0.0}
    )
    m = bt.metrics(res, pd.Series(0.0, index=idx))
    assert m["최대낙폭"] == pytest.approx(0.88 / 1.1 - 1)
    years = (idx[-1] - idx[0]).days / 365.25
    assert m["연수익률"] == pytest.approx(1.2 ** (1 / years) - 1)


def _series(values, end="2020-12-01"):
    idx = pd.date_range(end=end, periods=len(values), freq="MS")
    return pd.Series(values, index=idx, dtype=float)


def _raw(rows):
    """rows: [(INDPRO, PAYEMS, UNRATE, CPI)] 방향값 → apply_rule 입력."""
    idx = pd.date_range("2020-01-31", periods=len(rows), freq="ME")
    return pd.DataFrame(rows, index=idx, columns=regime.INDICATORS)


def test_apply_rule_without_deadband_matches_majority_vote():
    # 4번째 달: 실업률 방향이 정확히 0 → 최초 규칙처럼 '상승 아님'으로 센다
    raw = _raw([(1, 1, -1, 1), (1, -1, -1, 1), (-1, -1, 1, -1), (1, -1, 0.0, -1), (1, 1, 1, 0.0)])
    out = regime.apply_rule(raw, None, confirm=1)
    assert list(out["regime"]) == ["확장", "둔화", "침체", "침체", "회복"]


def test_deadband_ignores_small_signals_and_holds_previous_state():
    th = pd.Series(0.5, index=regime.INDICATORS)
    # 2번째 달: 성장 표가 +0(작음), -0.1(작음), -0.1(작음) → 0표 → 직전 '성장 상승' 유지
    raw = _raw([(1, 1, 1, 1), (0.1, -0.1, -0.1, 0.2), (-1, -1, 0.1, -1)])
    out = regime.apply_rule(raw, th, confirm=1)
    assert list(out["regime"]) == ["확장", "확장", "침체"]
    assert list(out["v_INDPRO"]) == [1, 0, -1]


def test_confirm_delays_switch_and_filters_one_month_flips():
    up, down = (1, 1, 1, -1), (-1, -1, -1, -1)  # 회복, 침체
    raw = _raw([up, down, up, down, down, down])
    out = regime.apply_rule(raw, None, confirm=2)
    assert list(out["signal"]) == ["회복", "침체", "회복", "침체", "침체", "침체"]
    assert list(out["regime"]) == ["회복", "회복", "회복", "회복", "침체", "침체"]


def test_deadband_thresholds_use_design_period_only():
    raw = _raw([(1, 1, 1, 1)] * 3 + [(100, 100, 100, 100)] * 3)
    th = regime.deadband_thresholds(raw, 25, raw.index[3])
    assert (th == 1).all()


def test_classify_four_quadrants():
    n = 36
    accel = [100 * 1.001**i * (1 + 0.0005 * max(0, i - 24)) ** max(0, i - 24) for i in range(n)]
    decel = [100 * 1.01 ** min(i, 24) * 1.001 ** max(0, i - 24) for i in range(n)]
    un_down = [6.0] * 24 + [6.0 - 0.1 * i for i in range(1, 13)]
    un_up = [4.0] * 24 + [4.0 + 0.1 * i for i in range(1, 13)]
    up = {"INDPRO": _series(accel), "PAYEMS": _series(accel), "UNRATE": _series(un_down)}
    down = {"INDPRO": _series(decel), "PAYEMS": _series(decel), "UNRATE": _series(un_up)}
    assert regime.classify(up, _series(decel))["regime"] == "회복"
    assert regime.classify(up, _series(accel))["regime"] == "확장"
    assert regime.classify(down, _series(accel))["regime"] == "둔화"
    assert regime.classify(down, _series(decel))["regime"] == "침체"
