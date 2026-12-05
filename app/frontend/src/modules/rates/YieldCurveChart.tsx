import { createYieldCurveChart, LineSeries, LineStyle } from "lightweight-charts";
import { useEffect, useRef, useState } from "react";

import { baseChartOptions, useChartTheme } from "./theme";
import type { Curve } from "./types";
import { curveTenorYears, formatTenor } from "./viewState";

// 나라는 색(파랑=한국, 주황=미국)으로, 시점은 선 모양(실선/파선/점선)으로 구분한다.
const COUNTRY_SLOT: Record<string, number> = { KR: 0, US: 1 };
const SNAPSHOT_STYLE = {
  today: { lineStyle: LineStyle.Solid, lineWidth: 3, css: "solid" },
  m1: { lineStyle: LineStyle.Dashed, lineWidth: 2, css: "dashed" },
  y1: { lineStyle: LineStyle.Dotted, lineWidth: 2, css: "dotted" },
} as const;

export default function YieldCurveChart({ curves }: { curves: Curve[] }) {
  const container = useRef<HTMLDivElement>(null);
  const theme = useChartTheme();
  const [hidden, setHidden] = useState<Set<string>>(new Set());
  const hasData = curves.some((c) => c.snapshots.some((s) => s.points.length > 0));

  useEffect(() => {
    if (!container.current || !hasData) return;
    const chart = createYieldCurveChart(container.current, {
      ...baseChartOptions(theme),
      yieldCurve: { baseResolution: 1, minimumTimeRange: 12, startTimeRange: 0, formatTime: formatTenor },
      localization: { priceFormatter: (v: number) => `${v.toFixed(2)}%` },
    });
    for (const curve of curves) {
      const color = theme.series[COUNTRY_SLOT[curve.country]];
      for (const snap of curve.snapshots) {
        if (hidden.has(snap.key) || snap.points.length === 0) continue;
        const style = SNAPSHOT_STYLE[snap.key];
        const line = chart.addSeries(LineSeries, {
          color,
          lineWidth: style.lineWidth,
          lineStyle: style.lineStyle,
          pointMarkersVisible: snap.key === "today",
          priceLineVisible: false,
          lastValueVisible: false,
          title: snap.key === "today" ? curve.label : "",
        });
        line.setData(snap.points.map((p) => ({ time: Math.round(p.years * 12), value: p.value })));
      }
    }
    chart.timeScale().fitContent();
    return () => chart.remove();
  }, [curves, theme, hidden, hasData]);

  if (!hasData) return <p className="note">수익률 곡선을 그릴 값이 아직 없습니다.</p>;

  const snapshots = curves.find((c) => c.snapshots.length > 0)?.snapshots ?? [];
  const tenorYears = curveTenorYears(curves);
  const toggle = (key: string) =>
    setHidden((prev) => {
      const next = new Set(prev);
      if (next.has(key)) next.delete(key);
      else next.add(key);
      return next;
    });

  return (
    <>
      <div className="rates-legend">
        {curves.map((c) => (
          <span key={c.country} className="rates-legend-item">
            <i className="rates-swatch" style={{ background: theme.series[COUNTRY_SLOT[c.country]] }} />
            {c.label}
          </span>
        ))}
        <span className="rates-legend-gap" />
        {snapshots.map((s) => (
          <label key={s.key} className="rates-legend-item">
            <input type="checkbox" checked={!hidden.has(s.key)} onChange={() => toggle(s.key)} />
            <i className="rates-stroke" style={{ borderTopStyle: SNAPSHOT_STYLE[s.key].css }} />
            {s.label}
          </label>
        ))}
      </div>
      <div ref={container} className="rates-chart rates-chart-curve" />
      <details className="rates-details">
        <summary>표로 보기 (만기별 값과 기준일)</summary>
        <div className="rates-scroll">
          <table className="rates-table">
            <thead>
              <tr>
                <th>곡선</th>
                <th>시점</th>
                <th>기준일</th>
                {tenorYears.map((y) => (
                    <th key={y} className="num">
                      {formatTenor(y * 12)}
                    </th>
                  ))}
              </tr>
            </thead>
            <tbody>
              {curves.flatMap((c) =>
                c.snapshots.map((s) => (
                  <tr key={`${c.country}-${s.key}`}>
                    <td>{c.label}</td>
                    <td>{s.label}</td>
                    <td>{s.date ?? "–"}</td>
                    {tenorYears.map((y) => {
                      const p = s.points.find((x) => x.years === y);
                      return (
                        <td key={y} className="num">
                          {p ? p.value.toFixed(3) : ""}
                        </td>
                      );
                    })}
                  </tr>
                )),
              )}
            </tbody>
          </table>
        </div>
      </details>
    </>
  );
}
