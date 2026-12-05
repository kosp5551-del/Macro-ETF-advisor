"""출처별 수집기. 각 수집기는 RawItem 목록을 돌려주고, 분류·저장·묶기는 service 가 한다."""

from dataclasses import dataclass, field
from datetime import datetime


@dataclass
class RawItem:
    source: str  # dart / sec / rss:<피드 이름>
    kind: str  # news | filing
    title: str
    url: str
    published_at: datetime  # UTC, tz 없음
    excerpt: str = ""
    publisher: str = ""
    lang: str = "ko"
    region: str = "KR"
    companies: list[str] = field(default_factory=list)  # 공시처럼 회사가 정해진 경우 미리 채운다
    tag: str = ""  # 공시처럼 성격이 정해진 경우 미리 채운다 (실적/수주/주요사항)
    form: str = ""
    important: bool = False
