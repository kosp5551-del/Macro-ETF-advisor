// 차트 색. 앱이 검은 바탕 한 가지(app.css)라서 차트도 어두운 테마 하나만 쓴다.
// 바탕·글자·선은 app.css 의 --panel, --text, --muted, --line 과 같은 값이다.
// 범주 색은 색각 이상 구분(인접 ΔE ≥ 8)과 바탕 대비를 검증한 순서 그대로 쓴다.
// 순서를 바꾸거나 중간 색을 빼지 않는다.
// 검증: dataviz validate_palette.js --mode dark --surface "#0f0f0f" → 모든 검사 통과 (2026-11-26)
const DARK = {
  dark: true,
  surface: "#0f0f0f",
  text: "#f2f2f2",
  muted: "#8f8f8f",
  grid: "#1c1c1c",
  line: "#262626",
  series: ["#338ced", "#e76624", "#00a888", "#d28e05", "#e24d8b"],
  shade: "rgba(255, 255, 255, 0.12)",
};

export type ChartTheme = typeof DARK;

export const MAX_SELECTED = DARK.series.length;

/** 차트 테마. 예전에는 OS 설정을 따랐지만 지금은 앱 전체가 어두운 테마 하나다. */
export function useChartTheme(): ChartTheme {
  return DARK;
}

export function baseChartOptions(theme: ChartTheme) {
  return {
    autoSize: true,
    layout: {
      background: { color: theme.surface },
      textColor: theme.muted,
      fontFamily: '"Pretendard Variable", Pretendard, "Malgun Gothic", system-ui, sans-serif',
      fontSize: 12,
    },
    grid: { vertLines: { visible: false }, horzLines: { color: theme.grid } },
    rightPriceScale: { borderColor: theme.line },
    timeScale: { borderColor: theme.line },
    handleScroll: false,
    handleScale: false,
  };
}
