"""백테스트 공통 설정. 숫자를 바꾸려면 이 파일만 고치면 된다."""
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DATA_DIR = ROOT / "data"
REPORT_DIR = ROOT / "reports"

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
FX_TICKER = "KRW=X"

PRICE_START = "2011-11-01"   # 10개 ETF가 모두 상장된 이후
EVAL_START = "2016-01-01"    # 성과 측정 시작
EVAL_END = "2026-10-31"      # 마지막으로 끝난 달
SPLIT_DATE = "2022-01-01"    # 이전: 규칙 설계 기간 / 이후: 검증 기간
HOLDOUT_START = "2012-01-01" # 추가 검증 구간 (규칙 설계에 쓰지 않은 과거)
HOLDOUT_END = "2015-12-31"

COST_RATE = 0.001            # 매매 금액의 0.1%
MAX_WEIGHT = 0.25            # 자산당 최대 25%
MAX_STEP = 0.05              # 백테스트: 월 1회 조정 시 자산당 최대 ±5%p (국면 전략)
VOL_WEEKS = 52               # 리스크 패리티: 최근 1년
MV_WEEKS = 156               # 평균-분산: 최근 3년
RISK_AVERSION = 5.0          # 평균-분산의 위험 회피 계수

# 국면 판단에 쓰는 미국 지표 (ALFRED: 당시 공표된 값 그대로)
GROWTH_SERIES = {"INDPRO": +1, "PAYEMS": +1, "UNRATE": -1}  # 부호: 오르면 성장에 좋은가
INFLATION_SERIES = "CPIAUCSL"
RF_SERIES = "IR3TIB01KRM156N"  # 한국 3개월 은행간 금리 (샤프지수의 무위험 수익률)

REGIMES = ["회복", "확장", "둔화", "침체"]

# 국면 판단 규칙. short/long: 방향 계산 창(개월), deadband: 작은 신호 무시, confirm: 연속 확인 개월 수
REGIME_RULE_V1 = {"short": 3, "long": 12, "deadband": False, "confirm": 1}  # 최초 규칙
# 설계 기간 샤프지수 기준으로 후보 8개 중 선택 (macro_etf/tuning.py)
REGIME_RULE = {"short": 3, "long": 6, "deadband": True, "confirm": 2}
DEADBAND_PCT = 25  # 불감대 = 설계 기간 |방향| 분포의 하위 25% 지점

# ── 뉴스 분석 (실시간 제안) ──────────────────────────────────────────────
# 과거 뉴스로는 공정한 백테스트가 불가능하므로, 아래 숫자는 미리 정해 두고 실시간 기록으로만 평가한다.
TIMEZONE = "Asia/Seoul"
NEWS_DIR = DATA_DIR / "news"
LIVE_DIR = REPORT_DIR / "live"
PORTFOLIO_FILE = DATA_DIR / "portfolio.json"   # 현재 보유 비중(%). 없으면 동일비중으로 가정
NEWS_MODEL = "opus"          # Claude Code 모델 별칭 (구독 로그인으로 호출, API 키 불필요)
NEWS_WINDOW_HOURS = 24       # 최근 몇 시간 안의 기사만 쓰는가
NEWS_MAX_ARTICLES = 240      # 하루 최대 기사 수 (최신순)
NEWS_BATCH_SIZE = 60         # 한 번의 채점 요청에 넣는 기사 수
NEWS_MIN_ARTICLES = 10       # 관련 기사가 이보다 적으면 뉴스 신호를 쓰지 않는다
NEWS_THRESHOLD = 0.15        # 뉴스 축 점수(-1~1)의 절댓값이 이보다 커야 방향으로 인정
LIVE_MAX_STEP = 0.01        # 실시간 제안: 하루에 자산당 최대 ±1%p (매일 실행하므로 백테스트의 월 ±5%p보다 작게)
NEWS_WEIGHT = 0.5            # 목표 비중 = (1-w) x 지표 국면 목표 + w x 뉴스 국면 목표

# 국면별 목표 비중(%). 투자시계(Investment Clock) 틀을 따라 결과를 보기 전에 정했고,
# 결과를 본 뒤에는 고치지 않는다.
#   회복 = 성장↑ 물가↓ → 주식   /  확장 = 성장↑ 물가↑ → 원자재
#   둔화 = 성장↓ 물가↑ → 현금·금 /  침체 = 성장↓ 물가↓ → 채권
REGIME_TARGETS = {
    #        VOO VT KOSPI VWO TLT IEF KR10 GLD DBC BIL
    "회복": [15, 15, 15, 15, 8, 8, 8, 6, 4, 6],
    "확장": [12, 12, 12, 12, 5, 5, 5, 12, 17, 8],
    "둔화": [6, 6, 6, 6, 5, 8, 8, 17, 13, 25],
    "침체": [6, 6, 6, 6, 20, 18, 15, 10, 3, 10],
}
