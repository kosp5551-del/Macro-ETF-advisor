"""그날 뜨는 산업과 실적 서프라이즈·쇼크 정리. 외부 호출도 DB 도 모르는 순수 로직이다.

뜨는 산업: 그날 그 산업 기사 묶음 수가 앞선 며칠 평균보다 얼마나 많은지로 줄 세운다
(같은 사건을 여러 언론사가 써도 한 묶음이라 한 번만 센다).
"""

from collections import Counter

from app.news.classify import SHOCK, SURPRISE
from app.news.schemas import ClusterView, EarningsItem, IndustryTrend, TrendView

MIN_COUNT = 2  # 하루 한 건뿐인 산업은 "뜬다" 고 보지 않는다


def _url(c: ClusterView) -> str:
    return c.articles[0].url if c.articles else ""


def _earnings_item(c: ClusterView, label: str) -> EarningsItem:
    return EarningsItem(
        cluster_id=c.id,
        label=label,
        companies=c.companies,
        title=c.title,
        url=_url(c),
        region=c.region,
        published_at=c.published_at,
    )


class TrendAnalyzer:
    """하루치 묶음으로 뜨는 산업 목록과 실적 서프라이즈·쇼크·실적 공시 목록을 만든다."""

    def __init__(self, max_industries: int = 8, max_filings: int = 15) -> None:
        self.max_industries = max_industries
        self.max_filings = max_filings

    def build(
        self,
        *,
        day: str,
        today: list[ClusterView],
        previous: list[ClusterView],
        previous_days: int,
    ) -> TrendView:
        """today: 그날 묶음(뉴스+공시). previous: 그 앞 previous_days 일의 뉴스 묶음."""
        news = [c for c in today if c.kind == "news"]
        return TrendView(
            day=day,
            previous_days=previous_days,
            industries=self.industries(news, previous, previous_days),
            earnings=self.earnings(today),
        )

    def industries(
        self, news: list[ClusterView], previous: list[ClusterView], previous_days: int
    ) -> list[IndustryTrend]:
        counts = Counter(i for c in news for i in c.industries)
        before = Counter(i for c in previous if c.kind == "news" for i in c.industries)
        trends = []
        for name, count in counts.items():
            if count < MIN_COUNT:
                continue
            top = max(
                (c for c in news if name in c.industries),
                key=lambda c: (c.article_count, c.published_at),
            )
            trends.append(
                IndustryTrend(
                    name=name,
                    count=count,
                    previous_avg=round(before[name] / previous_days, 1) if previous_days else 0.0,
                    top_title=top.title,
                    top_url=_url(top),
                )
            )
        trends.sort(key=lambda t: (t.count - t.previous_avg, t.count, t.name), reverse=True)
        return trends[: self.max_industries]

    def earnings(self, today: list[ClusterView]) -> list[EarningsItem]:
        """서프라이즈 -> 쇼크 -> 실적 공시 순. 같은 안에서는 기사 많은 것, 최근 것 먼저."""
        news = [c for c in today if c.kind == "news" and c.earnings in (SURPRISE, SHOCK)]
        news.sort(
            key=lambda c: (c.earnings == SURPRISE, c.article_count, c.published_at), reverse=True
        )
        filings = [c for c in today if c.kind == "filing" and c.tag == "실적"]
        filings.sort(key=lambda c: c.published_at, reverse=True)
        return [_earnings_item(c, c.earnings) for c in news] + [
            _earnings_item(c, "실적 공시") for c in filings[: self.max_filings]
        ]
