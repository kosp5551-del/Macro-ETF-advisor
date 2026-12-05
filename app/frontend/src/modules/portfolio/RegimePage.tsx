import { useState } from "react";

import { useChartTheme } from "../rates/theme";
import { fetchDays, fetchRegime } from "./api";
import { groupByYear } from "./calc";
import { regimeColor } from "./colors";
import DayPicker from "./DayPicker";
import "./portfolio.css";
import type { CurrentRegime, RegimeInfo } from "./types";
import { useLoad } from "./useLoad";

// 표의 칸마다 국면 이름도 적어 색만으로 구분하지 않는다.
const REGIMES = [
  { name: "회복", meaning: "성장 상승 · 물가 하락" },
  { name: "확장", meaning: "성장 상승 · 물가 상승" },
  { name: "둔화", meaning: "성장 하락 · 물가 상승" },
  { name: "침체", meaning: "성장 하락 · 물가 하락" },
];

const INDICATORS: Record<string, string> = {
  INDPRO: "산업생산",
  PAYEMS: "비농업 고용",
  UNRATE: "실업률 (낮아지면 성장에 긍정적)",
  CPIAUCSL: "소비자물가",
};

const voteText = (vote: number) =>
  vote > 0 ? "▲ 상승 표" : vote < 0 ? "▼ 하락 표" : "– 작은 변화라 표 없음";

function Current({ current }: { current: CurrentRegime }) {
  const scores = [
    ["성장", current.news_growth],
    ["물가", current.news_inflation],
    ["위험", current.news_risk],
  ] as const;
  const newsFromIndicators =
    current.news_used && current.growth_from === "지표" && current.inflation_from === "지표";
  return (
    <section className="pf-panel">
      <h2>
        국면 ({current.date}{" "}
        {current.backfill ? "나중에 채운 기록" : current.recorded ? "기록" : "계산"})
      </h2>
      {current.backfill && <p className="pf-warning">주의: {current.backfill}</p>}
      {!current.recorded && (
        <p className="pf-warning">
          주의: 이날은 일일 실행 기록이 없습니다. 경제지표 국면은 그날까지 발표된 값으로 나중에
          계산했으며 당시에 남긴 기록이 아닙니다. AI 뉴스 점수는 없습니다. 지표 자료는 날짜
          단위라서 그날 늦게 발표된 값이 들어 있을 수 있습니다.
        </p>
      )}
      <div className="pf-cards">
        <div className="pf-card">
          <span className="note">경제지표 국면</span>
          <strong>{current.indicator_regime}</strong>
          <span className="note">마지막 지표 {current.last_observation || "정보 없음"}</span>
        </div>
        <div className="pf-card">
          <span className="note">뉴스 국면</span>
          <strong>
            {!current.recorded
              ? "기록 없음"
              : current.news_used
                ? current.news_regime
                : "사용 안 함"}
          </strong>
          {current.recorded && <span className="note">관련 기사 {current.news_count}건</span>}
        </div>
        {current.recorded &&
          scores.map(([label, value]) => (
            <div key={label} className="pf-card">
              <span className="note">뉴스 {label} 점수 (-1~1)</span>
              <strong>{value.toFixed(2)}</strong>
            </div>
          ))}
      </div>
      {newsFromIndicators && (
        <p className="pf-warning">
          주의: 이날은 뉴스 신호가 약해 뉴스 국면도 지표 판단을 그대로 따랐습니다. 뉴스가 지표를 따로
          확인해 준 것은 아닙니다.
        </p>
      )}
      {current.comment && (
        <>
          <p className="note">AI 설명</p>
          <p>{current.comment}</p>
        </>
      )}
      {current.votes.length > 0 && (
        <div className="pf-scroll">
          <table>
            <thead>
              <tr>
                <th>미국 지표</th>
                <th className="num">방향</th>
                <th>판단</th>
              </tr>
            </thead>
            <tbody>
              {current.votes.map((v) => (
                <tr key={v.name}>
                  <td>
                    {INDICATORS[v.name] ?? v.name} <span className="note">{v.name}</span>
                  </td>
                  <td className="num">{v.direction.toFixed(3)}</td>
                  <td>{voteText(v.vote)}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
    </section>
  );
}

function History({ info }: { info: RegimeInfo }) {
  const theme = useChartTheme();
  return (
    <section className="pf-panel">
      <h2>월말 국면 이력</h2>
      <p className="note">
        매달 말 그날까지 발표된 값으로만 판단했습니다. 나중에 수정된 값은 쓰지 않습니다. 새 국면이
        2개월 연속 나와야 바뀝니다. 백테스트에 쓴 이력이라 최근 달은 없을 수 있습니다.
      </p>
      <div className="pf-legend">
        {REGIMES.map((r) => (
          <span key={r.name}>
            <i className="pf-swatch" style={{ background: regimeColor(theme, r.name) }} />
            {r.name} <span className="note">{r.meaning}</span>
          </span>
        ))}
      </div>
      <div className="pf-scroll">
        <table className="pf-months">
          <thead>
            <tr>
              <th>연도</th>
              {Array.from({ length: 12 }, (_, i) => (
                <th key={i}>{i + 1}월</th>
              ))}
            </tr>
          </thead>
          <tbody>
            {groupByYear(info.history).map(({ year, months }) => (
              <tr key={year}>
                <th scope="row">{year}</th>
                {months.map((m, i) => (
                  <td key={i} title={m ? `${m.date} · 국면 ${m.regime} · 그달 신호 ${m.signal}` : ""}>
                    {m && (
                      <span className="pf-month" style={{ borderTopColor: regimeColor(theme, m.regime) }}>
                        {m.regime}
                      </span>
                    )}
                  </td>
                ))}
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </section>
  );
}

function Targets({ info }: { info: RegimeInfo }) {
  return (
    <section className="pf-panel">
      <h2>국면별 목표 비중 (%)</h2>
      <p className="note">결과를 보기 전에 정한 값이며, 결과를 본 뒤에는 바꾸지 않습니다.</p>
      <div className="pf-scroll">
        <table>
          <thead>
            <tr>
              <th>국면</th>
              {info.tickers.map((t) => (
                <th key={t} className="num">
                  {t}
                </th>
              ))}
            </tr>
          </thead>
          <tbody>
            {info.targets.map((row) => (
              <tr key={row.regime}>
                <td>{row.regime}</td>
                {row.weights.map((w, i) => (
                  <td key={info.tickers[i]} className="num">
                    {w}
                  </td>
                ))}
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </section>
  );
}

/** 국면 탭: 고른 날의 국면과 근거, 월말 이력, 국면별 목표 비중. */
export default function RegimePage() {
  const [day, setDay] = useState<string | null>(null);
  const { data: range } = useLoad(fetchDays, undefined);
  const { data, failed } = useLoad(fetchRegime, day);
  return (
    <div className="pf">
      <DayPicker day={day ?? range?.latest ?? ""} range={range} onChange={setDay} />
      {failed && <p className="bad">국면을 불러오지 못했습니다. dataset 폴더를 확인하세요.</p>}
      {!data && !failed && (
        <p className="note">국면을 불러오는 중입니다. 처음 한 번은 시간이 걸립니다.</p>
      )}
      {data && (
        <>
          {data.current ? (
            <Current current={data.current} />
          ) : (
            <p className="pf-warning">
              {data.day
                ? `주의: ${data.day}에는 일일 실행 기록과 저장된 지표가 없어 국면을 표시하지 못합니다.`
                : "주의: 일일 기록이 없어 국면을 표시하지 못합니다."}
            </p>
          )}
          <History info={data} />
          <Targets info={data} />
        </>
      )}
    </div>
  );
}
