import { useEffect, useState } from "react";

import { type Budget, newsApi, type SourceState } from "./api";
import { shortTime } from "./format";

// 출처별 마지막 수집 결과와 요약 호출 예산.
export default function SourcesPanel({ onClose, reloadKey }: { onClose: () => void; reloadKey: number }) {
  const [sources, setSources] = useState<SourceState[] | null>(null);
  const [budget, setBudget] = useState<Budget | null>(null);

  useEffect(() => {
    let cancelled = false;
    Promise.all([newsApi.sources(), newsApi.budget()])
      .then(([s, b]) => {
        if (cancelled) return;
        setSources(s);
        setBudget(b);
      })
      .catch(() => undefined);
    return () => {
      cancelled = true;
    };
  }, [reloadKey]);

  return (
    <section className="nw-panel" aria-label="수집 상태">
      <header className="nw-side-head">
        <h2>수집 상태</h2>
        <button type="button" className="nw-link-btn" onClick={onClose}>
          닫기
        </button>
      </header>
      {budget && (
        <p className="nw-small">
          요약 호출 오늘 {budget.calls_today}/{budget.daily_limit}회 · 요약 대기 {budget.pending}묶음
        </p>
      )}
      {!sources ? (
        <p className="nw-muted">불러오는 중</p>
      ) : sources.length === 0 ? (
        <p className="nw-muted">아직 수집한 적이 없습니다.</p>
      ) : (
        <table>
          <thead>
            <tr>
              <th>출처</th>
              <th>결과</th>
              <th>건수</th>
              <th>확인</th>
            </tr>
          </thead>
          <tbody>
            {sources.map((s) => (
              <tr key={s.source}>
                <td>{s.source}</td>
                <td className={s.ok ? "good" : "bad"}>
                  {s.ok ? "정상" : "실패"}
                  {s.detail && <div className="nw-muted nw-small">{s.detail}</div>}
                </td>
                <td>{s.items}</td>
                <td className="nw-small">{shortTime(s.checked_at)}</td>
              </tr>
            ))}
          </tbody>
        </table>
      )}
    </section>
  );
}
