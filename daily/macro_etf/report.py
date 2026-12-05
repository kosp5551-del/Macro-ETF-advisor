"""백테스트 결과를 HTML 보고서 한 파일로 만든다: uv run python -m macro_etf.report"""
import json
import sys

import pandas as pd

from . import config as c
from . import holdout, tuning
from .run import STRATEGIES, build, save
from .site.charts import CHART_JS

CLASSES = ["주식", "채권", "실물", "현금"]


def _pct(x, d=1):
    return f"{x * 100:.{d}f}%"


def _perf_table(t: pd.DataFrame) -> str:
    base = t.loc["동일비중"]
    rows = []
    for s in STRATEGIES:
        r = t.loc[s]
        cells = [
            f"<td>{_pct(r['연수익률'])}</td>", f"<td>{_pct(r['변동성'])}</td>",
            f"<td>{r['샤프지수']:.2f}</td>", f"<td>{_pct(r['최대낙폭'])}</td>",
            f"<td>{_pct(r['연회전율'], 0)}</td>",
        ]
        if s == "동일비중":
            diff = "<td class='muted'>기준</td>"
        else:
            d = r["샤프지수"] - base["샤프지수"]
            diff = f"<td>{'▲' if d > 0 else '▼'} {abs(d):.2f}</td>"
        rows.append(f"<tr><th><i class='sw' style='background:var(--s{STRATEGIES.index(s) + 1})'></i>{s}</th>"
                    + "".join(cells) + diff + "</tr>")
    return ("<table><thead><tr><th>전략</th><th>연수익률</th><th>변동성</th><th>샤프지수</th>"
            "<th>최대낙폭</th><th>연회전율</th><th>샤프 차이</th></tr></thead><tbody>"
            + "".join(rows) + "</tbody></table>")


def _rule_text(rule: dict) -> str:
    parts = [f"최근 {rule['short']}개월 평균과 최근 {rule['long']}개월 평균을 비교해 지표별 방향을 정함"]
    if rule["deadband"]:
        parts.append(f"설계 기간 기준 크기가 하위 {c.DEADBAND_PCT}%인 작은 신호는 무시(0표)")
    parts.append("성장은 산업생산·고용·실업률 세 표의 합, 물가는 소비자물가. 표가 비기면 직전 판단 유지")
    if rule["confirm"] > 1:
        parts.append(f"새 국면이 {rule['confirm']}개월 연속 나와야 전환")
    return ", ".join(parts) + "."


def _tuning_section(tune: pd.DataFrame, val_ew_sharpe: float) -> str:
    v1 = tune.loc[tune["최초규칙"]].iloc[0]
    ch = tune.loc[tune["선택"]].iloc[0]
    des_gain, val_gain = ch["설계_샤프"] - v1["설계_샤프"], ch["검증_샤프"] - v1["검증_샤프"]
    if des_gain > 0 and val_gain < 0.5 * des_gain:
        verdict = ("설계 기간 개선의 대부분이 검증 기간에서 사라졌습니다. 개선이 설계 기간 6년에 맞춰진 것"
                   "(과적합)일 가능성이 큽니다.")
    else:
        verdict = "설계 기간의 개선이 검증 기간에서도 상당 부분 유지됐습니다."
    lo, hi = tune["검증_침체비중"].min(), tune["검증_침체비중"].max()
    summary = (
        f"<p>선택한 규칙은 설계 기간 샤프지수를 {v1['설계_샤프']:.2f}에서 <b>{ch['설계_샤프']:.2f}</b>로 올렸지만, "
        f"검증 기간에는 {v1['검증_샤프']:.2f}에서 <b>{ch['검증_샤프']:.2f}</b>로 거의 변하지 않았고 "
        f"동일비중({val_ew_sharpe:.2f})에 여전히 못 미쳤습니다. {verdict}</p>"
        f"<p>검증 기간에는 어떤 후보를 써도 판단일의 {_pct(lo, 0)}~{_pct(hi, 0)}가 침체로 분류됩니다. "
        "후보 8개가 모두 같은 지표와 같은 '방향' 개념을 쓰기 때문에, 이 문제는 규칙의 세부 조정으로 풀리지 않습니다.</p>"
    )
    rows = []
    for name, r in tune.sort_values("설계_샤프", ascending=False).iterrows():
        tag = "선택" if r["선택"] else ("최초 규칙" if r["최초규칙"] else "")
        rows.append(
            f"<tr><th>{name}</th><td>{r['설계_샤프']:.2f}</td><td>{int(r['설계_전환횟수'])}</td>"
            f"<td>{_pct(r['설계_침체비중'], 0)}</td><td>{r['검증_샤프']:.2f}</td><td>{_pct(r['검증_연수익률'])}</td>"
            f"<td>{_pct(r['검증_최대낙폭'])}</td><td>{int(r['검증_전환횟수'])}</td><td class='l'><b>{tag}</b></td></tr>"
        )
    table = (
        "<table class='compact'><thead><tr><th>후보 (방향 창 · 불감대 · 확인 기간)</th><th>설계 샤프</th><th>설계 전환</th>"
        "<th>설계 침체 비중</th><th>검증 샤프</th><th>검증 연수익률</th><th>검증 최대낙폭</th><th>검증 전환</th>"
        "<th class='l'>비고</th></tr></thead><tbody>" + "".join(rows) + "</tbody></table>"
    )
    return summary, table


def _holdout_section(hold: dict, tune: pd.DataFrame, out: dict) -> tuple[str, str, str]:
    t, ew = hold["table"], hold["equal_weight"]
    kept, cur, v1 = holdout.verdict(t)
    verdict = "개선이 유지됨" if kept else "개선 근거 없음"
    top_hold = list(t["샤프"].nlargest(2).index)
    top_val = list(tune["검증_샤프"].nlargest(2).index)
    pattern = (
        "<p>눈에 띄는 점: 설계에 쓰지 않은 두 구간(2022년 이후, 2012~2015년) 모두에서 상위 2개가 "
        f"<b>{top_hold[0]}</b>와 <b>{top_hold[1]}</b>였습니다. 불감대는 도움이 되고, 짧은 비교 창(3/6개월)은 "
        "설계 기간에만 맞춰진 요소였을 가능성을 시사합니다. 다만 이 패턴은 두 검증 구간을 모두 보고 찾은 것이라, "
        "지금 이 규칙으로 바꾸면 확인할 깨끗한 구간이 남지 않습니다. 그래서 설정은 바꾸지 않고 가설로만 기록하며, "
        "실시간 기록으로 확인해야 합니다.</p>"
        if set(top_hold) == set(top_val) else
        f"<p>설계에 쓰지 않은 두 구간의 상위 후보가 서로 다릅니다(2022년 이후: {', '.join(top_val)} / "
        f"2012~2015년: {', '.join(top_hold)}). 후보 간 순위가 구간마다 바뀐다는 것은 차이 대부분이 우연이라는 신호입니다.</p>"
    )
    v1r, chr_ = tune.loc[tune["최초규칙"]].iloc[0], tune.loc[tune["선택"]].iloc[0]
    ew_des = out["table"]["설계 기간"].loc["동일비중", "샤프지수"]
    ew_val = out["table"]["검증 기간"].loc["동일비중", "샤프지수"]
    summary_table = (
        "<table><thead><tr><th>샤프지수</th><th>설계 2016~2021</th><th>검증 2022~</th><th>추가 검증 2012~2015</th>"
        "</tr></thead><tbody>"
        f"<tr><th>동일비중</th><td>{ew_des:.2f}</td><td>{ew_val:.2f}</td><td>{ew['샤프지수']:.2f}</td></tr>"
        f"<tr><th>국면 기반 · 최초 규칙</th><td>{v1r['설계_샤프']:.2f}</td><td>{v1r['검증_샤프']:.2f}</td><td>{v1:.2f}</td></tr>"
        f"<tr><th>국면 기반 · 현재 규칙</th><td>{chr_['설계_샤프']:.2f}</td><td>{chr_['검증_샤프']:.2f}</td><td>{cur:.2f}</td></tr>"
        "</tbody></table>"
    )
    text = (
        f"<p>미리 정한 판정 기준은 '현재 규칙의 샤프지수가 최초 규칙보다 높은가'였습니다. 결과는 현재 규칙 "
        f"{cur:.2f}, 최초 규칙 {v1:.2f}로 <b>{verdict}</b>입니다. 동일비중은 {ew['샤프지수']:.2f}였습니다.</p>"
        f"<p>이 구간은 원화 기준으로 수익이 거의 없던 시기(동일비중 연 {_pct(ew['연수익률'])})라 샤프지수가 모두 0 근처이고, "
        "4년으로 짧아 0.1 안팎의 차이는 통계적으로 의미를 두기 어렵습니다.</p>"
        + pattern
    )
    rows = []
    for name, r in t.sort_values("샤프", ascending=False).iterrows():
        tag = "현재 규칙" if r["현재규칙"] else ("최초 규칙" if r["최초규칙"] else "")
        rows.append(
            f"<tr><th>{name}</th><td>{r['샤프']:.2f}</td><td>{_pct(r['연수익률'])}</td><td>{_pct(r['변동성'])}</td>"
            f"<td>{_pct(r['최대낙폭'])}</td><td>{int(r['전환횟수'])}</td><td>{_pct(r['침체비중'], 0)}</td>"
            f"<td class='l'><b>{tag}</b></td></tr>"
        )
    rows.append(
        f"<tr><th>동일비중 (비교 기준)</th><td>{ew['샤프지수']:.2f}</td><td>{_pct(ew['연수익률'])}</td>"
        f"<td>{_pct(ew['변동성'])}</td><td>{_pct(ew['최대낙폭'])}</td><td>-</td><td>-</td><td></td></tr>"
    )
    detail = (
        "<table class='compact'><thead><tr><th>후보</th><th>샤프</th><th>연수익률</th><th>변동성</th><th>최대낙폭</th>"
        "<th>전환</th><th>침체 비중</th><th class='l'>비고</th></tr></thead><tbody>" + "".join(rows) + "</tbody></table>"
    )
    return text, summary_table, detail


def _findings(out: dict, tune: pd.DataFrame, hold: dict) -> str:
    _, hold_cur, hold_v1 = holdout.verdict(hold["table"])
    full, val = out["table"]["전체"], out["table"]["검증 기간"]
    best = val["샤프지수"].idxmax()
    ew, rg = val.loc["동일비중"], val.loc["국면 기반"]
    v1, ch = tune.loc[tune["최초규칙"]].iloc[0], tune.loc[tune["선택"]].iloc[0]
    items = [
        f"검증 기간(2022년 이후)에 샤프지수가 가장 높은 전략은 <b>{best}</b>({val.loc[best, '샤프지수']:.2f})입니다.",
        f"국면 기반 전략은 검증 기간에 연수익률 {_pct(rg['연수익률'])}, 샤프지수 {rg['샤프지수']:.2f}, "
        f"최대낙폭 {_pct(rg['최대낙폭'])}였고, 동일비중은 각각 {_pct(ew['연수익률'])}, "
        f"{ew['샤프지수']:.2f}, {_pct(ew['최대낙폭'])}였습니다.",
        f"전체 기간 기준으로는 동일비중 샤프지수 {full.loc['동일비중', '샤프지수']:.2f}, "
        f"리스크 패리티 {full.loc['리스크 패리티', '샤프지수']:.2f}, "
        f"평균-분산 {full.loc['평균-분산', '샤프지수']:.2f}, 국면 기반 {full.loc['국면 기반', '샤프지수']:.2f}입니다.",
        f"거래 비용은 회전율에 비례합니다. 연회전율은 동일비중 {_pct(full.loc['동일비중', '연회전율'], 0)}, "
        f"평균-분산 {_pct(full.loc['평균-분산', '연회전율'], 0)}, 국면 기반 {_pct(full.loc['국면 기반', '연회전율'], 0)}입니다.",
        f"국면 판단 규칙을 개선해 설계 기간 샤프지수는 {v1['설계_샤프']:.2f} → {ch['설계_샤프']:.2f}로 올랐지만, "
        f"검증 기간은 {v1['검증_샤프']:.2f} → {ch['검증_샤프']:.2f}로 거의 그대로였습니다 (아래 '국면 판단 규칙 개선').",
        f"설계에 쓰지 않은 2012~2015년 추가 검증에서도 현재 규칙({hold_cur:.2f})은 최초 규칙({hold_v1:.2f})보다 "
        f"나아지지 않았습니다. 세 구간 모두에서 국면 기반 전략은 동일비중을 확실하게 이기지 못했습니다.",
    ]
    return "<ul>" + "".join(f"<li>{i}</li>" for i in items) + "</ul>"


def render(out: dict, tune: pd.DataFrame, histories: dict, hold: dict) -> str:
    res = out["results"]
    v1_hist = histories[tune.index[tune["최초규칙"]][0]]
    values = pd.DataFrame({s: res[s]["value"] for s in STRATEGIES})
    wk = values.resample("W-FRI").last().dropna()
    dd = (values / values.cummax() - 1).resample("W-FRI").min().dropna()

    weights = {}
    for s in STRATEGIES[1:]:
        w = out["targets"][s]
        weights[s] = {
            "dates": [d.strftime("%Y-%m") for d in w.index],
            "series": [
                {"name": k, "values": [round(float(v) * 100, 2) for v in
                                       w[[t for t in c.TICKERS if c.UNIVERSE[t][1] == k]].sum(axis=1)]}
                for k in CLASSES
            ],
        }
    reg = out["regimes"]
    payload = {
        "strategies": STRATEGIES,
        "cum": {"dates": [d.strftime("%Y-%m-%d") for d in wk.index],
                "series": [{"name": s, "values": [round(float(v) * 100 - 100, 2) for v in wk[s]]} for s in STRATEGIES]},
        "dd": {"dates": [d.strftime("%Y-%m-%d") for d in dd.index],
               "series": [{"name": s, "values": [round(float(v) * 100, 2) for v in dd[s]]} for s in STRATEGIES]},
        "weights": weights,
        "regimes": {"dates": [d.strftime("%Y-%m") for d in reg.index], "values": list(reg["regime"]),
                    "names": c.REGIMES},
        "regimes_v1": {"dates": [d.strftime("%Y-%m") for d in v1_hist.index],
                       "values": list(v1_hist["regime"]), "names": c.REGIMES},
        "split": c.SPLIT_DATE,
    }

    br = out["by_regime"]
    regime_rows = "".join(
        f"<tr><th><i class='sw' style='background:var(--s{c.REGIMES.index(r) + 1})'></i>{r}</th>"
        f"<td>{int(br.loc[r, '거래일수']):,}</td>"
        + "".join(f"<td>{_pct(br.loc[r, s])}</td>" for s in STRATEGIES) + "</tr>"
        for r in c.REGIMES
    )
    a = out["asset_stats"]
    asset_rows = "".join(
        f"<tr><th>{t}</th><td class='l'>{c.UNIVERSE[t][0]}</td><td class='l'>{c.UNIVERSE[t][1]}</td>"
        f"<td>{_pct(a.loc[t, '연수익률'])}</td><td>{_pct(a.loc[t, '변동성'])}</td>"
        f"<td>{a.loc[t, '샤프지수']:.2f}</td><td>{_pct(a.loc[t, '최대낙폭'])}</td></tr>"
        for t in c.TICKERS
    )
    target_rows = "".join(
        f"<tr><th>{r}</th>" + "".join(f"<td>{v}</td>" for v in c.REGIME_TARGETS[r]) + "</tr>" for r in c.REGIMES
    )
    start, end = values.index[0].date(), values.index[-1].date()
    rf_note = ("한국 3개월 은행간 금리" if out["rf_ok"] else "0% (금리 자료를 받지 못함)")
    tune_summary, tune_table = _tuning_section(tune, out["table"]["검증 기간"].loc["동일비중", "샤프지수"])
    hold_text, hold_summary, hold_table = _holdout_section(hold, tune, out)

    return (TEMPLATE
            .replace("__CHART_JS__", CHART_JS)
            .replace("__DATA__", json.dumps(payload, ensure_ascii=False))
            .replace("__PERIOD__", f"{start} ~ {end}")
            .replace("__FINDINGS__", _findings(out, tune, hold))
            .replace("__HOLD_TEXT__", hold_text)
            .replace("__HOLD_SUMMARY__", hold_summary)
            .replace("__HOLD_TABLE__", hold_table)
            .replace("__TUNE_SUMMARY__", tune_summary)
            .replace("__TUNE_TABLE__", tune_table)
            .replace("__RULE__", _rule_text(c.REGIME_RULE))
            .replace("__DEADBAND__", str(c.DEADBAND_PCT))
            .replace("__T_VAL__", _perf_table(out["table"]["검증 기간"]))
            .replace("__T_DES__", _perf_table(out["table"]["설계 기간"]))
            .replace("__T_ALL__", _perf_table(out["table"]["전체"]))
            .replace("__REGIME_ROWS__", regime_rows)
            .replace("__ASSET_ROWS__", asset_rows)
            .replace("__TARGET_HEAD__", "".join(f"<th>{t.replace('.KS', '')}</th>" for t in c.TICKERS))
            .replace("__TARGET_ROWS__", target_rows)
            .replace("__RF__", rf_note))


TEMPLATE = r"""<!doctype html>
<html lang="ko"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>ETF 백테스트 보고서</title>
<style>
:root{color-scheme:light;--page:#f9f9f7;--surface:#fcfcfb;--ink:#0b0b0b;--ink2:#52514e;--muted:#898781;
--grid:#e1e0d9;--axis:#c3c2b7;--border:rgba(11,11,11,.10);--s1:#2a78d6;--s2:#eb6834;--s3:#1baf7a;--s4:#eda100}
@media (prefers-color-scheme:dark){:root:not([data-theme="light"]){color-scheme:dark;--page:#0d0d0d;--surface:#1a1a19;
--ink:#f0efec;--ink2:#c3c2b7;--muted:#898781;--grid:#2c2c2a;--axis:#383835;--border:rgba(255,255,255,.10);
--s1:#3987e5;--s2:#d95926;--s3:#199e70;--s4:#c98500}}
:root[data-theme="dark"]{color-scheme:dark;--page:#0d0d0d;--surface:#1a1a19;--ink:#f0efec;--ink2:#c3c2b7;
--muted:#898781;--grid:#2c2c2a;--axis:#383835;--border:rgba(255,255,255,.10);--s1:#3987e5;--s2:#d95926;--s3:#199e70;--s4:#c98500}
*{box-sizing:border-box}
body{margin:0;background:var(--page);color:var(--ink);font:15px/1.65 system-ui,-apple-system,"Segoe UI","Malgun Gothic",sans-serif}
main{max-width:980px;margin:0 auto;padding:32px 16px 64px}
h1{font-size:26px;margin:0 0 4px}h2{font-size:19px;margin:40px 0 8px}h3{font-size:15px;margin:0 0 2px}
p{margin:8px 0}.sub{color:var(--ink2)}.muted{color:var(--muted)}
.card{background:var(--surface);border:1px solid var(--border);border-radius:10px;padding:16px;margin:12px 0}
.note{border-left:3px solid var(--axis);padding:4px 12px;color:var(--ink2);margin:12px 0}
ul{margin:8px 0;padding-left:20px}li{margin:4px 0}
.scroll{overflow-x:auto}
table{border-collapse:collapse;width:100%;font-variant-numeric:tabular-nums;font-size:14px}
th,td{padding:7px 10px;text-align:right;border-bottom:1px solid var(--grid);white-space:nowrap}
thead th{color:var(--ink2);font-weight:600;border-bottom:1px solid var(--axis)}
tbody th,td.l,thead th:first-child{text-align:left}tbody th{font-weight:600}
table.compact th,table.compact td{padding:6px 6px;font-size:13px}
.sw{display:inline-block;width:10px;height:10px;border-radius:2px;margin-right:8px}
.legend{display:flex;flex-wrap:wrap;gap:4px 16px;font-size:13px;color:var(--ink2);margin:6px 0}
.tabs{display:flex;gap:6px;flex-wrap:wrap;margin:8px 0}
.tabs button{font:inherit;font-size:13px;padding:5px 12px;border-radius:16px;border:1px solid var(--border);
background:transparent;color:var(--ink2);cursor:pointer}
.tabs button[aria-pressed="true"]{background:var(--ink);color:var(--surface);border-color:var(--ink)}
.grid3{display:grid;grid-template-columns:repeat(auto-fit,minmax(260px,1fr));gap:12px}
svg{display:block;width:100%;height:auto;overflow:visible}
svg text{fill:var(--muted);font-size:11px;font-variant-numeric:tabular-nums}
svg .lab{fill:var(--ink2);font-size:12px}
#tip{position:fixed;pointer-events:none;background:var(--surface);border:1px solid var(--border);border-radius:8px;
padding:8px 10px;font-size:12.5px;box-shadow:0 4px 14px rgba(0,0,0,.14);display:none;z-index:9;min-width:150px;
font-variant-numeric:tabular-nums}
#tip b{display:block;margin-bottom:4px}#tip div{display:flex;justify-content:space-between;gap:14px;color:var(--ink2)}
</style></head><body><main>
<h1>ETF 10개 포트폴리오 백테스트</h1>
<p class="sub">동일비중, 리스크 패리티, 평균-분산, 국면 기반 조정을 같은 조건에서 비교 · 평가 구간 __PERIOD__ · 원화 기준</p>
<p class="note">교육·연구 목적의 분석입니다. 과거 성과는 미래 수익을 보장하지 않으며 투자 조언이 아닙니다.</p>

<h2>핵심 결과</h2>
<div class="card">__FINDINGS__</div>

<h2>성과 비교</h2>
<p class="sub">검증 기간은 규칙을 고정한 뒤의 성적이라 가장 믿을 만한 숫자입니다. 샤프 차이는 동일비중 대비입니다.</p>
<div class="tabs" id="ptabs">
<button data-t="val" aria-pressed="true">검증 기간 (2022~)</button>
<button data-t="des" aria-pressed="false">설계 기간 (2016~2021)</button>
<button data-t="all" aria-pressed="false">전체</button></div>
<div class="card scroll"><div data-p="val">__T_VAL__</div><div data-p="des" hidden>__T_DES__</div><div data-p="all" hidden>__T_ALL__</div></div>

<h2>누적 수익률</h2>
<div class="card"><h3>시작 시점 대비 누적 수익률 (%)</h3><div class="legend" id="lg-cum"></div><div id="c-cum"></div></div>

<h2>낙폭</h2>
<p class="sub">직전 최고점에서 얼마나 내려와 있는지를 보여줍니다. 0에 가까울수록 좋습니다.</p>
<div class="card"><h3>고점 대비 하락폭 (%)</h3><div class="legend" id="lg-dd"></div><div id="c-dd"></div></div>

<h2>경기 국면 판단 이력</h2>
<p class="sub">매월 말, 그날까지 실제로 공표된 미국 지표만으로 판단했습니다. 위는 지금 쓰는 개선 규칙, 아래는 최초 규칙입니다.</p>
<div class="card"><div class="legend" id="lg-reg"></div>
<h3>개선 규칙 (현재 사용)</h3><div id="c-reg"></div>
<h3 style="margin-top:12px">최초 규칙</h3><div id="c-reg1"></div></div>
<div class="card scroll"><h3>국면별 연환산 수익률</h3>
<table><thead><tr><th>국면</th><th>거래일수</th><th>동일비중</th><th>리스크 패리티</th><th>평균-분산</th><th>국면 기반</th></tr></thead>
<tbody>__REGIME_ROWS__</tbody></table></div>

<h2>국면 판단 규칙 개선</h2>
<p class="sub">최초 규칙의 문제를 설계 기간(2016~2021)에서 찾고, 각각에 대응하는 수정안의 조합 8개를 설계 기간 샤프지수만으로 비교해 하나를 골랐습니다. 후보와 선택 기준은 결과를 보기 전에 정했고, 검증 기간 숫자는 고른 뒤에 확인했습니다.</p>
<div class="card"><ul>
<li><b>작은 신호가 판정을 뒤집음</b> (2019년 3월 실업률 방향 -0.04가 한 표가 되어 침체 판정) → <b>불감대</b>: 설계 기간 기준 크기 하위 __DEADBAND__%인 신호는 0표, 표가 비기면 직전 판단 유지</li>
<li><b>판정이 자주 오감</b> (설계 기간 72개월에 15번 전환, 한 달 만에 되돌아간 경우 다수) → <b>확인 기간</b>: 새 국면이 2개월 연속 나와야 전환</li>
<li><b>판정이 늦음</b> (코로나 침체를 2020년 5월 말에 판정, 이미 주가 반등 중) → <b>짧은 비교 창</b>: 최근 3개월 평균을 12개월 대신 6개월 평균과 비교</li></ul></div>
<div class="card">__TUNE_SUMMARY__</div>
<div class="card scroll">__TUNE_TABLE__</div>

<h2>추가 검증 (2012~2015)</h2>
<p class="sub">규칙 설계와 첫 검증에 쓰지 않은 과거 4년입니다. 규칙의 모든 숫자는 설계 기간에서 정한 그대로 쓰고, 판정 기준도 결과를 보기 전에 정했습니다. 평균-분산과 리스크 패리티는 이 구간 초반에 필요한 과거 자료가 없어 비교하지 않습니다.</p>
<div class="card scroll">__HOLD_SUMMARY__</div>
<div class="card">__HOLD_TEXT__</div>
<div class="card scroll">__HOLD_TABLE__</div>

<h2>자산군 비중 변화</h2>
<p class="sub">동일비중은 항상 주식 40, 채권 30, 실물 20, 현금 10입니다.</p>
<div class="legend" id="lg-w"></div><div class="grid3" id="c-w"></div>

<h2>자산별 성과 (원화 기준, 같은 구간)</h2>
<div class="card scroll"><table><thead><tr><th>티커</th><th>자산</th><th>자산군</th><th>연수익률</th><th>변동성</th><th>샤프지수</th><th>최대낙폭</th></tr></thead>
<tbody>__ASSET_ROWS__</tbody></table></div>

<h2>방법</h2>
<div class="card"><ul>
<li><b>리밸런싱</b>: 매월 마지막 거래일에 비중을 정하고 다음 거래일 종가에 체결. 매매 금액의 0.1%를 비용으로 차감.</li>
<li><b>수익률</b>: 배당을 재투자한 수정주가. 달러 ETF는 원/달러 환율을 곱해 원화로 환산(환헤지 없음).</li>
<li><b>동일비중</b>: 10개 자산 각 10%.</li>
<li><b>리스크 패리티</b>: 최근 52주 변동성의 역수에 비례(단순형). 자산당 최대 25%.</li>
<li><b>평균-분산</b>: 최근 156주 수익률과 공분산으로 효용을 최대화(위험회피계수 5). 공매도 없음, 자산당 최대 25%.</li>
<li><b>국면 기반</b>: 동일비중에서 시작해 매월 국면별 목표 비중 쪽으로 자산당 최대 ±5%p 이동.</li>
<li><b>국면 판단</b>: __RULE__</li>
<li><b>샤프지수의 무위험 수익률</b>: __RF__.</li>
<li><b>미래 정보 차단</b>: 경제지표는 ALFRED의 시점별 자료(당시 공표값)를 사용. 이후 수정치와 미발표분은 쓰지 않음.</li></ul>
<div class="scroll"><h3 style="margin-top:12px">국면별 목표 비중 (%)</h3>
<table><thead><tr><th>국면</th>__TARGET_HEAD__</tr></thead><tbody>__TARGET_ROWS__</tbody></table></div></div>

<h2>한계</h2>
<div class="card"><ul>
<li>국면별 목표 비중은 투자시계(Investment Clock) 틀에 따라 결과를 보기 전에 한 번 정했고 고치지 않았습니다. 다만 그 틀 자체가 과거 경험에서 나온 것이라 완전한 표본 외 검증은 아닙니다.</li>
<li>국면 판단에 미국 지표만 썼습니다. 한국 지표(ECOS)는 아직 반영하지 않았습니다.</li>
<li>2022년 이후 검증 기간과 2012~2015년 추가 검증 구간을 모두 확인했습니다. 이 결과를 보고 규칙을 또 고치면 두 구간 모두 설계에 쓰인 셈이 되므로, 앞으로의 개선은 실시간으로 쌓이는 기록으로만 확인할 수 있습니다.</li>
<li>분석자는 2022년 이후 시장 흐름을 대략 알고 있는 상태에서 후보를 설계했습니다. 후보는 설계 기간의 문제에서만 도출했지만, 완전한 표본 외 검증이라고 보기는 어렵습니다.</li>
<li>후보 8개 중 설계 기간 성적이 가장 좋은 것을 골랐으므로, 선택된 규칙의 설계 기간 성적은 실제 실력보다 부풀려져 있습니다.</li>
<li>세금, 환전 비용, 호가 차이, 해외 ETF 거래 시차는 반영하지 않았습니다.</li>
<li>약 11년, 국면 전환 횟수가 많지 않은 구간입니다. 전략 간 작은 차이는 우연일 수 있습니다.</li>
<li>뉴스 분석은 이 백테스트에 포함되지 않았습니다.</li></ul></div>
</main><div id="tip"></div>
<script>
const D=__DATA__;
__CHART_JS__legend("lg-cum",D.strategies);legend("lg-dd",D.strategies);legend("lg-reg",D.regimes.names);legend("lg-w",D.weights[D.strategies[1]].series.map(s=>s.name));
lineChart("c-cum",D.cum,{sign:true,split:D.split});lineChart("c-dd",D.dd,{split:D.split});regimeStrip("c-reg",D.regimes);regimeStrip("c-reg1",D.regimes_v1);
for(const s of D.strategies.slice(1))areaChart(document.getElementById("c-w"),s,D.weights[s]);
document.querySelectorAll("#ptabs button").forEach(b=>b.addEventListener("click",()=>{
 document.querySelectorAll("#ptabs button").forEach(o=>o.setAttribute("aria-pressed",o===b));
 document.querySelectorAll("[data-p]").forEach(p=>p.hidden=p.dataset.p!==b.dataset.t)}));
</script></body></html>
"""


def main() -> int:
    out = build()
    save(out)
    tune, histories = tuning.evaluate(out["ctx"])
    tune.to_csv(c.REPORT_DIR / "tables" / "국면규칙_후보비교.csv", encoding="utf-8-sig")
    chosen = tune.loc[tune["선택"], ["short", "long", "deadband", "confirm"]].iloc[0].to_dict()
    if {k: (bool(v) if k == "deadband" else int(v)) for k, v in chosen.items()} != c.REGIME_RULE:
        print(f"경고: config.REGIME_RULE {c.REGIME_RULE}이 설계 기간 선택 결과 {chosen}과 다릅니다.")
    hold = holdout.evaluate(out["ctx"])
    hold["table"].to_csv(c.REPORT_DIR / "tables" / "추가검증_2012_2015.csv", encoding="utf-8-sig")
    path = c.REPORT_DIR / "backtest_report.html"
    path.write_text(render(out, tune, histories, hold), encoding="utf-8")
    print(f"보고서 저장: {path}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
