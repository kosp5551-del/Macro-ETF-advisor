import { useState } from "react";

import { fetchDays, fetchProposal } from "./api";
import BacktestPanel from "./BacktestPanel";
import { changeText } from "./calc";
import DayPicker from "./DayPicker";
import "./portfolio.css";
import type { Citation, Proposal } from "./types";
import { useLoad } from "./useLoad";
import WeightTable from "./WeightTable";

function Citations({ items }: { items: Citation[] }) {
  if (items.length === 0) return null;
  return (
    <ul className="pf-citations">
      {items.map((c) => (
        <li key={c.link}>
          <a href={c.link} target="_blank" rel="noreferrer">
            {c.title}
          </a>{" "}
          <span className="note">{c.source}</span>
        </li>
      ))}
    </ul>
  );
}

function ProposalView({ proposal }: { proposal: Proposal }) {
  return (
    <>
      <section className="pf-panel">
        <h2>
          {!proposal.recorded
            ? "제안 기록 없음"
            : proposal.mode === "backfill"
              ? "비중 조정 제안 (나중에 채운 기록)"
              : "비중 조정 제안"}
        </h2>
        {!proposal.recorded && (
          <p className="pf-warning">
            주의: {proposal.date}에는 일일 실행 기록이 없어 새로운 제안이 없습니다. 아래는{" "}
            {proposal.held_from} 제안 비중을 그대로 유지했다고 본 값이며, AI 설명은 없습니다.
          </p>
        )}
        {proposal.headline && <p>{proposal.headline}</p>}
        {proposal.warnings.map((w) => (
          <p key={w} className="pf-warning">
            주의: {w}
          </p>
        ))}
        <WeightTable etfs={proposal.etfs} />
        <p className="note">
          비중은 정해진 규칙으로 계산합니다. 현재 규칙은 뉴스 국면을 목표 비중에{" "}
          {proposal.news_weight * 100}% 반영하고, 자산당 하루에 최대 {proposal.max_step}%p 움직입니다.
          2026-11-25 기록은 한도를 5%p에서 1%p로 줄이기 전에 계산했습니다. &lsquo;현재&rsquo;는 실제
          계좌가 아니라 이 계산의 출발 비중입니다.
        </p>
      </section>

      {proposal.issues.length > 0 && (
        <section className="pf-panel">
          <h2>AI가 정리한 주요 이슈</h2>
          <p className="note">AI 요약은 틀릴 수 있습니다. 출처를 열어 직접 확인하세요.</p>
          {proposal.issues.map((issue) => (
            <article key={issue.title} className="pf-item">
              <h3>{issue.title}</h3>
              <p>{issue.explanation}</p>
              <Citations items={issue.citations} />
            </article>
          ))}
          {proposal.counter_scenario && (
            <article className="pf-item">
              <h3>이 제안이 틀릴 수 있는 경우</h3>
              <p>{proposal.counter_scenario}</p>
            </article>
          )}
        </section>
      )}

      {proposal.etfs.some((e) => e.note) && (
        <section className="pf-panel">
          <h2>ETF별 근거</h2>
          {proposal.etfs.map((e) => (
            <details key={e.ticker} className="pf-item">
              <summary>
                <b>{e.ticker}</b> {e.name} · {changeText(e.current, e.proposed)}
              </summary>
              <p>{e.note || "설명이 없습니다."}</p>
              <Citations items={e.citations} />
            </details>
          ))}
        </section>
      )}
    </>
  );
}

function RecordTable({ proposal, onPick }: { proposal: Proposal; onPick: (day: string) => void }) {
  return (
    <section className="pf-panel">
      <h2>제안 기록 ({proposal.records.length}일)</h2>
      <p className="note">
        뉴스 효과는 뉴스를 반영한 제안과 지표만 쓴 제안의 가장 큰 차이입니다. 0이면 뉴스가 비중을
        바꾸지 않은 날입니다. 기록이 적어 성과를 판단할 수 없습니다.
      </p>
      <div className="pf-scroll">
        <table>
          <thead>
            <tr>
              <th>날짜</th>
              <th>지표 국면</th>
              <th>뉴스 국면</th>
              <th className="num">관련 기사</th>
              <th className="num">최대 변화</th>
              <th className="num">뉴스 효과</th>
            </tr>
          </thead>
          <tbody>
            {proposal.records.map((r) => (
              <tr key={r.date}>
                <td>
                  <button aria-pressed={r.date === proposal.date} onClick={() => onPick(r.date)}>
                    {r.date}
                  </button>
                  {r.mode === "offline" && <span className="note"> AI 분석 없음</span>}
                  {r.mode === "backfill" && <span className="note"> 나중에 채움</span>}
                </td>
                <td>{r.indicator_regime}</td>
                <td>{r.news_regime}</td>
                <td className="num">{r.news_count}건</td>
                <td className="num">{r.max_change.toFixed(2)}%p</td>
                <td className="num">{r.news_effect.toFixed(2)}%p</td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </section>
  );
}

/** 포트폴리오 탭: 비중 제안과 근거, 제안 기록, 백테스트. */
export default function PortfolioPage() {
  const [day, setDay] = useState<string | null>(null);
  const { data: range } = useLoad(fetchDays, undefined);
  const { data, failed } = useLoad(fetchProposal, day);

  return (
    <div className="pf">
      <p className="note">교육·연구용이며 투자 조언이 아닙니다. 주문 기능은 없습니다.</p>
      <DayPicker day={day ?? range?.latest ?? ""} range={range} onChange={setDay} />
      {failed && (
        <p className="bad">제안 기록을 읽지 못했습니다. .env 의 MACRO_ETF_DIR 을 확인하세요.</p>
      )}
      {!data && !failed && <p className="note">불러오는 중</p>}
      {data && (
        <>
          <p className="pf-date">
            <b>{data.date}</b> {data.time}
          </p>
          <ProposalView proposal={data} />
          <RecordTable proposal={data} onPick={setDay} />
        </>
      )}
      <BacktestPanel />
    </div>
  );
}
