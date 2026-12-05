"""백테스트 실행: uv run python -m macro_etf.run"""
import sys

import numpy as np
import pandas as pd

from . import backtest as bt
from . import config as c
from . import data, regime, strategies as st

STRATEGIES = ["동일비중", "리스크 패리티", "평균-분산", "국면 기반"]


def context() -> dict:
    """가격, 수익률, 판단일, 무위험수익률 등 모든 전략이 공유하는 입력."""
    prices = data.load_prices()
    returns = prices.pct_change().dropna()
    weekly = prices.resample("W-FRI").last().pct_change().dropna()

    ends = bt.month_end_days(prices.index)
    first_decision = ends[ends < pd.Timestamp(c.EVAL_START)][-1]
    last_day = prices.index[prices.index <= pd.Timestamp(c.EVAL_END)][-1]
    decisions = ends[(ends >= first_decision) & (ends < last_day)]
    rets = returns.loc[:last_day]
    rf, rf_ok = data.load_risk_free(rets.index)
    return {"prices": prices, "returns": rets, "weekly": weekly, "decisions": decisions,
            "last_day": last_day, "rf": rf, "rf_ok": rf_ok}


def periods() -> dict:
    split = pd.Timestamp(c.SPLIT_DATE)
    return {
        "전체": (None, None),
        "설계 기간": (None, split - pd.Timedelta(days=1)),
        "검증 기간": (split - pd.Timedelta(days=1), None),
    }


def build() -> dict:
    ctx = context()
    prices, weekly, decisions, last_day = ctx["prices"], ctx["weekly"], ctx["decisions"], ctx["last_day"]

    print(f"국면 판단 중 ({len(decisions)}개 판단일)...", flush=True)
    regimes = regime.regime_history(decisions, data.load_vintage)

    n = len(c.TICKERS)
    targets = {
        "동일비중": pd.DataFrame([st.equal_weight(n)] * len(decisions), index=decisions, columns=c.TICKERS),
        "리스크 패리티": pd.DataFrame(
            [st.inverse_vol(weekly.loc[:d]) for d in decisions], index=decisions, columns=c.TICKERS
        ),
        "평균-분산": pd.DataFrame(
            [st.mean_variance(weekly.loc[:d]) for d in decisions], index=decisions, columns=c.TICKERS
        ),
        "국면 기반": st.regime_tilt(regimes["regime"]),
    }
    for name, w in targets.items():
        assert np.allclose(w.sum(axis=1), 1.0), name
        assert (w.to_numpy() >= -1e-9).all() and (w.to_numpy() <= c.MAX_WEIGHT + 1e-9).all(), name

    rets, rf, rf_ok = ctx["returns"], ctx["rf"], ctx["rf_ok"]
    results = {name: bt.simulate(rets, w) for name, w in targets.items()}
    table = {
        p: pd.DataFrame({s: bt.metrics(bt.slice_result(results[s], a, b), rf) for s in STRATEGIES}).T
        for p, (a, b) in periods().items()
    }

    # 국면별 성과: 판단일의 국면을 그 비중이 실제로 적용된 구간(다음 체결일까지)에 붙인다
    idx = rets.index
    label = pd.Series(index=idx, dtype=object)
    for d, r in regimes["regime"].items():
        i = idx.get_loc(d) + 2
        if i < len(idx):
            label.iloc[i:] = r
    by_regime = {}
    for r in c.REGIMES:
        days = label[label == r].index
        row = {"거래일수": len(days)}
        for s in STRATEGIES:
            x = results[s]["ret"].reindex(days).dropna()
            row[s] = (1 + x).prod() ** (252 / len(x)) - 1 if len(x) else np.nan
        by_regime[r] = row
    by_regime = pd.DataFrame(by_regime).T

    asset = prices.loc[results["동일비중"].index[0] : last_day]
    asset_stats = pd.DataFrame({
        t: bt.metrics(
            pd.DataFrame({"value": asset[t] / asset[t].iloc[0], "ret": asset[t].pct_change().fillna(0),
                          "turnover": 0.0, "cost": 0.0}), rf)
        for t in c.TICKERS
    }).T[["연수익률", "변동성", "샤프지수", "최대낙폭"]]

    return {
        "ctx": ctx, "prices": prices, "regimes": regimes, "targets": targets, "results": results,
        "table": table, "by_regime": by_regime, "asset_stats": asset_stats,
        "rf_ok": rf_ok, "regime_label": label, "corr": weekly.loc[c.EVAL_START:].corr(),
    }


def save(out: dict) -> None:
    d = c.REPORT_DIR / "tables"
    d.mkdir(parents=True, exist_ok=True)
    for p, t in out["table"].items():
        t.to_csv(d / f"성과_{p.replace(' ', '')}.csv", encoding="utf-8-sig")
    out["by_regime"].to_csv(d / "국면별_성과.csv", encoding="utf-8-sig")
    out["asset_stats"].to_csv(d / "자산별_성과.csv", encoding="utf-8-sig")
    out["regimes"].to_csv(d / "국면_판단_이력.csv", encoding="utf-8-sig")
    pd.DataFrame({s: r["value"] for s, r in out["results"].items()}).to_csv(
        d / "누적수익_일별.csv", encoding="utf-8-sig")
    for s, w in out["targets"].items():
        w.to_csv(d / f"비중_{s.replace(' ', '')}.csv", encoding="utf-8-sig")


def main() -> int:
    out = build()
    save(out)
    pd.set_option("display.width", 200)
    pd.set_option("display.unicode.east_asian_width", True)
    fmt = {"연수익률": "{:.2%}", "변동성": "{:.2%}", "샤프지수": "{:.2f}", "최대낙폭": "{:.2%}",
           "연회전율": "{:.0%}", "누적비용": "{:.2%}"}
    for p, t in out["table"].items():
        r = out["results"]["동일비중"]
        print(f"\n== {p} ==")
        print(t.apply(lambda col: col.map(fmt[col.name].format)).to_string())
    print(f"\n평가 구간: {r.index[0].date()} ~ {r.index[-1].date()}  무위험수익률 적용: {out['rf_ok']}")
    print("\n== 국면별 연환산 수익률 ==")
    print(out["by_regime"].to_string(float_format=lambda x: f"{x:.2%}" if abs(x) < 50 else f"{x:.0f}"))
    print("\n== 국면 분포 (판단일 기준) ==")
    print(out["regimes"]["regime"].value_counts().to_string())
    print("\n== 자산별 ==")
    print(out["asset_stats"].to_string(float_format=lambda x: f"{x:.3f}"))
    return 0


if __name__ == "__main__":
    sys.exit(main())
