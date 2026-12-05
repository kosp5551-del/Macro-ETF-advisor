"""news 테스트 도우미: 저장된 응답 샘플로 응답하는 가짜 네트워크와 샘플 설정.

실제 네트워크 호출은 하지 않는다. FakeWeb 에 등록하지 않은 주소를 부르면 테스트가 실패한다.
"""

import io
import json
import zipfile
from datetime import datetime
from pathlib import Path

import httpx
import yaml

from app.news.collectors.dart import CORP_CODE_URL, LIST_URL
from app.news.collectors.sec import CURRENT_URL
from app.news.http import HttpFetcher

FIXTURES = Path(__file__).parent / "fixtures"
NOW = datetime(2026, 11, 26, 7, 0)  # UTC = 서울 16:00

# 테스트에서 쓰는 피드 목록 (config/news.yaml 의 feeds 로 넣는다) -> 저장된 샘플
TEST_FEEDS = [
    ("연합뉴스 경제", "https://www.yna.co.kr/rss/economy.xml", "KR", "rss_yonhap_economy.xml"),
    ("한국경제 증권", "https://www.hankyung.com/feed/finance", "KR", "rss_hankyung_finance.xml"),
    ("매일경제 증권", "https://www.mk.co.kr/rss/50200011/", "KR", "rss_mk_stock.xml"),
    ("CNBC Top News", "https://www.cnbc.com/id/100003114/device/rss/rss.html", "US",
     "rss_cnbc_markets.xml"),
    ("CNBC Economy", "https://www.cnbc.com/id/20910258/device/rss/rss.html", "US",
     "rss_cnbc_markets.xml"),  # 같은 샘플: 두 피드에 같은 기사가 와도 한 번만 저장되는지 본다
    ("MarketWatch", "https://feeds.content.dowjones.io/public/rss/mw_topstories", "US",
     "rss_marketwatch_top.xml"),
    ("Fed 보도자료", "https://www.federalreserve.gov/feeds/press_all.xml", "US",
     "rss_fed_press.xml"),
]  # fmt: skip

# 테스트에서 쓰는 뉴스 사이트맵 -> 저장된 샘플 (각 8건)
TEST_SITEMAPS = [
    ("연합뉴스 사이트맵", "https://www.yna.co.kr/news-sitemap3.xml", "sitemap_yonhap.xml"),
    ("한국경제 사이트맵", "https://www.hankyung.com/sitemap/latest-article.xml",
     "sitemap_hankyung.xml"),
    ("서울경제 사이트맵", "https://www.sedaily.com/sitemap/latestnews", "sitemap_sedaily.xml"),
]  # fmt: skip


def fixture_bytes(name: str) -> bytes:
    return (FIXTURES / name).read_bytes()


def fixture_json(name: str) -> dict:
    return json.loads(fixture_bytes(name))


def corpcode_zip() -> bytes:
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as zf:
        zf.writestr("CORPCODE.xml", fixture_bytes("dart_corpcode.xml"))
    return buf.getvalue()


class FakeWeb:
    """주소별로 정해 둔 응답을 돌려주는 가짜 전송 계층. 부른 주소를 기록한다."""

    def __init__(self) -> None:
        self.routes: dict[str, object] = {}
        self.calls: list[httpx.Request] = []
        self.robots: dict[str, str] = {}

    def add(self, url: str, body, status: int = 200, content_type: str = "") -> None:
        """url 은 쿼리를 뺀 주소. body 는 bytes / str / dict / 함수(request) -> httpx.Response."""
        self.routes[url] = (body, status, content_type)

    def handler(self, request: httpx.Request) -> httpx.Response:
        self.calls.append(request)
        url = str(request.url.copy_with(query=None))
        if request.url.path == "/robots.txt":
            text = self.robots.get(request.url.host)
            return httpx.Response(404) if text is None else httpx.Response(200, text=text)
        if url not in self.routes:
            raise AssertionError(f"테스트에 없는 주소를 불렀습니다: {request.url}")
        body, status, content_type = self.routes[url]
        if callable(body):
            return body(request)
        if isinstance(body, dict):
            return httpx.Response(status, json=body)
        headers = {"content-type": content_type} if content_type else {}
        content = body.encode() if isinstance(body, str) else body
        return httpx.Response(status, content=content, headers=headers)

    def fetcher(self) -> HttpFetcher:
        return HttpFetcher(transport=httpx.MockTransport(self.handler), sleep=lambda _s: None)

    def urls(self) -> list[str]:
        return [str(r.url) for r in self.calls]


def write_yaml(folder: Path, name: str, data: dict) -> None:
    (folder / f"{name}.yaml").write_text(yaml.safe_dump(data, allow_unicode=True), "utf-8")


def news_settings(**extra) -> dict:
    """config/news.yaml 내용: 테스트 피드·사이트맵 + SEC User-Agent + 덮어쓸 값."""
    feeds = [
        {"name": name, "url": url, "region": region, "lang": "en" if region == "US" else "ko"}
        for name, url, region, _ in TEST_FEEDS
    ]
    sitemaps = [{"name": name, "url": url} for name, url, _ in TEST_SITEMAPS]
    return {
        "feeds": feeds,
        "sitemaps": sitemaps,
        "sec_user_agent": "Tester tester@example.com",
        **extra,
    }


def dart_market_handler(*, with_earnings: bool = True, seen: list | None = None):
    """DART 전체 시장 공시검색 가짜 응답 (실제 응답 샘플, 쪽 번호대로).

    with_earnings 면 거래소공시 1쪽 앞에 합성 실적 공시 샘플을 붙인다.
    seen 을 주면 받은 요청의 (bgn_de, end_de, pblntf_ty, page_no) 를 적는다.
    """

    def handler(request: httpx.Request) -> httpx.Response:
        params = request.url.params
        assert "corp_code" not in params  # 전체 회사 조회
        kind, page = params["pblntf_ty"], params["page_no"]
        if seen is not None:
            seen.append((params["bgn_de"], params["end_de"], kind, page))
        payload = fixture_json(f"dart_market_{kind}_p{page}.json")
        if with_earnings and kind == "I" and page == "1":
            extra = fixture_json("dart_market_I_synthetic_earnings.json")["list"]
            payload = {**payload, "list": extra + payload["list"]}
        return httpx.Response(200, json=payload)

    return handler


def serve_everything(web: FakeWeb, *, with_earnings: bool = True) -> None:
    for _name, url, _region, fixture in TEST_FEEDS:
        web.add(url, fixture_bytes(fixture))
    for _name, url, fixture in TEST_SITEMAPS:
        web.add(url, fixture_bytes(fixture))
    web.add(CORP_CODE_URL, corpcode_zip())
    web.add(LIST_URL, dart_market_handler(with_earnings=with_earnings))
    web.add(CURRENT_URL, fixture_bytes("sec_current_8k.atom"), content_type="application/atom+xml")
