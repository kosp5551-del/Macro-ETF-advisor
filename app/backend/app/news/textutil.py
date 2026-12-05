"""글자 다루기: 정리, 키워드 찾기, 중복 판단, 성격 태그, 숫자 근거 찾기.

여기 있는 것은 모두 결정적 규칙이다 (LLM 을 쓰지 않는다).
"""

import hashlib
import html
import re
from datetime import UTC, datetime
from difflib import SequenceMatcher
from email.utils import parsedate_to_datetime
from functools import lru_cache
from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit

EXCERPT_MAX = 300
TAGS = ("실적", "수주", "규제", "수급", "거시")

# ── 정리 ──────────────────────────────────────────────────


def clean_text(value: str | None) -> str:
    """HTML 태그와 엔티티를 걷어내고 공백을 한 칸으로 줄인다."""
    if not value:
        return ""
    text = re.sub(r"(?is)<(script|style)[^>]*>.*?</\1>", " ", value)
    text = re.sub(r"(?s)<[^>]+>", " ", text)
    text = html.unescape(html.unescape(text))  # &amp;quot; 처럼 두 번 감싼 경우가 있다
    text = re.sub(r"(?s)<[^>]+>", " ", text)
    return re.sub(r"\s+", " ", text).strip()


def excerpt(value: str | None, limit: int = EXCERPT_MAX) -> str:
    """발췌. 본문 전체를 저장하지 않도록 길이를 자른다."""
    text = clean_text(value)
    return text if len(text) <= limit else text[: limit - 1].rstrip() + "…"


def parse_datetime(value: str | None) -> datetime | None:
    """RSS(RFC 822)·Atom(ISO 8601) 날짜를 UTC (tz 없는 datetime) 로 바꾼다."""
    if not value:
        return None
    value = value.strip()
    try:
        dt = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError:
        try:
            # 매일경제 RSS 는 "+09:00" 처럼 콜론이 들어간 형식을 쓴다
            dt = parsedate_to_datetime(re.sub(r"([+-]\d\d):(\d\d)$", r"\1\2", value))
        except (TypeError, ValueError):
            return None
    if dt.tzinfo is None:
        return dt
    return dt.astimezone(UTC).replace(tzinfo=None)


def utcnow() -> datetime:
    return datetime.now(UTC).replace(tzinfo=None)


# ── URL ───────────────────────────────────────────────────

_TRACKING = re.compile(
    r"^(utm_.*|fbclid|gclid|mod|\.tsrc|tsrc|fromrss|trackingcode|oc|ref|cmpid|ncid|src|"
    r"sid|input|partnerid|rss)$",
    re.I,
)


def normalize_url(url: str) -> str:
    """같은 기사를 가리키는 주소를 한 모양으로 만든다 (추적용 꼬리표 제거)."""
    parts = urlsplit(url.strip())
    host = parts.netloc.lower()
    host = re.sub(r"^(www|m|n)\.", "", host)
    query = [(k, v) for k, v in parse_qsl(parts.query) if not _TRACKING.match(k)]
    path = parts.path.rstrip("/") or "/"
    return urlunsplit(("https", host, path, urlencode(query), ""))


def url_key(url: str) -> str:
    return hashlib.sha256(normalize_url(url).encode()).hexdigest()


def host_of(url: str) -> str:
    return re.sub(r"^(www|m|n)\.", "", urlsplit(url).netloc.lower())


# ── 키워드 찾기 ───────────────────────────────────────────


@lru_cache(maxsize=4096)
def _pattern(keyword: str) -> re.Pattern:
    """찾을 말 하나의 정규식.

    - 영문은 단어 경계로 찾는다. 짧은 말(Fed, CPI, AI)은 대소문자까지 맞아야 한다.
    - 한글은 붙여 쓰는 말이 많아 글자 그대로 찾는다 ("채권금리" 안의 "금리").
      앞에 "^" 를 붙인 말은 바로 앞이 한글이 아닐 때만 찾는다 ("^한은" 은 "신한은행" 에 안 걸린다).
    """
    if keyword.startswith("^"):
        return re.compile(rf"(?<![가-힣]){re.escape(keyword[1:])}", re.I)
    if re.fullmatch(r"[A-Za-z0-9 .&'/-]+", keyword):
        flags = 0 if len(keyword) <= 4 else re.I
        return re.compile(rf"(?<![A-Za-z0-9]){re.escape(keyword)}(?![A-Za-z0-9])", flags)
    return re.compile(re.escape(keyword), re.I)


def contains(text: str, keyword: str) -> bool:
    return bool(keyword) and _pattern(keyword).search(text) is not None


def count_hits(text: str, keywords) -> int:
    """keywords 중 text 에 나오는 말의 수."""
    return sum(1 for k in keywords if contains(text, k))


def match_names(text: str, targets: dict[str, list[str]]) -> list[str]:
    """targets = {이름: [찾을 말, ...]}. text 에 하나라도 나오는 이름들을 순서대로 돌려준다."""
    return [name for name, keywords in targets.items() if any(contains(text, k) for k in keywords)]


# ── 중복 판단 ─────────────────────────────────────────────

SIMILAR_BIGRAM = 0.5
SIMILAR_SEQUENCE = 0.72
CLUSTER_WINDOW_HOURS = 48

_MARKERS = re.compile(
    r"[\[\(<【](단독|속보|종합\d?보?|종합|특징주|상보|1보|2보|영상|포토|표)[\]\)>】]"
)
_PUBLISHER_TAIL = re.compile(r"\s+[-|–—]\s+[^-|–—]{1,25}$")


def title_norm(title: str) -> str:
    """제목 비교용. 말머리·언론사 꼬리·문장부호를 걷어낸다."""
    t = _MARKERS.sub(" ", title)
    t = _PUBLISHER_TAIL.sub("", t)
    t = re.sub(r"[^\w\s%]", " ", t.lower())
    return re.sub(r"\s+", " ", t).strip()


# 이보다 글자 묶음이 덜 겹치면 순서 유사도(느림)를 따지지 않고 다른 사건으로 본다.
# 2026-11-26 실제 피드 제목 930개의 모든 쌍을 비교한 결과: 순서 유사도 0.72 이상인 쌍의
# 글자 묶음 겹침은 가장 낮은 것이 0.35 였다. 여유를 두고 0.25 로 자른다.
_QUICK_REJECT = 0.25


@lru_cache(maxsize=20000)
def _bigrams(text: str) -> frozenset[str]:
    s = text.replace(" ", "")
    return frozenset({s[i : i + 2] for i in range(len(s) - 1)} or {s})


def similarity(a: str, b: str) -> tuple[float, float]:
    """(글자 2개 묶음의 겹침 비율, 순서까지 본 유사도). 입력은 title_norm 결과."""
    if not a or not b:
        return 0.0, 0.0
    ba, bb = _bigrams(a), _bigrams(b)
    jaccard = len(ba & bb) / len(ba | bb)
    return jaccard, SequenceMatcher(None, a, b).ratio()


def is_same_story(a: str, b: str) -> bool:
    if a == b:
        return True
    if min(len(a), len(b)) < 8:  # 너무 짧은 제목은 우연히 겹치기 쉽다
        return False
    ba, bb = _bigrams(a), _bigrams(b)
    jaccard = len(ba & bb) / len(ba | bb)
    if jaccard >= SIMILAR_BIGRAM:
        return True
    if jaccard < _QUICK_REJECT:
        return False
    return SequenceMatcher(None, a, b).ratio() >= SIMILAR_SEQUENCE


# ── 성격 태그 (LLM 이 못 돌 때의 기본값, 공시 분류) ───────

_TAG_WORDS: dict[str, tuple[str, ...]] = {
    "실적": (
        "실적", "영업이익", "영업익", "매출", "순이익", "어닝", "잠정", "사업보고서", "분기보고서",
        "반기보고서", "earnings", "revenue", "profit", "guidance", "quarterly results",
        "10-K", "10-Q",
    ),
    "수주": ("수주", "공급계약", "계약 체결", "계약체결", "납품", "contract", "supply deal"),
    "규제": (
        "규제", "제재", "과징금", "소송", "금감원", "금융위", "공정위", "관세", "법안", "압수수색",
        "regulat", "lawsuit", "antitrust", "tariff", "probe", "ban ",
    ),
    "수급": (
        "외국인", "기관", "순매수", "순매도", "공매도", "자사주", "자기주식", "대량보유", "지분",
        "블록딜", "주요주주", "buyback", "stake", "insider", "short interest", "SC 13",
    ),
    "거시": (
        "금리", "환율", "물가", "FOMC", "연준", "국채", "한은", "inflation", "Fed ", "Treasury",
        "GDP", "고용", "yield",
    ),
}  # fmt: skip


def guess_tag(text: str, *, has_company: bool) -> str:
    lowered = text.lower()
    scores = {
        tag: sum(1 for w in words if w.lower() in lowered) for tag, words in _TAG_WORDS.items()
    }
    best = max(scores, key=lambda t: scores[t])
    if scores[best] == 0:
        return "" if has_company else "거시"
    return best


# ── 숫자와 근거 문장 ──────────────────────────────────────

_NUMBER = re.compile(r"\d+(?:,\d{3})*(?:\.\d+)?")


def numbers_in(text: str) -> list[str]:
    """글에 나온 숫자들 (쉼표 제거). '1,234.5억' -> '1234.5'"""
    return [m.group(0).replace(",", "") for m in _NUMBER.finditer(text)]


def sentences(text: str) -> list[str]:
    parts = re.split(r"(?<=[.!?。])\s+|\s*…\s*|\n+", text)
    return [p.strip() for p in parts if p and p.strip()]


def find_evidence(number: str, sources: list[str]) -> str | None:
    """number 가 그대로 나오는 원문 문장을 찾는다. 없으면 None."""
    for source in sources:
        for sentence in sentences(source):
            if number in numbers_in(sentence):
                return sentence
    return None
