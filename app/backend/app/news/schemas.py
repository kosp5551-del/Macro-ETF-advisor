"""화면(API)과 주고받는 데이터 모양. 시각은 모두 UTC 이고 ISO 8601 (끝에 Z) 로 나간다."""

from datetime import UTC, date, datetime
from typing import Annotated, Literal

from pydantic import AfterValidator, BaseModel, PlainSerializer

from app.news.blogger_store import Blogger


def _iso_utc(value: datetime) -> str:
    return value.replace(tzinfo=UTC).isoformat().replace("+00:00", "Z")


def _day(value: str) -> str:
    if value:
        date.fromisoformat(value)  # 형식이 틀리면 ValueError -> 422
    return value


UtcDateTime = Annotated[datetime, PlainSerializer(_iso_utc, return_type=str)]
# 서울 날짜 YYYY-MM-DD, 또는 빈 문자열(지정 안 함)
DayText = Annotated[str, AfterValidator(_day)]

View = Literal["macro", "company", "filings"]


class ArticleView(BaseModel):
    title: str
    url: str
    excerpt: str
    publisher: str
    published_at: UtcDateTime


class NumberView(BaseModel):
    value: str
    sentence: str


class SummaryView(BaseModel):
    lines: list[str] = []
    facts: list[str] = []
    opinions: list[str] = []
    numbers: list[NumberView] = []
    dropped: int = 0


class ClusterView(BaseModel):
    id: int
    kind: Literal["news", "filing"]
    title: str
    section: str  # macro | company
    companies: list[str]
    macros: list[str]  # 거시 주제
    industries: list[str]
    earnings: str  # 서프라이즈 | 쇼크 | ""
    tag: str
    form: str
    important: bool
    picked: bool  # 그날의 주요 뉴스로 골랐는지
    region: str
    published_at: UtcDateTime
    article_count: int
    read: bool
    # none: 요약 대상 아님(공시·고르지 않은 뉴스) / pending: 요약 대기 중 / done
    # disabled: 요약 꺼짐
    summary_status: Literal["none", "pending", "done", "disabled"]
    summary: SummaryView | None = None
    articles: list[ArticleView] = []


class ClusterQuery(BaseModel):
    view: View = "macro"
    industry: str = ""  # 기업 보기에서 산업 하나만
    tag: str = ""  # 공시 보기에서 실적 / 수주 / 주요사항 하나만
    picked_only: bool = True  # 뉴스 보기에서 하루 주요 뉴스만
    date_from: DayText = ""  # YYYY-MM-DD (Asia/Seoul)
    date_to: DayText = ""
    unread_only: bool = False
    limit: int = 300


class TrendQuery(BaseModel):
    day: DayText = ""  # 비우면 오늘 (서울)


class ReadRequest(BaseModel):
    ids: list[int]
    read: bool = True


class SeenRequest(BaseModel):
    url: str


class IndustryTrend(BaseModel):
    """산업 하나의 그날 기사 묶음 수와 앞선 며칠 평균."""

    name: str
    count: int
    previous_avg: float
    top_title: str = ""
    top_url: str = ""


class EarningsItem(BaseModel):
    """실적 서프라이즈·쇼크 기사, 또는 실적 공시 하나."""

    cluster_id: int
    label: Literal["서프라이즈", "쇼크", "실적 공시"]
    companies: list[str]
    title: str
    url: str
    region: str
    published_at: UtcDateTime


class TrendView(BaseModel):
    day: str  # YYYY-MM-DD (Asia/Seoul)
    previous_days: int
    industries: list[IndustryTrend]
    earnings: list[EarningsItem]


class BlogPostView(BaseModel):
    title: str
    link: str
    published_at: UtcDateTime
    is_new: bool


class BloggerView(BaseModel):
    blogger: Blogger
    # ok: 최근 글을 가져옴 / none: RSS 가 없어 바로가기만 / error: 가져오기 실패 / "": 아직 확인 전
    rss_status: Literal["ok", "none", "error", ""] = ""
    has_new: bool = False
    posts: list[BlogPostView] = []


class BriefingItem(BaseModel):
    title: str
    line: str = ""  # 요약 첫 줄이나 보충 설명. 없으면 빈 문자열
    url: str
    important: bool = False


class BriefingSection(BaseModel):
    heading: str
    items: list[BriefingItem]


class BriefingView(BaseModel):
    day: str
    created_at: UtcDateTime
    sections: list[BriefingSection]
    text: str


class SourceStateView(BaseModel):
    source: str
    ok: bool
    detail: str
    items: int
    checked_at: UtcDateTime


class SummaryBudget(BaseModel):
    calls_today: int
    daily_limit: int
    pending: int


class CollectResult(BaseModel):
    """수집 한 번의 결과."""

    fetched: int = 0
    new_articles: int = 0
    new_clusters: int = 0
    picked: int = 0  # 오늘·어제 주요 뉴스로 고른 묶음 수
    summarized: int = 0
    running: bool = False  # 이미 다른 수집이 돌고 있어서 건너뜀
