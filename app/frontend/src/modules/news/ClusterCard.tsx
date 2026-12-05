import type { Cluster } from "./api";
import { shortTime } from "./format";

interface Props {
  cluster: Cluster;
  onRead: (id: number, read: boolean) => void;
}

// 묶음(같은 사건) 하나. 요약이 없으면 원문 제목·링크만 보여준다.
export default function ClusterCard({ cluster: c, onRead }: Props) {
  const openArticle = () => {
    if (!c.read) onRead(c.id, true);
  };

  return (
    <article className={`nw-card${c.read ? " nw-read" : ""}${c.important || c.earnings ? " nw-important" : ""}`}>
      <header className="nw-card-head">
        <div className="nw-chips">
          {c.earnings === "서프라이즈" && <span className="nw-chip nw-chip-good">어닝 서프라이즈</span>}
          {c.earnings === "쇼크" && <span className="nw-chip nw-chip-alert">어닝 쇼크</span>}
          {c.kind === "filing" && c.form && <span className="nw-chip">{c.form}</span>}
          {c.tag && <span className="nw-chip nw-chip-tag">{c.tag}</span>}
          {c.region === "US" && <span className="nw-chip">미국</span>}
          {c.companies.slice(0, 4).map((s) => (
            <span key={s} className="nw-chip nw-chip-company">
              {s}
            </span>
          ))}
          {c.industries.map((s) => (
            <span key={s} className="nw-chip nw-chip-industry">
              {s}
            </span>
          ))}
          {c.macros.map((m) => (
            <span key={m} className="nw-chip">
              {m}
            </span>
          ))}
        </div>
        <time dateTime={c.published_at} className="nw-time">
          {shortTime(c.published_at)}
        </time>
      </header>

      <h3 className="nw-title">
        <a href={c.articles[0]?.url} target="_blank" rel="noopener noreferrer" onClick={openArticle}>
          {c.title}
        </a>
      </h3>

      {c.summary_status === "done" && c.summary ? (
        <div className="nw-summary">
          <ul className="nw-lines">
            {c.summary.lines.map((line, i) => (
              <li key={i}>{line}</li>
            ))}
          </ul>
          {(c.summary.facts.length > 0 || c.summary.opinions.length > 0) && (
            <div className="nw-split">
              <div>
                <h4>사실</h4>
                <ul>
                  {c.summary.facts.length ? (
                    c.summary.facts.map((f, i) => <li key={i}>{f}</li>)
                  ) : (
                    <li className="nw-muted">없음</li>
                  )}
                </ul>
              </div>
              <div>
                <h4>기자·애널리스트 의견</h4>
                <ul>
                  {c.summary.opinions.length ? (
                    c.summary.opinions.map((o, i) => <li key={i}>{o}</li>)
                  ) : (
                    <li className="nw-muted">없음</li>
                  )}
                </ul>
              </div>
            </div>
          )}
          {c.summary.numbers.length > 0 && (
            <details className="nw-numbers">
              <summary>숫자의 원문 문장 {c.summary.numbers.length}개</summary>
              <dl>
                {c.summary.numbers.map((n) => (
                  <div key={n.value}>
                    <dt>{n.value}</dt>
                    <dd>“{n.sentence}”</dd>
                  </div>
                ))}
              </dl>
            </details>
          )}
          {c.summary.dropped > 0 && (
            <p className="nw-muted nw-small">
              원문에 없는 숫자가 들어간 요약 {c.summary.dropped}줄을 뺐습니다.
            </p>
          )}
        </div>
      ) : c.summary_status === "pending" ? (
        <p className="nw-muted nw-small">요약 대기 중</p>
      ) : c.summary_status === "disabled" ? (
        <p className="nw-muted nw-small">요약 꺼짐 (LLM_ENABLED=false)</p>
      ) : null}

      <footer className="nw-card-foot">
        <details>
          <summary>
            원문 {c.article_count}건
            {c.articles[0]?.publisher ? ` · ${c.articles[0].publisher}` : ""}
          </summary>
          <ul className="nw-articles">
            {c.articles.map((a) => (
              <li key={a.url}>
                <a href={a.url} target="_blank" rel="noopener noreferrer" onClick={openArticle}>
                  {a.title}
                </a>
                <span className="nw-muted">
                  {" "}
                  {a.publisher} · {shortTime(a.published_at)}
                </span>
                {a.excerpt && <p className="nw-excerpt">{a.excerpt}</p>}
              </li>
            ))}
          </ul>
        </details>
        <label className="nw-readbox">
          <input type="checkbox" checked={c.read} onChange={(e) => onRead(c.id, e.target.checked)} />
          읽음
        </label>
      </footer>
    </article>
  );
}
