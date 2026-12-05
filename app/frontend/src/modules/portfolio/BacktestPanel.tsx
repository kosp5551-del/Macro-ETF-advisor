import { useState } from "react";

import { fetchBacktest } from "./api";
import { compareSharpe, percent } from "./calc";
import CurveChart from "./CurveChart";
import type { PeriodTable } from "./types";
import { useLoad } from "./useLoad";

function MetricsTable({ table }: { table: PeriodTable }) {
  return (
    <div className="pf-scroll">
      <table>
        <thead>
          <tr>
            <th>방식</th>
            <th className="num">연수익률</th>
            <th className="num">변동성</th>
            <th className="num">샤프지수</th>
            <th className="num">최대낙폭</th>
            <th className="num">연회전율</th>
          </tr>
        </thead>
        <tbody>
          {table.rows.map((r) => (
            <tr key={r.strategy}>
              <td>{r.strategy}</td>
              <td className="num">{percent(r.annual_return)}</td>
              <td className="num">{percent(r.volatility)}</td>
              <td className="num">{r.sharpe.toFixed(2)}</td>
              <td className="num">{percent(r.max_drawdown)}</td>
              <td className="num">{percent(r.annual_turnover, 0)}</td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}

/** 네 가지 방식의 과거 성과 비교. 처음에는 검증 기간을 보여준다. */
export default function BacktestPanel() {
  const { data, failed } = useLoad(fetchBacktest, undefined);
  const [period, setPeriod] = useState("검증 기간");

  if (failed) return <p className="bad">백테스트를 계산하지 못했습니다. dataset 폴더를 확인하세요.</p>;
  if (!data) return <p className="note">백테스트를 계산하는 중입니다. 처음 한 번은 시간이 걸립니다.</p>;

  const table = data.periods.find((p) => p.name === period) ?? data.periods[0];
  const validation = data.periods.find((p) => p.name === "검증 기간");
  return (
    <>
      <section className="pf-panel">
        <h2>백테스트</h2>
        <ul className="pf-findings">
          {validation && <li>{compareSharpe(validation, "국면 기반")}</li>}
          <li>{compareSharpe(data.holdout, "현재 규칙")}</li>
        </ul>
        <p className="note">
          과거 성과이며 앞으로의 수익을 보장하지 않습니다. 원화 기준이고 매매 금액의{" "}
          {percent(data.cost_rate)}를 비용으로 뺐습니다. 뉴스 분석은 과거로 되돌려 검증할 수 없어
          여기에 들어가지 않습니다.
        </p>
        <div className="pf-buttons" role="group" aria-label="기간">
          {data.periods.map((p) => (
            <button key={p.name} aria-pressed={p === table} onClick={() => setPeriod(p.name)}>
              {p.name}
            </button>
          ))}
          <span className="note">
            {table.start} ~ {table.end}
          </span>
        </div>
        <MetricsTable table={table} />
      </section>

      <section className="pf-panel">
        <h2>누적 자산 (시작 = 1, 주별)</h2>
        <p className="note">
          옅은 띠는 규칙을 정할 때 쓰지 않은 검증 기간({data.split_date}부터)입니다.
        </p>
        <CurveChart curve={data.curve} splitDate={data.split_date} />
      </section>

      <section className="pf-panel">
        <h2>추가 검증</h2>
        <p className="note">
          규칙을 정할 때 쓰지 않은 과거 구간({data.holdout.start} ~ {data.holdout.end})입니다. 최초
          규칙과 현재 규칙은 모두 국면 기반 방식입니다.
        </p>
        <MetricsTable table={data.holdout} />
      </section>
    </>
  );
}
