import { STATIC, getJson } from "../../api";
import type { Overview, RatesStatus, RefreshResult, SeriesResponse } from "./types";

export const fetchStatus = () => getJson<RatesStatus>("/api/rates/status");
export const fetchOverview = () => getJson<Overview>("/api/rates/overview");

const seriesUrl = (ids: string[], range: string) =>
  `/api/rates/series?ids=${ids.join(",")}&range=${range}`;

// 정적 페이지는 지표 하나씩 저장해 두었으므로 따로 읽어 합친다 (역전 구간은 모두 같다).
export async function fetchSeries(ids: string[], range: string): Promise<SeriesResponse> {
  if (!STATIC) return getJson<SeriesResponse>(seriesUrl(ids, range), 20_000);
  const parts = await Promise.all(ids.map((id) => getJson<SeriesResponse>(seriesUrl([id], range))));
  return { ...parts[0], series: parts.flatMap((p) => p.series) };
}

// 셸의 api.ts 에는 GET(getJson)만 있다. 새로고침은 상태를 바꾸는 요청이라 POST 로 보낸다.
export async function requestRefresh(): Promise<RefreshResult> {
  const res = await fetch("/api/rates/refresh", {
    method: "POST",
    signal: AbortSignal.timeout(10_000),
  });
  if (!res.ok) throw new Error(`/api/rates/refresh 응답 ${res.status}`);
  return (await res.json()) as RefreshResult;
}
