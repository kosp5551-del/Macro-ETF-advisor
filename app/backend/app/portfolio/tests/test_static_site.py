"""GitHub Pages 용 JSON 내보내기. 가짜 서비스만 쓰고 실제 Macro-ETF 폴더는 읽지 않는다."""

import json
from datetime import date

import numpy as np
import pytest
from pydantic import BaseModel

from app.portfolio import rules, signals
from app.portfolio.schemas import DayRange
from app.portfolio.static_site import MismatchError, ScenarioBuilder, StaticSiteExporter
from app.portfolio.strategies import step_toward


def record(scores: list[tuple[int, int, int]], max_step: float = rules.LIVE_MAX_STEP) -> dict:
    """규칙으로 계산한 일일 기록 하나 (비중은 %)."""
    current = np.full(10, 0.1)
    indicator = signals.IndicatorState("회복", growth_up=True, inflation_up=False)

    class S:
        def __init__(self, g, i, r):
            self.growth, self.inflation, self.risk = g, i, r

    news = signals.news_state(signals.aggregate([S(*s) for s in scores]), indicator)
    plan = signals.plan_weights(current, indicator, news)
    by_indicator = np.array(rules.REGIME_TARGETS["회복"], dtype=float) / 100
    return {
        "time": "07:30 KST",
        "model": "opus",
        "scored": [
            {
                "title": f"기사 {n}",
                "link": "javascript:alert(1)" if n == 0 else f"https://example.com/{n}",
                "source": "언론사",
                "growth": g,
                "inflation": i,
                "risk": r,
            }
            for n, (g, i, r) in enumerate(scores)
        ],
        "indicator": {"regime": "회복", "growth_up": True, "inflation_up": False},
        "weights": {
            "current": list(current * 100),
            "target": list(plan.target * 100),
            "proposed": list(step_toward(current, plan.target, max_step) * 100),
            "indicator_only": list(step_toward(current, by_indicator, max_step) * 100),
        },
    }


INFLATION_NEWS = [(0, 2, 0)] * 12  # 물가 상승 기사 12건 → 뉴스 국면이 확장으로 바뀐다


def test_day_record_is_rebuilt_and_unsafe_links_are_dropped():
    scenario = ScenarioBuilder().from_day("2026-12-04", record(INFLATION_NEWS))
    assert scenario.max_step == rules.LIVE_MAX_STEP
    assert [a.link for a in scenario.articles[:2]] == ["", "https://example.com/1"]
    assert scenario.expected["proposed"] != scenario.expected["indicator_only"]


def test_first_day_uses_the_limit_before_it_was_lowered():
    rec = record(INFLATION_NEWS, max_step=0.05)
    assert ScenarioBuilder().from_day("2026-11-25", rec).max_step == 0.05
    with pytest.raises(MismatchError):  # 다른 날에 같은 기록이면 1%p 한도와 맞지 않는다
        ScenarioBuilder().from_day("2026-12-04", rec)


def test_tampered_record_is_refused():
    rec = record(INFLATION_NEWS)
    rec["weights"]["proposed"][0] += 0.5
    with pytest.raises(MismatchError):
        ScenarioBuilder().from_day("2026-12-04", rec)


class View(BaseModel):
    day: str


class FakeRecords:
    def __init__(self, recs):
        self.recs = recs

    def analysis(self, day):
        return self.recs.get(day)


class FakeService:
    def __init__(self, recs):
        self.records = FakeRecords(recs)

    def days(self):
        return DayRange(
            first="2026-12-03", latest="2026-12-04", recorded=["2026-12-03", "2026-12-04"]
        )

    def backtest(self):
        return View(day="")

    def regime(self, day=None):
        return View(day=str(day or "latest"))

    def proposal(self, day=None):
        return View(day=str(day or "latest"))


def test_export_writes_every_day_until_today(tmp_path):
    recs = {"2026-12-03": record([(1, 0, 0)] * 3), "2026-12-04": record(INFLATION_NEWS)}
    exporter = StaticSiteExporter(FakeService(recs), first_run=tmp_path / "none.json")
    names = exporter.export(tmp_path / "out", date(2026, 12, 5))
    assert "proposal/2026-12-05.json" in names and "regime/2026-12-02.json" not in names
    days = json.loads((tmp_path / "out/days.json").read_text(encoding="utf-8"))
    assert days["today"] == "2026-12-05"
    demo = json.loads((tmp_path / "out/demo.json").read_text(encoding="utf-8"))
    assert [s["id"] for s in demo["scenarios"]] == ["day-2026-12-04", "day-2026-12-03"]
    assert "summary" not in demo["scenarios"][0]["articles"][0]  # 기사 요약은 내보내지 않는다


def test_export_writes_nothing_when_a_record_does_not_match(tmp_path):
    bad = record(INFLATION_NEWS)
    bad["weights"]["target"][0] += 1
    exporter = StaticSiteExporter(FakeService({"2026-12-04": bad}), first_run=tmp_path / "x")
    with pytest.raises(MismatchError):
        exporter.export(tmp_path / "out", date(2026, 12, 5))
    assert not (tmp_path / "out").exists()
