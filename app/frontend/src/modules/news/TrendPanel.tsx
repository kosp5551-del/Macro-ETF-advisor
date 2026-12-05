import { useEffect, useState } from "react";

import { newsApi, type Trend } from "./api";
import { dayHeading, trendText } from "./format";

interface Props {
  day: string; // YYYY-MM-DD (서울)
  reloadKey: number;
  onIndustry: (name: string) => void;
}

const EARNINGS_CLASS: Record<string, string> = {
  서프라이즈: "nw-chip nw-chip-good",
  쇼크: "nw-chip nw-chip-alert",
  "실적 공시": "nw-chip",
};

// 그날의 흐름: 뜨는 산업 (앞선 며칠보다 기사가 많이 늘어난 산업) 과 실적 서프라이즈·쇼크.
export default function TrendPanel({ day, reloadKey, onIndustry }: Props) {
  const [trend, setTrend] = useState<Trend | null>(null);

  useEffect(() => {
    let cancelled = false;
    newsApi
      .trends(day)
      .then((t) => !cancelled && setTrend(t))
      .catch(() => undefined);
    return () => {
      cancelled = true;
    };
  }, [day, reloadKey]);

  if (!trend) return null;
  return (
    <section className="nw-trend" aria-label="오늘의 흐름">
      <div>
        <h2>뜨는 산업 · {dayHeading(trend.day)}</h2>
        {trend.industries.length === 0 ? (
          <p className="nw-muted nw-small">아직 눈에 띄게 늘어난 산업이 없습니다.</p>
        ) : (
          <ol className="nw-trend-list">
            {trend.industries.map((t) => (
              <li key={t.name}>
                <button type="button" className="nw-link-btn nw-trend-name" onClick={() => onIndustry(t.name)}>
                  {t.name}
                </button>
                <span className="nw-muted nw-small"> {trendText(t, trend.previous_days)}</span>
                {t.top_title && (
                  <a className="nw-trend-top" href={t.top_url} target="_blank" rel="noopener noreferrer">
                    {t.top_title}
                  </a>
                )}
              </li>
            ))}
          </ol>
        )}
      </div>
      <div>
        <h2>실적 서프라이즈·쇼크</h2>
        {trend.earnings.length === 0 ? (
          <p className="nw-muted nw-small">이날 실적 서프라이즈·쇼크 기사나 실적 공시가 없습니다.</p>
        ) : (
          <ul className="nw-trend-list">
            {trend.earnings.map((e) => (
              <li key={`${e.label}-${e.cluster_id}`}>
                <span className={EARNINGS_CLASS[e.label]}>{e.label}</span>{" "}
                {e.companies.length > 0 && <strong>{e.companies.join(", ")} </strong>}
                <a href={e.url} target="_blank" rel="noopener noreferrer">
                  {e.title}
                </a>
              </li>
            ))}
          </ul>
        )}
      </div>
    </section>
  );
}
