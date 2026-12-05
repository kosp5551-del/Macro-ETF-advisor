"""경제지표로 경기 국면을 분류한다.

1) 지표별 방향: 전년 대비 증가율(실업률은 수준)의 최근 short개월 평균 - 최근 long개월 평균.
   양수면 상승 추세. 실업률은 부호를 뒤집어 '성장에 좋은 방향'을 양수로 맞춘다.
2) 불감대: 방향의 크기가 작으면(설계 기간 분포의 하위 DEADBAND_PCT%) 0표로 본다.
3) 성장 = 세 지표 표의 합, 물가 = CPI 표. 합이 0이면 직전 판단을 유지한다.
4) 확인 기간: 새 국면이 confirm개월 연속 나와야 전환한다.
"""

import numpy as np
import pandas as pd

from app.portfolio import rules as c

QUADRANT = {
    (True, False): "회복",
    (True, True): "확장",
    (False, True): "둔화",
    (False, False): "침체",
}
INDICATORS = list(c.GROWTH_SERIES) + [c.INFLATION_SERIES]


def _direction(s: pd.Series, use_level: bool = False, short: int = 3, long: int = 12) -> float:
    """최근 short개월 평균 - 최근 long개월 평균. 양수면 상승 추세."""
    x = s if use_level else s.pct_change(12, fill_method=None) * 100
    x = x.dropna()
    if len(x) < long:
        raise ValueError("지표 길이가 부족합니다")
    return float(x.iloc[-short:].mean() - x.iloc[-long:].mean())


def directions(
    growth: dict[str, pd.Series], cpi: pd.Series, short: int = 3, long: int = 12
) -> dict:
    """지표별 방향. 성장 지표는 '성장에 좋은 방향'이 양수가 되도록 부호를 맞춘다."""
    out = {
        name: sign * _direction(growth[name], use_level=(name == "UNRATE"), short=short, long=long)
        for name, sign in c.GROWTH_SERIES.items()
    }
    out[c.INFLATION_SERIES] = _direction(cpi, short=short, long=long)
    return out


def classify(growth: dict[str, pd.Series], cpi: pd.Series) -> dict:
    """불감대·확인 기간 없이 한 시점만 판정한다 (최초 규칙)."""
    d = directions(growth, cpi)
    growth_up = sum(d[n] > 0 for n in c.GROWTH_SERIES) >= 2
    infl_up = d[c.INFLATION_SERIES] > 0
    return {
        "regime": QUADRANT[(growth_up, infl_up)],
        "growth_up": growth_up,
        "inflation_up": infl_up,
    }


def raw_directions(decision_dates: pd.DatetimeIndex, loader, short: int, long: int) -> pd.DataFrame:
    """각 판단일에 그날까지 공표된 자료만으로 지표별 방향을 계산한다."""
    rows = []
    for d in decision_dates:
        growth = {name: loader(name, d) for name in c.GROWTH_SERIES}
        cpi = loader(c.INFLATION_SERIES, d)
        rows.append(
            {
                "date": d,
                **directions(growth, cpi, short, long),
                "last_obs": max(s.index[-1] for s in growth.values()),
            }
        )
    return pd.DataFrame(rows).set_index("date")


def deadband_thresholds(raw: pd.DataFrame, pct: float, end: pd.Timestamp) -> pd.Series:
    """설계 기간(end 이전) 판단일의 |방향| 분포에서 하위 pct% 지점을 지표별 불감대로 쓴다."""
    return raw.loc[raw.index < end, INDICATORS].abs().quantile(pct / 100.0)


def apply_rule(raw: pd.DataFrame, thresholds: pd.Series | None, confirm: int) -> pd.DataFrame:
    """방향 → 표 → 성장·물가 판단 → 국면. 상태(직전 판단)를 이어 가며 계산한다."""
    if confirm < 1:
        raise ValueError("confirm은 1 이상이어야 합니다")
    growth_up = infl_up = None
    current, pending, count = None, None, 0
    rows = []
    for d, r in raw.iterrows():
        if thresholds is None:  # 불감대 없음: 0보다 크면 찬성, 아니면 반대 (최초 규칙과 동일)
            votes = {n: (1.0 if r[n] > 0 else -1.0) for n in INDICATORS}
        else:
            votes = {
                n: (float(np.sign(r[n])) if abs(r[n]) > thresholds[n] else 0.0) for n in INDICATORS
            }
        g = sum(votes[n] for n in c.GROWTH_SERIES)
        if g != 0:
            growth_up = g > 0
        elif growth_up is None:  # 첫 판단에서 표가 비기면 불감대 없이 다수결
            growth_up = sum(r[n] > 0 for n in c.GROWTH_SERIES) >= 2
        v = votes[c.INFLATION_SERIES]
        if v != 0:
            infl_up = v > 0
        elif infl_up is None:
            infl_up = r[c.INFLATION_SERIES] > 0
        candidate = QUADRANT[(growth_up, infl_up)]

        if current is None or candidate == current:
            current = current or candidate
            pending, count = None, 0
        else:
            count = count + 1 if candidate == pending else 1
            pending = candidate
            if count >= confirm:
                current, pending, count = candidate, None, 0
        rows.append(
            {
                "date": d,
                "regime": current,
                "signal": candidate,
                "growth_up": growth_up,
                "inflation_up": infl_up,
                **{f"v_{n}": votes[n] for n in INDICATORS},
            }
        )
    out = pd.DataFrame(rows).set_index("date")
    return out.join(raw.rename(columns={n: f"d_{n}" for n in INDICATORS}))


def regime_history(
    decision_dates: pd.DatetimeIndex, loader, rule: dict | None = None
) -> pd.DataFrame:
    """규칙(rule)에 따라 판단일별 국면을 돌려준다. rule이 없으면 config.REGIME_RULE."""
    rule = rule or c.REGIME_RULE
    raw = raw_directions(decision_dates, loader, rule["short"], rule["long"])
    th = (
        deadband_thresholds(raw, c.DEADBAND_PCT, pd.Timestamp(c.SPLIT_DATE))
        if rule["deadband"]
        else None
    )
    return apply_rule(raw, th, rule["confirm"])
