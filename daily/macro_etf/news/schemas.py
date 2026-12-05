"""Claude에게 받는 답의 형식(스키마)만 정의한다."""
from typing import Literal

from pydantic import BaseModel

from .. import config as c

Score = Literal[-2, -1, 0, 1, 2]
Topic = Literal["금리·통화정책", "물가", "성장·고용", "환율", "무역·관세", "지정학", "원자재·에너지", "금융시장", "기타"]
Region = Literal["미국", "한국", "유럽", "중국", "일본", "신흥국", "글로벌"]
Ticker = Literal["VOO", "VT", "069500.KS", "VWO", "TLT", "IEF", "148070.KS", "GLD", "DBC", "BIL"]
assert set(Ticker.__args__) == set(c.TICKERS), "Ticker 목록이 config.UNIVERSE와 다릅니다"


class ArticleScore(BaseModel):
    id: str
    topic: Topic
    region: Region
    growth: Score
    inflation: Score
    risk: Score
    summary: str


class ScoreBatch(BaseModel):
    scores: list[ArticleScore]


class Issue(BaseModel):
    title: str
    explanation: str
    article_ids: list[str]


class EtfNote(BaseModel):
    ticker: Ticker
    note: str
    article_ids: list[str]


class Briefing(BaseModel):
    headline: str
    key_issues: list[Issue]
    regime_comment: str
    etf_notes: list[EtfNote]
    counter_scenario: str
