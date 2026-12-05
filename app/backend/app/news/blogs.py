"""블로거 바로가기 카드. RSS 가 있으면 최근 글 제목·날짜·링크만 가져온다.

- 블로그 페이지 자체는 크롤링하지 않는다. RSS 주소만 부른다.
- 본문은 저장하지 않고 LLM 요약도 하지 않는다.
- RSS 주소 형식 확인 (2026-11-26 실제 호출):
  티스토리: https://<블로그>.tistory.com/rss  -> 200 text/xml, item 30개 (/feed 도 같다)
  네이버:   https://rss.blog.naver.com/<아이디>.xml -> 200 text/xml 이지만
            rss.blog.naver.com/robots.txt 가 모든 봇에 "Disallow: /" 라서 부르지 않는다.
            (없는 아이디도 200 에 item 0개로 온다)
  주소를 직접 적은 rss 는 그 사이트의 robots.txt 를 확인한 뒤 부른다.
"""

import re
from datetime import datetime
from urllib.parse import urlsplit

from app.core.logging import get_logger
from app.news.blogger_store import Blogger
from app.news.collectors.rss import FeedClient, RobotsBlocked
from app.news.http import FetchError
from app.news.repository import BlogRepository
from app.news.schemas import BloggerView

log = get_logger(__name__)

KEEP_POSTS = 20


class BlogFeedResolver:
    """블로그 주소에서 RSS 주소를 정한다. 모르는 형식이면 빈 문자열 (바로가기만 보여준다)."""

    def resolve(self, blogger: Blogger) -> str:
        if blogger.rss:
            return blogger.rss
        parts = urlsplit(blogger.url)
        host = parts.netloc.lower()
        if host.endswith(".tistory.com"):
            return f"https://{host}/rss"
        if host in ("blog.naver.com", "m.blog.naver.com"):
            m = re.match(r"^/([A-Za-z0-9_-]+)", parts.path)
            if m and m.group(1).lower() not in ("postview.naver", "postlist.naver"):
                return f"https://rss.blog.naver.com/{m.group(1)}.xml"
        return ""


class BlogWatcher:
    """블로거들의 RSS 를 확인해 최근 글을 저장하고, 카드에 보여줄 모양으로 돌려준다."""

    def __init__(
        self,
        feeds: FeedClient | None = None,
        repo: BlogRepository | None = None,
        resolver: BlogFeedResolver | None = None,
    ) -> None:
        self.feeds = feeds or FeedClient()
        self.repo = repo or BlogRepository()
        self.resolver = resolver or BlogFeedResolver()

    def refresh(self, bloggers: list[Blogger], now: datetime) -> int:
        """새로 들어온 글 수를 돌려준다."""
        self.repo.forget_except({b.url for b in bloggers})
        added = 0
        for blogger in bloggers:
            rss_url = self.resolver.resolve(blogger)
            if not rss_url:
                self.repo.save_feed(
                    blogger.url, rss_url="", status="none", detail="RSS 주소를 모릅니다"
                )
                continue
            try:
                entries = self.feeds.fetch(rss_url, cache_seconds=1800)
            except RobotsBlocked as e:
                self.repo.save_feed(blogger.url, rss_url=rss_url, status="none", detail=str(e))
                continue
            except (FetchError, ValueError) as e:
                log.info("블로그 RSS 실패 (%s): %s", blogger.name, e)
                self.repo.save_feed(blogger.url, rss_url=rss_url, status="error", detail=str(e))
                continue
            if not entries:
                self.repo.save_feed(
                    blogger.url, rss_url=rss_url, status="none", detail="RSS 에 글이 없습니다"
                )
                continue
            self.repo.save_feed(blogger.url, rss_url=rss_url, status="ok")
            posts = [(e.title, e.link, e.published_at or now) for e in entries[:KEEP_POSTS]]
            added += self.repo.save_posts(blogger.url, posts)
            self.repo.prune_posts(blogger.url, KEEP_POSTS)
            feed = self.repo.feed(blogger.url)
            if feed is not None and feed.seen_at is None:
                # 처음 글을 받은 블로그는 지금까지의 글을 "본 것"으로 친다
                # (새 글 표시가 처음부터 켜지지 않게)
                self.repo.mark_seen(blogger.url)
        return added

    def views(self, bloggers: list[Blogger]) -> list[BloggerView]:
        result = []
        for blogger in bloggers:
            feed = self.repo.feed(blogger.url)
            status = feed.status if feed else ""
            posts = self.repo.recent_posts(blogger.url, 3) if status == "ok" else []
            result.append(
                BloggerView(
                    blogger=blogger,
                    rss_status=status,
                    has_new=any(p.is_new for p in posts),
                    posts=posts,
                )
            )
        return result

    def mark_seen(self, url: str) -> None:
        self.repo.mark_seen(url)
