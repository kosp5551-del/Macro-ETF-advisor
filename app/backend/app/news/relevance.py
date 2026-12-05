"""경제와 관계없는 기사 걸러내기. 외부 호출도 DB 도 모르는 순수 로직이다.

뉴스 사이트맵은 언론사의 모든 기사(스포츠·연예·사건사고까지)를 담는다. 분류기가 "AI", "회장",
"공장" 같은 낱말 하나로 이런 기사를 기업 뉴스로 잡는 일을 막으려고, 분류 전에 먼저 본다.

규칙의 근거 (2026-11-26~28 실제로 모인 기사 4,000여 건의 주소·제목을 보고 정했다):
- 주소에 섹션이 드러나는 언론사만 섹션으로 거른다.
  매일경제 mk.co.kr/news/<섹션>/..., 머니투데이 mt.co.kr/<섹션>/...,
  조선비즈 biz.chosun.com/<섹션>/...
  연합뉴스 yna.co.kr/view/AKR<날짜·번호><부서 3자리> 의 끝 3자리: 실제 제목을 모아 보니
  007 스포츠("[여자농구 아산전적] KB 62-51 우리은행"), 005 문화·연예, 704 영상·쇼츠,
  505·797 부고·게시판, 011 "이 시각 헤드라인" 이었다.
  한국경제·이데일리·서울경제·전자신문 주소에는 섹션이 없어 제목 규칙만 쓴다.
- 사회·정치·지역 섹션은 통째로 거르지 않는다. 회장 재판, 재건축 조합, 지역 산단처럼
  경제 기사도 섞여 있어서다. 이런 기사는 분류기의 점수로 판단한다.
"""

import re
from dataclasses import dataclass
from urllib.parse import urlsplit

from app.news.textutil import host_of

# 주소의 섹션 (첫 경로 조각) 중 경제 기사가 거의 없는 것. 호스트 -> 섹션들
OFF_TOPIC_SECTIONS: dict[str, frozenset[str]] = {
    # mk.co.kr/news/<섹션>/<번호>
    # society 는 넣지 않는다: 함영주 회장 무죄, 구본현 주가조작 기소, 김범수 SM 시세조종 무죄 같은
    # 경제 사건 기사가 매일경제·머니투데이 society 섹션에 있었다.
    "mk.co.kr": frozenset({"sports", "culture", "entertain", "photos", "hot-issues"}),
    # mt.co.kr/<섹션>/2026/11/26/<번호>
    "mt.co.kr": frozenset({"sports", "culture", "entertain"}),
    # biz.chosun.com/<섹션>/<하위 섹션>/2026/11/26/<번호>
    "biz.chosun.com": frozenset({"sports", "entertainment", "culture", "topics"}),
}
# 연합뉴스 기사 번호 끝 3자리 (부서). 위 설명 참고.
YONHAP_OFF_TOPIC_DESKS = frozenset({"005", "007", "011", "505", "704", "797"})

# 제목 머리말 중 경제 소식이 아닌 것 (사진 설명, 인사, 부고, 단신 게시판, 영상)
OFF_TOPIC_PREFIXES = (
    "사진", "포토", "화보", "인사", "부고", "부음", "게시판", "쇼츠", "영상", "카드뉴스",
    "오늘의 운세", "날씨", "포토뉴스", "모멘트",
)  # fmt: skip
_PREFIX = re.compile(r"^\s*[\[\(<【〈]\s*([^\]\)>】〉]{1,12}?)\s*[\]\)>】〉]")
# 스포츠 경기 결과 ("[여자농구 아산전적] KB 62-51 우리은행", "[AFC축구 전적] 강원 3-2 키치")
_SPORTS_RESULT = re.compile(r"전적\s*[\]\)]|\d+\s*-\s*\d+\s*(승|패|무|역전승|완승|완패)")


@dataclass(frozen=True)
class OffTopicRules:
    """기사 주소·제목만 보고 경제와 관계없는 기사인지 가린다."""

    def reason(self, url: str, title: str) -> str:
        """거를 까닭 (거르지 않으면 "")."""
        section = self._url_section(url)
        if section:
            return f"섹션 {section}"
        m = _PREFIX.match(title)
        if m and m.group(1).strip() in OFF_TOPIC_PREFIXES:
            return f"머리말 {m.group(1).strip()}"
        if _SPORTS_RESULT.search(title):
            return "경기 결과"
        return ""

    @staticmethod
    def _url_section(url: str) -> str:
        if not url:
            return ""
        host = host_of(url)
        parts = [p for p in urlsplit(url).path.split("/") if p]
        if host == "yna.co.kr" and len(parts) >= 2 and parts[0] == "view":
            desk = parts[1][-3:]
            return f"연합 {desk}" if desk in YONHAP_OFF_TOPIC_DESKS else ""
        if host == "mk.co.kr" and len(parts) >= 2 and parts[0] == "news":
            section = parts[1]
        elif parts:
            section = parts[0]
        else:
            return ""
        return section if section in OFF_TOPIC_SECTIONS.get(host, frozenset()) else ""
