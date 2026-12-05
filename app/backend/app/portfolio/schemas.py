"""화면(API)과 주고받는 데이터 모양. 비중은 %, 수익률·변동성·낙폭은 비율(0.1 = 10%)이다."""

from pydantic import BaseModel


class MetricRow(BaseModel):
    strategy: str
    annual_return: float
    volatility: float
    sharpe: float
    max_drawdown: float
    annual_turnover: float


class PeriodTable(BaseModel):
    name: str
    start: str
    end: str
    rows: list[MetricRow]


class CurveSeries(BaseModel):
    name: str
    points: list[tuple[str, float]]


class BacktestView(BaseModel):
    periods: list[PeriodTable]
    holdout: PeriodTable
    curve: list[CurveSeries]
    split_date: str
    cost_rate: float


class RegimePoint(BaseModel):
    date: str
    regime: str
    signal: str  # 확인 기간을 적용하기 전의 그달 신호


class IndicatorVote(BaseModel):
    name: str
    direction: float
    vote: int  # 1 성장(물가)에 상승 방향, -1 하락 방향, 0 불감대 안


class DayRange(BaseModel):
    """화면에서 고를 수 있는 날짜. 마지막 날짜는 오늘이다."""

    first: str
    latest: str  # 가장 최근 기록
    recorded: list[str]
    backfilled: list[str] = []  # 실행되지 않았던 날을 나중에 채운 기록 (recorded 에도 들어 있다)


class CurrentRegime(BaseModel):
    """고른 날의 국면. recorded=False 면 나중에 지표만으로 계산했고 뉴스 값은 비어 있다."""

    date: str
    recorded: bool
    indicator_regime: str
    news_regime: str
    news_used: bool
    growth_from: str
    inflation_from: str
    news_count: int
    news_growth: float
    news_inflation: float
    news_risk: float
    last_observation: str
    votes: list[IndicatorVote]
    comment: str
    backfill: str = ""  # 나중에 채운 기록이면 그 설명. 당시 기록이면 빈 문자열


class RegimeTarget(BaseModel):
    regime: str
    weights: list[float]  # tickers 와 같은 순서, %


class RegimeView(BaseModel):
    day: str  # 고른 날. 기록이 없으면 빈 문자열
    current: CurrentRegime | None
    history: list[RegimePoint]
    tickers: list[str]
    targets: list[RegimeTarget]


class Citation(BaseModel):
    title: str
    source: str
    link: str


class EtfProposal(BaseModel):
    ticker: str
    name: str
    asset_class: str
    current: float
    target: float | None
    proposed: float
    indicator_only: float
    note: str
    citations: list[Citation]


class Issue(BaseModel):
    title: str
    explanation: str
    citations: list[Citation]


class RecordRow(BaseModel):
    date: str
    mode: str
    indicator_regime: str
    news_regime: str
    news_count: int
    max_change: float  # 그날 가장 크게 움직인 자산의 변화 (%p)
    news_effect: float  # 뉴스+지표 제안과 지표만 쓴 제안의 가장 큰 차이 (%p)


class ProposalView(BaseModel):
    date: str
    recorded: bool
    held_from: str  # 기록이 없는 날에 유지한다고 본 제안의 날짜. 기록이 있으면 빈 문자열
    time: str
    mode: str
    headline: str
    counter_scenario: str
    etfs: list[EtfProposal]
    issues: list[Issue]
    warnings: list[str]
    records: list[RecordRow]
    max_step: float  # 하루 한도 (%p)
    news_weight: float
