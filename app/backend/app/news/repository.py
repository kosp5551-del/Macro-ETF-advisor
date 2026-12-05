"""news 모듈의 DB 읽기·쓰기. SQLAlchemy 세션은 이 파일에서만 다룬다.

밖으로는 ORM 객체 대신 dataclass 나 schemas 의 모델을 돌려준다 (세션이 닫힌 뒤에도 안전하게).
"""

from dataclasses import dataclass
from datetime import datetime, timedelta

from sqlalchemy import delete, func, inspect, or_, select, text, update

from app.core.db import get_engine, session_scope
from app.news.classify import Labels
from app.news.clustering import StoryGroup
from app.news.collectors import RawItem
from app.news.models import (
    NewsArticle,
    NewsBlogFeed,
    NewsBlogPost,
    NewsBriefing,
    NewsCluster,
    NewsKV,
    NewsLLMUsage,
    NewsSourceState,
)
from app.news.picker import PickCandidate
from app.news.schemas import (
    ArticleView,
    BlogPostView,
    BriefingView,
    ClusterView,
    SourceStateView,
    SummaryView,
)
from app.news.summary import LabelUpdate, SourceArticle, VerifiedSummary
from app.news.textutil import title_norm, url_key, utcnow


@dataclass
class SummaryJob:
    """요약할 묶음 하나."""

    cluster_id: int
    llm_input: str
    articles: list[SourceArticle]


@dataclass
class UnlabeledCluster:
    """분류 열이 비어 있는 (예전 버전이 만든) 묶음. 다시 분류할 재료."""

    cluster_id: int
    item: RawItem  # 제목·발췌는 묶음 안 기사들을 이어 붙인 것


def _unique(*lists: list[str] | None) -> list[str]:
    return list(dict.fromkeys(x for xs in lists for x in (xs or [])))


def _cluster_view(c: NewsCluster, articles: list[NewsArticle]) -> ClusterView:
    summary = None
    if c.summary_status == "done" and c.summary:
        summary = SummaryView.model_validate(c.summary)
    return ClusterView(
        id=c.id,
        kind=c.kind,
        title=c.title,
        section=c.section or "",
        companies=c.companies or [],
        macros=c.macros or [],
        industries=c.industries or [],
        earnings=c.earnings or "",
        tag=c.tag,
        form=c.form,
        important=c.important,
        picked=bool(c.picked),
        region=c.region,
        published_at=c.published_at,
        article_count=c.article_count,
        read=c.read_at is not None,
        summary_status=c.summary_status,
        summary=summary,
        articles=[
            ArticleView(
                title=a.title,
                url=a.url,
                excerpt=a.excerpt,
                publisher=a.publisher,
                published_at=a.published_at,
            )
            for a in sorted(articles, key=lambda a: a.published_at, reverse=True)
        ],
    )


class SchemaUpgrader:
    """처음 버전이 만든 news_clusters 테이블에 뒤에 생긴 열을 붙인다. 이미 있으면 그대로 둔다.

    core.db.init_db 의 create_all 은 없는 테이블만 만들고 있는 테이블에 열을 붙이지 않는다.
    """

    TABLE = "news_clusters"
    NEW_COLUMNS = {
        "section": "VARCHAR(10) NOT NULL DEFAULT ''",
        "industries": "JSON",
        "earnings": "VARCHAR(10) NOT NULL DEFAULT ''",
        "picked": "BOOLEAN NOT NULL DEFAULT 0",
    }

    def run(self) -> list[str]:
        """붙인 열 이름들."""
        engine = get_engine()
        inspector = inspect(engine)
        if not inspector.has_table(self.TABLE):
            return []
        have = {c["name"] for c in inspector.get_columns(self.TABLE)}
        added = [name for name in self.NEW_COLUMNS if name not in have]
        if not added:
            return []
        with engine.begin() as conn:
            for name in added:
                conn.execute(
                    text(f"ALTER TABLE {self.TABLE} ADD COLUMN {name} {self.NEW_COLUMNS[name]}")
                )
            # 처음 버전은 모든 뉴스 묶음을 요약 대기로 두었다. 이제는 그날 고른 것만 요약한다.
            conn.execute(
                text(
                    f"UPDATE {self.TABLE} SET summary_status = 'none' "
                    "WHERE kind = 'news' AND summary_status IN ('pending', 'disabled')"
                )
            )
        return added


class NewsRepository:
    """기사·묶음·분류·하루 주요 뉴스 표시·읽음 표시·요약 결과를 저장하고 조회한다."""

    # ── 기사와 묶음 ───────────────────────────────────────

    def known_url_keys(self, keys: list[str]) -> set[str]:
        if not keys:
            return set()
        with session_scope() as s:
            rows = s.scalars(select(NewsArticle.url_key).where(NewsArticle.url_key.in_(keys)))
            return set(rows)

    def recent_groups(self, since: datetime) -> list[StoryGroup]:
        """since 이후 기사가 있는 뉴스 묶음들과 그 기사 제목(정규화). 중복 판단에 쓴다."""
        with session_scope() as s:
            rows = s.execute(
                select(NewsCluster.id, NewsCluster.published_at, NewsArticle.title)
                .join(NewsArticle, NewsArticle.cluster_id == NewsCluster.id)
                .where(NewsCluster.kind == "news", NewsCluster.published_at >= since)
            ).all()
        found: dict[int, StoryGroup] = {}
        for cid, latest, title in rows:
            group = found.setdefault(cid, StoryGroup(cid, "news", latest=latest))
            group.title_norms.append(title_norm(title))
        return list(found.values())

    def create_cluster(self, item: RawItem, labels: Labels) -> int:
        """새 묶음. 뉴스는 그날의 주요 뉴스로 골라졌을 때만 요약한다 (처음에는 none)."""
        with session_scope() as s:
            cluster = NewsCluster(
                kind=item.kind,
                title=item.title,
                lang=item.lang,
                region=item.region,
                section=labels.section,
                companies=list(labels.companies),
                macros=list(labels.macros),
                industries=list(labels.industries),
                earnings=labels.earnings,
                tag=labels.tag,
                form=item.form,
                important=item.important,
                picked=False,
                article_count=0,
                published_at=item.published_at,
                first_seen_at=utcnow(),
                summary_status="none",
            )
            s.add(cluster)
            s.flush()
            return cluster.id

    def add_article(self, cluster_id: int, item: RawItem, labels: Labels) -> bool:
        """기사를 묶음에 붙인다. 같은 주소가 이미 있으면 False.

        묶음에 새 기사가 붙으면 회사·주제·산업을 합친다. 요약이 이미 끝난 묶음은 다시 요약하지
        않는다 (같은 사건의 기사가 늘었을 뿐이고, 한도를 아끼려고).
        """
        key = url_key(item.url)
        with session_scope() as s:
            if s.scalar(select(NewsArticle.id).where(NewsArticle.url_key == key)) is not None:
                return False
            s.add(
                NewsArticle(
                    cluster_id=cluster_id,
                    source=item.source,
                    url=item.url,
                    url_key=key,
                    title=item.title,
                    excerpt=item.excerpt,
                    publisher=item.publisher,
                    published_at=item.published_at,
                    fetched_at=utcnow(),
                )
            )
            cluster = s.get(NewsCluster, cluster_id)
            cluster.article_count += 1
            if cluster.summary_status != "done":  # 요약이 고친 분류는 덮어쓰지 않는다
                cluster.companies = _unique(cluster.companies, labels.companies)
                cluster.macros = _unique(cluster.macros, labels.macros)
                cluster.industries = _unique(cluster.industries, labels.industries)
                cluster.earnings = cluster.earnings or labels.earnings
            cluster.important = cluster.important or item.important
            if item.published_at > cluster.published_at:
                cluster.published_at = item.published_at
            return True

    def list_clusters(
        self,
        *,
        kind: str,
        start: datetime | None,
        end: datetime | None,
        unread_only: bool,
        limit: int,
        section: str = "",
        picked_only: bool = False,
        tag: str = "",
        industry: str = "",
    ) -> list[ClusterView]:
        """조건에 맞는 묶음을 최근 순으로 limit 개."""
        with session_scope() as s:
            q = select(NewsCluster).where(NewsCluster.kind == kind)
            if section:
                q = q.where(NewsCluster.section == section)
            if picked_only:
                q = q.where(NewsCluster.picked.is_(True))
            if tag:
                q = q.where(NewsCluster.tag == tag)
            if start:
                q = q.where(NewsCluster.published_at >= start)
            if end:
                q = q.where(NewsCluster.published_at < end)
            if unread_only:
                q = q.where(NewsCluster.read_at.is_(None))
            q = q.order_by(NewsCluster.published_at.desc())
            if industry:  # JSON 목록 안을 보는 조건이라 읽은 뒤에 거른다
                rows = [c for c in s.scalars(q.limit(5000)) if industry in (c.industries or [])]
                clusters = rows[:limit]
            else:
                clusters = list(s.scalars(q.limit(limit)))
            return self._with_articles(s, clusters)

    def get_clusters(self, ids: list[int]) -> list[ClusterView]:
        with session_scope() as s:
            clusters = s.scalars(select(NewsCluster).where(NewsCluster.id.in_(ids))).all()
            return self._with_articles(s, clusters)

    @staticmethod
    def _with_articles(s, clusters: list[NewsCluster]) -> list[ClusterView]:
        ids = [c.id for c in clusters]
        by_cluster: dict[int, list[NewsArticle]] = {i: [] for i in ids}
        if ids:
            for a in s.scalars(select(NewsArticle).where(NewsArticle.cluster_id.in_(ids))):
                by_cluster[a.cluster_id].append(a)
        return [_cluster_view(c, by_cluster[c.id]) for c in clusters]

    def mark_read(self, ids: list[int], read: bool) -> int:
        with session_scope() as s:
            res = s.execute(
                update(NewsCluster)
                .where(NewsCluster.id.in_(ids))
                .values(read_at=utcnow() if read else None)
            )
            return res.rowcount or 0

    def unread_counts(self) -> dict[str, int]:
        with session_scope() as s:
            rows = s.execute(
                select(NewsCluster.kind, func.count())
                .where(NewsCluster.read_at.is_(None))
                .group_by(NewsCluster.kind)
            ).all()
        return {kind: n for kind, n in rows}

    def prune(self, before: datetime) -> int:
        """오래된 묶음과 기사를 지운다 (보관 기간이 지난 것)."""
        with session_scope() as s:
            old = select(NewsCluster.id).where(NewsCluster.published_at < before)
            s.execute(delete(NewsArticle).where(NewsArticle.cluster_id.in_(old)))
            res = s.execute(delete(NewsCluster).where(NewsCluster.published_at < before))
            return res.rowcount or 0

    def delete_clusters(self, ids: list[int]) -> int:
        """묶음과 그 기사들을 지운다."""
        if not ids:
            return 0
        with session_scope() as s:
            s.execute(delete(NewsArticle).where(NewsArticle.cluster_id.in_(ids)))
            res = s.execute(delete(NewsCluster).where(NewsCluster.id.in_(ids)))
            return res.rowcount or 0

    # ── 분류 ──────────────────────────────────────────────

    def news_representatives(self) -> list[UnlabeledCluster]:
        """분류된 뉴스 묶음마다 처음 들어온 기사 하나 (제목·주소·발췌). 분류 규칙을 바꾼 뒤
        이미 저장된 묶음을 새 규칙으로 다시 볼 때 쓴다. 수집 때와 같은 재료로 본다."""
        with session_scope() as s:
            clusters = s.scalars(
                select(NewsCluster).where(NewsCluster.kind == "news", NewsCluster.section != "")
            ).all()
            first: dict[int, NewsArticle] = {}
            ids = [c.id for c in clusters]
            if ids:
                articles = s.scalars(
                    select(NewsArticle)
                    .where(NewsArticle.cluster_id.in_(ids))
                    .order_by(NewsArticle.id)
                )
                for a in articles:
                    first.setdefault(a.cluster_id, a)
            return [
                UnlabeledCluster(
                    c.id,
                    RawItem(
                        source="db",
                        kind="news",
                        title=first[c.id].title if c.id in first else c.title,
                        url=first[c.id].url if c.id in first else "",
                        published_at=c.published_at,
                        excerpt=first[c.id].excerpt if c.id in first else "",
                        region=c.region,
                    ),
                )
                for c in clusters
            ]

    def unlabeled(self) -> list[UnlabeledCluster]:
        """분류 열(section)이 비어 있는 묶음. 예전 버전이 만든 것이다."""
        with session_scope() as s:
            clusters = s.scalars(select(NewsCluster).where(NewsCluster.section == "")).all()
            out = []
            for c in clusters:
                articles = s.scalars(
                    select(NewsArticle).where(NewsArticle.cluster_id == c.id)
                ).all()
                item = RawItem(
                    source="db",
                    kind=c.kind,
                    title=" ".join(a.title for a in articles) or c.title,
                    url="",
                    published_at=c.published_at,
                    excerpt=" ".join(a.excerpt for a in articles if a.excerpt),
                    region=c.region,
                    companies=list(c.companies or []),
                    tag=c.tag,
                )
                out.append(UnlabeledCluster(c.id, item))
            return out

    def save_labels(self, cluster_id: int, labels: Labels) -> None:
        with session_scope() as s:
            c = s.get(NewsCluster, cluster_id)
            c.section = labels.section
            c.companies = list(labels.companies)
            c.macros = list(labels.macros)  # 처음 버전의 관심 키워드 대신 지금 주제로 바꾼다
            c.industries = list(labels.industries)
            c.earnings = labels.earnings
            c.tag = c.tag or labels.tag

    # ── 하루 주요 뉴스 ────────────────────────────────────

    def pick_candidates(self, start: datetime, end: datetime) -> list[PickCandidate]:
        """그 기간에 든 뉴스 묶음 (분류된 것만) 과 점수 재료."""
        with session_scope() as s:
            clusters = s.scalars(
                select(NewsCluster).where(
                    NewsCluster.kind == "news",
                    NewsCluster.section != "",
                    NewsCluster.published_at >= start,
                    NewsCluster.published_at < end,
                )
            ).all()
            ids = [c.id for c in clusters]
            publishers: dict[int, set[str]] = {i: set() for i in ids}
            excerpts: set[int] = set()
            if ids:
                rows = s.execute(
                    select(
                        NewsArticle.cluster_id, NewsArticle.publisher, NewsArticle.excerpt
                    ).where(NewsArticle.cluster_id.in_(ids))
                )
                for cid, publisher, excerpt_text in rows:
                    publishers[cid].add(publisher or "?")
                    if excerpt_text:
                        excerpts.add(cid)
            return [
                PickCandidate(
                    cluster_id=c.id,
                    section=c.section,
                    publishers=len(publishers[c.id]),
                    earnings=c.earnings or "",
                    tag=c.tag,
                    companies=len(c.companies or []),
                    industries=len(c.industries or []),
                    macros=len(c.macros or []),
                    has_excerpt=c.id in excerpts,
                    summarized=c.summary_status == "done",
                    published_at=c.published_at,
                    read=c.read_at is not None,
                )
                for c in clusters
            ]

    def news_times(self, ids: list[int]) -> list[datetime]:
        """ids 가운데 뉴스 묶음의 발행 시각 (공시는 뺀다). 다시 고를 날짜를 찾는 데 쓴다."""
        if not ids:
            return []
        with session_scope() as s:
            return list(
                s.scalars(
                    select(NewsCluster.published_at).where(
                        NewsCluster.id.in_(ids), NewsCluster.kind == "news"
                    )
                )
            )

    def set_picks(self, start: datetime, end: datetime, ids: list[int]) -> int:
        """그 기간 뉴스 묶음 중 ids 만 고른 것으로 표시한다.

        새로 고른 것은 요약 대기로 두고, 빠진 것 중 아직 요약하지 않은 것은 대기에서 뺀다.
        """
        chosen = set(ids)
        with session_scope() as s:
            clusters = s.scalars(
                select(NewsCluster).where(
                    NewsCluster.kind == "news",
                    NewsCluster.published_at >= start,
                    NewsCluster.published_at < end,
                )
            ).all()
            for c in clusters:
                c.picked = c.id in chosen
                if c.picked and c.summary_status == "none":
                    c.summary_status = "pending"
                elif not c.picked and c.summary_status in ("pending", "disabled"):
                    c.summary_status = "none"
            return len(chosen)

    # ── 요약 ──────────────────────────────────────────────

    def summary_jobs(self, limit: int) -> list[SummaryJob]:
        """고른 묶음 중 요약 대기 중인 것 (요약이 꺼져 있던 것 포함). 최근 것부터."""
        with session_scope() as s:
            clusters = s.scalars(
                select(NewsCluster)
                .where(
                    NewsCluster.picked.is_(True),
                    NewsCluster.summary_status.in_(("pending", "disabled")),
                )
                .order_by(NewsCluster.published_at.desc())
                .limit(limit)
            ).all()
            jobs = []
            for c in clusters:
                articles = s.scalars(
                    select(NewsArticle)
                    .where(NewsArticle.cluster_id == c.id)
                    .order_by(NewsArticle.published_at)
                ).all()
                jobs.append(
                    SummaryJob(
                        cluster_id=c.id,
                        llm_input=c.llm_input,
                        articles=[
                            SourceArticle(
                                title=a.title,
                                excerpt=a.excerpt,
                                publisher=a.publisher,
                                day=a.published_at.strftime("%Y-%m-%d"),
                            )
                            for a in articles
                        ],
                    )
                )
            return jobs

    def set_llm_input(self, cluster_id: int, text_: str) -> None:
        """처음 만든 요약 입력을 고정해 둔다. 기사가 더 붙어도 core 캐시 키가 바뀌지 않게."""
        with session_scope() as s:
            s.get(NewsCluster, cluster_id).llm_input = text_

    def save_summary(self, cluster_id: int, verified: VerifiedSummary, labels: LabelUpdate) -> None:
        with session_scope() as s:
            c = s.get(NewsCluster, cluster_id)
            c.summary_status = "done"
            c.summary = {
                "lines": verified.lines,
                "facts": verified.facts,
                "opinions": verified.opinions,
                "numbers": [{"value": n.value, "sentence": n.sentence} for n in verified.numbers],
                "dropped": verified.dropped,
            }
            if labels.section:
                c.section = labels.section
            if labels.companies:
                c.companies = list(labels.companies)
            if labels.industries:
                c.industries = list(labels.industries)
            if labels.earnings is not None:
                c.earnings = labels.earnings
            if labels.tag:
                c.tag = labels.tag
            c.llm_detail = ""

    def mark_summary(self, cluster_id: int, status: str, detail: str) -> None:
        with session_scope() as s:
            c = s.get(NewsCluster, cluster_id)
            c.summary_status = status
            c.llm_detail = detail[:500]

    def pending_summary_count(self) -> int:
        with session_scope() as s:
            return s.scalar(
                select(func.count())
                .select_from(NewsCluster)
                .where(NewsCluster.picked.is_(True), NewsCluster.summary_status == "pending")
            )

    # ── 브리핑·흐름 재료 ──────────────────────────────────

    def clusters_between(
        self, start: datetime, end: datetime, *, kind: str | None = None
    ) -> list[ClusterView]:
        with session_scope() as s:
            q = select(NewsCluster).where(
                NewsCluster.published_at >= start,
                NewsCluster.published_at < end,
                NewsCluster.section != "",
            )
            if kind:
                q = q.where(NewsCluster.kind == kind)
            clusters = s.scalars(q.order_by(NewsCluster.published_at.desc())).all()
            return self._with_articles(s, clusters)


class BriefingRepository:
    """아침 브리핑을 날짜별로 하나씩 보관한다."""

    def save(self, view: BriefingView) -> None:
        payload = view.model_dump(mode="json", include={"sections"})
        with session_scope() as s:
            row = s.get(NewsBriefing, view.day)
            if row is None:
                s.add(
                    NewsBriefing(
                        day=view.day, created_at=view.created_at, payload=payload, text=view.text
                    )
                )
            else:
                row.created_at, row.payload, row.text = view.created_at, payload, view.text

    def get(self, day: str) -> BriefingView | None:
        with session_scope() as s:
            row = s.get(NewsBriefing, day)
            if row is None:
                return None
            return BriefingView(
                day=row.day, created_at=row.created_at, text=row.text, **row.payload
            )

    def latest(self) -> BriefingView | None:
        with session_scope() as s:
            day = s.scalar(select(NewsBriefing.day).order_by(NewsBriefing.day.desc()).limit(1))
        return self.get(day) if day else None


class SourceStateRepository:
    """출처별 마지막 수집 결과."""

    def record(self, source: str, *, ok: bool, detail: str = "", items: int = 0) -> None:
        with session_scope() as s:
            row = s.get(NewsSourceState, source)
            if row is None:
                row = NewsSourceState(source=source)
                s.add(row)
            row.ok, row.detail, row.items, row.checked_at = ok, detail[:300], items, utcnow()

    def all(self) -> list[SourceStateView]:
        with session_scope() as s:
            rows = s.scalars(select(NewsSourceState).order_by(NewsSourceState.source)).all()
            return [
                SourceStateView(
                    source=r.source,
                    ok=r.ok,
                    detail=r.detail,
                    items=r.items,
                    checked_at=r.checked_at,
                )
                for r in rows
            ]

    def forget(self, keep: set[str]) -> None:
        """지금 쓰지 않는 출처의 기록을 지운다."""
        with session_scope() as s:
            s.execute(delete(NewsSourceState).where(NewsSourceState.source.not_in(keep)))


class UsageRepository:
    """news 모듈이 오늘 쓴 요약 호출 횟수."""

    def calls(self, day: str) -> int:
        with session_scope() as s:
            row = s.get(NewsLLMUsage, day)
            return row.calls if row else 0

    def add_call(self, day: str) -> None:
        with session_scope() as s:
            row = s.get(NewsLLMUsage, day)
            if row is None:
                s.add(NewsLLMUsage(day=day, calls=1))
            else:
                row.calls += 1


class LookupRepository:
    """오래 두고 쓰는 조회표 (DART 상장사 이름표). 만료 시간이 지나면 없는 것으로 본다."""

    def get(self, key: str, max_age: timedelta) -> dict | None:
        with session_scope() as s:
            row = s.get(NewsKV, key)
            if row is None or row.updated_at < utcnow() - max_age:
                return None
            return dict(row.value)

    def put(self, key: str, value: dict) -> None:
        with session_scope() as s:
            row = s.get(NewsKV, key)
            if row is None:
                s.add(NewsKV(key=key, value=value, updated_at=utcnow()))
            else:
                row.value, row.updated_at = value, utcnow()


class BlogRepository:
    """블로그 RSS 상태와 글 목록(제목·날짜·링크만)."""

    def feed(self, url: str) -> NewsBlogFeed | None:
        with session_scope() as s:
            row = s.get(NewsBlogFeed, url)
            if row is not None:
                s.expunge(row)
            return row

    def save_feed(self, url: str, *, rss_url: str, status: str, detail: str = "") -> bool:
        """RSS 상태를 저장한다. 처음 보는 블로그였으면 True."""
        with session_scope() as s:
            row = s.get(NewsBlogFeed, url)
            created = row is None
            if created:
                row = NewsBlogFeed(url=url)
                s.add(row)
            row.rss_url, row.status, row.detail, row.checked_at = (
                rss_url,
                status,
                detail[:300],
                utcnow(),
            )
            return created

    def save_posts(self, blog_url: str, posts: list[tuple[str, str, datetime]]) -> int:
        """(title, link, published_at) 목록을 저장한다. 새로 들어온 글 수를 돌려준다."""
        added = 0
        with session_scope() as s:
            for title, link, published in posts:
                row = s.get(NewsBlogPost, link)
                if row is None:
                    s.add(
                        NewsBlogPost(
                            link=link,
                            blog_url=blog_url,
                            title=title,
                            published_at=published,
                            first_seen_at=utcnow(),
                        )
                    )
                    added += 1
                else:
                    row.title, row.published_at = title, published
        return added

    def recent_posts(self, blog_url: str, limit: int = 3) -> list[BlogPostView]:
        with session_scope() as s:
            seen_at = s.scalar(select(NewsBlogFeed.seen_at).where(NewsBlogFeed.url == blog_url))
            rows = s.scalars(
                select(NewsBlogPost)
                .where(NewsBlogPost.blog_url == blog_url)
                .order_by(NewsBlogPost.published_at.desc())
                .limit(limit)
            ).all()
            return [
                BlogPostView(
                    title=r.title,
                    link=r.link,
                    published_at=r.published_at,
                    # 내가 마지막으로 카드를 연 뒤에 처음 발견한 글
                    is_new=seen_at is not None and r.first_seen_at > seen_at,
                )
                for r in rows
            ]

    def mark_seen(self, blog_url: str) -> None:
        with session_scope() as s:
            row = s.get(NewsBlogFeed, blog_url)
            if row is None:
                s.add(NewsBlogFeed(url=blog_url, seen_at=utcnow()))
            else:
                row.seen_at = utcnow()

    def forget_except(self, keep: set[str]) -> None:
        """목록에서 지운 블로거의 기록을 지운다."""
        with session_scope() as s:
            s.execute(delete(NewsBlogPost).where(NewsBlogPost.blog_url.not_in(keep)))
            s.execute(delete(NewsBlogFeed).where(NewsBlogFeed.url.not_in(keep)))

    def prune_posts(self, blog_url: str, keep: int = 20) -> None:
        with session_scope() as s:
            keep_links = select(NewsBlogPost.link).where(NewsBlogPost.blog_url == blog_url)
            keep_links = keep_links.order_by(NewsBlogPost.published_at.desc()).limit(keep)
            s.execute(
                delete(NewsBlogPost).where(
                    NewsBlogPost.blog_url == blog_url,
                    or_(NewsBlogPost.link.not_in(keep_links)),
                )
            )
