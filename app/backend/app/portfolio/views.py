"""계산 결과와 기록을 화면용 모델로 바꾼다. 순수 로직."""

from typing import Any

import pandas as pd

from app.portfolio import regime as regime_rules
from app.portfolio import rules
from app.portfolio.analysis import BacktestOutput
from app.portfolio.daily import DailyIndicator
from app.portfolio.schemas import (
    BacktestView,
    Citation,
    CurrentRegime,
    CurveSeries,
    EtfProposal,
    IndicatorVote,
    Issue,
    MetricRow,
    PeriodTable,
    ProposalView,
    RecordRow,
    RegimePoint,
    RegimeTarget,
    RegimeView,
)


class BacktestPresenter:
    """백테스트 결과를 화면용으로 바꾼다."""

    def backtest(self, out: BacktestOutput, holdout: pd.DataFrame) -> BacktestView:
        last_day = out.curve.index[-1]
        first, last = f"{out.curve.index[0]:%Y-%m-%d}", f"{last_day:%Y-%m-%d}"
        before_split = pd.Timestamp(rules.SPLIT_DATE) - pd.Timedelta(days=1)
        spans = {
            "전체": (first, last),
            "설계 기간": (first, f"{before_split:%Y-%m-%d}"),
            "검증 기간": (rules.SPLIT_DATE, last),
        }
        weekly = out.curve.resample("W-FRI").last().dropna()  # 화면에는 주별 값이면 충분하다
        days = [f"{min(d, last_day):%Y-%m-%d}" for d in weekly.index]
        return BacktestView(
            periods=[self._table(n, *spans[n], t) for n, t in out.metrics.items()],
            holdout=self._table("추가 검증", rules.HOLDOUT_START, rules.HOLDOUT_END, holdout),
            curve=[
                CurveSeries(
                    name=name,
                    points=[
                        (day, round(float(v), 4)) for day, v in zip(days, weekly[name], strict=True)
                    ],
                )
                for name in weekly.columns
            ],
            split_date=rules.SPLIT_DATE,
            cost_rate=rules.COST_RATE,
        )

    @staticmethod
    def _table(name: str, start: str, end: str, table: pd.DataFrame) -> PeriodTable:
        rows = [
            MetricRow(
                strategy=str(strategy),
                annual_return=r["연수익률"],
                volatility=r["변동성"],
                sharpe=r["샤프지수"],
                max_drawdown=r["최대낙폭"],
                annual_turnover=r["연회전율"],
            )
            for strategy, r in table.iterrows()
        ]
        return PeriodTable(name=name, start=start, end=end, rows=rows)


class CitationLinker:
    """기사 번호를 제목·출처·링크로 바꾼다. 없는 번호와 http(s) 가 아닌 링크는 뺀다."""

    def __init__(self, articles: list[dict[str, Any]]) -> None:
        self._by_id = {a["sid"]: a for a in articles if a.get("sid")}

    def link(self, ids: list[str]) -> list[Citation]:
        found = (self._by_id[i] for i in ids if i in self._by_id)
        return [
            Citation(title=a["title"], source=a["source"], link=a["link"])
            for a in found
            if str(a["link"]).startswith(("https://", "http://"))
        ]


class RegimePresenter:
    """국면 이력과 최근 국면을 화면용으로 바꾼다."""

    def regime(self, history: pd.DataFrame, day: str, current: CurrentRegime | None) -> RegimeView:
        return RegimeView(
            day=day,
            current=current,
            history=[
                RegimePoint(date=f"{d:%Y-%m-%d}", regime=r["regime"], signal=r["signal"])
                for d, r in history.iterrows()
            ],
            tickers=rules.TICKERS,
            targets=[
                RegimeTarget(regime=name, weights=weights)
                for name, weights in rules.REGIME_TARGETS.items()
            ],
        )

    @staticmethod
    def calculated(day: str, indicator: DailyIndicator) -> CurrentRegime:
        """일일 실행이 없던 날. 뉴스로 판단한 값은 만들지 않는다."""
        return CurrentRegime(
            date=day,
            recorded=False,
            indicator_regime=indicator.state.regime,
            news_regime="",
            news_used=False,
            growth_from="",
            inflation_from="",
            news_count=0,
            news_growth=0.0,
            news_inflation=0.0,
            news_risk=0.0,
            last_observation=indicator.last_observation,
            votes=[
                IndicatorVote(name=n, direction=d, vote=indicator.votes[n])
                for n, d in indicator.directions.items()
            ],
            comment="",
        )

    @staticmethod
    def recorded(row: pd.Series, rec: dict[str, Any]) -> CurrentRegime:
        indicator, news = rec.get("indicator", {}), rec.get("news_regime", {})
        directions, votes = indicator.get("directions", {}), indicator.get("votes", {})
        return CurrentRegime(
            date=row["date"],
            recorded=True,
            indicator_regime=row["indicator_regime"],
            news_regime=row["news_regime"],
            news_used=bool(row["news_used"]),
            growth_from=news.get("growth_from", ""),
            inflation_from=news.get("inflation_from", ""),
            news_count=int(row["news_n"]),
            news_growth=row["news_growth"],
            news_inflation=row["news_inflation"],
            news_risk=row["news_risk"],
            last_observation=indicator.get("last_obs", ""),
            votes=[
                IndicatorVote(name=n, direction=directions[n], vote=votes[n])
                for n in regime_rules.INDICATORS
                if n in directions and n in votes
            ],
            comment=(rec.get("briefing") or {}).get("regime_comment", ""),
            backfill=(rec.get("backfill") or {}).get("summary", ""),
        )


class ProposalPresenter:
    """제안 기록을 화면용으로 바꾼다. 숫자는 기록에 있는 그대로 쓴다."""

    def proposal(
        self, log: pd.DataFrame, row: pd.Series, rec: dict[str, Any] | None
    ) -> ProposalView:
        warnings = list(rec.get("warnings", [])) if rec else []
        if rec is None:
            warnings.append("이 날짜의 분석 원본이 없어 근거와 기사를 표시하지 못합니다.")
        rec = rec or {}
        briefing = rec.get("briefing") or {}
        linker = CitationLinker(rec.get("articles", []))
        return ProposalView(
            date=row["date"],
            recorded=True,
            held_from="",
            time=rec.get("time", ""),
            mode=row["mode"],
            headline=briefing.get("headline", ""),
            counter_scenario=briefing.get("counter_scenario", ""),
            etfs=self._etfs(row, rec, briefing.get("etf_notes", {}), linker),
            issues=[
                Issue(
                    title=i["title"],
                    explanation=i["explanation"],
                    citations=linker.link(i["article_ids"]),
                )
                for i in briefing.get("key_issues", [])
            ],
            warnings=warnings,
            records=[self._record(r) for _, r in log.iloc[::-1].iterrows()],
            max_step=rules.LIVE_MAX_STEP * 100,
            news_weight=rules.NEWS_WEIGHT,
        )

    def held(self, log: pd.DataFrame, row: pd.Series, day: str) -> ProposalView:
        """기록이 없는 날: 제안을 만들지 않고 직전 제안 비중을 유지한 것으로 보여준다."""
        held = row.copy()
        for ticker in rules.TICKERS:
            held[f"current_{ticker}"] = row[f"proposed_{ticker}"]
        return ProposalView(
            date=day,
            recorded=False,
            held_from=row["date"],
            time="",
            mode="none",
            headline="",
            counter_scenario="",
            etfs=self._etfs(held, {}, {}, CitationLinker([])),
            issues=[],
            warnings=[],
            records=[self._record(r) for _, r in log.iloc[::-1].iterrows()],
            max_step=rules.LIVE_MAX_STEP * 100,
            news_weight=rules.NEWS_WEIGHT,
        )

    @staticmethod
    def _etfs(
        row: pd.Series, rec: dict[str, Any], notes: dict[str, Any], linker: CitationLinker
    ) -> list[EtfProposal]:
        targets = rec.get("weights", {}).get("target")
        out = []
        for i, (ticker, (name, asset_class, _)) in enumerate(rules.UNIVERSE.items()):
            note = notes.get(ticker, {})
            out.append(
                EtfProposal(
                    ticker=ticker,
                    name=name,
                    asset_class=asset_class,
                    current=row[f"current_{ticker}"],
                    target=targets[i] if targets else None,
                    proposed=row[f"proposed_{ticker}"],
                    indicator_only=row[f"indicator_only_{ticker}"],
                    note=note.get("note", ""),
                    citations=linker.link(note.get("article_ids", [])),
                )
            )
        return out

    @staticmethod
    def _record(row: pd.Series) -> RecordRow:
        def gap(a: str, b: str) -> float:
            diffs = (abs(row[f"{a}_{t}"] - row[f"{b}_{t}"]) for t in rules.TICKERS)
            return round(float(max(diffs)), 2)

        return RecordRow(
            date=row["date"],
            mode=row["mode"],
            indicator_regime=row["indicator_regime"],
            news_regime=row["news_regime"],
            news_count=int(row["news_n"]),
            max_change=gap("proposed", "current"),
            news_effect=gap("proposed", "indicator_only"),
        )
