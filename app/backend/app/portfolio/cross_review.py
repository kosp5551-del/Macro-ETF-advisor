"""AI 교차평가를 기존 AI 답과 비교한다. 사람의 검증이 아니다.

기준과 방법: docs/verification/literature_rubric.md (평가를 시작하기 전에 정했다)
실행: uv run python -m app.portfolio.cross_review --until 2026-12-01 \
        --primary <주 평가 json> --secondary <보조 평가 json>
결과
- docs/verification/cross_review_<날짜>.json : 점수와 일치율만 담는다 (기사 글과 평가 이유는 없음)
- data/verification/AI_검증표_<날짜>_AI교차평가.xlsx : 주 평가만 넣은 검증표 (커밋하지 않음)
"""

import argparse
import json
import sys
from collections.abc import Sequence
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Literal, Self

from openpyxl import load_workbook
from openpyxl.cell.cell import ILLEGAL_CHARACTERS_RE
from openpyxl.worksheet.worksheet import Worksheet
from pydantic import BaseModel, ConfigDict, TypeAdapter, model_validator

from app.core.config import ROOT, get_settings
from app.portfolio.records import ProposalRecordStore
from app.portfolio.review import (
    OUTPUT_DIR,
    AiAnswer,
    ReviewArticle,
    ReviewRecordLoader,
    ReviewSampler,
)
from app.portfolio.review_workbook import (
    COMPARE,
    EVIDENCE,
    FIRST_ROW,
    GUIDE,
    HEADER_ROW,
    JUDGE,
    RESULT,
)

AXES = ("growth", "inflation", "risk")
PRIMARY, SECONDARY = "Fable", "Sonnet"
RUBRIC = "docs/verification/literature_rubric.md"
REPORT_DIR = ROOT / "docs" / "verification"
Score = Literal[-2, -1, 0, 1, 2]


class Rating(BaseModel):
    """교차평가자가 기사 하나에 매긴 답."""

    model_config = ConfigDict(strict=True, extra="forbid")

    id: int
    relevant: bool
    growth: Score | None
    inflation: Score | None
    risk: Score | None
    reason: str

    @model_validator(mode="after")
    def check_scores(self) -> Self:
        missing = [getattr(self, axis) is None for axis in AXES]
        if self.relevant and any(missing):
            raise ValueError("관련 있는 기사에는 점수 세 개가 모두 있어야 합니다")
        if not self.relevant and not all(missing):
            raise ValueError("관련 없는 기사에는 점수가 없어야 합니다")
        return self


class RatingFile:
    """평가 파일을 읽는다. 형식이 틀리면 고치지 않고 멈춘다."""

    def load(self, path: Path, count: int) -> list[Rating]:
        raw = path.read_bytes()
        ratings = TypeAdapter(list[Rating]).validate_json(raw)
        if [r.id for r in ratings] != list(range(1, count + 1)):
            raise ValueError(f"{path.name}: 기사 번호가 1부터 {count}까지 순서대로 있어야 합니다")
        return ratings


@dataclass(frozen=True)
class AxisAgreement:
    """둘 다 관련 있다고 본 기사에서 점수 축 하나의 일치."""

    compared: int
    same_direction: int
    exact: int
    first_zero: int  # 첫째 평가가 0점인 수. 상대가 모두 0점이라고 답했을 때의 일치 수와 같다


@dataclass(frozen=True)
class Agreement:
    """평가 두 벌의 일치. 계산 방법은 검증표의 엑셀 수식과 같다."""

    articles: int
    same_relevance: int
    only_first_relevant: int
    only_second_relevant: int
    axes: dict[str, AxisAgreement]


Answer = Rating | AiAnswer


class AgreementCalculator:
    """평가 두 벌을 기사 순서대로 비교한다. 순수 로직."""

    def compare(self, first: Sequence[Answer], second: Sequence[Answer]) -> Agreement:
        pairs = list(zip(first, second, strict=True))
        both = [(a, b) for a, b in pairs if a.relevant and b.relevant]
        return Agreement(
            articles=len(pairs),
            same_relevance=sum(a.relevant == b.relevant for a, b in pairs),
            only_first_relevant=sum(a.relevant and not b.relevant for a, b in pairs),
            only_second_relevant=sum(b.relevant and not a.relevant for a, b in pairs),
            axes={axis: self._axis(both, axis) for axis in AXES},
        )

    def _axis(self, both: list[tuple[Answer, Answer]], axis: str) -> AxisAgreement:
        scores = [(getattr(a, axis), getattr(b, axis)) for a, b in both]
        return AxisAgreement(
            compared=len(scores),
            same_direction=sum(self._sign(x) == self._sign(y) for x, y in scores),
            exact=sum(x == y for x, y in scores),
            first_zero=sum(x == 0 for x, _ in scores),
        )

    @staticmethod
    def _sign(score: int) -> int:
        return (score > 0) - (score < 0)


class CrossReviewReport:
    """공개해도 되는 결과를 만든다. 기사 글과 평가 이유는 넣지 않는다."""

    def __init__(self, calculator: AgreementCalculator | None = None) -> None:
        self.calculator = calculator or AgreementCalculator()

    def build(
        self,
        articles: Sequence[ReviewArticle],
        primary: list[Rating],
        secondary: list[Rating],
    ) -> dict:
        original = [item.answer for item in articles]
        rows = [
            {
                "id": a.id,
                "day": item.article.day,
                "stratum": item.stratum,
                "original": self._scores(item.answer),
                "primary": self._scores(a),
                "secondary": self._scores(b),
            }
            for item, a, b in zip(articles, primary, secondary, strict=True)
        ]
        compare = self.calculator.compare
        return {
            "kind": "AI 교차평가 (사람의 검증이 아님)",
            "rubric": RUBRIC,
            "raters": {"original": "Opus", "primary": PRIMARY, "secondary": SECONDARY},
            "primary_vs_original": asdict(compare(primary, original)),
            "secondary_vs_original": asdict(compare(secondary, original)),
            "primary_vs_secondary": asdict(compare(primary, secondary)),
            "articles": rows,
        }

    @staticmethod
    def _scores(answer: Answer) -> dict[str, bool | int | None]:
        return {name: getattr(answer, name) for name in ("relevant", *AXES)}


class CrossReviewWorkbook:
    """빈 검증표의 사본에 주 평가를 넣고, 사람의 판정으로 보이지 않게 표시를 바꾼다."""

    GUIDE_NOTE = (
        f"1번은 사람이 아니라 AI({PRIMARY})가 논문을 참고한 기준으로 평가했습니다. "
        "사람은 2번의 '요약 판정'과 3번만 채웁니다."
    )
    # 안내와 결과 시트의 글에서 사람의 판정이라는 표현을 바꾼다
    WORDS = (
        ("나와 AI의", "교차평가와 기존 AI의"),
        ("내가 0점 준 수", "교차평가 0점 수"),
        ("(나: ", "(교차평가: "),
        (", AI: ", ", 기존 AI: "),
        ("사람의 판정도 정답은 아닙니다.", "AI 교차평가는 정답도, 사람의 검증도 아닙니다."),
    )

    def write(
        self,
        source: Path,
        target: Path,
        articles: Sequence[ReviewArticle],
        ratings: list[Rating],
    ) -> None:
        if target.exists():
            raise FileExistsError(f"이미 있는 파일은 덮어쓰지 않습니다: {target}")
        book = load_workbook(source)
        judge = book[JUDGE]
        for offset, (item, rating) in enumerate(zip(articles, ratings, strict=True)):
            row = FIRST_ROW + offset
            if judge[f"D{row}"].value != item.article.title:
                raise ValueError(f"{rating.id}번 기사가 검증표의 기사와 다릅니다")
            cells = [judge.cell(row, column) for column in range(7, 12)]
            if any(cell.value is not None for cell in cells):
                raise ValueError("이미 판정이 있는 검증표에는 교차평가를 넣지 않습니다")
            relevant = "예" if rating.relevant else "아니오"
            values = (relevant, rating.growth, rating.inflation, rating.risk)
            for cell, value in zip(cells, values, strict=False):
                cell.value = value
            cells[4].value = ILLEGAL_CHARACTERS_RE.sub("", rating.reason)
            cells[4].data_type = "s"  # = 로 시작해도 수식이 되지 않게 한다
        self._relabel(book[GUIDE], book[JUDGE], book[COMPARE], book[RESULT])
        book.active = book.sheetnames.index(COMPARE)
        for sheet in book.worksheets:
            sheet.sheet_view.tabSelected = sheet.title == COMPARE
        target.parent.mkdir(parents=True, exist_ok=True)
        book.save(target)

    def _relabel(
        self, guide: Worksheet, judge: Worksheet, compare: Worksheet, result: Worksheet
    ) -> None:
        guide["A1"] = "AI 답 검증표 (AI 교차평가)"
        guide["A2"] = self.GUIDE_NOTE
        steps = {
            "0. ": "0. 합격 기준은 교차평가 전에 정했으므로 바꾸지 않습니다.",
            "1. ": f"1. '{JUDGE}' 시트는 AI({PRIMARY})가 평가했습니다. 고치지 마세요.",
            "2. ": f"2. '{COMPARE}' 시트에서 AI 요약이 제목·요약과 맞는지 사람이 판정합니다.",
            "3. ": f"3. '{EVIDENCE}' 시트에서 AI 설명을 인용한 기사 원문과 사람이 대조합니다.",
        }
        for row in range(1, guide.max_row + 1):
            text = guide.cell(row, 1).value
            if isinstance(text, str) and text[:3] in steps:
                guide.cell(row, 1).value = steps[text[:3]]
        judge["A1"] = f"1. 기사 판정 (AI 교차평가: {PRIMARY}, 사람의 판정이 아님)"
        judge["A2"] = "이 시트는 고치지 마세요. 메모는 교차평가를 한 AI가 적은 이유입니다."
        for cell in compare[HEADER_ROW]:
            if isinstance(cell.value, str) and cell.value.startswith("내 "):
                cell.value = cell.value.replace("내 ", "교차평가 ", 1)
        for sheet in (guide, result):
            for row in sheet.iter_rows():
                for cell in row:
                    if isinstance(cell.value, str) and not cell.value.startswith("="):
                        for old, new in self.WORDS:
                            cell.value = cell.value.replace(old, new)


def main() -> int:
    if sys.stdout is not None:
        sys.stdout.reconfigure(encoding="utf-8")
    parser = argparse.ArgumentParser(description="AI 교차평가를 기존 AI 답과 비교")
    parser.add_argument("--until", required=True, help="검증표를 만든 날짜 (YYYY-MM-DD)")
    parser.add_argument("--primary", required=True, type=Path, help=f"{PRIMARY} 평가 파일")
    parser.add_argument("--secondary", required=True, type=Path, help=f"{SECONDARY} 평가 파일")
    args = parser.parse_args()

    root = (ROOT / get_settings().macro_etf_dir).resolve()
    source = OUTPUT_DIR / f"AI_검증표_{args.until}_요약있는기사.xlsx"
    workbook = OUTPUT_DIR / f"AI_검증표_{args.until}_AI교차평가.xlsx"
    output = REPORT_DIR / f"cross_review_{args.until}.json"
    try:
        if output.exists():
            raise FileExistsError(f"이미 있는 결과는 덮어쓰지 않습니다: {output}")
        records = ReviewRecordLoader(ProposalRecordStore(root)).load(args.until)
        articles = ReviewSampler().sample(records).articles
        files = RatingFile()
        primary = files.load(args.primary, len(articles))
        secondary = files.load(args.secondary, len(articles))
        report = CrossReviewReport().build(articles, primary, secondary)
        CrossReviewWorkbook().write(source, workbook, articles, primary)
    except (ValueError, OSError) as exc:
        print(f"만들지 못했습니다: {exc}")
        return 1
    text = json.dumps(report, ensure_ascii=False, indent=1) + "\n"
    output.write_text(text, encoding="utf-8", newline="\n")
    for name in ("primary_vs_original", "secondary_vs_original", "primary_vs_secondary"):
        print(name, json.dumps(report[name], ensure_ascii=False))
    print(workbook)
    print(output)
    return 0


if __name__ == "__main__":
    sys.exit(main())
