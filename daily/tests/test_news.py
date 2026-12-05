import json
from datetime import datetime, timezone
from types import SimpleNamespace

import numpy as np
import pytest

from macro_etf import config as c
from macro_etf.news import claude_cli, feeds, page, schemas, signals
from macro_etf.news.briefing import CitationChecker
from macro_etf.news.portfolio import PortfolioSource
from macro_etf.news.scorer import SCORE_SYSTEM, ArticleScorer

NOW = datetime(2026, 11, 24, 12, 0, tzinfo=timezone.utc)

RSS = b"""<?xml version="1.0"?><rss version="2.0"><channel><title>t</title>
<item><title>[\xec\x86\x8d\xeb\xb3\xb4] Fed holds rates</title><link>https://ex.com/1</link>
<description>&lt;p&gt;The Fed &amp;amp; markets&lt;/p&gt;</description><pubDate>Tue, 24 Nov 2026 10:00:00 GMT</pubDate></item>
<item><title>Fed holds rates!</title><link>https://ex.com/2</link><pubDate>Tue, 24 Nov 2026 11:00:00 GMT</pubDate></item>
<item><title>Old story</title><link>https://ex.com/3</link><pubDate>Fri, 20 Nov 2026 10:00:00 GMT</pubDate></item>
<item><title>No date</title><link>https://ex.com/4</link></item>
</channel></rss>"""


def test_parse_feed_cleans_html_and_filters_by_window():
    items = feeds.parse_feed(RSS, {"name": "X", "kind": "뉴스"}, NOW, hours=24)
    assert [i["link"] for i in items] == ["https://ex.com/1", "https://ex.com/2"]
    assert items[0]["summary"] == "The Fed & markets"


def test_dedupe_drops_same_title_ignoring_prefix_and_punctuation():
    items = feeds.parse_feed(RSS, {"name": "X", "kind": "뉴스"}, NOW, hours=24)
    assert len(feeds.dedupe(items)) == 1


def test_select_keeps_all_central_bank_items_then_newest_news():
    bank = [{"kind": "중앙은행", "source": "B", "published": f"2026-11-2{i}"} for i in range(3)]
    news = [{"kind": "뉴스", "source": "N", "published": f"2026-11-{10 + i}"} for i in range(10)]
    out = feeds.select(bank + news, 5)
    assert out[:3] == bank and [x["published"] for x in out[3:]] == ["2026-11-19", "2026-11-18"]


def test_select_balances_sources():
    busy = [{"kind": "뉴스", "source": "국내", "published": f"2026-11-24T{h:02d}"} for h in range(10, 20)]
    quiet = [{"kind": "뉴스", "source": "해외", "published": f"2026-11-24T0{h}"} for h in range(3)]
    out = feeds.select(busy + quiet, 6)
    assert sum(x["source"] == "해외" for x in out) == 3  # 최신순이면 0건이 된다


# ── Claude 호출부: 가짜 클라이언트 ─────────────────────────────────────────

def _articles(n):
    return [{"sid": f"A{i:03d}", "source": "S", "kind": "뉴스", "title": f"t{i}", "summary": "",
             "link": f"https://ex.com/{i}", "published": "2026-11-24T10:00:00+00:00"} for i in range(1, n + 1)]


class FakeClient:
    """CliClient.parse를 흉내 낸다. 채점 요청에는 입력 기사 일부 + 없는 번호를 돌려준다."""

    def __init__(self, fail=False):
        self.calls, self.fail = [], fail

    def parse(self, **kw):
        self.calls.append(kw)
        if self.fail:
            raise RuntimeError("Claude Code 오류: 사용량 한도")
        if kw["model_cls"] is schemas.ScoreBatch:
            ids = [line.split('"id": "')[1][:4] for line in kw["user"].splitlines() if '"id"' in line]
            scores = [schemas.ArticleScore(id=i, topic="물가", region="미국", growth=1, inflation=2, risk=-1, summary="요약")
                      for i in ids[::2]] + [schemas.ArticleScore(id="Z999", topic="기타", region="글로벌", growth=0,
                                                              inflation=0, risk=0, summary="x")]
            out = schemas.ScoreBatch(scores=scores)
        else:
            out = schemas.Briefing(
                headline="h", regime_comment="r", counter_scenario="c",
                key_issues=[schemas.Issue(title="i", explanation="e", article_ids=["A001", "A999"])],
                etf_notes=[schemas.EtfNote(ticker=t, note="n", article_ids=["A001"]) for t in c.TICKERS[:-1]],
            )
        return out, {"model": "fake", "input_tokens": 100, "output_tokens": 50}


def test_score_articles_batches_and_drops_unknown_ids(monkeypatch):
    monkeypatch.setattr(c, "NEWS_BATCH_SIZE", 4)
    client, usage = FakeClient(), []
    scored, warnings = ArticleScorer(client).score(_articles(10), usage)
    assert len(client.calls) == 3 and len(usage) == 3
    assert sorted(a["sid"] for a in scored) == ["A001", "A003", "A005", "A007", "A009"]
    assert all(a["inflation"] == 2 and a["ai_summary"] == "요약" for a in scored)
    assert sum("Z999" in w for w in warnings) == 3
    call = client.calls[0]
    assert call["effort"] == "low" and "<articles>" in call["user"]


def test_failed_call_becomes_warning_not_crash():
    scored, warnings = ArticleScorer(FakeClient(fail=True)).score(_articles(3), [])
    assert scored == [] and "한도" in warnings[0]


def test_validate_briefing_removes_fake_citations_and_fills_missing_tickers():
    b, _ = FakeClient().parse(model_cls=schemas.Briefing, user="")
    out, warnings = CitationChecker().check(b, {"A001"})
    assert out["key_issues"][0]["article_ids"] == ["A001"]
    assert out["etf_notes"][c.TICKERS[-1]]["note"].startswith("(설명이")
    assert any("A999" in w for w in warnings) and any(c.TICKERS[-1] in w for w in warnings)


# ── 결정적 규칙 ───────────────────────────────────────────────────────────

IND = {"regime": "침체", "growth_up": False, "inflation_up": False}


def test_aggregate_scales_to_minus_one_one():
    s = signals.aggregate([{"growth": 2, "inflation": -2, "risk": 0, "topic": "물가"},
                           {"growth": 0, "inflation": -2, "risk": 1, "topic": "물가"}])
    assert (s["n"], s["growth"], s["inflation"], s["risk"]) == (2, 0.5, -1.0, 0.25)


def test_news_regime_uses_news_only_on_strong_axes(monkeypatch):
    monkeypatch.setattr(c, "NEWS_MIN_ARTICLES", 1)
    r = signals.news_regime({"n": 5, "growth": 0.4, "inflation": 0.05, "risk": 0}, IND)
    assert (r["regime"], r["growth_from"], r["inflation_from"]) == ("회복", "뉴스", "지표")
    weak = signals.news_regime({"n": 0, "growth": 0.9, "inflation": 0.9, "risk": 0}, IND)
    assert weak["used"] is False and weak["regime"] == "침체"


def test_propose_blends_targets_and_limits_step():
    cur = np.full(10, 0.1)
    news = {"used": True, "regime": "회복"}
    p = signals.propose(cur, IND, news)
    expect = 0.5 * np.array(c.REGIME_TARGETS["침체"]) / 100 + 0.5 * np.array(c.REGIME_TARGETS["회복"]) / 100
    assert np.allclose(p["target"], expect)
    assert p["proposed"].sum() == pytest.approx(1.0)
    assert np.abs(p["proposed"] - cur).max() <= c.LIVE_MAX_STEP + 1e-12
    assert np.abs(p["proposed"] - cur).max() == pytest.approx(0.01)
    unused = signals.propose(cur, IND, {"used": False, "regime": "회복"})
    assert np.allclose(unused["target"], np.array(c.REGIME_TARGETS["침체"]) / 100)


def _log(tmp_path, rows):
    import pandas as pd
    cols = {}
    for day, proposed, ind_only in rows:
        cols.setdefault("date", []).append(day)
        for i, t in enumerate(c.TICKERS):
            cols.setdefault(f"proposed_{t}", []).append(proposed[i])
            cols.setdefault(f"indicator_only_{t}", []).append(ind_only[i])
    pd.DataFrame(cols).to_csv(tmp_path / "proposals.csv", index=False)


def test_portfolio_source_priority_and_carry_over(tmp_path, monkeypatch):
    monkeypatch.setattr(c, "PORTFOLIO_FILE", tmp_path / "p.json")
    monkeypatch.setattr(c, "LIVE_DIR", tmp_path)
    src = PortfolioSource()
    first = src.load("2026-11-25")
    assert first.source == "동일비중" and first.current.sum() == pytest.approx(1)

    a = [14, 14, 14, 14, 8, 8, 8, 6, 8, 6]
    b = [12, 12, 12, 12, 9, 9, 9, 8, 9, 8]
    today = [20, 20, 20, 20, 4, 4, 4, 2, 4, 2]
    _log(tmp_path, [("2026-11-24", a, b), ("2026-11-25", today, today)])
    carried = src.load("2026-11-25")  # 오늘 기록은 보지 않는다 → 다시 실행해도 같은 결과
    assert carried.source == "이어받기" and "2026-11-24" in carried.detail
    assert np.allclose(carried.current * 100, a) and np.allclose(carried.indicator_base * 100, b)

    (tmp_path / "p.json").write_text(json.dumps({"weights": {t: 10 for t in c.TICKERS}}), encoding="utf-8")
    filed = src.load("2026-11-25")
    assert filed.source == "파일" and np.allclose(filed.current, 0.1) and np.allclose(filed.indicator_base * 100, b)

    (tmp_path / "p.json").write_text(json.dumps({"weights": {t: 10 for t in c.TICKERS} | {"VOO": 50}}), encoding="utf-8")
    with pytest.raises(ValueError):
        src.load("2026-11-25")


def test_propose_uses_separate_base_for_indicator_only_track():
    cur, base = np.full(10, 0.1), np.array(c.REGIME_TARGETS["침체"]) / 100
    p = signals.propose(cur, IND, {"used": False, "regime": "침체"}, base)
    assert np.allclose(p["indicator_only"], base) and not np.allclose(p["proposed"], base)


def test_page_escapes_untrusted_text():
    arts = _articles(1)
    arts[0]["title"] = '<script>alert(1)</script>'
    arts[0]["link"] = "javascript:alert(1)"
    pct = {k: [10.0] * 10 for k in ("current", "target", "proposed", "indicator_only")}
    rec = {"date": "2026-11-24", "time": "21:00 KST", "mode": "online", "model": "m", "articles": arts,
           "scored": [], "signals": {"n": 0, "growth": 0, "inflation": 0, "risk": 0},
           "indicator": {"regime": "침체", "growth_up": False, "inflation_up": False, "last_obs": "2026-10",
                         "recent": [{"regime": "침체"}]},
           "news_regime": {"used": False, "regime": "침체", "reason": "r"}, "weights": pct, "over_cap": [],
           "portfolio_source": "파일", "portfolio_detail": "", "warnings": [], "feed_errors": [],
           "briefing": {"headline": "<b>x</b>", "key_issues": [], "regime_comment": "", "counter_scenario": "",
                        "etf_notes": {t: {"note": "<img src=x>", "article_ids": ["A001"]} for t in c.TICKERS}}}
    html_text = page.render(rec)
    assert "<script>" not in html_text and "<img" not in html_text and "<b>x</b>" not in html_text
    assert "javascript:" not in html_text


# ── Claude Code 호출부 (subprocess를 가짜로 바꿔 명령과 해석을 확인) ────────

def _fake_run(stdout: dict, seen: dict):
    def run(cmd, input, capture_output, cwd, timeout):  # noqa: A002
        seen.update(cmd=cmd, input=input.decode("utf-8"), cwd=cwd, n=seen.get("n", 0) + 1)
        return SimpleNamespace(returncode=0, stdout=json.dumps(stdout).encode("utf-8"), stderr=b"")
    return run


def test_cli_client_builds_command_and_parses_structured_output(monkeypatch):
    seen = {}
    payload = {"scores": [{"id": "A001", "topic": "물가", "region": "미국", "growth": 0, "inflation": 1,
                           "risk": -1, "summary": "s"}]}
    out = {"is_error": False, "subtype": "success", "structured_output": payload,
           "usage": {"input_tokens": 2, "cache_creation_input_tokens": 8, "output_tokens": 5},
           "modelUsage": {"claude-opus-5-5": {}}}
    monkeypatch.setattr(claude_cli.subprocess, "run", _fake_run(out, seen))
    usage = []
    scored, warnings = ArticleScorer(claude_cli.CliClient()).score(_articles(1), usage)
    assert warnings == [] and scored[0]["inflation"] == 1
    assert usage == [{"model": "claude-opus-5-5", "input_tokens": 10, "output_tokens": 5}]
    cmd = seen["cmd"]
    assert cmd[1] == "-p" and cmd[cmd.index("--tools") + 1] == "" and "--strict-mcp-config" in cmd
    schema = json.loads(cmd[cmd.index("--json-schema") + 1])
    assert "$ref" not in json.dumps(schema) and "$defs" not in schema
    assert schema["properties"]["scores"]["items"]["properties"]["growth"]["enum"] == [-2, -1, 0, 1, 2]
    assert "<articles>" in seen["input"] and cmd[cmd.index("--system-prompt") + 1] == SCORE_SYSTEM


@pytest.mark.parametrize("out", [
    {"is_error": True, "subtype": "error", "result": "usage limit reached"},
    {"is_error": False, "subtype": "success", "structured_output": None},
    {"is_error": False, "subtype": "success", "structured_output": {"scores": [{"id": "A001"}]}},
])
def test_cli_client_errors_are_retried_then_reported(monkeypatch, out):
    seen = {}
    monkeypatch.setattr(claude_cli.subprocess, "run", _fake_run(out, seen))
    scored, warnings = ArticleScorer(claude_cli.CliClient(retries=1)).score(_articles(1), [])
    assert scored == [] and len(warnings) == 1 and seen["n"] == 2


@pytest.mark.parametrize(
    ("title", "summary", "usable"),
    [
        ("제목", "", False),
        ("[속보] 정상회담 종료", "(", False),
        ("[인사] 어느 회사", "◇ 전무", False),
        ("제목", "(서울=연합뉴스) 홍길동 기자 = 짧은 말.", False),  # 머리말은 세지 않는다
        ("국고채 금리 대체로 하락했다는 아주 긴 기사 제목", "국고채 금리, 대체로 하락했다는 아주 긴 기사 제목!", False),
        ("국고채 금리 하락", "(서울=연합뉴스) 24일 국고채 금리가 대체로 하락했다. 3년물은 3.640%였다.", True),
        ("국고채 금리 혼조", "(서울=연합뉴스) 홍길동 기자 = 국고채 금리는 만기별로 엇갈린 움직임을 보이며 마감했다.", True),
        ("Fed holds", "Officials left rates unchanged and flagged inflation.", True),
    ],
)
def test_usable_summary_needs_content_beyond_the_title(title, summary, usable):
    assert feeds.has_usable_summary(title, summary) is usable


def test_fetch_all_keeps_the_copy_with_a_summary_and_drops_title_only_articles(monkeypatch):
    def item(title, link, summary):
        return (f"<item><title>{title}</title><link>{link}</link><description>{summary}</description>"
                "<pubDate>Tue, 24 Nov 2026 10:00:00 GMT</pubDate></item>")

    body = ('<?xml version="1.0"?><rss version="2.0"><channel><title>t</title>'
            + item("Same story", "https://ex.com/short", "(")
            + item("Same story", "https://ex.com/full", "Officials left rates unchanged and flagged inflation.")
            + item("Title only", "https://ex.com/only", "")
            + "</channel></rss>").encode()
    monkeypatch.setattr(feeds, "FEEDS", [{"name": "X", "kind": "뉴스", "url": "https://ex.com/rss"}])
    monkeypatch.setattr(feeds.creq, "get", lambda *a, **k: SimpleNamespace(status_code=200, content=body))
    items, errors = feeds.fetch_all(NOW)
    assert errors == []
    assert [i["link"] for i in items] == ["https://ex.com/full"]
