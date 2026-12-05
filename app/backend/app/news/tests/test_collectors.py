"""수집기: 저장된 실제 응답 샘플로 파싱·오류 처리·예의(robots, 재시도, 캐시)를 확인한다."""

from datetime import date, datetime

import httpx
import pytest

from app.news.collectors import dart, sec, sitemap
from app.news.collectors.rss import FeedClient, RobotsBlocked, parse_feed
from app.news.http import FetchError
from app.news.tests.support import NOW, corpcode_zip, fixture_bytes, fixture_json

RSS_FIXTURES = {
    "rss_yonhap_economy.xml": "금융위, 내주 금융권 긴급 점검회의…10조 증안펀드 준비 시동",
    "rss_hankyung_finance.xml": "NH투자증권, 이노씨에스알과 네팔 벽돌 탄소감축 MOU",
    "rss_mk_stock.xml": "[단독] 금감원, 공개매수신고서 심사 강화한다…일반주주 보호 포석",
    "rss_cnbc_markets.xml": (
        "S&P warns Nvidia credit rating could be cut over 'rising' management and governance risk"
    ),
    "rss_marketwatch_top.xml": (
        "We are living in perilous times if Nvidia’s Jensen Huang dictates your 401(k) balance"
    ),
    "rss_fed_press.xml": (
        "Agencies announce dollar thresholds for applicability of truth in lending and consumer "
        "leasing rules for consumer credit and lease transactions"
    ),
    "rss_yahoo_aapl.xml": "Is the market experiencing a 'dead cat' bounce?",
    "blog_tistory.xml": "[사전안내] 불법촬영물 유통 방지를 위한 파일 업로드 형식 변경 안내",
    "blog_naver.xml": "[네이버 메이트 인터뷰] 경제 블로그 '은퇴연구소'를 만나다",
}


@pytest.mark.parametrize("name,first_title", RSS_FIXTURES.items())
def test_parse_real_feeds(name, first_title):
    entries = parse_feed(fixture_bytes(name))
    assert len(entries) == 8
    assert entries[0].title == first_title
    for e in entries:
        assert e.link.startswith("http")
        assert isinstance(e.published_at, datetime), (name, e.title)
        assert len(e.summary) <= 300  # 발췌만 남긴다


def test_feed_dates_are_utc():
    # 매일경제는 "+09:00" 처럼 콜론이 든 시간대를 쓴다: Thu, 26 Nov 2026 15:30:00 +09:00
    mk = parse_feed(fixture_bytes("rss_mk_stock.xml"))[0]
    assert mk.published_at == datetime(2026, 11, 26, 6, 30)
    cnbc = parse_feed(fixture_bytes("rss_cnbc_markets.xml"))[0]
    assert cnbc.published_at == datetime(2026, 11, 26, 3, 19, 44)


def test_broken_feed_raises_value_error():
    with pytest.raises(ValueError):
        parse_feed(b"<rss><channel><item><title>x</title>")


def test_feed_client_respects_robots(web):
    web.robots["rss.blog.naver.com"] = "User-agent: *\nDisallow: /\n"
    client = FeedClient(web.fetcher())
    with pytest.raises(RobotsBlocked):
        client.fetch("https://rss.blog.naver.com/someone.xml")
    assert web.urls() == ["https://rss.blog.naver.com/robots.txt"]  # 피드 자체는 부르지 않았다


def test_feed_client_caches_and_reads(web):
    web.add("https://www.yna.co.kr/rss/economy.xml", fixture_bytes("rss_yonhap_economy.xml"))
    client = FeedClient(web.fetcher())
    assert len(client.fetch("https://www.yna.co.kr/rss/economy.xml")) == 8
    assert len(client.fetch("https://www.yna.co.kr/rss/economy.xml")) == 8
    feed_calls = [u for u in web.urls() if u.endswith("economy.xml")]
    assert len(feed_calls) == 1  # 두 번째는 캐시


def test_fetcher_retries_server_errors_then_gives_up(web):
    attempts = []

    def flaky(request):
        attempts.append(1)
        return httpx.Response(503 if len(attempts) < 3 else 200, text="ok")

    web.add("https://example.com/a", flaky)
    assert web.fetcher().get("https://example.com/a").text == "ok"
    assert len(attempts) == 3

    web.add("https://example.com/b", "down", status=500)
    with pytest.raises(FetchError, match="재시도"):
        web.fetcher().get("https://example.com/b")


def test_fetcher_does_not_retry_client_errors(web):
    web.add("https://example.com/c", "no", status=401)
    with pytest.raises(FetchError) as info:
        web.fetcher().get("https://example.com/c")
    assert info.value.status == 401
    assert len(web.calls) == 1


# ── 뉴스 사이트맵 ─────────────────────────────────────────

SITEMAP_FIXTURES = {
    "sitemap_yonhap.xml": "'김대원 2골 1도움' 강원, 키치에 3-2 역전승…ACL2 16강행 불씨",
    "sitemap_mk.xml": "13억원 복권 당첨이 부른 ‘날벼락’…미 불법체류 들통나 추방 위기",
    "sitemap_hankyung.xml": "옷 사고 '빈손'으로 간다…'서울숲'에 문여는 무탠다드 승부수",
    "sitemap_edaily.xml": "'역대 최대' ESS 입찰…1194㎿ 규모 우선협상대상자 선정",  # &apos; 풀기
    "sitemap_mt.xml": '외교부, 러시아 대사관 관계자 불러 KADIZ 논의…"엄중한 입장 전달"',
    "sitemap_sedaily.xml": "구글, 외부 AI에 지메일·드라이브 이용료 부과…데이터 ‘무임승차’ 제동",
}


@pytest.mark.parametrize("name,first_title", SITEMAP_FIXTURES.items())
def test_parse_real_news_sitemaps(name, first_title):
    entries = sitemap.parse_news_sitemap(fixture_bytes(name))
    assert len(entries) == 8
    assert entries[0].title == first_title
    assert all(e.link.startswith("https://") and "image" not in e.link for e in entries)
    assert all(e.published_at is not None for e in entries)  # CDATA 로 싼 날짜(서울경제)도 읽는다


def test_sitemap_dates_are_utc_and_links_unescaped():
    yonhap = sitemap.parse_news_sitemap(fixture_bytes("sitemap_yonhap.xml"))[0]
    assert yonhap.published_at == datetime(2026, 11, 26, 12, 6, 1)  # 21:06:01+09:00
    assert yonhap.link == "https://www.yna.co.kr/view/AKR20261126192900007"
    edaily = sitemap.parse_news_sitemap(fixture_bytes("sitemap_edaily.xml"))[0]
    assert "&amp;" not in edaily.link and "&mediaCodeNo=257" in edaily.link


def test_sitemap_client_respects_robots(web):
    web.robots["www.mk.co.kr"] = "User-agent: *\nDisallow: /sitemap/\n"
    with pytest.raises(RobotsBlocked):
        sitemap.NewsSitemapClient(web.fetcher()).fetch(
            "https://www.mk.co.kr/sitemap/latest-articles/"
        )
    assert web.urls() == ["https://www.mk.co.kr/robots.txt"]


def test_broken_sitemap_raises_value_error():
    with pytest.raises(ValueError):
        sitemap.parse_news_sitemap(b"<urlset><url><loc>x")


# ── DART ──────────────────────────────────────────────────

YK = ("Y", "K")


def test_dart_major_matters_real_sample():
    payload = fixture_json("dart_market_B_p1.json")
    items = dart.parse_market_list(payload, now=NOW, pblntf_ty="B", markets=YK)
    rows = [r for r in payload["list"] if r["corp_cls"] in YK]
    assert len(items) == len(rows) == 46  # 코넥스(N)·기타(E) 는 뺀다
    first = items[0]
    assert first.title == f"{rows[0]['corp_name']} · {' '.join(rows[0]['report_nm'].split())}"
    assert first.companies == [rows[0]["corp_name"]]
    assert first.tag == "주요사항" and first.important and first.form == "주요사항보고"
    assert first.url == f"https://dart.fss.or.kr/dsaf001/main.do?rcpNo={rows[0]['rcept_no']}"
    assert first.published_at == NOW  # 오늘(서울) 접수분은 발견 시각


def test_dart_exchange_filings_keep_orders_and_earnings_only():
    items = dart.parse_market_list(
        fixture_json("dart_market_I_p1.json"), now=NOW, pblntf_ty="I", markets=YK
    )
    # 실제 응답 1쪽 100건 중 유가·코스닥의 공급계약 공시만 남는다 (주총·IR·채무보증 등은 뺀다)
    assert {i.tag for i in items} == {"수주"}
    assert "남광토건 · 단일판매ㆍ공급계약체결" in [i.title for i in items]
    # "주권매매거래정지 (단일판매공급계약)" 은 계약 공시가 아니다
    assert not any("거래정지" in i.title for i in items)
    assert not any(i.important for i in items)

    earnings = dart.parse_market_list(
        fixture_json("dart_market_I_synthetic_earnings.json"), now=NOW, pblntf_ty="I", markets=YK
    )
    assert [(i.title, i.tag, i.important) for i in earnings] == [
        ("삼성전자 · 연결재무제표기준영업(잠정)실적(공정공시)", "실적", True)
    ]  # 코넥스 회사와 주총 공시는 빠진다


def test_filing_tag_rules():
    assert dart.filing_tag("아무 보고서", "B") == "주요사항"
    assert dart.filing_tag("영업(잠정)실적(공정공시)", "I") == "실적"
    assert dart.filing_tag("매출액또는손익구조30%(대규모법인은15%)이상변경", "I") == "실적"
    assert dart.filing_tag("[기재정정]단일판매ㆍ공급계약체결(자율공시)", "I") == "수주"
    assert dart.filing_tag("기업설명회(IR)개최", "I") == ""


def test_dart_error_status_raises():
    with pytest.raises(dart.DartError, match="010"):
        dart.parse_market_list(
            fixture_json("dart_error_010.json"), now=NOW, pblntf_ty="B", markets=YK
        )
    empty = {"status": "013", "message": "조회된 데이타가 없습니다."}
    assert dart.parse_market_list(empty, now=NOW, pblntf_ty="B", markets=YK) == []


def test_dart_listed_names_keep_listed_only():
    assert dart.parse_listed_names(corpcode_zip()) == {"SK하이닉스": "000660", "삼성전자": "005930"}
    with pytest.raises(dart.DartError):
        dart.parse_listed_names(fixture_bytes("dart_error_010.json"))


def test_dart_client_is_off_without_key(settings):
    assert dart.DartClient().enabled is False
    settings.dart_api_key = "k" * 40
    assert dart.DartClient().enabled is True


def test_dart_client_pages_through_market_filings(web, settings):
    settings.dart_api_key = "k" * 40
    seen = []

    def handler(request):
        seen.append(dict(request.url.params))
        return httpx.Response(
            200, json=fixture_json(f"dart_market_I_p{request.url.params['page_no']}.json")
        )

    web.add(dart.LIST_URL, handler)
    items = dart.DartClient(web.fetcher()).market_filings(now=NOW, pblntf_ty="I", markets=YK)
    assert [p["page_no"] for p in seen] == ["1", "2"]  # total_page 2 까지만
    assert "corp_code" not in seen[0]
    assert seen[0]["bgn_de"] == "20261125" and seen[0]["end_de"] == "20261126"
    assert seen[0]["pblntf_ty"] == "I" and seen[0]["page_count"] == "100"
    assert len(items) > 10 and all(i.tag == "수주" for i in items)

    seen.clear()
    dart.DartClient(web.fetcher()).market_filings(
        now=NOW,
        pblntf_ty="I",
        markets=YK,
        first_day=date(2026, 11, 23),
        last_day=date(2026, 11, 23),
    )
    assert seen[0]["bgn_de"] == seen[0]["end_de"] == "20261123"  # 지난 날은 하루씩


# ── SEC ───────────────────────────────────────────────────


def test_sec_current_earnings_real_sample():
    items = sec.parse_current_earnings(fixture_bytes("sec_current_8k.atom"))
    assert len(items) == 1  # 8-K 100건 중 Item 2.02 는 1건
    item = items[0]
    assert item.companies == ["USCB FINANCIAL HOLDINGS, INC."]
    assert item.title == "USCB FINANCIAL HOLDINGS, INC. · 실적 발표 (8-K Item 2.02)"
    assert item.url.startswith("https://www.sec.gov/Archives/edgar/data/1901637/")
    assert item.published_at == datetime(2026, 11, 25, 21, 35, 16)  # -05:00 -> UTC
    assert (item.tag, item.region, item.important) == ("실적", "US", True)


def test_sec_needs_user_agent(web):
    with pytest.raises(FetchError, match="sec_user_agent"):
        sec.SecEdgarClient(web.fetcher()).current_earnings("")
    assert web.calls == []  # 연락처 없이 SEC 를 부르지 않는다


def test_sec_403_explains_user_agent(web):
    web.add(sec.CURRENT_URL, "<title>SEC.gov | Request Rate Threshold Exceeded</title>", 403)
    with pytest.raises(FetchError, match="sec_user_agent") as info:
        sec.SecEdgarClient(web.fetcher()).current_earnings("Name someone@naver.com")
    assert info.value.status == 403
    feed_call = next(r for r in web.calls if r.url.path != "/robots.txt")
    assert feed_call.headers["User-Agent"] == "Name someone@naver.com"
    assert feed_call.url.params["action"] == "getcurrent"


def test_sec_respects_robots(web):
    web.robots["www.sec.gov"] = "User-agent: *\nDisallow: /cgi-bin/\n"
    with pytest.raises(FetchError, match="robots"):
        sec.SecEdgarClient(web.fetcher()).current_earnings("Name name@example.com")
    assert web.urls() == ["https://www.sec.gov/robots.txt"]
