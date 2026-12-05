"""오늘의 비중 조정 제안 페이지 (HTML 한 파일). 기사와 AI 문장은 모두 이스케이프한다."""
import re
from html import escape

from .. import config as c

CSS = """
:root{color-scheme:light;--page:#f9f9f7;--surface:#fcfcfb;--ink:#0b0b0b;--ink2:#52514e;--muted:#898781;
--grid:#e1e0d9;--axis:#c3c2b7;--border:rgba(11,11,11,.10);--blue:#2a78d6;--red:#e34948;--soft:#eef4fc;--warn:#fff6e0}
@media (prefers-color-scheme:dark){:root:not([data-theme="light"]){color-scheme:dark;--page:#0d0d0d;--surface:#1a1a19;
--ink:#f0efec;--ink2:#c3c2b7;--muted:#898781;--grid:#2c2c2a;--axis:#383835;--border:rgba(255,255,255,.10);
--blue:#3987e5;--red:#e66767;--soft:#1d2733;--warn:#33290f}}
:root[data-theme="dark"]{color-scheme:dark;--page:#0d0d0d;--surface:#1a1a19;--ink:#f0efec;--ink2:#c3c2b7;--muted:#898781;
--grid:#2c2c2a;--axis:#383835;--border:rgba(255,255,255,.10);--blue:#3987e5;--red:#e66767;--soft:#1d2733;--warn:#33290f}
*{box-sizing:border-box}
body{margin:0;background:var(--page);color:var(--ink);font:15px/1.65 system-ui,-apple-system,"Segoe UI","Malgun Gothic",sans-serif}
main{max-width:1000px;margin:0 auto;padding:28px 16px 64px}
h1{font-size:25px;margin:0 0 2px}h2{font-size:18px;margin:34px 0 8px}h3{font-size:15px;margin:0 0 6px}
p{margin:6px 0}.sub{color:var(--ink2)}.muted{color:var(--muted)}a{color:var(--blue)}
.card{background:var(--surface);border:1px solid var(--border);border-radius:10px;padding:16px;margin:10px 0}
.ai{background:var(--soft)}.warn{background:var(--warn)}
.tag{display:inline-block;font-size:12px;padding:1px 8px;border-radius:10px;border:1px solid var(--border);color:var(--ink2);margin-left:6px;vertical-align:2px}
.grid2{display:grid;grid-template-columns:repeat(auto-fit,minmax(280px,1fr));gap:10px}
.big{font-size:22px;font-weight:700}
.kv{display:flex;justify-content:space-between;gap:12px;border-bottom:1px solid var(--grid);padding:4px 0;font-size:14px}
.kv:last-child{border-bottom:0}
.scroll{overflow-x:auto}
table{border-collapse:collapse;width:100%;font-size:14px;font-variant-numeric:tabular-nums}
th,td{padding:8px 8px;text-align:left;border-bottom:1px solid var(--grid);vertical-align:top}
thead th{color:var(--ink2);font-weight:600;border-bottom:1px solid var(--axis);white-space:nowrap}
td.n{text-align:right;white-space:nowrap}
.bars{width:150px;min-width:150px}
.bar{height:7px;border-radius:0 4px 4px 0;margin:3px 0}
.bar.cur{background:var(--axis)}.bar.new{background:var(--blue)}
.up{color:var(--blue);font-weight:600}.down{color:var(--red);font-weight:600}
.score{display:grid;grid-template-columns:64px 1fr 52px;align-items:center;gap:8px;margin:6px 0;font-size:14px}
.track{position:relative;height:10px;background:var(--grid);border-radius:5px}
.track .mid{position:absolute;left:50%;top:-3px;bottom:-3px;width:1px;background:var(--ink2)}
.track .th{position:absolute;top:0;bottom:0;width:1px;background:var(--muted);opacity:.6}
.track .fill{position:absolute;top:0;bottom:0;background:var(--blue);border-radius:5px}
.cite{font-size:12px;margin-left:3px;white-space:nowrap}
.issues{display:grid;gap:10px;margin:10px 0}
.issue{display:grid;grid-template-columns:56px 1fr;gap:6px 18px;background:var(--surface);border:1px solid var(--border);
border-radius:10px;padding:22px 24px}
.issue .num{font-size:26px;font-weight:700;color:var(--muted);line-height:1.1;font-variant-numeric:tabular-nums}
.issue .topic{display:inline-block;font-size:12px;color:var(--ink2);border:1px solid var(--border);padding:1px 8px;margin-bottom:8px}
.issue h3{font-size:19px;line-height:1.4;margin:0 0 10px;color:var(--ink)}
.issue p{margin:0 0 8px;max-width:68ch;line-height:1.85;color:var(--ink2);font-size:15.5px}
.issue p:first-of-type{color:var(--ink)}
.sources{display:flex;flex-wrap:wrap;gap:6px;margin-top:12px;align-items:center}
.sources span{font-size:12px;color:var(--muted);margin-right:2px}
.chip{font-size:12px;border:1px solid var(--border);padding:3px 9px;color:var(--ink2);text-decoration:none;white-space:nowrap}
.chip:hover{border-color:var(--ink);color:var(--ink)}
@media (max-width:640px){.issue{grid-template-columns:1fr;padding:18px}}
details summary{cursor:pointer;color:var(--ink2);margin:6px 0}
ul{margin:6px 0;padding-left:20px}li{margin:3px 0}
"""


def _e(s) -> str:
    return escape(str(s), quote=True)


def _cites(ids: list[str], arts: dict) -> str:
    out = []
    for i in ids:
        a = arts.get(i)
        if a and a["link"].startswith(("http://", "https://")):
            out.append(f'<a class="cite" href="{_e(a["link"])}" title="{_e(a["source"] + " · " + a["title"])}" '
                       f'target="_blank" rel="noopener">[{_e(i)}]</a>')
    return "".join(out)


def _score_row(label: str, v: float) -> str:
    v = max(-1.0, min(1.0, v))
    left, width = (50, v * 50) if v >= 0 else (50 + v * 50, -v * 50)
    t = c.NEWS_THRESHOLD * 50
    return (f'<div class="score"><span>{label}</span><div class="track"><span class="th" style="left:{50 - t}%"></span>'
            f'<span class="th" style="left:{50 + t}%"></span><span class="fill" style="left:{left}%;width:{width}%">'
            f'</span><span class="mid"></span></div><span class="n" style="text-align:right">{v:+.2f}</span></div>')


def _sentences(text: str) -> list[str]:
    """설명을 문장 단위로 나눈다. 첫 문장(핵심)과 나머지를 따로 보여 주기 위해서다."""
    parts = [x.strip() for x in re.split(r"(?<=[.!?。])\s+", text.strip()) if x.strip()]
    return parts or [text]


def _source_chips(ids: list[str], arts: dict) -> str:
    chips = []
    for i in ids:
        a = arts.get(i)
        if a and a["link"].startswith(("http://", "https://")):
            chips.append(f'<a class="chip" href="{_e(a["link"])}" title="{_e(a["title"])}" target="_blank" '
                         f'rel="noopener">{_e(a["source"])} · {_e(i)} ↗</a>')
    return f'<div class="sources"><span>출처</span>{"".join(chips)}</div>' if chips else ""


def _issue_card(n: int, issue: dict, arts: dict, scored: dict) -> str:
    """이슈 한 건: 번호, 주제, 제목, 핵심 문장, 나머지 설명, 출처."""
    topics = [scored[i]["topic"] for i in issue["article_ids"] if i in scored]
    topic = f'<span class="topic">{_e(max(set(topics), key=topics.count))}</span><br>' if topics else ""
    first, *rest = _sentences(issue["explanation"])
    more = f"<p>{_e(' '.join(rest))}</p>" if rest else ""
    return (f'<article class="issue"><div class="num">{n:02d}</div><div>{topic}<h3>{_e(issue["title"])}</h3>'
            f'<p>{_e(first)}</p>{more}{_source_chips(issue["article_ids"], arts)}</div></article>')


def _arrow(up: bool) -> str:
    return "상승 ▲" if up else "하락 ▼"


def render(rec: dict) -> str:
    arts = {a["sid"]: a for a in rec["articles"]}
    scored = {a["sid"]: a for a in rec["scored"]}
    ind, news, sig, w = rec["indicator"], rec["news_regime"], rec["signals"], rec["weights"]
    br = rec.get("briefing")
    online = rec["mode"] == "online"

    head = (f'<h1>오늘의 ETF 비중 조정 제안</h1><p class="sub">{_e(rec["date"])} {_e(rec["time"])} 기준 · '
            f'기사 {len(rec["articles"])}건 수집, 관련 {sig["n"]}건 분석 · 모델 {_e(rec["model"]) if online else "사용 안 함"}</p>'
            '<p class="muted">교육·연구 목적의 판단 보조 정보입니다. 투자 조언이 아니며 수익을 보장하지 않습니다. '
            '비중 숫자는 정해진 규칙으로 계산했고, AI는 기사 채점과 근거 설명만 맡았습니다.</p>')
    banner = ""
    if not online:
        banner = ('<div class="card warn"><b>뉴스 분석 없이 계산했습니다.</b> Claude 분석을 실행하지 않았거나 실패해서 기사 채점과 '
                  '근거 작성을 건너뛰었고, 비중은 경제지표 국면만으로 계산했습니다. 원인은 아래 \'확인 필요\'를 보세요.</div>')
    if rec.get("portfolio_source", "파일") != "파일":
        banner += f'<div class="card warn">{_e(rec.get("portfolio_detail", ""))}</div>'

    summary = ""
    if br:
        summary = f'<h2>AI 요약<span class="tag">AI 작성</span></h2><div class="card ai"><p>{_e(br["headline"])}</p></div>'

    ind_card = (
        '<div class="card"><h3>경제지표 국면</h3>'
        f'<div class="big">{_e(ind["regime"])}</div>'
        f'<div class="kv"><span>성장</span><span>{_arrow(ind["growth_up"])}</span></div>'
        f'<div class="kv"><span>물가</span><span>{_arrow(ind["inflation_up"])}</span></div>'
        f'<div class="kv"><span>마지막 지표 기준월</span><span>{_e(ind["last_obs"])}</span></div>'
        f'<div class="kv"><span>최근 판정</span><span>{" → ".join(_e(r["regime"]) for r in ind["recent"])}</span></div>'
        '<p class="muted" style="font-size:13px">미국 산업생산·고용·실업률·소비자물가, 오늘까지 공표된 값 기준</p></div>'
    )
    src = lambda k: "뉴스" if news.get(f"{k}_from") == "뉴스" else "지표"  # noqa: E731
    news_card = (
        '<div class="card"><h3>뉴스 국면</h3>'
        f'<div class="big">{_e(news["regime"]) if news["used"] else "반영 안 함"}</div>'
        + (f'<div class="kv"><span>성장</span><span>{_arrow(news["growth_up"])} ({src("growth")} 기준)</span></div>'
           f'<div class="kv"><span>물가</span><span>{_arrow(news["inflation_up"])} ({src("inflation")} 기준)</span></div>'
           if news["used"] else f'<p class="muted">{_e(news["reason"])}</p>')
        + _score_row("성장", sig["growth"]) + _score_row("물가", sig["inflation"]) + _score_row("위험선호", sig["risk"])
        + f'<p class="muted" style="font-size:13px">관련 기사 평균 점수(-1~+1). 회색 눈금(±{c.NEWS_THRESHOLD}) 밖이면 '
          '그 방향을 뉴스 판단으로 씁니다. 위험선호는 참고용이며 비중 계산에는 쓰지 않습니다.</p></div>'
    )

    rows = []
    for i, t in enumerate(c.TICKERS):
        cur, new = w["current"][i], w["proposed"][i]
        d = new - cur
        delta = (f'<span class="up">▲ +{d:.1f}%p</span>' if d > 0.05 else
                 f'<span class="down">▼ {d:.1f}%p</span>' if d < -0.05 else '<span class="muted">유지</span>')
        note = ""
        if br:
            n = br["etf_notes"][t]
            note = _e(n["note"]) + _cites(n["article_ids"], arts)
        scale = 100 / 30  # 30%를 막대 전체 폭으로
        rows.append(
            f'<tr><td><b>{_e(t.replace(".KS", ""))}</b><br><span class="muted">{_e(c.UNIVERSE[t][0])}</span></td>'
            f'<td class="n">{cur:.1f}%</td><td class="n">{new:.1f}%</td><td class="n">{delta}</td>'
            f'<td class="bars"><div class="bar cur" style="width:{min(100, cur * scale):.1f}%"></div>'
            f'<div class="bar new" style="width:{min(100, new * scale):.1f}%"></div></td>'
            f'<td>{note}</td></tr>'
        )
    over = (f'<p class="muted">상한 25%를 넘는 자산: {", ".join(rec["over_cap"])} (하루에 {c.LIVE_MAX_STEP * 100:.0f}%p씩만 줄입니다)</p>'
            if rec["over_cap"] else "")
    weights = (
        '<h2>비중 조정안</h2><p class="sub">회색 막대는 현재 비중, 파란 막대는 제안 비중입니다. '
        f'하루에 자산당 최대 ±{c.LIVE_MAX_STEP * 100:.0f}%p만 움직입니다.</p>'
        '<div class="card scroll"><table><thead><tr><th>ETF</th><th>현재</th><th>제안</th><th>변화</th><th></th>'
        f'<th>근거{"<span class=tag>AI 작성</span>" if br else ""}</th></tr></thead><tbody>'
        + "".join(rows) + "</tbody></table>" + over + "</div>"
    )

    issues = ""
    if br:
        items = "".join(_issue_card(n, i, arts, scored) for n, i in enumerate(br["key_issues"], 1))
        issues = (f'<h2>핵심 이슈<span class="tag">AI 작성</span></h2><div class="issues">{items}</div>'
                  f'<div class="grid2"><div class="card"><h3>지표와 뉴스의 판단 비교</h3><p>{_e(br["regime_comment"])}</p></div>'
                  f'<div class="card"><h3>반대 시나리오</h3><p>{_e(br["counter_scenario"])}</p></div></div>')

    art_rows = []
    for a in rec["articles"]:
        s = scored.get(a["sid"])
        sc = (f'<td class="n">{s["growth"]:+d}</td><td class="n">{s["inflation"]:+d}</td><td class="n">{s["risk"]:+d}</td>'
              f'<td>{_e(s["topic"])}</td><td>{_e(s["ai_summary"])}</td>') if s else '<td colspan="5" class="muted">-</td>'
        link = _e(a["link"]) if a["link"].startswith(("http://", "https://")) else "#"
        art_rows.append(f'<tr><td>{_e(a["sid"])}</td><td>{_e(a["source"])}</td>'
                        f'<td><a href="{link}" target="_blank" rel="noopener">{_e(a["title"])}</a></td>{sc}</tr>')
    articles = (
        f'<h2>수집한 기사</h2><details{" open" if not online else ""}><summary>기사 {len(rec["articles"])}건 보기 '
        f'(관련 기사 {sig["n"]}건에 점수 표시)</summary><div class="card scroll"><table><thead><tr><th>번호</th><th>출처</th>'
        '<th>제목</th><th>성장</th><th>물가</th><th>위험</th><th>주제</th><th>AI 요약</th></tr></thead><tbody>'
        + "".join(art_rows) + "</tbody></table></div></details>"
    )

    notes = rec["warnings"] + [f"수집 실패: {e}" for e in rec["feed_errors"]]
    method = (
        '<h2>계산 방법</h2><div class="card"><ul>'
        f'<li>경제지표 국면: 백테스트와 같은 규칙({c.REGIME_RULE["short"]}/{c.REGIME_RULE["long"]}개월 비교, '
        f'{"불감대, " if c.REGIME_RULE["deadband"] else ""}{c.REGIME_RULE["confirm"]}개월 확인)으로 판정.</li>'
        f'<li>뉴스 국면: 최근 {c.NEWS_WINDOW_HOURS}시간 기사 중 관련 기사의 평균 점수로 성장·물가 방향을 판정. '
        f'관련 기사가 {c.NEWS_MIN_ARTICLES}건 미만이면 쓰지 않음.</li>'
        f'<li>목표 비중 = 지표 국면 목표 × {1 - c.NEWS_WEIGHT:.1f} + 뉴스 국면 목표 × {c.NEWS_WEIGHT:.1f}. '
        '제안 비중은 현재 비중에서 목표 쪽으로 한 걸음 이동한 값.</li>'
        '<li>뉴스 반영 규칙은 과거 데이터로 검증할 수 없어, 매일 제안을 기록해 앞으로의 실제 성과로 평가합니다.</li>'
        '<li>기사는 제목·요약·링크만 저장하며 원문은 저장하지 않습니다. 인용 번호를 눌러 출처를 확인하세요.</li></ul>'
        + ("<h3>확인 필요</h3><ul>" + "".join(f"<li>{_e(n)}</li>" for n in notes) + "</ul>" if notes else "")
        + "</div>"
    )

    body = head + banner + summary + f'<h2>판단 근거</h2><div class="grid2">{ind_card}{news_card}</div>' + weights \
        + issues + articles + method
    return ('<!doctype html><html lang="ko"><head><meta charset="utf-8">'
            '<meta name="viewport" content="width=device-width,initial-scale=1"><title>오늘의 ETF 제안</title>'
            f"<style>{CSS}</style></head><body><main>{body}</main></body></html>")
