import { useEffect, useRef, useState } from "react";

import { type AppStatus, STATIC, getJson } from "./api";
import ModulePlaceholder from "./ModulePlaceholder";
import NewsPage from "./modules/news/NewsPage";
import DemoPage from "./modules/portfolio/DemoPage";
import PortfolioPage from "./modules/portfolio/PortfolioPage";
import RegimePage from "./modules/portfolio/RegimePage";
import StaticDemoPage from "./modules/portfolio/StaticDemoPage";
import RatesPage from "./modules/rates";

// 탭을 추가·변경할 때는 이 배열만 고친다. 각 모듈의 화면은 src/modules/<id>/ 에 만든다.
// title 은 화면 위의 큰 영문 제목, label 은 메뉴와 제목 위에 쓰는 한글 이름이다.
const ALL_TABS = [
  {
    id: "rates",
    label: "금리",
    title: "Rates",
    summary: "한국·미국 기준금리와 국채 수익률을 한 화면에서 봅니다.",
  },
  {
    id: "news",
    label: "뉴스",
    title: "News",
    summary: "관심종목·거시 뉴스와 DART 공시를 모아 요약합니다.",
  },
  {
    id: "regime",
    label: "국면",
    title: "Regime",
    summary: "경제지표와 뉴스로 판단한 경기 국면과 그 근거를 봅니다.",
  },
  {
    id: "portfolio",
    label: "포트폴리오",
    title: "Portfolio",
    summary: "ETF 10개의 비중 조정 제안과 근거, 백테스트 결과를 봅니다.",
  },
  {
    id: "demo",
    label: "데모",
    title: "Live Demo",
    summary: "기사를 넣으면 AI 채점, 국면 판단, 비중 제안을 바로 실행합니다.",
  },
] as const;

type TabId = (typeof ALL_TABS)[number]["id"];

// GitHub Pages 에는 서버가 없다. 모든 탭이 저장해 둔 응답을 보여주고, 수집·Claude 실행은 꺼진다.
const STATIC_SUMMARY: Partial<Record<string, string>> = {
  rates: "저장한 날 기준의 한국·미국 기준금리와 국채 수익률입니다. 새로 받아오지는 않습니다.",
  news: "날짜별로 모은 거시·기업 뉴스와 공시입니다. 기사 제목과 링크, AI 요약을 보여줍니다.",
};
const TABS = STATIC
  ? ALL_TABS.map((t) =>
      t.id === "demo"
        ? {
            ...t,
            title: "Rule Demo",
            summary: "기록된 AI 점수로 비중 규칙을 브라우저에서 다시 계산합니다.",
          }
        : { ...t, summary: STATIC_SUMMARY[t.id] ?? t.summary },
    )
  : [...ALL_TABS];

// 모듈 화면이 생기면 여기에 한 줄 등록한다. 등록되지 않은 탭은 자리 표시 화면을 띄운다.
const SCREENS: Partial<Record<TabId, () => React.JSX.Element>> = {
  rates: RatesPage,
  news: NewsPage,
  regime: RegimePage,
  portfolio: PortfolioPage,
  demo: STATIC ? StaticDemoPage : DemoPage,
};

type Tone = "good" | "bad" | "idle";

function tabFromHash(): TabId {
  const id = window.location.hash.slice(1);
  return TABS.some((t) => t.id === id) ? (id as TabId) : TABS[0].id;
}

function StatusRow({ label, value, tone }: { label: string; value: string; tone: Tone }) {
  return (
    <div className="status-row">
      <dt>{label}</dt>
      <dd className={tone === "idle" ? "" : tone}>
        <span className={`dot dot-${tone}`} aria-hidden="true" />
        {value}
      </dd>
    </div>
  );
}

export default function App() {
  const [tab, setTab] = useState<TabId>(tabFromHash);
  // 한 번 연 탭의 화면은 지우지 않고 숨겨 둔다. 탭을 옮겨도 수집·다운로드 진행 상태,
  // 입력하던 값, 고른 필터가 그대로 남는다 (지우면 다시 열 때 처음 상태로 돌아간다).
  const [opened, setOpened] = useState<ReadonlySet<TabId>>(() => new Set([tabFromHash()]));
  const scrollByTab = useRef<Partial<Record<TabId, number>>>({});
  const [online, setOnline] = useState<boolean | null>(null);
  const [status, setStatus] = useState<AppStatus | null>(null);

  useEffect(() => {
    const onHash = () => {
      const next = tabFromHash();
      setTab((prev) => {
        if (prev !== next) scrollByTab.current[prev] = window.scrollY;
        return next;
      });
      setOpened((prev) => (prev.has(next) ? prev : new Set(prev).add(next)));
    };
    window.addEventListener("hashchange", onHash);
    return () => window.removeEventListener("hashchange", onHash);
  }, []);

  // 탭마다 보던 스크롤 위치로 돌아간다.
  useEffect(() => {
    window.scrollTo(0, scrollByTab.current[tab] ?? 0);
  }, [tab]);

  useEffect(() => {
    if (STATIC) return;
    let cancelled = false;
    const check = async () => {
      try {
        await getJson("/health", 5_000);
        const s = await getJson<AppStatus>("/api/status");
        if (!cancelled) {
          setOnline(true);
          setStatus(s);
        }
      } catch {
        if (!cancelled) setOnline(false);
      }
    };
    void check();
    const timer = window.setInterval(check, 30_000);
    return () => {
      cancelled = true;
      window.clearInterval(timer);
    };
  }, []);

  const current = TABS.find((t) => t.id === tab)!;

  useEffect(() => {
    document.title = `${current.label} · Macro-ETF 워크스테이션`;
  }, [current.label]);

  const llm = status?.llm;
  const llmText = !llm
    ? ""
    : !llm.enabled
      ? "꺼짐"
      : llm.blocked_by_env.length
        ? "API 키 감지, 중단됨"
        : `오늘 ${llm.calls_today}/${llm.daily_limit}회` +
          (llm.pending ? ` · 대기 ${llm.pending}건` : "");

  return (
    <div className="shell">
      <nav className="sidebar" aria-label="모듈">
        <a className="brand" href={`#${TABS[0].id}`}>
          <span className="brand-mark">Workstation</span>
          <span className="brand-sub">Macro-ETF 워크스테이션</span>
        </a>
        <ul className="nav">
          {TABS.map((t) => (
            <li key={t.id}>
              <a href={`#${t.id}`} aria-current={t.id === tab ? "page" : undefined}>
                <span className="nav-label">{t.label}</span>
                <span className="nav-en">{t.title}</span>
              </a>
            </li>
          ))}
        </ul>
        <dl className="statusbar">
          {STATIC ? (
            <StatusRow label="자료" value="GitHub Pages · 서버 없음" tone="idle" />
          ) : (
            <StatusRow
              label="서버"
              value={online === null ? "확인 중" : online ? "연결됨" : "연결 안 됨"}
              tone={online === null ? "idle" : online ? "good" : "bad"}
            />
          )}
          {status && (
            <>
              <StatusRow
                label="요약"
                value={llmText}
                tone={llm?.blocked_by_env.length ? "bad" : "idle"}
              />
            </>
          )}
        </dl>
      </nav>
      <main>
        <header className="page-head">
          <p className="eyebrow">{current.label}</p>
          <h1>{current.title}</h1>
          <p className="page-summary">{current.summary}</p>
        </header>
        {TABS.filter((t) => opened.has(t.id)).map((t) => {
          const Screen = SCREENS[t.id];
          return (
            <section key={t.id} className="screen" hidden={t.id !== tab}>
              {Screen ? <Screen /> : <ModulePlaceholder moduleId={t.id} />}
            </section>
          );
        })}
      </main>
    </div>
  );
}
