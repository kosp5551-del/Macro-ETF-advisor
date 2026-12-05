"""일별 시뮬레이션과 성과 지표."""

import numpy as np
import pandas as pd

from app.portfolio import rules as c


def month_end_days(index: pd.DatetimeIndex) -> pd.DatetimeIndex:
    """각 달의 마지막 거래일."""
    s = pd.Series(index, index=index)
    return pd.DatetimeIndex(s.groupby([index.year, index.month]).last().to_numpy())


def simulate(
    returns: pd.DataFrame, targets: pd.DataFrame, cost_rate: float = c.COST_RATE
) -> pd.DataFrame:
    """목표 비중표대로 운용했을 때의 일별 결과.

    판단일 d의 비중은 d의 다음 거래일 종가에 체결된다. 즉 d까지의 정보로 정한 비중은
    d+2 거래일의 수익률부터 적용된다. 판단과 체결 사이에 하루를 두어 미래 정보를 쓰지 않는다.
    """
    idx = returns.index
    pos = {d: i for i, d in enumerate(idx)}
    trade_at = {}
    for d in targets.index:
        i = pos[d] + 1
        if i < len(idx):
            trade_at[i] = targets.loc[d].to_numpy(dtype=float)
    if not trade_at:
        raise ValueError("체결할 판단일이 없습니다")

    first = min(trade_at)
    r = returns.to_numpy()
    w = np.zeros(r.shape[1])
    value = 1.0
    rows = []
    for i in range(first, len(idx)):
        gross = 0.0
        if i > first:
            gross = float(w @ r[i])
            w = w * (1.0 + r[i]) / (1.0 + gross)  # 가격 변동에 따른 비중 이동
            value *= 1.0 + gross
        turnover = cost = 0.0
        if i in trade_at:
            turnover = float(np.abs(trade_at[i] - w).sum())
            cost = turnover * cost_rate
            value *= 1.0 - cost
            w = trade_at[i].copy()
        rows.append((idx[i], value, (1.0 + gross) * (1.0 - cost) - 1.0, turnover, cost))
    out = pd.DataFrame(rows, columns=["date", "value", "ret", "turnover", "cost"]).set_index("date")
    out.iloc[0, out.columns.get_loc("ret")] = 0.0  # 첫날은 매수만 하고 수익은 없음
    out["value"] = out["value"] / out["value"].iloc[0]
    return out


def metrics(res: pd.DataFrame, rf_daily: pd.Series) -> dict:
    """연수익률, 변동성, 샤프지수, 최대낙폭, 회전율."""
    v = res["value"]
    ret = res["ret"].iloc[1:]
    years = (v.index[-1] - v.index[0]).days / 365.25
    periods = len(ret) / years
    cagr = (v.iloc[-1] / v.iloc[0]) ** (1 / years) - 1
    vol = ret.std() * np.sqrt(periods)
    excess = ret - rf_daily.reindex(ret.index).fillna(0.0)
    sharpe = excess.mean() * periods / vol if vol > 0 else np.nan
    dd = v / v.cummax() - 1
    return {
        "연수익률": cagr,
        "변동성": vol,
        "샤프지수": sharpe,
        "최대낙폭": dd.min(),
        "연회전율": res["turnover"].iloc[1:].sum() / years,  # 첫 매수 제외
        "누적비용": res["cost"].sum(),
    }


def slice_result(res: pd.DataFrame, start=None, end=None) -> pd.DataFrame:
    """구간을 잘라 시작값을 1로 다시 맞춘다."""
    out = res.loc[start:end].copy()
    out["value"] = out["value"] / out["value"].iloc[0]
    return out
