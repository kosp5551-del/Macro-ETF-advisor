"""실행되지 않아 기록이 없는 날을 '그날 07:30 KST 에 실행했다면'으로 나중에 채운다.

uv run python scripts/backfill_day.py 2026-11-26 [2026-11-28 ...] [--app-db ../macro-etf-app/data/app.db]

당시 실행과 다른 점 (기록의 backfill 항목과 화면에 그대로 남긴다):
- 기사: 그날 RSS 를 다시 받을 수 없어, 워크스테이션 앱(macro-etf-app)이 모아 둔 기사 중
  그날 07:30 KST 이전 24시간 안의 것을 쓴다. 피드 목록이 매일 실행과 완전히 같지는 않다.
- 지표: 그날 날짜로 저장한 발표 당시 값(data/alfred/<지표>/<날짜>.csv)을 쓴다. 파일이 없으면 멈춘다.
- AI: 채점과 설명은 지금 실행한다. Claude 가 그 뒤에 일어난 일을 알고 있을 수 있다.
- 이미 기록이 있는 날은 건드리지 않는다. 기존 기록도 고치지 않는다 (같은 CSV 에 날짜순으로 한 줄 추가).
"""
import argparse
import hashlib
import sqlite3
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path
from zoneinfo import ZoneInfo

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from macro_etf import config as c  # noqa: E402
from macro_etf.news import feeds  # noqa: E402
from macro_etf.news.claude_cli import CliClient, claude_available  # noqa: E402
from macro_etf.news.daily import DailyPipeline  # noqa: E402
from macro_etf.news.store import ProposalStore  # noqa: E402

RUN_TIME = (7, 30)  # 예약 실행 시각 (KST)
SERIES = ("INDPRO", "PAYEMS", "UNRATE", "CPIAUCSL")


class StoredNewsFetcher:
    """앱이 모아 둔 기사(읽기 전용)를 매일 실행의 수집 결과와 같은 모양으로 돌려준다."""

    def __init__(self, db: Path) -> None:
        self.db = db

    def __call__(self, now: datetime, hours: int = c.NEWS_WINDOW_HOURS) -> tuple[list[dict], list[str]]:
        start = (now - timedelta(hours=hours)).astimezone(timezone.utc)
        end = now.astimezone(timezone.utc)
        con = sqlite3.connect(f"file:{self.db.as_posix()}?mode=ro", uri=True)
        try:
            rows = con.execute(
                "select source, url, title, excerpt, published_at from news_articles "
                "where published_at >= ? and published_at <= ?",
                (start.strftime("%Y-%m-%d %H:%M:%S"), end.strftime("%Y-%m-%d %H:%M:%S")),
            ).fetchall()
        finally:
            con.close()
        items = []
        for source, url, title, excerpt, published in rows:
            name = source.removeprefix("rss:")
            pub = datetime.fromisoformat(published).replace(tzinfo=timezone.utc)
            items.append({
                "id": hashlib.sha1(url.encode()).hexdigest()[:12],
                "source": name, "kind": "중앙은행" if name.startswith("Fed") else "뉴스",
                "title": feeds.clean(title), "summary": feeds.clean(excerpt, 300),
                "link": url, "published": pub.isoformat(),
            })
        usable = [x for x in items if feeds.has_usable_summary(x["title"], x["summary"])]
        print(f"앱에 저장된 기사 {len(items)}건 중 쓸 만한 요약이 있는 기사 {len(usable)}건", flush=True)
        return feeds.select(feeds.dedupe(usable), c.NEWS_MAX_ARTICLES), []


class BackfillStore(ProposalStore):
    """기록에 '나중에 채움'을 표시한다. 그날 페이지만 쓰고 최신 페이지(index.html)는 건드리지 않는다."""

    def __init__(self, note: dict) -> None:
        self.note = note

    def save_analysis(self, rec: dict) -> None:
        rec["mode"] = "backfill"
        rec["backfill"] = self.note | {"ai_mode": "online" if rec["scored"] else "offline"}
        rec["warnings"] = [self.note["summary"], *rec["warnings"]]
        super().save_analysis(rec)

    def save_page(self, html_text: str, day: str) -> None:
        self._write(c.LIVE_DIR / f"{day}.html", html_text)


def recorded_days() -> set[str]:
    import pandas as pd

    log = c.LIVE_DIR / "proposals.csv"
    return set(pd.read_csv(log, dtype={"date": str})["date"]) if log.exists() else set()


def main() -> int:
    ap = argparse.ArgumentParser(description="기록이 없는 날을 나중에 채운다")
    ap.add_argument("days", nargs="+")
    ap.add_argument("--app-db", type=Path, default=ROOT.parent / "macro-etf-app" / "data" / "app.db")
    args = ap.parse_args()
    if not claude_available():
        print("Claude Code 를 찾지 못해 채우지 않았습니다.")
        return 1
    done = recorded_days()
    for day in sorted(args.days):
        if day in done:
            print(f"{day}: 이미 기록이 있어 건너뜁니다.")
            continue
        missing = [s for s in SERIES if not (c.DATA_DIR / "alfred" / s / f"{day}.csv").exists()]
        if missing:
            print(f"{day}: 발표 당시 지표 파일이 없어 멈춥니다 ({', '.join(missing)}).")
            return 1
        now = datetime(*map(int, day.split("-")), *RUN_TIME, tzinfo=ZoneInfo(c.TIMEZONE))
        run_at = datetime.now(timezone.utc).astimezone(ZoneInfo(c.TIMEZONE))
        note = {
            "run_at": run_at.isoformat(timespec="minutes"),
            "assumed_time": now.isoformat(timespec="minutes"),
            "news_source": "macro-etf-app 에 저장된 기사 (그날 07:30 이전 24시간, 모든 출처)",
            "summary": (f"이 기록은 {run_at:%Y-%m-%d %H:%M} 에 나중에 채웠습니다. 그날 07:30 에 실행했다고 "
                        "가정했으며, AI 는 그 뒤의 일을 알고 있을 수 있습니다."),
        }
        print(f"==== {day} (가정한 실행 시각 {now:%H:%M}) ====", flush=True)
        rec = DailyPipeline(CliClient(), fetch=StoredNewsFetcher(args.app_db),
                            store=BackfillStore(note)).run(now)
        print(f"{day}: 관련 기사 {rec['signals']['n']}건, 지표 {rec['indicator']['regime']}, "
              f"뉴스 {rec['news_regime']['regime']}, AI {rec['backfill']['ai_mode']}", flush=True)
        done.add(day)
    return 0


if __name__ == "__main__":
    sys.exit(main())
