// 실행: node --test frontend/src/modules/rates/
// Node 24+ 는 .ts 를 그대로 읽는다. 키가 없을 때 / API 가 실패할 때 화면이 무엇을 보여 주는지 검사한다.

import assert from "node:assert/strict";
import { test } from "node:test";

import {
  assignSlots,
  curveTenorYears,
  dataVersion,
  datesInRuns,
  deriveBanners,
  emptyReason,
  formatChange,
  formatTenor,
  formatValue,
  staleNote,
  toggleSelection,
} from "./viewState.ts";

function source(overrides = {}) {
  return {
    label: "출처",
    enabled: true,
    missing: [],
    series_total: 9,
    series_with_data: 9,
    last_success_at: "2026-11-26T07:00:00+00:00",
    errors: [],
    ...overrides,
  };
}

function status({ ecos = {}, fred = {}, ...sync } = {}) {
  return {
    module: "rates",
    implemented: true,
    features: {},
    sync: {
      refreshing: false,
      last_refresh_at: "2026-11-26T16:00:00+09:00",
      has_data: true,
      schedule: "평일 08:00 · 18:30 (KST)",
      sources: {
        ECOS: source({ label: "한국은행 ECOS", ...ecos }),
        FRED: source({ label: "미 세인트루이스 연준 FRED", series_total: 11, ...fred }),
      },
      ...sync,
    },
  };
}

const noKey = (name) => ({ enabled: false, missing: [name], series_with_data: 0 });
const card = (overrides = {}) => ({
  id: "KR_GOV_3Y",
  source: "ECOS",
  frequency: "D",
  unit: "%",
  value: null,
  stale_days: null,
  ...overrides,
});

test("정상일 때는 안내가 없다", () => {
  assert.deepEqual(deriveBanners(status(), false), []);
});

test("키가 둘 다 없으면: 어떤 값을 .env 에 채울지 알려 준다", () => {
  const s = status({
    has_data: false,
    last_refresh_at: null,
    ecos: noKey("ECOS_API_KEY"),
    fred: noKey("FRED_API_KEY"),
  });
  const banners = deriveBanners(s, false);
  assert.equal(banners.length, 1);
  assert.equal(banners[0].kind, "no-keys");
  assert.match(banners[0].lines[0], /ECOS_API_KEY, FRED_API_KEY/);
  assert.ok(!banners[0].lines.some((l) => l.includes("저장된 값")));
  assert.equal(emptyReason(card(), s), "키 없음");
  assert.equal(emptyReason(card({ source: "FRED" }), s), "키 없음");
});

test("키를 뺐어도 예전에 저장한 값이 있으면 그 사실을 알린다", () => {
  const s = status({ ecos: noKey("ECOS_API_KEY"), fred: noKey("FRED_API_KEY") });
  assert.ok(deriveBanners(s, false)[0].lines.some((l) => l.includes("저장된 값")));
});

test("키가 하나만 없으면: 그 출처만 꺼졌다고 알리고 나머지는 정상", () => {
  const s = status({ fred: noKey("FRED_API_KEY") });
  const banners = deriveBanners(s, false);
  assert.deepEqual(banners.map((b) => b.kind), ["partial-keys"]);
  assert.match(banners[0].title, /FRED/);
  assert.equal(emptyReason(card({ source: "FRED" }), s), "키 없음");
  // 한-미 금리 차처럼 두 출처가 다 필요한 지표도 키 없음으로 표시한다.
  assert.equal(emptyReason(card({ source: "ECOS·FRED" }), s), "키 없음");
});

test("API 가 실패했고 저장된 값이 있으면: 오류 내용 + 저장된 값을 본다는 안내", () => {
  const errors = [{ id: "KR_GOV_3Y", label: "국고채 3년", error: "ECOS 호출 실패: HTTP 503 (3회 시도)" }];
  const s = status({ ecos: { errors } });
  const banners = deriveBanners(s, false);
  assert.deepEqual(banners.map((b) => [b.kind, b.tone]), [["source-error", "error"]]);
  assert.match(banners[0].title, /ECOS 갱신 실패 \(1\/9개 지표\)/);
  assert.match(banners[0].lines[0], /HTTP 503/);
  assert.match(banners[0].lines[1], /마지막으로 저장된 값/);
});

test("API 가 처음부터 실패하면: 값 없음 안내와 '갱신 실패' 칸", () => {
  const errors = [{ id: "KR_BASE", label: "기준금리", error: "ECOS INFO-100: 인증키가 유효하지 않습니다." }];
  const s = status({ has_data: false, ecos: { errors, series_with_data: 0 } });
  const banners = deriveBanners(s, false);
  assert.match(banners[0].lines[0], /INFO-100/);
  assert.match(banners[0].lines[1], /저장된 값이 아직 없습니다/);
  assert.equal(emptyReason(card(), s), "갱신 실패");
  // 실패한 출처를 '채우는 중'이라고 잘못 말하지 않는다.
  assert.ok(!banners.some((b) => b.kind === "filling"));
});

test("키는 있고 아직 값이 없으면: 처음 채우는 중", () => {
  const s = status({ has_data: false, refreshing: true, ecos: { series_with_data: 0 }, fred: { series_with_data: 0 } });
  assert.deepEqual(deriveBanners(s, false).map((b) => b.kind), ["filling"]);
  assert.equal(emptyReason(card(), s), "수집 중");
});

test("서버 응답 자체가 실패하면: 서버 오류 안내 하나만", () => {
  const banners = deriveBanners(null, true);
  assert.deepEqual(banners.map((b) => [b.kind, b.tone]), [["server-error", "error"]]);
  assert.equal(emptyReason(card(), null), "값 없음");
});

test("기준일이 오래된 일별 값은 며칠 전 값인지 적는다", () => {
  assert.equal(staleNote(card({ stale_days: 1 })), null);
  assert.equal(staleNote(card({ stale_days: 4 })), null); // 연휴
  assert.equal(staleNote(card({ stale_days: 6 })), "6일 전 값");
  assert.equal(staleNote(card({ stale_days: 40, frequency: "M" })), null);
});

test("값과 변화량 표기", () => {
  assert.equal(formatValue(3.725, "%"), "3.725");
  assert.equal(formatValue(3.25, "%"), "3.25");
  assert.equal(formatValue(-0.75, "%p"), "-0.75");
  assert.equal(formatValue(1343.9, "원"), "1,343.9");
  assert.equal(formatValue(null, "%"), "–");
  assert.equal(formatChange(2.5, "bp"), "▲ 2.5bp");
  assert.equal(formatChange(-25, "bp"), "▼ 25bp");
  assert.equal(formatChange(0, "bp"), "변동 없음");
  assert.equal(formatChange(null, "bp"), "–");
  assert.equal(formatChange(-3.2, "원"), "▼ 3.2원");
});

test("역전 구간에 드는 날짜만 음영 대상", () => {
  const dates = ["2026-09-29", "2026-09-30", "2026-10-01", "2026-11-20"];
  const runs = [{ start: "2026-09-01", end: "2026-09-30" }, { start: "2026-11-20", end: "2026-11-26" }];
  assert.deepEqual(datesInRuns(dates, runs), ["2026-09-29", "2026-09-30", "2026-11-20"]);
  assert.deepEqual(datesInRuns(dates, []), []);
});

test("지표 고르기: 단위가 다른 것은 한 축에 섞지 않는다", () => {
  const unitOf = (id) => (id === "USD_KRW" ? "krw" : "pct");
  assert.deepEqual(toggleSelection(["A"], "B", unitOf, 5), ["A", "B"]);
  assert.deepEqual(toggleSelection(["A", "B"], "A", unitOf, 5), ["B"]);
  assert.deepEqual(toggleSelection(["A"], "A", unitOf, 5), ["A"]); // 마지막 하나는 남긴다
  assert.deepEqual(toggleSelection(["A", "B"], "USD_KRW", unitOf, 5), ["USD_KRW"]);
  assert.deepEqual(toggleSelection(["USD_KRW"], "A", unitOf, 5), ["A"]);
  assert.deepEqual(toggleSelection(["A", "B"], "C", unitOf, 2), ["B", "C"]);
});

test("색 번호: 남은 지표의 색은 바뀌지 않고, 새 지표는 빈 번호를 받는다", () => {
  const first = assignSlots({}, ["A", "B", "C"], 5);
  assert.deepEqual(first, { A: 0, B: 1, C: 2 });
  const dropped = assignSlots(first, ["A", "C"], 5);
  assert.deepEqual(dropped, { A: 0, C: 2 });
  assert.deepEqual(assignSlots(dropped, ["A", "C", "D"], 5), { A: 0, C: 2, D: 1 });
});

test("수익률 곡선 표의 만기 열과 표기", () => {
  const curves = [
    { country: "KR", label: "", snapshots: [{ key: "today", label: "", date: null, points: [{ years: 10 }, { years: 1 }] }] },
    { country: "US", label: "", snapshots: [{ key: "today", label: "", date: null, points: [{ years: 0.25 }, { years: 10 }] }] },
  ];
  assert.deepEqual(curveTenorYears(curves), [0.25, 1, 10]);
  assert.deepEqual([0, 3, 12, 120].map(formatTenor), ["", "3개월", "1년", "10년"]);
});

test("시계열을 다시 받는 표식: 갱신 시각이 그대로여도 저장된 값이 바뀌면 달라진다", () => {
  const empty = status({ has_data: false, last_refresh_at: null, ecos: { series_with_data: 0, last_success_at: null } });
  const filled = status({ has_data: true, last_refresh_at: null, ecos: { series_with_data: 7, last_success_at: null } });
  assert.notEqual(dataVersion(empty), dataVersion(filled));
  assert.equal(dataVersion(filled), dataVersion(structuredClone(filled)));
  assert.equal(dataVersion(null), "");
});
