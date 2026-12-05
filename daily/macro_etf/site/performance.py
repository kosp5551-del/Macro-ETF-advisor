"""실시간 제안의 성과 계산만 맡는다 (가격 수집은 LivePrices, 화면은 performance_page).

비교하는 세 계열:
  뉴스+지표 제안 · 지표만 쓴 제안 · 동일비중
체결 가정: D일 아침에 나온 제안은 D일 종가에 체결되고, 다음 거래일 수익률부터 반영된다.
백테스트와 같은 시뮬레이터(backtest.simulate)와 같은 거래 비용을 쓴다.
"""
import numpy as np
import pandas as pd

from .. import backtest as bt
from .. import config as c
from .. import data

TRACKS = {"proposed": "뉴스+지표 제안", "indicator_only": "지표만 쓴 제안", "equal": "동일비중"}


class LivePrices:
    """제안 기록 기간의 원화 환산 가격을 받아 온다. 오늘(아직 종가가 없는 날)은 제외한다."""

    def load(self, first_day: str, today: pd.Timestamp) -> pd.DataFrame:
        start = (pd.Timestamp(first_day) - pd.Timedelta(days=10)).strftime("%Y-%m-%d")
        prices, _ = data.download_prices(start, today.strftime("%Y-%m-%d"))
        return prices


class PerformanceTracker:
    def compute(self, proposals: pd.DataFrame, prices: pd.DataFrame) -> dict:
        """반환: values(계열별 누적값 DataFrame, 비어 있을 수 있음), metrics, executed(체결된 제안 수)."""
        returns = prices.pct_change().dropna()
        idx = returns.index
        targets = {k: {} for k in TRACKS}
        for _, row in proposals.sort_values("date").iterrows():
            later = idx[idx >= pd.Timestamp(row["date"])]
            if len(later) == 0:
                continue  # 아직 체결일의 종가가 없다
            pos = idx.get_loc(later[0])
            if pos == 0:
                continue
            key = idx[pos - 1]  # simulate는 '판단일 다음 거래일 종가'에 체결하므로 하루 앞에 둔다
            for k in ("proposed", "indicator_only"):
                w = np.array([float(row[f"{k}_{t}"]) for t in c.TICKERS])
                targets[k][key] = w / w.sum()
            targets["equal"][key] = np.full(len(c.TICKERS), 1 / len(c.TICKERS))

        executed = len(targets["proposed"])
        if executed == 0:
            return {"values": pd.DataFrame(), "metrics": {}, "executed": 0}
        values, metrics = {}, {}
        for k, label in TRACKS.items():
            res = bt.simulate(returns, pd.DataFrame.from_dict(targets[k], orient="index", columns=c.TICKERS))
            values[label] = res["value"]
            v = res["value"]
            metrics[label] = {
                "누적수익률": float(v.iloc[-1] - 1),
                "최대낙폭": float((v / v.cummax() - 1).min()),
                "회전율": float(res["turnover"].iloc[1:].sum()),
                "거래일수": int(len(v) - 1),
            }
        return {"values": pd.DataFrame(values), "metrics": metrics, "executed": executed}
