import { createChart, HistogramSeries, type ISeriesApi, LineSeries } from "lightweight-charts";
import { useEffect, useRef, useState } from "react";

import { baseChartOptions, useChartTheme } from "./theme";
import type { InversionRun, SeriesResponse } from "./types";
import { datesInRuns, formatValue } from "./viewState";

interface Props {
  data: SeriesResponse;
  slots: Record<string, number>; // 지표 ID -> 색 번호 (고른 동안 바뀌지 않는다)
  shadeRuns: InversionRun[];
}

/** 고른 지표의 시계열. 장단기 역전 구간은 뒤에 회색 띠로 깐다. */
export default function SeriesChart({ data, slots, shadeRuns }: Props) {
  const container = useRef<HTMLDivElement>(null);
  const theme = useChartTheme();
  // 마우스를 올린 날짜와 그날의 값. 없으면 범례에 최근 값을 적는다.
  const [hover, setHover] = useState<{ date: string; values: Record<string, number> } | null>(null);
  const unit = data.series[0]?.unit ?? "%";
  const hasData = data.series.some((s) => s.points.length > 0);

  useEffect(() => {
    if (!container.current || !hasData) return;
    const chart = createChart(container.current, {
      ...baseChartOptions(theme),
      localization: {
        locale: "ko-KR",
        dateFormat: "yyyy-MM-dd",
        priceFormatter: (v: number) => formatValue(v, unit === "원" ? "원" : "%p"),
      },
      crosshair: { horzLine: { visible: false, labelVisible: false } },
    });

    const allDates = [...new Set(data.series.flatMap((s) => s.points.map((p) => p[0])))].sort();
    const shaded = datesInRuns(allDates, shadeRuns);
    if (shaded.length > 0) {
      const band = chart.addSeries(HistogramSeries, {
        priceScaleId: "shade",
        color: theme.shade,
        priceLineVisible: false,
        lastValueVisible: false,
      });
      chart.priceScale("shade").applyOptions({ scaleMargins: { top: 0, bottom: 0 }, visible: false });
      band.setData(shaded.map((time) => ({ time, value: 1 })));
    }

    const lines = new Map<string, ISeriesApi<"Line">>();
    for (const s of data.series) {
      if (s.points.length === 0) continue;
      const line = chart.addSeries(LineSeries, {
        color: theme.series[slots[s.id] ?? 0],
        lineWidth: 2,
        priceLineVisible: false,
        lastValueVisible: false,
        crosshairMarkerRadius: 4,
      });
      line.setData(s.points.map(([time, value]) => ({ time, value })));
      lines.set(s.id, line);
    }
    chart.timeScale().fitContent();

    chart.subscribeCrosshairMove((param) => {
      if (!param.time) {
        setHover(null);
        return;
      }
      const values: Record<string, number> = {};
      for (const [id, line] of lines) {
        const point = param.seriesData.get(line);
        if (point && "value" in point) values[id] = point.value;
      }
      setHover({ date: String(param.time), values });
    });
    return () => {
      chart.remove();
      setHover(null);
    };
  }, [data, slots, shadeRuns, theme, unit, hasData]);

  return (
    <>
      <div className="rates-legend" aria-live="off">
        <span className="rates-legend-date">{hover ? hover.date : "최근 값"}</span>
        {data.series.map((s) => {
          const last = s.points.at(-1);
          const value = hover ? hover.values[s.id] : last?.[1];
          return (
            <span key={s.id} className="rates-legend-item">
              <i className="rates-swatch" style={{ background: theme.series[slots[s.id] ?? 0] }} />
              {s.label}
              <b>{value === undefined ? "–" : `${formatValue(value, s.unit)}${s.unit}`}</b>
              {!hover && last && <small>{last[0]}</small>}
            </span>
          );
        })}
      </div>
      {hasData ? (
        <div ref={container} className="rates-chart rates-chart-series" />
      ) : (
        <p className="note">이 기간에 저장된 값이 없습니다.</p>
      )}
    </>
  );
}
