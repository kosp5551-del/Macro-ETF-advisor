import type { ChartTheme } from "../rates/theme";

// 검증된 순서의 앞 세 색과 흰색만 쓴다. 네 번째 색(황토)은 두 번째(주황)와 너무 비슷해서
// 선이 교차하거나 칸이 이웃하면 헷갈린다.
// 검증: dataviz validate_palette.js --pairs all --mode dark --surface "#0f0f0f" (2026-12-01)
//   앞 네 색 실패(주황·황토 ΔE 9.8), 앞 세 색 통과

/** 전략 색. 비교 기준인 동일비중은 흰색이다. */
export function strategyColor(theme: ChartTheme, name: string): string {
  const slot = ["리스크 패리티", "평균-분산", "국면 기반"].indexOf(name);
  return slot < 0 ? theme.text : theme.series[slot];
}

/** 국면 색. 침체는 흰색이다. */
export function regimeColor(theme: ChartTheme, name: string): string {
  const slot = ["회복", "확장", "둔화"].indexOf(name);
  return slot < 0 ? theme.text : theme.series[slot];
}
