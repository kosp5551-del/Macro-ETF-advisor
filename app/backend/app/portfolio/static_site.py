"""GitHub 웹 페이지(서버 없음)에 올릴 JSON 을 만든다.

웹 페이지는 Claude 를 부를 수 없다. 그래서 데모는 이미 기록된 AI 점수를 불러오고,
비중 규칙만 브라우저에서 다시 계산한다. 같은 규칙인지 확인하려고, 내보낼 때 이 파이썬
규칙으로 기록을 다시 계산해 저장된 값과 다르면 아무것도 쓰지 않고 멈춘다.

넣지 않는 것: 가격·지표 원자료, 기사 요약 원문, 기록이 없는 날의 AI 판단.
넣는 것: 날짜별 국면·제안 화면, 백테스트 결과, 기사 제목·링크와 AI 점수.

실행: uv run python -m app.portfolio.static_site --out <폴더>
"""

import argparse
import json
from dataclasses import dataclass
from datetime import date, timedelta
from pathlib import Path
from typing import Any

import numpy as np
from pydantic import BaseModel

from app.portfolio import rules, signals
from app.portfolio.demo_cases import CASES
from app.portfolio.regime import QUADRANT
from app.portfolio.service import PortfolioService, RecordNotFound, seoul_today
from app.portfolio.strategies import step_toward

FIRST_RUN = Path(__file__).resolve().parents[3] / "docs/verification/demo_first_run_2026-12-01.json"
TOLERANCE = 0.006  # %p. 기록은 소수 둘째 자리까지 반올림돼 있다

# 하루 한도는 Macro-ETF 커밋 7d438b3 (2026-11-25 00:40 KST) 에서 5%p → 1%p 로 줄었다.
# 2026-11-25 기록만 줄이기 전 한도로 계산됐다 (rules.py 변경 이력).
STEP_BEFORE_CHANGE = {"2026-11-25": 0.05}
SAFE_LINK = ("http://", "https://")


class StaticArticle(BaseModel):
    title: str
    link: str = ""
    source: str = ""
    relevant: bool
    growth: int = 0
    inflation: int = 0
    risk: int = 0


class StaticBaseline(BaseModel):
    label: str
    indicator_regime: str
    growth_up: bool
    inflation_up: bool
    indicator_date: str
    weights: list[float]  # %, rules.TICKERS 순서


class StaticScenario(BaseModel):
    """브라우저에서 다시 계산할 입력 하나와, 그때 파이썬이 낸 결과."""

    id: str
    kind: str  # case | day
    name: str
    note: str
    model: str
    recorded_at: str
    max_step: float
    articles: list[StaticArticle]
    baseline: StaticBaseline
    expected: dict[str, list[float]]  # target·proposed·indicator_only (%)


class StaticRules(BaseModel):
    tickers: list[str]
    names: list[str]
    asset_classes: list[str]
    targets: dict[str, list[float]]
    min_articles: int
    threshold: float
    news_weight: float


class StaticDemo(BaseModel):
    rules: StaticRules
    cases: list[dict[str, Any]]
    scenarios: list[StaticScenario]


class MismatchError(RuntimeError):
    """브라우저용 규칙의 입력으로 다시 계산한 값이 기록과 다르다."""


@dataclass(frozen=True)
class _Score:
    growth: int
    inflation: int
    risk: int


class ScenarioBuilder:
    """기록된 AI 점수와 출발점을 시나리오로 만들고, 파이썬 규칙으로 기록과 맞는지 확인한다."""

    def from_day(self, day: str, rec: dict[str, Any]) -> StaticScenario:
        w = rec["weights"]
        ind = rec["indicator"]
        articles = [
            StaticArticle(
                title=a["title"],
                link=a["link"]
                if str(a.get("link", "")).startswith(("http://", "https://"))
                else "",
                source=a.get("source", ""),
                relevant=True,
                growth=a["growth"],
                inflation=a["inflation"],
                risk=a["risk"],
            )
            for a in rec["scored"]
        ]
        base = StaticBaseline(
            label=f"{day} 기록의 출발 비중",
            indicator_regime=ind["regime"],
            growth_up=ind["growth_up"],
            inflation_up=ind["inflation_up"],
            indicator_date=day,
            weights=[float(x) for x in w["current"]],
        )
        step = STEP_BEFORE_CHANGE.get(day, rules.LIVE_MAX_STEP)
        note = "매일 실행에서 Claude가 채점한 실제 기사입니다. 관련 있다고 본 기사만 넣었습니다."
        if day in STEP_BEFORE_CHANGE:
            note += (
                f" 이날은 하루 한도를 줄이기 전이라 자산당 {step * 100:.0f}%p 한도로 계산했습니다."
            )
        expected = {k: [float(x) for x in w[k]] for k in ("target", "proposed", "indicator_only")}
        return self._checked(
            StaticScenario(
                id=f"day-{day}",
                kind="day",
                name=f"{day} 매일 실행",
                note=note,
                model=rec.get("model", ""),
                recorded_at=f"{day} {rec.get('time', '')}".strip(),
                max_step=step,
                articles=articles,
                baseline=base,
                expected=expected,
            )
        )

    def from_case(self, run: dict[str, Any]) -> StaticScenario:
        result = run["result"]
        case = next(c for c in CASES if c.id == run["case"])
        up = {v: k for k, v in QUADRANT.items()}[result["indicator_regime"]]
        articles = [
            StaticArticle(
                title=a["title"],
                relevant=a["relevant"],
                growth=a["growth"] or 0,
                inflation=a["inflation"] or 0,
                risk=a["risk"] or 0,
            )
            for a in result["articles"]
        ]
        base = StaticBaseline(
            label=result["start_label"],
            indicator_regime=result["indicator_regime"],
            growth_up=up[0],
            inflation_up=up[1],
            indicator_date=result["indicator_date"],
            weights=[e["current"] for e in result["etfs"]],
        )
        expected = {
            k: [float(e[k]) for e in result["etfs"]]
            for k in ("target", "proposed", "indicator_only")
        }
        return self._checked(
            StaticScenario(
                id=f"case-{case.id}",
                kind="case",
                name=f"가상 예시: {case.name}",
                note=f"지어낸 기사입니다. {case.purpose}",
                model=result["model"],
                recorded_at=run["at"],
                max_step=rules.LIVE_MAX_STEP,
                articles=articles,
                baseline=base,
                expected=expected,
            )
        )

    @staticmethod
    def compute(s: StaticScenario) -> dict[str, np.ndarray]:
        """시나리오를 파이썬 규칙으로 계산한다 (%). 브라우저 계산과 같은 순서다."""
        scored = [_Score(a.growth, a.inflation, a.risk) for a in s.articles if a.relevant]
        b = s.baseline
        indicator = signals.IndicatorState(b.indicator_regime, b.growth_up, b.inflation_up)
        news = signals.news_state(signals.aggregate(scored), indicator)
        current = np.array(b.weights, dtype=float)
        current = current / current.sum()
        by_indicator = np.array(rules.REGIME_TARGETS[indicator.regime], dtype=float) / 100
        by_news = np.array(rules.REGIME_TARGETS[news.regime], dtype=float) / 100
        weight = rules.NEWS_WEIGHT if news.used else 0.0
        target = (1 - weight) * by_indicator + weight * by_news
        return {
            "target": target * 100,
            "proposed": step_toward(current, target, s.max_step) * 100,
            "indicator_only": step_toward(current, by_indicator, s.max_step) * 100,
        }

    def _checked(self, s: StaticScenario) -> StaticScenario:
        got = self.compute(s)
        for key, values in s.expected.items():
            gap = float(np.abs(got[key] - np.array(values)).max())
            if gap > TOLERANCE:
                raise MismatchError(f"{s.id} {key}: 기록과 {gap:.4f}%p 다릅니다.")
        return s


class StaticSiteExporter:
    """화면이 읽을 JSON 을 폴더에 쓴다. 파일 이름은 프런트엔드의 api.ts 와 맞춘다."""

    def __init__(
        self,
        service: PortfolioService | None = None,
        builder: ScenarioBuilder | None = None,
        first_run: Path = FIRST_RUN,
    ) -> None:
        self.service = service or PortfolioService()
        self.builder = builder or ScenarioBuilder()
        self.first_run = first_run

    def export(self, out: Path, today: date) -> list[str]:
        """모든 파일을 먼저 만든 뒤에 쓴다. 중간에 실패하면 아무것도 쓰지 않는다."""
        files: dict[str, Any] = {}
        days = self.service.days()
        files["days.json"] = days.model_dump() | {"today": today.isoformat()}
        files["backtest.json"] = self.service.backtest()
        files["regime/latest.json"] = self.service.regime()
        files["proposal/latest.json"] = self.service.proposal()
        day = date.fromisoformat(days.first)
        while day <= today:
            files[f"regime/{day}.json"] = self.service.regime(day)
            files[f"proposal/{day}.json"] = self.service.proposal(day)
            day += timedelta(days=1)
        files["demo.json"] = self.demo(days.recorded)

        out.mkdir(parents=True, exist_ok=True)
        for name, value in files.items():
            path = out / name
            path.parent.mkdir(parents=True, exist_ok=True)
            data = value.model_dump() if isinstance(value, BaseModel) else value
            path.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
        return sorted(files)

    def demo(self, recorded: list[str]) -> StaticDemo:
        scenarios = []
        for day in reversed(recorded):
            rec = self.service.records.analysis(day)
            if rec and rec.get("scored"):
                scenarios.append(self.builder.from_day(day, rec))
        if self.first_run.exists():
            runs = json.loads(self.first_run.read_text(encoding="utf-8"))
            scenarios += [self.builder.from_case(run) for run in runs]
        return StaticDemo(
            rules=StaticRules(
                tickers=rules.TICKERS,
                names=[v[0] for v in rules.UNIVERSE.values()],
                asset_classes=[v[1] for v in rules.UNIVERSE.values()],
                targets={k: [float(x) for x in v] for k, v in rules.REGIME_TARGETS.items()},
                min_articles=rules.NEWS_MIN_ARTICLES,
                threshold=rules.NEWS_THRESHOLD,
                news_weight=rules.NEWS_WEIGHT,
            ),
            cases=[
                {
                    "id": c.id,
                    "name": c.name,
                    "purpose": c.purpose,
                    "titles": list(c.titles),
                    # 실행 전에 정한 기대 결과. 화면에서 점수를 바꿔도 같은 기준으로 비교한다
                    "news_used": c.news_used,
                    "growth_up": c.growth_up,
                    "inflation_up": c.inflation_up,
                    "ignored": c.ignored,
                }
                for c in CASES
            ],
            scenarios=scenarios,
        )


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--today", type=date.fromisoformat, default=None)
    args = parser.parse_args()
    try:
        names = StaticSiteExporter().export(args.out, args.today or seoul_today())
    except (RecordNotFound, MismatchError) as exc:
        raise SystemExit(f"만들지 않았습니다: {exc}") from exc
    print(f"{len(names)}개 파일을 {args.out} 에 썼습니다.")


if __name__ == "__main__":
    main()
