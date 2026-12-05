import numpy as np
import pandas as pd
import pytest

from macro_etf import config as c
from macro_etf.site import layout, pages
from macro_etf.site.builder import SiteBuilder
from macro_etf.site.performance import PerformanceTracker


def _prices(days=8, drift=None):
    """A 자산만 매일 +1%, 나머지는 제자리인 가격."""
    idx = pd.bdate_range("2026-11-20", periods=days)
    p = pd.DataFrame(100.0, index=idx, columns=c.TICKERS)
    p[c.TICKERS[0]] = 100 * 1.01 ** np.arange(days)
    return p


def _proposals(rows):
    out = []
    for day, w in rows:
        r = {"date": day, "mode": "online", "indicator_regime": "회복", "news_used": True, "news_regime": "회복",
             "news_n": 20, "news_growth": 0.2, "news_inflation": -0.1, "news_risk": 0.0}
        for k in ("current", "proposed", "indicator_only"):
            r |= {f"{k}_{t}": (w[i] if k == "proposed" else 10.0) for i, t in enumerate(c.TICKERS)}
        out.append(r)
    return pd.DataFrame(out)


ALL_IN = [100.0] + [0.0] * 9


def test_performance_executes_at_close_of_proposal_day():
    """11-24(화) 제안 → 11-24 종가 체결 → 11-25부터 수익 반영."""
    perf = PerformanceTracker().compute(_proposals([("2026-11-24", ALL_IN)]), _prices())
    v = perf["values"]
    assert v.index[0] == pd.Timestamp("2026-11-24") and perf["executed"] == 1
    assert v["뉴스+지표 제안"].iloc[1] == pytest.approx(1.01)       # 11-25 하루치
    assert v["동일비중"].iloc[1] == pytest.approx(1.001)
    assert perf["metrics"]["뉴스+지표 제안"]["거래일수"] == len(v) - 1


def test_performance_skips_proposals_without_a_close_yet():
    perf = PerformanceTracker().compute(_proposals([("2026-12-25", ALL_IN)]), _prices())
    assert perf["executed"] == 0 and perf["values"].empty


def test_weekend_proposal_trades_on_next_trading_day():
    perf = PerformanceTracker().compute(_proposals([("2026-11-28", ALL_IN)]), _prices())  # 토요일
    assert perf["values"].index[0] == pd.Timestamp("2026-11-30")


def test_pages_render_empty_and_filled_states():
    empty = pages.performance_page({"values": pd.DataFrame(), "metrics": {}, "executed": 0}, 1, "2026-11-25")
    assert "아직 보여 줄 성과가 없습니다" in empty and "lineChart(" not in empty.split("</nav>")[1].split("<script>")[0]
    perf = PerformanceTracker().compute(_proposals([("2026-11-24", ALL_IN)]), _prices())
    filled = pages.performance_page(perf, 1, "2026-11-24")
    assert 'lineChart("c",D' in filled and "기록이 " in filled and 'aria-current=page>성과 추적' in filled

    one = pages.history_page(_proposals([("2026-11-24", [10.0] * 10)]), {"2026-11-24"})
    assert 'href="days/2026-11-24.html"' in one and "내일부터" in one
    two = pages.history_page(_proposals([("2026-11-24", [10.0] * 10), ("2026-11-25", [10.0] * 10)]), set())
    assert "areaChart(" in two and "40.0" in two  # 주식 4종 합계


def test_add_nav_marks_active_page_and_prefixes_links():
    html_text = "<html><head><style>x{}</style></head><body><main>hi</main></body></html>"
    out = layout.add_nav(html_text, "history.html", "../")
    assert 'href="../index.html"' in out and 'href="../history.html" aria-current=page' in out and "sitefoot" in out
    with pytest.raises(ValueError):
        layout.add_nav("<body>no main</body>", "index.html")


def test_site_builder_assembles_pages_without_network(tmp_path, monkeypatch):
    live = tmp_path / "live"
    live.mkdir()
    monkeypatch.setattr(c, "LIVE_DIR", live)
    monkeypatch.setattr(c, "REPORT_DIR", tmp_path)
    page_html = "<html><head><style>x{}</style></head><body><main>p</main></body></html>"
    (live / "index.html").write_text(page_html, encoding="utf-8")
    (live / "2026-11-24.html").write_text(page_html, encoding="utf-8")
    _proposals([("2026-11-24", ALL_IN)]).to_csv(live / "proposals.csv", index=False)

    class FakePrices:
        def load(self, first_day, today):
            assert first_day == "2026-11-24"
            return _prices()

    warnings = SiteBuilder(tmp_path / "site", prices=FakePrices()).build(pd.Timestamp("2026-12-02"))
    assert warnings == ["백테스트 보고서 파일이 없어 건너뛰었습니다: backtest_report.html"]
    for name in ("index.html", "today.html", "history.html", "performance.html", "days/2026-11-24.html"):
        assert "sitenav" in (tmp_path / "site" / name).read_text(encoding="utf-8")
