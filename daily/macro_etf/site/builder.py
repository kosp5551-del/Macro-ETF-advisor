"""사이트 조립만 맡는다: uv run python -m macro_etf.site.builder

이미 만들어진 결과물(오늘의 제안 페이지, 일별 페이지, 백테스트 보고서, 제안 기록)을 모아
공통 메뉴를 붙이고 site/ 폴더에 정리한다. 분석이나 계산을 새로 하지 않는다
(성과 추적만 최신 가격이 필요해 PerformanceTracker에 맡긴다).
"""
import sys
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

import pandas as pd

from .. import config as c
from . import layout, pages
from .performance import LivePrices, PerformanceTracker

SITE_DIR = c.ROOT / "site"


class SiteBuilder:
    def __init__(self, out_dir: Path = SITE_DIR, prices: LivePrices | None = None,
                 tracker: PerformanceTracker | None = None):
        self.out = out_dir
        self.prices = prices or LivePrices()
        self.tracker = tracker or PerformanceTracker()

    def build(self, today: pd.Timestamp | None = None) -> list[str]:
        """사이트를 만들고, 빠진 재료가 있으면 그 내용을 경고 목록으로 돌려준다."""
        today = today or pd.Timestamp(datetime.now(ZoneInfo(c.TIMEZONE)).date())
        warnings = []
        (self.out / "days").mkdir(parents=True, exist_ok=True)
        proposals = self._proposals()

        day_pages = self._copy_days()
        self._write("index.html", pages.home_page(proposals))
        self._copy_with_nav(c.LIVE_DIR / "index.html", "today.html", "today.html", warnings, "오늘의 제안")
        self._copy_with_nav(c.REPORT_DIR / "backtest_report.html", "backtest.html", "backtest.html", warnings,
                            "백테스트 보고서")
        self._write("history.html", pages.history_page(proposals, day_pages))

        perf = {"values": pd.DataFrame(), "metrics": {}, "executed": 0}
        first = None if proposals.empty else str(proposals["date"].min())
        if first:
            try:
                perf = self.tracker.compute(proposals, self.prices.load(first, today))
            except Exception as e:  # noqa: BLE001 - 가격을 못 받아도 나머지 페이지는 만든다
                warnings.append(f"성과 계산 실패: {type(e).__name__}: {e}")
        self._write("performance.html", pages.performance_page(perf, len(proposals), first))
        return warnings

    @staticmethod
    def _proposals() -> pd.DataFrame:
        log = c.LIVE_DIR / "proposals.csv"
        return pd.read_csv(log, dtype={"date": str}) if log.exists() else pd.DataFrame()

    def _copy_days(self) -> set[str]:
        done = set()
        for f in sorted(c.LIVE_DIR.glob("20??-??-??.html")):
            self._write(f"days/{f.name}", layout.add_nav(f.read_text(encoding="utf-8"), "history.html", "../"))
            done.add(f.stem)
        return done

    def _copy_with_nav(self, src: Path, name: str, active: str, warnings: list, label: str) -> None:
        if not src.exists():
            warnings.append(f"{label} 파일이 없어 건너뛰었습니다: {src.name}")
            return
        self._write(name, layout.add_nav(src.read_text(encoding="utf-8"), active))

    def _write(self, name: str, text: str) -> None:
        (self.out / name).write_text(text, encoding="utf-8")


def main() -> int:
    for w in SiteBuilder().build():
        print("경고:", w)
    print(f"사이트: {SITE_DIR / 'index.html'}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
