"""블로거 카드: RSS 주소 정하기, robots.txt 존중, 최근 글 3개, 새 글 표시."""

from datetime import datetime

from app.news.blogger_store import Blogger
from app.news.blogs import BlogFeedResolver, BlogWatcher
from app.news.collectors.rss import FeedClient
from app.news.tests.support import NOW, fixture_bytes


def blogger(url, **kw):
    return Blogger(name=kw.pop("name", url), url=url, **kw)


def test_resolver_formats():
    r = BlogFeedResolver()
    assert r.resolve(blogger("https://notice.tistory.com")) == "https://notice.tistory.com/rss"
    assert (
        r.resolve(blogger("blog.naver.com/value_kim")) == "https://rss.blog.naver.com/value_kim.xml"
    )
    assert r.resolve(blogger("https://example.com/me")) == ""
    assert r.resolve(blogger("https://example.com/me", rss="https://example.com/feed.xml")) == (
        "https://example.com/feed.xml"
    )


def new_post_feed() -> bytes:
    return (
        b'<?xml version="1.0"?><rss version="2.0"><channel><title>t</title>'
        b"<item><title>New post</title><link>https://notice.tistory.com/9999</link>"
        b"<pubDate>Mon, 01 Jan 2035 00:00:00 +0900</pubDate></item></channel></rss>"
    )


def test_watcher_cards(web):
    web.robots["rss.blog.naver.com"] = "User-agent: *\nDisallow: /\n"
    web.add("https://notice.tistory.com/rss", fixture_bytes("blog_tistory.xml"))
    watcher = BlogWatcher(FeedClient(web.fetcher()))
    people = [
        blogger("https://notice.tistory.com", name="티스토리"),
        blogger("https://blog.naver.com/naver_diary", name="네이버"),
        blogger("https://example.com/me", name="기타"),
    ]
    watcher.refresh(people, NOW)
    cards = {c.blogger.name: c for c in watcher.views(people)}

    tistory = cards["티스토리"]
    assert tistory.rss_status == "ok" and len(tistory.posts) == 3
    assert tistory.posts[0].link == "https://notice.tistory.com/2709"
    assert tistory.has_new is False  # 처음 본 글들은 새 글로 치지 않는다
    assert cards["네이버"].rss_status == "none" and cards["네이버"].posts == []
    assert cards["기타"].rss_status == "none"
    assert not any("rss.blog.naver.com/naver_diary" in u for u in web.urls())  # robots 차단

    web.add("https://notice.tistory.com/rss", new_post_feed())
    watcher.feeds = FeedClient(web.fetcher())  # 캐시 없이 다시
    watcher.refresh(people, NOW)
    tistory = {c.blogger.name: c for c in watcher.views(people)}["티스토리"]
    assert tistory.has_new and tistory.posts[0].title == "New post"
    assert tistory.posts[0].published_at == datetime(2034, 12, 31, 15, 0)

    watcher.mark_seen("https://notice.tistory.com")
    assert not {c.blogger.name: c for c in watcher.views(people)}["티스토리"].has_new


def test_removed_blogger_is_forgotten(web):
    web.add("https://notice.tistory.com/rss", fixture_bytes("blog_tistory.xml"))
    watcher = BlogWatcher(FeedClient(web.fetcher()))
    watcher.refresh([blogger("https://notice.tistory.com")], NOW)
    watcher.refresh([], NOW)
    assert watcher.repo.feed("https://notice.tistory.com") is None
