import { STATIC } from "../../api";
import { useEffect, useState } from "react";

import { type Briefing, newsApi } from "./api";
import { todayKst, shortTime } from "./format";

const DISMISS_KEY = "news.briefing.dismissed";

function readDismissed(): string {
  try {
    return localStorage.getItem(DISMISS_KEY) ?? "";
  } catch {
    return "";
  }
}

function writeDismissed(day: string): void {
  try {
    localStorage.setItem(DISMISS_KEY, day);
  } catch {
    // 저장이 막힌 브라우저에서도 화면은 그대로 동작한다
  }
}

// 매일 08:00 에 만들어지는 아침 브리핑. 오늘 것이 있으면 맨 위에 띄운다.
export default function BriefingBanner({ reloadKey }: { reloadKey: number }) {
  const [briefing, setBriefing] = useState<Briefing | null>(null);
  const [dismissed, setDismissed] = useState(readDismissed);
  const [open, setOpen] = useState(false);
  const [busy, setBusy] = useState(false);

  useEffect(() => {
    let cancelled = false;
    newsApi
      .briefing()
      .then((b) => !cancelled && setBriefing(b))
      .catch(() => undefined);
    return () => {
      cancelled = true;
    };
  }, [reloadKey]);

  const today = todayKst();
  const isToday = briefing?.day === today;

  const makeNow = async () => {
    setBusy(true);
    try {
      setBriefing(await newsApi.makeBriefing());
      setOpen(true);
      setDismissed("");
    } finally {
      setBusy(false);
    }
  };

  if (!briefing || (isToday && dismissed === today) || (!isToday && !open)) {
    return (
      <div className="nw-briefing-bar">
        <span className="nw-muted">
          {briefing
            ? `최근 아침 브리핑: ${briefing.day}`
            : "아침 브리핑은 매일 08:00 에 만들어집니다."}
        </span>
        {briefing && (
          <button
            type="button"
            className="nw-link-btn"
            onClick={() => {
              setOpen(true);
              setDismissed("");
            }}
          >
            보기
          </button>
        )}
        {!STATIC && (
          <button type="button" className="nw-link-btn" disabled={busy} onClick={makeNow}>
            {busy ? "만드는 중" : "지금 만들기"}
          </button>
        )}
      </div>
    );
  }

  return (
    <section className="nw-briefing" aria-label="아침 브리핑">
      <header>
        <h2>아침 브리핑 · {briefing.day}</h2>
        <span className="nw-muted nw-small">{shortTime(briefing.created_at)} 작성</span>
        <button
          type="button"
          className="nw-link-btn"
          onClick={() => {
            writeDismissed(briefing.day);
            setDismissed(briefing.day);
            setOpen(false);
          }}
        >
          닫기
        </button>
      </header>
      <div className="nw-briefing-grid">
        {briefing.sections.map((s) => (
          <div key={s.heading}>
            <h3>{s.heading}</h3>
            {s.items.length === 0 ? (
              <p className="nw-muted nw-small">새 소식 없음</p>
            ) : (
              <ol>
                {s.items.map((item, i) => (
                  <li key={i}>
                    {item.important && <span className="nw-chip nw-chip-alert">주요공시</span>}{" "}
                    <a href={item.url} target="_blank" rel="noopener noreferrer">
                      {item.title}
                    </a>
                    {item.line && <p className="nw-small">{item.line}</p>}
                  </li>
                ))}
              </ol>
            )}
          </div>
        ))}
      </div>
    </section>
  );
}
