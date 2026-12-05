"""뉴스 점수 집계와 비중 계산. Claude를 쓰지 않는 결정적 규칙이다.

1) 뉴스 축 점수: 관련 기사의 growth·inflation·risk 평균을 2로 나눠 -1~1로 맞춘다.
2) 뉴스 국면: 축 점수의 절댓값이 NEWS_THRESHOLD보다 크면 그 방향을, 아니면 지표 판단을 따른다.
   관련 기사가 NEWS_MIN_ARTICLES보다 적으면 뉴스 신호를 쓰지 않는다.
3) 목표 비중 = (1-NEWS_WEIGHT) x 지표 국면 목표 + NEWS_WEIGHT x 뉴스 국면 목표.
4) 제안 비중 = 현재 비중에서 목표 쪽으로 자산당 하루 최대 ±LIVE_MAX_STEP 이동 (백테스트와 같은 함수).
"""
import numpy as np
import pandas as pd

from .. import config as c
from .. import data, regime
from .. import strategies as st


def aggregate(scored: list[dict]) -> dict:
    n = len(scored)
    if n == 0:
        return {"n": 0, "growth": 0.0, "inflation": 0.0, "risk": 0.0, "topics": {}}
    mean = {k: float(np.mean([a[k] for a in scored])) / 2.0 for k in ("growth", "inflation", "risk")}
    topics = pd.Series([a["topic"] for a in scored]).value_counts().to_dict()
    return {"n": n, **mean, "topics": topics}


def indicator_regime(asof: pd.Timestamp, design_decisions: pd.DatetimeIndex) -> dict:
    """asof 날짜까지 공표된 지표로 현재 규칙(config.REGIME_RULE)에 따라 국면을 판정한다.

    확인 기간·직전 판단 유지 때문에 최근 24개월 월말부터 이어서 계산한다.
    """
    rule = c.REGIME_RULE
    month_ends = pd.date_range(end=asof, periods=25, freq="BME")
    dates = pd.DatetimeIndex([d for d in month_ends if d < asof.normalize()] + [asof.normalize()])
    raw = regime.raw_directions(dates, data.load_vintage, rule["short"], rule["long"])
    th = None
    if rule["deadband"]:
        design = regime.raw_directions(design_decisions, data.load_vintage, rule["short"], rule["long"])
        th = regime.deadband_thresholds(design, c.DEADBAND_PCT, pd.Timestamp(c.SPLIT_DATE))
    hist = regime.apply_rule(raw, th, rule["confirm"])
    last = hist.iloc[-1]
    return {
        "regime": last["regime"], "signal": last["signal"],
        "growth_up": bool(last["growth_up"]), "inflation_up": bool(last["inflation_up"]),
        "directions": {n: round(float(last[f"d_{n}"]), 3) for n in regime.INDICATORS},
        "votes": {n: int(last[f"v_{n}"]) for n in regime.INDICATORS},
        "last_obs": pd.Timestamp(last["last_obs"]).strftime("%Y-%m"),
        "recent": [{"date": d.strftime("%Y-%m-%d"), "regime": r} for d, r in hist["regime"].tail(6).items()],
    }


def news_regime(sig: dict, ind: dict) -> dict:
    """뉴스 축 점수로 국면을 정한다. 신호가 약한 축은 지표 판단을 그대로 쓴다."""
    if sig["n"] < c.NEWS_MIN_ARTICLES:
        return {"used": False, "regime": ind["regime"], "growth_from": "지표", "inflation_from": "지표",
                "growth_up": ind["growth_up"], "inflation_up": ind["inflation_up"],
                "reason": f"관련 기사 {sig['n']}건 < 최소 {c.NEWS_MIN_ARTICLES}건"}
    out = {"used": True, "reason": ""}
    for axis, key in (("growth", "growth_up"), ("inflation", "inflation_up")):
        if abs(sig[axis]) > c.NEWS_THRESHOLD:
            out[key], out[f"{axis}_from"] = sig[axis] > 0, "뉴스"
        else:
            out[key], out[f"{axis}_from"] = ind[key], "지표"
    out["regime"] = regime.QUADRANT[(out["growth_up"], out["inflation_up"])]
    return out


def propose(current: np.ndarray, ind: dict, news: dict, indicator_base: np.ndarray | None = None) -> dict:
    """indicator_base: 비교용 '지표만 쓴 제안' 계열의 출발 비중 (없으면 current)."""
    t_ind = np.array(c.REGIME_TARGETS[ind["regime"]], dtype=float) / 100
    t_news = np.array(c.REGIME_TARGETS[news["regime"]], dtype=float) / 100
    w = c.NEWS_WEIGHT if news["used"] else 0.0
    target = (1 - w) * t_ind + w * t_news
    proposed = st.step_toward(current, target, c.LIVE_MAX_STEP)
    indicator_only = st.step_toward(current if indicator_base is None else indicator_base, t_ind, c.LIVE_MAX_STEP)
    assert abs(proposed.sum() - 1) < 1e-9
    # 현재 비중이 상한(25%)을 크게 넘으면 하루에 ±LIVE_MAX_STEP씩만 내려가므로 상한 초과가 남을 수 있다
    over = [t for t, v in zip(c.TICKERS, proposed) if v > c.MAX_WEIGHT + 1e-9]
    return {"current": current, "target": target, "proposed": proposed,
            "indicator_only": indicator_only, "over_cap": over}
