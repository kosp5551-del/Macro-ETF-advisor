"""홈, '성과 추적', '제안 이력' 페이지의 화면만 만든다. 계산은 받은 값을 그대로 쓴다."""
import json
from html import escape

import pandas as pd

from .. import config as c
from . import layout
from .charts import CHART_JS

CLASSES = ["주식", "채권", "실물", "현금"]


def _pct(x: float, d: int = 2, sign: bool = False) -> str:
    return f"{x * 100:{'+' if sign else ''}.{d}f}%"


def performance_page(perf: dict, n_proposals: int, first_day: str | None) -> str:
    head = ('<h1>성과 추적</h1><p class="sub">매일의 제안을 실제 가격으로 따라가 본 결과입니다. '
            '원화 기준, 거래 비용 0.1% 반영, 제안일 종가 체결을 가정합니다.</p>' + layout.DISCLAIMER)
    values = perf["values"]
    if len(values) < 2:
        wait = (f"제안 기록 {n_proposals}건"
                + (f" (첫 기록 {escape(first_day)})" if first_day else "")
                + f", 그중 가격에 반영된 제안 {perf['executed']}건입니다.")
        body = (head + '<div class="card warn"><b>아직 보여 줄 성과가 없습니다.</b> ' + wait
                + ' 제안이 체결되고 다음 거래일 종가가 나오면 그래프가 그려지기 시작합니다. '
                  '의미 있는 비교에는 최소 몇 주의 기록이 필요합니다.</div>' + _method())
        return layout.page("성과 추적", "performance.html", body)

    m = perf["metrics"]
    names = list(values.columns)
    days = m[names[0]]["거래일수"]
    tiles = "".join(
        f'<div class="card tile"><div class="l"><i class="sw" style="background:var(--s{i + 1})"></i>{escape(n)}</div>'
        f'<div class="v">{_pct(m[n]["누적수익률"], sign=True)}</div>'
        f'<div class="l">누적 수익률 · {days}거래일</div></div>' for i, n in enumerate(names))
    rows = "".join(
        f'<tr><td><i class="sw" style="background:var(--s{i + 1})"></i>{escape(n)}</td>'
        f'<td>{_pct(m[n]["누적수익률"], sign=True)}</td><td>{_pct(m[n]["최대낙폭"])}</td>'
        f'<td>{_pct(m[n]["회전율"], 0)}</td></tr>' for i, n in enumerate(names))
    short = ('<div class="card warn">기록이 '
             f'{days}거래일로 짧습니다. 이 정도 기간의 차이는 대부분 우연이므로 전략의 우열로 읽으면 안 됩니다.</div>'
             if days < 60 else "")
    payload = {"dates": [d.strftime("%Y-%m-%d") for d in values.index],
               "series": [{"name": n, "values": [round(float(v) * 100 - 100, 3) for v in values[n]]} for n in names]}
    body = (head + short + f'<div class="tiles">{tiles}</div>'
            + '<h2>누적 수익률</h2><div class="card"><h3>첫 체결일 대비 누적 수익률 (%)</h3>'
              '<div class="legend" id="lg"></div><div id="c"></div></div>'
            + '<h2>요약</h2><div class="card scroll"><table><thead><tr><th>계열</th><th>누적 수익률</th>'
              f'<th>최대낙폭</th><th>누적 회전율</th></tr></thead><tbody>{rows}</tbody></table></div>' + _method())
    script = (f"const D={json.dumps(payload, ensure_ascii=False)};\n{CHART_JS}\n"
              'legend("lg",D.series.map(s=>s.name));lineChart("c",D,{sign:true});')
    return layout.page("성과 추적", "performance.html", body, script)


def _method() -> str:
    return ('<h2>읽는 법</h2><div class="card"><ul>'
            '<li><b>뉴스+지표 제안</b>: 매일 페이지에 나온 제안 비중을 그대로 따랐을 때.</li>'
            '<li><b>지표만 쓴 제안</b>: 뉴스를 빼고 경제지표 국면만으로 같은 규칙을 적용했을 때. 뉴스의 기여를 보기 위한 비교 대상입니다.</li>'
            '<li><b>동일비중</b>: 10개 ETF를 각 10%로 두고 같은 날 다시 맞췄을 때. 기본 비교 기준입니다.</li>'
            '<li>세금과 환전 비용은 반영하지 않았습니다. 뉴스 반영 규칙은 과거 데이터로 검증할 수 없어 이 기록이 유일한 평가 근거입니다.</li>'
            '</ul></div>')


def history_page(proposals: pd.DataFrame, day_pages: set[str]) -> str:
    head = ('<h1>제안 이력</h1><p class="sub">매일 아침의 판단과 제안 비중 기록입니다. '
            '날짜를 누르면 그날의 근거와 기사를 볼 수 있습니다.</p>' + layout.DISCLAIMER)
    if proposals.empty:
        return layout.page("제안 이력", "history.html", head + '<div class="card warn">아직 기록이 없습니다.</div>')
    df = proposals.sort_values("date")
    groups = {k: [t for t in c.TICKERS if c.UNIVERSE[t][1] == k] for k in CLASSES}
    sums = {k: df[[f"proposed_{t}" for t in ts]].sum(axis=1) for k, ts in groups.items()}

    rows = []
    for i in reversed(range(len(df))):
        r = df.iloc[i]
        day = r["date"]
        link = f'<a href="days/{escape(day)}.html">{escape(day)}</a>' if day in day_pages else escape(day)
        used = str(r["news_used"]).lower() == "true"
        news = escape(str(r["news_regime"])) if used else '<span class="muted">반영 안 함</span>'
        rows.append(
            f'<tr><td>{link}</td><td class="l">{escape(str(r["indicator_regime"]))}</td><td class="l">{news}</td>'
            f'<td>{int(r["news_n"])}</td><td>{r["news_growth"]:+.2f}</td><td>{r["news_inflation"]:+.2f}</td>'
            f'<td>{r["news_risk"]:+.2f}</td>'
            + "".join(f"<td>{sums[k].iloc[i]:.1f}</td>" for k in CLASSES) + "</tr>")
    table = ('<h2>일별 기록</h2><div class="card scroll"><table><thead><tr><th>날짜</th><th class="l">지표 국면</th>'
             '<th class="l">뉴스 국면</th><th>관련 기사</th><th>성장</th><th>물가</th><th>위험선호</th>'
             + "".join(f"<th>{k} %</th>" for k in CLASSES) + f'</tr></thead><tbody>{"".join(rows)}</tbody></table></div>')

    if len(df) < 2:
        chart = ('<div class="card warn">기록이 하루뿐이라 비중 변화 그래프는 내일부터 그려집니다.</div>')
        return layout.page("제안 이력", "history.html", head + chart + table)
    payload = {"dates": list(df["date"]),
               "series": [{"name": k, "values": [round(float(v), 2) for v in sums[k]]} for k in CLASSES]}
    chart = ('<h2>자산군 비중 변화</h2><div class="legend" id="lg"></div><div id="c" style="max-width:640px"></div>')
    script = (f"const D={json.dumps(payload, ensure_ascii=False)};\n{CHART_JS}\n"
              'legend("lg",D.series.map(s=>s.name));areaChart(document.getElementById("c"),"제안 비중 (%)",D);')
    return layout.page("제안 이력", "history.html", head + chart + table, script)


def home_page(proposals: pd.DataFrame) -> str:
    hero = ('<header class="hero"><div><h1>AI Macro<br>ETF Advisor</h1>'
            '<p>쏟아지는 매크로 뉴스와 경제지표를 AI가 읽고, 지수 ETF 10개의 비중 조정을 근거와 함께 제안합니다.</p>'
            '<a class="btn" href="today.html">오늘의 제안 보기</a><a class="btn" href="backtest.html">백테스트 결과</a>'
            '</div></header>')
    how = ('<h2 class="center">How It Works</h2><div class="cols">'
           '<div><div class="n">STEP 01</div><h3>매크로 정보 수집</h3><p>중앙은행 발표와 국내외 경제 뉴스, 금리·물가·고용 '
           '지표를 매일 아침 모읍니다. 기사는 제목·요약·링크만 저장합니다.</p></div>'
           '<div><div class="n">STEP 02</div><h3>AI 분석</h3><p>Claude가 기사마다 성장·물가·위험선호 신호를 매기고 핵심 '
           '이슈를 요약합니다. 경제지표로 판단한 경기 국면과 함께 봅니다.</p></div>'
           '<div><div class="n">STEP 03</div><h3>비중 조정 제안</h3><p>정해진 규칙이 비중을 계산하고, AI는 그 이유를 기사 '
           '출처와 함께 설명합니다. 하루에 자산당 최대 '
           f'±{c.LIVE_MAX_STEP * 100:.0f}%p만 움직입니다.</p></div></div>')

    today = ""
    if not proposals.empty:
        r = proposals.sort_values("date").iloc[-1]
        used = str(r["news_used"]).lower() == "true"
        tiles = [("경제지표 국면", escape(str(r["indicator_regime"])), "미국 성장·물가 지표 기준"),
                 ("뉴스 국면", escape(str(r["news_regime"])) if used else "반영 안 함", f"관련 기사 {int(r['news_n'])}건")]
        for k in CLASSES:
            ts = [t for t in c.TICKERS if c.UNIVERSE[t][1] == k]
            new = sum(float(r[f"proposed_{t}"]) for t in ts)
            d = new - sum(float(r[f"current_{t}"]) for t in ts)
            delta = (f'<span class="up">▲ +{d:.1f}%p</span>' if d > 0.05 else
                     f'<span class="down">▼ {d:.1f}%p</span>' if d < -0.05 else "유지")
            tiles.append((f"{k} 비중", f"{new:.1f}%", delta))
        today = (f'<h2 class="center">Today</h2><p class="center sub">{escape(str(r["date"]))} 기준 제안 요약</p>'
                 '<div class="tiles t3">' + "".join(
                     f'<div class="card tile"><div class="l">{a}</div><div class="v">{b}</div><div class="l">{d}</div></div>'
                     for a, b, d in tiles)
                 + '</div><p class="center" style="margin-top:28px"><a class="btn" href="today.html">근거와 기사 보기</a></p>')

    lessons = ('<h2 class="center">What We Learned</h2><div class="cols">'
               '<div><h3>동일비중은 강하다</h3><p>10년 백테스트에서 단순한 동일비중이 위험 대비 수익으로 가장 안정적이었습니다. '
               '복잡한 전략이 이를 꾸준히 이기지 못했습니다.</p></div>'
               '<div><h3>지표는 늦다</h3><p>경제지표만으로 국면을 판단하면 시장보다 늦습니다. 규칙을 다듬어 과거 성적을 '
               '올려도, 쓰지 않은 기간에서는 개선이 사라졌습니다.</p></div>'
               '<div><h3>그래서 기록한다</h3><p>뉴스를 반영한 제안은 과거 데이터로 검증할 수 없습니다. 매일의 제안을 기록해 '
               '실제 성과로 평가합니다.</p></div></div>'
               '<p class="center" style="margin-top:36px"><a class="btn" href="performance.html">성과 추적 보기</a></p>')
    return layout.page("홈", "index.html", how + today + lessons, hero=hero)
