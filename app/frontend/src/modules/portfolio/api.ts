import { STATIC, getJson } from "../../api";
import type {
  Backtest,
  DayRange,
  DemoResult,
  DemoSetup,
  DemoStart,
  Proposal,
  RegimeInfo,
  StaticDemo,
} from "./types";

// 백테스트와 국면 이력은 앱을 켠 뒤 처음 부를 때 한 번 계산하므로 넉넉히 기다린다.
const COMPUTE_TIMEOUT_MS = 90_000;

// 정적 페이지에서는 static_site.py 가 만든 data/ 아래 파일을 읽는다 (상대 경로).
const staticFile = (name: string) => `data/${name}.json`;

export const fetchBacktest = () =>
  getJson<Backtest>(
    STATIC ? staticFile("backtest") : "/api/portfolio/backtest",
    COMPUTE_TIMEOUT_MS,
  );
const dayQuery = (day: string | null) => (day ? `?day=${encodeURIComponent(day)}` : "");

export const fetchDays = () =>
  getJson<DayRange>(STATIC ? staticFile("days") : "/api/portfolio/days");

export const fetchRegime = (day: string | null) =>
  getJson<RegimeInfo>(
    STATIC ? staticFile(`regime/${day ?? "latest"}`) : `/api/portfolio/regime${dayQuery(day)}`,
    COMPUTE_TIMEOUT_MS,
  );

export const fetchProposal = (day: string | null) =>
  getJson<Proposal>(
    STATIC ? staticFile(`proposal/${day ?? "latest"}`) : `/api/portfolio/proposal${dayQuery(day)}`,
  );

export const fetchStaticDemo = () => getJson<StaticDemo>(staticFile("demo"));

export const fetchDemoSetup = () => getJson<DemoSetup>("/api/portfolio/demo");

/** 뉴스 탭이 고른 그날의 거시 뉴스 제목. 뉴스 모듈 코드가 아니라 공개된 API 만 쓴다. */
export async function fetchHeadlines(day: string, limit: number): Promise<string[]> {
  const query = new URLSearchParams({
    view: "macro",
    date_from: day,
    date_to: day,
    limit: String(limit),
  });
  const rows = await getJson<{ title: string }[]>(`/api/news/clusters?${query}`);
  return rows.map((r) => r.title.replace(/\s+/g, " ").trim()).filter(Boolean);
}

/** 데모를 한 번 실행한다. 실패하면 서버가 알려준 이유를 오류 메시지로 넘긴다. */
export async function runDemo(
  titles: string[],
  start: DemoStart,
  day: string | null,
): Promise<DemoResult> {
  const res = await fetch("/api/portfolio/demo", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ titles, start, day }),
    signal: AbortSignal.timeout(150_000), // 서버의 Claude 제한 시간(90초)과 로그인 확인보다 길게
  });
  if (!res.ok) {
    const body = (await res.json().catch(() => null)) as {
      detail?: unknown;
    } | null;
    throw new Error(
      typeof body?.detail === "string" ? body.detail : `입력을 확인하세요 (응답 ${res.status}).`,
    );
  }
  return (await res.json()) as DemoResult;
}
