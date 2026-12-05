"""GitHub Pages 용 응답 저장. 실제 서버·네트워크 없이 확인한다."""

from urllib.parse import urlencode

from app.static_export import PublicNewsFilter, static_key


def test_key_matches_the_browser_rule():
    # frontend/src/api.ts staticKey 를 node 로 계산한 값 (2026-12-06 확인)
    query = {
        "view": "company",
        "industry": "반도체 장비",
        "tag": "",
        "picked_only": "true",
        "date_from": "2026-12-04",
        "date_to": "2026-12-04",
        "unread_only": "false",
    }
    assert static_key("/api/news/clusters?" + urlencode(query)) == "data/api/392a963f.json"
    assert static_key("/api/rates/series?ids=KR_BASE&range=1Y") == "data/api/311616c3.json"
    assert static_key("/api/news/industries") == "data/api/739dfdec.json"


def test_key_ignores_parameter_order():
    assert static_key("/api/x?b=2&a=1") == static_key("/api/x?a=1&b=2")


def test_news_filter_removes_excerpts_quotes_and_read_marks():
    clusters = [
        {
            "read": True,
            "articles": [{"title": "제목", "url": "https://example.com", "excerpt": "본문 일부"}],
            "summary": {
                "lines": ["AI 요약"],
                "numbers": [{"value": "3%", "sentence": "원문 문장"}],
            },
        },
        {"read": False, "articles": [], "summary": None},
    ]
    out = PublicNewsFilter().clean(clusters)
    assert out[0]["read"] is False
    assert out[0]["articles"][0] == {"title": "제목", "url": "https://example.com", "excerpt": ""}
    assert out[0]["summary"]["numbers"][0]["sentence"] == ""
    assert out[0]["summary"]["lines"] == ["AI 요약"]
