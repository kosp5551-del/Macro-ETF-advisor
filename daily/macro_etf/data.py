"""가격·환율·경제지표 수집. 한 번 받은 것은 data/ 폴더에 저장해 재사용한다."""
import io
import time

import pandas as pd
from curl_cffi import requests as creq

from . import config as c


def _get_csv(url: str, retries: int = 4) -> pd.DataFrame:
    last = None
    for i in range(retries):
        try:
            r = creq.get(url, impersonate="chrome", timeout=60)
            if r.status_code == 200 and "observation_date" in r.text[:100]:
                return pd.read_csv(io.StringIO(r.text), na_values=".")
            last = RuntimeError(f"status {r.status_code}: {r.text[:80]!r}")
        except Exception as exc:  # noqa: BLE001
            last = exc
        time.sleep(2 * (i + 1))
    raise RuntimeError(f"FRED 요청 실패: {url}") from last


def download_prices(start: str, end: str) -> tuple[pd.DataFrame, pd.DataFrame]:
    """start 이상 end 미만 구간의 가격을 받아 (원화 환산 가격, 원자료)를 돌려준다."""
    import yfinance as yf

    cols = {}
    for t in c.TICKERS + [c.FX_TICKER]:
        h = yf.Ticker(t).history(start=start, end=end, auto_adjust=True)
        if h.empty:
            raise RuntimeError(f"{t} 가격을 받지 못했습니다")
        s = h["Close"].copy()
        s.index = s.index.tz_localize(None).normalize()
        cols[t] = s[~s.index.duplicated(keep="last")]
    raw = pd.DataFrame(cols).sort_index()
    raw = raw[raw.index.dayofweek < 5].ffill()  # 휴장일은 직전 값 유지

    fx = raw[c.FX_TICKER]
    out = pd.DataFrame(index=raw.index)
    for t in c.TICKERS:
        out[t] = raw[t] * fx if c.UNIVERSE[t][2] == "USD" else raw[t]
    return out.dropna(), raw


def load_prices(refresh: bool = False) -> pd.DataFrame:
    """백테스트용 원화 기준 수정주가(배당 재투자 가정). 열 = 티커, 행 = 날짜."""
    path = c.DATA_DIR / "prices_krw.csv"
    if path.exists() and not refresh:
        return pd.read_csv(path, index_col=0, parse_dates=True)
    end = (pd.Timestamp(c.EVAL_END) + pd.Timedelta(days=1)).strftime("%Y-%m-%d")
    out, raw = download_prices(c.PRICE_START, end)
    c.DATA_DIR.mkdir(exist_ok=True)
    out.to_csv(path)
    raw.to_csv(c.DATA_DIR / "prices_raw.csv")
    return out


def load_vintage(series: str, asof: pd.Timestamp) -> pd.Series:
    """asof 날짜에 실제로 공표되어 있던 값만 돌려준다 (이후 수정치·미발표분 제외)."""
    d = c.DATA_DIR / "alfred" / series
    path = d / f"{asof:%Y-%m-%d}.csv"
    if path.exists():
        s = pd.read_csv(path, index_col=0, parse_dates=True).iloc[:, 0]
    else:
        start = asof - pd.DateOffset(years=5)
        url = (
            "https://alfred.stlouisfed.org/graph/alfredgraph.csv"
            f"?id={series}&vintage_date={asof:%Y-%m-%d}&cosd={start:%Y-%m-%d}&coed={asof:%Y-%m-%d}"
        )
        df = _get_csv(url)
        s = df.set_index("observation_date").iloc[:, 0]
        s.index = pd.to_datetime(s.index)
        d.mkdir(parents=True, exist_ok=True)
        s.to_frame(series).to_csv(path)
        time.sleep(0.25)
    return s.dropna()


def load_risk_free(index: pd.DatetimeIndex) -> tuple[pd.Series, bool]:
    """일별 무위험 수익률. 받지 못하면 0으로 두고 False를 함께 돌려준다."""
    path = c.DATA_DIR / "risk_free.csv"
    try:
        if path.exists():
            m = pd.read_csv(path, index_col=0, parse_dates=True).iloc[:, 0]
        else:
            df = _get_csv(f"https://fred.stlouisfed.org/graph/fredgraph.csv?id={c.RF_SERIES}")
            m = df.set_index("observation_date").iloc[:, 0]
            m.index = pd.to_datetime(m.index)
            c.DATA_DIR.mkdir(exist_ok=True)
            m.to_frame(c.RF_SERIES).to_csv(path)
    except Exception:  # noqa: BLE001
        return pd.Series(0.0, index=index), False
    m = m.dropna()
    # 월별 금리는 다음 달부터 적용 (해당 월 평균이 월말 이후에 확정되므로)
    m.index = m.index + pd.offsets.MonthBegin(1)
    annual = m.reindex(index.union(m.index)).ffill().reindex(index) / 100.0
    periods = len(index) / ((index[-1] - index[0]).days / 365.25)
    return (annual / periods).fillna(0.0), True
