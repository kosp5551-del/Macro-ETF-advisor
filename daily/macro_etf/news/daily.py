"""하루 한 번 실행: uv run python -m macro_etf.news.daily [--offline]

DailyPipeline은 순서만 정한다. 실제 일은 각 담당이 한다.
  수집 feeds · 채점 ArticleScorer · 비중 계산 signals · 근거 작성 BriefingWriter ·
  인용 검증 CitationChecker · 출발 비중 PortfolioSource · 저장 ProposalStore · 화면 page · Claude 호출 CliClient
Claude Code가 없거나 호출이 모두 실패하거나 --offline이면 Claude 단계를 건너뛰고 경제지표만으로 계산한다.
"""
import argparse
import sys
from datetime import datetime
from zoneinfo import ZoneInfo

import pandas as pd

from .. import config as c
from ..run import context
from . import feeds, page, signals
from .briefing import BriefingWriter, CitationChecker
from .portfolio import PortfolioSource
from .claude_cli import CliClient, claude_available
from .scorer import ArticleScorer
from .store import ProposalStore


class DailyPipeline:
    def __init__(self, client=None, fetch=feeds.fetch_all, store: ProposalStore | None = None):
        self.fetch = fetch
        self.store = store or ProposalStore()
        self.scorer = ArticleScorer(client) if client else None
        self.writer = BriefingWriter(client) if client else None
        self.checker = CitationChecker()
        self.portfolio = PortfolioSource()

    def run(self, now: datetime | None = None) -> dict:
        now = now or datetime.now(ZoneInfo(c.TIMEZONE))
        day = now.strftime("%Y-%m-%d")
        usage, warnings = [], []

        articles, feed_errors = self._collect(now, day)
        ind = signals.indicator_regime(pd.Timestamp(day), context()["decisions"])
        print(f"경제지표 국면: {ind['regime']} (마지막 지표 {ind['last_obs']})", flush=True)

        scored = self._score(articles, usage, warnings)
        online = bool(scored)
        sig = signals.aggregate(scored)
        news = signals.news_regime(sig, ind)
        start = self.portfolio.load(day)
        prop = signals.propose(start.current, ind, news, start.indicator_base)
        pct = {k: [round(float(v) * 100, 2) for v in prop[k]]
               for k in ("current", "target", "proposed", "indicator_only")}

        briefing = self._explain(day, ind, sig, news, pct, articles, scored, usage, warnings) if online else None

        rec = {
            "date": day, "time": now.strftime("%H:%M %Z"), "mode": "online" if online else "offline",
            "model": c.NEWS_MODEL, "articles": articles, "scored": scored, "signals": sig,
            "indicator": ind, "news_regime": news, "weights": pct, "over_cap": prop["over_cap"],
            "portfolio_source": start.source, "portfolio_detail": start.detail, "briefing": briefing, "warnings": warnings,
            "feed_errors": feed_errors, "usage": usage,
        }
        self.store.save_analysis(rec)
        self.store.append_log(rec)
        self.store.save_page(page.render(rec), day)
        return rec

    def _collect(self, now: datetime, day: str) -> tuple[list[dict], list[str]]:
        articles, feed_errors = self.fetch(now)
        for i, a in enumerate(articles, 1):
            a["sid"] = f"A{i:03d}"
        self.store.save_raw(articles, day)
        print(f"기사 {len(articles)}건 수집 (실패 피드 {len(feed_errors)}개)", flush=True)
        return articles, feed_errors

    def _score(self, articles: list[dict], usage: list, warnings: list) -> list[dict]:
        if self.scorer is None:
            warnings.append("Claude 분석을 실행하지 않았습니다 (--offline이거나 Claude Code를 찾지 못함).")
            return []
        scored, w = self.scorer.score(articles, usage)
        warnings += w
        print(f"관련 기사 {len(scored)}건 채점", flush=True)
        return scored

    def _explain(self, day, ind, sig, news, pct, articles, scored, usage, warnings) -> dict | None:
        facts = {
            "날짜": day,
            "경제지표_국면": {k: ind[k] for k in ("regime", "growth_up", "inflation_up", "last_obs")},
            "뉴스_신호": {k: round(sig[k], 3) for k in ("growth", "inflation", "risk")} | {"관련기사수": sig["n"]},
            "뉴스_국면": {k: news[k] for k in ("used", "regime", "growth_up", "inflation_up")}
            | {"성장_판단근거": news["growth_from"], "물가_판단근거": news["inflation_from"]},
            "비중표": [
                {"ticker": t, "이름": c.UNIVERSE[t][0], "현재%": pct["current"][i], "목표%": pct["target"][i],
                 "제안%": pct["proposed"][i], "변화%p": round(pct["proposed"][i] - pct["current"][i], 2)}
                for i, t in enumerate(c.TICKERS)
            ],
            "규칙": f"목표 = 지표 국면 목표 x {1 - c.NEWS_WEIGHT} + 뉴스 국면 목표 x {c.NEWS_WEIGHT}, "
                    f"하루에 자산당 최대 ±{c.LIVE_MAX_STEP * 100:.0f}%p 이동",
        }
        try:
            draft = self.writer.write(facts, scored, usage)
        except RuntimeError as e:
            warnings.append(f"근거 설명 생성 실패: {e}")
            return None
        briefing, w = self.checker.check(draft, {a["sid"] for a in articles})
        warnings += w
        return briefing


def main() -> int:
    ap = argparse.ArgumentParser(description="오늘의 ETF 비중 조정 제안")
    ap.add_argument("--offline", action="store_true", help="Claude를 호출하지 않고 경제지표만으로 계산")
    args = ap.parse_args()
    client = CliClient() if not args.offline and claude_available() else None
    rec = DailyPipeline(client).run()
    for w in rec["warnings"]:
        print("경고:", w)
    if rec["usage"]:
        tin = sum(u["input_tokens"] for u in rec["usage"])
        tout = sum(u["output_tokens"] for u in rec["usage"])
        print(f"Claude 호출 {len(rec['usage'])}회, 입력 {tin:,} / 출력 {tout:,} 토큰")
    print(f"페이지: {c.LIVE_DIR / 'index.html'}")
    try:  # 사이트 조립이 실패해도 오늘의 기록은 이미 저장돼 있다
        from ..site.builder import SITE_DIR, SiteBuilder
        for w in SiteBuilder().build():
            print("경고:", w)
        print(f"사이트: {SITE_DIR / 'index.html'}")
    except Exception as e:  # noqa: BLE001
        print(f"경고: 사이트를 만들지 못했습니다 ({type(e).__name__}: {e})")
    return 0


if __name__ == "__main__":
    sys.exit(main())
