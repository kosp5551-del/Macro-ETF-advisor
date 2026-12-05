"""기사 분류: 거시/기업 구분, 거시 주제, 산업, 회사 이름, 실적 서프라이즈·쇼크.

외부 호출도 DB 도 모르는 순수 로직이다. 입력(제목·발췌)이 같으면 결과가 같다.
요약(LLM)이 끝난 묶음은 summary.SummaryFormat 이 검증한 판정으로 일부를 고친다.
"""

import re
from collections.abc import Iterable
from dataclasses import dataclass, field

from app.news.collectors import RawItem
from app.news.relevance import OffTopicRules
from app.news.textutil import count_hits, guess_tag, match_names

MACRO = "macro"
COMPANY = "company"

# 찾을 말 고르는 법 (2026-11-26 실제 피드 1,035건으로 확인한 잘못 걸림을 피한다):
# - 다른 말 안에 들어가는 한글 낱말은 쓰지 않거나 더 긴 말로 쓴다.
#   예: "유가"(유가증권), "통상"(통상적으로), "전세"(전세계), "재정"(재정비), "다우"(다우기술),
#       "수출입"(수출입은행), "유통"(유통주식), "은행"(한국은행).
# - 앞에 "^" 를 붙인 말은 바로 앞이 한글이 아닐 때만 찾는다 ("^한은" 은 "신한은행" 에 안 걸린다).
# - 영문은 단어 단위로 찾는다. "S&P" 는 신용평가사 이름과 겹쳐서 "S&P 500" 만 쓴다.

# fmt: off
# 거시 주제. 이름 -> 기사에서 찾을 말 (한국어·영어)
MACRO_TOPICS: dict[str, list[str]] = {
    "통화정책": [
        "기준금리", "금통위", "통화정책", "한국은행", "^한은", "연준", "파월", "FOMC", "ECB",
        "BOJ", "일본은행", "Federal Reserve", "Federal Open Market Committee", "Fed", "Powell",
        "rate cut", "rate hike", "monetary policy", "discount rate", "Bank of Korea", "BOK",
        "central bank", "benchmark rate", "benchmark rates", "raises rate", "cuts rate",
        "interest rate", "interest rates",
    ],
    "금리·채권": [
        "금리", "국채", "국고채", "채권", "회사채", "Treasury yields", "Treasury yield",
        "bond yields", "bond market", "10-year",
    ],
    "환율": [
        "환율", "원/달러", "원·달러", "원-달러", "달러 강세", "달러 약세", "달러화", "달러인덱스",
        "엔화", "위안화", "exchange rate", "dollar index", "stronger dollar", "weaker dollar",
        "currency", "yen", "yuan",
    ],
    "물가": ["물가", "인플레이션", "인플레", "CPI", "PCE", "PPI", "inflation", "consumer prices"],
    "고용": [
        "고용", "실업률", "취업자", "일자리", "jobs report", "payrolls", "unemployment",
        "jobless claims", "labor market",
    ],
    "성장·경기": [
        "GDP", "성장률", "성장전망", "성장 전망", "growth forecast", "경기 침체", "경기침체",
        "경기 둔화", "경기둔화", "경기 회복", "경기 부양",
        "경기부양", "소매판매", "소비심리", "민간소비", "산업생산", "PMI", "recession",
        "economic growth", "retail sales", "consumer spending", "economy",
    ],
    "무역·관세": [
        "관세", "무역수지", "무역 갈등", "통상 협상", "통상협상", "통상당국", "통상 압박",
        "수출입 동향", "경상수지", "수출액", "tariff", "tariffs", "trade war", "trade deal",
        "exports", "imports",
    ],
    "원자재": [
        "국제유가", "유가 상승", "유가 하락", "유가 급등", "유가 급락", "고유가", "저유가", "원유",
        "금값", "금 가격", "구리값", "원자재", "OPEC", "oil prices", "crude", "WTI", "Brent",
        "gold prices", "copper prices",
    ],
    "부동산": [
        "부동산", "집값", "아파트", "주택시장", "주택 시장", "전셋값", "전세가",
        "전세 시장", "분양가", "미분양", "일반분양", "분상제", "청약", "공공주택", "공공임대",
        "housing market", "home prices", "mortgage rates", "home sales",
    ],
    "증시": [
        "코스피", "코스닥", "증시", "뉴욕증시", "나스닥", "다우지수", "다우존스", "S&P 500",
        "Nasdaq", "Dow Jones", "Wall Street", "stock market", "stock futures", "Russell 2000",
        "Kospi", "Nikkei", "Hang Seng", "market rally", "market pullback", "sell-off", "selloff",
    ],
    "재정·정책": [
        "예산안", "추경", "세법", "세제 개편", "세제개편", "재정적자", "재정 적자", "재정정책",
        "재정 정책", "재정건전성", "재정지출", "국가채무", "법인세", "fiscal", "budget deficit",
        "government shutdown", "debt ceiling",
    ],
    "자본시장 제도": [
        "금융위", "금융위원회", "금감원", "금융감독원", "금융당국", "자본시장", "밸류업", "공매도",
        "상법 개정", "상법개정",
    ],
}

# 산업. 이름 -> 기사에서 찾을 말. 대표 회사·인물 이름도 그 산업의 신호로 쓴다.
INDUSTRIES: dict[str, list[str]] = {
    "반도체": [
        "반도체", "메모리", "D램", "디램", "낸드", "HBM", "파운드리", "칩", "semiconductor",
        "chip", "chips", "chipmaker", "Nvidia", "엔비디아", "TSMC", "SK하이닉스", "Micron",
        "Broadcom", "Jensen Huang", "젠슨 황",
    ],
    "2차전지": [
        "2차전지", "이차전지", "배터리", "양극재", "음극재", "전고체", "리튬", "battery",
        "batteries", "lithium",
    ],
    "자동차": [
        "자동차", "완성차", "전기차", "현대차", "^기아", "테슬라", "automaker", "Tesla", "EV",
        "electric vehicle",
    ],
    "조선": ["조선사", "조선업", "조선주", "선박", "LNG운반선", "K-조선", "shipbuilding"],
    "방산": ["방산", "방위산업", "K9", "미사일", "전투기", "defense", "Lockheed"],
    "우주항공": [
        "우주항공", "우주", "위성", "발사체", "스페이스X", "SpaceX", "satellite", "rocket",
    ],
    "바이오·제약": [
        "바이오", "제약사", "제약업", "신약", "임상", "기술수출", "FDA", "biotech", "pharma",
        "drugmaker", "Eli Lilly", "Pfizer",
    ],
    "AI·소프트웨어": [
        "AI", "인공지능", "클라우드", "데이터센터", "소프트웨어", "플랫폼", "네이버", "카카오",
        "OpenAI", "Microsoft", "Google", "Alphabet", "Meta", "software", "cloud", "data center",
        "구글", "애플", "오픈AI", "앤트로픽", "마이크로소프트", "아마존",
    ],
    "게임·엔터": ["게임", "엔터", "K팝", "웹툰", "콘텐츠", "video game", "streaming", "Netflix"],
    "금융": [
        "시중은행", "은행권", "은행주", "인터넷은행", "증권사", "증권주", "보험사", "보험주",
        "카드사", "금융지주", "퇴직연금", "가상자산", "비트코인", "bank", "banks", "insurer",
        "crypto", "bitcoin", "JPMorgan", "스테이블코인", "stablecoin",
    ],
    "건설": ["건설사", "건설업", "분양", "시공", "재건축", "재개발", "homebuilder", "construction"],
    "에너지·원전": [
        "원전", "원자력", "SMR", "태양광", "풍력", "수소", "정유", "전력망", "전력난", "전력 수요",
        "nuclear", "solar", "utility", "utilities",
    ],
    "화학·철강": ["석유화학", "화학", "철강", "포스코", "신소재", "chemical", "steel"],
    "유통·소비재": [
        "유통업", "유통가", "유통사", "백화점", "편의점", "이커머스", "쿠팡", "화장품", "뷰티",
        "식품", "면세점", "retailer", "retailers", "e-commerce", "Walmart", "consumer goods",
        "K-beauty", "cosmetics",
    ],
    "통신": ["통신사", "이동통신", "5G", "6G", "telecom"],
    "운송·물류": ["항공사", "해운", "물류", "택배", "airline", "airlines", "shipping", "logistics"],
    "로봇": ["로봇", "휴머노이드", "robot", "robots", "robotics", "humanoid"],
}

# 산업 낱말 중 경제 밖에서도 흔히 쓰이는 말. 이런 말로만 산업이 잡힌 기사는 글에 경제 낱말
# (ECONOMY_CONTEXT)이 함께 있어야 기업 기사로 본다. 산업 이름표는 그대로 붙는다.
# (2026-11-26~27 실제 기사: "토익도 AI 커닝 방지 대책", "김가연 … 게임부부", "남극 탐사 휴머노이드",
#  "[인사] 농림축산식품부" 가 이 말 하나로 기업 기사가 됐다. 반대로 "AI 투자 220조",
#  "KT클라우드 안산 AI 데이터센터" 는 경제 기사라서 남겨야 한다.)
WEAK_INDUSTRY_WORDS = frozenset({
    "AI", "인공지능", "소프트웨어", "플랫폼", "software", "게임", "엔터", "K팝", "웹툰", "콘텐츠",
    "video game", "streaming", "우주", "위성", "발사체", "satellite", "rocket", "로봇",
    "휴머노이드", "robot", "robots", "robotics", "humanoid", "식품", "화학", "미사일", "전투기",
    "defense", "태양광", "풍력", "수소", "solar", "물류", "택배", "뷰티", "화장품", "EV",
    "utility", "utilities", "bank", "banks", "construction",
})
STRONG_INDUSTRIES: dict[str, list[str]] = {
    name: [k for k in words if k not in WEAK_INDUSTRY_WORDS] for name, words in INDUSTRIES.items()
}
# 흔한 산업 낱말과 함께 있으면 경제 기사로 보는 말 (돈·시장·기업 활동)
ECONOMY_CONTEXT = (
    "투자", "시장", "주가", "주식", "증시", "株", "매출", "영업이익", "영업익", "이익", "순익",
    "실적", "수익", "수출", "수입", "가격", "억원", "조원", "억달러", "달러", "펀드", "상장",
    "공모", "기업", "업계", "업체", "산업", "사업", "출시", "계약", "수주", "인수", "합병", "지분",
    "과징금", "관세", "공급", "수요", "생산", "점유율", "목표가", "강세", "약세", "급등", "급락",
    "폭락", "반등", "판매", "유치", "규제", "세액공제", "보조금", "구조조정", "협상", "기술주",
    "테마", "종목", "특징주", "매도", "매수", "거품", "버블", "invest", "investment", "market",
    "stock", "stocks", "shares", "revenue", "sales", "price", "prices", "billion", "million",
    "deal", "IPO", "profit", "business",
)  # fmt: skip
# "220조 쏟아붓는다", "1천억 규모" 처럼 숫자에 붙은 큰 금액 단위도 경제 낱말로 본다
_BIG_MONEY = re.compile(r"\d[\d,.]*\s*[천백]?\s*(조|억)")
# 사건·사고 제목. 제목에 회사나 거시 주제가 함께 없으면 경제 기사로 보지 않는다
# ("인천 공장 화재 현장서 시신 발견" 은 "공장" 하나로 기업 기사가 됐었다).
ACCIDENT_WORDS = (
    "화재", "불길", "시신", "숨져", "숨진", "사망", "부상자", "실종", "살인", "폭행", "성폭행",
    "체포", "구속영장", "음주운전", "교통사고", "흉기",  # "추락" 은 주가에도 써서 넣지 않는다
)

# 특정 회사 이야기임을 알려 주는 말
COMPANY_WORDS = (
    "실적", "영업이익", "영업익", "매출", "순이익", "수주", "공급계약", "인수", "매각", "합병",
    "M&A", "출시", "신제품", "공장", "CEO", "대표이사", "회장", "주가", "상장", "IPO", "자사주",
    "배당", "취득", "지분", "MOU", "업무협약", "출자", "earnings", "revenue", "shares",
    "acquisition", "acquire", "merger", "launch", "buyback", "dividend", "stake", "rating",
)

# 회사 실적 기사임을 알려 주는 말 (서프라이즈·쇼크 판정은 이 말이 있을 때만 한다)
EARNINGS_WORDS = (
    "실적", "영업이익", "영업익", "매출", "순이익", "분기", "earnings", "revenue", "profit",
    "quarter", "quarterly", "EPS", "guidance", "results",
)
# 서프라이즈·쇼크는 "시장 예상과 비교해" 좋았다·나빴다는 뜻으로만 쓴다. "사상 최대 실적",
# "호실적" 처럼 예상과 비교하지 않은 말은 넣지 않는다 (2026-11-26 실제 요약에서 LLM 도
# "사상 최대 실적" 기사를 서프라이즈가 아니라고 판정했다. 규칙과 LLM 의 뜻을 맞춘다).
SURPRISE_WORDS = (
    "어닝 서프라이즈", "어닝서프라이즈", "깜짝 실적", "깜짝실적", "예상치 상회", "예상치를 상회",
    "전망치 상회", "컨센서스 상회", "기대 이상", "웃돌", "beat", "beats", "tops estimates",
    "topped estimates", "above expectations", "better-than-expected", "better than expected",
    "raises guidance", "raised guidance",
)
SHOCK_WORDS = (
    "어닝 쇼크", "어닝쇼크", "실적 쇼크", "실적쇼크", "어닝 미스", "예상치 하회", "예상치를 하회",
    "전망치 하회", "컨센서스 하회", "기대 이하", "밑돌", "miss", "misses", "missed",
    "below expectations", "worse-than-expected", "worse than expected", "cuts guidance",
    "cut guidance", "lowers guidance", "disappointing",
)
# 시장 예상과 비교한 표현. LLM 의 서프라이즈·쇼크 판정은 원문에 이런 말이 있을 때만 받아들인다.
EXPECTATION_WORDS = (
    *SURPRISE_WORDS, *SHOCK_WORDS, "예상", "전망치", "컨센서스", "기대", "estimate", "estimates",
    "expectation", "expectations", "expected", "consensus", "forecast",
)
# fmt: on

SURPRISE = "서프라이즈"
SHOCK = "쇼크"


@dataclass
class Labels:
    """기사(또는 묶음) 하나의 분류 결과."""

    section: str = ""  # macro | company | "" (어느 쪽도 아님 -> 저장하지 않는다)
    macros: list[str] = field(default_factory=list)
    industries: list[str] = field(default_factory=list)
    companies: list[str] = field(default_factory=list)
    earnings: str = ""  # 서프라이즈 | 쇼크 | ""
    tag: str = ""


def earnings_signal(text: str) -> str:
    """실적 기사에서 예상보다 좋았는지(서프라이즈)·나빴는지(쇼크). 판단할 수 없으면 ""."""
    if not count_hits(text, EARNINGS_WORDS):
        return ""
    good, bad = count_hits(text, SURPRISE_WORDS), count_hits(text, SHOCK_WORDS)
    if good > bad:
        return SURPRISE
    if bad > good:
        return SHOCK
    return ""


def mentions_expectation(text: str) -> bool:
    return count_hits(text, EXPECTATION_WORDS) > 0


# 회사 이름 바로 뒤에 붙어도 되는 조사 (그 밖의 한글이 붙으면 더 긴 다른 이름의 앞부분으로 본다)
_PARTICLES = frozenset(
    "이 가 은 는 을 를 의 와 과 도 에 서 로 만 측 에서 에게 으로 까지 부터 보다 처럼 이나 이랑 "
    "이다 이며 이자 이고 과의 와의 에도 에는 에선 으로는 로는 와도 과도 만의 마저 조차".split()
)


def _is_word_char(ch: str) -> bool:
    return ch.isalnum() or "가" <= ch <= "힣"


def _is_hangul(ch: str) -> bool:
    return "가" <= ch <= "힣"


class CompanyNames:
    """상장사 이름표(DART)로 글에서 회사 이름을 찾는다.

    - 두 글자 이름(대상, 효성 ...)은 보통 낱말과 겹치기 쉬워서 쓰지 않는다.
    - 이름 바로 앞이 한글·영숫자면 다른 낱말의 일부로 보고 건너뛴다 ("한국전력" 안의 "전력").
    - 이름 바로 뒤에 한글이 붙으면 조사일 때만 받는다
      ("삼성전자가" O, "오리온이엔씨" 의 "오리온" X).
      2026-11-26 실제 피드에서 "오리온이엔씨" 기사가 "오리온" 으로 잡혀 넣은 규칙이다.
    """

    MIN_LENGTH = 3

    def __init__(self, names: Iterable[str] = ()) -> None:
        self._names = {n for n in names if len(n) >= self.MIN_LENGTH}
        self._lengths = sorted({len(n) for n in self._names}, reverse=True)

    def __len__(self) -> int:
        return len(self._names)

    def find(self, text: str) -> list[str]:
        found: list[str] = []
        i, n = 0, len(text)
        while i < n:
            if i == 0 or not _is_word_char(text[i - 1]):
                hit = next(
                    (
                        text[i : i + k]
                        for k in self._lengths
                        if text[i : i + k] in self._names and self._ends_word(text, i + k)
                    ),
                    "",
                )
                if hit:
                    if hit not in found:
                        found.append(hit)
                    i += len(hit)
                    continue
            i += 1
        return found

    @staticmethod
    def _ends_word(text: str, end: int) -> bool:
        """이름이 text[end] 앞에서 끝나는 낱말인지: 뒤가 한글이 아니거나, 붙은 한글이 조사다."""
        tail = end
        while tail < len(text) and _is_hangul(text[tail]):
            tail += 1
        return tail == end or text[end:tail] in _PARTICLES


class NewsClassifier:
    """기사 제목·발췌로 거시/기업 구분과 주제·산업·회사·실적 신호를 붙인다."""

    def __init__(
        self, companies: CompanyNames | None = None, off_topic: OffTopicRules | None = None
    ) -> None:
        self.companies = companies or CompanyNames()
        self.off_topic = off_topic or OffTopicRules()

    def label(self, item: RawItem) -> Labels:
        if item.kind == "news" and self.off_topic.reason(item.url, item.title):
            return Labels()  # 스포츠·연예·사진·인사 등: 거시도 기업도 아님
        text = f"{item.title} {item.excerpt}"
        title_companies = list(dict.fromkeys([*item.companies, *self.companies.find(item.title)]))
        companies = list(dict.fromkeys([*title_companies, *self.companies.find(item.excerpt)]))
        labels = Labels(
            macros=match_names(text, MACRO_TOPICS),
            industries=match_names(text, INDUSTRIES),
            companies=companies,
            earnings=earnings_signal(text) if item.kind == "news" else "",
            tag=item.tag or guess_tag(text, has_company=bool(companies)),
        )
        if item.kind == "filing":
            labels.section = COMPANY
        else:
            labels.section = self.section(
                item.title,
                item.excerpt,
                labels,
                title_companies=len(title_companies),
                title_macros=len(match_names(item.title, MACRO_TOPICS)),
                strong_industry=bool(match_names(text, STRONG_INDUSTRIES))
                or bool(labels.industries and self.economy_context(text)),
            )
        return labels

    @staticmethod
    def economy_context(text: str) -> bool:
        """돈·시장·기업 활동을 말하는 글인지 (흔한 산업 낱말만 잡힌 기사를 살릴지 정한다)."""
        return bool(count_hits(text, ECONOMY_CONTEXT) or _BIG_MONEY.search(text))

    @staticmethod
    def section(
        title: str,
        excerpt: str,
        labels: Labels,
        *,
        title_companies: int,
        title_macros: int,
        strong_industry: bool | None = None,
    ) -> str:
        """회사·실적 신호와 거시 신호 중 센 쪽. 제목에 나온 신호를 발췌보다 무겁게 친다.

        둘 다 없으면 "" (거시도 기업도 아님). 산업은 흔한 낱말("AI", "게임") 하나로만 잡힌 것은
        신호로 치지 않는다. 사건·사고 제목은 제목에 회사·거시 주제가 없으면 "" 이다.
        """
        if strong_industry is None:
            strong_industry = bool(labels.industries)
        if title_companies == 0 and title_macros == 0 and count_hits(title, ACCIDENT_WORDS):
            return ""
        company = 3 * title_companies + (len(labels.companies) - title_companies)
        company += 2 * count_hits(title, COMPANY_WORDS) + count_hits(excerpt, COMPANY_WORDS)
        company += (3 if labels.earnings else 0) + (1 if strong_industry else 0)
        macro = 3 * title_macros + (len(labels.macros) - title_macros)
        if company == 0 and macro == 0:
            return ""
        if company > macro:
            return COMPANY
        if macro > company:
            return MACRO
        return COMPANY if labels.companies or labels.industries else MACRO
