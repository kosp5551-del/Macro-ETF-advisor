"""저장해 둔 가격·경제지표 스냅샷(dataset/)을 읽고 쓴다. 네트워크는 쓰지 않는다."""

from pathlib import Path

import pandas as pd

from app.core.config import ROOT

DATASET_DIR = ROOT / "dataset"


class DatasetMissing(RuntimeError):
    """계산에 필요한 스냅샷 파일이 없다."""


class DatasetStore:
    """dataset/ 폴더의 CSV 를 읽고, 빠진 발표 당시 지표만 더한다. 있는 파일은 고치지 않는다.

    - prices_krw.csv : 10개 ETF 의 원화 환산 수정주가 (yfinance, Macro-ETF 가 저장)
    - risk_free.csv  : 한국 3개월 은행간 금리 (FRED IR3TIB01KRM156N)
    - alfred/<지표>/<날짜>.csv : 그 날짜에 공표돼 있던 값 (ALFRED vintage)
    """

    def __init__(self, root: Path = DATASET_DIR) -> None:
        self.root = root

    def prices(self) -> pd.DataFrame:
        return self._read(self.root / "prices_krw.csv")

    def vintage(self, series: str, asof: pd.Timestamp) -> pd.Series:
        """asof 에 공표돼 있던 값만 돌려준다. 없으면 다른 날짜로 대신하지 않고 오류를 낸다."""
        frame = self._read(self.root / "alfred" / series / f"{asof:%Y-%m-%d}.csv")
        return frame.iloc[:, 0].dropna()

    def save_vintage(self, series: str, asof: pd.Timestamp, values: pd.Series) -> None:
        """빠진 날짜의 지표를 저장한다. 이미 있으면 덮어쓰지 않고 FileExistsError 를 낸다."""
        path = self.root / "alfred" / series / f"{asof:%Y-%m-%d}.csv"
        path.parent.mkdir(parents=True, exist_ok=True)
        frame = values.to_frame(series).rename_axis("observation_date")
        with path.open("x", encoding="utf-8", newline="") as f:
            frame.to_csv(f, lineterminator="\n")

    def risk_free(self, index: pd.DatetimeIndex) -> pd.Series:
        """일별 무위험 수익률. 월 평균은 그달이 끝난 뒤 확정되므로 다음 달부터 적용한다."""
        monthly = self._read(self.root / "risk_free.csv").iloc[:, 0].dropna()
        monthly.index = monthly.index + pd.offsets.MonthBegin(1)
        annual = monthly.reindex(index.union(monthly.index)).ffill().reindex(index) / 100.0
        periods = len(index) / ((index[-1] - index[0]).days / 365.25)
        return (annual / periods).fillna(0.0)

    @staticmethod
    def _read(path: Path) -> pd.DataFrame:
        if not path.exists():
            raise DatasetMissing(f"데이터 파일이 없습니다: {path.name} ({path.parent.name})")
        return pd.read_csv(path, index_col=0, parse_dates=True)
