"""국면 판단용 시점별 지표를 병렬로 미리 받아 둔다 (없는 것만)."""
from concurrent.futures import ThreadPoolExecutor

import pandas as pd

from macro_etf import backtest as bt
from macro_etf import config as c
from macro_etf import data

prices = data.load_prices()
ends = bt.month_end_days(prices.index)
first = ends[ends < pd.Timestamp(c.EVAL_START)][-1]
decisions = ends[ends >= first]
jobs = [(s, d) for d in decisions for s in list(c.GROWTH_SERIES) + [c.INFLATION_SERIES]]
jobs = [(s, d) for s, d in jobs if not (c.DATA_DIR / "alfred" / s / f"{d:%Y-%m-%d}.csv").exists()]
print(f"받을 파일 {len(jobs)}개", flush=True)
with ThreadPoolExecutor(4) as ex:
    done = sum(1 for _ in ex.map(lambda j: data.load_vintage(*j), jobs))
print(f"완료 {done}개")
