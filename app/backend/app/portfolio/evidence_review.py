"""AI 설명을 인용 기사의 제목·요약과 AI 로 교차확인한다. 사람의 확인이 아니다.

기준과 방법: docs/verification/evidence_rubric.md (확인을 시작하기 전에 정했다)
실행
  uv run python -m app.portfolio.evidence_review prepare --until 2026-12-01 --output <입력 json>
  uv run python -m app.portfolio.evidence_review compare --until 2026-12-01 \
      --primary <주 평가 json> --secondary <보조 평가 json>
입력 파일에는 기사 글이 있으므로 커밋하지 않는다. compare 결과에는 판정과 번호만 담는다.
"""

import argparse
import json
import re
import sys
from collections import Counter
from collections.abc import Sequence
from pathlib import Path
from typing import Literal, Self

from pydantic import BaseModel, ConfigDict, model_validator

from app.core.config import ROOT, get_settings
from app.portfolio.records import ProposalRecordStore
from app.portfolio.review import ReviewIssue, ReviewRecordLoader, ReviewSampler

PRIMARY, SECONDARY = "Fable", "Sonnet"
RUBRIC = "docs/verification/evidence_rubric.md"
REPORT_DIR = ROOT / "docs" / "verification"

Related = Literal["yes", "no", "unclear"]
Verdict = Literal["supported", "partly", "not_found", "contradicted", "not_fact"]
NEEDS_EVIDENCE = ("supported", "partly", "contradicted")


class StrictModel(BaseModel):
    """형식이 다른 값을 고쳐 읽지 않는다."""

    model_config = ConfigDict(strict=True, extra="forbid")


class Sentence(StrictModel):
    id: str
    text: str


class Citation(StrictModel):
    id: str
    source: str
    title: str
    summary: str


class EvidenceItem(StrictModel):
    """평가자에게 주는 설명 하나와 인용 기사."""

    issue: int
    day: str
    title: str
    sentences: list[Sentence]
    citations: list[Citation]


class CitationRating(StrictModel):
    id: str
    related: Related


class SentenceRating(StrictModel):
    id: str
    verdict: Verdict
    evidence: list[str]
    reason: str

    @model_validator(mode="after")
    def check_evidence(self) -> Self:
        if (self.verdict in NEEDS_EVIDENCE) != bool(self.evidence):
            raise ValueError(f"{self.id}: 판정과 근거 번호가 맞지 않습니다")
        return self


class EvidenceRatings(StrictModel):
    """평가자 한 명의 답."""

    citations: list[CitationRating]
    sentences: list[SentenceRating]


class EvidenceInputBuilder:
    """표본의 설명을 문장으로 나누고 번호를 붙인다."""

    _END = re.compile(r"(?<=[.!?])\s+")

    def build(self, issues: Sequence[ReviewIssue]) -> list[EvidenceItem]:
        return [
            EvidenceItem(
                issue=n,
                day=issue.day,
                title=issue.title,
                sentences=[
                    Sentence(id=f"{n}-S{i}", text=text)
                    for i, text in enumerate(self._END.split(issue.explanation.strip()), 1)
                ],
                citations=[
                    Citation(id=f"{n}-C{i}", source=c.source, title=c.title, summary=c.summary)
                    for i, c in enumerate(issue.citations, 1)
                ],
            )
            for n, issue in enumerate(issues, 1)
        ]


class EvidenceRatingFile:
    """평가 파일을 읽는다. 빠지거나 잘못된 번호가 있으면 고치지 않고 멈춘다."""

    def load(self, path: Path, items: Sequence[EvidenceItem]) -> EvidenceRatings:
        ratings = EvidenceRatings.model_validate_json(path.read_bytes())
        citations = [c.id for item in items for c in item.citations]
        sentences = [s.id for item in items for s in item.sentences]
        if [c.id for c in ratings.citations] != citations:
            raise ValueError(f"{path.name}: 인용 번호가 입력과 다릅니다")
        if [s.id for s in ratings.sentences] != sentences:
            raise ValueError(f"{path.name}: 문장 번호가 입력과 다릅니다")
        for sentence in ratings.sentences:
            issue = sentence.id.split("-")[0]
            for evidence in sentence.evidence:
                if evidence not in citations or evidence.split("-")[0] != issue:
                    raise ValueError(f"{sentence.id}: 같은 설명의 인용 번호가 아닙니다")
        return ratings


class IssueJudge:
    """문장 판정으로 설명의 결과를 정한다. 순수 로직."""

    NO_FACT, CONTRADICTED = "확인할 사실 없음", "모순 있음"
    ALL, SOME, NONE = "모두 확인", "일부 확인", "확인하지 못함"

    def judge(self, verdicts: Sequence[Verdict]) -> str:
        facts = [v for v in verdicts if v != "not_fact"]
        if not facts:
            return self.NO_FACT
        if "contradicted" in facts:
            return self.CONTRADICTED
        if all(v == "supported" for v in facts):
            return self.ALL
        if "supported" in facts or "partly" in facts:
            return self.SOME
        return self.NONE


class EvidenceReport:
    """공개해도 되는 결과를 만든다. 기사·설명의 글과 평가 이유는 넣지 않는다."""

    def __init__(self, judge: IssueJudge | None = None) -> None:
        self.judge = judge or IssueJudge()

    def build(
        self,
        items: Sequence[EvidenceItem],
        primary: EvidenceRatings,
        secondary: EvidenceRatings,
    ) -> dict:
        first, second = self._rater(items, primary), self._rater(items, secondary)
        return {
            "kind": "AI 교차확인 (사람의 확인이 아님, 기사 원문이 아닌 제목·요약과 비교)",
            "rubric": RUBRIC,
            "raters": {"primary": PRIMARY, "secondary": SECONDARY},
            "human_checked": {"citations": 0, "explanations": 0},
            "primary": first,
            "secondary": second,
            "agreement": {
                name: {
                    "same": sum(first[name][key] == second[name][key] for key in first[name]),
                    "total": len(first[name]),
                }
                for name in ("citations", "sentences", "issues")
            },
        }

    def _rater(self, items: Sequence[EvidenceItem], ratings: EvidenceRatings) -> dict:
        citations = {c.id: c.related for c in ratings.citations}
        sentences = {s.id: s.verdict for s in ratings.sentences}
        issues = {
            str(item.issue): self.judge.judge([sentences[s.id] for s in item.sentences])
            for item in items
        }
        return {
            "counts": {
                "citations": dict(Counter(citations.values())),
                "sentences": dict(Counter(sentences.values())),
                "issues": dict(Counter(issues.values())),
            },
            "citations": citations,
            "sentences": sentences,
            "issues": issues,
        }


def _items(until: str) -> list[EvidenceItem]:
    root = (ROOT / get_settings().macro_etf_dir).resolve()
    records = ReviewRecordLoader(ProposalRecordStore(root)).load(until)
    return EvidenceInputBuilder().build(ReviewSampler().sample(records).issues)


def _prepare(until: str, output: Path) -> None:
    items = _items(until)
    text = json.dumps([i.model_dump() for i in items], ensure_ascii=False, indent=1)
    output.write_text(text, encoding="utf-8", newline="\n")
    sentences = sum(len(i.sentences) for i in items)
    citations = sum(len(i.citations) for i in items)
    print(f"설명 {len(items)}개, 문장 {sentences}개, 인용 {citations}건")


def _compare(until: str, primary: Path, secondary: Path) -> None:
    output = REPORT_DIR / f"evidence_review_{until}.json"
    if output.exists():
        raise FileExistsError(f"이미 있는 결과는 덮어쓰지 않습니다: {output}")
    items, files = _items(until), EvidenceRatingFile()
    report = EvidenceReport().build(items, files.load(primary, items), files.load(secondary, items))
    text = json.dumps(report, ensure_ascii=False, indent=1) + "\n"
    output.write_text(text, encoding="utf-8", newline="\n")
    print(PRIMARY, json.dumps(report["primary"]["counts"], ensure_ascii=False))
    print(SECONDARY, json.dumps(report["secondary"]["counts"], ensure_ascii=False))
    print("일치", json.dumps(report["agreement"], ensure_ascii=False))
    print(output)


def main() -> int:
    if sys.stdout is not None:
        sys.stdout.reconfigure(encoding="utf-8")
    parser = argparse.ArgumentParser(description="AI 설명과 인용 기사의 교차확인")
    commands = parser.add_subparsers(dest="command", required=True)
    prepare = commands.add_parser("prepare", help="평가자에게 줄 입력 파일 만들기")
    prepare.add_argument("--output", required=True, type=Path)
    compare = commands.add_parser("compare", help="두 평가를 정리하고 비교")
    compare.add_argument("--primary", required=True, type=Path)
    compare.add_argument("--secondary", required=True, type=Path)
    for command in (prepare, compare):
        command.add_argument("--until", required=True, help="검증표를 만든 날짜 (YYYY-MM-DD)")
    args = parser.parse_args()
    try:
        if args.command == "prepare":
            _prepare(args.until, args.output)
        else:
            _compare(args.until, args.primary, args.secondary)
    except (ValueError, OSError) as exc:
        print(f"만들지 못했습니다: {exc}")
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
