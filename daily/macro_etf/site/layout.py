"""사이트 공통 틀만 맡는다: 테마(색·글꼴), 상단 메뉴, 바닥글, 페이지 뼈대.

디자인 방향: 검정 배경과 흰 글씨, 얇고 큰 제목, 테두리만 있는 각진 버튼, 넉넉한 여백.
"""
from html import escape

PAGES = [("index.html", "홈"), ("today.html", "오늘의 제안"), ("history.html", "제안 이력"),
         ("performance.html", "성과 추적"), ("backtest.html", "백테스트")]

# Pretendard: 한글·영문·숫자가 한 벌로 설계된 UI 서체 (OFL). 표의 숫자 폭이 일정하다(tabular-nums).
FONTS = ('<link rel="preconnect" href="https://cdn.jsdelivr.net" crossorigin>'
         '<link rel="stylesheet" href="https://cdn.jsdelivr.net/gh/orioncactus/pretendard@v1.3.9/dist/web/variable/'
         'pretendardvariable-dynamic-subset.min.css">')

# 각 페이지가 가진 자체 스타일 뒤에 붙어 색과 모양을 통일한다 (:root를 세 번 겹쳐 우선순위를 높임).
THEME_CSS = """
:root:root:root{color-scheme:dark;--page:#000;--surface:#0e0e0f;--ink:#fff;--ink2:#c9c9c6;--muted:#8b8b88;
--grid:#232324;--axis:#3a3a3c;--border:rgba(255,255,255,.14);--s1:#3987e5;--s2:#d95926;--s3:#199e70;--s4:#c98500;
--blue:#3987e5;--red:#e66767;--soft:#0c1622;--warn:#17140a;
--display:"Pretendard Variable",Pretendard,system-ui,"Malgun Gothic",sans-serif;--body:var(--display)}
body{background:var(--page);color:var(--ink);font-family:var(--body);font-weight:400;font-size:15px;line-height:1.75;
-webkit-font-smoothing:antialiased}
main{max-width:1080px;padding:56px 24px 96px}
h1,h2,h3,.big,.tile .v,.sitenav,.hero,.btn{font-family:var(--display)}
main>h1:first-child{font-size:44px;font-weight:700;letter-spacing:-.025em;line-height:1.15;margin:8px 0 14px}
h2{font-size:25px;font-weight:650;letter-spacing:-.02em;margin:64px 0 14px}
h3{font-size:15px;font-weight:600;color:var(--ink2);letter-spacing:-.005em}
b,strong,tbody th{font-weight:600}
.sub{color:var(--ink2);font-size:16px}.muted{color:var(--muted)}
a{color:var(--ink);text-underline-offset:3px}a:hover{color:var(--s1)}
.card{background:var(--surface);border:1px solid var(--border);border-radius:0;padding:22px 24px;margin:12px 0}
.issue{border-radius:0;background:var(--surface)}.issue h3{font-size:20px;font-weight:650;color:#fff;letter-spacing:-.02em}
.card.ai{background:var(--soft);border-color:rgba(57,135,229,.35)}
.card.warn{background:var(--warn);border-color:rgba(201,133,0,.4)}
.note{border-left:1px solid var(--axis)}
.big,.tile .v{font-weight:650;font-size:30px;letter-spacing:-.02em}
.tag{border-radius:0;border-color:var(--border);letter-spacing:.04em}
table{font-family:var(--body);font-weight:400}
thead th{font-weight:500;color:var(--muted);letter-spacing:0;border-bottom-color:var(--axis)}
th,td{border-bottom-color:var(--grid)}
.tabs button{border-radius:0;border:1px solid var(--border);padding:8px 18px;letter-spacing:.02em;font-family:var(--body)}
.tabs button[aria-pressed="true"]{background:#fff;color:#000;border-color:#fff}
.bar{border-radius:0}.bar.cur{background:var(--axis)}.track,.track .fill{border-radius:0}
.sw{border-radius:0}
#tip{background:#141415;border-radius:0;border-color:var(--border);box-shadow:0 8px 28px rgba(0,0,0,.6)}
details summary{letter-spacing:.02em}
.sitenav{position:sticky;top:env(safe-area-inset-top,0px);z-index:5;background:rgba(0,0,0,.82);backdrop-filter:blur(10px);
border-bottom:1px solid var(--border)}
.sitenav>div{max-width:1080px;margin:0 auto;padding:14px 24px;display:flex;gap:6px 26px;align-items:center;flex-wrap:wrap}
.sitenav .brand{margin-right:auto;text-decoration:none;color:#fff;line-height:1.1}
.sitenav .brand b{display:block;font-size:21px;font-weight:800;letter-spacing:.06em}
.sitenav .brand span{font-size:11px;color:var(--ink2);letter-spacing:.04em}
.sitenav a.item{color:var(--ink2);text-decoration:none;font-size:14px;padding:6px 0;border-bottom:1px solid transparent;
letter-spacing:.02em}
.sitenav a.item:hover{color:#fff}
.sitenav a.item[aria-current="page"]{color:#fff;border-bottom-color:#fff}
.btn{display:inline-block;border:1px solid #fff;color:#fff;text-decoration:none;padding:12px 30px;font-size:14px;
font-weight:500;letter-spacing:.01em;transition:background .15s,color .15s}
.btn:hover{background:#fff;color:#000}
.sitefoot{border-top:1px solid var(--border);color:var(--muted);font-size:13px}
.sitefoot div{max-width:1080px;margin:0 auto;padding:28px 24px 44px}
.hero{background:
 repeating-linear-gradient(115deg,rgba(255,255,255,.035) 0 1px,transparent 1px 46px),
 repeating-linear-gradient(25deg,rgba(255,255,255,.025) 0 1px,transparent 1px 92px),
 radial-gradient(120% 90% at 78% 8%,#1c3558 0%,#0b1626 42%,#000 78%);
border-bottom:1px solid var(--border)}
.hero>div{max-width:1080px;margin:0 auto;padding:150px 24px 130px}
.hero h1{font-size:72px;font-weight:750;line-height:1.04;letter-spacing:-.035em;margin:0 0 18px}
.hero p{font-size:19px;color:var(--ink2);margin:0 0 40px;max-width:620px}
.hero .btn{margin:0 10px 10px 0}
.center{text-align:center}
.cols{display:grid;grid-template-columns:repeat(auto-fit,minmax(240px,1fr));gap:40px 48px;margin:36px 0 8px}
.cols h3{font-size:22px;font-weight:650;color:#fff;margin:0 0 12px;letter-spacing:-.02em}
.cols p{color:var(--ink2);margin:0}
.cols .n{color:var(--muted);font-size:12px;font-weight:600;letter-spacing:.14em;margin-bottom:10px}
.tiles{display:grid;grid-template-columns:repeat(auto-fit,minmax(200px,1fr));gap:12px}
.tile .l{color:var(--muted);font-size:13px;letter-spacing:.03em}
.tiles.t3{grid-template-columns:repeat(3,1fr)}
.up{color:var(--blue)}.down{color:var(--red)}
@media (max-width:640px){.tiles.t3{grid-template-columns:repeat(2,1fr)}.hero>div{padding:90px 20px 80px}.hero h1{font-size:44px}
 main>h1:first-child{font-size:34px}h2{font-size:22px;margin-top:48px}main{padding:36px 16px 72px}}
"""

BASE_CSS = """
*{box-sizing:border-box}
body{margin:0}
main{margin:0 auto}
p{margin:6px 0}
.scroll{overflow-x:auto}
table{border-collapse:collapse;width:100%;font-size:14px;font-variant-numeric:tabular-nums}
th,td{padding:9px 10px;text-align:right;border-bottom:1px solid var(--grid);white-space:nowrap}
thead th{border-bottom:1px solid var(--axis)}
th:first-child,td:first-child,td.l,th.l{text-align:left}
.sw{display:inline-block;width:10px;height:10px;margin-right:8px}
.legend{display:flex;flex-wrap:wrap;gap:4px 16px;font-size:13px;color:var(--ink2);margin:6px 0}
ul{margin:6px 0;padding-left:20px}li{margin:4px 0}
svg{display:block;width:100%;height:auto;overflow:visible}
svg text{fill:var(--muted);font-size:11px;font-variant-numeric:tabular-nums}
svg .lab{fill:var(--ink2);font-size:12px}
#tip{position:fixed;pointer-events:none;border:1px solid var(--border);padding:8px 10px;font-size:12.5px;display:none;
z-index:9;min-width:150px;font-variant-numeric:tabular-nums}
#tip b{display:block;margin-bottom:4px}#tip div{display:flex;justify-content:space-between;gap:14px;color:var(--ink2)}
"""

DISCLAIMER = '<p class="muted">교육·연구 목적의 판단 보조 정보입니다. 투자 조언이 아니며 수익을 보장하지 않습니다.</p>'

FOOTER = ('<footer class="sitefoot"><div>AI 매크로 ETF 어드바이저 · 교육·연구 목적의 프로젝트입니다. '
          '투자 조언이 아니며 수익을 보장하지 않습니다. 비중 숫자는 정해진 규칙으로 계산하고, '
          'AI는 기사 채점과 근거 설명만 맡습니다.</div></footer>')


def nav(active: str, prefix: str = "") -> str:
    links = "".join(
        f'<a class="item" href="{prefix}{href}"{" aria-current=page" if href == active else ""}>{escape(label)}</a>'
        for href, label in PAGES)
    return (f'<nav class="sitenav"><div><a class="brand" href="{prefix}index.html"><b>MACRO ETF</b>'
            f'<span>AI Macro ETF Advisor</span></a>{links}</div></nav>')


def page(title: str, active: str, body: str, script: str = "", hero: str = "") -> str:
    """새로 만드는 페이지의 뼈대. hero는 메뉴 바로 아래 화면 폭 전체를 쓰는 영역."""
    return ('<!doctype html><html lang="ko"><head><meta charset="utf-8">'
            '<meta name="viewport" content="width=device-width,initial-scale=1">'
            f"<title>{escape(title)} · Macro ETF</title>{FONTS}<style>{BASE_CSS}{THEME_CSS}</style></head><body>"
            f'{nav(active)}{hero}<main>{body}</main>{FOOTER}<div id="tip"></div>'
            + (f"<script>{script}</script>" if script else "") + "</body></html>")


def add_nav(html_text: str, active: str, prefix: str = "") -> str:
    """이미 완성된 페이지(오늘의 제안, 백테스트 보고서)에 공통 테마·메뉴·바닥글을 입힌다."""
    if "<body><main>" not in html_text or "</style>" not in html_text or "</main>" not in html_text:
        raise ValueError("메뉴를 넣을 위치를 찾지 못했습니다")
    return (html_text.replace("</style>", THEME_CSS + "</style>" + FONTS, 1)
            .replace("<body><main>", f"<body>{nav(active, prefix)}<main>", 1)
            .replace("</main>", "</main>" + FOOTER, 1))
