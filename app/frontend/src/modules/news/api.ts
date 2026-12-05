// 뉴스 화면의 서버 호출은 모두 이 파일에 둔다. 화면 컴포넌트는 여기 함수만 부른다.
import { STATIC, getJson } from "../../api";

export type View = "macro" | "company" | "filings";
export type SummaryStatus = "none" | "pending" | "done" | "disabled";
export type FilingTag = "" | "실적" | "수주" | "주요사항";

export interface Article {
  title: string;
  url: string;
  excerpt: string;
  publisher: string;
  published_at: string;
}

export interface NumberEvidence {
  value: string;
  sentence: string;
}

export interface Summary {
  lines: string[];
  facts: string[];
  opinions: string[];
  numbers: NumberEvidence[];
  dropped: number;
}

export interface Cluster {
  id: number;
  kind: "news" | "filing";
  title: string;
  section: "macro" | "company" | "";
  companies: string[];
  macros: string[];
  industries: string[];
  earnings: "서프라이즈" | "쇼크" | "";
  tag: string;
  form: string;
  important: boolean;
  picked: boolean;
  region: string;
  published_at: string;
  article_count: number;
  read: boolean;
  summary_status: SummaryStatus;
  summary: Summary | null;
  articles: Article[];
}

export interface ClusterFilter {
  view: View;
  industry: string;
  tag: FilingTag;
  picked_only: boolean;
  day: string; // YYYY-MM-DD (서울). 하루씩 본다
  unread_only: boolean;
}

export interface IndustryTrend {
  name: string;
  count: number;
  previous_avg: number;
  top_title: string;
  top_url: string;
}

export interface EarningsItem {
  cluster_id: number;
  label: "서프라이즈" | "쇼크" | "실적 공시";
  companies: string[];
  title: string;
  url: string;
  region: string;
  published_at: string;
}

export interface Trend {
  day: string;
  previous_days: number;
  industries: IndustryTrend[];
  earnings: EarningsItem[];
}

export interface Blogger {
  name: string;
  url: string;
  note: string;
  tags: string[];
  rss: string;
}

export interface BlogPost {
  title: string;
  link: string;
  published_at: string;
  is_new: boolean;
}

export interface BloggerCard {
  blogger: Blogger;
  rss_status: "ok" | "none" | "error" | "";
  has_new: boolean;
  posts: BlogPost[];
}

export interface BriefingItem {
  title: string;
  line: string;
  url: string;
  important: boolean;
}

export interface Briefing {
  day: string;
  created_at: string;
  sections: { heading: string; items: BriefingItem[] }[];
  text: string;
}

export interface SourceState {
  source: string;
  ok: boolean;
  detail: string;
  items: number;
  checked_at: string;
}

export interface Budget {
  calls_today: number;
  daily_limit: number;
  pending: number;
}

/** 서버가 422 로 돌려준 검증 오류를 사람이 읽을 문장으로 바꾼다. */
function errorText(status: number, body: unknown): string {
  const detail = (body as { detail?: unknown })?.detail;
  if (Array.isArray(detail)) {
    return detail
      .map(
        (d: { loc?: unknown[]; msg?: string }) => `${(d.loc ?? []).slice(1).join(".")}: ${d.msg}`,
      )
      .join("\n");
  }
  return `서버 응답 ${status}`;
}

async function sendJson<T>(method: "POST" | "PUT", path: string, body?: unknown): Promise<T> {
  const res = await fetch(path, {
    method,
    headers: { "Content-Type": "application/json" },
    body: body === undefined ? undefined : JSON.stringify(body),
    signal: AbortSignal.timeout(30_000),
  });
  const data: unknown = await res.json().catch(() => null);
  if (!res.ok) throw new Error(errorText(res.status, data));
  return data as T;
}

const BASE = "/api/news";

export const newsApi = {
  clusters(filter: ClusterFilter): Promise<Cluster[]> {
    const q = new URLSearchParams({
      view: filter.view,
      industry: filter.view === "company" ? filter.industry : "",
      tag: filter.view === "filings" ? filter.tag : "",
      picked_only: String(filter.picked_only),
      date_from: filter.day,
      date_to: filter.day,
      // 정적 페이지에는 읽음 기록이 없다
      unread_only: String(STATIC ? false : filter.unread_only),
    });
    return getJson<Cluster[]>(`${BASE}/clusters?${q}`);
  },
  markRead: (ids: number[], read: boolean) =>
    STATIC
      ? Promise.resolve({ updated: ids.length })
      : sendJson<{ updated: number }>("POST", `${BASE}/clusters/read`, { ids, read }),
  trends: (day: string) => getJson<Trend>(`${BASE}/trends?${new URLSearchParams({ day })}`),
  industries: () => getJson<string[]>(`${BASE}/industries`),
  collect: () => sendJson<{ running: boolean }>("POST", `${BASE}/collect`),
  sources: () => getJson<SourceState[]>(`${BASE}/sources`),
  budget: () => getJson<Budget>(`${BASE}/budget`),
  bloggers: () => getJson<BloggerCard[]>(`${BASE}/bloggers`),
  saveBloggers: (bloggers: Blogger[]) =>
    sendJson<BloggerCard[]>("PUT", `${BASE}/bloggers`, { bloggers }),
  refreshBloggers: () => sendJson<{ started: boolean }>("POST", `${BASE}/bloggers/refresh`),
  markBlogSeen: (url: string) =>
    sendJson<{ ok: boolean }>("POST", `${BASE}/bloggers/seen`, { url }),
  briefing: () => getJson<Briefing | null>(`${BASE}/briefing`),
  makeBriefing: () => sendJson<Briefing>("POST", `${BASE}/briefing`),
};
