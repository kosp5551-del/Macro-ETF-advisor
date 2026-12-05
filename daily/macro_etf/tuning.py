"""국면 판단 규칙 후보를 설계 기간 성적만으로 고른다: uv run python -m macro_etf.tuning

후보와 선택 기준은 결과를 보기 전에 아래처럼 고정했다.
  - 방향 계산 창: 3개월 vs 12개월(최초) / 3개월 vs 6개월(더 빠른 반응)   → 판정 지연 문제
  - 불감대: 없음(최초) / 설계 기간 |방향|의 하위 25%는 0표                → 작은 신호로 뒤집히는 문제
  - 확인 기간: 1개월(최초) / 2개월 연속                                  → 잦은 전환 문제
  - 선택 기준: 설계 기간(2016~2021) 국면 기반 전략의 샤프지수가 가장 높은 것.
    검증 기간 숫자는 선택이 끝난 뒤 참고로만 본다.
"""
import itertools
import sys

import pandas as pd

from . import backtest as bt
from . import config as c
from . import data, regime, strategies as st
from .run import context, periods

WINDOWS = [(3, 12), (3, 6)]
DEADBANDS = [False, True]
CONFIRMS = [1, 2]


def variants() -> list[dict]:
    out = []
    for (short, long), db, k in itertools.product(WINDOWS, DEADBANDS, CONFIRMS):
        rule = {"short": short, "long": long, "deadband": db, "confirm": k}
        parts = [f"{short}/{long}개월", "불감대" if db else "불감대 없음", f"확인 {k}개월"]
        out.append({"name": " · ".join(parts), "rule": rule})
    return out


def evaluate(ctx: dict | None = None) -> tuple[pd.DataFrame, dict]:
    """후보별 설계·검증 기간 성과. 반환: (표, 후보별 국면 이력)."""
    ctx = ctx or context()
    split = pd.Timestamp(c.SPLIT_DATE)
    per = periods()
    raws = {w: regime.raw_directions(ctx["decisions"], data.load_vintage, *w) for w in WINDOWS}
    histories, rows = {}, []
    for v in variants():
        rule = v["rule"]
        raw = raws[(rule["short"], rule["long"])]
        th = regime.deadband_thresholds(raw, c.DEADBAND_PCT, split) if rule["deadband"] else None
        hist = regime.apply_rule(raw, th, rule["confirm"])
        histories[v["name"]] = hist
        res = bt.simulate(ctx["returns"], st.regime_tilt(hist["regime"]))
        row = {"후보": v["name"], **rule, "최초규칙": rule == c.REGIME_RULE_V1}
        for label, key in [("설계", "설계 기간"), ("검증", "검증 기간")]:
            a, b = per[key]
            m = bt.metrics(bt.slice_result(res, a, b), ctx["rf"])
            h = hist.loc[hist.index < split] if label == "설계" else hist.loc[hist.index >= split]
            row.update({
                f"{label}_샤프": m["샤프지수"], f"{label}_연수익률": m["연수익률"],
                f"{label}_최대낙폭": m["최대낙폭"], f"{label}_연회전율": m["연회전율"],
                f"{label}_전환횟수": int((h["regime"] != h["regime"].shift()).iloc[1:].sum()),
                f"{label}_침체비중": float((h["regime"] == "침체").mean()),
            })
        rows.append(row)
    table = pd.DataFrame(rows).set_index("후보")
    table["선택"] = table.index == table["설계_샤프"].idxmax()
    return table, histories


def main() -> int:
    table, _ = evaluate()
    pd.set_option("display.width", 250)
    pd.set_option("display.unicode.east_asian_width", True)
    design_cols = ["설계_샤프", "설계_연수익률", "설계_최대낙폭", "설계_연회전율", "설계_전환횟수", "설계_침체비중"]
    print("== 설계 기간 (선택 기준: 설계_샤프 최대) ==")
    print(table[design_cols + ["최초규칙", "선택"]].sort_values("설계_샤프", ascending=False)
          .to_string(float_format=lambda x: f"{x:.3f}"))
    chosen = table.index[table["선택"]][0]
    print(f"\n선택: {chosen}  규칙: {table.loc[chosen, ['short', 'long', 'deadband', 'confirm']].to_dict()}")
    print("\n== 검증 기간 (선택 후 참고) ==")
    val_cols = ["검증_샤프", "검증_연수익률", "검증_최대낙폭", "검증_연회전율", "검증_전환횟수", "검증_침체비중"]
    print(table[val_cols + ["최초규칙", "선택"]].to_string(float_format=lambda x: f"{x:.3f}"))
    c.REPORT_DIR.joinpath("tables").mkdir(parents=True, exist_ok=True)
    table.to_csv(c.REPORT_DIR / "tables" / "국면규칙_후보비교.csv", encoding="utf-8-sig")
    return 0


if __name__ == "__main__":
    sys.exit(main())
