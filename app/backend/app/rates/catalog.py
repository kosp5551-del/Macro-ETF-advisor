"""금리 탭이 다루는 지표 목록과 외부 코드.

절대 규칙 4: 아래 코드는 기억이 아니라 2026-11-26 에 실제 응답으로 확인했다.

ECOS (https://ecos.bok.or.kr/api, 인증키 자리에 sample 을 넣어 호출)
  - StatisticTableList/.../722Y001 -> "1.3.1. 한국은행 기준금리 및 여수신금리" (주기 D)
    StatisticItemList -> 0101000 "한국은행 기준금리" (D, 19990506~20261126)
  - StatisticTableList/.../817Y002 -> "1.3.2.1. 시장금리(일별)" (주기 D)
    StatisticItemList -> 010190000 국고채(1년), 010200000 국고채(3년), 010200001 국고채(5년),
      010210000 국고채(10년), 010230000 국고채(30년), 010502000 CD(91일),
      010300000 회사채(3년, AA-)  (모두 D, END_TIME 20261125)
  - StatisticTableList/.../731Y003 -> "3.1.1.3. 원화의 대미달러, 원화의 대위안/대엔 환율" (주기 D)
    StatisticItemList -> 0000003 "원/달러(종가 15:30)" (D, 19900302~20261126)
    ECOS 웹 "100대 통계지표"의 "원/달러 환율(종가)" 1,343.2 ('26.11.25)와 같은 값이다.
    (731Y001/0000001 매매기준율은 1,343.6 으로 화면 값과 달라 쓰지 않는다.
     731Y003/0000013 "원/달러(종가)" 는 2024-07 부터만 있고 1,344.3 이라 역시 다르다.)

FRED (https://fred.stlouisfed.org/graph/fredgraph.csv?id=<시리즈> 로 존재와 최신 관측일 확인)
  - DFEDTARU / DFEDTARL (~2026-11-25), DFF (~2026-11-24)
  - DGS3MO / DGS2 / DGS5 / DGS10 / DGS30 (~2026-11-24), T10Y2Y (~2026-11-25)
  - IRLTLT01JPM156N / IRLTLT01DEM156N: 월별, 2026-10 까지 (일본·독일 10년물, 한 달 넘게 늦다)
"""

from dataclasses import dataclass
from datetime import date
from typing import Literal, NamedTuple

Source = Literal["ECOS", "FRED"]


class Point(NamedTuple):
    """한 기준일의 값."""

    date: date
    value: float


@dataclass(frozen=True)
class Series:
    id: str
    label: str
    group: Literal["KR", "US", "AUX", "INTL"]
    source: Source
    unit: Literal["%", "원"] = "%"
    frequency: Literal["D", "M"] = "D"
    # ECOS: (통계표 코드, 주기, 항목 코드) / FRED: 시리즈 ID
    ecos: tuple[str, str, str] | None = None
    fred: str | None = None
    tenor_years: float | None = None  # 수익률 곡선에 쓰는 만기
    tenor_label: str | None = None


@dataclass(frozen=True)
class Derived:
    """저장하지 않고 읽을 때 계산하는 지표 (a - b, 단위 %p)."""

    id: str
    label: str
    group: Literal["KR", "US", "AUX", "INTL"]
    minuend: str
    subtrahend: str
    source: str
    # True 면 두 지표의 날짜가 달라도 직전 값을 이어 붙여 계산한다 (기준금리처럼 계단형인 값).
    forward_fill: bool = False
    unit: str = "%p"
    frequency: str = "D"


_KR_MARKET = "817Y002"

SERIES: tuple[Series, ...] = (
    Series("KR_BASE", "한국은행 기준금리", "KR", "ECOS", ecos=("722Y001", "D", "0101000")),
    Series("KR_GOV_1Y", "국고채 1년", "KR", "ECOS", ecos=(_KR_MARKET, "D", "010190000"),
           tenor_years=1, tenor_label="1년"),
    Series("KR_GOV_3Y", "국고채 3년", "KR", "ECOS", ecos=(_KR_MARKET, "D", "010200000"),
           tenor_years=3, tenor_label="3년"),
    Series("KR_GOV_5Y", "국고채 5년", "KR", "ECOS", ecos=(_KR_MARKET, "D", "010200001"),
           tenor_years=5, tenor_label="5년"),
    Series("KR_GOV_10Y", "국고채 10년", "KR", "ECOS", ecos=(_KR_MARKET, "D", "010210000"),
           tenor_years=10, tenor_label="10년"),
    Series("KR_GOV_30Y", "국고채 30년", "KR", "ECOS", ecos=(_KR_MARKET, "D", "010230000"),
           tenor_years=30, tenor_label="30년"),
    Series("KR_CD_91D", "CD 91일", "KR", "ECOS", ecos=(_KR_MARKET, "D", "010502000")),
    Series("KR_CORP_AA_3Y", "회사채 AA- 3년", "KR", "ECOS", ecos=(_KR_MARKET, "D", "010300000")),
    # 하단을 상단보다 먼저 받는다. 상단 변경 알림에 같은 날의 하단을 함께 적기 위해서다.
    Series("US_FF_LOWER", "연준 목표 하단", "US", "FRED", fred="DFEDTARL"),
    Series("US_FF_UPPER", "연준 목표 상단", "US", "FRED", fred="DFEDTARU"),
    Series("US_EFFR", "실효연방기금금리", "US", "FRED", fred="DFF"),
    Series("US_GOV_3M", "미 국채 3개월", "US", "FRED", fred="DGS3MO",
           tenor_years=0.25, tenor_label="3개월"),
    Series("US_GOV_2Y", "미 국채 2년", "US", "FRED", fred="DGS2",
           tenor_years=2, tenor_label="2년"),
    Series("US_GOV_5Y", "미 국채 5년", "US", "FRED", fred="DGS5",
           tenor_years=5, tenor_label="5년"),
    Series("US_GOV_10Y", "미 국채 10년", "US", "FRED", fred="DGS10",
           tenor_years=10, tenor_label="10년"),
    Series("US_GOV_30Y", "미 국채 30년", "US", "FRED", fred="DGS30",
           tenor_years=30, tenor_label="30년"),
    Series("US_10Y_2Y", "미 10년-2년 스프레드", "US", "FRED", fred="T10Y2Y"),
    Series("USD_KRW", "원/달러 환율 (종가 15:30)", "AUX", "ECOS", unit="원",
           ecos=("731Y003", "D", "0000003")),
    Series("JP_GOV_10Y", "일본 국채 10년 (월평균)", "INTL", "FRED", frequency="M",
           fred="IRLTLT01JPM156N"),
    Series("DE_GOV_10Y", "독일 국채 10년 (월평균)", "INTL", "FRED", frequency="M",
           fred="IRLTLT01DEM156N"),
)  # fmt: skip

DERIVED: tuple[Derived, ...] = (
    Derived("KR_US_POLICY_DIFF", "한-미 기준금리 차 (한국 - 미 상단)", "AUX",
            "KR_BASE", "US_FF_UPPER", "ECOS·FRED", forward_fill=True),
    Derived("KR_10Y_3Y", "한국 10년-3년 스프레드", "AUX", "KR_GOV_10Y", "KR_GOV_3Y", "ECOS"),
)  # fmt: skip

SERIES_BY_ID: dict[str, Series] = {s.id: s for s in SERIES}
DERIVED_BY_ID: dict[str, Derived] = {d.id: d for d in DERIVED}

# 화면에 나오는 순서
DISPLAY_ORDER: tuple[str, ...] = (
    "KR_BASE", "KR_GOV_1Y", "KR_GOV_3Y", "KR_GOV_5Y", "KR_GOV_10Y", "KR_GOV_30Y",
    "KR_CD_91D", "KR_CORP_AA_3Y",
    "US_FF_UPPER", "US_FF_LOWER", "US_EFFR", "US_GOV_3M", "US_GOV_2Y", "US_GOV_5Y",
    "US_GOV_10Y", "US_GOV_30Y", "US_10Y_2Y",
    "USD_KRW", "KR_US_POLICY_DIFF", "KR_10Y_3Y",
    "JP_GOV_10Y", "DE_GOV_10Y",
)  # fmt: skip

GROUP_LABELS = {"KR": "한국", "US": "미국", "AUX": "보조", "INTL": "해외 10년물"}

# 장단기 역전(음수) 구간을 음영으로 표시할 스프레드
INVERSION_SPREADS = {"US": "US_10Y_2Y", "KR": "KR_10Y_3Y"}
INVERSION_LABELS = {"US": "미국 10년-2년 역전", "KR": "한국 10년-3년 역전"}

# 값이 바뀌면 core.notify 로 알리는 정책금리
POLICY_SERIES = ("KR_BASE", "US_FF_UPPER")

SOURCE_KEY_FIELD: dict[str, str] = {"ECOS": "ecos_api_key", "FRED": "fred_api_key"}
SOURCE_LABEL: dict[str, str] = {"ECOS": "한국은행 ECOS", "FRED": "미 세인트루이스 연준 FRED"}
