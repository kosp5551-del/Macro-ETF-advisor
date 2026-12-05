import { useCallback, useEffect, useMemo, useRef, useState } from "react";

import { STATIC } from "../../api";
import { fetchOverview, fetchSeries, fetchStatus, requestRefresh } from "./api";
import "./rates.css";
import SeriesChart from "./SeriesChart";
import { MAX_SELECTED } from "./theme";
import type { Card, Overview, RatesStatus, SeriesResponse } from "./types";
import {
  assignSlots,
  dataVersion,
  deriveBanners,
  emptyReason,
  formatChange,
  formatRefreshedAt,
  formatValue,
  staleNote,
  toggleSelection,
} from "./viewState";
import YieldCurveChart from "./YieldCurveChart";

const RANGES = ["1M", "6M", "1Y", "5Y"] as const;
const DEFAULT_SELECTED = ["KR_GOV_3Y", "KR_GOV_10Y", "US_GOV_2Y", "US_GOV_10Y"];
const SHADE_OPTIONS = [
  { id: "US", label: "미국 10년-2년" },
  { id: "KR", label: "한국 10년-3년" },
  { id: "", label: "끔" },
];

function ChangeLine({
  label,
  change,
  unit,
  since,
}: {
  label: string;
  change: number | null;
  unit: "bp" | "원";
  since: string | null;
}) {
  return (
    <div className="rates-change" title={since ? `${since} 대비` : undefined}>
      <span>{label}</span>
      <b>{formatChange(change, unit)}</b>
    </div>
  );
}

function KeyCard({
  card,
  status,
  lower,
}: {
  card: Card;
  status: RatesStatus | null;
  lower?: Card;
}) {
  const stale = staleNote(card);
  const isBand = lower !== undefined && lower.value !== null && card.value !== null;
  return (
    <article className="rates-card">
      <h3>{isBand ? "연준 정책금리 목표 범위" : card.label}</h3>
      {card.value === null ? (
        <p className="rates-card-empty">{emptyReason(card, status)}</p>
      ) : (
        <>
          <p className="rates-card-value">
            {isBand
              ? `${formatValue(lower.value, "%")}~${formatValue(card.value, "%")}`
              : formatValue(card.value, card.unit)}
            <span>{card.unit}</span>
          </p>
          <ChangeLine
            label={card.frequency === "M" ? "전월 대비" : "전일 대비"}
            change={card.change_prev}
            unit={card.change_unit}
            since={card.prev_date}
          />
          <ChangeLine
            label="1개월 전 대비"
            change={card.change_1m}
            unit={card.change_unit}
            since={card.month_ago_date}
          />
          <p className="rates-card-meta">
            기준일 {card.date} · {card.source}
            {stale && <em> · {stale}</em>}
          </p>
        </>
      )}
    </article>
  );
}

export default function RatesPage() {
  const [status, setStatus] = useState<RatesStatus | null>(null);
  const [overview, setOverview] = useState<Overview | null>(null);
  const [loadFailed, setLoadFailed] = useState(false);
  const [notice, setNotice] = useState<string | null>(null);
  const [range, setRange] = useState<(typeof RANGES)[number]>("1Y");
  const [selected, setSelected] = useState<string[]>(DEFAULT_SELECTED);
  const [slots, setSlots] = useState<Record<string, number>>(() =>
    assignSlots({}, DEFAULT_SELECTED, MAX_SELECTED),
  );
  const [shade, setShade] = useState("US");
  const [series, setSeries] = useState<SeriesResponse | null>(null);
  const [seriesFailed, setSeriesFailed] = useState(false);
  const alive = useRef(true);

  const reload = useCallback(async () => {
    try {
      const [s, o] = await Promise.all([fetchStatus(), fetchOverview()]);
      if (!alive.current) return;
      setStatus(s);
      setOverview(o);
      setLoadFailed(false);
    } catch {
      if (alive.current) setLoadFailed(true);
    }
  }, []);

  const banners = useMemo(() => deriveBanners(status, loadFailed), [status, loadFailed]);
  const busy = Boolean(status?.sync.refreshing) || banners.some((b) => b.kind === "filling");
  const version = dataVersion(status);

  // 갱신 중에는 3초마다, 평소에는 1분마다 다시 읽어 스케줄 갱신 결과가 화면에 반영되게 한다.
  useEffect(() => {
    alive.current = true;
    void reload();
    const timer = window.setInterval(reload, busy ? 3_000 : 60_000);
    return () => {
      alive.current = false;
      window.clearInterval(timer);
    };
  }, [reload, busy]);

  useEffect(() => {
    let cancelled = false;
    fetchSeries(selected, range)
      .then((data) => {
        if (cancelled) return;
        setSeries(data);
        setSeriesFailed(false);
      })
      .catch(() => !cancelled && setSeriesFailed(true));
    return () => {
      cancelled = true;
    };
  }, [selected, range, version]);

  const onRefresh = async () => {
    setNotice(null);
    try {
      const result = await requestRefresh();
      setNotice(result.started ? null : result.message);
    } catch {
      setNotice("새로고침 요청을 서버에 보내지 못했습니다.");
    }
    await reload();
  };

  const unitOf = useCallback(
    (id: string) => (overview?.indicators.find((i) => i.id === id)?.unit === "원" ? "krw" : "pct"),
    [overview],
  );
  const onToggle = (id: string) => {
    const next = toggleSelection(selected, id, unitOf, MAX_SELECTED);
    setSelected(next);
    setSlots((prev) => assignSlots(prev, next, MAX_SELECTED));
  };

  const cards = overview?.cards ?? [];
  const byId = new Map(cards.map((c) => [c.id, c]));
  const groups = [...new Set(cards.map((c) => c.group))];
  const shadeRuns = useMemo(
    () => (shade && series ? (series.inversions[shade] ?? []) : []),
    [shade, series],
  );

  return (
    <div className="rates">
      <header className="rates-toolbar">
        {!STATIC && (
          <button type="button" onClick={onRefresh} disabled={busy}>
            {busy ? "갱신 중…" : "새로고침"}
          </button>
        )}
        <span className="note">
          마지막 갱신 {formatRefreshedAt(status?.sync.last_refresh_at ?? null)}
          {status && ` · 자동 갱신 ${status.sync.schedule}`}
        </span>
        {notice && (
          <span className="rates-notice" role="status">
            {notice}
          </span>
        )}
      </header>

      {banners.map((b) => (
        <section
          key={b.kind + b.title}
          className={`rates-banner rates-banner-${b.tone}`}
          role={b.tone === "error" ? "alert" : "status"}
        >
          <strong>{b.title}</strong>
          {b.lines.map((line) => (
            <p key={line}>{line}</p>
          ))}
        </section>
      ))}

      {!overview && !loadFailed && <p className="note">불러오는 중</p>}

      {overview && (
        <>
          <section aria-label="핵심 금리">
            <div className="rates-cards">
              {cards
                .filter((c) => c.key)
                .map((c) => (
                  <KeyCard
                    key={c.id}
                    card={c}
                    status={status}
                    lower={c.id === "US_FF_UPPER" ? byId.get("US_FF_LOWER") : undefined}
                  />
                ))}
            </div>
            <p className="note rates-footnote">
              일별 지표는 출처에 하루 늦게 올라올 수 있습니다. 값마다 적힌 기준일을 확인하세요.
              변화량에 마우스를 올리면 비교한 날짜가 보입니다.
            </p>
          </section>

          <section className="rates-panel">
            <h2>수익률 곡선</h2>
            <YieldCurveChart curves={overview.curves} />
          </section>

          <section className="rates-panel">
            <div className="rates-panel-head">
              <h2>시계열</h2>
              <div className="rates-segment" role="group" aria-label="기간">
                {RANGES.map((r) => (
                  <button
                    key={r}
                    type="button"
                    aria-pressed={r === range}
                    onClick={() => setRange(r)}
                  >
                    {r}
                  </button>
                ))}
              </div>
              <label className="rates-select">
                역전 구간 음영
                <select value={shade} onChange={(e) => setShade(e.target.value)}>
                  {SHADE_OPTIONS.map((o) => (
                    <option key={o.id} value={o.id}>
                      {o.label}
                    </option>
                  ))}
                </select>
              </label>
            </div>
            {seriesFailed && <p className="rates-notice">시계열을 가져오지 못했습니다.</p>}
            {series && <SeriesChart data={series} slots={slots} shadeRuns={shadeRuns} />}
            {shade && (
              <p className="note rates-footnote">
                <i className="rates-swatch rates-swatch-shade" /> 회색 띠:{" "}
                {overview.inversion_labels[shade]} 구간 (스프레드가 0보다 작은 날)
                {shadeRuns.length === 0 && " · 이 기간에는 없습니다"}
              </p>
            )}
            <div className="rates-picker">
              {groups.map((g) => (
                <div key={g} className="rates-picker-row">
                  <span>{cards.find((c) => c.group === g)?.group_label}</span>
                  {cards
                    .filter((c) => c.group === g)
                    .map((c) => (
                      <button
                        key={c.id}
                        type="button"
                        aria-pressed={selected.includes(c.id)}
                        onClick={() => onToggle(c.id)}
                      >
                        {c.label}
                      </button>
                    ))}
                </div>
              ))}
              <p className="note rates-footnote">
                최대 {MAX_SELECTED}개까지 겹쳐 봅니다. 환율(원)은 금리(%)와 축이 달라 따로 봅니다.
              </p>
            </div>
          </section>

          <section className="rates-panel">
            <h2>전체 지표</h2>
            <div className="rates-scroll">
              <table className="rates-table">
                <thead>
                  <tr>
                    <th>지표</th>
                    <th className="num">현재값</th>
                    <th className="num">전일 대비</th>
                    <th className="num">1개월 전 대비</th>
                    <th>기준일</th>
                    <th>출처</th>
                  </tr>
                </thead>
                <tbody>
                  {cards.map((c) => (
                    <tr key={c.id}>
                      <td>{c.label}</td>
                      {c.value === null ? (
                        <td colSpan={4} className="rates-card-empty">
                          {emptyReason(c, status)}
                        </td>
                      ) : (
                        <>
                          <td className="num">
                            {formatValue(c.value, c.unit)}
                            <small>{c.unit}</small>
                          </td>
                          <td
                            className="num"
                            title={c.prev_date ? `${c.prev_date} 대비` : undefined}
                          >
                            {formatChange(c.change_prev, c.change_unit)}
                            {c.frequency === "M" && <small> (전월)</small>}
                          </td>
                          <td
                            className="num"
                            title={c.month_ago_date ? `${c.month_ago_date} 대비` : undefined}
                          >
                            {formatChange(c.change_1m, c.change_unit)}
                          </td>
                          <td>
                            {c.date}
                            {staleNote(c) && <em> · {staleNote(c)}</em>}
                          </td>
                        </>
                      )}
                      <td>{c.source}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          </section>
        </>
      )}
    </div>
  );
}
