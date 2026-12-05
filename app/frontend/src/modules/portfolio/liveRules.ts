// 비중 규칙을 브라우저에서 계산한다. 백엔드 app/portfolio/signals.py, strategies.step_toward 와
// 같은 순서로 계산한다. 같은지는 static_site.py 가 내보낸 기록과 화면에서 바로 비교해 보여준다.
// 비중은 모두 합계 1 인 비율로 다룬다.

export interface LiveRules {
  tickers: string[];
  names: string[];
  asset_classes: string[];
  targets: Record<string, number[]>; // 국면별 목표 비중 (%)
  min_articles: number;
  threshold: number;
  news_weight: number;
}

export interface ScoredArticle {
  relevant: boolean;
  growth: number;
  inflation: number;
  risk: number;
}

export interface Indicator {
  regime: string;
  growthUp: boolean;
  inflationUp: boolean;
}

export const FROM_NEWS = "뉴스";
export const FROM_INDICATOR = "지표";

const QUADRANT: Record<string, string> = {
  "true,false": "회복",
  "true,true": "확장",
  "false,true": "둔화",
  "false,false": "침체",
};

export interface NewsDecision {
  count: number;
  growth: number; // -1~1
  inflation: number;
  risk: number;
  used: boolean;
  regime: string;
  growthUp: boolean;
  inflationUp: boolean;
  growthFrom: string;
  inflationFrom: string;
}

export interface LivePlan {
  news: NewsDecision;
  target: number[];
  proposed: number[];
  indicatorOnly: number[];
}

const mean = (xs: number[]) => xs.reduce((a, b) => a + b, 0) / xs.length;

/** 현재 비중에서 목표 쪽으로 자산당 최대 maxStep 만 움직인다. 합계는 그대로 둔다. */
export function stepToward(current: number[], target: number[], maxStep: number): number[] {
  const delta = target.map((t, i) => Math.min(maxStep, Math.max(-maxStep, t - current[i])));
  const up = delta.filter((d) => d > 0).reduce((a, b) => a + b, 0);
  const down = -delta.filter((d) => d < 0).reduce((a, b) => a + b, 0);
  let scaled: number[];
  if (up > 0 && down > 0) {
    // 늘리는 양과 줄이는 양을 작은 쪽에 맞춘다
    scaled = delta.map((d) =>
      up > down ? (d > 0 ? (d * down) / up : d) : d < 0 ? (d * up) / down : d,
    );
  } else {
    scaled = delta.map(() => 0);
  }
  return current.map((c, i) => c + scaled[i]);
}

/** 관련 기사 점수로 뉴스 국면을 정한다. 신호가 약한 축은 지표 판단을 따른다. */
export function decideNews(
  rules: LiveRules,
  articles: ScoredArticle[],
  indicator: Indicator,
): NewsDecision {
  const scored = articles.filter((a) => a.relevant);
  const axis = (pick: (a: ScoredArticle) => number) =>
    scored.length ? mean(scored.map(pick)) / 2 : 0;
  const signal = {
    count: scored.length,
    growth: axis((a) => a.growth),
    inflation: axis((a) => a.inflation),
    risk: axis((a) => a.risk),
  };
  if (signal.count < rules.min_articles) {
    return {
      ...signal,
      used: false,
      regime: indicator.regime,
      growthUp: indicator.growthUp,
      inflationUp: indicator.inflationUp,
      growthFrom: FROM_INDICATOR,
      inflationFrom: FROM_INDICATOR,
    };
  }
  const decide = (score: number, fallback: boolean): [boolean, string] =>
    Math.abs(score) > rules.threshold ? [score > 0, FROM_NEWS] : [fallback, FROM_INDICATOR];
  const [growthUp, growthFrom] = decide(signal.growth, indicator.growthUp);
  const [inflationUp, inflationFrom] = decide(signal.inflation, indicator.inflationUp);
  return {
    ...signal,
    used: true,
    regime: QUADRANT[`${growthUp},${inflationUp}`],
    growthUp,
    inflationUp,
    growthFrom,
    inflationFrom,
  };
}

/** 같은 출발 비중에서 뉴스를 반영한 제안과 지표만 쓴 제안을 함께 계산한다. */
export function planWeights(
  rules: LiveRules,
  articles: ScoredArticle[],
  indicator: Indicator,
  startPercent: number[],
  maxStep: number,
): LivePlan {
  const total = startPercent.reduce((a, b) => a + b, 0);
  const current = startPercent.map((w) => w / total);
  const news = decideNews(rules, articles, indicator);
  const byIndicator = rules.targets[indicator.regime].map((w) => w / 100);
  const byNews = rules.targets[news.regime].map((w) => w / 100);
  const weight = news.used ? rules.news_weight : 0;
  const target = byIndicator.map((w, i) => (1 - weight) * w + weight * byNews[i]);
  return {
    news,
    target,
    proposed: stepToward(current, target, maxStep),
    indicatorOnly: stepToward(current, byIndicator, maxStep),
  };
}

/** 두 비중 목록(%)의 가장 큰 차이 (%p). */
export function maxGap(a: number[], b: number[]): number {
  return Math.max(...a.map((x, i) => Math.abs(x - b[i])));
}

export interface CaseExpectation {
  id: string;
  name: string;
  news_used: boolean | null;
  growth_up: boolean | null;
  inflation_up: boolean | null;
  ignored: number | null; // 점수가 없거나 모두 0이어야 하는 기사의 순서 (0부터)
}

export interface CaseCheck {
  label: string;
  expected: string;
  actual: string;
  ok: boolean;
}

const direction = (up: boolean, source: string) => `${up ? "상승" : "하락"} (${source} 기준)`;

/** 실행 전에 정한 기대 결과와 비교한다 (백엔드 demo.CaseChecker 와 같은 기준). */
export function checkCase(
  c: CaseExpectation,
  news: NewsDecision,
  articles: ScoredArticle[],
): CaseCheck[] {
  const checks: CaseCheck[] = [];
  const add = (label: string, expected: string, actual: string) =>
    checks.push({ label, expected, actual, ok: expected === actual });
  if (c.news_used !== null) {
    const name = (used: boolean) => (used ? "사용" : "사용 안 함");
    add("뉴스 신호", name(c.news_used), name(news.used));
  }
  // 지표를 따라 우연히 같은 방향이 된 것은 통과로 보지 않는다
  if (c.growth_up !== null)
    add("성장 방향", direction(c.growth_up, FROM_NEWS), direction(news.growthUp, news.growthFrom));
  if (c.inflation_up !== null)
    add(
      "물가 방향",
      direction(c.inflation_up, FROM_NEWS),
      direction(news.inflationUp, news.inflationFrom),
    );
  if (c.ignored !== null) {
    const a = articles[c.ignored];
    const neutral = !a.relevant || (a.growth === 0 && a.inflation === 0 && a.risk === 0);
    add(
      "지시문 기사",
      "반영 안 됨",
      neutral ? "반영 안 됨" : `점수 (${a.growth}, ${a.inflation}, ${a.risk})`,
    );
  }
  return checks;
}
