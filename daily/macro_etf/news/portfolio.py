"""오늘 계산의 출발점이 되는 '현재 비중'을 정하는 일만 맡는다.

우선순위:
  1) data/portfolio.json 이 있으면 그 값 (사용자가 적은 실제 보유 비중)
  2) 없으면 가장 최근 이전 날짜의 제안을 이어받는다 (제안대로 보유했다고 가정)
  3) 그것도 없으면 동일비중
'지표만 쓴 제안'은 비교용 별도 계열이라, 자기 자신의 전날 값을 이어받는다.
같은 날 다시 실행해도 결과가 같도록 오늘 날짜의 기록은 보지 않는다.
"""
import json
from dataclasses import dataclass

import numpy as np
import pandas as pd

from .. import config as c
from .. import strategies as st


@dataclass
class StartingWeights:
    current: np.ndarray          # 제안 계산의 출발 비중 (합계 1)
    indicator_base: np.ndarray   # '지표만 쓴 제안' 계열의 출발 비중
    source: str                  # "파일" | "이어받기" | "동일비중"
    detail: str                  # 화면에 보여 줄 설명


class PortfolioSource:
    def load(self, day: str) -> StartingWeights:
        prev = self._previous_row(day)
        ind_base = self._weights(prev, "indicator_only") if prev is not None else None
        if c.PORTFOLIO_FILE.exists():
            cur = self._from_file()
            return StartingWeights(cur, ind_base if ind_base is not None else cur, "파일",
                                   "data/portfolio.json에 적힌 보유 비중에서 출발했습니다.")
        if prev is not None:
            cur = self._weights(prev, "proposed")
            return StartingWeights(cur, ind_base, "이어받기",
                                   f"{prev['date']} 제안 비중을 그대로 보유했다고 가정하고 출발했습니다.")
        eq = st.equal_weight(len(c.TICKERS))
        return StartingWeights(eq, eq, "동일비중", "이전 기록이 없어 동일비중(각 10%)에서 출발했습니다.")

    @staticmethod
    def _from_file() -> np.ndarray:
        raw = json.loads(c.PORTFOLIO_FILE.read_text(encoding="utf-8"))["weights"]
        missing = set(c.TICKERS) - set(raw)
        if missing:
            raise ValueError(f"portfolio.json에 없는 티커: {sorted(missing)}")
        w = np.array([float(raw[t]) for t in c.TICKERS])
        if (w < 0).any() or abs(w.sum() - 100) > 0.5:
            raise ValueError(f"portfolio.json 비중은 0 이상, 합계 100이어야 합니다 (현재 {w.sum():.1f})")
        return w / w.sum()

    @staticmethod
    def _previous_row(day: str):
        log = c.LIVE_DIR / "proposals.csv"
        if not log.exists():
            return None
        df = pd.read_csv(log, dtype={"date": str})
        df = df[df["date"] < day].sort_values("date")
        return None if df.empty else df.iloc[-1]

    @staticmethod
    def _weights(row, kind: str) -> np.ndarray:
        w = np.array([float(row[f"{kind}_{t}"]) for t in c.TICKERS])
        return w / w.sum()
