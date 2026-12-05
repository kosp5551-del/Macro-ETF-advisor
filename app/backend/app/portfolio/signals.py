"""뉴스 점수 집계와 비중 계산. LLM 을 쓰지 않는 결정적 규칙이다 (Macro-ETF 의 news/signals.py).

1) 뉴스 축 점수: 관련 기사의 growth·inflation·risk 평균을 2로 나눠 -1~1로 맞춘다.
2) 뉴스 국면: 축 점수의 절댓값이 NEWS_THRESHOLD 보다 크면 그 방향을, 아니면 지표 판단을 따른다.
   관련 기사가 NEWS_MIN_ARTICLES 보다 적으면 뉴스 신호를 쓰지 않는다.
3) 목표 비중 = (1-NEWS_WEIGHT) x 지표 국면 목표 + NEWS_WEIGHT x 뉴스 국면 목표.
4) 제안 비중 = 출발 비중에서 목표 쪽으로 자산당 최대 LIVE_MAX_STEP 이동.
위험(risk) 점수는 보여주기만 하고 비중 계산에는 쓰지 않는다.
"""

from collections.abc import Sequence
from dataclasses import dataclass
from typing import Protocol

import numpy as np

from app.portfolio import rules
from app.portfolio.regime import QUADRANT
from app.portfolio.strategies import step_toward

FROM_NEWS, FROM_INDICATOR = "뉴스", "지표"


class Scored(Protocol):
    """기사 하나의 점수 (-2~2)."""

    growth: int
    inflation: int
    risk: int


@dataclass(frozen=True)
class IndicatorState:
    """경제지표로 판단한 국면."""

    regime: str
    growth_up: bool
    inflation_up: bool


@dataclass(frozen=True)
class NewsSignal:
    """관련 기사 수와 축별 점수 (-1~1)."""

    count: int
    growth: float
    inflation: float
    risk: float


@dataclass(frozen=True)
class NewsState:
    """뉴스로 판단한 국면. 축마다 뉴스와 지표 중 무엇을 따랐는지 남긴다."""

    used: bool
    regime: str
    growth_up: bool
    inflation_up: bool
    growth_from: str
    inflation_from: str


@dataclass(frozen=True)
class WeightPlan:
    """목표, 제안, 지표만 쓴 제안 (모두 합계 1)."""

    target: np.ndarray
    proposed: np.ndarray
    indicator_only: np.ndarray


def aggregate(scored: Sequence[Scored]) -> NewsSignal:
    if not scored:
        return NewsSignal(0, 0.0, 0.0, 0.0)

    def axis(name: str) -> float:
        return float(np.mean([getattr(a, name) for a in scored])) / 2.0

    return NewsSignal(len(scored), axis("growth"), axis("inflation"), axis("risk"))


def news_state(signal: NewsSignal, indicator: IndicatorState) -> NewsState:
    """신호가 약한 축은 지표 판단을 그대로 쓴다."""
    if signal.count < rules.NEWS_MIN_ARTICLES:
        return NewsState(
            used=False,
            regime=indicator.regime,
            growth_up=indicator.growth_up,
            inflation_up=indicator.inflation_up,
            growth_from=FROM_INDICATOR,
            inflation_from=FROM_INDICATOR,
        )

    def decide(score: float, fallback: bool) -> tuple[bool, str]:
        if abs(score) > rules.NEWS_THRESHOLD:
            return score > 0, FROM_NEWS
        return fallback, FROM_INDICATOR

    growth_up, growth_from = decide(signal.growth, indicator.growth_up)
    inflation_up, inflation_from = decide(signal.inflation, indicator.inflation_up)
    return NewsState(
        used=True,
        regime=QUADRANT[(growth_up, inflation_up)],
        growth_up=growth_up,
        inflation_up=inflation_up,
        growth_from=growth_from,
        inflation_from=inflation_from,
    )


def plan_weights(current: np.ndarray, indicator: IndicatorState, news: NewsState) -> WeightPlan:
    """같은 출발 비중에서 뉴스를 반영한 제안과 지표만 쓴 제안을 함께 계산한다."""
    by_indicator = np.array(rules.REGIME_TARGETS[indicator.regime], dtype=float) / 100
    by_news = np.array(rules.REGIME_TARGETS[news.regime], dtype=float) / 100
    weight = rules.NEWS_WEIGHT if news.used else 0.0
    target = (1 - weight) * by_indicator + weight * by_news
    return WeightPlan(
        target=target,
        proposed=step_toward(current, target, rules.LIVE_MAX_STEP),
        indicator_only=step_toward(current, by_indicator, rules.LIVE_MAX_STEP),
    )
