"""네 가지 비중 결정 규칙. 모두 판단일까지의 자료만 입력으로 받는다."""

import numpy as np
import pandas as pd
from scipy.optimize import minimize

from app.portfolio import rules as c


def cap_weights(w: np.ndarray, cap: float = c.MAX_WEIGHT) -> np.ndarray:
    """합계 1을 유지하면서 상한을 넘는 몫을 나머지 자산에 비례 배분한다."""
    w = np.asarray(w, dtype=float)
    w = w / w.sum()
    for _ in range(len(w)):
        over = w > cap + 1e-12
        if not over.any():
            break
        excess = (w[over] - cap).sum()
        w[over] = cap
        free = ~(w >= cap - 1e-12)
        w[free] += excess * w[free] / w[free].sum()
    return w


def equal_weight(n: int) -> np.ndarray:
    return np.full(n, 1.0 / n)


def inverse_vol(weekly: pd.DataFrame) -> np.ndarray:
    """리스크 패리티(단순형): 변동성의 역수에 비례."""
    vol = weekly.tail(c.VOL_WEEKS).std().to_numpy()
    return cap_weights(1.0 / vol)


def mean_variance(weekly: pd.DataFrame) -> np.ndarray:
    """기대수익 - (위험회피/2) x 분산 을 최대화. 공매도 없음, 자산당 상한 적용."""
    r = weekly.tail(c.MV_WEEKS)
    mu = r.mean().to_numpy() * 52
    cov = r.cov().to_numpy() * 52
    n = len(mu)

    def neg_utility(w):
        return -(w @ mu - 0.5 * c.RISK_AVERSION * w @ cov @ w)

    res = minimize(
        neg_utility,
        equal_weight(n),
        jac=lambda w: -(mu - c.RISK_AVERSION * cov @ w),
        bounds=[(0.0, c.MAX_WEIGHT)] * n,
        constraints=[{"type": "eq", "fun": lambda w: w.sum() - 1.0, "jac": lambda w: np.ones(n)}],
        method="SLSQP",
        options={"maxiter": 500, "ftol": 1e-12},
    )
    if not res.success:
        raise RuntimeError(f"평균-분산 최적화 실패: {res.message}")
    w = np.clip(res.x, 0.0, c.MAX_WEIGHT)
    return w / w.sum()


def step_toward(
    current: np.ndarray, target: np.ndarray, max_step: float = c.MAX_STEP
) -> np.ndarray:
    """현재 비중에서 목표 쪽으로 자산당 최대 max_step만큼만 움직인다. 합계는 1로 유지."""
    delta = np.clip(target - current, -max_step, max_step)
    up, down = delta[delta > 0].sum(), -delta[delta < 0].sum()
    if up > 0 and down > 0:  # 늘리는 양과 줄이는 양을 작은 쪽에 맞춘다
        if up > down:
            delta[delta > 0] *= down / up
        else:
            delta[delta < 0] *= up / down
    else:
        delta[:] = 0.0
    return current + delta


def regime_tilt(regimes: pd.Series) -> pd.DataFrame:
    """동일비중에서 출발해 매달 국면별 목표 쪽으로 한 걸음씩 이동한다."""
    w = equal_weight(len(c.TICKERS))
    rows = []
    for regime in regimes:
        target = np.array(c.REGIME_TARGETS[regime], dtype=float) / 100.0
        w = step_toward(w, target)
        rows.append(w.copy())
    return pd.DataFrame(rows, index=regimes.index, columns=c.TICKERS)
