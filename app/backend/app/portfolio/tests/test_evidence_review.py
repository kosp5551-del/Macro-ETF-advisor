"""AI 설명 교차확인: 입력, 파일 검사, 결과 계산. 지어낸 설명과 평가만 쓴다."""

import json

import pytest

from app.portfolio.evidence_review import (
    EvidenceInputBuilder,
    EvidenceRatingFile,
    EvidenceReport,
    IssueJudge,
)
from app.portfolio.review import ReviewIssue, SourceArticle


def source(n: int) -> SourceArticle:
    return SourceArticle(
        "2026-12-01", "언론사", f"비밀 제목 {n}", "비밀 요약", "https://example.com"
    )


ISSUES = (
    ReviewIssue(
        "2026-12-01", "이슈 1", "지수가 2.1% 올랐다. 더 오를 수 있다.", (source(1), source(2))
    ),
    ReviewIssue("2026-12-01", "이슈 2", "수출이 늘었다.", (source(3),)),
)
ITEMS = EvidenceInputBuilder().build(ISSUES)


def sentence(id_: str, verdict: str, *evidence: str) -> dict:
    return {"id": id_, "verdict": verdict, "evidence": list(evidence), "reason": "비밀 이유"}


def answer(**changes) -> dict:
    base = {
        "citations": [
            {"id": "1-C1", "related": "yes"},
            {"id": "1-C2", "related": "unclear"},
            {"id": "2-C1", "related": "no"},
        ],
        "sentences": [
            sentence("1-S1", "supported", "1-C1"),
            sentence("1-S2", "not_fact"),
            sentence("2-S1", "not_found"),
        ],
    }
    return base | changes


def load(tmp_path, data: dict):
    path = tmp_path / "ratings.json"
    path.write_text(json.dumps(data), encoding="utf-8")
    return EvidenceRatingFile().load(path, ITEMS)


def test_input_splits_sentences_but_not_decimals_and_has_no_links():
    texts = [s.text for s in ITEMS[0].sentences]
    assert texts == ["지수가 2.1% 올랐다.", "더 오를 수 있다."]
    assert [c.id for item in ITEMS for c in item.citations] == ["1-C1", "1-C2", "2-C1"]
    assert "example.com" not in json.dumps([i.model_dump() for i in ITEMS])


@pytest.mark.parametrize(
    ("verdicts", "result"),
    [
        (["not_fact"], IssueJudge.NO_FACT),
        (["supported", "not_fact"], IssueJudge.ALL),
        (["supported", "not_found"], IssueJudge.SOME),
        (["partly"], IssueJudge.SOME),
        (["not_found", "not_fact"], IssueJudge.NONE),
        (["supported", "contradicted"], IssueJudge.CONTRADICTED),
    ],
)
def test_issue_result_follows_the_rubric_order(verdicts, result):
    assert IssueJudge().judge(verdicts) == result


def test_report_counts_and_compares_without_any_text(tmp_path):
    first = load(tmp_path, answer())
    changed = [
        sentence("1-S1", "contradicted", "1-C2"),
        *answer()["sentences"][1:],
    ]
    second = load(tmp_path, answer(sentences=changed))
    report = EvidenceReport().build(ITEMS, first, second)
    assert report["primary"]["counts"]["issues"] == {"모두 확인": 1, "확인하지 못함": 1}
    assert report["secondary"]["issues"]["1"] == "모순 있음"
    assert report["agreement"] == {
        "citations": {"same": 3, "total": 3},
        "sentences": {"same": 2, "total": 3},
        "issues": {"same": 1, "total": 2},
    }
    assert report["human_checked"] == {"citations": 0, "explanations": 0}
    text = json.dumps(report, ensure_ascii=False)
    for hidden in ("비밀", "지수가", "수출이", "example.com"):
        assert hidden not in text


@pytest.mark.parametrize(
    "changes",
    [
        {"citations": answer()["citations"][:2]},
        {"sentences": answer()["sentences"][::-1]},
        {"sentences": [sentence("1-S1", "supported"), *answer()["sentences"][1:]]},
        {"sentences": [sentence("1-S1", "not_found", "1-C1"), *answer()["sentences"][1:]]},
        {"sentences": [sentence("1-S1", "supported", "2-C1"), *answer()["sentences"][1:]]},
        {"sentences": [sentence("1-S1", "supported", "1-C9"), *answer()["sentences"][1:]]},
        {"sentences": [sentence("1-S1", "true", "1-C1"), *answer()["sentences"][1:]]},
        {"extra": 1},
    ],
)
def test_bad_rating_file_is_rejected(tmp_path, changes):
    with pytest.raises(ValueError):
        load(tmp_path, answer(**changes))
