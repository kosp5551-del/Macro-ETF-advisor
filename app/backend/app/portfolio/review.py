"""AI 답을 사람이 확인할 표본을 뽑는다. 같은 기록과 같은 시드면 같은 표본이 나온다.

실행: uv run python -m app.portfolio.review --until 2026-12-01
기사 판정 표본은 쓸 만한 요약이 있는 기사에서만 뽑는다. 매일 실행도 2026-12-02 부터 그런 기사만
AI 에 보낸다 (Macro-ETF 의 news/feeds.py 와 같은 기준).
기사 제목·요약은 언론사 콘텐츠라 결과 파일은 커밋하지 않는 data/verification/ 에 만든다.
"""

import argparse
import random
import re
import sys
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from app.core.config import ROOT, get_settings
from app.portfolio.records import ProposalRecordStore

SEED = "macro-etf-review-v1"
ISSUES_PER_DAY = 2
MIN_SUMMARY_LETTERS = 20  # 머리말과 문장부호를 뺀 글자 수
_NON_WORD = re.compile(r"[\W_]+")
_AGENCY_LEAD = re.compile(r"^\([^)]{1,30}=연합뉴스\)\s*(?:\S+\s+){1,6}?=\s*")
OUTPUT_DIR = ROOT / "data" / "verification"

Record = dict[str, Any]


def has_usable_summary(title: str, summary: str) -> bool:
    """제목 말고도 읽을 내용이 있는가. 기준은 Macro-ETF 의 feeds.has_usable_summary 와 같다."""
    body = _NON_WORD.sub("", _AGENCY_LEAD.sub("", summary)).lower()
    return len(body) >= MIN_SUMMARY_LETTERS and body != _NON_WORD.sub("", title).lower()


@dataclass(frozen=True)
class AiAnswer:
    """일일 실행에서 AI 가 기사에 매긴 답. 제외한 기사는 relevant=False 이고 점수가 없다."""

    relevant: bool
    growth: int | None = None
    inflation: int | None = None
    risk: int | None = None
    summary: str = ""


@dataclass(frozen=True)
class SourceArticle:
    """AI 가 본 기사 정보."""

    day: str
    source: str
    title: str
    summary: str
    link: str


@dataclass(frozen=True)
class ReviewArticle:
    """사람이 판정할 기사와 가려 둘 AI 답."""

    article: SourceArticle
    answer: AiAnswer
    stratum: str


@dataclass(frozen=True)
class ReviewIssue:
    """AI 가 쓴 주요 이슈와 인용한 기사."""

    day: str
    title: str
    explanation: str
    citations: tuple[SourceArticle, ...]


@dataclass(frozen=True)
class ReviewSample:
    """검증표 한 벌에 넣을 표본."""

    days: tuple[str, ...]
    articles: tuple[ReviewArticle, ...]
    issues: tuple[ReviewIssue, ...]


@dataclass(frozen=True)
class Stratum:
    """하루에 count 건을 뽑을 기사 종류."""

    name: str
    count: int
    matches: Callable[[AiAnswer], bool]


# 점수가 대부분 0이라, 무작위로만 뽑으면 일치율이 부풀려진다. 종류별로 정해진 수를 뽑는다.
STRATA = (
    Stratum("성장·물가 점수 있음", 2, lambda a: a.relevant and bool(a.growth or a.inflation)),
    Stratum(
        "위험 점수만 있음",
        1,
        lambda a: a.relevant and not (a.growth or a.inflation) and bool(a.risk),
    ),
    Stratum("모두 0점", 1, lambda a: a.relevant and not (a.growth or a.inflation or a.risk)),
    Stratum("AI가 제외", 2, lambda a: not a.relevant),
)


class ReviewSampler:
    """기록에서 종류별로 무작위 표본을 뽑는다. 결과를 보고 고르지 않도록 시드를 고정한다."""

    def __init__(self, seed: str = SEED, strata: tuple[Stratum, ...] = STRATA) -> None:
        self.seed = seed
        self.strata = strata

    def sample(self, records: list[Record]) -> ReviewSample:
        picked: list[ReviewArticle] = []
        issues: list[ReviewIssue] = []
        links: set[str] = set()  # 여러 날에 나온 같은 기사를 두 번 묻지 않는다
        for rec in records:
            for item in self._articles(rec, links):
                picked.append(item)
                links.add(item.article.link)
            issues += self._issues(rec)
        # 순서로 기사 종류를 짐작할 수 없게 섞는다
        self._random("order").shuffle(picked)
        return ReviewSample(tuple(r["date"] for r in records), tuple(picked), tuple(issues))

    def _articles(self, rec: Record, used: set[str]) -> list[ReviewArticle]:
        day = rec["date"]
        scored = {a["sid"]: a for a in rec["scored"]}
        seen = set(used)
        pool = []
        for raw in sorted(rec["articles"], key=lambda a: a["sid"]):
            if not has_usable_summary(raw["title"], raw.get("summary") or ""):
                continue
            if raw["link"] not in seen:
                seen.add(raw["link"])
                pool.append((self._source(day, raw), self._answer(scored.get(raw["sid"]))))
        out = []
        for stratum in self.strata:
            matched = [(a, answer) for a, answer in pool if stratum.matches(answer)]
            if len(matched) < stratum.count:
                raise ValueError(f"{day}: '{stratum.name}' 기사가 {stratum.count}건보다 적습니다")
            chosen = self._random(day, stratum.name).sample(matched, stratum.count)
            out += [ReviewArticle(article, answer, stratum.name) for article, answer in chosen]
        return out

    def _issues(self, rec: Record) -> list[ReviewIssue]:
        day = rec["date"]
        by_id = {a["sid"]: a for a in rec["articles"]}
        found = [
            ReviewIssue(
                day=day,
                title=issue["title"],
                explanation=issue["explanation"],
                citations=tuple(
                    self._source(day, by_id[i]) for i in issue["article_ids"] if i in by_id
                ),
            )
            for issue in (rec.get("briefing") or {}).get("key_issues", [])
        ]
        if len(found) < ISSUES_PER_DAY:
            raise ValueError(f"{day}: 주요 이슈가 {ISSUES_PER_DAY}개보다 적습니다")
        return self._random(day, "issues").sample(found, ISSUES_PER_DAY)

    def _random(self, *parts: str) -> random.Random:
        return random.Random("|".join((self.seed, *parts)))

    @staticmethod
    def _source(day: str, raw: Record) -> SourceArticle:
        return SourceArticle(
            day=day,
            source=raw["source"],
            title=raw["title"],
            summary=raw.get("summary") or "",
            link=raw["link"],
        )

    @staticmethod
    def _answer(scored: Record | None) -> AiAnswer:
        if scored is None:
            return AiAnswer(relevant=False)
        return AiAnswer(
            relevant=True,
            growth=scored["growth"],
            inflation=scored["inflation"],
            risk=scored["risk"],
            summary=scored["ai_summary"],
        )


class ReviewRecordLoader:
    """표본을 뽑을 날짜의 기록을 읽는다."""

    def __init__(self, store: ProposalRecordStore) -> None:
        self.store = store

    def load(self, until: str) -> list[Record]:
        """until 까지 AI 분석이 있는 날의 기록. 분석 원본이 하나라도 없으면 멈춘다."""
        log = self.store.log()
        if log.empty:
            raise ValueError("제안 기록이 없습니다. MACRO_ETF_DIR 설정을 확인하세요.")
        rows = log[(log["date"] <= until) & (log["mode"] == "online")]
        records = []
        for day in rows["date"]:
            rec = self.store.analysis(day)
            if rec is None:
                raise ValueError(f"{day}의 분석 원본이 없습니다.")
            records.append(rec)
        if not records:
            raise ValueError(f"{until}까지 AI 분석 기록이 없습니다.")
        return records


def main() -> int:
    from app.portfolio.review_workbook import ReviewWorkbookWriter

    if sys.stdout is not None:
        sys.stdout.reconfigure(encoding="utf-8")
    parser = argparse.ArgumentParser(description="AI 답을 사람이 확인하는 검증표 만들기")
    parser.add_argument("--until", required=True, help="이 날짜까지의 기록 (YYYY-MM-DD)")
    until = parser.parse_args().until

    root = (ROOT / get_settings().macro_etf_dir).resolve()
    path = OUTPUT_DIR / f"AI_검증표_{until}_요약있는기사.xlsx"
    try:
        records = ReviewRecordLoader(ProposalRecordStore(root)).load(until)
        sample = ReviewSampler().sample(records)
        ReviewWorkbookWriter().write(sample, path)
    except (ValueError, FileExistsError) as exc:
        print(f"만들지 못했습니다: {exc}")
        return 1
    citations = sum(len(i.citations) for i in sample.issues)
    print(f"기사 {len(sample.articles)}건, 이슈 {len(sample.issues)}개 (인용 {citations}건)")
    print(f"기록: {', '.join(sample.days)}")
    print(Path(path))
    return 0


if __name__ == "__main__":
    sys.exit(main())
