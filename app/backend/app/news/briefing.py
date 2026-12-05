"""아침 브리핑 만들기. 외부 호출도 DB 도 모르는 순수 로직이다 (재료는 부르는 쪽이 넘긴다)."""

from datetime import datetime

from app.news.classify import COMPANY, MACRO
from app.news.schemas import (
    BriefingItem,
    BriefingSection,
    BriefingView,
    ClusterView,
    TrendView,
)

PER_SECTION = 5
INDUSTRY_ITEMS = 5
EARNINGS_ITEMS = 6


def _rank(c: ClusterView) -> tuple:
    """실적 서프라이즈·쇼크 > 요약된 것 > 기사 많이 붙은 것 > 최근 것."""
    return (bool(c.earnings), c.summary_status == "done", c.article_count, c.published_at)


def _item(c: ClusterView) -> BriefingItem:
    line = c.summary.lines[0] if c.summary and c.summary.lines else ""
    url = c.articles[0].url if c.articles else ""
    return BriefingItem(title=c.title, line=line, url=url, important=c.important)


class BriefingBuilder:
    """뜨는 산업 · 실적 서프라이즈·쇼크 · 밤사이 미국 · 거시 · 기업 소식을 한 장으로 정리한다."""

    def build(
        self,
        *,
        day: str,
        now: datetime,
        trend: TrendView,
        recent: list[ClusterView],
        overnight: list[ClusterView],
    ) -> BriefingView:
        """trend: 지난 24시간 흐름. recent: 지난 24시간 주요 뉴스. overnight: 밤사이 주요 뉴스."""
        sections = [self._industries(trend), self._earnings(trend)]
        shown: set[int] = set()

        def top(clusters: list[ClusterView]) -> list[BriefingItem]:
            picked = [c for c in sorted(clusters, key=_rank, reverse=True) if c.id not in shown]
            picked = picked[:PER_SECTION]
            shown.update(c.id for c in picked)
            return [_item(c) for c in picked]

        sections.append(
            BriefingSection(
                heading="밤사이 미국", items=top([c for c in overnight if c.region == "US"])
            )
        )
        sections.append(
            BriefingSection(heading="거시", items=top([c for c in recent if c.section == MACRO]))
        )
        sections.append(
            BriefingSection(heading="기업", items=top([c for c in recent if c.section == COMPANY]))
        )
        return BriefingView(
            day=day, created_at=now, sections=sections, text=self.text(day, sections)
        )

    @staticmethod
    def _industries(trend: TrendView) -> BriefingSection:
        items = [
            BriefingItem(
                title=f"{t.name} · 기사 {t.count}건 (앞선 {trend.previous_days}일 평균 "
                f"{t.previous_avg:g}건)",
                line=t.top_title,
                url=t.top_url,
            )
            for t in trend.industries[:INDUSTRY_ITEMS]
        ]
        return BriefingSection(heading="뜨는 산업", items=items)

    @staticmethod
    def _earnings(trend: TrendView) -> BriefingSection:
        items = [
            BriefingItem(
                title=f"[{e.label}] {e.title}",
                line=", ".join(e.companies),
                url=e.url,
                important=e.label != "실적 공시",
            )
            for e in trend.earnings[:EARNINGS_ITEMS]
        ]
        return BriefingSection(heading="실적 서프라이즈·쇼크", items=items)

    @staticmethod
    def text(day: str, sections: list[BriefingSection]) -> str:
        """알림으로 보낼 글."""
        lines = [f"[아침 브리핑] {day}"]
        for section in sections:
            lines.append(f"\n■ {section.heading}")
            if not section.items:
                lines.append("- 새 소식 없음")
            for item in section.items:
                lines.append(f"- {item.title}")
                if item.line:
                    lines.append(f"  {item.line}")
                if item.url:
                    lines.append(f"  {item.url}")
        return "\n".join(lines)
