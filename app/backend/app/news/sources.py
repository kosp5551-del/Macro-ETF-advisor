"""출처별 수집을 돌리고 결과를 RawItem 으로 모은다. 출처 하나가 실패해도 나머지는 계속한다."""

from collections.abc import Callable
from datetime import UTC, date, datetime, timedelta
from zoneinfo import ZoneInfo

from app.core.logging import get_logger
from app.news.collectors import RawItem
from app.news.collectors.dart import DartClient
from app.news.collectors.rss import FeedClient, RobotsBlocked
from app.news.collectors.sec import SecEdgarClient
from app.news.collectors.sitemap import NewsSitemapClient
from app.news.http import FetchError
from app.news.repository import LookupRepository, SourceStateRepository
from app.news.settings import Feed, NewsSettings

log = get_logger(__name__)
KST = ZoneInfo("Asia/Seoul")

LOOKUP_MAX_AGE = timedelta(days=7)
# 피드·사이트맵에 남아 있는 오래된 기사는 들이지 않는다 (사이트맵이 2~3일치를 담는다)
FEED_MAX_AGE = timedelta(days=4)
DART_TYPES = {"B": "DART 주요사항", "I": "DART 실적·수주"}
SEC_LABEL = "SEC 실적 공시 (8-K)"
DART_BACKFILL_KEY = "dart_backfilled_days"
DONE_FOREVER = timedelta(days=3650)


def start_of(day_text: str) -> datetime:
    """설정의 시작 날짜(서울) 0시를 UTC 로. 형식이 틀리면 아주 이른 시각 (거르지 않음)."""
    try:
        day = date.fromisoformat(day_text)
    except ValueError:
        return datetime(2000, 1, 1)
    return datetime(day.year, day.month, day.day, tzinfo=KST).astimezone(UTC).replace(tzinfo=None)


class SourceCollector:
    """뉴스 피드·사이트맵·DART·SEC 를 차례로 불러 RawItem 목록을 만들고, 출처별 결과를 남긴다."""

    def __init__(
        self,
        feeds: FeedClient | None = None,
        dart: DartClient | None = None,
        sec: SecEdgarClient | None = None,
        lookups: LookupRepository | None = None,
        states: SourceStateRepository | None = None,
        sitemaps: NewsSitemapClient | None = None,
    ) -> None:
        self.feeds = feeds or FeedClient()
        self.dart = dart or DartClient()
        self.sec = sec or SecEdgarClient()
        self.lookups = lookups or LookupRepository()
        self.states = states or SourceStateRepository()
        self.sitemaps = sitemaps or NewsSitemapClient(self.feeds.fetcher)

    def labels(self, settings: NewsSettings) -> set[str]:
        """지금 설정에서 쓰는 출처 이름들 (수집 상태 표에 남길 것)."""
        names = {f"RSS · {f.name}" for f in settings.feeds}
        names |= {f"사이트맵 · {f.name}" for f in settings.sitemaps}
        return names | set(DART_TYPES.values()) | {SEC_LABEL, "DART 상장사 이름표"}

    # ── 뉴스 ──────────────────────────────────────────────

    def news(self, settings: NewsSettings, now: datetime) -> list[RawItem]:
        items: list[RawItem] = []
        for feed in settings.feeds:
            items += self._run(
                f"RSS · {feed.name}",
                lambda feed=feed: [
                    self._item(feed, e.title, e.link, e.published_at or now, e.summary, e.publisher)
                    for e in self.feeds.fetch(feed.url)
                ],
            )
        for feed in settings.sitemaps:
            items += self._run(
                f"사이트맵 · {feed.name}",
                lambda feed=feed: [
                    self._item(feed, e.title, e.link, e.published_at or now, "", "")
                    for e in self.sitemaps.fetch(feed.url)
                ],
            )
        cutoff = max(now - FEED_MAX_AGE, start_of(settings.start_date))
        return [i for i in items if i.published_at >= cutoff]

    @staticmethod
    def _item(
        feed: Feed, title: str, link: str, at: datetime, excerpt: str, publisher: str
    ) -> RawItem:
        return RawItem(
            source=f"rss:{feed.name}",
            kind="news",
            title=title,
            url=link,
            published_at=at,
            excerpt=excerpt,
            # 언론사 이름은 피드 이름의 첫 낱말 ("연합뉴스 경제" -> "연합뉴스").
            # 같은 언론사의 RSS·사이트맵이 한 사건을 다뤄도 언론사 1곳으로 센다.
            publisher=publisher or feed.name.split()[0],
            lang=feed.lang,
            region=feed.region,
        )

    # ── 공시 ──────────────────────────────────────────────

    def filings(self, settings: NewsSettings, now: datetime) -> list[RawItem]:
        items: list[RawItem] = []
        if self.dart.enabled:
            for pblntf_ty, label in DART_TYPES.items():
                items += self._run(
                    label,
                    lambda t=pblntf_ty: self.dart.market_filings(
                        now=now, pblntf_ty=t, markets=settings.dart_markets
                    ),
                )
            items += self._dart_backfill(settings, now)
        else:
            for label in DART_TYPES.values():
                self.states.record(label, ok=False, detail="DART_API_KEY 가 없어 꺼져 있습니다.")
        items += self._run(SEC_LABEL, lambda: self.sec.current_earnings(settings.sec_user_agent))
        return items

    def _dart_backfill(self, settings: NewsSettings, now: datetime) -> list[RawItem]:
        """시작 날짜부터 그제까지, 아직 채우지 않은 날의 DART 공시를 하루씩 한 번만 부른다.

        어제·오늘은 평소 조회(어제~오늘)가 맡는다. 실패한 날은 다음 수집 때 다시 시도한다.
        """
        try:
            first = date.fromisoformat(settings.start_date)
        except ValueError:
            return []
        today = now.replace(tzinfo=UTC).astimezone(KST).date()
        done = self.lookups.get(DART_BACKFILL_KEY, DONE_FOREVER) or {}
        items: list[RawItem] = []
        day = first
        while day <= today - timedelta(days=2):
            key = day.isoformat()
            if key not in done:
                got: list[RawItem] = []
                ok = True
                for pblntf_ty in DART_TYPES:
                    try:
                        got += self.dart.market_filings(
                            now=now,
                            pblntf_ty=pblntf_ty,
                            markets=settings.dart_markets,
                            first_day=day,
                            last_day=day,
                        )
                    except (FetchError, ValueError) as e:
                        ok = False
                        log.warning("DART %s 공시 채우기 실패: %s", key, e)
                if ok:
                    done[key] = len(got)
                    items += got
            day += timedelta(days=1)
        self.lookups.put(DART_BACKFILL_KEY, done)
        return items

    # ── 회사 이름표 ───────────────────────────────────────

    def listed_names(self) -> list[str]:
        """DART 상장사 이름들 (7일 동안 저장해 두고 쓴다). 키가 없으면 빈 목록."""
        if not self.dart.enabled:
            return []
        cached = self.lookups.get("dart_listed_names", LOOKUP_MAX_AGE)
        if cached is not None:
            return list(cached)
        try:
            names = self.dart.listed_names()
        except (FetchError, ValueError) as e:
            self.states.record("DART 상장사 이름표", ok=False, detail=str(e))
            log.warning("DART 상장사 이름표 조회 실패: %s", e)
            return []
        self.lookups.put("dart_listed_names", names)
        self.states.record("DART 상장사 이름표", ok=True, items=len(names))
        return list(names)

    # ── 공통 ──────────────────────────────────────────────

    def _run(self, label: str, fetch: Callable[[], list[RawItem]]) -> list[RawItem]:
        try:
            items = fetch()
        except RobotsBlocked as e:
            self.states.record(label, ok=False, detail=str(e))
            return []
        except (FetchError, ValueError) as e:
            self.states.record(label, ok=False, detail=str(e))
            log.warning("%s 수집 실패: %s", label, e)
            return []
        except Exception as e:  # 출처 하나의 예상 못 한 오류가 수집 전체를 멈추면 안 된다
            self.states.record(label, ok=False, detail=repr(e))
            log.exception("%s 수집 중 예상하지 못한 오류", label)
            return []
        self.states.record(label, ok=True, items=len(items))
        return items
