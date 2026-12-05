import { useEffect, useState } from "react";

import { type Blogger, type BloggerCard, newsApi } from "./api";
import { blogHost, emptyBlogger, move, shortTime, splitList } from "./format";

// 이웃 블로거 바로가기. 카드를 누르면 새 탭으로 블로그가 열린다.
// RSS 가 되는 블로그만 최근 글 3개를 보여준다 (제목·날짜·링크만).
export default function BloggerPanel() {
  const [cards, setCards] = useState<BloggerCard[] | null>(null);
  const [editing, setEditing] = useState<Blogger[] | null>(null);
  const [error, setError] = useState("");

  useEffect(() => {
    let cancelled = false;
    newsApi
      .bloggers()
      .then((c) => !cancelled && setCards(c))
      .catch(() => !cancelled && setError("블로거 목록을 가져오지 못했습니다."));
    return () => {
      cancelled = true;
    };
  }, []);

  const seen = (url: string) => {
    setCards((prev) =>
      prev?.map((c) =>
        c.blogger.url === url
          ? { ...c, has_new: false, posts: c.posts.map((p) => ({ ...p, is_new: false })) }
          : c,
      ) ?? prev,
    );
    void newsApi.markBlogSeen(url).catch(() => undefined);
  };

  const save = async () => {
    if (!editing) return;
    setError("");
    try {
      setCards(await newsApi.saveBloggers(editing));
      setEditing(null);
      void newsApi.refreshBloggers().catch(() => undefined);
    } catch (e) {
      setError(e instanceof Error ? e.message : String(e));
    }
  };

  const update = (i: number, patch: Partial<Blogger>) =>
    setEditing((prev) => prev && prev.map((b, j) => (j === i ? { ...b, ...patch } : b)));

  return (
    <aside className="nw-side" aria-label="블로거">
      <header className="nw-side-head">
        <h2>블로거</h2>
        {editing ? (
          <span className="nw-actions">
            <button type="button" onClick={save}>
              저장
            </button>
            <button type="button" className="nw-link-btn" onClick={() => setEditing(null)}>
              취소
            </button>
          </span>
        ) : (
          <button
            type="button"
            className="nw-link-btn"
            onClick={() => setEditing((cards ?? []).map((c) => ({ ...c.blogger })))}
          >
            편집
          </button>
        )}
      </header>
      {error && <p className="nw-error">{error}</p>}

      {editing ? (
        <div className="nw-blog-edit">
          {editing.map((b, i) => (
            <fieldset key={i} className="nw-blog-row">
              <input
                aria-label="이름"
                placeholder="이름"
                value={b.name}
                onChange={(e) => update(i, { name: e.target.value })}
              />
              <input
                aria-label="블로그 주소"
                placeholder="https://blog.naver.com/아이디"
                value={b.url}
                onChange={(e) => update(i, { url: e.target.value })}
              />
              <input
                aria-label="메모"
                placeholder="메모"
                value={b.note}
                onChange={(e) => update(i, { note: e.target.value })}
              />
              <input
                aria-label="분류 태그"
                placeholder="태그 (쉼표로 구분)"
                value={b.tags.join(", ")}
                onChange={(e) => update(i, { tags: splitList(e.target.value) })}
              />
              <div className="nw-row-buttons">
                <button type="button" onClick={() => setEditing(move(editing, i, -1))} aria-label="위로">
                  ↑
                </button>
                <button type="button" onClick={() => setEditing(move(editing, i, 1))} aria-label="아래로">
                  ↓
                </button>
                <button
                  type="button"
                  className="nw-danger"
                  onClick={() => setEditing(editing.filter((_, j) => j !== i))}
                >
                  삭제
                </button>
              </div>
            </fieldset>
          ))}
          <button type="button" onClick={() => setEditing([...editing, emptyBlogger()])}>
            + 블로거 추가
          </button>
          <p className="nw-muted nw-small">
            목록은 config/bloggers.yaml 에 저장됩니다. 네이버 블로그는 RSS 를 robots.txt 가 막고 있어
            바로가기만 됩니다.
          </p>
        </div>
      ) : !cards ? (
        <p className="nw-muted">불러오는 중</p>
      ) : cards.length === 0 ? (
        <p className="nw-muted nw-small">"편집" 을 눌러 이웃 블로거를 추가하세요.</p>
      ) : (
        <ul className="nw-blogs">
          {cards.map((c) => (
            <li key={c.blogger.url} className="nw-blog">
              <a
                className="nw-blog-link"
                href={c.blogger.url}
                target="_blank"
                rel="noopener noreferrer"
                onClick={() => seen(c.blogger.url)}
              >
                <strong>{c.blogger.name}</strong>
                {c.has_new && <span className="nw-chip nw-chip-alert">새 글</span>}
                <span className="nw-muted nw-small">{blogHost(c.blogger.url)}</span>
              </a>
              {(c.blogger.note || c.blogger.tags.length > 0) && (
                <p className="nw-small">
                  {c.blogger.tags.map((t) => (
                    <span key={t} className="nw-chip">
                      {t}
                    </span>
                  ))}{" "}
                  {c.blogger.note}
                </p>
              )}
              {c.posts.length > 0 && (
                <ul className="nw-posts">
                  {c.posts.map((p) => (
                    <li key={p.link}>
                      <a
                        href={p.link}
                        target="_blank"
                        rel="noopener noreferrer"
                        onClick={() => seen(c.blogger.url)}
                      >
                        {p.is_new && <span className="nw-dot" aria-label="새 글" />}
                        {p.title}
                      </a>
                      <time dateTime={p.published_at} className="nw-muted nw-small">
                        {" "}
                        {shortTime(p.published_at)}
                      </time>
                    </li>
                  ))}
                </ul>
              )}
              {c.rss_status === "error" && (
                <p className="nw-muted nw-small">최근 글을 가져오지 못했습니다.</p>
              )}
            </li>
          ))}
        </ul>
      )}
    </aside>
  );
}
