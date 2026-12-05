"""화면(API 응답)으로 나가는 데이터 모양. FastAPI 가 dataclass 를 그대로 JSON 으로 바꾼다.

frontend/src/modules/rates/types.ts 와 맞춘다.
"""

from dataclasses import dataclass, field
from datetime import date as Day  # 필드 이름 date 와 겹치지 않게


@dataclass(frozen=True)
class IndicatorView:
    id: str
    label: str
    group: str
    group_label: str
    unit: str
    source: str
    frequency: str


@dataclass(frozen=True)
class CardView(IndicatorView):
    """지표 하나의 현재값과 변화량. 값이 없으면 value 이하가 모두 None."""

    key: bool = False  # 상단 카드로 크게 보여줄 지표
    change_unit: str = "bp"
    value: float | None = None
    date: Day | None = None  # 기준일
    stale_days: int | None = None
    prev_date: Day | None = None
    change_prev: float | None = None
    month_ago_date: Day | None = None
    change_1m: float | None = None


@dataclass(frozen=True)
class CurvePointView:
    series_id: str
    tenor: str
    years: float
    value: float
    date: Day


@dataclass(frozen=True)
class CurveSnapshotView:
    key: str  # today / m1 / y1
    label: str
    date: Day | None
    points: list[CurvePointView]


@dataclass(frozen=True)
class CurveView:
    country: str
    label: str
    snapshots: list[CurveSnapshotView]


@dataclass(frozen=True)
class OverviewView:
    today: Day
    cards: list[CardView]
    curves: list[CurveView]
    indicators: list[IndicatorView]
    inversion_labels: dict[str, str]


@dataclass(frozen=True)
class InversionRunView:
    """스프레드가 0보다 작았던 구간 (양 끝 날짜 포함)."""

    start: Day
    end: Day


@dataclass(frozen=True)
class SeriesLineView(IndicatorView):
    points: list[tuple[Day, float]] = field(default_factory=list)


@dataclass(frozen=True)
class SeriesView:
    range: str
    start: Day
    end: Day
    series: list[SeriesLineView]
    inversions: dict[str, list[InversionRunView]]


@dataclass(frozen=True)
class RefreshReport:
    """갱신 한 번의 결과."""

    ran: bool
    reason: str | None = None  # 돌지 않은 이유: no_keys / busy
    trigger: str | None = None  # initial / schedule / manual
    ok: dict[str, int] = field(default_factory=dict)  # 지표 -> 새 기준일 수
    errors: dict[str, str] = field(default_factory=dict)  # 지표 -> 오류 메시지


@dataclass(frozen=True)
class RefreshStart:
    """수동 새로고침 요청에 대한 답."""

    started: bool
    reason: str | None  # no_keys / busy / cooldown
    message: str


@dataclass(frozen=True)
class SeriesErrorView:
    id: str
    label: str
    error: str


@dataclass(frozen=True)
class SourceSyncView:
    label: str
    enabled: bool
    missing: list[str]
    series_total: int
    series_with_data: int
    last_success_at: str | None
    errors: list[SeriesErrorView]


@dataclass(frozen=True)
class SyncView:
    refreshing: bool
    last_refresh_at: str | None
    has_data: bool
    schedule: str
    sources: dict[str, SourceSyncView]
