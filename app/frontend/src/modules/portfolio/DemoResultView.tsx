import type { DemoResult, DemoSetup } from "./types";
import WeightTable from "./WeightTable";

const signed = (v: number) => (v > 0 ? `+${v}` : String(v));
const score = (v: number | null) => (v === null ? "–" : signed(v));

function Checks({ result }: { result: DemoResult }) {
  const passed = result.checks.filter((c) => c.ok).length;
  return (
    <section className="pf-panel">
      <h2>
        기대한 결과와 비교: {result.case_name} ({passed}/{result.checks.length} 일치)
      </h2>
      <p className="note">기대한 결과는 이 예시를 처음 실행하기 전에 정했습니다.</p>
      <div className="pf-scroll">
        <table>
          <thead>
            <tr>
              <th>확인할 것</th>
              <th>기대한 결과</th>
              <th>실제 결과</th>
              <th>판정</th>
            </tr>
          </thead>
          <tbody>
            {result.checks.map((c) => (
              <tr key={c.label}>
                <td>{c.label}</td>
                <td>{c.expected}</td>
                <td>{c.actual}</td>
                <td className={c.ok ? "good" : "bad"}>{c.ok ? "✓ 일치" : "✕ 다름"}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </section>
  );
}

function Scores({ result }: { result: DemoResult }) {
  return (
    <section className="pf-panel">
      <h2>1. AI가 기사를 채점했습니다</h2>
      <p className="note">
        Claude({result.model})가 {result.seconds}초 동안 새로 채점했습니다. 기사{" "}
        {result.articles.length}건 중 {result.relevant_count}건을 거시경제와 관련 있다고 보았습니다.
        점수는 -2부터 +2까지입니다.
      </p>
      {result.warnings.map((w, i) => (
        <p key={i} className="pf-warning">
          주의: {w}
        </p>
      ))}
      <div className="pf-scroll">
        <table className="pf-scores">
          <thead>
            <tr>
              <th>기사</th>
              <th className="num">성장</th>
              <th className="num">물가</th>
              <th className="num">위험</th>
            </tr>
          </thead>
          <tbody>
            {result.articles.map((a, i) => (
              <tr key={i}>
                <td>
                  {a.title}
                  <div className="note">
                    {a.relevant ? `AI 요약: ${a.summary}` : "관련 없음 (점수 없음)"}
                  </div>
                </td>
                <td className="num">{score(a.growth)}</td>
                <td className="num">{score(a.inflation)}</td>
                <td className="num">{score(a.risk)}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </section>
  );
}

function Regime({ result, setup }: { result: DemoResult; setup: DemoSetup }) {
  return (
    <section className="pf-panel">
      <h2>2. 규칙이 국면을 판단했습니다</h2>
      <div className="pf-cards">
        <div className="pf-card">
          <span className="note">지표 국면</span>
          <strong>{result.indicator_regime}</strong>
          <span className="note">{result.indicator_date} 기준</span>
        </div>
        <div className="pf-card">
          <span className="note">뉴스 국면</span>
          <strong>{result.news_used ? result.news_regime : "사용 안 함"}</strong>
          <span className="note">관련 기사 {result.relevant_count}건</span>
        </div>
        {result.axes.map((axis) => (
          <div key={axis.name} className="pf-card">
            <span className="note">{axis.name} 평균 점수 (-1~1)</span>
            <strong>{axis.score.toFixed(2)}</strong>
            <span className="note">
              {axis.up ? "▲ 상승" : "▼ 하락"} · {axis.decided_by} 기준
            </span>
          </div>
        ))}
        <div className="pf-card">
          <span className="note">위험 평균 점수 (-1~1)</span>
          <strong>{result.risk_score.toFixed(2)}</strong>
          <span className="note">참고용 · 비중에는 쓰지 않음</span>
        </div>
      </div>
      <p className="note">
        관련 기사가 {setup.min_articles}건 이상일 때만 뉴스를 씁니다. 평균 점수가 ±{setup.threshold}
        를 넘으면 뉴스의 방향을, 넘지 않으면 지표의 방향을 따릅니다.
      </p>
      {!result.news_used && (
        <p className="pf-warning">
          주의: 관련 기사가 {setup.min_articles}건보다 적어 뉴스를 쓰지 않고 지표만으로
          계산했습니다.
        </p>
      )}
    </section>
  );
}

/** 데모 한 번의 결과를 채점, 국면, 비중 순서로 보여준다. */
export default function DemoResultView({
  result,
  setup,
  showScores = true,
}: {
  result: DemoResult;
  setup: DemoSetup;
  showScores?: boolean; // 정적 페이지는 점수 표를 따로 그린다
}) {
  return (
    <>
      {result.checks.length > 0 && <Checks result={result} />}
      {showScores && <Scores result={result} />}
      <Regime result={result} setup={setup} />
      <section className="pf-panel">
        <h2>3. 규칙이 비중을 계산했습니다</h2>
        <p>
          {result.news_effect === 0 ? (
            <>뉴스가 비중을 바꾸지 않았습니다. 지표만 쓴 제안과 같습니다.</>
          ) : (
            <>
              뉴스를 반영해 지표만 쓴 제안과 최대 <b>{result.news_effect.toFixed(2)}%p</b>{" "}
              달라졌습니다.
            </>
          )}
        </p>
        <WeightTable etfs={result.etfs} />
        <p className="note">
          출발 비중: {result.start_label}. 비중은 AI가 아니라 정해진 규칙이 계산합니다. 소수 둘째
          자리까지 반올림해 합계가 100%와 조금 다를 수 있습니다.
        </p>
      </section>
    </>
  );
}
