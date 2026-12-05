"""기록 저장만 담당한다: 수집 기사, 분석 결과, 제안 기록(CSV), 페이지 파일."""
import json

import pandas as pd

from .. import config as c


class ProposalStore:
    def save_raw(self, articles: list[dict], day: str) -> None:
        self._write(c.NEWS_DIR / "raw" / f"{day}.json", json.dumps(articles, ensure_ascii=False, indent=1))

    def save_analysis(self, rec: dict) -> None:
        self._write(c.NEWS_DIR / "analysis" / f"{rec['date']}.json",
                    json.dumps(rec, ensure_ascii=False, indent=1, default=str))

    def append_log(self, rec: dict) -> None:
        """앞으로의 성과 검증용 기록: 날짜당 한 줄 (같은 날 다시 실행하면 덮어쓴다)."""
        day = rec["date"]
        row = {"date": day, "mode": rec["mode"], "indicator_regime": rec["indicator"]["regime"],
               "news_used": rec["news_regime"]["used"], "news_regime": rec["news_regime"]["regime"],
               "news_n": rec["signals"]["n"], "news_growth": round(rec["signals"]["growth"], 4),
               "news_inflation": round(rec["signals"]["inflation"], 4), "news_risk": round(rec["signals"]["risk"], 4)}
        for k in ("current", "proposed", "indicator_only"):
            row |= {f"{k}_{t}": v for t, v in zip(c.TICKERS, rec["weights"][k])}
        log = c.LIVE_DIR / "proposals.csv"
        c.LIVE_DIR.mkdir(parents=True, exist_ok=True)
        df = pd.read_csv(log, dtype={"date": str}) if log.exists() else pd.DataFrame()
        if not df.empty:
            df = df[df["date"] != day]
        pd.concat([df, pd.DataFrame([row])], ignore_index=True).sort_values("date").to_csv(log, index=False)

    def save_page(self, html_text: str, day: str) -> None:
        self._write(c.LIVE_DIR / f"{day}.html", html_text)
        self._write(c.LIVE_DIR / "index.html", html_text)

    @staticmethod
    def _write(path, text: str) -> None:
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")
