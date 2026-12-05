"""수집 -> 분류·묶기 -> 하루 주요 뉴스 -> 요약 -> 흐름 -> 브리핑 전체 흐름.

네트워크(저장된 실제 응답 샘플)와 LLM 은 가짜로 바꾼다.
"""

import math

import pytest
from sqlalchemy import text

from app.core.db import get_engine
from app.core.llm import LLMResult
from app.news.blogs import BlogWatcher
from app.news.classify import COMPANY, MACRO, Labels
from app.news.collectors import RawItem
from app.news.collectors.dart import LIST_URL, DartClient
from app.news.collectors.rss import FeedClient
from app.news.collectors.sec import SecEdgarClient
from app.news.repository import NewsRepository, SchemaUpgrader
from app.news.schemas import ClusterQuery
from app.news.service import OFF_TOPIC_KEY, NewsService
from app.news.sources import SourceCollector
from app.news.summarizer import ClusterSummarizer
from app.news.tests.support import (
    NOW,
    dart_market_handler,
    news_settings,
    serve_everything,
    write_yaml,
)

TODAY = "2026-11-26"


class FakeLLM:
    """core.llm.summarize_batch 대신. 받은 글의 첫 기사 제목으로 형식에 맞는 요약을 만든다."""

    def __init__(self, status: str = "done") -> None:
        self.status = status
        self.batches: list[list[str]] = []

    def __call__(self, texts: list[str]) -> list[LLMResult]:
        self.batches.append(texts)
        if self.status != "done":
            return [LLMResult(self.status, detail="한도 초과") for _ in texts]
        out = []
        for text_ in texts:
            line = next(x for x in text_.splitlines() if x.startswith("[기사 1]"))
            title = line[len("[기사 1] ") :]
            company = "Nvidia, 없는회사" if "Nvidia" in text_ else "없음"
            reply = (
                f"요약:\n- {title}\n기업: {company}\n산업: 없음\n태그: 거시\n"
                f"사실:\n- {title}\n의견:\n- 없음"
            )
            out.append(LLMResult("done", text=reply))
        return out


@pytest.fixture
def setup(web, config_dir, settings):
    settings.dart_api_key = "k" * 40
    write_yaml(config_dir, "news", news_settings(daily_pick_macro=3, daily_pick_company=5))
    serve_everything(web)
    fetcher = web.fetcher()
    feeds = FeedClient(fetcher)
    llm = FakeLLM()
    sent: list[str] = []

    def make(llm=llm):
        return NewsService(
            collector=SourceCollector(feeds, DartClient(fetcher), SecEdgarClient(fetcher)),
            summarizer=ClusterSummarizer(summarize_batch=llm),
            blogs=BlogWatcher(feeds),
            send=sent.append,
            clock=lambda: NOW,
        )

    return make, llm, sent


def day_query(view: str, **kw) -> ClusterQuery:
    return ClusterQuery(view=view, date_from=TODAY, date_to=TODAY, **kw)


def test_collect_classify_pick_and_summarize(setup):
    make, llm, _sent = setup
    service = make()
    result = service.collect()
    assert result.new_clusters > 0 and result.new_articles >= result.new_clusters

    # 하루 주요 뉴스: 거시·기업을 따로 센다 (테스트 설정: 거시 3, 기업 5)
    macro = service.clusters(day_query("macro"))
    company = service.clusters(day_query("company"))
    assert len(macro) == 3 and all(c.section == MACRO and c.picked for c in macro)
    assert len(company) == 5 and all(c.section == COMPANY and c.picked for c in company)
    everything = service.clusters(day_query("company", picked_only=False))
    assert len(everything) > len(company)  # "전체 보기" 에는 고르지 않은 것도 나온다
    assert all(c.summary_status == "none" for c in everything if not c.picked)

    # 고른 것만, 10건씩 한 번의 호출로 요약한다
    picked_total = result.picked
    assert result.summarized == picked_total == len(llm.batches[0])
    assert len(llm.batches) == 1
    assert service.budget().calls_today == math.ceil(picked_total / 10)
    assert all(c.summary_status == "done" and c.summary for c in macro + company)

    # CNBC 두 피드에 같은 기사가 있어도 한 묶음
    nvidia = [c for c in everything if c.title.startswith("S&P warns Nvidia")]
    assert len(nvidia) == 1 and nvidia[0].article_count == 1
    assert "반도체" in nvidia[0].industries

    # 두 번째 수집: 새 기사·요약 없음
    again = service.collect()
    assert (again.new_articles, again.summarized) == (0, 0)
    assert len(llm.batches) == 1


def test_llm_labels_are_checked_before_saving(setup, config_dir):
    make, _llm, _sent = setup
    write_yaml(config_dir, "news", news_settings(daily_pick_macro=100, daily_pick_company=100))
    service = make()
    service.collect()
    nvidia = next(
        c for c in service.clusters(day_query("company")) if c.title.startswith("S&P warns Nvidia")
    )
    assert nvidia.summary_status == "done"
    assert nvidia.companies == ["Nvidia"]  # 원문에 없는 "없는회사" 는 버렸다
    assert nvidia.industries == ["반도체"]  # LLM 이 "없음" 이라 해도 규칙 판정은 남는다


def test_filings_market_wide(setup):
    make, _llm, _sent = setup
    service = make()
    service.collect()
    filings = service.clusters(ClusterQuery(view="filings"))
    assert all(c.summary_status == "none" for c in filings)  # 공시는 요약하지 않는다
    assert {c.tag for c in filings} == {"주요사항", "수주", "실적"}
    earnings = service.clusters(ClusterQuery(view="filings", tag="실적"))
    assert {c.title for c in earnings} == {
        "삼성전자 · 연결재무제표기준영업(잠정)실적(공정공시)",  # 합성 샘플
        "USCB FINANCIAL HOLDINGS, INC. · 실적 발표 (8-K Item 2.02)",  # 실제 응답
    }
    assert all(c.important for c in earnings)
    assert len(service.clusters(ClusterQuery(view="filings", tag="주요사항"))) == 46


def test_sitemaps_add_titles_without_excerpts(setup):
    make, _llm, _sent = setup
    service = make()
    service.collect()
    everything = service.clusters(day_query("company", picked_only=False)) + service.clusters(
        day_query("macro", picked_only=False)
    )
    from_sitemap = [
        a for c in everything for a in c.articles if a.url.startswith("https://www.sedaily.com/")
    ]
    assert from_sitemap  # RSS 가 없는 서울경제도 사이트맵으로 들어온다
    assert all(a.excerpt == "" and a.publisher == "서울경제" for a in from_sitemap)
    states = {s.source: s for s in service.sources()}
    assert (
        states["사이트맵 · 연합뉴스 사이트맵"].ok
        and states["사이트맵 · 연합뉴스 사이트맵"].items == 8
    )


def test_dart_fills_past_days_once(web, setup):
    make, _llm, _sent = setup
    seen: list = []
    web.add(LIST_URL, dart_market_handler(seen=seen))
    service = make()
    service.collect()
    # 평소 조회(어제~오늘) + 시작 날짜(11/23)부터 그제(11/24)까지 하루씩
    ranges = {(bgn, end) for bgn, end, _kind, _page in seen}
    assert ranges == {("20261125", "20261126"), ("20261123", "20261123"), ("20261124", "20261124")}
    # 다시 수집 (캐시가 빈 새 연결로): 채운 날은 다시 부르지 않는다
    seen.clear()
    fresh = web.fetcher()
    collector = SourceCollector(FeedClient(fresh), DartClient(fresh), SecEdgarClient(fresh))
    NewsService(collector=collector, summarizer=ClusterSummarizer(summarize_batch=FakeLLM()),
                clock=lambda: NOW).collect()  # fmt: skip
    assert {(bgn, end) for bgn, end, _k, _p in seen} == {("20261125", "20261126")}


def test_trends_show_industries_and_earnings(setup):
    make, _llm, _sent = setup
    service = make()
    service.collect()
    trend = service.trends(TODAY)
    names = [t.name for t in trend.industries]
    assert "반도체" in names  # Nvidia 기사들 (CNBC·MarketWatch)
    chip = next(t for t in trend.industries if t.name == "반도체")
    assert chip.count >= 2 and chip.top_url.startswith("http")
    labels = [(e.label, e.companies) for e in trend.earnings]
    assert ("실적 공시", ["삼성전자"]) in labels
    assert ("실적 공시", ["USCB FINANCIAL HOLDINGS, INC."]) in labels


def test_daily_limit_keeps_rest_pending_with_links(setup, config_dir):
    make, _llm, _sent = setup
    limits = {"summary_daily_call_limit": 1, "summary_max_clusters_per_run": 50}
    write_yaml(config_dir, "news", news_settings(**limits))  # 기본: 거시·기업 30개씩
    llm = FakeLLM()
    service = make(llm)
    result = service.collect()
    assert result.summarized == 10  # 호출 1번 = 10묶음
    assert len(llm.batches) == 1
    pending = [
        c
        for view in ("macro", "company")
        for c in service.clusters(day_query(view))
        if c.summary_status == "pending"
    ]
    assert pending, "한도를 넘은 묶음은 요약 대기로 남아야 한다"
    assert all(c.summary is None and c.articles[0].url.startswith("http") for c in pending)
    assert service.budget().pending == result.picked - 10
    # 오늘 한도를 다 썼으니 다음 수집에서는 호출하지 않는다
    service.collect()
    assert len(llm.batches) == 1


def test_llm_failure_leaves_titles_and_links(setup):
    make, _llm, _sent = setup
    llm = FakeLLM(status="pending")
    service = make(llm)
    service.collect()
    clusters = service.clusters(day_query("macro"))
    assert clusters and all(c.summary_status == "pending" for c in clusters)
    assert all(c.title and c.articles for c in clusters)
    # 실패한 것은 다음 수집 때 같은 글로 다시 시도한다 (core 캐시 키 유지)
    service.collect()
    assert llm.batches[0] == llm.batches[1]


def test_reading_a_pick_refills_the_day(setup):
    # 읽은 주요 뉴스는 목록에서 빠지고, 다음 순위의 안 읽은 묶음이 채워 개수가 유지된다
    make, llm, _sent = setup
    service = make()
    service.collect()
    before = service.clusters(day_query("macro"))
    assert len(before) == 3
    gone = before[0]
    service.mark_read([gone.id], True)

    after = service.clusters(day_query("macro"))
    assert len(after) == 3 and gone.id not in [c.id for c in after]
    newcomer = [c for c in after if c.id not in {b.id for b in before}]
    assert len(newcomer) == 1 and newcomer[0].summary_status == "pending"
    assert len(llm.batches) == 1  # 읽을 때는 요약을 부르지 않는다

    # 읽은 것은 "전체 보기" 에 읽음으로 남고, 요약도 그대로다
    everything = {c.id: c for c in service.clusters(day_query("macro", picked_only=False))}
    assert everything[gone.id].read and everything[gone.id].summary_status == "done"

    # 다음 수집이 새로 들어온 묶음을 요약한다
    assert service.collect().summarized == 1
    assert all(c.summary_status == "done" for c in service.clusters(day_query("macro")))

    # 읽음을 풀면 다시 주요 뉴스로 돌아온다 (점수가 더 높으니까)
    service.mark_read([gone.id], False)
    assert gone.id in [c.id for c in service.clusters(day_query("macro"))]
    assert len(service.clusters(day_query("macro"))) == 3


def test_old_off_topic_clusters_are_dropped_once(setup):
    # 예전 규칙으로 저장된 스포츠 기사(구단 이름이 회사 이름)를 새 규칙으로 한 번 지운다
    make, _llm, _sent = setup
    service = make()
    service.collect()
    before = service.clusters(day_query("company", picked_only=False, limit=500))
    sports = RawItem(
        source="rss:연합뉴스 사이트맵3",
        kind="news",
        title="삼성전자 구단, 3연승 신바람",
        url="https://www.yna.co.kr/view/AKR20261126192900007",
        published_at=NOW,
        publisher="연합뉴스",
    )
    repo = NewsRepository()
    cid = repo.create_cluster(sports, Labels(section=COMPANY, companies=["삼성전자"]))
    repo.add_article(cid, sports, Labels(section=COMPANY))
    service.lookups.put(OFF_TOPIC_KEY, {"version": "예전 규칙"})

    assert service.drop_off_topic_once(service.classifier()) == 1
    after = service.clusters(day_query("company", picked_only=False, limit=500))
    assert cid not in [c.id for c in after]
    assert {c.id for c in after} == {c.id for c in before}  # 경제 기사는 그대로
    assert service.drop_off_topic_once(service.classifier()) == 0  # 한 번만 한다


def test_read_marks_and_date_filter(setup):
    make, _llm, _sent = setup
    service = make()
    service.collect()
    first = service.clusters(ClusterQuery(view="filings"))[0]
    service.mark_read([first.id], True)
    unread = service.clusters(ClusterQuery(view="filings", unread_only=True))
    assert first.id not in [c.id for c in unread]
    assert service.clusters(ClusterQuery(view="filings", date_from=TODAY, date_to=TODAY))
    assert (
        service.clusters(ClusterQuery(view="filings", date_from="2026-11-25", date_to="2026-11-25"))
        == []
    )


def test_sources_report_what_worked(setup):
    make, _llm, _sent = setup
    service = make()
    service.collect()
    states = {s.source: s for s in service.sources()}
    assert states["RSS · 연합뉴스 경제"].ok and states["RSS · 연합뉴스 경제"].items == 8
    assert states["DART 주요사항"].ok and states["DART 주요사항"].items == 46
    assert states["DART 실적·수주"].ok
    assert states["SEC 실적 공시 (8-K)"].ok and states["SEC 실적 공시 (8-K)"].items == 1
    assert states["DART 상장사 이름표"].items == 2


def test_without_dart_key_news_still_works(setup, settings):
    make, _llm, _sent = setup
    settings.dart_api_key = ""
    service = make()
    service.collect()
    states = {s.source: s for s in service.sources()}
    assert not states["DART 주요사항"].ok and "DART_API_KEY" in states["DART 주요사항"].detail
    assert service.clusters(day_query("macro"))  # 뉴스는 그대로 들어온다


def test_morning_briefing(setup):
    make, _llm, sent = setup
    service = make()
    service.collect()
    view = service.make_briefing(send=True)
    headings = [s.heading for s in view.sections]
    assert headings == ["뜨는 산업", "실적 서프라이즈·쇼크", "밤사이 미국", "거시", "기업"]
    earnings = view.sections[1].items
    assert any(i.title.startswith("[실적 공시] 삼성전자") for i in earnings)
    shown = [i.url for s in view.sections[2:] for i in s.items]
    assert len(shown) == len(set(shown))  # 같은 기사를 두 번 싣지 않는다
    assert all(len(s.items) <= 5 for s in view.sections)
    assert sent[-1].startswith("[아침 브리핑] 2026-11-26")
    assert service.latest_briefing().day == "2026-11-26"


# ── 예전 DB ───────────────────────────────────────────────

OLD_TABLE = """
CREATE TABLE news_clusters (
    id INTEGER PRIMARY KEY AUTOINCREMENT, kind VARCHAR(10), title TEXT, lang VARCHAR(5),
    region VARCHAR(5), stocks JSON, macros JSON, tag VARCHAR(10), form VARCHAR(40),
    important BOOLEAN, article_count INTEGER, published_at DATETIME, first_seen_at DATETIME,
    summary_status VARCHAR(10), summary JSON, llm_input TEXT, llm_detail TEXT,
    read_at DATETIME, notified_at DATETIME
)
"""


def test_old_database_gets_new_columns_and_labels(setup):
    """관심종목 방식이던 처음 버전의 DB 에서도 뜨고, 예전 묶음을 다시 분류한다."""
    make, _llm, _sent = setup
    with get_engine().begin() as conn:
        conn.execute(text("DROP TABLE news_clusters"))
        conn.execute(text(OLD_TABLE))
        conn.execute(
            text(
                "INSERT INTO news_clusters (kind, title, lang, region, stocks, macros, tag, form, "
                "important, article_count, published_at, first_seen_at, summary_status, "
                "llm_input, llm_detail) VALUES ('news', '삼성전자, HBM 공급 확대', 'ko', 'KR', "
                "'[\"삼성전자\"]', '[]', '', '', 0, 0, '2026-11-26 06:00:00', "
                "'2026-11-26 06:00:00', 'pending', '', '')"
            )
        )
    assert SchemaUpgrader().run() == ["section", "industries", "earnings", "picked"]
    assert SchemaUpgrader().run() == []  # 두 번째는 할 일이 없다

    service = make()
    service.collect()
    old = NewsRepository().get_clusters([1])[0]
    assert old.section == COMPANY and old.companies == ["삼성전자"] and old.industries == ["반도체"]
