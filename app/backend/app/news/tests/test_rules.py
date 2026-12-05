"""순수 규칙: URL 정규화, 같은 사건 판단, 분류(거시/기업·산업·회사·실적), 하루 주요 뉴스 고르기,
뜨는 산업, 요약 형식·숫자·분류 검증."""

from dataclasses import replace
from datetime import datetime, timedelta

from app.news.classify import (
    COMPANY,
    MACRO,
    SHOCK,
    SURPRISE,
    CompanyNames,
    NewsClassifier,
    earnings_signal,
)
from app.news.clustering import StoryClusterer, StoryGroup
from app.news.collectors import RawItem
from app.news.picker import DailyPicker, PickCandidate
from app.news.relevance import OffTopicRules
from app.news.schemas import ArticleView, ClusterView
from app.news.summary import ParsedSummary, SourceArticle, SummaryFormat
from app.news.tests.support import NOW
from app.news.textutil import (
    contains,
    excerpt,
    guess_tag,
    is_same_story,
    normalize_url,
    title_norm,
)
from app.news.trends import TrendAnalyzer


def item(title, *, excerpt_text="", region="KR", kind="news", at=NOW, companies=(), tag=""):
    return RawItem(
        source="rss:test",
        kind=kind,
        title=title,
        url=f"https://example.com/{abs(hash(title))}",
        published_at=at,
        excerpt=excerpt_text,
        region=region,
        companies=list(companies),
        tag=tag,
    )


def test_normalize_url_drops_tracking_and_host_prefix():
    a = "https://www.marketwatch.com/story/abc-123?mod=mw_rss_topstories"
    b = "http://marketwatch.com/story/abc-123/"
    assert normalize_url(a) == normalize_url(b)
    naver = "https://blog.naver.com/x/224491681766?fromRss=true&trackingCode=rss"
    assert normalize_url(naver) == "https://blog.naver.com/x/224491681766"
    assert normalize_url("https://a.com/view?id=1") != normalize_url("https://a.com/view?id=2")


def test_same_story_titles():
    a = title_norm("[속보] 삼성전자, 10조원 규모 자사주 매입 결정 - 연합뉴스")
    b = title_norm("삼성전자 10조원 규모 자사주 매입 결정…주주환원 강화")
    c = title_norm("SK하이닉스, HBM4 양산 돌입")
    assert is_same_story(a, b)
    assert not is_same_story(a, c)
    assert not is_same_story("짧은 제목", "짧은 제목들")  # 짧은 제목은 우연히 겹치기 쉽다


def test_excerpt_is_cut_and_cleaned():
    text = "<p>" + "가" * 500 + "</p>"
    out = excerpt(text)
    assert len(out) == 300 and out.endswith("…") and "<p>" not in out


def test_keyword_boundaries():
    assert contains("한은, 기준금리 동결", "^한은")
    assert not contains("신한은행, 청년 창업 지원", "^한은")  # 다른 낱말 안의 "한은"
    assert contains("채권금리 상승", "금리")  # 한글은 붙여 쓴 말 안에서도 찾는다
    assert contains("Fed holds rates", "Fed") and not contains("fed up with prices", "Fed")
    assert not contains("upbeat outlook", "beat")  # 영문은 단어 단위


def test_clusterer_groups_same_story_within_window():
    clusterer = StoryClusterer()
    first = item("삼성전자 10조원 규모 자사주 매입 결정")
    group = StoryGroup(1, "news")
    clusterer.remember(group, first)
    same = item("[종합] 삼성전자, 10조원 규모 자사주 매입 결정", at=NOW + timedelta(hours=3))
    later = item("삼성전자 10조원 규모 자사주 매입 결정", at=NOW + timedelta(days=5))
    other = item("엔비디아 신용등급 하향 경고")
    assert clusterer.find(same, [group]) is group
    assert clusterer.find(later, [group]) is None  # 48시간을 넘으면 다른 사건으로 본다
    assert clusterer.find(other, [group]) is None
    assert clusterer.find(item("주요사항보고서", kind="filing"), [group]) is None


def test_guess_tag():
    assert guess_tag("삼성전자 3분기 영업이익 9조", has_company=True) == "실적"
    assert guess_tag("삼성전자, 테슬라와 23조 공급계약 체결", has_company=True) == "수주"
    assert guess_tag("외국인 순매수 1위 삼성전자", has_company=True) == "수급"
    assert guess_tag("공정위, 과징금 부과", has_company=True) == "규제"
    assert guess_tag("FOMC 앞두고 국채 금리 상승", has_company=False) == "거시"


# ── 분류 ──────────────────────────────────────────────────

NAMES = CompanyNames(["삼성전자", "SK하이닉스", "오리온", "대상", "한국전력"])
CLASSIFIER = NewsClassifier(NAMES)


def test_company_names_need_word_edges():
    assert NAMES.find("삼성전자가 HBM 공급…SK하이닉스와 경쟁") == ["삼성전자", "SK하이닉스"]
    assert NAMES.find("오리온이엔씨, 원자로 공동개발") == []  # 더 긴 다른 회사 이름의 앞부분
    assert NAMES.find("오리온의 3분기 실적") == ["오리온"]  # 조사는 붙어도 된다
    assert NAMES.find("중소기업 대상 지원") == []  # 두 글자 이름은 쓰지 않는다
    assert NAMES.find("비한국전력 계열") == []  # 앞이 한글이면 다른 낱말


def test_classifier_macro_vs_company():
    macro = CLASSIFIER.label(item("한은 '매파 점도표'에 추가 인상 무게…국고채 금리 상승"))
    assert macro.section == MACRO
    assert macro.macros == ["통화정책", "금리·채권"] and macro.companies == []

    company = CLASSIFIER.label(item("삼성전자, 3분기 영업이익 12조…HBM 판매 늘어"))
    assert company.section == COMPANY
    assert company.companies == ["삼성전자"] and company.industries == ["반도체"]
    assert company.tag == "실적"

    # 제목의 회사·인수 소식이 발췌의 거시 낱말보다 무겁다
    deal = CLASSIFIER.label(
        item("홈플러스 매각에 1곳 인수의향서 제출", excerpt_text="금융당국은 자본시장 영향을 본다")
    )
    assert deal.section == COMPANY

    # 거시도 기업도 아닌 기사는 버린다
    assert CLASSIFIER.label(item("[사진] 이 악문 김동민")).section == ""
    # 공시는 늘 기업이고, 수집기가 붙인 회사·태그를 그대로 쓴다
    filing = CLASSIFIER.label(
        item("대상 · 주요사항보고서", kind="filing", companies=["대상"], tag="주요사항")
    )
    assert (filing.section, filing.companies, filing.tag) == (COMPANY, ["대상"], "주요사항")


def test_classifier_english_and_industries():
    us = CLASSIFIER.label(item("Fed signals rate cut as Treasury yields fall", region="US"))
    assert us.section == MACRO and "통화정책" in us.macros and "금리·채권" in us.macros
    chip = CLASSIFIER.label(item("Nvidia shares jump on data center demand", region="US"))
    assert chip.section == COMPANY and {"반도체", "AI·소프트웨어"} <= set(chip.industries)
    # "S&P" 신용평가사 이름은 증시 주제가 아니다
    rating = CLASSIFIER.label(item("S&P warns Nvidia credit rating could be cut", region="US"))
    assert rating.section == COMPANY and rating.macros == []


def test_off_topic_rules_use_url_section_and_title_prefix():
    rules = OffTopicRules()
    # 실제로 모인 기사 주소 (2026-11-26~27)
    assert rules.reason("https://www.yna.co.kr/view/AKR20261126192900007", "강원 3-2 키치")
    assert rules.reason("https://www.mk.co.kr/news/sports/12219000", "류현진 복귀")
    assert rules.reason("https://www.mt.co.kr/sports/2026/11/26/2026112613151369658", "골")
    assert rules.reason("https://biz.chosun.com/sports/sports_photo/2026/11/27/X/", "환호")
    # 사회 섹션은 통째로 거르지 않는다 (회장 재판·주가조작 기사가 있다)
    assert not rules.reason("https://www.mk.co.kr/news/society/12218976", "구본현 주가조작 기소")
    assert not rules.reason("https://www.yna.co.kr/view/AKR20261126077400002", "한은 금리 인상")
    # 제목 머리말과 경기 결과
    assert rules.reason("https://example.com/1", "[인사]삼성증권")
    assert rules.reason("https://example.com/2", "[부고] 김익환(전 기아자동차 부회장)씨 모친상")
    assert rules.reason("https://example.com/3", "[사진]치어리더 임혜진,'미소가 아름다워'")
    assert rules.reason("https://example.com/4", "[여자농구 용인전적] 삼성생명 74-64 신한은행")
    assert not rules.reason("https://example.com/5", "[단독] 삼성전자 HBM4 공급")
    assert not rules.reason("https://example.com/6", "[속보] 한은, 기준금리 인상")


def test_classifier_drops_non_economic_news():
    def section(title, url="https://example.com/x"):
        return CLASSIFIER.label(
            RawItem(source="t", kind="news", title=title, url=url, published_at=NOW)
        ).section

    # 흔한 산업 낱말("AI", "로봇") 하나로는 기업 기사가 아니다
    assert section("토익도 AI 커닝 방지 대책…'안경 바꿔치기' 못 하게") == ""
    assert section("남극 200㎞ 누비며 장비 설치까지…극한지 휴머노이드 개발 착수") == ""
    # 돈·시장 이야기가 함께 있으면 기업 기사다
    assert section('[단독] "AI 호황은 이제 시작" 잭팟 예고…220조 쏟아붓는다') == COMPANY
    assert section("폭락장서 역주행한 화장품주…내년 초 본격 반등") == COMPANY
    # 흔하지 않은 산업 낱말은 그것만으로 기업 기사다
    assert section("이틀 만에 15% '뚝'…마이크론 덮친 메모리 가격 정점론") == COMPANY
    # 사건·사고는 제목에 회사·거시 주제가 없으면 거른다
    assert section('"불 났어요" 전화 후 연락 두절…인천 공장 화재 현장서 시신 발견') == ""
    assert section("삼성전자 공장 화재로 HBM 생산 차질") == COMPANY
    # "추락" 은 주가에도 쓴다
    assert section("반도체에 가려진 조방원 추락…조선 반토막, 방산·원전 휘청") == COMPANY
    # 영문 거시 표현
    assert section("BOK raises rate to 3.25% as chip boom lifts growth outlook") == MACRO
    # 주소의 섹션이 스포츠면 회사 이름(구단)이 나와도 거른다
    sports = "https://www.yna.co.kr/view/AKR20261126192900007"
    assert section("삼성전자 구단, 3연승", url=sports) == ""


def test_earnings_signal():
    # 예상과 비교하지 않은 "사상 최대 실적" 은 서프라이즈가 아니다
    assert earnings_signal("코스맥스, '상고하저' 깨고 사상 최대 실적") == ""
    assert earnings_signal("코스맥스 3분기 영업이익, 컨센서스 상회") == SURPRISE
    assert earnings_signal("Dell earnings beat on AI strength") == SURPRISE
    assert earnings_signal("LG생활건강 3분기 영업이익 시장 예상치 하회…어닝 쇼크") == SHOCK
    assert earnings_signal("Target misses on quarterly revenue, cuts guidance") == SHOCK
    assert earnings_signal("물가 상승률 예상치 상회") == ""  # 실적 기사가 아니다
    assert earnings_signal("삼성전자 3분기 실적 발표 예정") == ""  # 좋고 나쁨이 없다
    labeled = CLASSIFIER.label(item("삼성전자, 3분기 어닝 서프라이즈…영업이익 12조"))
    assert labeled.earnings == SURPRISE and labeled.section == COMPANY


# ── 하루 주요 뉴스 고르기 ─────────────────────────────────


def candidate(cid, section, *, publishers=1, earnings="", summarized=False, minutes=0):
    return PickCandidate(
        cluster_id=cid,
        section=section,
        publishers=publishers,
        earnings=earnings,
        tag="",
        companies=1 if section == COMPANY else 0,
        industries=0,
        macros=1 if section == MACRO else 0,
        has_excerpt=True,
        summarized=summarized,
        published_at=NOW + timedelta(minutes=minutes),
    )


def test_picker_takes_most_covered_per_section():
    picker = DailyPicker(macro=2, company=2)
    cands = [
        candidate(1, MACRO, publishers=5),
        candidate(2, MACRO, publishers=4),
        candidate(3, MACRO, publishers=3),  # 거시 2개를 넘는다
        candidate(4, COMPANY, publishers=1),
        candidate(5, COMPANY, publishers=1, earnings=SURPRISE),
        candidate(6, COMPANY, publishers=1, minutes=-60),  # 같은 점수면 최근 것
    ]
    assert picker.pick(cands) == [1, 2, 5, 4]


def test_picker_does_not_borrow_between_sections():
    # 거시·기업을 따로 센다: 기업이 모자라도 거시를 더 담지 않는다
    picker = DailyPicker(macro=2, company=3)
    cands = [candidate(i, MACRO, publishers=5 - i) for i in range(1, 5)] + [candidate(9, COMPANY)]
    assert sorted(picker.pick(cands)) == [1, 2, 9]


def test_picker_keeps_already_summarized():
    picker = DailyPicker(macro=0, company=1)
    fresh = candidate(1, COMPANY, publishers=1, minutes=10)
    done = candidate(2, COMPANY, publishers=1, summarized=True)
    assert picker.pick([fresh, done]) == [2]  # 다시 골라도 요약 호출을 새로 쓰지 않게


def test_picker_skips_read_and_fills_with_next():
    picker = DailyPicker(macro=2, company=0)
    cands = [candidate(i, MACRO, publishers=5 - i) for i in range(1, 5)]
    assert picker.pick(cands) == [1, 2]
    cands[0] = replace(cands[0], read=True)  # 1등을 읽으면 3등이 들어온다
    assert picker.pick(cands) == [2, 3]


# ── 뜨는 산업 · 실적 ──────────────────────────────────────


def view(cid, *, industries=(), earnings="", kind="news", tag="", count=1, title="제목"):
    return ClusterView(
        id=cid,
        kind=kind,
        title=title,
        section=COMPANY,
        companies=["회사"],
        macros=[],
        industries=list(industries),
        earnings=earnings,
        tag=tag,
        form="",
        important=False,
        picked=True,
        region="KR",
        published_at=NOW,
        article_count=count,
        read=False,
        summary_status="none",
        articles=[
            ArticleView(
                title=title, url=f"https://x/{cid}", excerpt="", publisher="p", published_at=NOW
            )
        ],
    )


def test_trends_rank_by_jump_over_previous_days():
    today = [view(i, industries=["반도체"]) for i in range(4)]
    today += [view(10 + i, industries=["조선"], count=i + 1, title=f"조선 {i}") for i in range(3)]
    today += [view(20, industries=["로봇"])]  # 하루 한 건은 뜬다고 보지 않는다
    previous = [view(100 + i, industries=["반도체"]) for i in range(9)]  # 3일 평균 3건
    trend = TrendAnalyzer().build(day="2026-11-26", today=today, previous=previous, previous_days=3)
    assert [(t.name, t.count, t.previous_avg) for t in trend.industries] == [
        ("조선", 3, 0.0),  # +3
        ("반도체", 4, 3.0),  # +1
    ]
    assert (
        trend.industries[0].top_title == "조선 2" and trend.industries[0].top_url == "https://x/12"
    )


def test_trends_list_earnings():
    today = [
        view(1, earnings=SHOCK, count=3),
        view(2, earnings=SURPRISE, count=1),
        view(3, kind="filing", tag="실적", title="삼성전자 · 영업(잠정)실적(공정공시)"),
        view(4, kind="filing", tag="수주"),
    ]
    trend = TrendAnalyzer().build(day="d", today=today, previous=[], previous_days=3)
    assert [(e.cluster_id, e.label) for e in trend.earnings] == [
        (2, "서프라이즈"),
        (1, "쇼크"),
        (3, "실적 공시"),
    ]


# ── 요약 형식 ─────────────────────────────────────────────

ARTICLES = [
    SourceArticle(
        title="삼성전자, 3분기 영업이익 12조…시장 예상치 상회",
        excerpt="삼성전자가 3분기 영업이익 12조원을 기록해 시장 예상치를 웃돌았다. "
        "증권가에서는 HBM 판매가 실적을 이끌었다는 분석이 나온다.",
        publisher="연합뉴스",
        day="2026-11-26",
    )
]
GOOD = (
    "요약:\n- 삼성전자가 3분기 영업이익 12조원을 냈다.\n- 시장 예상치를 웃돌았다.\n"
    "- 3분기 실적: HBM 판매가 이끌었다.\n"
    "구분: 기업\n기업: 삼성전자, 없는회사\n산업: 반도체, 없는산업\n실적: 서프라이즈\n태그: 실적\n"
    "사실:\n- 3분기 영업이익 12조원을 기록했다.\n"
    "의견:\n- 증권가는 HBM 판매가 실적을 이끌었다고 본다.\n- 주가가 20% 오를 것이다."
)


def test_summary_parse_and_verify_numbers():
    fmt = SummaryFormat()
    parsed = fmt.parse(GOOD)
    assert parsed.tag == "실적" and parsed.section == COMPANY
    assert parsed.companies == ["삼성전자", "없는회사"]
    assert parsed.earnings == SURPRISE
    # 여러 줄 응답에서 "3분기 실적:" 같은 문장 속 낱말을 항목 이름으로 잘못 읽지 않는다
    assert parsed.lines[2] == "3분기 실적: HBM 판매가 이끌었다."
    assert len(parsed.lines) == 3 and len(parsed.opinions) == 2

    verified = fmt.verify(parsed, ARTICLES)
    assert verified.dropped == 1  # "20%" 는 원문에 없는 숫자라 그 줄을 버렸다
    assert verified.opinions == ["증권가는 HBM 판매가 실적을 이끌었다고 본다."]
    twelve = next(n for n in verified.numbers if n.value.startswith("12"))
    assert twelve.sentence.startswith("삼성전자가 3분기 영업이익 12조원을 기록해")


def test_summary_labels_are_checked_against_source():
    fmt = SummaryFormat()
    labels = fmt.verify_labels(fmt.parse(GOOD), ARTICLES)
    assert labels.companies == ["삼성전자"]  # 원문에 없는 회사는 버린다
    assert labels.industries == ["반도체"]  # 목록에 없는 산업은 버린다
    assert labels.earnings == SURPRISE  # 원문에 "예상치" 가 있으니 받아들인다

    no_basis = [SourceArticle("삼성전자 3분기 영업이익 12조", "", "연합뉴스", "2026-11-26")]
    assert fmt.verify_labels(fmt.parse(GOOD), no_basis).earnings is None  # 근거 없으면 고치지 않음
    said_none = fmt.parse(GOOD.replace("실적: 서프라이즈", "실적: 없음"))
    assert fmt.verify_labels(said_none, ARTICLES).earnings == ""  # "없음" 은 판정을 지운다


def test_summary_parse_tolerates_free_text_and_one_line():
    parsed = SummaryFormat().parse("삼성전자가 자사주를 산다. 주주환원 조치다.")
    assert parsed == ParsedSummary(lines=["삼성전자가 자사주를 산다.", "주주환원 조치다."])
    one_line = SummaryFormat().parse("요약: - 금리 동결 구분: 거시 기업: 없음 태그: 거시")
    assert one_line.lines == ["금리 동결"] and one_line.section == MACRO
    assert one_line.companies == [] and one_line.earnings is None


def test_summary_input_contains_only_title_excerpt_and_industry_list():
    text = SummaryFormat().build_input(ARTICLES)
    assert "[산업 목록] 반도체, 2차전지" in text
    assert ARTICLES[0].title in text and ARTICLES[0].excerpt in text
    assert "관심종목" not in text
    assert isinstance(NOW, datetime)
