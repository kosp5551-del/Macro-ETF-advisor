import { useEffect, useState } from "react";

import { fetchDays, fetchDemoSetup, fetchHeadlines, runDemo } from "./api";
import { seoulToday, splitTitles } from "./calc";
import DayPicker from "./DayPicker";
import DemoResultView from "./DemoResultView";
import "./portfolio.css";
import type { DemoResult, DemoStart } from "./types";
import { useLoad } from "./useLoad";

function Elapsed() {
  const [seconds, setSeconds] = useState(0);
  useEffect(() => {
    const timer = window.setInterval(() => setSeconds((s) => s + 1), 1000);
    return () => window.clearInterval(timer);
  }, []);
  return <span aria-hidden="true">{seconds}초</span>;
}

const message = (e: unknown) => (e instanceof Error ? e.message : "알 수 없는 오류");

/** 데모 탭: 기사 제목을 넣고 AI 채점부터 비중 제안까지 바로 실행한다. */
export default function DemoPage() {
  const { data: setup, failed } = useLoad(fetchDemoSetup, undefined);
  const { data: range } = useLoad(fetchDays, undefined);
  const [picked, setPicked] = useState<string | null>(null);
  const [fromNews, setFromNews] = useState(false); // 입력이 뉴스 탭에서 온 것인지
  const [text, setText] = useState("");
  const [note, setNote] = useState("");
  const [start, setStart] = useState<DemoStart>("latest");
  const [busy, setBusy] = useState<"news" | "run" | null>(null);
  const [error, setError] = useState("");
  const [result, setResult] = useState<DemoResult | null>(null);

  if (failed) return <p className="bad">데모 설정을 불러오지 못했습니다.</p>;
  if (!setup) return <p className="note">불러오는 중</p>;

  const today = seoulToday();
  const day = picked ?? range?.latest ?? today;
  const titles = splitTitles(text);
  const tooMany = titles.length > setup.max_titles;

  // 입력이 바뀌면 예전 결과를 지운다. 새 입력의 결과로 잘못 읽지 않게 하기 위해서다.
  const fill = (next: string, nextNote: string, news = false) => {
    setText(next);
    setFromNews(news);
    setNote(nextNote);
    setResult(null);
    setError("");
  };

  // 날짜를 바꾸면 다른 날의 뉴스와 지표가 섞이지 않게 가져온 뉴스와 예전 결과를 지운다.
  const changeDay = (next: string) => {
    setPicked(next);
    if (fromNews) fill("", "");
    setResult(null);
    setError("");
  };

  const loadNews = async () => {
    setBusy("news");
    setError("");
    try {
      const news = await fetchHeadlines(day, setup.max_titles);
      if (news.length === 0) {
        const hint =
          day === today ? "뉴스 탭에서 '지금 수집'을 누르거나 " : "";
        setError(`${day}의 거시 뉴스가 없습니다. ${hint}다른 날짜를 고르세요.`);
      } else {
        const text = news.join("\n");
        fill(text, `뉴스 탭에서 ${day} 거시 뉴스 ${news.length}건을 가져왔습니다.`, true);
      }
    } catch (e) {
      setError(`뉴스를 불러오지 못했습니다. ${message(e)}`);
    } finally {
      setBusy(null);
    }
  };

  const run = async () => {
    setBusy("run");
    setError("");
    setResult(null);
    try {
      setResult(await runDemo(titles, start, range ? day : null));
    } catch (e) {
      setError(`실행하지 못해 비중을 계산하지 않았습니다. ${message(e)}`);
    } finally {
      setBusy(null);
    }
  };

  return (
    <div className="pf">
      <p className="note">
        교육·연구용이며 투자 조언이 아닙니다. 결과는 저장하지 않아 매일 쌓는 제안 기록에 섞이지
        않습니다.
      </p>
      <section className="pf-panel">
        <h2>기사 입력</h2>
        <DayPicker day={day} range={range} disabled={busy !== null} onChange={changeDay} />
        {range && (
          <p className="note">
            고른 날까지의 지표와 제안 비중에서 시작합니다. 그보다 뒤의 기록은 쓰지 않습니다.
          </p>
        )}
        {day < today && (
          <p className="pf-warning">
            주의: 지난 날짜의 결과는 지금 다시 계산한 것이며 당시 기록이 아닙니다. AI가 이후에
            일어난 일을 알고 있을 수 있어 성과 검증에는 쓸 수 없습니다.
          </p>
        )}
        <div className="pf-buttons">
          <button disabled={busy !== null} onClick={loadNews}>
            {busy === "news" ? "가져오는 중" : `${day === today ? "오늘" : day} 뉴스 가져오기`}
          </button>
          <span className="note">가상 예시</span>
          {setup.cases.map((c) => (
            <button
              key={c.id}
              disabled={busy !== null}
              aria-pressed={text === c.titles.join("\n")}
              onClick={() => fill(c.titles.join("\n"), `가상의 기사입니다. ${c.purpose}`)}
            >
              {c.name}
            </button>
          ))}
        </div>
        <label className="pf-field">
          <span>
            기사 제목 (한 줄에 하나, 최대 {setup.max_titles}건) · 현재 {titles.length}건
          </span>
          <textarea
            rows={12}
            value={text}
            disabled={busy !== null}
            placeholder="예: 미국 소비자물가 상승률 예상치 웃돌아"
            onChange={(e) => fill(e.target.value, "")}
          />
        </label>
        {note && <p className="note">{note}</p>}
        {tooMany && (
          <p className="pf-warning">주의: {setup.max_titles}건까지만 넣을 수 있습니다.</p>
        )}
        <div className="pf-buttons">
          <label>
            출발 비중{" "}
            <select
              value={start}
              disabled={busy !== null}
              onChange={(e) => {
                setStart(e.target.value as DemoStart);
                setResult(null);
              }}
            >
              <option value="latest">최근 제안 비중</option>
              <option value="equal">동일비중 (각 10%)</option>
            </select>
          </label>
          <button
            className="pf-primary"
            disabled={busy !== null || titles.length === 0 || tooMany}
            onClick={run}
          >
            AI로 분석하고 비중 계산
          </button>
          {busy === "run" && (
            <span role="status">
              Claude가 기사를 채점하고 있습니다 <Elapsed />
            </span>
          )}
        </div>
        {error && (
          <p className="bad" role="alert">
            {error}
          </p>
        )}
      </section>
      {result && <DemoResultView result={result} setup={setup} />}
    </div>
  );
}
