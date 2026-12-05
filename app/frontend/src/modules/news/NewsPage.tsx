import { useEffect, useState } from "react";

import { STATIC } from "../../api";
import { type Cluster, type ClusterFilter, type FilingTag, newsApi, type View } from "./api";
import BloggerPanel from "./BloggerPanel";
import BriefingBanner from "./BriefingBanner";
import ClusterCard from "./ClusterCard";
import {
  applyRead,
  dayHeading,
  FILING_TAGS,
  shiftDay,
  todayKst,
  unreadCount,
  VIEW_LABELS,
} from "./format";
import "./news.css";
import SourcesPanel from "./SourcesPanel";
import TrendPanel from "./TrendPanel";

const VIEWS: View[] = ["macro", "company", "filings"];
const REFRESH_MS = 60_000;
// "지금 수집" 뒤에 목록을 다시 읽는 간격 (요약까지 몇 분 걸릴 수 있다)
const AFTER_COLLECT_MS = [5_000, 20_000, 60_000, 150_000];

// 뉴스 탭: 오늘의 흐름(뜨는 산업·실적) + 거시 / 기업 / 공시 목록 + 아침 브리핑 + 블로거 패널.
export default function NewsPage() {
  const [filter, setFilter] = useState<ClusterFilter>({
    view: "macro",
    industry: "",
    tag: "",
    picked_only: true,
    day: todayKst(),
    unread_only: false,
  });
  const [clusters, setClusters] = useState<Cluster[] | null>(null);
  const [industries, setIndustries] = useState<string[]>([]);
  const [error, setError] = useState("");
  const [showSources, setShowSources] = useState(false);
  const [reloadKey, setReloadKey] = useState(0);
  const [collecting, setCollecting] = useState(false);

  useEffect(() => {
    let cancelled = false;
    newsApi
      .industries()
      .then((list) => !cancelled && setIndustries(list))
      .catch(() => undefined);
    return () => {
      cancelled = true;
    };
  }, []);

  useEffect(() => {
    let cancelled = false;
    newsApi
      .clusters(filter)
      .then((c) => {
        if (cancelled) return;
        setClusters(c);
        setError("");
      })
      .catch(
        () => !cancelled && setError("목록을 가져오지 못했습니다. 서버가 켜져 있는지 확인하세요."),
      );
    return () => {
      cancelled = true;
    };
  }, [filter, reloadKey]);

  useEffect(() => {
    const timer = window.setInterval(() => setReloadKey((k) => k + 1), REFRESH_MS);
    return () => window.clearInterval(timer);
  }, []);

  const collectNow = async () => {
    setCollecting(true);
    try {
      await newsApi.collect();
      AFTER_COLLECT_MS.forEach((ms, i) =>
        window.setTimeout(() => {
          setReloadKey((k) => k + 1);
          if (i === AFTER_COLLECT_MS.length - 1) setCollecting(false);
        }, ms),
      );
    } catch {
      setCollecting(false);
      setError("수집을 시작하지 못했습니다.");
    }
  };

  const patch = (p: Partial<ClusterFilter>) => setFilter((f) => ({ ...f, ...p }));
  const isNews = filter.view !== "filings";
  // 하루 주요 뉴스는 서버가 안 읽은 것 중에서만 고른다: 읽으면 빠지고 다음 순위가 채운다
  const picksView = isNews && filter.picked_only;

  const setRead = (ids: number[], read: boolean) => {
    setClusters((prev) => (prev ? applyRead(prev, ids, read, picksView) : prev));
    void newsApi
      .markRead(ids, read)
      .then(() => picksView && setReloadKey((k) => k + 1))
      .catch(() => setReloadKey((k) => k + 1));
  };
  const today = todayKst();

  return (
    <div className="nw-layout">
      <div className="nw-main">
        <BriefingBanner reloadKey={reloadKey} />
        <div className="nw-daybar" aria-label="날짜">
          <button
            type="button"
            onClick={() => patch({ day: shiftDay(filter.day, -1) })}
            aria-label="전날"
          >
            ◀ 전날
          </button>
          <input
            type="date"
            aria-label="날짜 고르기"
            value={filter.day}
            max={today}
            onChange={(e) => e.target.value && patch({ day: e.target.value })}
          />
          <button
            type="button"
            disabled={filter.day >= today}
            onClick={() => patch({ day: shiftDay(filter.day, 1) })}
            aria-label="다음날"
          >
            다음날 ▶
          </button>
          {filter.day !== today && (
            <button type="button" className="nw-link-btn" onClick={() => patch({ day: today })}>
              오늘
            </button>
          )}
          <strong className="nw-daybar-label">{dayHeading(filter.day)}</strong>
        </div>

        <TrendPanel
          day={filter.day}
          reloadKey={reloadKey}
          onIndustry={(name) => patch({ view: "company", industry: name })}
        />

        <div className="nw-toolbar">
          <div role="tablist" aria-label="보기" className="nw-tabs">
            {VIEWS.map((v) => (
              <button
                key={v}
                type="button"
                role="tab"
                aria-selected={filter.view === v}
                onClick={() => patch({ view: v })}
              >
                {VIEW_LABELS[v]}
              </button>
            ))}
          </div>
          {!STATIC && (
            <span className="nw-actions">
              <button type="button" disabled={collecting} onClick={collectNow}>
                {collecting ? "수집 중" : "지금 수집"}
              </button>
              <button
                type="button"
                className="nw-link-btn"
                onClick={() => setShowSources((s) => !s)}
              >
                수집 상태
              </button>
            </span>
          )}
        </div>

        <div className="nw-filters">
          {filter.view === "company" && (
            <label>
              산업
              <select value={filter.industry} onChange={(e) => patch({ industry: e.target.value })}>
                <option value="">전체</option>
                {industries.map((n) => (
                  <option key={n}>{n}</option>
                ))}
              </select>
            </label>
          )}
          {filter.view === "filings" && (
            <label>
              종류
              <select
                value={filter.tag}
                onChange={(e) => patch({ tag: e.target.value as FilingTag })}
              >
                {FILING_TAGS.map((t) => (
                  <option key={t.value} value={t.value}>
                    {t.label}
                  </option>
                ))}
              </select>
            </label>
          )}
          {isNews && (
            <label className="nw-check">
              <input
                type="checkbox"
                checked={filter.picked_only}
                onChange={(e) => patch({ picked_only: e.target.checked })}
              />
              하루 주요 뉴스만
            </label>
          )}
          {!picksView && !STATIC && (
            <label className="nw-check">
              <input
                type="checkbox"
                checked={filter.unread_only}
                onChange={(e) => patch({ unread_only: e.target.checked })}
              />
              안 읽은 것만
            </label>
          )}
          {!STATIC && clusters && clusters.length > 0 && (
            <button
              type="button"
              className="nw-link-btn"
              onClick={() =>
                setRead(
                  clusters.filter((c) => !c.read).map((c) => c.id),
                  true,
                )
              }
            >
              보이는 것 모두 읽음 ({unreadCount(clusters)})
            </button>
          )}
        </div>

        {showSources && (
          <SourcesPanel reloadKey={reloadKey} onClose={() => setShowSources(false)} />
        )}

        {error && <p className="nw-error">{error}</p>}
        {!clusters ? (
          <p className="note">불러오는 중</p>
        ) : clusters.length === 0 ? (
          <p className="note">이 조건에 맞는 소식이 없습니다.</p>
        ) : (
          <section
            className="nw-day"
            aria-label={`${dayHeading(filter.day)} ${VIEW_LABELS[filter.view]}`}
          >
            <h2 className="nw-day-head">
              {dayHeading(filter.day)} {VIEW_LABELS[filter.view]}{" "}
              <span className="nw-muted">{clusters.length}개</span>
            </h2>
            <div className="nw-list">
              {clusters.map((c) => (
                <ClusterCard key={c.id} cluster={c} onRead={(id, read) => setRead([id], read)} />
              ))}
            </div>
          </section>
        )}
      </div>
      {!STATIC && <BloggerPanel />}
    </div>
  );
}
