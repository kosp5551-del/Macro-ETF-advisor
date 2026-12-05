"""순수 계산. 외부 호출도 DB 도 모른다. 입력이 같으면 결과가 같다.

클래스별 역할:
- DashboardBuilder     : 저장된 관측값을 화면용 숫자(카드, 수익률 곡선, 역전 구간)로 바꾼다.
- RefreshSchedule      : 지금 처리해야 할 정기 갱신 슬롯이 무엇인지 판단한다.
- PolicyChangeDetector : 새로 받은 값에서 정책금리 변경을 찾아 알림 문장을 만든다.
"""

import calendar
from bisect import bisect_right
from collections.abc import Callable
from datetime import date, datetime

from app.rates import catalog
from app.rates.catalog import DERIVED_BY_ID, SERIES_BY_ID, Derived, Point, Series
from app.rates.views import (
    CardView,
    CurvePointView,
    CurveSnapshotView,
    CurveView,
    IndicatorView,
    InversionRunView,
)


def months_ago(day: date, months: int) -> date:
    """달력 기준 n개월 전. 그 달에 같은 날이 없으면 말일."""
    year, month0 = divmod(day.year * 12 + day.month - 1 - months, 12)
    return date(year, month0 + 1, min(day.day, calendar.monthrange(year, month0 + 1)[1]))


def asof(points: list[Point], day: date, tolerance_days: int | None = None) -> Point | None:
    """day 이전(당일 포함) 가장 가까운 값. tolerance_days 보다 오래됐으면 없는 것으로 본다."""
    idx = bisect_right(points, day, key=lambda p: p.date)
    if idx == 0:
        return None
    found = points[idx - 1]
    if tolerance_days is not None and (day - found.date).days > tolerance_days:
        return None
    return found


class DashboardBuilder:
    """저장된 관측값을 화면용 숫자(카드, 수익률 곡선, 역전 구간)로 바꾼다."""

    # 화면 상단 카드로 크게 보여줄 지표. 나머지는 표로 보여준다.
    KEY_CARDS = (
        "KR_BASE", "KR_GOV_3Y", "KR_GOV_10Y", "US_FF_UPPER", "US_GOV_2Y", "US_GOV_10Y",
        "USD_KRW", "KR_US_POLICY_DIFF",
    )  # fmt: skip
    ASOF_TOLERANCE_DAYS = 10
    # 계단형 값을 이어 붙이려면 시작일 직전 값이 필요해서 이만큼 앞에서부터 읽는다.
    LOOKBACK_DAYS = 45

    def is_known(self, series_id: str) -> bool:
        return series_id in SERIES_BY_ID or series_id in DERIVED_BY_ID

    def stored_ids(self, ids: list[str]) -> set[str]:
        """ids 를 계산하는 데 필요한, 실제로 저장돼 있는 지표."""
        out: set[str] = set()
        for i in ids:
            if i in DERIVED_BY_ID:
                out.update((DERIVED_BY_ID[i].minuend, DERIVED_BY_ID[i].subtrahend))
            else:
                out.add(i)
        return out

    def resolve(
        self, ids: list[str], stored: dict[str, list[Point]], start: date | None
    ) -> dict[str, list[Point]]:
        """저장된 지표와 계산 지표(스프레드)를 같은 모양으로 만들고 start 이후만 남긴다."""
        out: dict[str, list[Point]] = {}
        for i in ids:
            if i in DERIVED_BY_ID:
                spec = DERIVED_BY_ID[i]
                points = self._derive(spec, stored[spec.minuend], stored[spec.subtrahend])
            else:
                points = stored[i]
            out[i] = [p for p in points if not start or p.date >= start]
        return out

    @staticmethod
    def _derive(spec: Derived, a: list[Point], b: list[Point]) -> list[Point]:
        if not spec.forward_fill:
            other = {p.date: p.value for p in b}
            return [Point(p.date, round(p.value - other[p.date], 4)) for p in a if p.date in other]
        out: list[Point] = []
        ia = ib = 0
        va = vb = None
        for day in sorted({p.date for p in a} | {p.date for p in b}):
            while ia < len(a) and a[ia].date <= day:
                va = a[ia].value
                ia += 1
            while ib < len(b) and b[ib].date <= day:
                vb = b[ib].value
                ib += 1
            if va is not None and vb is not None:
                out.append(Point(day, round(va - vb, 4)))
        return out

    def indicator(self, series_id: str) -> IndicatorView:
        spec = SERIES_BY_ID.get(series_id) or DERIVED_BY_ID[series_id]
        return IndicatorView(
            id=spec.id,
            label=spec.label,
            group=spec.group,
            group_label=catalog.GROUP_LABELS[spec.group],
            unit=spec.unit,
            source=spec.source,
            frequency=spec.frequency,
        )

    def card(self, series_id: str, points: list[Point], today: date) -> CardView:
        info = self.indicator(series_id)
        fields: dict = {
            **vars(info),
            "key": series_id in self.KEY_CARDS,
            "change_unit": "원" if info.unit == "원" else "bp",
        }
        if not points:
            return CardView(**fields)
        latest = points[-1]
        fields |= {
            "value": latest.value,
            "date": latest.date,
            "stale_days": (today - latest.date).days,
        }
        if len(points) >= 2:
            prev = points[-2]
            fields |= {
                "prev_date": prev.date,
                "change_prev": self._change(info.unit, latest.value, prev.value),
            }
        if info.frequency == "D":
            before = asof(points, months_ago(latest.date, 1), self.ASOF_TOLERANCE_DAYS)
            if before:
                fields |= {
                    "month_ago_date": before.date,
                    "change_1m": self._change(info.unit, latest.value, before.value),
                }
        return CardView(**fields)

    @staticmethod
    def _change(unit: str, value: float, before: float) -> float:
        """금리는 bp, 환율은 원."""
        return round(value - before, 1) if unit == "원" else round((value - before) * 100, 1)

    def curves(self, data: dict[str, list[Point]]) -> list[CurveView]:
        """나라별 수익률 곡선: 최근 / 1개월 전 / 1년 전."""
        curves = []
        for group, label in (("KR", "한국 국고채"), ("US", "미국 국채")):
            tenors = [s for s in catalog.SERIES if s.group == group and s.tenor_years is not None]
            latest_dates = [data[s.id][-1].date for s in tenors if data.get(s.id)]
            snapshots = []
            if latest_dates:
                ref = max(latest_dates)
                targets = (
                    ("today", "최근", ref),
                    ("m1", "1개월 전", months_ago(ref, 1)),
                    ("y1", "1년 전", months_ago(ref, 12)),
                )
                snapshots = [self._snapshot(tenors, data, *target) for target in targets]
            curves.append(CurveView(country=group, label=label, snapshots=snapshots))
        return curves

    def _snapshot(
        self, tenors: list[Series], data: dict[str, list[Point]], key: str, label: str, target: date
    ) -> CurveSnapshotView:
        points = []
        for s in tenors:
            found = asof(data.get(s.id, []), target, self.ASOF_TOLERANCE_DAYS)
            if found:
                points.append(
                    CurvePointView(
                        series_id=s.id,
                        tenor=s.tenor_label or "",
                        years=s.tenor_years or 0,
                        value=found.value,
                        date=found.date,
                    )
                )
        return CurveSnapshotView(
            key=key,
            label=label,
            date=max((p.date for p in points), default=None),
            points=points,
        )

    @staticmethod
    def inversions(spread: list[Point]) -> list[InversionRunView]:
        """스프레드가 0보다 작은 날이 이어진 구간들."""
        runs: list[InversionRunView] = []
        start = prev = None
        for point in spread:
            if point.value < 0:
                start = start or point.date
                prev = point.date
            elif start:
                runs.append(InversionRunView(start, prev))
                start = None
        if start:
            runs.append(InversionRunView(start, prev))
        return runs


class RefreshSchedule:
    """지금 처리해야 할 정기 갱신 슬롯이 무엇인지 판단한다 (평일 하루 2회, KST).

    08:00 은 전날 미국 값(FRED), 18:30 은 당일 한국 값(ECOS)이 올라온 뒤를 겨냥한 시각이다.
    """

    def __init__(self, slots: tuple[tuple[int, int], ...] = ((8, 0), (18, 30))) -> None:
        self.slots = slots

    @property
    def text(self) -> str:
        return "평일 " + " · ".join(f"{h:02d}:{m:02d}" for h, m in self.slots) + " (KST)"

    def due_slot(self, now: datetime) -> str | None:
        """오늘(평일) 이미 지난 슬롯 중 가장 늦은 것의 이름. 없으면 None."""
        if now.weekday() >= 5:
            return None
        due = [(h, m) for h, m in self.slots if (now.hour, now.minute) >= (h, m)]
        if not due:
            return None
        hour, minute = due[-1]
        return f"{now.date().isoformat()}T{hour:02d}:{minute:02d}"


class PolicyChangeDetector:
    """새로 받은 값에서 정책금리(금통위·FOMC 결정) 변경을 찾아 알림 문장을 만든다."""

    def is_policy(self, series: Series) -> bool:
        return series.id in catalog.POLICY_SERIES

    def messages(
        self,
        series: Series,
        last_known: Point,
        fetched: list[Point],
        fed_lower_on: Callable[[date], float | None],
    ) -> list[str]:
        """last_known 이후 날짜에서 값이 바뀐 날마다 문장 하나."""
        out = []
        current = last_known.value
        for point in fetched:
            if point.date <= last_known.date or abs(point.value - current) < 1e-9:
                continue
            bp = round((point.value - current) * 100)
            if series.id == "US_FF_UPPER":
                lower = fed_lower_on(point.date)
                band = (
                    f"{lower:.2f}~{point.value:.2f}%"
                    if lower is not None
                    else f"상단 {point.value:.2f}%"
                )
                text = (
                    f"[금리] 미 연준 정책금리 변경: 목표 범위 {band} "
                    f"(상단 {current:.2f}% → {point.value:.2f}%, {bp:+d}bp)"
                )
            else:
                text = (
                    f"[금리] {series.label} 변경: {current:.2f}% → {point.value:.2f}% ({bp:+d}bp)"
                )
            out.append(f"{text} · 기준일 {point.date.isoformat()} · 출처 {series.source}")
            current = point.value
        return out
