"""ETF 목록과 미리 정한 규칙 숫자. Macro-ETF 의 config.py 값을 그대로 옮겼다.

절대 규칙 2: 검증 기간 결과를 보고 이 값을 고치지 않는다. 바꾸면 날짜와 이유를 남긴다.
변경 이력
- Macro-ETF 커밋 7d438b3: 실시간 제안의 하루 한도를 자산당 5%p 에서 1%p 로 줄였다.
  2026-11-25 기록의 변화 폭(최대 5.00%p, DBC)은 줄이기 전 한도로 계산한 것이다.
"""

# 티커: (표시 이름, 자산군, 통화)
UNIVERSE = {
    "VOO": ("미국 대형주 S&P500", "주식", "USD"),
    "VT": ("전세계 주식", "주식", "USD"),
    "069500.KS": ("한국 주식 KODEX200", "주식", "KRW"),
    "VWO": ("신흥국 주식", "주식", "USD"),
    "TLT": ("미국 장기국채 20년+", "채권", "USD"),
    "IEF": ("미국 중기국채 7-10년", "채권", "USD"),
    "148070.KS": ("한국 국고채 10년", "채권", "KRW"),
    "GLD": ("금", "실물", "USD"),
    "DBC": ("원자재", "실물", "USD"),
    "BIL": ("달러 현금성", "현금", "USD"),
}
TICKERS = list(UNIVERSE)

EVAL_START = "2016-01-01"  # 성과 측정 시작
EVAL_END = "2026-10-31"  # 마지막으로 끝난 달
SPLIT_DATE = "2022-01-01"  # 이전: 규칙 설계 기간 / 이후: 검증 기간
HOLDOUT_START = "2012-01-01"  # 추가 검증 구간 (규칙 설계에 쓰지 않은 과거)
HOLDOUT_END = "2015-12-31"

COST_RATE = 0.001  # 매매 금액의 0.1%
MAX_WEIGHT = 0.25  # 자산당 최대 25%
MAX_STEP = 0.05  # 백테스트: 월 1회 조정 시 자산당 최대 ±5%p (국면 전략)
VOL_WEEKS = 52  # 리스크 패리티: 최근 1년
MV_WEEKS = 156  # 평균-분산: 최근 3년
RISK_AVERSION = 5.0  # 평균-분산의 위험 회피 계수

# 국면 판단에 쓰는 미국 지표 (ALFRED: 당시 공표된 값). 부호: 오르면 성장에 좋은가
GROWTH_SERIES = {"INDPRO": +1, "PAYEMS": +1, "UNRATE": -1}
INFLATION_SERIES = "CPIAUCSL"

REGIMES = ["회복", "확장", "둔화", "침체"]

# short/long: 방향 계산 창(개월), deadband: 작은 신호 무시, confirm: 연속 확인 개월 수
REGIME_RULE_V1 = {"short": 3, "long": 12, "deadband": False, "confirm": 1}  # 최초 규칙
REGIME_RULE = {"short": 3, "long": 6, "deadband": True, "confirm": 2}  # 설계 기간 기준 선택
DEADBAND_PCT = 25  # 불감대 = 설계 기간 |방향| 분포의 하위 25% 지점

# 실시간 제안. 매일 기록은 Macro-ETF 일일 실행이 만든다. 라이브 데모도 같은 값을 쓴다.
NEWS_MIN_ARTICLES = 10  # 관련 기사가 이보다 적으면 뉴스 신호를 쓰지 않는다
NEWS_THRESHOLD = 0.15  # 뉴스 축 점수(-1~1)의 절댓값이 이보다 커야 방향으로 인정
LIVE_MAX_STEP = 0.01  # 하루에 자산당 최대 ±1%p
NEWS_WEIGHT = 0.5  # 목표 = (1-w) x 지표 국면 목표 + w x 뉴스 국면 목표

# 국면별 목표 비중(%). 결과를 보기 전에 정했고, 본 뒤에는 고치지 않는다.
REGIME_TARGETS = {
    #        VOO VT KOSPI VWO TLT IEF KR10 GLD DBC BIL
    "회복": [15, 15, 15, 15, 8, 8, 8, 6, 4, 6],
    "확장": [12, 12, 12, 12, 5, 5, 5, 12, 17, 8],
    "둔화": [6, 6, 6, 6, 5, 8, 8, 17, 13, 25],
    "침체": [6, 6, 6, 6, 20, 18, 15, 10, 3, 10],
}
