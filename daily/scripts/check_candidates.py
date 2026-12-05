"""후보 ETF의 데이터 시작일과 길이를 확인한다."""
import sys

import pandas as pd
import yfinance as yf

CANDIDATES = {
    "VOO": "미국 대형주 (S&P 500)",
    "QQQ": "미국 기술주 (나스닥 100)",
    "VT": "전세계 주식",
    "VEA": "선진국 주식 (미국 제외)",
    "VWO": "신흥국 주식",
    "069500.KS": "한국 주식 (KODEX 200)",
    "TLT": "미국 장기 국채 (20년+)",
    "IEF": "미국 중기 국채 (7-10년)",
    "TIP": "미국 물가연동채",
    "LQD": "미국 투자등급 회사채",
    "BIL": "달러 현금성 (1-3개월 국채)",
    "SHY": "미국 단기 국채 (1-3년)",
    "114260.KS": "한국 국고채 3년 (KODEX)",
    "148070.KS": "한국 국고채 10년 (KOSEF)",
    "GLD": "금",
    "DBC": "원자재 종합",
    "VNQ": "미국 리츠",
    "KRW=X": "원/달러 환율",
}


def main() -> int:
    rows = []
    for ticker, label in CANDIDATES.items():
        try:
            df = yf.Ticker(ticker).history(period="max", auto_adjust=True)
        except Exception as exc:  # noqa: BLE001
            rows.append((ticker, label, "ERROR", str(exc)[:60], 0, float("nan")))
            continue
        if df.empty:
            rows.append((ticker, label, "EMPTY", "", 0, float("nan")))
            continue
        vol = (df["Close"] * df["Volume"]).tail(60).mean()
        rows.append((ticker, label, str(df.index[0].date()), str(df.index[-1].date()), len(df), vol))
    out = pd.DataFrame(rows, columns=["ticker", "label", "start", "end", "rows", "avg_value_60d"])
    pd.set_option("display.width", 200)
    print(out.to_string(index=False))
    return 0


if __name__ == "__main__":
    sys.exit(main())
