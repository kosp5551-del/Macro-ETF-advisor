"""Macro-ETF 일일 실행이 남긴 제안 기록을 읽는다. 기록을 고치거나 만들지 않는다."""

import json
import re
from pathlib import Path
from typing import Any

import pandas as pd

_DAY = re.compile(r"\d{4}-\d{2}-\d{2}")


class ProposalRecordStore:
    """Macro-ETF 저장소의 proposals.csv 와 날짜별 분석 파일을 읽기 전용으로 연다."""

    def __init__(self, root: Path) -> None:
        self.root = root

    def available(self) -> bool:
        return self._log_path.exists()

    def log(self) -> pd.DataFrame:
        """날짜당 한 줄, 날짜순. 기록이 없으면 빈 표."""
        if not self.available():
            return pd.DataFrame()
        return pd.read_csv(self._log_path, dtype={"date": str}).sort_values("date")

    def analysis(self, day: str) -> dict[str, Any] | None:
        """그날의 분석 원본(채점 기사·근거 설명). 없으면 None."""
        if not _DAY.fullmatch(day):  # 경로에 다른 글자가 섞이지 않게
            return None
        path = self.root / "data" / "news" / "analysis" / f"{day}.json"
        return json.loads(path.read_text(encoding="utf-8")) if path.exists() else None

    @property
    def _log_path(self) -> Path:
        return self.root / "reports" / "live" / "proposals.csv"
