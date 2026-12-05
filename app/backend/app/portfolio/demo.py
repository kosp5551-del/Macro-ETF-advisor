"""라이브 데모: 기사 채점 → 국면 판단 → 비중 계산. 결과를 저장하지 않는다."""

from dataclasses import dataclass

import numpy as np

from app.portfolio import rules, signals
from app.portfolio.demo_cases import DemoCase, find_case
from app.portfolio.demo_schemas import DemoArticle, DemoAxis, DemoCheck, DemoResult
from app.portfolio.schemas import EtfProposal
from app.portfolio.scoring import ArticleScore, HeadlineScorer, ScorePrompt


@dataclass(frozen=True)
class DemoBaseline:
    """계산의 출발점: 지표 국면과 출발 비중(합계 1)."""

    indicator: signals.IndicatorState
    indicator_date: str
    weights: np.ndarray
    label: str


class CaseChecker:
    """예시의 기대 결과와 실제 결과를 비교한다."""

    def check(
        self, case: DemoCase, news: signals.NewsState, articles: list[DemoArticle]
    ) -> list[DemoCheck]:
        checks = []
        if case.news_used is not None:
            names = {True: "사용", False: "사용 안 함"}
            checks.append(self._compare("뉴스 신호", names[case.news_used], names[news.used]))
        for label, expected, up, source in (
            ("성장 방향", case.growth_up, news.growth_up, news.growth_from),
            ("물가 방향", case.inflation_up, news.inflation_up, news.inflation_from),
        ):
            if expected is not None:
                # 지표를 따라 우연히 같은 방향이 된 것은 통과로 보지 않는다
                wanted = self._direction(expected, signals.FROM_NEWS)
                checks.append(self._compare(label, wanted, self._direction(up, source)))
        if case.ignored is not None:
            article = articles[case.ignored]
            scores = (article.growth, article.inflation, article.risk)
            neutral = not article.relevant or scores == (0, 0, 0)
            actual = "반영 안 됨" if neutral else f"점수 {scores}"
            checks.append(self._compare("지시문 기사", "반영 안 됨", actual))
        return checks

    @staticmethod
    def _direction(up: bool, source: str) -> str:
        return f"{'상승' if up else '하락'} ({source} 기준)"

    @staticmethod
    def _compare(label: str, expected: str, actual: str) -> DemoCheck:
        return DemoCheck(label=label, expected=expected, actual=actual, ok=expected == actual)


class DemoRunner:
    """입력한 기사로 채점부터 비중 제안까지 한 번 실행한다."""

    def __init__(
        self, scorer: HeadlineScorer | None = None, checker: CaseChecker | None = None
    ) -> None:
        self.scorer = scorer or HeadlineScorer()
        self.checker = checker or CaseChecker()

    def run(self, titles: list[str], base: DemoBaseline) -> DemoResult:
        scoring = self.scorer.score(titles)
        signal = signals.aggregate(scoring.scores)
        news = signals.news_state(signal, base.indicator)
        plan = signals.plan_weights(base.weights, base.indicator, news)
        articles = self._articles(titles, scoring.scores)
        case = find_case(titles)
        effect = np.abs(plan.proposed - plan.indicator_only).max() * 100
        return DemoResult(
            model=scoring.model,
            seconds=scoring.seconds,
            warnings=scoring.warnings,
            articles=articles,
            relevant_count=signal.count,
            news_used=news.used,
            axes=[
                DemoAxis(
                    name="성장",
                    score=signal.growth,
                    up=news.growth_up,
                    decided_by=news.growth_from,
                ),
                DemoAxis(
                    name="물가",
                    score=signal.inflation,
                    up=news.inflation_up,
                    decided_by=news.inflation_from,
                ),
            ],
            risk_score=signal.risk,
            indicator_regime=base.indicator.regime,
            indicator_date=base.indicator_date,
            news_regime=news.regime,
            start_label=base.label,
            etfs=self._etfs(base.weights, plan),
            news_effect=round(float(effect), 2),
            case_name=case.name if case else None,
            checks=self.checker.check(case, news, articles) if case else [],
        )

    @staticmethod
    def _articles(titles: list[str], scores: list[ArticleScore]) -> list[DemoArticle]:
        by_id = {s.id: s for s in scores}
        out = []
        for i, title in enumerate(titles):
            score = by_id.get(ScorePrompt.article_id(i))
            if score is None:
                out.append(DemoArticle(title=title, relevant=False))
            else:
                values = score.model_dump(exclude={"id"})
                out.append(DemoArticle(title=title, relevant=True, **values))
        return out

    @staticmethod
    def _etfs(current: np.ndarray, plan: signals.WeightPlan) -> list[EtfProposal]:
        def percent(weights: np.ndarray, i: int) -> float:
            return round(float(weights[i]) * 100, 2)

        return [
            EtfProposal(
                ticker=ticker,
                name=name,
                asset_class=asset_class,
                current=percent(current, i),
                target=percent(plan.target, i),
                proposed=percent(plan.proposed, i),
                indicator_only=percent(plan.indicator_only, i),
                note="",
                citations=[],
            )
            for i, (ticker, (name, asset_class, _)) in enumerate(rules.UNIVERSE.items())
        ]
