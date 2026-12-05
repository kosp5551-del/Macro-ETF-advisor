"""AI 교차평가: 파일 검사, 일치 계산, 공개 결과, 검증표 표시. 지어낸 평가만 쓴다."""

import json

import pytest
from openpyxl import load_workbook

from app.portfolio.cross_review import (
    AgreementCalculator,
    CrossReviewReport,
    CrossReviewWorkbook,
    Rating,
    RatingFile,
)
from app.portfolio.review import (
    AiAnswer,
    ReviewArticle,
    ReviewIssue,
    ReviewSample,
    SourceArticle,
)
from app.portfolio.review_workbook import (
    COMPARE,
    GUIDE,
    JUDGE,
    RESULT,
    ReviewWorkbookWriter,
)


def rating(i: int, scores: tuple[int, int, int] | None, reason: str = "비밀 이유") -> Rating:
    growth, inflation, risk = scores or (None, None, None)
    return Rating(
        id=i,
        relevant=scores is not None,
        growth=growth,
        inflation=inflation,
        risk=risk,
        reason=reason,
    )


def article(i: int, scores: tuple[int, int, int] | None) -> ReviewArticle:
    answer = AiAnswer(True, *scores, summary="AI 요약") if scores else AiAnswer(False)
    source = SourceArticle("2026-12-01", "언론사", f"기사 {i}", "기사 요약", "https://example.com")
    return ReviewArticle(source, answer, "종류")


ARTICLES = (
    article(1, (1, 0, 0)),
    article(2, (0, 2, -1)),
    article(3, None),
    article(4, (0, 0, 1)),
)
PRIMARY = [
    rating(1, (2, 0, 0)),  # 성장은 방향만 같다
    rating(2, (0, 2, 1)),  # 위험은 방향이 다르다
    rating(3, (0, 0, 0)),  # 기존 AI 만 제외했다
    rating(4, None, reason="=1+1"),  # 교차평가만 제외했다
]


def test_agreement_follows_the_workbook_rules():
    result = AgreementCalculator().compare(PRIMARY, [a.answer for a in ARTICLES])
    assert (result.articles, result.same_relevance) == (4, 2)
    assert (result.only_first_relevant, result.only_second_relevant) == (1, 1)
    growth, inflation, risk = (result.axes[k] for k in ("growth", "inflation", "risk"))
    assert (growth.compared, growth.same_direction, growth.exact) == (2, 2, 1)
    assert (inflation.same_direction, inflation.exact, inflation.first_zero) == (2, 2, 1)
    assert (risk.same_direction, risk.exact, risk.first_zero) == (1, 1, 1)


def test_public_report_has_scores_but_no_article_text_or_reasons():
    report = CrossReviewReport().build(ARTICLES, PRIMARY, PRIMARY)
    text = json.dumps(report, ensure_ascii=False)
    for hidden in ("기사 1", "기사 요약", "AI 요약", "비밀 이유", "example.com"):
        assert hidden not in text
    assert report["primary_vs_secondary"]["same_relevance"] == 4
    assert report["articles"][3]["primary"] == {
        "relevant": False,
        "growth": None,
        "inflation": None,
        "risk": None,
    }


def as_json(**changes) -> dict:
    base = {"id": 1, "relevant": True, "growth": 0, "inflation": 0, "risk": 0, "reason": "이유"}
    return base | changes


@pytest.mark.parametrize(
    "item",
    [
        as_json(growth=3),
        as_json(growth=None),
        as_json(growth="1"),
        as_json(relevant=False),
        as_json(id=2),
        as_json(extra="다른 항목"),
    ],
)
def test_bad_rating_file_is_rejected_not_repaired(tmp_path, item):
    path = tmp_path / "ratings.json"
    path.write_text(json.dumps([item]), encoding="utf-8")
    with pytest.raises(ValueError):
        RatingFile().load(path, 1)


def test_rating_file_must_cover_every_article(tmp_path):
    path = tmp_path / "ratings.json"
    path.write_text(json.dumps([as_json()]), encoding="utf-8")
    assert RatingFile().load(path, 1)[0].relevant is True
    with pytest.raises(ValueError, match="순서대로"):
        RatingFile().load(path, 2)


@pytest.fixture
def blank(tmp_path):
    path = tmp_path / "빈 검증표.xlsx"
    issue = ReviewIssue("2026-12-01", "이슈", "설명", (ARTICLES[0].article,))
    sample = ReviewSample(("2026-12-01",), ARTICLES, (issue,))
    ReviewWorkbookWriter().write(sample, path)
    return path


def test_workbook_copy_is_labelled_as_ai_and_leaves_the_source_blank(blank, tmp_path):
    target = tmp_path / "교차평가.xlsx"
    CrossReviewWorkbook().write(blank, target, ARTICLES, PRIMARY)
    book = load_workbook(target)
    judge = book[JUDGE]
    assert [judge.cell(6, c).value for c in range(7, 11)] == ["예", 2, 0, 0]
    assert [judge.cell(9, c).value for c in range(7, 11)] == ["아니오", None, None, None]
    assert (judge["K9"].value, judge["K9"].data_type) == ("=1+1", "s")
    assert "사람의 판정이 아님" in judge["A1"].value
    assert "사람이 아니라 AI" in book[GUIDE]["A2"].value
    headers = [c.value for c in book[COMPARE][4]]
    assert "교차평가 판정" in headers
    assert not any(str(h).startswith("내 ") for h in headers)
    texts = [
        c.value
        for name in (GUIDE, RESULT)
        for row in book[name].iter_rows()
        for c in row
        if isinstance(c.value, str) and not c.value.startswith("=")
    ]
    assert not any(old in text for text in texts for old in ("나와 AI의", "(나: ", "내가 0점"))
    assert book[COMPARE]["P6"].value is None  # 요약 판정은 사람이 채운다
    # 일치율 수식은 바꾸지 않는다
    assert book[RESULT]["B5"].value == load_workbook(blank)[RESULT]["B5"].value
    assert load_workbook(blank)[JUDGE]["G6"].value is None


def test_filled_or_different_workbook_is_refused(blank, tmp_path):
    other = (article(9, (1, 0, 0)), *ARTICLES[1:])
    with pytest.raises(ValueError, match="다릅니다"):
        CrossReviewWorkbook().write(blank, tmp_path / "a.xlsx", other, PRIMARY)
    filled = tmp_path / "filled.xlsx"
    CrossReviewWorkbook().write(blank, filled, ARTICLES, PRIMARY)
    with pytest.raises(ValueError, match="이미 판정"):
        CrossReviewWorkbook().write(filled, tmp_path / "b.xlsx", ARTICLES, PRIMARY)
    with pytest.raises(FileExistsError):
        CrossReviewWorkbook().write(blank, filled, ARTICLES, PRIMARY)
