import { createChart, HistogramSeries, type ISeriesApi, LineSeries } from "lightweight-charts";
import { useEffect, useRef, useState } from "react";

import { baseChartOptions, useChartTheme } from "../rates/theme";
import { strategyColor } from "./colors";
import type { CurveSeries } from "./types";

interface Props {
  curve: CurveSeries[];
  splitDate: string;
}

/** 시작을 1로 맞춘 누적 자산. 검증 기간은 뒤에 옅은 띠로 깐다. */
export default function CurveChart({ curve, splitDate }: Props) {
  const container = useRef<HTMLDivElement>(null);
  const theme = useChartTheme();
  const [hover, setHover] = useState<{ date: string; values: Record<string, number> } | null>(null);

  useEffect(() => {
    if (!container.current) return;
    const chart = createChart(container.current, {
      ...baseChartOptions(theme),
      localization: {
        locale: "ko-KR",
        dateFormat: "yyyy-MM-dd",
        priceFormatter: (v: number) => v.toFixed(2),
      },
      crosshair: { horzLine: { visible: false, labelVisible: false } },
    });
    const band = chart.addSeries(HistogramSeries, {
      priceScaleId: "shade",
      color: theme.shade,
      priceLineVisible: false,
      lastValueVisible: false,
    });
    chart.priceScale("shade").applyOptions({ scaleMargins: { top: 0, bottom: 0 }, visible: false });
    band.setData(
      (curve[0]?.points ?? [])
        .filter(([time]) => time >= splitDate)
        .map(([time]) => ({ time, value: 1 })),
    );

    const lines = new Map<string, ISeriesApi<"Line">>();
    curve.forEach((s) => {
      const line = chart.addSeries(LineSeries, {
        color: strategyColor(theme, s.name),
        lineWidth: 2,
        priceLineVisible: false,
        lastValueVisible: false,
        crosshairMarkerRadius: 4,
      });
      line.setData(s.points.map(([time, value]) => ({ time, value })));
      lines.set(s.name, line);
    });
    chart.timeScale().fitContent();

    chart.subscribeCrosshairMove((param) => {
      if (!param.time) {
        setHover(null);
        return;
      }
      const values: Record<string, number> = {};
      for (const [name, line] of lines) {
        const point = param.seriesData.get(line);
        if (point && "value" in point) values[name] = point.value;
      }
      setHover({ date: String(param.time), values });
    });
    return () => chart.remove();
  }, [curve, splitDate, theme]);

  return (
    <>
      <div className="pf-legend">
        <span className="note">{hover?.date ?? curve[0]?.points.at(-1)?.[0]}</span>
        {curve.map((s) => {
          const value = hover ? hover.values[s.name] : s.points.at(-1)?.[1];
          return (
            <span key={s.name}>
              <i className="pf-swatch" style={{ background: strategyColor(theme, s.name) }} />
              {s.name} <b>{value === undefined ? "–" : value.toFixed(2)}</b>
            </span>
          );
        })}
      </div>
      <div ref={container} className="pf-chart" />
    </>
  );
}
