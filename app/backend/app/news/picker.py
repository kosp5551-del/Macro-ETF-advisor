"""하루치 뉴스 묶음 가운데 화면에 보여주고 요약할 것 고르기. 외부 호출도 DB 도 모르는 순수 로직이다.

중요도는 결정적 점수로 매긴다 (LLM 을 쓰지 않는다):
- 여러 언론사가 같은 사건을 다뤘으면 중요하다 (언론사 수, 5곳까지).
- 실적 서프라이즈·쇼크, 실적·수주 기사는 더 본다.
- 회사·산업·거시 주제가 붙은 기사, 발췌가 있는 기사를 조금 더 본다.
- 이미 요약한 묶음은 조금 더 남긴다 (다시 골라도 요약 호출을 새로 쓰지 않게).

읽은 묶음은 고르지 않는다. 읽음 표시를 하면 그 자리를 다음 순위의 안 읽은 묶음이 채워,
화면에는 늘 안 읽은 거시·기업 묶음이 macro 개, company 개씩 남는다 (후보가 모자라지 않으면).
"""

from dataclasses import dataclass
from datetime import datetime

from app.news.classify import MACRO


@dataclass(frozen=True)
class PickCandidate:
    """고를 후보 묶음 하나의 점수 재료."""

    cluster_id: int
    section: str
    publishers: int  # 이 사건을 다룬 서로 다른 언론사 수
    earnings: str
    tag: str
    companies: int
    industries: int
    macros: int
    has_excerpt: bool
    summarized: bool
    published_at: datetime
    read: bool = False


class DailyPicker:
    """하루치 안 읽은 묶음에서 거시·기업을 따로 중요한 순으로 macro 개, company 개씩 고른다."""

    def __init__(self, macro: int = 30, company: int = 30) -> None:
        self.macro = macro
        self.company = company

    @staticmethod
    def score(c: PickCandidate) -> int:
        score = 3 * min(c.publishers, 5)
        score += 6 if c.earnings else 0
        score += 2 if c.tag in ("실적", "수주") else 0
        score += 2 if c.companies else 0
        score += 1 if c.industries else 0
        score += min(c.macros, 2)
        score += 1 if c.has_excerpt else 0
        score += 3 if c.summarized else 0
        return score

    def pick(self, candidates: list[PickCandidate]) -> list[int]:
        """고른 묶음 번호들 (중요한 순). 읽은 묶음은 빠진다."""
        ranked = sorted(
            (c for c in candidates if not c.read),
            key=lambda c: (self.score(c), c.published_at, c.cluster_id),
            reverse=True,
        )
        macro = [c for c in ranked if c.section == MACRO][: self.macro]
        company = [c for c in ranked if c.section != MACRO][: self.company]
        chosen = macro + company
        order = {c.cluster_id: i for i, c in enumerate(ranked)}
        return sorted((c.cluster_id for c in chosen), key=order.__getitem__)
