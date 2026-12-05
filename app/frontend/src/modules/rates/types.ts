// /api/rates/* 응답 모양. backend/app/rates/service.py 와 맞춘다.

export interface SourceStatus {
  label: string;
  enabled: boolean;
  missing: string[];
  series_total: number;
  series_with_data: number;
  last_success_at: string | null;
  errors: { id: string; label: string; error: string }[];
}

export interface RatesStatus {
  module: string;
  implemented: boolean;
  features: Record<string, { enabled: boolean; missing: string[] }>;
  sync: {
    refreshing: boolean;
    last_refresh_at: string | null;
    has_data: boolean;
    schedule: string;
    sources: Record<string, SourceStatus>;
  };
}

export interface Indicator {
  id: string;
  label: string;
  group: "KR" | "US" | "AUX" | "INTL";
  group_label: string;
  unit: string;
  source: string;
  frequency: "D" | "M";
}

export interface Card extends Indicator {
  key: boolean;
  change_unit: "bp" | "원";
  value: number | null;
  date: string | null;
  stale_days: number | null;
  prev_date: string | null;
  change_prev: number | null;
  month_ago_date: string | null;
  change_1m: number | null;
}

export interface CurvePoint {
  series_id: string;
  tenor: string;
  years: number;
  value: number;
  date: string;
}

export interface CurveSnapshot {
  key: "today" | "m1" | "y1";
  label: string;
  date: string | null;
  points: CurvePoint[];
}

export interface Curve {
  country: "KR" | "US";
  label: string;
  snapshots: CurveSnapshot[];
}

export interface Overview {
  today: string;
  cards: Card[];
  curves: Curve[];
  indicators: Indicator[];
  inversion_labels: Record<string, string>;
}

export interface InversionRun {
  start: string;
  end: string;
}

export interface SeriesResponse {
  range: string;
  start: string;
  end: string;
  series: (Indicator & { points: [string, number][] })[];
  inversions: Record<string, InversionRun[]>;
}

export interface RefreshResult {
  started: boolean;
  reason: string | null;
  message: string;
}
