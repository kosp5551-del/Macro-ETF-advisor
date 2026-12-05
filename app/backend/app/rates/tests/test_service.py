"""RatesService 흐름: 가짜 출처를 넣어 조립하고 실제 DB(임시 파일)에 저장해 검사한다."""

from datetime import date, datetime, timedelta

import httpx
from sqlalchemy import select

from app.core import config
from app.core.db import session_scope
from app.rates import catalog
from app.rates.collector import RatesCollector
from app.rates.models import Observation
from app.rates.service import KST
from app.rates.tests.conftest import NOW, SHORT_BACKFILL_DAYS, TODAY, Clock, make_service


def rows(series_id: str) -> list[Observation]:
    with session_scope() as session:
        return list(
            session.scalars(
                select(Observation)
                .where(Observation.series_id == series_id)
                .order_by(Observation.date)
            )
        )


def card(svc, series_id: str):
    return next(c for c in svc.overview().cards if c.id == series_id)


# ── 키가 없을 때 ─────────────────────────────────────────


def test_without_keys_nothing_is_called_and_screens_get_empty_state(fake, svc):
    assert svc.refresh().reason == "no_keys"
    assert svc.tick() is None
    assert svc.start_refresh().reason == "no_keys"
    assert fake.requests == []

    status = svc.status()
    assert status["implemented"] is True
    sync = status["sync"]
    assert sync["has_data"] is False and sync["last_refresh_at"] is None
    assert sync["sources"]["ECOS"]["missing"] == ["ECOS_API_KEY"]
    assert sync["sources"]["FRED"]["missing"] == ["FRED_API_KEY"]

    view = svc.overview()
    assert len(view.cards) == len(catalog.DISPLAY_ORDER)
    assert all(c.value is None and c.date is None for c in view.cards)
    assert all(curve.snapshots == [] for curve in view.curves)


def test_only_one_key_enables_only_that_source(fake, svc, start):
    config.set_settings(config.get_settings().model_copy(update={"fred_api_key": "F"}))
    fake.fill(start)
    assert svc.refresh().errors == {}
    assert fake.count("ECOS") == 0
    assert card(svc, "US_GOV_10Y").value is not None
    assert card(svc, "KR_GOV_10Y").value is None
    sources = svc.status()["sync"]["sources"]
    assert sources["FRED"]["enabled"] and not sources["ECOS"]["enabled"]


# ── 수집 ────────────────────────────────────────────────


def test_first_run_backfills_five_years_with_date_and_source(fake, keys):
    days = RatesCollector.BACKFILL_DAYS
    svc = make_service(fake, backfill_days=days)
    fake.fill(TODAY - timedelta(days=days + 30))
    report = svc.refresh("initial")
    assert report.errors == {}
    assert set(report.ok) == {s.id for s in catalog.SERIES}

    kr = rows("KR_GOV_3Y")
    assert TODAY - timedelta(days=days) <= kr[0].date <= TODAY - timedelta(days=5 * 365)
    assert kr[-1].date == TODAY
    assert {r.source for r in kr} == {"ECOS"}
    assert {r.source for r in rows("US_GOV_10Y")} == {"FRED"}
    assert svc.status()["sync"]["last_refresh_at"] == NOW.isoformat(timespec="seconds")


def test_second_run_is_incremental_and_applies_revisions(fake, keys, svc, start):
    fake.fill(start, TODAY - timedelta(days=1))
    svc.refresh()
    before = len(rows("KR_GOV_3Y"))
    fake.requests.clear()

    revised_day = TODAY - timedelta(days=2)
    fake.set("KR_GOV_3Y", {revised_day: 9.999, TODAY: 3.5})
    assert svc.refresh().ok["KR_GOV_3Y"] == 1
    stored = rows("KR_GOV_3Y")
    assert len(stored) == before + 1
    assert {r.date: r.value for r in stored}[revised_day] == 9.999

    # 5년치를 다시 받지 않고 마지막 기준일 10일 전부터만 받는다.
    request = next(r for r in fake.requests if "010200000" in r.url.path)
    first_day = datetime.strptime(request.url.path.split("/")[-3], "%Y%m%d").date()
    assert first_day == TODAY - timedelta(days=1 + RatesCollector.OVERLAP_DAYS)


def test_ecos_paging_during_backfill(fake, keys, start):
    svc = make_service(fake, ecos_page_size=100)
    fake.fill(start)
    svc.refresh()
    assert len(rows("KR_GOV_3Y")) == len([d for d in fake.data["KR_GOV_3Y"]])


# ── API 가 실패할 때 ─────────────────────────────────────


def test_source_failure_keeps_stored_values_and_reports_error(fake, keys, svc, start):
    fake.fill(start, TODAY - timedelta(days=1))
    svc.refresh()
    stored = card(svc, "KR_GOV_10Y")

    fake.fill(TODAY, TODAY)
    fake.fail["ECOS"] = 503
    report = svc.refresh()
    assert "KR_GOV_10Y" in report.errors
    assert "ECOS-SECRET" not in str(report.errors)

    # 한국 값은 어제 기준일 그대로 남고, 미국 값은 오늘로 넘어간다.
    assert card(svc, "KR_GOV_10Y").date == stored.date
    assert card(svc, "KR_GOV_10Y").stale_days == 1
    assert card(svc, "US_GOV_10Y").date == TODAY

    sources = svc.status()["sync"]["sources"]
    assert len(sources["ECOS"]["errors"]) == sources["ECOS"]["series_total"]
    assert "HTTP 503" in sources["ECOS"]["errors"][0]["error"]
    assert sources["FRED"]["errors"] == []

    # 복구되면 오류 표시가 사라진다.
    del fake.fail["ECOS"]
    svc._last_finished = None
    svc.refresh()
    assert svc.status()["sync"]["sources"]["ECOS"]["errors"] == []
    assert card(svc, "KR_GOV_10Y").date == TODAY


def test_dead_source_is_not_hammered(fake, keys, svc, start):
    fake.fill(start)
    fake.fail["ECOS"] = httpx.ConnectError("down")
    report = svc.refresh()
    assert all(s.id in report.errors for s in catalog.SERIES if s.source == "ECOS")
    # 지표 2개만 (각 3회) 시도하고 나머지는 건너뛴다.
    assert fake.count("ECOS") == 2 * 3
    assert all(s.id in report.ok for s in catalog.SERIES if s.source == "FRED")


def test_failure_on_first_run_shows_error_and_no_data(fake, keys, svc):
    fake.fail["ECOS"] = {"RESULT": {"CODE": "INFO-100", "MESSAGE": "인증키가 유효하지 않습니다."}}
    fake.fail["FRED"] = 500
    svc.refresh()
    sync = svc.status()["sync"]
    assert sync["has_data"] is False and sync["last_refresh_at"] is None
    assert "INFO-100" in sync["sources"]["ECOS"]["errors"][0]["error"]
    assert sync["sources"]["FRED"]["errors"]


def test_unexpected_bug_in_one_series_does_not_stop_others(fake, keys, svc, start):
    fake.fill(start)
    original = fake.ecos

    def broken(request):
        if "010200000" in request.url.path:  # 국고채 3년만 깨진 응답
            return httpx.Response(
                200, json={"StatisticSearch": {"row": [{"TIME": "x", "DATA_VALUE": "abc"}]}}
            )
        return original(request)

    fake.ecos = broken
    report = svc.refresh()
    assert set(report.errors) == {"KR_GOV_3Y"}
    assert "KR_GOV_10Y" in report.ok


# ── 기준금리 변경 알림 ───────────────────────────────────


def test_policy_rate_change_notifies_once(fake, keys, svc, start, notified):
    yesterday = TODAY - timedelta(days=1)
    fake.fill(start, yesterday)
    fake.set("KR_BASE", {d: 3.0 for d in fake.data["KR_BASE"]})
    fake.set("US_FF_UPPER", {d: 4.0 for d in fake.data["US_FF_UPPER"]})
    fake.set("US_FF_LOWER", {d: 3.75 for d in fake.data["US_FF_LOWER"]})
    svc.refresh("initial")
    assert notified == []  # 처음 채울 때는 과거 변경을 알리지 않는다

    fake.set("KR_BASE", {TODAY: 3.25})
    fake.set("US_FF_UPPER", {TODAY: 3.75})
    fake.set("US_FF_LOWER", {TODAY: 3.5})
    svc.refresh()
    assert len(notified) == 2
    kr = next(t for t in notified if "한국은행" in t)
    us = next(t for t in notified if "연준" in t)
    assert "3.00% → 3.25% (+25bp)" in kr and "기준일 2026-11-26" in kr
    assert "3.50~3.75%" in us and "-25bp" in us  # 하단을 먼저 받아 같은 날 범위를 적는다

    svc.refresh()
    assert len(notified) == 2  # 같은 변경을 다시 알리지 않는다


def test_unchanged_policy_rate_and_market_moves_do_not_notify(fake, keys, svc, start, notified):
    fake.fill(start, TODAY - timedelta(days=1))
    fake.set("KR_BASE", {d: 3.0 for d in fake.data["KR_BASE"]})
    fake.set("US_FF_UPPER", {d: 4.0 for d in fake.data["US_FF_UPPER"]})
    svc.refresh()
    fake.set("KR_BASE", {TODAY: 3.0})
    fake.set("US_FF_UPPER", {TODAY: 4.0})
    fake.set("KR_GOV_3Y", {TODAY: 9.0})
    svc.refresh()
    assert notified == []


def test_default_notifier_is_core_notify(fake, keys, start):
    from app.core import notify

    received: list[str] = []
    notify.register_notifier(lambda text, _file: received.append(text))
    svc = make_service(fake)  # notified=None -> core.notify.notify
    fake.fill(start, TODAY - timedelta(days=1))
    fake.set("KR_BASE", {d: 3.0 for d in fake.data["KR_BASE"]})
    svc.refresh()
    fake.set("KR_BASE", {TODAY: 2.75})
    svc.refresh()
    assert any("-25bp" in t for t in received)


# ── 조회 ────────────────────────────────────────────────


def test_overview_cards_and_curves_from_db(fake, keys, svc, start):
    fake.fill(start)
    svc.refresh()
    view = svc.overview()
    cards = {c.id: c for c in view.cards}
    assert cards["KR_BASE"].date == TODAY and cards["KR_BASE"].source == "ECOS"
    assert cards["KR_US_POLICY_DIFF"].source == "ECOS·FRED"
    curves = {c.country: c for c in view.curves}
    kr = {s.key: s for s in curves["KR"].snapshots}
    assert [p.tenor for p in kr["today"].points] == ["1년", "3년", "5년", "10년", "30년"]
    assert [p.tenor for p in curves["US"].snapshots[0].points] == [
        "3개월", "2년", "5년", "10년", "30년",
    ]  # fmt: skip
    assert (kr["today"].date, kr["m1"].date, kr["y1"].date) == (
        TODAY, date(2026, 10, 26), date(2025, 11, 26),
    )  # fmt: skip
    stored = {r.date: r.value for r in rows("KR_GOV_10Y")}
    ten = next(p for p in kr["y1"].points if p.tenor == "10년")
    assert ten.value == stored[date(2025, 11, 26)]


def test_series_ranges_and_inversion_periods(fake, keys, svc, start):
    fake.fill(start)
    for d in fake.data["US_10Y_2Y"]:
        inverted = date(2026, 9, 1) <= d <= date(2026, 9, 30) or d >= date(2026, 11, 20)
        fake.set("US_10Y_2Y", {d: -0.2 if inverted else 0.3})
    svc.refresh()

    month = svc.series(["US_GOV_10Y", "KR_10Y_3Y"], "1M")
    assert month.start == date(2026, 10, 26)
    assert [s.id for s in month.series] == ["US_GOV_10Y", "KR_10Y_3Y"]
    assert month.series[0].points[0][0] == date(2026, 10, 26)
    assert [(r.start, r.end) for r in month.inversions["US"]] == [(date(2026, 11, 20), TODAY)]
    assert month.inversions["KR"] == []

    year = svc.series(["US_GOV_10Y"], "1Y")
    assert len(year.inversions["US"]) == 2
    assert len(year.series[0].points) > len(month.series[0].points)


def test_series_rejects_bad_input(svc):
    for ids, range_key in ((["NOPE"], "1Y"), (["KR_BASE"], "10Y"), ([], "1Y")):
        try:
            svc.series(ids, range_key)
        except ValueError:
            continue
        raise AssertionError((ids, range_key))


# ── 스케줄 ──────────────────────────────────────────────


def test_tick_backfills_first_then_runs_each_slot_once(fake, keys, start):
    clock = Clock(datetime(2026, 11, 26, 7, 0, tzinfo=KST))
    svc = make_service(fake, clock=clock)
    fake.fill(start)

    assert svc.tick().trigger == "initial"
    assert svc.tick() is None  # 채운 뒤 슬롯 전에는 쉰다

    clock.now = datetime(2026, 11, 26, 8, 3, tzinfo=KST)
    assert svc.tick().trigger == "schedule"
    assert svc.tick() is None  # 같은 슬롯은 한 번만

    clock.now = datetime(2026, 11, 26, 18, 31, tzinfo=KST)
    assert svc.tick().trigger == "schedule"
    assert svc.tick() is None

    clock.now = datetime(2026, 11, 28, 9, 0, tzinfo=KST)  # 토요일
    assert svc.tick() is None


def test_tick_does_not_retry_failed_backfill_every_tick(fake, keys, svc):
    fake.fail["ECOS"] = 500
    fake.fail["FRED"] = 500
    assert svc.tick().trigger == "initial"
    calls = len(fake.requests)
    # 16:00 이라 08:00 슬롯은 방금 갱신으로 처리된 것으로 본다. 30분 안에는 다시 두드리지 않는다.
    assert svc.tick() is None
    assert len(fake.requests) == calls


def test_manual_refresh_runs_in_background_with_busy_and_cooldown(fake, keys, svc, start):
    fake.fill(start)
    spawned = []
    svc._spawn = lambda target, name: spawned.append(target)  # 스레드 대신 직접 실행

    first = svc.start_refresh()
    assert first.started is True
    assert svc.status()["sync"]["refreshing"] is True
    assert svc.start_refresh().reason == "busy"

    spawned[0]()
    assert svc.status()["sync"]["refreshing"] is False
    assert svc.start_refresh().reason == "cooldown"
    assert rows("KR_GOV_3Y")


def test_backfill_days_default_covers_five_years():
    assert RatesCollector.BACKFILL_DAYS >= 5 * 365 + 30
    assert SHORT_BACKFILL_DAYS < RatesCollector.BACKFILL_DAYS
