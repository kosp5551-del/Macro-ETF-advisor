"""rates 테이블 읽기·쓰기. SQLAlchemy 세션은 이 파일에서만 다룬다."""

from dataclasses import dataclass
from datetime import UTC, date, datetime

from sqlalchemy import func, select

from app.core.db import session_scope
from app.rates.catalog import Point, Series
from app.rates.models import Meta, Observation, SeriesState


@dataclass(frozen=True)
class SyncState:
    """지표 하나의 마지막 수집 결과 (시각은 UTC)."""

    last_attempt_at: datetime | None
    last_success_at: datetime | None
    last_error: str | None


class RatesRepository:
    """관측값 · 수집 상태 · 모듈 메타를 DB 에 읽고 쓴다."""

    @staticmethod
    def _utcnow() -> datetime:
        return datetime.now(UTC).replace(tzinfo=None)

    # ── 관측값 ──────────────────────────────────────────

    def latest(self, series_id: str) -> Point | None:
        with session_scope() as session:
            row = session.execute(
                select(Observation.date, Observation.value)
                .where(Observation.series_id == series_id)
                .order_by(Observation.date.desc())
                .limit(1)
            ).first()
        return Point(row.date, row.value) if row else None

    def value_on(self, series_id: str, day: date) -> float | None:
        with session_scope() as session:
            return session.scalar(
                select(Observation.value).where(
                    Observation.series_id == series_id, Observation.date == day
                )
            )

    def save(self, series: Series, points: list[Point], since: date) -> int:
        """받은 값을 저장하고 수집 성공을 기록한다. 새로 생긴 기준일 수를 돌려준다.

        이미 있는 기준일은 값이 달라졌을 때만 고친다 (출처의 정정 반영).
        출처가 since 보다 이른 값을 돌려줄 수 있어서 (FRED 월별 지표는 시작일이 속한 달의
        1일 값을 준다, 2026-11-26 실제 응답) 받은 값 중 가장 이른 날부터 비교한다.
        """
        now = self._utcnow()
        added = 0
        earliest = min([since, *(p.date for p in points)])
        with session_scope() as session:
            existing = {
                o.date: o
                for o in session.scalars(
                    select(Observation).where(
                        Observation.series_id == series.id, Observation.date >= earliest
                    )
                )
            }
            for point in points:
                row = existing.get(point.date)
                if row is None:
                    session.add(
                        Observation(
                            series_id=series.id,
                            date=point.date,
                            value=point.value,
                            source=series.source,
                            fetched_at=now,
                        )
                    )
                    added += 1
                elif row.value != point.value:
                    row.value = point.value
                    row.fetched_at = now
            state = self._state_row(session, series.id)
            state.last_attempt_at = now
            state.last_success_at = now
            state.last_error = None
        return added

    def load(self, series_ids: set[str], start: date | None) -> dict[str, list[Point]]:
        out: dict[str, list[Point]] = {i: [] for i in series_ids}
        query = select(Observation.series_id, Observation.date, Observation.value).where(
            Observation.series_id.in_(series_ids)
        )
        if start:
            query = query.where(Observation.date >= start)
        with session_scope() as session:
            for series_id, day, value in session.execute(query.order_by(Observation.date)):
                out[series_id].append(Point(day, value))
        return out

    def counts(self) -> dict[str, int]:
        """지표별 저장된 기준일 수. 값이 없는 지표는 들어 있지 않다."""
        with session_scope() as session:
            rows = session.execute(
                select(Observation.series_id, func.count()).group_by(Observation.series_id)
            ).all()
        return {series_id: count for series_id, count in rows}

    # ── 수집 상태 ───────────────────────────────────────

    def record_failure(self, series_id: str, error: str) -> None:
        with session_scope() as session:
            state = self._state_row(session, series_id)
            state.last_attempt_at = self._utcnow()
            state.last_error = error

    def states(self) -> dict[str, SyncState]:
        with session_scope() as session:
            return {
                st.series_id: SyncState(st.last_attempt_at, st.last_success_at, st.last_error)
                for st in session.scalars(select(SeriesState))
            }

    @staticmethod
    def _state_row(session, series_id: str) -> SeriesState:
        state = session.get(SeriesState, series_id)
        if state is None:
            state = SeriesState(series_id=series_id)
            session.add(state)
        return state

    # ── 메타 ────────────────────────────────────────────

    def get_meta(self, key: str) -> str | None:
        with session_scope() as session:
            row = session.get(Meta, key)
            return row.value if row else None

    def set_meta(self, key: str, value: str) -> None:
        with session_scope() as session:
            row = session.get(Meta, key)
            if row:
                row.value = value
            else:
                session.add(Meta(key=key, value=value))
