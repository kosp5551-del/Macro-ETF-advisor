"""rates 모듈의 DB 테이블. app.core.db.Base 를 상속하고, 테이블 이름은 rates_ 로 시작한다."""

from datetime import date, datetime

from sqlalchemy import Date, DateTime, Float, String, Text, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from app.core.db import Base


class Observation(Base):
    """지표의 하루(또는 한 달) 값. 기준일과 출처를 값과 함께 저장한다."""

    __tablename__ = "rates_observation"
    __table_args__ = (UniqueConstraint("series_id", "date", name="uq_rates_observation"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    series_id: Mapped[str] = mapped_column(String(40), index=True)
    date: Mapped[date] = mapped_column(Date)  # 기준일
    value: Mapped[float] = mapped_column(Float)
    source: Mapped[str] = mapped_column(String(10))  # ECOS / FRED
    fetched_at: Mapped[datetime] = mapped_column(DateTime)


class SeriesState(Base):
    """지표별 마지막 수집 결과."""

    __tablename__ = "rates_series_state"

    series_id: Mapped[str] = mapped_column(String(40), primary_key=True)
    last_attempt_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    last_success_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    last_error: Mapped[str | None] = mapped_column(Text, nullable=True)


class Meta(Base):
    """모듈 전체 상태 (마지막 갱신 시각, 처리한 스케줄 슬롯)."""

    __tablename__ = "rates_meta"

    key: Mapped[str] = mapped_column(String(40), primary_key=True)
    value: Mapped[str] = mapped_column(Text)
