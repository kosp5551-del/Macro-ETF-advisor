// 화면 상태를 정하는 순수 함수. React 나 fetch 를 쓰지 않아서 `node --test` 로 바로 검사한다.
// (같은 폴더의 viewState.test.mjs)

import type { Card, Curve, InversionRun, RatesStatus } from "./types";

export type Tone = "info" | "warn" | "error";

export interface Banner {
  kind: "server-error" | "no-keys" | "partial-keys" | "source-error" | "filling";
  tone: Tone;
  title: string;
  lines: string[];
}

/** 화면 위쪽에 띄울 안내. 정상일 때는 빈 배열. */
export function deriveBanners(status: RatesStatus | null, loadFailed: boolean): Banner[] {
  if (loadFailed) {
    return [
      {
        kind: "server-error",
        tone: "error",
        title: "서버에서 금리 데이터를 가져오지 못했습니다",
        lines: ["앱(uv run app)이 켜져 있는지 확인한 뒤 새로고침을 눌러 주세요."],
      },
    ];
  }
  if (!status) return [];

  const banners: Banner[] = [];
  const { sync } = status;
  const sources = Object.entries(sync.sources);
  const disabled = sources.filter(([, s]) => !s.enabled);
  const keptNote = sync.has_data ? "이미 저장된 값은 아래에 그대로 보여 줍니다." : null;

  if (disabled.length === sources.length) {
    banners.push({
      kind: "no-keys",
      tone: "warn",
      title: "API 키가 없어 금리를 가져올 수 없습니다",
      lines: [
        `.env 에 ${disabled.flatMap(([, s]) => s.missing).join(", ")} 를 채운 뒤 앱을 다시 시작하세요.`,
        "키는 무료이며 발급 방법은 docs/SETUP.md 에 있습니다.",
        ...(keptNote ? [keptNote] : []),
      ],
    });
    return banners;
  }

  for (const [, s] of disabled) {
    banners.push({
      kind: "partial-keys",
      tone: "warn",
      title: `${s.label} 키가 없어 이 출처의 지표는 비어 있습니다`,
      lines: [`.env 에 ${s.missing.join(", ")} 를 채운 뒤 앱을 다시 시작하세요.`],
    });
  }

  for (const [name, s] of sources) {
    if (!s.enabled || s.errors.length === 0) continue;
    banners.push({
      kind: "source-error",
      tone: "error",
      title: `${name} 갱신 실패 (${s.errors.length}/${s.series_total}개 지표)`,
      lines: [
        s.errors[0].error,
        s.series_with_data > 0
          ? "마지막으로 저장된 값을 보여 줍니다. 각 값의 기준일을 확인하세요."
          : "저장된 값이 아직 없습니다. 잠시 뒤 새로고침을 눌러 다시 시도하세요.",
      ],
    });
  }

  const enabled = sources.filter(([, s]) => s.enabled);
  const waiting = enabled.some(([, s]) => s.series_with_data === 0 && s.errors.length === 0);
  if (waiting) {
    banners.push({
      kind: "filling",
      tone: "info",
      title: "처음 5년치를 채우는 중입니다",
      lines: ["1분 안팎 걸립니다. 끝나면 화면이 자동으로 바뀝니다."],
    });
  }
  return banners;
}

/** 값이 없는 지표 칸에 적을 이유. */
export function emptyReason(card: Card, status: RatesStatus | null): string {
  if (!status) return "값 없음";
  const names = card.source.split("·");
  const related = names.map((n) => status.sync.sources[n]).filter(Boolean);
  if (related.some((s) => !s.enabled)) return "키 없음";
  if (related.some((s) => s.errors.length > 0)) return "갱신 실패";
  if (status.sync.refreshing || related.some((s) => s.series_with_data === 0)) return "수집 중";
  return "값 없음";
}

/** 값이 며칠 묵었는지. 일별 지표가 주말·휴일을 넘겨 4일 넘게 안 바뀌면 알린다. */
export function staleNote(card: Card): string | null {
  if (card.stale_days === null || card.frequency !== "D") return null;
  return card.stale_days > 4 ? `${card.stale_days}일 전 값` : null;
}

export function formatValue(value: number | null, unit: string): string {
  if (value === null) return "–";
  if (unit === "원") {
    return value.toLocaleString("ko-KR", { minimumFractionDigits: 1, maximumFractionDigits: 1 });
  }
  return value.toFixed(unit === "%p" ? 2 : 3).replace(/(\.\d{2})0$/, "$1");
}

/** 변화량: "▲ 2.5bp" / "▼ 25bp" / "변동 없음". 방향은 기호로도 적어 색에만 기대지 않는다. */
export function formatChange(change: number | null, unit: "bp" | "원"): string {
  if (change === null) return "–";
  if (change === 0) return "변동 없음";
  const magnitude = Math.abs(change);
  const text = Number.isInteger(magnitude) ? String(magnitude) : magnitude.toFixed(1);
  return `${change > 0 ? "▲" : "▼"} ${text}${unit}`;
}

export function formatRefreshedAt(iso: string | null): string {
  if (!iso) return "아직 없음";
  const d = new Date(iso);
  if (Number.isNaN(d.getTime())) return iso;
  return d.toLocaleString("ko-KR", {
    timeZone: "Asia/Seoul",
    month: "numeric",
    day: "numeric",
    hour: "2-digit",
    minute: "2-digit",
    hour12: false,
  });
}

/** 역전 구간 안에 드는 날짜만 고른다 (차트 음영용). dates 는 오름차순 YYYY-MM-DD. */
export function datesInRuns(dates: string[], runs: InversionRun[]): string[] {
  return dates.filter((d) => runs.some((r) => r.start <= d && d <= r.end));
}

/** 단위가 다른 지표는 한 축에 겹치지 않는다. 새로 고른 지표와 단위가 같은 것만 남긴다. */
export function toggleSelection(
  selected: string[],
  id: string,
  unitOf: (id: string) => "pct" | "krw",
  max: number,
): string[] {
  if (selected.includes(id)) {
    return selected.length > 1 ? selected.filter((s) => s !== id) : selected;
  }
  const sameUnit = selected.filter((s) => unitOf(s) === unitOf(id));
  return [...sameUnit, id].slice(-max);
}

/** 지표별 색 번호. 이미 고른 지표의 색은 그대로 두고, 새 지표에는 비어 있는 가장 앞 번호를 준다. */
export function assignSlots(
  prev: Record<string, number>,
  ids: string[],
  slotCount: number,
): Record<string, number> {
  const next: Record<string, number> = {};
  for (const id of ids) if (id in prev) next[id] = prev[id];
  for (const id of ids) {
    if (id in next) continue;
    const used = new Set(Object.values(next));
    next[id] = [...Array(slotCount).keys()].find((n) => !used.has(n)) ?? 0;
  }
  return next;
}

/** 수익률 곡선 표의 열: 모든 곡선·시점에 나오는 만기(년)를 짧은 것부터. */
export function curveTenorYears(curves: Curve[]): number[] {
  const years = curves.flatMap((c) => c.snapshots.flatMap((s) => s.points.map((p) => p.years)));
  return [...new Set(years)].sort((a, b) => a - b);
}

/** 만기(개월)를 "3개월" / "10년" 으로. 0 이하는 빈 칸. */
export function formatTenor(months: number): string {
  if (months <= 0) return "";
  return months < 12 ? `${months}개월` : `${months / 12}년`;
}

/** 저장된 값이 바뀌었는지 알아보는 표식. 바뀌면 시계열을 다시 받는다.
 *  마지막 갱신 시각만 보면, 갱신이 실패했거나 서버가 다른 DB 로 다시 떴을 때 옛 시계열이 남는다. */
export function dataVersion(status: RatesStatus | null): string {
  if (!status) return "";
  const sources = Object.entries(status.sync.sources)
    .map(([name, s]) => `${name}:${s.series_with_data}:${s.last_success_at ?? ""}`)
    .join("|");
  return `${status.sync.last_refresh_at ?? ""}|${status.sync.has_data}|${sources}`;
}
