"""news 모듈의 창구. 역할별 클래스를 조립해 수집 -> 분류·묶기 -> 하루 주요 뉴스 고르기 -> 요약
-> 흐름(뜨는 산업·실적) -> 브리핑 흐름을 진행한다.

규칙: app.core 만 import 한다. 다른 모듈(rates 등)을 직접 import 하지 않는다.
"""

import threading
from collections.abc import Callable
from contextlib import asynccontextmanager
from datetime import UTC, date, datetime, timedelta
from typing import Any
from zoneinfo import ZoneInfo

from app.core import notify as core_notify
from app.core import scheduler as core_scheduler
from app.core.logging import get_logger
from app.core.module import ModuleService
from app.news.blogger_store import Blogger, Bloggers, BloggerStore
from app.news.blogs import BlogWatcher
from app.news.briefing import BriefingBuilder
from app.news.classify import INDUSTRIES, CompanyNames, NewsClassifier
from app.news.ingest import ClusterIngestor
from app.news.picker import DailyPicker
from app.news.repository import (
    BriefingRepository,
    LookupRepository,
    NewsRepository,
    SchemaUpgrader,
    SourceStateRepository,
    UsageRepository,
)
from app.news.schemas import (
    BloggerView,
    BriefingView,
    ClusterQuery,
    ClusterView,
    CollectResult,
    SourceStateView,
    SummaryBudget,
    TrendView,
)
from app.news.settings import NewsSettings, NewsSettingsLoader
from app.news.sources import SourceCollector
from app.news.summarizer import ClusterSummarizer
from app.news.textutil import utcnow
from app.news.trends import TrendAnalyzer

log = get_logger(__name__)
KST = ZoneInfo("Asia/Seoul")
TREND_PREVIOUS_DAYS = 3
REPICK_DAYS = 3  # 오늘과 그 앞 3일을 매번 다시 고른다 (사이트맵이 담는 기간)
# 경제와 관계없는 기사를 거르는 규칙(relevance.py, classify.py)을 바꾸면 이 값을 바꾼다.
# 그러면 다음 수집 때 한 번, 이미 저장된 묶음도 새 규칙으로 걸러 지운다.
OFF_TOPIC_RULES_VERSION = "2026-12-06"
OFF_TOPIC_KEY = "off_topic_rules_version"


def _kst_midnight_utc(day: date) -> datetime:
    """서울 날짜 day 의 0시를 UTC 로."""
    local = datetime(day.year, day.month, day.day, tzinfo=KST)
    return local.astimezone(UTC).replace(tzinfo=None)


def _kst_day(now: datetime) -> date:
    return now.replace(tzinfo=UTC).astimezone(KST).date()


class NewsService(ModuleService):
    """뉴스·공시 수집부터 하루 주요 뉴스·흐름·브리핑·블로거 바로가기까지의 흐름을 진행한다."""

    name = "news"
    features = {"DART 공시": ["dart_api_key"]}

    def __init__(
        self,
        settings_loader: NewsSettingsLoader | None = None,
        blogger_store: BloggerStore | None = None,
        collector: SourceCollector | None = None,
        ingestor: ClusterIngestor | None = None,
        summarizer: ClusterSummarizer | None = None,
        blogs: BlogWatcher | None = None,
        briefing_builder: BriefingBuilder | None = None,
        trend_analyzer: TrendAnalyzer | None = None,
        repo: NewsRepository | None = None,
        briefings: BriefingRepository | None = None,
        states: SourceStateRepository | None = None,
        usage: UsageRepository | None = None,
        upgrader: SchemaUpgrader | None = None,
        lookups: LookupRepository | None = None,
        send: Callable[[str], None] | None = None,
        clock: Callable[[], datetime] = utcnow,
    ) -> None:
        self.settings_loader = settings_loader or NewsSettingsLoader()
        self.blogger_store = blogger_store or BloggerStore()
        self.repo = repo or NewsRepository()
        self.states = states or SourceStateRepository()
        self.usage = usage or UsageRepository()
        self.collector = collector or SourceCollector(states=self.states)
        self.ingestor = ingestor or ClusterIngestor(self.repo)
        self.summarizer = summarizer or ClusterSummarizer(self.repo, self.usage)
        self.send = send or core_notify.notify
        self.blogs = blogs or BlogWatcher()
        self.briefing_builder = briefing_builder or BriefingBuilder()
        self.trend_analyzer = trend_analyzer or TrendAnalyzer()
        self.briefings = briefings or BriefingRepository()
        self.upgrader = upgrader or SchemaUpgrader()
        self.lookups = lookups or LookupRepository()
        self.clock = clock
        self._lock = threading.Lock()
        self._pick_lock = threading.Lock()

    @property
    def settings(self) -> NewsSettings:
        return self.settings_loader.load()

    # ── 상태 ──────────────────────────────────────────────

    def status(self) -> dict[str, Any]:
        base = super().status()
        base["implemented"] = True
        base["unread"] = self.repo.unread_counts()
        return base

    def sources(self) -> list[SourceStateView]:
        return self.states.all()

    def budget(self) -> SummaryBudget:
        return SummaryBudget(
            calls_today=self.usage.calls(datetime.now(KST).date().isoformat()),
            daily_limit=self.settings.summary_daily_call_limit,
            pending=self.repo.pending_summary_count(),
        )

    # ── 수집 흐름 ─────────────────────────────────────────

    def collect(self, *, news: bool = True, filings: bool = True) -> CollectResult:
        """한 번 수집한다. 이미 다른 수집이 돌고 있으면 건너뛴다."""
        if not self._lock.acquire(blocking=False):
            return CollectResult(running=True)
        try:
            return self._collect(news=news, filings=filings)
        finally:
            self._lock.release()

    def _collect(self, *, news: bool, filings: bool) -> CollectResult:
        settings, now = self.settings, self.clock()
        classifier = self.classifier()
        self.relabel_old_clusters(classifier)
        self.drop_off_topic_once(classifier)
        items = []
        if filings:
            items += self.collector.filings(settings, now)
        if news:
            items += self.collector.news(settings, now)
        ingested = self.ingestor.ingest(items, classifier, now)
        result = CollectResult(
            fetched=len(items),
            new_articles=ingested.new_articles,
            new_clusters=ingested.new_clusters,
        )
        if news:
            result.picked = self.pick_daily(now, settings)
            result.summarized = self.summarizer.run(
                daily_limit=settings.summary_daily_call_limit,
                max_clusters=settings.summary_max_clusters_per_run,
            )
            self.repo.prune(now - timedelta(days=settings.retention_days))
            self.states.forget(self.collector.labels(settings))
        log.info("뉴스 수집: %s", result.model_dump())
        return result

    def classifier(self) -> NewsClassifier:
        return NewsClassifier(CompanyNames(self.collector.listed_names()))

    def pick_daily(self, now: datetime, settings: NewsSettings) -> int:
        """최근 며칠(서울)의 주요 뉴스를 다시 고른다. 사이트맵이 2~3일치를 담아서 지난 날에도
        기사가 늦게 붙을 수 있다. 시작 날짜보다 앞은 고르지 않는다."""
        today = _kst_day(now)
        first = today - timedelta(days=REPICK_DAYS)
        try:
            first = max(first, date.fromisoformat(settings.start_date))
        except ValueError:
            pass
        days, day = [], first
        while day <= today:
            days.append(day)
            day += timedelta(days=1)
        return self.repick_days(days, settings)

    def repick_days(self, days: list[date], settings: NewsSettings) -> int:
        """그 날들(서울)의 주요 뉴스를 안 읽은 묶음 가운데서 다시 고른다. 고른 수를 돌려준다."""
        picker = DailyPicker(settings.daily_pick_macro, settings.daily_pick_company)
        picked = 0
        with self._pick_lock:  # 수집 스레드와 읽음 표시가 같은 날을 동시에 고르지 않게
            for day in sorted(set(days)):
                start = _kst_midnight_utc(day)
                end = start + timedelta(days=1)
                ids = picker.pick(self.repo.pick_candidates(start, end))
                picked += self.repo.set_picks(start, end, ids)
        return picked

    def relabel_old_clusters(self, classifier: NewsClassifier) -> int:
        """처음 버전(관심종목 방식)이 만든 묶음에 분류를 붙인다. 붙일 것이 없으면 바로 끝난다.

        거시도 기업도 아니라고 나온 것은 빈 채로 남고 화면에 나오지 않는다.
        """
        old = self.repo.unlabeled()
        labeled = 0
        for row in old:
            labels = classifier.label(row.item)
            if labels.section:
                self.repo.save_labels(row.cluster_id, labels)
                labeled += 1
        if labeled:
            log.info("예전 묶음 %d개를 분류했습니다", labeled)
        return labeled

    def drop_off_topic_once(self, classifier: NewsClassifier) -> int:
        """거르는 규칙이 바뀐 뒤 처음 수집할 때 한 번: 이미 저장된 뉴스 묶음 중 새 규칙이
        거시도 기업도 아니라고 보는 것(스포츠·연예·사건사고 등)을 지운다.

        새로 모으는 기사는 수집 때 걸러지고, 이전 규칙으로 들어온 것만 남아 있어서다.
        상장사 이름표가 없으면 회사 기사를 잘못 지울 수 있어 건너뛰고 다음 수집 때 한다.
        """
        done = self.lookups.get(OFF_TOPIC_KEY, timedelta(days=3650))
        if (done or {}).get("version") == OFF_TOPIC_RULES_VERSION:
            return 0
        if self.collector.dart.enabled and not len(classifier.companies):
            return 0
        ids = [
            row.cluster_id
            for row in self.repo.news_representatives()
            if not classifier.label(row.item).section
        ]
        dropped = self.repo.delete_clusters(ids)
        self.lookups.put(OFF_TOPIC_KEY, {"version": OFF_TOPIC_RULES_VERSION, "dropped": dropped})
        log.info(
            "경제와 관계없는 뉴스 묶음 %d개를 지웠습니다 (규칙 %s)",
            dropped,
            OFF_TOPIC_RULES_VERSION,
        )
        return dropped

    def collect_in_background(self) -> CollectResult:
        """화면의 "지금 수집" 버튼. 요약까지 몇 분 걸릴 수 있어 바로 돌려준다."""
        if self._lock.locked():
            return CollectResult(running=True)
        threading.Thread(target=self.collect, name="news-collect", daemon=True).start()
        return CollectResult(running=True)

    def collect_filings(self) -> CollectResult:
        return self.collect(news=False, filings=True)

    # ── 화면 조회 ─────────────────────────────────────────

    def clusters(self, query: ClusterQuery) -> list[ClusterView]:
        start = _kst_midnight_utc(date.fromisoformat(query.date_from)) if query.date_from else None
        end = (
            _kst_midnight_utc(date.fromisoformat(query.date_to)) + timedelta(days=1)
            if query.date_to
            else None
        )
        limit = max(1, min(query.limit, 500))
        if query.view == "filings":
            return self.repo.list_clusters(
                kind="filing",
                start=start,
                end=end,
                unread_only=query.unread_only,
                limit=limit,
                tag=query.tag,
            )
        return self.repo.list_clusters(
            kind="news",
            start=start,
            end=end,
            unread_only=query.unread_only,
            limit=limit,
            section=query.view,
            picked_only=query.picked_only,
            industry=query.industry if query.view == "company" else "",
        )

    def mark_read(self, ids: list[int], read: bool) -> int:
        """읽음 표시를 바꾸고, 그 뉴스가 든 날의 주요 뉴스를 다시 고른다.

        읽은 묶음은 주요 뉴스에서 빠지고 다음 순위의 안 읽은 묶음이 그 자리를 채운다.
        새로 들어온 묶음은 "요약 대기 중" 으로 두고 다음 수집 때 묶어서 요약한다
        (읽을 때마다 claude 를 부르면 하루 호출 상한을 금방 쓴다).
        """
        updated = self.repo.mark_read(ids, read)
        days = [_kst_day(t) for t in self.repo.news_times(ids)]
        if days:
            self.repick_days(days, self.settings)
        return updated

    @staticmethod
    def industry_names() -> list[str]:
        """화면의 산업 고르기 목록 (분류에 쓰는 산업 이름 그대로)."""
        return list(INDUSTRIES)

    def trends(self, day: str = "") -> TrendView:
        """그날(서울) 뜨는 산업과 실적 서프라이즈·쇼크. day 가 없으면 오늘."""
        the_day = date.fromisoformat(day) if day else _kst_day(self.clock())
        start = _kst_midnight_utc(the_day)
        return self._trend(the_day.isoformat(), start, start + timedelta(days=1))

    def _trend(self, label: str, start: datetime, end: datetime) -> TrendView:
        previous_start = start - timedelta(days=TREND_PREVIOUS_DAYS)
        return self.trend_analyzer.build(
            day=label,
            today=self.repo.clusters_between(start, end),
            previous=self.repo.clusters_between(previous_start, start, kind="news"),
            previous_days=TREND_PREVIOUS_DAYS,
        )

    # ── 블로거 ────────────────────────────────────────────

    def bloggers(self) -> list[BloggerView]:
        return self.blogs.views(self.blogger_store.load())

    def save_bloggers(self, bloggers: Bloggers) -> list[BloggerView]:
        self.blogger_store.save(bloggers.bloggers)
        return self.bloggers()

    def refresh_blogs(self) -> int:
        return self.blogs.refresh(self.blogger_store.load(), self.clock())

    def refresh_blogs_in_background(self) -> None:
        threading.Thread(target=self.refresh_blogs, name="news-blogs", daemon=True).start()

    def mark_blog_seen(self, url: str) -> None:
        self.blogs.mark_seen(url)

    def blogger_list(self) -> list[Blogger]:
        return self.blogger_store.load()

    # ── 아침 브리핑 ───────────────────────────────────────

    def latest_briefing(self) -> BriefingView | None:
        return self.briefings.latest()

    def make_briefing(self, *, send: bool = True) -> BriefingView:
        """지금 시점의 브리핑을 만들어 저장하고, send 면 알림으로 보낸다."""
        now = self.clock()
        local = now.replace(tzinfo=UTC).astimezone(KST)
        day = local.date().isoformat()
        # 밤사이 = 전날 서울 16시(국내 장 마감 뒤)부터 지금까지
        overnight_start = (local - timedelta(days=1)).replace(hour=16, minute=0, second=0)
        overnight_start = overnight_start.astimezone(UTC).replace(tzinfo=None)
        until = now + timedelta(minutes=1)
        recent = self.repo.clusters_between(now - timedelta(hours=24), until, kind="news")
        view = self.briefing_builder.build(
            day=day,
            now=now,
            # 아침 8시에는 오늘 기사가 적으므로 흐름은 지난 24시간으로 본다
            trend=self._trend(day, now - timedelta(hours=24), until),
            recent=[c for c in recent if c.picked],
            overnight=[c for c in recent if c.picked and c.published_at >= overnight_start],
        )
        self.briefings.save(view)
        if send:
            self.send(view.text)
        return view

    def morning_briefing(self) -> None:
        """08:00 작업: 먼저 수집·요약을 한 번 돌린 뒤 브리핑을 만든다."""
        try:
            self.collect()
        except Exception:
            log.exception("브리핑 전 수집 실패 (있는 자료로 브리핑을 만든다)")
        self.make_briefing(send=True)

    # ── 시작·스케줄 ───────────────────────────────────────

    def startup(self) -> None:
        """앱이 뜰 때 한 번: 예전 DB 에 새 열 붙이기 -> 작업 등록.

        예전 묶음의 분류는 첫 수집 때 한다 (DART 이름표를 받느라 앱 시작이 늦어지지 않게).
        """
        added = self.upgrader.run()
        if added:
            log.info("news_clusters 에 열을 붙였습니다: %s", ", ".join(added))
        self.schedule()

    def schedule(self) -> None:
        """작업 id 는 news. 로 시작한다."""
        settings = self.settings
        sched = core_scheduler.scheduler
        soon = datetime.now(KST) + timedelta(seconds=20)
        sched.add_job(
            self.collect, "interval", minutes=settings.collect_interval_minutes,
            id="news.collect", replace_existing=True, next_run_time=soon,
        )  # fmt: skip
        sched.add_job(
            self.collect_filings, "interval", minutes=settings.filing_interval_minutes,
            id="news.filings", replace_existing=True,
        )  # fmt: skip
        sched.add_job(
            self.refresh_blogs, "interval", minutes=settings.blog_interval_minutes,
            id="news.blogs", replace_existing=True, next_run_time=soon + timedelta(seconds=30),
        )  # fmt: skip
        hour, minute = (int(x) for x in settings.briefing_time.split(":"))
        sched.add_job(
            self.morning_briefing, "cron", hour=hour, minute=minute,
            id="news.briefing", replace_existing=True,
        )  # fmt: skip
        log.info("news 작업 등록: 수집 %d분, 공시 %d분, 블로그 %d분, 브리핑 %s",
                 settings.collect_interval_minutes, settings.filing_interval_minutes,
                 settings.blog_interval_minutes, settings.briefing_time)  # fmt: skip

    @asynccontextmanager
    async def lifespan(self, _app):
        self.startup()
        yield
