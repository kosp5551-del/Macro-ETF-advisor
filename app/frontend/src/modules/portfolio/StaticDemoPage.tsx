import { useMemo, useState } from "react";

import { fetchStaticDemo } from "./api";
import DemoResultView from "./DemoResultView";
import { checkCase, maxGap, planWeights, type ScoredArticle } from "./liveRules";
import "./portfolio.css";
import type { DemoResult, StaticDemo, StaticScenario } from "./types";
import { useLoad } from "./useLoad";

type Start = "recorded" | "equal";
const SCORES = [-2, -1, 0, 1, 2];
const pct = (w: number) => Math.round(w * 10000) / 100;

/** 서버 없이 쓰는 데모: 기록된 AI 점수를 불러와 비중 규칙만 브라우저에서 다시 계산한다. */
export default function StaticDemoPage() {
  const { data, failed } = useLoad(fetchStaticDemo, undefined);
  if (failed) return <p className="bad">데모 자료를 불러오지 못했습니다.</p>;
  if (!data) return <p className="note">불러오는 중</p>;
  return <Demo demo={data} />;
}

function Demo({ demo }: { demo: StaticDemo }) {
  const [id, setId] = useState(demo.scenarios[0]?.id ?? "");
  const scenario = demo.scenarios.find((s) => s.id === id) ?? demo.scenarios[0];
  const [edits, setEdits] = useState<Record<string, ScoredArticle[]>>({});
  const [start, setStart] = useState<Start>("recorded");
  if (!scenario) return <p className="note">기록된 데모 자료가 없습니다.</p>;
  const articles: ScoredArticle[] = edits[scenario.id] ?? scenario.articles;
  const edited = edits[scenario.id] !== undefined;

  const change = (index: number, patch: Partial<ScoredArticle>) =>
    setEdits((prev) => ({
      ...prev,
      [scenario.id]: articles.map((a, i) => (i === index ? { ...a, ...patch } : a)),
    }));

  return (
    <div className="pf">
      <p className="pf-warning">
        이 페이지는 GitHub에 올린 정적 페이지라서 Claude를 실행할 수 없습니다. AI 점수는 기록된 값을
        불러오고, 비중 규칙만 지금 브라우저에서 계산합니다. 새 기사를 AI로 채점하는 라이브 데모는
        PC에서 앱을 실행해야 합니다 (README 참고).
      </p>
      <section className="pf-panel">
        <h2>기록 고르기</h2>
        <div className="pf-buttons">
          <label>
            입력{" "}
            <select value={scenario.id} onChange={(e) => setId(e.target.value)}>
              <optgroup label="매일 실행 (실제 뉴스)">
                {demo.scenarios
                  .filter((s) => s.kind === "day")
                  .map((s) => (
                    <option key={s.id} value={s.id}>
                      {s.name} · 기사 {s.articles.length}건
                    </option>
                  ))}
              </optgroup>
              <optgroup label="가상 예시 (지어낸 기사)">
                {demo.scenarios
                  .filter((s) => s.kind === "case")
                  .map((s) => (
                    <option key={s.id} value={s.id}>
                      {s.name}
                    </option>
                  ))}
              </optgroup>
            </select>
          </label>
          <label>
            출발 비중{" "}
            <select value={start} onChange={(e) => setStart(e.target.value as Start)}>
              <option value="recorded">기록 당시 비중</option>
              <option value="equal">동일비중 (각 10%)</option>
            </select>
          </label>
          <button
            disabled={!edited}
            onClick={() =>
              setEdits((prev) => {
                const next = { ...prev };
                delete next[scenario.id];
                return next;
              })
            }
          >
            기록된 점수로 되돌리기
          </button>
        </div>
        <p className="note">
          {scenario.note} 채점: Claude({scenario.model || "모델 기록 없음"}), {scenario.recorded_at}
        </p>
      </section>
      <ScoreEditor articles={articles} scenario={scenario} onChange={change} />
      <Result demo={demo} scenario={scenario} articles={articles} start={start} edited={edited} />
    </div>
  );
}

function Result(props: {
  demo: StaticDemo;
  scenario: StaticScenario;
  articles: ScoredArticle[];
  start: Start;
  edited: boolean;
}) {
  const { demo, scenario, articles, start, edited } = props;
  const base = scenario.baseline;
  const startWeights = start === "equal" ? demo.rules.tickers.map(() => 10) : base.weights;
  const indicator = {
    regime: base.indicator_regime,
    growthUp: base.growth_up,
    inflationUp: base.inflation_up,
  };
  const plan = useMemo(
    () => planWeights(demo.rules, articles, indicator, startWeights, scenario.max_step),
    // eslint-disable-next-line react-hooks/exhaustive-deps
    [demo, articles, scenario, start],
  );
  const total = startWeights.reduce((a, b) => a + b, 0);
  const caseInfo = demo.cases.find((c) => `case-${c.id}` === scenario.id);
  const n = plan.news;
  const result: DemoResult = {
    model: scenario.model,
    seconds: 0,
    warnings: [],
    articles: [],
    relevant_count: n.count,
    news_used: n.used,
    axes: [
      {
        name: "성장",
        score: n.growth,
        up: n.growthUp,
        decided_by: n.growthFrom,
      },
      {
        name: "물가",
        score: n.inflation,
        up: n.inflationUp,
        decided_by: n.inflationFrom,
      },
    ],
    risk_score: n.risk,
    indicator_regime: base.indicator_regime,
    indicator_date: base.indicator_date,
    news_regime: n.regime,
    start_label: start === "equal" ? "동일비중 (각 10%)" : base.label,
    etfs: demo.rules.tickers.map((ticker, i) => ({
      ticker,
      name: demo.rules.names[i],
      asset_class: demo.rules.asset_classes[i],
      current: pct(startWeights[i] / total),
      target: pct(plan.target[i]),
      proposed: pct(plan.proposed[i]),
      indicator_only: pct(plan.indicatorOnly[i]),
      note: "",
      citations: [],
    })),
    news_effect: pct(maxGap(plan.proposed, plan.indicatorOnly)),
    case_name: caseInfo?.name ?? null,
    checks: caseInfo ? checkCase(caseInfo, n, articles) : [],
  };
  const setup = {
    cases: [],
    max_titles: 0,
    min_articles: demo.rules.min_articles,
    threshold: demo.rules.threshold,
  };
  const gap = Math.max(
    maxGap(
      plan.proposed.map((w) => w * 100),
      scenario.expected.proposed,
    ),
    maxGap(
      plan.indicatorOnly.map((w) => w * 100),
      scenario.expected.indicator_only,
    ),
    maxGap(
      plan.target.map((w) => w * 100),
      scenario.expected.target,
    ),
  );
  const comparable = !edited && start === "recorded";
  return (
    <>
      {comparable ? (
        <p className={gap < 0.006 ? "good" : "bad"} role="status">
          {gap < 0.006 ? "✓" : "✕"} 브라우저 계산과 기록된 결과(파이썬 규칙)의 최대 차이:{" "}
          {gap.toFixed(4)}%p (기록은 소수 둘째 자리까지 반올림돼 있어 0.005%p 미만은 같은 값입니다)
        </p>
      ) : (
        <p className="note" role="status">
          점수나 출발 비중을 바꿔 기록과 다른 조건으로 다시 계산한 결과입니다.
        </p>
      )}
      <DemoResultView result={result} setup={setup} showScores={false} />
    </>
  );
}

function ScoreEditor(props: {
  articles: ScoredArticle[];
  scenario: StaticScenario;
  onChange: (index: number, patch: Partial<ScoredArticle>) => void;
}) {
  const { articles, scenario, onChange } = props;
  const select = (i: number, key: "growth" | "inflation" | "risk") => (
    <select
      aria-label={`${i + 1}번 기사 ${key}`}
      value={articles[i][key]}
      disabled={!articles[i].relevant}
      onChange={(e) => onChange(i, { [key]: Number(e.target.value) })}
    >
      {SCORES.map((s) => (
        <option key={s} value={s}>
          {s > 0 ? `+${s}` : s}
        </option>
      ))}
    </select>
  );
  return (
    <section className="pf-panel">
      <h2>1. AI가 매긴 점수 (기록된 값, 바꿔 볼 수 있음)</h2>
      <p className="note">
        -2부터 +2까지입니다. 점수를 바꾸거나 관련 표시를 끄면 아래 결과가 바로 다시 계산됩니다. 비중은
        AI가 아니라 정해진 규칙이 계산합니다.
      </p>
      <div className="pf-scroll pf-tall">
        <table className="pf-scores">
          <thead>
            <tr>
              <th>기사</th>
              <th>관련</th>
              <th className="num">성장</th>
              <th className="num">물가</th>
              <th className="num">위험</th>
            </tr>
          </thead>
          <tbody>
            {articles.map((a, i) => {
              const src = scenario.articles[i];
              return (
                <tr key={i}>
                  <td>
                    {src.link ? (
                      <a href={src.link} target="_blank" rel="noopener noreferrer">
                        {src.title}
                      </a>
                    ) : (
                      src.title
                    )}
                    {src.source && <div className="note">{src.source}</div>}
                  </td>
                  <td>
                    <input
                      type="checkbox"
                      aria-label={`${i + 1}번 기사 관련 있음`}
                      checked={a.relevant}
                      onChange={(e) => onChange(i, { relevant: e.target.checked })}
                    />
                  </td>
                  <td className="num">{select(i, "growth")}</td>
                  <td className="num">{select(i, "inflation")}</td>
                  <td className="num">{select(i, "risk")}</td>
                </tr>
              );
            })}
          </tbody>
        </table>
      </div>
    </section>
  );
}
