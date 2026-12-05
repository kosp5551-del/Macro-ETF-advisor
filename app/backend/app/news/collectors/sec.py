"""SEC EDGAR - 미국 회사의 최신 실적 공시 (8-K Item 2.02).

확인 출처 (2026-11-26 확인):
- https://www.sec.gov/about/developer-resources : 최대 초당 10회. 자동 접속은 User-Agent 로
  연락처를 밝혀야 한다 (예: "Sample Company Name AdminContact@<sample company domain>.com").
- 최신 공시 목록: GET https://www.sec.gov/cgi-bin/browse-edgar
  ?action=getcurrent&type=8-K&output=atom&count=100
  실제 호출: "이름 메일" User-Agent 로 200 (Atom, 최근 8-K 100건). 연락처 없는 User-Agent 는 403.
  robots.txt (www.sec.gov) 는 이 경로를 막지 않는다 (HttpFetcher.allowed_by_robots 로 확인).
  항목 모양 (tests/fixtures/sec_current_8k.atom):
    <title>8-K - USCB FINANCIAL HOLDINGS, INC. (0001901637) (Filer)</title>
    <link href="https://www.sec.gov/Archives/edgar/data/1901637/...-index.htm"/>
    <summary> Filed: 2026-11-25 AccNo: ... <br>Item 2.02: Results of Operations and ...
    <updated>2026-11-25T16:35:16-05:00</updated>
  Item 2.02 "Results of Operations and Financial Condition" 이 실적 발표다.
  2026-11-26 에는 실적 시즌이 아니라 100건 중 1건뿐이었다.
"""

import re

from app.news.collectors import RawItem
from app.news.collectors.rss import parse_feed
from app.news.http import FetchError, HttpFetcher

CURRENT_URL = "https://www.sec.gov/cgi-bin/browse-edgar"
CURRENT_PARAMS = {"action": "getcurrent", "type": "8-K", "output": "atom", "count": 100}
EARNINGS_ITEM = "Item 2.02"

_TITLE = re.compile(r"^\s*8-K(?:/A)?\s*-\s*(?P<name>.+?)\s*\(\d{10}\)\s*\((?:Filer|Subject)\)\s*$")


def _company(title: str) -> str:
    m = _TITLE.match(title)
    return m.group("name").strip() if m else ""


def parse_current_earnings(body: bytes) -> list[RawItem]:
    """최신 8-K 목록에서 실적 발표(Item 2.02)만 꺼낸다."""
    items = []
    for entry in parse_feed(body):
        company = _company(entry.title)
        if not company or EARNINGS_ITEM not in entry.summary or entry.published_at is None:
            continue
        items.append(
            RawItem(
                source="sec",
                kind="filing",
                title=f"{company} · 실적 발표 (8-K Item 2.02)",
                url=entry.link,
                published_at=entry.published_at,
                publisher="SEC EDGAR",
                lang="en",
                region="US",
                companies=[company],
                tag="실적",
                form="8-K",
                important=True,
            )
        )
    return items


class SecEdgarClient:
    """SEC EDGAR 와의 통신. 키는 필요 없고 User-Agent 로 연락처를 밝힌다."""

    def __init__(self, fetcher: HttpFetcher | None = None) -> None:
        self.fetcher = fetcher or HttpFetcher()

    def current_earnings(self, user_agent: str) -> list[RawItem]:
        if not user_agent:
            raise FetchError(
                "config/news.yaml 에 sec_user_agent(이름 메일주소)가 없어 SEC 실적 공시를 "
                "가져오지 않습니다."
            )
        if not self.fetcher.allowed_by_robots(CURRENT_URL):
            raise FetchError("www.sec.gov robots.txt 가 최신 공시 목록을 막고 있습니다.")
        try:
            res = self.fetcher.get(
                CURRENT_URL,
                params=CURRENT_PARAMS,
                headers={"User-Agent": user_agent},
                cache_seconds=240,
            )
        except FetchError as e:
            if e.status == 403:
                # 2026-11-26 실측: 빈도와 상관없이 SEC 가 User-Agent 를 받아들이지 않을 때도
                # "Request Rate Threshold Exceeded" 페이지와 403 을 준다.
                # 예: naver.com 메일이 든 값은 403, 같은 이름에 다른 도메인 메일은 200.
                raise FetchError(
                    "SEC 가 요청을 거부했습니다 (403). config/news.yaml 의 sec_user_agent 를 "
                    "다른 메일 도메인으로 바꿔 보세요 (naver.com 은 거부됨). "
                    "또는 잠시 뒤 다시 시도하세요.",
                    403,
                ) from e
            raise
        return parse_current_earnings(res.content)
