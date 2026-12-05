import { SNAPSHOT_DAY, STATIC } from "../../api";
// 계산·변환만 하는 함수. 화면도 서버도 모른다.
import type { Blogger, Cluster, FilingTag, IndustryTrend, View } from "./api";

const KST = "Asia/Seoul";

/** 서버의 UTC 시각을 서울 시간 "11.26 15:30" 형태로. 오늘이면 "15:30". */
export function shortTime(iso: string, now: Date = new Date()): string {
  const d = new Date(iso);
  const day = (x: Date) => x.toLocaleDateString("ko-KR", { timeZone: KST });
  const time = d.toLocaleTimeString("ko-KR", {
    timeZone: KST,
    hour: "2-digit",
    minute: "2-digit",
    hour12: false,
  });
  if (day(d) === day(now)) return time;
  const md = d.toLocaleDateString("ko-KR", { timeZone: KST, month: "2-digit", day: "2-digit" });
  return `${md.replace(/\s/g, "").replace(/\.$/, "")} ${time}`;
}

/** 서울 날짜 YYYY-MM-DD */
/** 오늘(서울). 정적 페이지에서는 자료를 만든 날. */
export const todayKst = (): string => (STATIC && SNAPSHOT_DAY ? SNAPSHOT_DAY : kstDate());

export function kstDate(d: Date = new Date(), offsetDays = 0): string {
  const shifted = new Date(d.getTime() + offsetDays * 86_400_000);
  return shifted.toLocaleDateString("sv-SE", { timeZone: KST });
}

export const VIEW_LABELS: Record<View, string> = {
  macro: "거시",
  company: "기업",
  filings: "공시",
};

export const FILING_TAGS: { value: FilingTag; label: string }[] = [
  { value: "", label: "전체" },
  { value: "실적", label: "실적" },
  { value: "수주", label: "수주·공급계약" },
  { value: "주요사항", label: "주요사항" },
];

/** 서울 날짜 "YYYY-MM-DD" 를 delta 일 옮긴 날짜. */
export function shiftDay(day: string, delta: number): string {
  const [y, m, d] = day.split("-").map(Number);
  const moved = new Date(Date.UTC(y, m - 1, d + delta));
  return moved.toISOString().slice(0, 10);
}

/** "2026-11-26" -> "11월 26일 (목)" */
export function dayHeading(day: string): string {
  const [y, m, d] = day.split("-").map(Number);
  const weekday = new Date(Date.UTC(y, m - 1, d)).toLocaleDateString("ko-KR", {
    timeZone: "UTC",
    weekday: "short",
  });
  return `${m}월 ${d}일 (${weekday})`;
}

/** 뜨는 산업 한 줄 설명: "12건 · 3일 평균 5건보다 +7" */
export function trendText(t: IndustryTrend, previousDays: number): string {
  const diff = Math.round((t.count - t.previous_avg) * 10) / 10;
  const sign = diff > 0 ? "+" : "";
  return `${t.count}건 · ${previousDays}일 평균 ${t.previous_avg}건보다 ${sign}${diff}`;
}

/** 목록 순서를 한 칸 옮긴 새 배열. 범위를 벗어나면 그대로. */
export function move<T>(items: T[], index: number, delta: -1 | 1): T[] {
  const target = index + delta;
  if (target < 0 || target >= items.length) return items;
  const next = items.slice();
  [next[index], next[target]] = [next[target], next[index]];
  return next;
}

/** 쉼표로 구분한 입력을 목록으로. */
export function splitList(text: string): string[] {
  return text
    .split(/[,，]/)
    .map((s) => s.trim())
    .filter(Boolean);
}

export function emptyBlogger(): Blogger {
  return { name: "", url: "", note: "", tags: [], rss: "" };
}

/** 묶음의 대표 링크 (가장 최근 기사). */
export function primaryUrl(c: Cluster): string {
  return c.articles[0]?.url ?? "";
}

/** 화면의 "안 읽음 n" 표시용. */
export function unreadCount(clusters: Cluster[]): number {
  return clusters.filter((c) => !c.read).length;
}

/** 읽음 표시를 바꾼 목록. 하루 주요 뉴스 보기면 읽은 것을 바로 뺀다 (빈자리는 서버가 다시 채운다). */
export function applyRead(
  clusters: Cluster[],
  ids: number[],
  read: boolean,
  dropRead: boolean,
): Cluster[] {
  const next = clusters.map((c) => (ids.includes(c.id) ? { ...c, read } : c));
  return dropRead ? next.filter((c) => !c.read) : next;
}

/** 블로그 주소에서 사람이 알아볼 짧은 이름 (blog.naver.com/abc -> naver/abc). */
export function blogHost(url: string): string {
  try {
    const u = new URL(url);
    const host = u.hostname.replace(/^(www|m)\./, "");
    if (host === "blog.naver.com") return `naver/${u.pathname.split("/")[1] ?? ""}`;
    return host;
  } catch {
    return url;
  }
}
