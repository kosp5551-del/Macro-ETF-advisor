"""RSS 수집. 제목·요약문·링크·발표 시각만 저장하고 기사 원문은 가져오지 않는다.

변경 이력
- 2026-12-01: 2026-12-02 실행부터 쓸 만한 요약이 있는 기사만 AI에 보낸다. 그전 4일 기록에서는
  채점한 270건 중 107건이 제목만 보고 채점한 것이었다 (한국경제 RSS에는 요약이 없고,
  연합뉴스 속보의 요약은 "(" 한 글자다). 이전 기록은 고치지 않는다.
"""
import calendar
import hashlib
import html
import re
from datetime import datetime, timedelta, timezone

import feedparser
from curl_cffi import requests as creq

from .. import config as c

FEEDS = [
    {"name": "Fed", "kind": "중앙은행", "url": "https://www.federalreserve.gov/feeds/press_all.xml"},
    {"name": "ECB", "kind": "중앙은행", "url": "https://www.ecb.europa.eu/rss/press.html"},
    {"name": "한국은행", "kind": "중앙은행",
     "url": "https://www.bok.or.kr/portal/bbs/P0000559/news.rss?menuNo=200690"},
    {"name": "연합뉴스 경제", "kind": "뉴스", "url": "https://www.yna.co.kr/rss/economy.xml"},
    {"name": "연합뉴스 국제", "kind": "뉴스", "url": "https://www.yna.co.kr/rss/international.xml"},
    {"name": "한국경제 경제", "kind": "뉴스", "url": "https://www.hankyung.com/feed/economy"},
    {"name": "한국경제 국제", "kind": "뉴스", "url": "https://www.hankyung.com/feed/international"},
    {"name": "한국경제 증권", "kind": "뉴스", "url": "https://www.hankyung.com/feed/finance"},
    {"name": "매일경제 경제", "kind": "뉴스", "url": "https://www.mk.co.kr/rss/30100041/"},
    {"name": "CNBC Economy", "kind": "뉴스", "url": "https://www.cnbc.com/id/20910258/device/rss/rss.html"},
    {"name": "CNBC World Markets", "kind": "뉴스",
     "url": "https://www.cnbc.com/id/100727362/device/rss/rss.html"},
    {"name": "MarketWatch", "kind": "뉴스", "url": "https://feeds.content.dowjones.io/public/rss/mw_topstories"},
]

_TAG = re.compile(r"<[^>]+>")
_SPACE = re.compile(r"\s+")
_NON_WORD = re.compile(r"[\W_]+", re.UNICODE)
# "(서울=연합뉴스) 홍길동 기자 = " 같은 머리말은 기사 내용이 아니다
_AGENCY_LEAD = re.compile(r"^\([^)]{1,30}=연합뉴스\)\s*(?:\S+\s+){1,6}?=\s*")
MIN_SUMMARY_LETTERS = 20  # 머리말과 문장부호를 뺀 글자 수


def clean(text: str | None, limit: int | None = None) -> str:
    """HTML 태그·엔티티를 걷어내고 공백을 정리한다. (이중으로 이스케이프된 경우도 처리)"""
    s = html.unescape(html.unescape(text or ""))
    s = _SPACE.sub(" ", _TAG.sub(" ", s)).strip()
    if limit and len(s) > limit:
        s = s[: limit - 1].rstrip() + "…"
    return s


def has_usable_summary(title: str, summary: str) -> bool:
    """제목 말고도 AI가 읽을 내용이 있는가. "(" 한 글자나 제목을 되풀이한 요약은 쓰지 않는다."""
    body = _NON_WORD.sub("", _AGENCY_LEAD.sub("", summary)).lower()
    return len(body) >= MIN_SUMMARY_LETTERS and body != _NON_WORD.sub("", title).lower()


def _published(entry) -> datetime | None:
    t = entry.get("published_parsed") or entry.get("updated_parsed")
    return datetime.fromtimestamp(calendar.timegm(t), tz=timezone.utc) if t else None


def _title_key(title: str) -> str:
    t = re.sub(r"^\s*\[[^\]]{1,6}\]\s*", "", title)  # [속보] 같은 머리표 제거
    return _NON_WORD.sub("", t).lower()


def parse_feed(content: bytes, feed: dict, now: datetime, hours: int) -> list[dict]:
    """피드 본문 → 기간 안의 기사 목록."""
    out = []
    for e in feedparser.parse(content).entries:
        link, title, pub = e.get("link"), clean(e.get("title")), _published(e)
        if not link or not title or pub is None:
            continue
        if pub < now - timedelta(hours=hours) or pub > now + timedelta(hours=1):
            continue
        out.append({
            "id": hashlib.sha1(link.encode()).hexdigest()[:12],
            "source": feed["name"], "kind": feed["kind"],
            "title": title, "summary": clean(e.get("summary"), 300),
            "link": link, "published": pub.isoformat(),
        })
    return out


def dedupe(items: list[dict]) -> list[dict]:
    """같은 링크나 같은 제목(머리표·문장부호 무시)은 하나만 남긴다. 중앙은행 자료를 먼저 남긴다."""
    seen_id, seen_title, out = set(), set(), []
    for it in sorted(items, key=lambda x: (x["kind"] != "중앙은행", x["published"]), reverse=False):
        key = _title_key(it["title"])
        if it["id"] in seen_id or key in seen_title:
            continue
        seen_id.add(it["id"])
        seen_title.add(key)
        out.append(it)
    return out


def select(items: list[dict], limit: int) -> list[dict]:
    """중앙은행 자료는 모두, 나머지는 출처별로 돌아가며(각 출처 안에서는 최신순) limit개까지.

    단순 최신순으로 자르면 기사가 많은 국내 매체의 최근 몇 시간만 남고 해외 뉴스가 빠지기 때문이다.
    """
    bank = [x for x in items if x["kind"] == "중앙은행"]
    queues: dict[str, list[dict]] = {}
    for x in sorted((x for x in items if x["kind"] != "중앙은행"), key=lambda x: x["published"], reverse=True):
        queues.setdefault(x["source"], []).append(x)
    picked, room = [], max(0, limit - len(bank))
    while len(picked) < room and any(queues.values()):
        for q in queues.values():
            if q and len(picked) < room:
                picked.append(q.pop(0))
    return bank + sorted(picked, key=lambda x: x["published"], reverse=True)


def fetch_all(now: datetime, hours: int = c.NEWS_WINDOW_HOURS) -> tuple[list[dict], list[str]]:
    """모든 피드를 받아 정리한다. 반환: (기사 목록, 실패한 피드 메시지)."""
    items, errors = [], []
    for feed in FEEDS:
        try:
            r = creq.get(feed["url"], impersonate="chrome", timeout=30)
            if r.status_code != 200:
                errors.append(f"{feed['name']}: HTTP {r.status_code}")
                continue
            items.extend(parse_feed(r.content, feed, now, hours))
        except Exception as exc:  # noqa: BLE001 - 피드 하나가 실패해도 나머지는 계속
            errors.append(f"{feed['name']}: {type(exc).__name__}")
    # 같은 제목의 기사 중 요약 없는 것이 남지 않도록 중복을 없애기 전에 거른다
    usable = [x for x in items if has_usable_summary(x["title"], x["summary"])]
    print(f"요약이 없거나 너무 짧은 기사 {len(items) - len(usable)}건 제외", flush=True)
    return select(dedupe(usable), c.NEWS_MAX_ARTICLES), errors
