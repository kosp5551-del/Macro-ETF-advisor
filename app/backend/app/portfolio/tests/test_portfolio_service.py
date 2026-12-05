"""데이터·기록 읽기와 화면용 변환. 임시 폴더만 쓰고 실제 Macro-ETF 폴더는 읽지 않는다."""

import json
from datetime import date

import pandas as pd
import pytest
from fastapi.testclient import TestClient

from app.main import app
from app.portfolio import router, rules
from app.portfolio.daily import DailyIndicator
from app.portfolio.dataset import DATASET_DIR, DatasetMissing, DatasetStore
from app.portfolio.records import ProposalRecordStore
from app.portfolio.service import PortfolioService, RecordNotFound
from app.portfolio.signals import IndicatorState

# API 를 거치면 자료 없음이 503 응답이 되어 conftest 의 건너뛰기가 보지 못한다
needs_dataset = pytest.mark.skipif(
    not (DATASET_DIR / "prices_krw.csv").exists(),
    reason="dataset/ 가 없어 건너뜀 (가격·지표 자료는 공개 저장소에 없음)",
)


def log_row(day: str, shift: float = 0.0) -> dict:
    row = {
        "date": day,
        "mode": "online",
        "indicator_regime": "회복",
        "news_used": True,
        "news_regime": "확장",
        "news_n": 30,
        "news_growth": 0.2,
        "news_inflation": 0.3,
        "news_risk": -0.1,
    }
    for t in rules.TICKERS:
        row |= {f"current_{t}": 10.0, f"proposed_{t}": 10.0, f"indicator_only_{t}": 10.0}
    row["proposed_VOO"] += shift
    row["proposed_BIL"] -= shift
    return row


@pytest.fixture
def records(tmp_path):
    live = tmp_path / "reports" / "live"
    analysis = tmp_path / "data" / "news" / "analysis"
    live.mkdir(parents=True)
    analysis.mkdir(parents=True)
    rows = [log_row("2026-12-01", 1.0), log_row("2026-11-30")]
    pd.DataFrame(rows).to_csv(live / "proposals.csv", index=False)
    rec = {
        "time": "07:30 KST",
        "weights": {"target": [15.0] * 10},
        "articles": [
            {"sid": "A001", "title": "기사", "source": "언론사", "link": "https://example.com/1"},
            {"sid": "A002", "title": "나쁜 링크", "source": "x", "link": "javascript:alert(1)"},
        ],
        "briefing": {
            "headline": "요약",
            "regime_comment": "설명",
            "counter_scenario": "반대",
            "key_issues": [
                {"title": "이슈", "explanation": "내용", "article_ids": ["A001", "A002", "A999"]}
            ],
            "etf_notes": {"VOO": {"note": "늘림", "article_ids": ["A001"]}},
        },
        "warnings": [],
    }
    (analysis / "2026-12-01.json").write_text(json.dumps(rec), encoding="utf-8")
    return ProposalRecordStore(tmp_path)


def make(records, **kwargs) -> PortfolioService:
    """오늘을 2026-12-03 으로 둔다. 기록은 11/30 과 12/1 에만 있다."""
    return PortfolioService(records=records, today=lambda: date(2026, 12, 3), **kwargs)


def test_latest_proposal_keeps_recorded_numbers_and_safe_citations(records):
    view = PortfolioService(records=records).proposal()
    assert view.date == "2026-12-01"
    voo = view.etfs[0]
    assert (voo.ticker, voo.current, voo.proposed, voo.target) == ("VOO", 10.0, 11.0, 15.0)
    assert [c.link for c in voo.citations] == ["https://example.com/1"]
    # 없는 기사 번호와 http(s) 가 아닌 링크는 보여주지 않는다
    assert [c.link for c in view.issues[0].citations] == ["https://example.com/1"]


def test_record_list_shows_change_and_news_effect(records):
    view = make(records).proposal(date(2026, 11, 30))
    assert [(r.date, r.max_change, r.news_effect) for r in view.records] == [
        ("2026-12-01", 1.0, 1.0),
        ("2026-11-30", 0.0, 0.0),
    ]
    assert any("분석 원본이 없어" in w for w in view.warnings)


def test_unknown_day_and_missing_folder_are_reported(records, tmp_path):
    for day in (date(2026, 11, 29), date(2026, 12, 4)):  # 첫 기록 전, 오늘 뒤
        with pytest.raises(RecordNotFound):
            make(records).proposal(day)
        with pytest.raises(RecordNotFound):
            make(records).regime(day)
    empty = PortfolioService(records=ProposalRecordStore(tmp_path / "none"))
    assert empty.status()["records"] is False
    with pytest.raises(RecordNotFound):
        empty.proposal()


def test_analysis_rejects_path_like_day(records):
    assert records.analysis("../../secret") is None


def test_dataset_never_substitutes_another_vintage(tmp_path):
    with pytest.raises(DatasetMissing):
        DatasetStore(tmp_path).vintage("CPIAUCSL", pd.Timestamp("2026-11-30"))


def test_proposal_endpoint_returns_404_without_records(settings, tmp_path):
    settings.macro_etf_dir = str(tmp_path / "none")
    client = TestClient(app)
    assert client.get("/api/portfolio/proposal").status_code == 404
    assert client.get("/api/portfolio/status").json()["implemented"] is True


def test_days_start_at_the_first_record(records):
    view = make(records).days()
    assert (view.first, view.latest) == ("2026-11-30", "2026-12-01")
    assert view.recorded == ["2026-11-30", "2026-12-01"]


def test_day_without_a_record_holds_the_last_weights_and_invents_nothing(records):
    view = make(records).proposal(date(2026, 12, 2))
    assert (view.date, view.recorded, view.held_from) == ("2026-12-02", False, "2026-12-01")
    voo = view.etfs[0]
    assert (voo.current, voo.proposed, voo.target) == (11.0, 11.0, None)
    assert all(e.current == e.proposed and not e.note and not e.citations for e in view.etfs)
    assert (view.headline, view.issues, view.mode) == ("", [], "none")
    assert [r.date for r in view.records] == ["2026-12-01", "2026-11-30"]


class FakeDaily:
    """지정한 날만 지표가 있다."""

    def __init__(self, known: str) -> None:
        self.known, self.asked = known, []

    def calculate(self, day, _history):
        self.asked.append(day)
        if day != self.known:
            raise DatasetMissing("없음")
        state = IndicatorState("침체", growth_up=False, inflation_up=False)
        return DailyIndicator(state, {"INDPRO": -0.5}, {"INDPRO": -1}, "2026-10")


def test_regime_uses_the_record_or_marks_the_value_as_calculated(records):
    service = make(records)
    service.daily = FakeDaily("2026-12-02")
    recorded = service.regime(date(2026, 12, 1))
    assert (recorded.day, recorded.current.recorded) == ("2026-12-01", True)
    assert service.daily.asked == []

    calculated = service.regime(date(2026, 12, 2)).current
    assert (calculated.date, calculated.recorded) == ("2026-12-02", False)
    assert calculated.indicator_regime == "침체"
    # 실행하지 않은 날의 뉴스 판단이나 설명을 만들어 내지 않는다
    assert (calculated.news_regime, calculated.news_count, calculated.comment) == ("", 0, "")

    missing = service.regime(date(2026, 12, 3))
    assert (missing.day, missing.current) == ("2026-12-03", None)


def test_demo_never_uses_a_record_from_after_the_chosen_day(records):
    service = make(records)
    service.daily = FakeDaily("2026-12-02")
    first = service._demo_baseline("latest", date(2026, 11, 30))
    assert first.label == "2026-11-30 제안 비중"
    assert first.weights[0] == pytest.approx(0.10)  # 12/1 기록의 11% 가 아니다
    held = service._demo_baseline("latest", date(2026, 12, 2))
    assert (held.label, held.indicator_date) == ("2026-12-01 제안 비중", "2026-12-02")
    assert held.indicator.regime == "침체"
    with pytest.raises(RecordNotFound):
        service._demo_baseline("latest", date(2026, 11, 29))


@needs_dataset
def test_day_endpoints_check_the_date(records, monkeypatch):
    monkeypatch.setattr(router, "service", make(records))
    client = TestClient(app)
    assert client.get("/api/portfolio/days").json()["first"] == "2026-11-30"
    assert client.get("/api/portfolio/proposal?day=2026-12-02").json()["recorded"] is False
    for path in ("proposal", "regime"):
        assert client.get(f"/api/portfolio/{path}?day=2026-11-29").status_code == 404
        assert client.get(f"/api/portfolio/{path}?day=2026-11-31").status_code == 422
    body = {"titles": ["제목"], "day": "2026-11-29"}
    assert client.post("/api/portfolio/demo", json=body).status_code == 404


def test_backfilled_day_is_labelled_everywhere(records, tmp_path):
    log_path = tmp_path / "reports" / "live" / "proposals.csv"
    log = pd.read_csv(log_path, dtype={"date": str})
    log.loc[log["date"] == "2026-12-01", "mode"] = "backfill"
    log.to_csv(log_path, index=False)
    analysis = tmp_path / "data" / "news" / "analysis" / "2026-12-01.json"
    rec = json.loads(analysis.read_text(encoding="utf-8"))
    rec["backfill"] = {"summary": "이 기록은 나중에 채웠습니다."}
    analysis.write_text(json.dumps(rec), encoding="utf-8")

    service = make(records)
    assert service.days().backfilled == ["2026-12-01"]
    assert service.proposal(date(2026, 12, 1)).mode == "backfill"
    current = service.regime(date(2026, 12, 1)).current
    assert (current.recorded, current.backfill) == (True, "이 기록은 나중에 채웠습니다.")
    # 당시 기록에는 표시가 붙지 않는다
    assert service.regime(date(2026, 11, 30)).current is not None
