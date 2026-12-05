"""검증표: 표본 추출과 엑셀 파일. 지어낸 기록만 쓴다."""

import pandas as pd
import pytest
from openpyxl import load_workbook

from app.portfolio.review import (
    STRATA,
    ReviewRecordLoader,
    ReviewSampler,
    has_usable_summary,
)
from app.portfolio.review_workbook import (
    ANSWERS,
    COMPARE,
    EVIDENCE,
    FIRST_ROW,
    JUDGE,
    RESULT,
    ReviewWorkbookWriter,
)

SUMMARY = "미국 소비자물가가 예상보다 크게 올라 금리 부담이 커졌다."
SCORES = [(1, 0, 0), (0, -1, 0), (-2, 0, 1), (0, 0, 1), (0, 0, -1), (0, 0, 0), (0, 0, 0)]


def record(day: str, shared_link: str | None = None) -> dict:
    articles = [
        {
            "sid": f"A{i:03d}",
            "source": "언론사",
            "title": f"=1+{i}" if i == 0 else f"{day} 기사 {i}",
            "summary": SUMMARY,
            "link": f"https://example.com/{day}/{i}",
        }
        for i in range(14)
    ]
    if shared_link:
        articles[8]["link"] = shared_link
    scored = [
        articles[i] | {"growth": g, "inflation": p, "risk": r, "ai_summary": f"AI 요약 {i}"}
        for i, (g, p, r) in enumerate(SCORES)
    ]
    issues = [
        {"title": f"이슈 {n}", "explanation": "설명", "article_ids": ["A000", "A001", "A999"]}
        for n in range(4)
    ]
    return {
        "date": day,
        "articles": articles,
        "scored": scored,
        "briefing": {"key_issues": issues},
    }


@pytest.fixture
def records():
    return [record("2026-11-30"), record("2026-12-01")]


def test_sample_is_reproducible_and_has_the_planned_mix(records):
    sample = ReviewSampler().sample(records)
    assert sample == ReviewSampler().sample(records)
    assert sample != ReviewSampler(seed="다른 시드").sample(records)
    for day in sample.days:
        for stratum in STRATA:
            found = [
                i for i in sample.articles if (i.article.day, i.stratum) == (day, stratum.name)
            ]
            assert len(found) == stratum.count
            assert all(stratum.matches(i.answer) for i in found)
        assert sum(issue.day == day for issue in sample.issues) == 2


def test_every_answer_belongs_to_exactly_one_stratum(records):
    sample = ReviewSampler().sample(records)
    for item in sample.articles:
        assert [s.name for s in STRATA if s.matches(item.answer)] == [item.stratum]


@pytest.mark.parametrize(
    ("summary", "usable"),
    [
        ("", False),
        ("(", False),
        ("(서울=연합뉴스) 홍길동 기자 = 짧은 말.", False),
        ("긴 제목을 글자 그대로 되풀이한 요약은 새 내용이 아니다!", False),
        (SUMMARY, True),
    ],
)
def test_usable_summary_needs_content_beyond_the_title(summary, usable):
    title = "긴 제목을 글자 그대로 되풀이한 요약은 새 내용이 아니다"
    assert has_usable_summary(title, summary) is usable


def test_articles_without_a_usable_summary_are_never_sampled(records):
    for rec in records:
        for i in (9, 10, 11):
            rec["articles"][i]["summary"] = "("
    for seed in range(30):
        sample = ReviewSampler(seed=str(seed)).sample(records)
        assert all(i.article.summary == SUMMARY for i in sample.articles)


def test_order_does_not_follow_day_or_stratum(records):
    items = ReviewSampler().sample(records).articles
    names = [s.name for s in STRATA]
    keys = [(i.article.day, names.index(i.stratum)) for i in items]
    assert keys != sorted(keys)


def test_same_article_on_two_days_is_asked_once():
    link = "https://example.com/same"
    for seed in range(30):
        records = [record("2026-11-30", link), record("2026-12-01", link)]
        sample = ReviewSampler(seed=str(seed)).sample(records)
        links = [i.article.link for i in sample.articles]
        assert len(links) == len(set(links))


def test_missing_stratum_stops_instead_of_filling_with_others(records):
    records[0]["scored"] = [s for s in records[0]["scored"] if s["risk"] or s["growth"]]
    with pytest.raises(ValueError, match="모두 0점"):
        ReviewSampler().sample(records)


def test_unknown_citation_ids_are_not_invented(records):
    issue = ReviewSampler().sample(records).issues[0]
    assert len(issue.citations) == 2


def test_workbook_hides_answers_and_leaves_judgements_blank(records, tmp_path):
    sample = ReviewSampler().sample(records)
    path = tmp_path / "sub" / "검증표.xlsx"
    ReviewWorkbookWriter().write(sample, path)
    book = load_workbook(path)
    assert book[ANSWERS].sheet_state == "hidden"
    last = FIRST_ROW + len(sample.articles) - 1
    for row in range(FIRST_ROW, last + 1):
        item = sample.articles[row - FIRST_ROW]
        assert all(book[JUDGE].cell(row, c).value is None for c in range(7, 12))
        assert book[COMPARE][f"P{row}"].value is None
        # 행이 어긋나면 다른 기사의 답과 비교하게 된다
        assert book[JUDGE][f"D{row}"].value == item.article.title
        assert book[COMPARE][f"B{row}"].value == item.article.title
        assert book[ANSWERS][f"B{row}"].value == ("예" if item.answer.relevant else "아니오")
        assert book[ANSWERS][f"C{row}"].value == item.answer.growth
        # AI 답은 공개 조건을 거치는 수식으로만 보인다
        for column in "DGJMO":
            assert "$B$2" in book[COMPARE][f"{column}{row}"].value
    assert book[RESULT]["E5"].value == 0.8


def test_article_text_never_becomes_a_formula(records, tmp_path):
    sample = ReviewSampler().sample(records)
    path = tmp_path / "검증표.xlsx"
    ReviewWorkbookWriter().write(sample, path)
    book = load_workbook(path)
    cells = [c for row in book[EVIDENCE].iter_rows(min_row=FIRST_ROW) for c in row]
    injected = [c for c in cells if str(c.value).startswith("=1+0")]
    assert injected and all(c.data_type == "s" for c in injected)


def test_existing_file_is_never_overwritten(records, tmp_path):
    path = tmp_path / "검증표.xlsx"
    path.write_text("내 판정", encoding="utf-8")
    with pytest.raises(FileExistsError):
        ReviewWorkbookWriter().write(ReviewSampler().sample(records), path)
    assert path.read_text(encoding="utf-8") == "내 판정"


class FakeStore:
    def __init__(self, analyses: dict[str, dict]) -> None:
        self.analyses = analyses

    def log(self) -> pd.DataFrame:
        rows = [("2026-11-29", "offline"), ("2026-11-30", "online"), ("2026-12-02", "online")]
        return pd.DataFrame(rows, columns=["date", "mode"])

    def analysis(self, day: str) -> dict | None:
        return self.analyses.get(day)


def test_loader_uses_only_ai_days_until_the_given_date():
    store = FakeStore({"2026-11-30": record("2026-11-30")})
    assert [r["date"] for r in ReviewRecordLoader(store).load("2026-12-01")] == ["2026-11-30"]
    with pytest.raises(ValueError, match="2026-12-02"):
        ReviewRecordLoader(store).load("2026-12-02")
