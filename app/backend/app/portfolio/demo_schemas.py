"""라이브 데모 API 의 데이터 모양. 비중은 %, 뉴스 축 점수는 -1~1 이다."""

from datetime import date
from typing import Annotated, Literal

from pydantic import BaseModel, Field, StringConstraints

from app.portfolio.schemas import EtfProposal

MAX_TITLES = 30
Title = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=300)]


class DemoRequest(BaseModel):
    titles: Annotated[list[Title], Field(min_length=1, max_length=MAX_TITLES)]
    start: Literal["latest", "equal"] = "latest"  # 최근 제안 비중 / 동일비중
    day: date | None = None  # 이날까지의 기록과 지표로 계산한다. 없으면 가장 최근 기록


class DemoCaseView(BaseModel):
    id: str
    name: str
    purpose: str
    titles: list[str]


class DemoSetup(BaseModel):
    cases: list[DemoCaseView]
    max_titles: int
    min_articles: int
    threshold: float


class DemoArticle(BaseModel):
    title: str
    relevant: bool  # False 면 Claude 가 거시경제와 관련 없다고 보아 점수를 매기지 않았다
    growth: int | None = None
    inflation: int | None = None
    risk: int | None = None
    summary: str = ""


class DemoAxis(BaseModel):
    """성장 또는 물가 축의 판단."""

    name: str
    score: float
    up: bool
    decided_by: str  # 뉴스 | 지표


class DemoCheck(BaseModel):
    label: str
    expected: str
    actual: str
    ok: bool


class DemoResult(BaseModel):
    model: str
    seconds: float
    warnings: list[str]
    articles: list[DemoArticle]
    relevant_count: int
    news_used: bool
    axes: list[DemoAxis]
    risk_score: float
    indicator_regime: str
    indicator_date: str
    news_regime: str
    start_label: str
    etfs: list[EtfProposal]
    news_effect: float  # 뉴스를 반영한 제안과 지표만 쓴 제안의 가장 큰 차이 (%p)
    case_name: str | None
    checks: list[DemoCheck]
