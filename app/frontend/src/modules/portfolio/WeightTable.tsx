import { changeText } from "./calc";
import type { EtfProposal } from "./types";

const BAR_MAX = 25; // 자산당 상한(%)이 막대의 끝이다

function WeightBar({ etf }: { etf: EtfProposal }) {
  const at = (v: number) => `${Math.min(100, (v / BAR_MAX) * 100)}%`;
  return (
    <div className="pf-bar" title={`현재 ${etf.current}% → 제안 ${etf.proposed}%`} aria-hidden="true">
      <i className="pf-bar-fill" style={{ width: at(etf.proposed) }} />
      <i className="pf-bar-mark" style={{ left: at(etf.current) }} />
    </div>
  );
}

/** ETF별 현재·제안·목표 비중. 포트폴리오 탭과 데모 탭이 함께 쓴다. */
export default function WeightTable({ etfs }: { etfs: EtfProposal[] }) {
  return (
    <div className="pf-scroll">
      <table>
        <thead>
          <tr>
            <th>ETF</th>
            <th className="num">현재</th>
            <th className="num">제안</th>
            <th className="num">변화</th>
            <th>비중 (막대: 제안, 세로선: 현재)</th>
            <th className="num">목표</th>
            <th className="num">지표만</th>
          </tr>
        </thead>
        <tbody>
          {etfs.map((e) => (
            <tr key={e.ticker}>
              <td>
                <b>{e.ticker}</b> <span className="note">{e.name}</span>
              </td>
              <td className="num">{e.current.toFixed(2)}%</td>
              <td className="num">
                <b>{e.proposed.toFixed(2)}%</b>
              </td>
              <td className="num">{changeText(e.current, e.proposed)}</td>
              <td>
                <WeightBar etf={e} />
              </td>
              <td className="num">{e.target === null ? "–" : `${e.target.toFixed(2)}%`}</td>
              <td className="num">{e.indicator_only.toFixed(2)}%</td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}
