"""2012~2015년 추가 검증: uv run python -m macro_etf.holdout

규칙 설계(2016~2021)와 첫 검증(2022~)에 쓰지 않은 구간에서 국면 규칙을 다시 확인한다.
결과를 보기 전에 정한 판정 기준:
  - 주 질문: 선택한 규칙(config.REGIME_RULE)의 샤프지수가 최초 규칙보다 높은가.
      높으면 '개선이 유지됨', 아니면 '개선 근거 없음'.
  - 함께 보고: 동일비중 대비 성과, 후보 8개 전체의 순위.
규칙의 모든 숫자(창 길이, 불감대 크기, 확인 기간, 국면별 목표 비중)는 설계 기간에서 정한 것을 그대로 쓴다.
불감대 기준값도 설계 기간 판단일의 분포에서 계산하며, 이 구간의 자료는 쓰지 않는다.
평균-분산(3년)과 리스크 패리티(1년)는 이 구간 초반에 필요한 과거 자료가 없어 비교하지 않는다.
"""
import sys
from concurrent.futures import ThreadPoolExecutor

import numpy as np
import pandas as pd

from . import backtest as bt
from . import config as c
from . import data, regime, strategies as st
from .run import context
from .tuning import WINDOWS, variants


def holdout_decisions(prices: pd.DataFrame) -> pd.DatetimeIndex:
    ends = bt.month_end_days(prices.index)
    last_day = prices.index[prices.index <= pd.Timestamp(c.HOLDOUT_END)][-1]
    return ends[ends < last_day]


def prefetch(decisions: pd.DatetimeIndex) -> None:
    jobs = [(s, d) for d in decisions for s in regime.INDICATORS
            if not (c.DATA_DIR / "alfred" / s / f"{d:%Y-%m-%d}.csv").exists()]
    if jobs:
        print(f"시점별 지표 {len(jobs)}개 수집 중...", flush=True)
        with ThreadPoolExecutor(4) as ex:
            list(ex.map(lambda j: data.load_vintage(*j), jobs))


def evaluate(ctx: dict | None = None) -> dict:
    ctx = ctx or context()
    decisions = holdout_decisions(ctx["prices"])
    prefetch(decisions)
    rets = ctx["returns"].loc[: c.HOLDOUT_END]
    start, end = c.HOLDOUT_START, c.HOLDOUT_END
    split = pd.Timestamp(c.SPLIT_DATE)

    def score(weights: pd.DataFrame) -> dict:
        res = bt.slice_result(bt.simulate(rets, weights), start, end)
        return bt.metrics(res, ctx["rf"]) | {"value": res["value"]}

    n = len(c.TICKERS)
    ew = score(pd.DataFrame([st.equal_weight(n)] * len(decisions), index=decisions, columns=c.TICKERS))

    design_raw = {w: regime.raw_directions(ctx["decisions"], data.load_vintage, *w) for w in WINDOWS}
    hold_raw = {w: regime.raw_directions(decisions, data.load_vintage, *w) for w in WINDOWS}
    rows, histories, values = [], {}, {"동일비중": ew["value"]}
    for v in variants():
        rule = v["rule"]
        w = (rule["short"], rule["long"])
        th = regime.deadband_thresholds(design_raw[w], c.DEADBAND_PCT, split) if rule["deadband"] else None
        hist = regime.apply_rule(hold_raw[w], th, rule["confirm"])
        m = score(st.regime_tilt(hist["regime"]))
        h = hist.loc[start:end]
        histories[v["name"]] = hist
        values[v["name"]] = m["value"]
        rows.append({
            "후보": v["name"], "최초규칙": rule == c.REGIME_RULE_V1, "현재규칙": rule == c.REGIME_RULE,
            "샤프": m["샤프지수"], "연수익률": m["연수익률"], "변동성": m["변동성"], "최대낙폭": m["최대낙폭"],
            "연회전율": m["연회전율"], "전환횟수": int((h["regime"] != h["regime"].shift()).iloc[1:].sum()),
            "침체비중": float((h["regime"] == "침체").mean()),
        })
    table = pd.DataFrame(rows).set_index("후보")
    ew_row = {k: ew[k] for k in ["샤프지수", "연수익률", "변동성", "최대낙폭", "연회전율"]}
    return {"table": table, "equal_weight": ew_row, "histories": histories,
            "values": pd.DataFrame(values), "decisions": decisions}


def verdict(table: pd.DataFrame) -> tuple[bool, float, float]:
    """(개선 유지 여부, 현재 규칙 샤프, 최초 규칙 샤프)."""
    cur = table.loc[table["현재규칙"], "샤프"].iloc[0]
    v1 = table.loc[table["최초규칙"], "샤프"].iloc[0]
    return bool(cur > v1), float(cur), float(v1)


def main() -> int:
    out = evaluate()
    t = out["table"]
    pd.set_option("display.width", 220)
    pd.set_option("display.unicode.east_asian_width", True)
    print(f"== 추가 검증 {c.HOLDOUT_START} ~ {c.HOLDOUT_END} ==")
    ew = out["equal_weight"]
    print(f"동일비중: 샤프 {ew['샤프지수']:.3f}  연수익률 {ew['연수익률']:.2%}  변동성 {ew['변동성']:.2%}  "
          f"최대낙폭 {ew['최대낙폭']:.2%}")
    print(t.sort_values("샤프", ascending=False).to_string(float_format=lambda x: f"{x:.3f}"))
    kept, cur, v1 = verdict(t)
    print(f"\n판정: 현재 규칙 {cur:.3f} vs 최초 규칙 {v1:.3f} → {'개선이 유지됨' if kept else '개선 근거 없음'}")
    print(f"동일비중 대비 샤프 차이: 현재 규칙 {cur - ew['샤프지수']:+.3f}, 최초 규칙 {v1 - ew['샤프지수']:+.3f}")
    hist = out["histories"][t.index[t["현재규칙"]][0]]
    print("\n현재 규칙 국면 분포:", hist.loc[c.HOLDOUT_START:c.HOLDOUT_END, "regime"].value_counts().to_dict())
    t.to_csv(c.REPORT_DIR / "tables" / "추가검증_2012_2015.csv", encoding="utf-8-sig")
    return 0


if __name__ == "__main__":
    sys.exit(main())
