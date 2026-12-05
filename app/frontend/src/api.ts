// 백엔드 호출은 이 파일을 거친다. 모듈별 화면은 src/modules/<모듈>/ 안에서 getJson 만 쓴다.

/** GitHub Pages 용 정적 빌드인가. 이때는 서버가 없고 data/ 아래 JSON 만 읽는다. */
export const STATIC = import.meta.env.MODE === "static";

/** 정적 페이지 자료를 만든 날 (서울). 이날을 '오늘'로 본다. 빌드할 때 VITE_SNAPSHOT_DATE 로 넣는다. */
export const SNAPSHOT_DAY: string = import.meta.env.VITE_SNAPSHOT_DATE ?? "";

/**
 * 정적 페이지에서 /api/... GET 요청이 읽을 파일. backend/app/static_export.py 의 static_key 와
 * 같은 규칙이다: 경로 + 이름순으로 정렬한 쿼리(디코딩한 값)를 FNV-1a 32비트로 줄인다.
 */
export function staticKey(path: string): string {
  const url = new URL(path, "http://local");
  const params = [...url.searchParams.entries()].sort((a, b) =>
    a[0] < b[0] ? -1 : a[0] > b[0] ? 1 : 0,
  );
  const canon = `${url.pathname}?${params.map(([k, v]) => `${k}=${v}`).join("&")}`;
  let hash = 0x811c9dc5;
  for (const byte of new TextEncoder().encode(canon)) {
    hash ^= byte;
    hash = Math.imul(hash, 0x01000193) >>> 0;
  }
  return `data/api/${hash.toString(16).padStart(8, "0")}.json`;
}

export async function getJson<T>(path: string, timeoutMs = 10_000): Promise<T> {
  const target = STATIC && path.startsWith("/api/") ? staticKey(path) : path;
  const res = await fetch(target, { signal: AbortSignal.timeout(timeoutMs) });
  if (!res.ok) throw new Error(`${path} 응답 ${res.status}`);
  return (await res.json()) as T;
}

export interface FeatureStatus {
  enabled: boolean;
  missing: string[];
}

export interface ModuleStatus {
  module: string;
  implemented: boolean;
  features: Record<string, FeatureStatus>;
}

export interface AppStatus {
  llm: {
    enabled: boolean;
    model: string;
    calls_today: number;
    daily_limit: number;
    pending: number;
    blocked_by_env: string[];
  };
}
