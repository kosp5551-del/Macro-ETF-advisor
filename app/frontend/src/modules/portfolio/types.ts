// 서버(backend/app/portfolio/schemas.py)와 같은 모양. 비중은 %, 수익률·낙폭은 비율(0.1 = 10%).

export interface MetricRow {
  strategy: string;
  annual_return: number;
  volatility: number;
  sharpe: number;
  max_drawdown: number;
  annual_turnover: number;
}

export interface PeriodTable {
  name: string;
  start: string;
  end: string;
  rows: MetricRow[];
}

export interface CurveSeries {
  name: string;
  points: [string, number][];
}

export interface Backtest {
  periods: PeriodTable[];
  holdout: PeriodTable;
  curve: CurveSeries[];
  split_date: string;
  cost_rate: number;
}

export interface RegimePoint {
  date: string;
  regime: string;
  signal: string;
}

export interface DayRange {
  first: string;
  latest: string;
  recorded: string[];
  backfilled?: string[]; // 나중에 채운 기록
  today?: string; // 정적 페이지를 만든 날. 이날까지만 고를 수 있다
}

export interface CurrentRegime {
  date: string;
  recorded: boolean; // false 면 나중에 지표만으로 계산했고 뉴스 값은 비어 있다
  backfill?: string; // 실행되지 않았던 날을 나중에 채운 기록이면 그 설명
  indicator_regime: string;
  news_regime: string;
  news_used: boolean;
  growth_from: string;
  inflation_from: string;
  news_count: number;
  news_growth: number;
  news_inflation: number;
  news_risk: number;
  last_observation: string;
  votes: { name: string; direction: number; vote: number }[];
  comment: string;
}

export interface RegimeInfo {
  day: string;
  current: CurrentRegime | null;
  history: RegimePoint[];
  tickers: string[];
  targets: { regime: string; weights: number[] }[];
}

export interface Citation {
  title: string;
  source: string;
  link: string;
}

export interface EtfProposal {
  ticker: string;
  name: string;
  asset_class: string;
  current: number;
  target: number | null;
  proposed: number;
  indicator_only: number;
  note: string;
  citations: Citation[];
}

export interface RecordRow {
  date: string;
  mode: string;
  indicator_regime: string;
  news_regime: string;
  news_count: number;
  max_change: number;
  news_effect: number;
}

export interface Proposal {
  date: string;
  recorded: boolean;
  held_from: string; // 기록이 없는 날에 유지한다고 본 제안의 날짜
  time: string;
  mode: string;
  headline: string;
  counter_scenario: string;
  etfs: EtfProposal[];
  issues: { title: string; explanation: string; citations: Citation[] }[];
  warnings: string[];
  records: RecordRow[];
  max_step: number;
  news_weight: number;
}

// ── 라이브 데모 (backend/app/portfolio/demo_schemas.py) ──

export type DemoStart = "latest" | "equal";

export interface DemoSetup {
  cases: { id: string; name: string; purpose: string; titles: string[] }[];
  max_titles: number;
  min_articles: number;
  threshold: number;
}

export interface DemoArticle {
  title: string;
  relevant: boolean;
  growth: number | null;
  inflation: number | null;
  risk: number | null;
  summary: string;
}

export interface DemoResult {
  model: string;
  seconds: number;
  warnings: string[];
  articles: DemoArticle[];
  relevant_count: number;
  news_used: boolean;
  axes: { name: string; score: number; up: boolean; decided_by: string }[];
  risk_score: number;
  indicator_regime: string;
  indicator_date: string;
  news_regime: string;
  start_label: string;
  etfs: EtfProposal[];
  news_effect: number;
  case_name: string | null;
  checks: { label: string; expected: string; actual: string; ok: boolean }[];
}

// ── 정적 페이지 데모 (backend/app/portfolio/static_site.py) ──
export interface StaticArticle {
  title: string;
  link: string;
  source: string;
  relevant: boolean;
  growth: number;
  inflation: number;
  risk: number;
}

export interface StaticScenario {
  id: string;
  kind: "case" | "day";
  name: string;
  note: string;
  model: string;
  recorded_at: string;
  max_step: number;
  articles: StaticArticle[];
  baseline: {
    label: string;
    indicator_regime: string;
    growth_up: boolean;
    inflation_up: boolean;
    indicator_date: string;
    weights: number[];
  };
  expected: { target: number[]; proposed: number[]; indicator_only: number[] };
}

export interface StaticDemo {
  rules: import("./liveRules").LiveRules;
  cases: (import("./liveRules").CaseExpectation & {
    purpose: string;
    titles: string[];
  })[];
  scenarios: StaticScenario[];
}
