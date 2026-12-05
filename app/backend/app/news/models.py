"""news 모듈의 DB 테이블. app.core.db.Base 를 상속하고, 테이블 이름은 news_ 로 시작한다.

기사 본문은 저장하지 않는다. 제목 + 발췌(최대 300자) + 링크만 둔다.
시각은 모두 UTC (tz 정보 없는 datetime) 로 저장한다.
"""

from datetime import datetime

from sqlalchemy import JSON, Boolean, DateTime, ForeignKey, Integer, String, Text
from sqlalchemy.orm import Mapped, mapped_column

from app.core.db import Base


class NewsCluster(Base):
    """같은 사건을 다룬 기사 묶음. 공시는 한 건이 한 묶음이다."""

    __tablename__ = "news_clusters"
    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    kind: Mapped[str] = mapped_column(String(10), index=True)  # news | filing
    title: Mapped[str] = mapped_column(Text)
    lang: Mapped[str] = mapped_column(String(5), default="ko")
    region: Mapped[str] = mapped_column(String(5), default="KR")
    # 아래 네 열은 처음 버전 뒤에 붙였다. 예전 DB 에는 repository.SchemaUpgrader 가 붙인다.
    section: Mapped[str] = mapped_column(String(10), default="")  # macro | company
    industries: Mapped[list | None] = mapped_column(JSON, nullable=True)
    earnings: Mapped[str] = mapped_column(String(10), default="")  # 서프라이즈 | 쇼크
    picked: Mapped[bool] = mapped_column(Boolean, default=False)  # 그날 주요 뉴스로 골랐는지
    # 회사 이름. 열 이름 "stocks" 는 관심종목을 담던 처음 버전의 것을 그대로 쓴다.
    companies: Mapped[list] = mapped_column("stocks", JSON, default=list)
    macros: Mapped[list] = mapped_column(JSON, default=list)  # 거시 주제
    tag: Mapped[str] = mapped_column(String(10), default="")  # 실적/수주/규제/수급/거시/주요사항
    form: Mapped[str] = mapped_column(String(40), default="")  # 공시 종류 표시용
    important: Mapped[bool] = mapped_column(Boolean, default=False)  # 주요사항·실적 공시
    article_count: Mapped[int] = mapped_column(Integer, default=0)
    published_at: Mapped[datetime] = mapped_column(DateTime, index=True)  # 가장 최근 기사 시각
    first_seen_at: Mapped[datetime] = mapped_column(DateTime)
    # 요약: none(대상 아님) | pending(대기) | done | disabled
    summary_status: Mapped[str] = mapped_column(String(10), default="none", index=True)
    summary: Mapped[dict | None] = mapped_column(JSON, nullable=True)
    llm_input: Mapped[str] = mapped_column(Text, default="")
    llm_detail: Mapped[str] = mapped_column(Text, default="")
    read_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)


class NewsArticle(Base):
    __tablename__ = "news_articles"
    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    cluster_id: Mapped[int] = mapped_column(ForeignKey("news_clusters.id"), index=True)
    source: Mapped[str] = mapped_column(String(40))  # dart / sec / rss:<피드 이름>
    url: Mapped[str] = mapped_column(Text)
    url_key: Mapped[str] = mapped_column(String(64), unique=True)  # 정규화한 URL 의 해시
    title: Mapped[str] = mapped_column(Text)
    excerpt: Mapped[str] = mapped_column(Text, default="")
    publisher: Mapped[str] = mapped_column(String(80), default="")
    published_at: Mapped[datetime] = mapped_column(DateTime)
    fetched_at: Mapped[datetime] = mapped_column(DateTime)


class NewsBlogFeed(Base):
    """블로거별 RSS 상태. 블로거 목록 자체는 config/bloggers.yaml 에 있다."""

    __tablename__ = "news_blog_feeds"
    url: Mapped[str] = mapped_column(Text, primary_key=True)  # bloggers.yaml 의 url
    rss_url: Mapped[str] = mapped_column(Text, default="")
    status: Mapped[str] = mapped_column(String(10), default="")  # ok | none | error
    detail: Mapped[str] = mapped_column(Text, default="")
    checked_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    seen_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)


class NewsBlogPost(Base):
    """블로그 글의 제목·날짜·링크. 본문은 저장하지 않는다."""

    __tablename__ = "news_blog_posts"
    link: Mapped[str] = mapped_column(Text, primary_key=True)
    blog_url: Mapped[str] = mapped_column(Text, index=True)
    title: Mapped[str] = mapped_column(Text)
    published_at: Mapped[datetime] = mapped_column(DateTime)
    first_seen_at: Mapped[datetime] = mapped_column(DateTime)


class NewsBriefing(Base):
    __tablename__ = "news_briefings"
    day: Mapped[str] = mapped_column(String(10), primary_key=True)  # YYYY-MM-DD (Asia/Seoul)
    created_at: Mapped[datetime] = mapped_column(DateTime)
    payload: Mapped[dict] = mapped_column(JSON)
    text: Mapped[str] = mapped_column(Text)


class NewsSourceState(Base):
    """출처별 마지막 수집 결과. 화면의 '수집 상태' 표에 쓴다."""

    __tablename__ = "news_source_state"
    source: Mapped[str] = mapped_column(String(80), primary_key=True)
    ok: Mapped[bool] = mapped_column(Boolean, default=False)
    detail: Mapped[str] = mapped_column(Text, default="")
    items: Mapped[int] = mapped_column(Integer, default=0)
    checked_at: Mapped[datetime] = mapped_column(DateTime)


class NewsLLMUsage(Base):
    __tablename__ = "news_llm_usage"
    day: Mapped[str] = mapped_column(String(10), primary_key=True)
    calls: Mapped[int] = mapped_column(Integer, default=0)


class NewsKV(Base):
    """오래 두고 쓰는 조회 결과 (DART 상장사 이름표)."""

    __tablename__ = "news_kv"
    key: Mapped[str] = mapped_column(String(80), primary_key=True)
    value: Mapped[dict] = mapped_column(JSON)
    updated_at: Mapped[datetime] = mapped_column(DateTime)
