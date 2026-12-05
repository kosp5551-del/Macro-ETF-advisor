import type { PeriodTable, RegimePoint } from "./types";

export const percent = (ratio: number, digits = 1) => `${(ratio * 100).toFixed(digits)}%`;

/** 비중 변화(%p). 0 이면 "유지". */
export function changeText(from: number, to: number): string {
  const diff = Math.round((to - from) * 100) / 100;
  if (diff === 0) return "유지";
  return `${diff > 0 ? "▲" : "▼"} ${Math.abs(diff).toFixed(2)}%p`;
}

export interface YearRow {
  year: string;
  months: (RegimePoint | null)[]; // 1월~12월
}

/** 월말 판단 이력을 연도 x 월 표로 바꾼다. 최근 연도가 위로 온다. */
export function groupByYear(history: RegimePoint[]): YearRow[] {
  const rows = new Map<string, (RegimePoint | null)[]>();
  for (const point of history) {
    const [year, month] = point.date.split("-");
    if (!rows.has(year)) rows.set(year, Array<RegimePoint | null>(12).fill(null));
    rows.get(year)![Number(month) - 1] = point;
  }
  return [...rows].map(([year, months]) => ({ year, months })).reverse();
}

/** 한 기간에서 국면 기반 방식과 동일비중의 샤프지수를 비교한 문장. 투자 판단은 붙이지 않는다. */
export function compareSharpe(table: PeriodTable, name: string, base = "동일비중"): string {
  const a = table.rows.find((r) => r.strategy === name);
  const b = table.rows.find((r) => r.strategy === base);
  if (!a || !b) return "";
  const word = a.sharpe > b.sharpe ? "높습니다" : a.sharpe < b.sharpe ? "낮습니다" : "같습니다";
  return (
    `${table.name}: ${name}의 샤프지수 ${a.sharpe.toFixed(2)}, ` +
    `${base} ${b.sharpe.toFixed(2)}로 ${base}보다 ${word}.`
  );
}

/** 입력 글을 줄마다 나눠 기사 제목으로 만든다. 빈 줄은 뺀다. */
export const splitTitles = (text: string): string[] =>
  text
    .split("\n")
    .map((line) => line.trim())
    .filter(Boolean);

/** 날짜(YYYY-MM-DD)를 며칠 옮긴다. 시간대에 따라 하루가 밀리지 않게 UTC 로 계산한다. */
export function shiftDay(day: string, days: number): string {
  const moved = new Date(`${day}T00:00:00Z`);
  moved.setUTCDate(moved.getUTCDate() + days);
  return moved.toISOString().slice(0, 10);
}

/** 서울 기준 오늘 날짜 (YYYY-MM-DD). */
export const seoulToday = (now = new Date()): string =>
  new Intl.DateTimeFormat("sv-SE", { timeZone: "Asia/Seoul" }).format(now);
