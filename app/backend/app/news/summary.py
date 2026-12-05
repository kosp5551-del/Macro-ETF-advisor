"""기사 묶음 요약의 입력·출력 형식과 검증. 외부 호출도 DB 도 모르는 순수 로직이다.

- 묶음 하나가 "글" 하나다. 제목 + 발췌만 넣는다 (본문 전체는 가져오지도 저장하지도 않는다).
- core 의 요약기는 글마다 문자열 하나를 돌려준다. 그 문자열 안에 줄 형식
  (요약/구분/기업/산업/실적/태그/사실/의견)을 쓰도록 글 머리에 형식 안내를 붙인다.
  형식을 안 지킨 응답은 통째로 요약 문장으로만 쓴다.
- 검증은 LLM 을 믿지 않고 여기서 한다:
  요약에 나온 숫자가 원문(제목·발췌)에 그대로 없으면 그 줄을 버린다. 남은 숫자는 원문 문장을 붙인다.
  회사 이름은 원문에 나오는 것만, 산업은 정해 둔 목록에 있는 것만 받는다.
  실적 서프라이즈·쇼크는 원문에 시장 예상과 비교하는 말이 있을 때만 받는다.
"""

import re
from dataclasses import dataclass, field

from app.news.classify import COMPANY, INDUSTRIES, MACRO, SHOCK, SURPRISE, mentions_expectation
from app.news.textutil import TAGS, find_evidence, numbers_in

MAX_ARTICLES = 5
FORMAT_VERSION = "f3"

_GUIDE = (
    "[요약 형식 안내 {version}] 아래는 같은 사건을 다룬 기사 {count}건의 제목과 발췌다. "
    "이 글의 요약은 2~3문장 대신 아래 여덟 항목을 줄바꿈으로 나눈 문자열 하나로 쓴다.\n"
    "요약: 핵심 3줄. 각 줄은 '- ' 로 시작한다.\n"
    "구분: 거시 또는 기업 중 하나. 경제 전반·정책·시장 전체 이야기면 거시, "
    "특정 회사나 산업 이야기면 기업.\n"
    "기업: 이 사건의 중심 회사 이름을 원문 표기 그대로 쉼표로 나열. 없으면 없음.\n"
    "산업: [산업 목록] 가운데 관련된 것만 쉼표로 나열. 없으면 없음.\n"
    "실적: 회사 실적이 시장 예상보다 좋았다고 기사에 나오면 서프라이즈, 나빴다고 나오면 쇼크, "
    "그 밖에는 없음. '사상 최대 실적' 처럼 예상과 비교하지 않은 말만 있으면 없음.\n"
    "태그: 실적, 수주, 규제, 수급, 거시 중 하나.\n"
    "사실: 기사가 사실로 전한 내용. 각 줄은 '- ' 로 시작, 최대 3줄.\n"
    "의견: 기자·애널리스트의 전망, 해석, 평가. 각 줄은 '- ' 로 시작, 최대 3줄. 없으면 '- 없음'.\n"
    "규칙: 발췌에 없는 숫자는 쓰지 않는다. 숫자와 고유명사는 원문 표기 그대로 둔다. "
    "영어 기사도 한국어로 요약한다. '제목 기준', '발췌에 따르면', '내용이 제한적이다' 처럼 "
    "자료에 대한 설명은 쓰지 않는다. 발췌가 없으면 제목이 전하는 내용만 쓰고 줄 수를 줄인다.\n"
)
_FIELDS = ("요약", "구분", "기업", "산업", "실적", "태그", "사실", "의견")
_LABEL = re.compile(rf"^\s*({'|'.join(_FIELDS)})\s*[:：]\s*(.*)$")
_INLINE_LABEL = re.compile(rf"\s+({'|'.join(_FIELDS)})\s*[:：]")
_BULLET = re.compile(r"^\s*(?:[-•·*]|\d+[.)])\s*")
_EMPTY = {"없음", "없음.", "해당 없음", "-", ""}
_NUMBER_WITH_UNIT = re.compile(r"\d+(?:,\d{3})*(?:\.\d+)?(?:%|[가-힣]{1,3}|[A-Za-z]{1,3}\b)?")


@dataclass(frozen=True)
class SourceArticle:
    """요약의 재료가 되는 기사 한 건 (제목 + 발췌)."""

    title: str
    excerpt: str
    publisher: str
    day: str  # YYYY-MM-DD


@dataclass
class ParsedSummary:
    """LLM 응답을 항목별로 나눈 것. 아직 검증 전이다."""

    lines: list[str] = field(default_factory=list)
    section: str = ""  # macro | company | "" (응답에 없음)
    companies: list[str] = field(default_factory=list)
    industries: list[str] = field(default_factory=list)
    earnings: str | None = None  # None: 응답에 실적 항목이 없음 / "": 없음이라고 답함
    tag: str = ""
    facts: list[str] = field(default_factory=list)
    opinions: list[str] = field(default_factory=list)


@dataclass
class NumberEvidence:
    value: str  # 요약에 쓰인 숫자 (단위 포함)
    sentence: str  # 그 숫자가 나온 원문 문장


@dataclass
class VerifiedSummary:
    """숫자 검증을 통과한 요약. 화면에 그대로 보여준다."""

    lines: list[str] = field(default_factory=list)
    facts: list[str] = field(default_factory=list)
    opinions: list[str] = field(default_factory=list)
    numbers: list[NumberEvidence] = field(default_factory=list)
    dropped: int = 0  # 원문에 없는 숫자 때문에 버린 줄 수


@dataclass
class LabelUpdate:
    """검증을 통과한 LLM 의 분류 판정. 빈 값/None 은 "고치지 않음" 이다."""

    section: str = ""
    companies: list[str] = field(default_factory=list)
    industries: list[str] = field(default_factory=list)
    earnings: str | None = None
    tag: str = ""


def _split_names(values: list[str]) -> list[str]:
    names = re.split(r"[,，、]", " ".join(values))
    return [n.strip() for n in names if n.strip() not in _EMPTY]


class SummaryFormat:
    """묶음 요약의 형식: LLM 에 넘길 글 만들기, 응답 읽기, 숫자·분류 검증."""

    def build_input(self, articles: list[SourceArticle]) -> str:
        """LLM 에 넘길 글. 묶음에 저장해 두고 다시 쓰므로 core 의 캐시 키가 유지된다."""
        picked = articles[:MAX_ARTICLES]
        parts = [
            _GUIDE.format(version=FORMAT_VERSION, count=len(picked)),
            f"[산업 목록] {', '.join(INDUSTRIES)}",
        ]
        for i, a in enumerate(picked, 1):
            parts.append(f"[기사 {i}] {a.title} ({a.publisher or '출처 미상'}, {a.day})")
            if a.excerpt:
                parts.append(f"발췌: {a.excerpt}")
        return "\n".join(parts)

    def parse(self, text: str) -> ParsedSummary:
        """LLM 응답 문자열을 항목별로 나눈다. 형식이 달라도 예외를 던지지 않는다."""
        text = text.strip()
        if "\n" not in text:
            # 한 줄로 붙여 쓴 응답만 항목 이름 앞에서 나눈다.
            # 여러 줄 응답까지 나누면 "- 3분기 실적: ..." 같은 요약 문장이 잘린다.
            text = _INLINE_LABEL.sub(r"\n\1:", text)
        sections: dict[str, list[str]] = {}
        current = None
        for line in text.splitlines():
            m = _LABEL.match(line)
            if m:
                current = m.group(1)
                sections.setdefault(current, [])
                line = m.group(2)
            if current is None:
                continue
            item = _BULLET.sub("", line).strip()
            if item not in _EMPTY:
                sections[current].append(item)

        if not sections.get("요약"):
            # 형식을 지키지 않은 응답: 문장 단위로 잘라 요약 줄로만 쓴다
            flat = text.replace("\n", " ")
            plain = [s.strip() for s in re.split(r"(?<=[.!?])\s+", flat) if s.strip()]
            return ParsedSummary(lines=plain[:3])

        section_text = " ".join(sections.get("구분", []))
        earnings_text = " ".join(sections.get("실적", []))
        tag_text = " ".join(sections.get("태그", []))
        earnings = None
        if "실적" in sections:
            earnings = (
                SHOCK if SHOCK in earnings_text else SURPRISE if SURPRISE in earnings_text else ""
            )
        return ParsedSummary(
            lines=sections["요약"][:3],
            section=MACRO if "거시" in section_text else COMPANY if "기업" in section_text else "",
            companies=_split_names(sections.get("기업", [])),
            industries=_split_names(sections.get("산업", [])),
            earnings=earnings,
            tag=next((t for t in TAGS if t in tag_text), ""),
            facts=sections.get("사실", [])[:3],
            opinions=sections.get("의견", [])[:3],
        )

    def verify(self, parsed: ParsedSummary, articles: list[SourceArticle]) -> VerifiedSummary:
        """원문에 없는 숫자가 든 줄을 버리고, 남은 숫자마다 원문 문장을 붙인다."""
        picked = articles[:MAX_ARTICLES]
        # 근거 문장은 발췌의 문장을 먼저 찾고, 없으면 제목을 쓴다
        sources = [a.excerpt for a in picked if a.excerpt] + [a.title for a in picked]
        allowed = {n for text in sources for n in numbers_in(text)}
        allowed |= {n for a in picked for n in numbers_in(a.day)}  # 날짜는 우리가 넣어 준 정보다

        result = VerifiedSummary()
        for name in ("lines", "facts", "opinions"):
            for line in getattr(parsed, name):
                if all(n in allowed for n in numbers_in(line)):
                    getattr(result, name).append(line)
                else:
                    result.dropped += 1

        seen: set[str] = set()
        for line in (*result.lines, *result.facts, *result.opinions):
            for m in _NUMBER_WITH_UNIT.finditer(line):
                value = m.group(0).strip()
                number = numbers_in(value)[0]
                if number in seen:
                    continue
                sentence = find_evidence(number, sources)
                if sentence:
                    seen.add(number)
                    result.numbers.append(NumberEvidence(value=value, sentence=sentence))
        return result

    def verify_labels(self, parsed: ParsedSummary, articles: list[SourceArticle]) -> LabelUpdate:
        """원문에 없는 회사, 목록에 없는 산업, 근거 없는 서프라이즈·쇼크 판정을 버린다."""
        source = " ".join(f"{a.title} {a.excerpt}" for a in articles[:MAX_ARTICLES])
        lowered = source.lower()
        earnings = parsed.earnings
        if earnings and not mentions_expectation(source):
            earnings = None  # 근거가 없으면 판정을 고치지 않는다 (규칙 판정을 그대로 둔다)
        return LabelUpdate(
            section=parsed.section,
            companies=[c for c in parsed.companies if c.lower() in lowered],
            industries=[i for i in parsed.industries if i in INDUSTRIES],
            earnings=earnings,
            tag=parsed.tag,
        )
