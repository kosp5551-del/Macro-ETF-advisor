"""순수 계산 클래스: DB 도 네트워크도 없이 검사한다."""

from datetime import date, datetime

from app.rates.calc import DashboardBuilder, PolicyChangeDetector, RefreshSchedule, asof, months_ago
from app.rates.catalog import SERIES_BY_ID, Point
from app.rates.service import KST

builder = DashboardBuilder()
TODAY = date(2026, 11, 26)


def pts(*pairs) -> list[Point]:
    return [Point(date.fromisoformat(d), v) for d, v in pairs]


def test_months_ago_clamps_to_month_end():
    assert months_ago(date(2026, 3, 31), 1) == date(2026, 2, 28)
    assert months_ago(date(2026, 11, 26), 12) == date(2025, 11, 26)
    assert months_ago(date(2026, 1, 15), 60) == date(2021, 1, 15)


def test_asof_uses_last_value_on_or_before_and_respects_tolerance():
    points = pts(("2026-10-23", 3.4), ("2026-10-27", 3.6))
    assert asof(points, date(2026, 10, 26)) == points[0]
    assert asof(points, date(2026, 10, 22)) is None
    assert asof(points, date(2026, 11, 26), tolerance_days=10) is None


def test_card_changes_in_bp_and_won():
    card = builder.card(
        "KR_GOV_3Y", pts(("2026-10-26", 3.5), ("2026-11-25", 3.70), ("2026-11-26", 3.725)), TODAY
    )
    assert (card.value, card.date, card.source) == (3.725, TODAY, "ECOS")
    assert (card.change_prev, card.prev_date) == (2.5, date(2026, 11, 25))
    assert (card.change_1m, card.month_ago_date) == (22.5, date(2026, 10, 26))
    assert card.change_unit == "bp" and card.stale_days == 0 and card.key

    fx = builder.card(
        "USD_KRW",
        pts(("2026-10-26", 1300.0), ("2026-11-25", 1343.6), ("2026-11-26", 1343.9)),
        TODAY,
    )
    assert (fx.change_prev, fx.change_1m, fx.change_unit) == (0.3, 43.9, "원")


def test_empty_card_has_no_numbers():
    card = builder.card("KR_CD_91D", [], TODAY)
    assert card.value is None and card.date is None and card.change_prev is None
    assert not card.key


def test_monthly_series_has_no_month_ago_change():
    card = builder.card("JP_GOV_10Y", pts(("2026-09-01", 3.05), ("2026-10-01", 2.755)), TODAY)
    assert card.change_prev == -29.5 and card.change_1m is None and card.stale_days == 56


def test_derived_spreads_forward_fill_only_for_policy_diff():
    stored = {
        # 한국 기준금리는 달력일, 미국 목표금리는 하루 늦게 들어온다 -> 직전 값을 이어 붙인다.
        "KR_BASE": pts(("2026-11-25", 3.0), ("2026-11-26", 3.25)),
        "US_FF_UPPER": pts(("2026-11-24", 4.0), ("2026-11-25", 4.0)),
        "KR_GOV_10Y": pts(("2026-11-25", 4.0), ("2026-11-26", 4.1)),
        "KR_GOV_3Y": pts(("2026-11-24", 3.6), ("2026-11-25", 3.7), ("2026-11-26", 3.725)),
    }
    ids = ["KR_US_POLICY_DIFF", "KR_10Y_3Y"]
    assert builder.stored_ids(ids) == set(stored)
    out = builder.resolve(ids, stored, None)
    assert out["KR_US_POLICY_DIFF"][-2:] == pts(("2026-11-25", -1.0), ("2026-11-26", -0.75))
    assert out["KR_10Y_3Y"] == pts(("2026-11-25", 0.3), ("2026-11-26", 0.375))


def test_inversion_runs():
    spread = pts(
        ("2026-09-01", 0.1), ("2026-09-02", -0.1), ("2026-09-03", -0.2),
        ("2026-09-04", 0.0), ("2026-09-07", -0.05),
    )  # fmt: skip
    runs = builder.inversions(spread)
    assert [(r.start.isoformat(), r.end.isoformat()) for r in runs] == [
        ("2026-09-02", "2026-09-03"),
        ("2026-09-07", "2026-09-07"),
    ]
    assert builder.inversions([]) == []


def test_curves_pick_today_month_and_year_ago():
    data = {
        "KR_GOV_1Y": pts(("2025-11-26", 2.5), ("2026-10-26", 2.6), ("2026-11-26", 2.7)),
        "KR_GOV_10Y": pts(("2025-11-25", 2.9), ("2026-10-26", 3.0), ("2026-11-26", 3.1)),
    }
    kr, us = builder.curves(data)
    assert us.snapshots == []
    snap = {s.key: s for s in kr.snapshots}
    assert [p.tenor for p in snap["today"].points] == ["1년", "10년"]
    assert snap["m1"].date == date(2026, 10, 26)
    assert [p.value for p in snap["y1"].points] == [2.5, 2.9]


def test_schedule_weekday_slots():
    s = RefreshSchedule()
    at = lambda *a: datetime(*a, tzinfo=KST)  # noqa: E731
    assert s.due_slot(at(2026, 11, 26, 7, 59)) is None
    assert s.due_slot(at(2026, 11, 26, 8, 0)) == "2026-11-26T08:00"
    assert s.due_slot(at(2026, 11, 26, 18, 29)) == "2026-11-26T08:00"
    assert s.due_slot(at(2026, 11, 26, 18, 30)) == "2026-11-26T18:30"
    assert s.due_slot(at(2026, 11, 28, 12, 0)) is None  # 토요일
    assert s.due_slot(at(2026, 11, 29, 12, 0)) is None  # 일요일
    assert s.text == "평일 08:00 · 18:30 (KST)"


def test_policy_change_messages():
    d = PolicyChangeDetector()
    kr = SERIES_BY_ID["KR_BASE"]
    last = Point(date(2026, 11, 25), 3.0)
    fetched = pts(("2026-11-20", 2.0), ("2026-11-25", 3.0), ("2026-11-26", 3.25))
    (msg,) = d.messages(kr, last, fetched, lambda _d: None)
    assert "3.00% → 3.25% (+25bp)" in msg and "기준일 2026-11-26" in msg and "ECOS" in msg
    assert d.messages(kr, last, pts(("2026-11-26", 3.0)), lambda _d: None) == []

    us = SERIES_BY_ID["US_FF_UPPER"]
    (msg,) = d.messages(
        us, Point(date(2026, 11, 25), 4.0), pts(("2026-11-26", 3.75)), lambda _d: 3.5
    )
    assert "목표 범위 3.50~3.75%" in msg and "-25bp" in msg and "FRED" in msg
    assert d.is_policy(kr) and d.is_policy(us) and not d.is_policy(SERIES_BY_ID["KR_GOV_3Y"])
