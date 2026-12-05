"""news 모듈 설정. 기본값은 여기 있고, config/news.yaml 이 있으면 그 값으로 덮어쓴다.

config/news.yaml 은 선택 사항이다 (없어도 동작한다). 키 이름은 아래 NewsSettings 의 필드와 같다. 예:

    briefing_time: "08:00"            # 아침 브리핑 시각 (서울)
    daily_pick_macro: 30              # 하루에 골라 요약해서 보여줄 거시 뉴스 묶음 수
    daily_pick_company: 30            # 같은 기업 뉴스 묶음 수
    summary_daily_call_limit: 20      # news 가 하루에 쓰는 claude 호출 상한
    sec_user_agent: "이름 메일주소"    # SEC 최신 공시 목록을 부를 때 밝히는 연락처
    feeds:                            # 주면 기본 피드 목록을 통째로 바꾼다
      - {name: 연합뉴스 경제, url: "https://www.yna.co.kr/rss/economy.xml", region: KR}

출처 확인 (2026-11-26, 실제 호출 + 각 사이트 robots.txt):
- 아래 기본 피드는 모두 200 응답과 item 을 확인했다 (피드마다 30~120건, 대부분 당일 기사).
  robots.txt 는 yna.co.kr / hankyung.com / mk.co.kr / etnews.com / edaily.co.kr /
  biz.chosun.com / www.cnbc.com 이 해당 경로를 허용하고,
  federalreserve.gov / feeds.content.dowjones.io 는 robots.txt 가 없다.
  피드를 받을 때마다 HttpFetcher.allowed_by_robots 로 다시 확인한다.
- 뉴스 사이트맵(DEFAULT_SITEMAPS)은 각 사이트 robots.txt 의 "Sitemap:" 줄에서 찾았고 실제 응답을
  확인했다 (자세한 것은 collectors/sitemap.py). 참고: 매일경제 robots.txt 는 GPTBot·ClaudeBot·
  anthropic-ai 같은 AI 수집 봇을 막는다. 이 앱의 User-Agent 는 거기에 들지 않아 허용되지만,
  꺼리고 싶으면 config/news.yaml 의 feeds·sitemaps 에서 매일경제를 빼면 된다.
- 확인했지만 넣지 않은 것: 한국경제 산업(/feed/industry) 404, Yahoo /news/rssindex 404,
  MarketWatch marketpulse (날짜가 뒤섞여 온다).
- 쓰지 않는 것:
  Google News RSS (news.google.com/rss) - robots.txt 가 /rss 를 허용하지 않는다.
  feeds.finance.yahoo.com - robots.txt Disallow: /.
  search.cnbc.com 피드 - robots.txt 가 막는다 (www.cnbc.com/id/.../rss.html 로 받는다).
  네이버 증권 (finance.naver.com, m.stock.naver.com) - robots.txt Disallow: /.
  네이버 블로그 RSS (rss.blog.naver.com) - robots.txt 가 모든 봇에 Disallow: /.
  네이버 검색 API - docs/SETUP.md 5번 (종량제 구조) + 검색 API 약관 2.3 이
  "데이터를 AI에 입력하거나 ... 활용하는 행위" 를 금지한다 (developers.naver.com/products/terms).
"""

from dataclasses import dataclass, field, fields
from typing import Any

from app.core.config import load_yaml


@dataclass(frozen=True)
class Feed:
    name: str
    url: str
    region: str = "KR"  # KR 또는 US. US 피드는 아침 브리핑의 "밤사이 미국" 재료가 된다.
    lang: str = "ko"


def _us(name: str, url: str) -> Feed:
    return Feed(name, url, "US", "en")


DEFAULT_FEEDS: tuple[Feed, ...] = (
    Feed("연합뉴스 경제", "https://www.yna.co.kr/rss/economy.xml"),
    Feed("연합뉴스 마켓+", "https://www.yna.co.kr/rss/market.xml"),
    Feed("연합뉴스 산업", "https://www.yna.co.kr/rss/industry.xml"),
    Feed("한국경제 경제", "https://www.hankyung.com/feed/economy"),
    Feed("한국경제 증권", "https://www.hankyung.com/feed/finance"),
    Feed("한국경제 IT", "https://www.hankyung.com/feed/it"),
    Feed("한국경제 국제", "https://www.hankyung.com/feed/international"),
    Feed("매일경제 경제", "https://www.mk.co.kr/rss/30100041/"),
    Feed("매일경제 기업", "https://www.mk.co.kr/rss/50100032/"),
    Feed("매일경제 증권", "https://www.mk.co.kr/rss/50200011/"),
    Feed("매일경제 국제", "https://www.mk.co.kr/rss/30300018/"),
    Feed("전자신문", "https://rss.etnews.com/Section901.xml"),
    Feed("이데일리 증권", "http://rss.edaily.co.kr/stock_news.xml"),
    Feed("조선비즈", "https://biz.chosun.com/arc/outboundfeeds/rss/?outputType=xml"),
    _us("CNBC Top News", "https://www.cnbc.com/id/100003114/device/rss/rss.html"),
    _us("CNBC Economy", "https://www.cnbc.com/id/20910258/device/rss/rss.html"),
    _us("CNBC Earnings", "https://www.cnbc.com/id/15839135/device/rss/rss.html"),
    _us("CNBC Technology", "https://www.cnbc.com/id/19854910/device/rss/rss.html"),
    _us("CNBC Finance", "https://www.cnbc.com/id/10000664/device/rss/rss.html"),
    _us("MarketWatch", "https://feeds.content.dowjones.io/public/rss/mw_topstories"),
    _us("Fed 보도자료", "https://www.federalreserve.gov/feeds/press_all.xml"),
)

# 뉴스 사이트맵 (제목·주소·시각만, 최근 2~3일치). 확인 출처는 collectors/sitemap.py.
# 피드 이름의 첫 낱말이 언론사 이름이 된다 (RSS 와 같은 언론사면 한 곳으로 센다).
DEFAULT_SITEMAPS: tuple[Feed, ...] = (
    *(
        Feed(f"연합뉴스 사이트맵{n}", f"https://www.yna.co.kr/news-sitemap{n}.xml")
        for n in (3, 4, 5, 6)
    ),
    Feed("한국경제 사이트맵", "https://www.hankyung.com/sitemap/latest-article.xml"),
    Feed("매일경제 사이트맵", "https://www.mk.co.kr/sitemap/latest-articles/"),
    Feed("이데일리 사이트맵", "https://www.edaily.co.kr/sitemap/latest-article.xml"),
    Feed("머니투데이 사이트맵", "https://www.mt.co.kr/sitemap/latest.xml"),
    Feed("서울경제 사이트맵", "https://www.sedaily.com/sitemap/latestnews"),
)


@dataclass(frozen=True)
class NewsSettings:
    """news 모듈의 동작 설정값."""

    collect_interval_minutes: int = 30
    filing_interval_minutes: int = 10
    blog_interval_minutes: int = 60
    briefing_time: str = "08:00"  # Asia/Seoul
    # 하루(서울 날짜)마다 중요한 순으로 골라 요약해 보여줄 뉴스 묶음 수. 거시·기업 따로 센다.
    daily_pick_macro: int = 30
    daily_pick_company: int = 30
    # 이 날짜(서울)부터의 뉴스를 모은다. 사이트맵이 2~3일치를 담고 있어 그 범위 안이면 채워진다.
    # DART 공시는 이 날짜부터 하루씩 한 번 채운다.
    start_date: str = "2026-11-23"
    # news 모듈이 하루에 쓸 요약 호출 횟수 상한 (호출 1번 = 묶음 최대 10개).
    # core 의 LLM_DAILY_CALL_LIMIT 과 별개이고, 둘 다 지킨다.
    summary_daily_call_limit: int = 20
    summary_max_clusters_per_run: int = 60
    retention_days: int = 30
    # DART 전체 시장 공시 중 가져올 시장. Y 유가증권, K 코스닥 (공식 문서의 corp_cls)
    dart_markets: tuple[str, ...] = ("Y", "K")
    # SEC 가 요구하는 "이름 이메일" 형식. 없으면 SEC 실적 공시(8-K Item 2.02)를 가져오지 않는다.
    sec_user_agent: str = ""
    feeds: tuple[Feed, ...] = field(default=DEFAULT_FEEDS)
    sitemaps: tuple[Feed, ...] = field(default=DEFAULT_SITEMAPS)


class NewsSettingsLoader:
    """config/news.yaml 을 읽어 NewsSettings 를 만든다. 잘못된 값은 기본값으로 둔다."""

    def load(self) -> NewsSettings:
        raw = load_yaml("news")
        defaults = NewsSettings()
        values: dict[str, Any] = {}
        for f in fields(NewsSettings):
            if raw.get(f.name) in (None, ""):
                continue  # 키가 없거나 값을 비워 둔 것(`sec_user_agent: ""`)은 기본값을 쓴다
            try:
                values[f.name] = self._coerce(f.name, raw[f.name], getattr(defaults, f.name))
            except (TypeError, ValueError):
                continue
        return NewsSettings(**values)

    @staticmethod
    def _coerce(name: str, value: Any, default: Any) -> Any:
        if name in ("feeds", "sitemaps"):
            return tuple(
                Feed(
                    str(item["name"]),
                    str(item["url"]),
                    str(item.get("region", "KR")).upper(),
                    str(item.get("lang", "ko")),
                )
                for item in value or []
                if isinstance(item, dict) and item.get("name") and item.get("url")
            )
        if isinstance(default, bool):
            return bool(value)
        if isinstance(default, int):
            return int(value)
        if isinstance(default, tuple):
            return tuple(str(v) for v in (value or []))
        return str(value)
