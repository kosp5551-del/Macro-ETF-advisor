"""네 가지 방식의 백테스트와 추가 검증을 계산한다. 같은 데이터면 결과가 같다."""

from dataclasses import dataclass

import numpy as np
import pandas as pd

from app.portfolio import backtest as bt
from app.portfolio import regime, rules
from app.portfolio import strategies as st
from app.portfolio.dataset import DatasetStore

EQUAL, RISK_PARITY, MEAN_VARIANCE, REGIME = "동일비중", "리스크 패리티", "평균-분산", "국면 기반"
STRATEGIES = (EQUAL, RISK_PARITY, MEAN_VARIANCE, REGIME)


@dataclass(frozen=True)
class MarketContext:
    """모든 전략이 함께 쓰는 입력."""

    prices: pd.DataFrame
    returns: pd.DataFrame
    weekly: pd.DataFrame
    decisions: pd.DatetimeIndex
    risk_free: pd.Series


@dataclass(frozen=True)
class BacktestOutput:
    """백테스트 결과 묶음."""

    regimes: pd.DataFrame
    targets: dict[str, pd.DataFrame]
    curve: pd.DataFrame
    metrics: dict[str, pd.DataFrame]  # 기간 이름 -> (전략 x 지표)


class BacktestAnalyzer:
    """저장된 데이터로 백테스트 표를 만든다."""

    def __init__(self, store: DatasetStore) -> None:
        self.store = store

    def context(self) -> MarketContext:
        prices = self.store.prices()
        weekly = prices.resample("W-FRI").last().pct_change().dropna()
        ends = bt.month_end_days(prices.index)
        first = ends[ends < pd.Timestamp(rules.EVAL_START)][-1]
        last_day = prices.index[prices.index <= pd.Timestamp(rules.EVAL_END)][-1]
        returns = prices.pct_change().dropna().loc[:last_day]
        return MarketContext(
            prices=prices,
            returns=returns,
            weekly=weekly,
            decisions=ends[(ends >= first) & (ends < last_day)],
            risk_free=self.store.risk_free(returns.index),
        )

    def run(self, ctx: MarketContext) -> BacktestOutput:
        regimes = regime.regime_history(ctx.decisions, self.store.vintage)
        targets = self._targets(ctx, regimes["regime"])
        for name, weights in targets.items():
            self._check_weights(name, weights)
        results = {name: bt.simulate(ctx.returns, w) for name, w in targets.items()}
        before_split = pd.Timestamp(rules.SPLIT_DATE) - pd.Timedelta(days=1)
        periods = {
            "전체": (None, None),
            "설계 기간": (None, before_split),
            "검증 기간": (before_split, None),
        }
        metrics = {}
        for period, (start, end) in periods.items():
            rows = {
                s: bt.metrics(bt.slice_result(results[s], start, end), ctx.risk_free)
                for s in STRATEGIES
            }
            metrics[period] = pd.DataFrame(rows).T
        curve = pd.DataFrame({s: r["value"] for s, r in results.items()})
        return BacktestOutput(regimes, targets, curve, metrics)

    def holdout(self, ctx: MarketContext) -> pd.DataFrame:
        """2012~2015년: 동일비중, 최초 규칙, 현재 규칙의 성과. 불감대는 설계 기간 값만 쓴다."""
        ends = bt.month_end_days(ctx.prices.index)
        last = ctx.prices.index[ctx.prices.index <= pd.Timestamp(rules.HOLDOUT_END)][-1]
        decisions = ends[ends < last]
        weights = {EQUAL: self._equal(decisions)}
        for name, rule in (("최초 규칙", rules.REGIME_RULE_V1), ("현재 규칙", rules.REGIME_RULE)):
            weights[name] = st.regime_tilt(self._holdout_regimes(ctx, decisions, rule)["regime"])
        returns = ctx.returns.loc[: rules.HOLDOUT_END]
        rows = {}
        for name, table in weights.items():
            result = bt.simulate(returns, table)
            part = bt.slice_result(result, rules.HOLDOUT_START, rules.HOLDOUT_END)
            rows[name] = bt.metrics(part, ctx.risk_free)
        return pd.DataFrame(rows).T

    def _holdout_regimes(
        self, ctx: MarketContext, decisions: pd.DatetimeIndex, rule: dict
    ) -> pd.DataFrame:
        window = (rule["short"], rule["long"])
        thresholds = None
        if rule["deadband"]:
            design = regime.raw_directions(ctx.decisions, self.store.vintage, *window)
            thresholds = regime.deadband_thresholds(
                design, rules.DEADBAND_PCT, pd.Timestamp(rules.SPLIT_DATE)
            )
        raw = regime.raw_directions(decisions, self.store.vintage, *window)
        return regime.apply_rule(raw, thresholds, rule["confirm"])

    def _targets(self, ctx: MarketContext, regimes: pd.Series) -> dict[str, pd.DataFrame]:
        days = ctx.decisions

        def table(rule) -> pd.DataFrame:
            rows = [rule(ctx.weekly.loc[:d]) for d in days]
            return pd.DataFrame(rows, index=days, columns=rules.TICKERS)

        return {
            EQUAL: self._equal(days),
            RISK_PARITY: table(st.inverse_vol),
            MEAN_VARIANCE: table(st.mean_variance),
            REGIME: st.regime_tilt(regimes),
        }

    @staticmethod
    def _equal(days: pd.DatetimeIndex) -> pd.DataFrame:
        n = len(rules.TICKERS)
        return pd.DataFrame([st.equal_weight(n)] * len(days), index=days, columns=rules.TICKERS)

    @staticmethod
    def _check_weights(name: str, weights: pd.DataFrame) -> None:
        values = weights.to_numpy()
        total_ok = np.allclose(values.sum(axis=1), 1.0)
        range_ok = (values >= -1e-9).all() and (values <= rules.MAX_WEIGHT + 1e-9).all()
        if not (total_ok and range_ok):
            raise ValueError(f"{name}: 비중 합계 또는 상한이 규칙과 다릅니다")
