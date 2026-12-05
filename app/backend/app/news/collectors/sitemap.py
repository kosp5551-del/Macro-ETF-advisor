"""언론사 뉴스 사이트맵(Google 뉴스 사이트맵 형식) 읽기 - 기사 제목·주소·발행 시각.

왜 쓰나: RSS 는 최근 몇 시간~하루치만 담는다. 뉴스 사이트맵은 각 언론사가 robots.txt 에
"Sitemap:" 으로 알려 둔 기계용 목록이고, 최근 2~3일치 기사 제목을 담고 있어서
지난 날짜를 채우고 하루 기사 수를 늘리는 데 쓴다. 기사 본문 페이지는 부르지 않는다.

확인 출처 (2026-11-26, 각 사이트 robots.txt 의 Sitemap 줄 + 실제 응답):
- 형식: https://developers.google.com/search/docs/crawling-indexing/sitemaps/news-sitemap
  <url><loc>주소</loc><news:news><news:publication_date>2026-11-26T21:06:01+09:00
  </news:publication_date><news:title>제목</news:title></news:news></url>
- 실제 응답 샘플: tests/fixtures/sitemap_*.xml (각 8건만 남김). 받은 날 건수와 날짜 범위:
  연합뉴스 news-sitemap3~6 각 400~1000건 (11/24~26), 한국경제 latest-article 960건 (11/24~26),
  매일경제 latest-articles 1,861건 (11/23~26), 이데일리 latest-article 1,000건 (11/25~26),
  머니투데이 latest 1,000건 (11/23~26), 서울경제 latestnews 455건.
- 쓰지 않는 것: 날짜별 사이트맵(한경 daily-article/20261123.xml 등)은 주소만 있고 제목이 없다.
  제목을 얻으려면 기사 페이지를 하나씩 불러야 해서(크롤링) 쓰지 않는다.
"""

import xml.etree.ElementTree as ET
from dataclasses import dataclass
from datetime import datetime

from app.news.collectors.rss import RobotsBlocked
from app.news.http import HttpFetcher
from app.news.textutil import clean_text, parse_datetime


@dataclass
class SitemapEntry:
    title: str
    link: str
    published_at: datetime | None


def _local(tag: str) -> str:
    return tag.rsplit("}", 1)[-1].lower()


def parse_news_sitemap(body: bytes) -> list[SitemapEntry]:
    """뉴스 사이트맵에서 항목을 꺼낸다. 제목이 없는 항목은 건너뛴다. 형식이 깨지면 ValueError."""
    try:
        root = ET.fromstring(body.lstrip(b"\xef\xbb\xbf"))
    except ET.ParseError as e:
        raise ValueError(f"사이트맵 XML 을 읽을 수 없습니다: {e}") from e
    entries = []
    for node in root.iter():
        if _local(node.tag) != "url":
            continue
        found: dict[str, str] = {}
        for child in node.iter():
            name = _local(child.tag)
            if name in ("loc", "title", "publication_date") and name not in found:
                found[name] = (child.text or "").strip()
        title, link = clean_text(found.get("title", "")), found.get("loc", "")
        if title and link.startswith("http"):
            entries.append(SitemapEntry(title, link, parse_datetime(found.get("publication_date"))))
    return entries


class NewsSitemapClient:
    """뉴스 사이트맵 주소 하나를 받아 항목 목록으로 돌려준다. robots.txt 가 막으면 부르지 않는다."""

    def __init__(self, fetcher: HttpFetcher | None = None) -> None:
        self.fetcher = fetcher or HttpFetcher()

    def fetch(self, url: str, *, cache_seconds: float = 1200) -> list[SitemapEntry]:
        if not self.fetcher.allowed_by_robots(url):
            raise RobotsBlocked(f"{url} 은 robots.txt 가 자동 접근을 막고 있어 가져오지 않습니다.")
        res = self.fetcher.get(url, cache_seconds=cache_seconds)
        return parse_news_sitemap(res.content)
