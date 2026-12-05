"""RSS 2.0 / Atom 피드 읽기. 언론사 피드, SEC 최신 공시 목록(Atom), 블로그가 함께 쓴다.

형식 확인: 2026-11-26 에 받은 실제 응답 (tests/fixtures/rss_*.xml, blog_*.xml, sec_current_8k.atom).
"""

import re
import xml.etree.ElementTree as ET
from dataclasses import dataclass
from datetime import datetime

from app.news.http import FetchError, HttpFetcher
from app.news.textutil import clean_text, excerpt, parse_datetime


@dataclass
class FeedEntry:
    title: str
    link: str
    published_at: datetime | None
    summary: str = ""
    publisher: str = ""  # Google News 처럼 항목마다 출처가 따로 있을 때


def _local(tag: str) -> str:
    return tag.rsplit("}", 1)[-1].lower()


def _text(node: ET.Element | None) -> str:
    return (node.text or "").strip() if node is not None else ""


def parse_feed(body: bytes | str) -> list[FeedEntry]:
    """피드 본문에서 항목을 꺼낸다. 형식이 깨져 있으면 ValueError."""
    if isinstance(body, str):
        # 선언된 인코딩과 실제(utf-8)가 다르면 파서가 헷갈리므로 선언을 지운다
        body = re.sub(rb"^\s*<\?xml[^>]*\?>", b"", body.lstrip("﻿").encode("utf-8"))
    else:
        body = body.lstrip(b"\xef\xbb\xbf")
    try:
        root = ET.fromstring(body)
    except ET.ParseError as e:
        raise ValueError(f"피드 XML 을 읽을 수 없습니다: {e}") from e

    entries: list[FeedEntry] = []
    for node in root.iter():
        if _local(node.tag) not in ("item", "entry"):
            continue
        c: dict[str, ET.Element] = {}
        for child in node:
            c.setdefault(_local(child.tag), child)
        link = _text(c.get("link"))
        if not link and c.get("link") is not None:  # Atom: <link href="..."/>
            link = c["link"].get("href", "").strip()
        if not link and _text(c.get("guid")).startswith("http"):
            link = _text(c.get("guid"))
        title = clean_text(_text(c.get("title")))
        if not title or not link.startswith("http"):
            continue
        published = (
            _text(c.get("pubdate"))
            or _text(c.get("published"))
            or _text(c.get("updated"))
            or _text(c.get("date"))
        )
        entries.append(
            FeedEntry(
                title=title,
                link=link,
                published_at=parse_datetime(published),
                summary=excerpt(_text(c.get("description")) or _text(c.get("summary"))),
                publisher=clean_text(_text(c.get("source"))),
            )
        )
    return entries


class FeedClient:
    """RSS/Atom 주소 하나를 받아 항목 목록으로 돌려준다."""

    def __init__(self, fetcher: HttpFetcher | None = None) -> None:
        self.fetcher = fetcher or HttpFetcher()

    def fetch(
        self, url: str, *, params: dict | None = None, cache_seconds: float = 600
    ) -> list[FeedEntry]:
        """robots.txt 가 막은 피드는 부르지 않는다. 같은 피드는 10분 안에 다시 부르지 않는다."""
        if not self.fetcher.allowed_by_robots(url):
            raise RobotsBlocked(f"{url} 은 robots.txt 가 자동 접근을 막고 있어 가져오지 않습니다.")
        res = self.fetcher.get(url, params=params, cache_seconds=cache_seconds)
        return parse_feed(res.content)


class RobotsBlocked(FetchError):
    """robots.txt 가 막은 주소라서 부르지 않았다."""
