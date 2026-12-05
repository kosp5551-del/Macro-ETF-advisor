"""빠진 날짜에 발표돼 있던 지표 값을 FRED 공식 API 로 받아 dataset/alfred 에 채운다.

실행: uv run python -m app.portfolio.vintages --from 2026-11-25 --to 2026-12-01

이미 있는 날짜도 다시 받아 저장된 값과 비교한다. 하나라도 다르거나 비교할 날짜가 없으면
아무것도 저장하지 않는다. 있는 파일은 고치지 않는다.

비교 결과 (2026-12-02)
- 11/27, 11/30, 12/1 의 파일 12개는 공식 API 값과 모두 같았다.
- 11/24 와 11/25 의 INDPRO 는 60개월치가 모두 달랐고, 나머지 세 지표는 같았다. 공식 API 의
  INDPRO 는 11/24 부터 11/30 까지 같은 값이며 저장된 11/27 파일과도 같다. 11/25 기록은 한국 시간
  00:09 (미국은 11/24 오전) 에 만들었으므로, 그 뒤 미국 날짜로 11/24 에 값이 수정된 것으로
  추정한다. API 에는 발표 시각이 없어 확인하지 못했다. 당시에 쓴 값이므로 파일은 고치지 않았다.
- 그래서 11/26~12/1 을 받아 빠진 11/26, 11/28, 11/29 를 채웠다. 비교 기준은 바꾸지 않았다.
- API 는 날짜 단위라서, 그날 실행한 시각보다 늦게 발표된 값이 들어 있을 수 있다.

확인 출처 (2026-12-02)
- https://fred.stlouisfed.org/docs/api/fred/series_observations.html
  매개변수 realtime_start/end, observation_start/end (YYYY-MM-DD), file_type=json,
  limit 기본값이자 최댓값 100000. 응답 예시의 관측값 항목은 date 와 문자열 value 다.
- https://fred.stlouisfed.org/docs/api/fred/realtime_period.html
  "ALFRED users can change the real-time period to retrieve information that was known as of
  a past period of history". 기간의 시작일과 종료일은 모두 포함된다.
  두 날짜가 같으면 그날 알려진 값만 오는지는 문서에 없어서, 위의 비교로 확인한다.
- https://fred.stlouisfed.org/docs/api/fred/errors.html
  분당 120회까지이며 넘으면 429. 여기서는 초당 1회로 더 천천히 부른다.
- 결측값 "." 은 문서에서 확인하지 못했다. "." 은 결측으로 읽고, 그 밖의 숫자가 아닌 값은
  오류로 처리한다.
"""

import argparse
import logging
import sys
import time
from collections.abc import Callable
from dataclasses import dataclass
from datetime import date

import httpx
import pandas as pd

from app.core.config import get_settings
from app.portfolio.dataset import DatasetMissing, DatasetStore
from app.portfolio.regime import INDICATORS

# httpx 는 INFO 로 요청 주소 전체를 남긴다. 주소에 인증키가 들어가므로 끈다.
for _name in ("httpx", "httpcore"):
    logging.getLogger(_name).setLevel(logging.WARNING)

FRED_OBSERVATIONS = "https://api.stlouisfed.org/fred/series/observations"
HISTORY_YEARS = 5  # Macro-ETF 가 저장한 파일과 같은 범위
MAX_DAYS = 31


class VintageError(RuntimeError):
    """지표를 받지 못했거나 저장된 값과 다르다. 메시지에 인증키를 넣지 않는다."""


class FredVintageClient:
    """FRED 공식 API 에서 특정 날짜에 알려져 있던 값을 받는다."""

    ATTEMPTS = 3
    MIN_INTERVAL = 1.0
    TIMEOUT = 20.0

    def __init__(
        self,
        api_key: str,
        transport: httpx.BaseTransport | None = None,
        sleep: Callable[[float], None] = time.sleep,
    ) -> None:
        self._api_key = api_key.strip()
        self._transport = transport
        self._sleep = sleep

    def fetch(self, series: str, asof: pd.Timestamp) -> pd.Series:
        if not self._api_key:
            raise VintageError("FRED_API_KEY 가 없습니다.")
        day = f"{asof:%Y-%m-%d}"
        params = {
            "series_id": series,
            "api_key": self._api_key,
            "file_type": "json",
            "realtime_start": day,
            "realtime_end": day,
            "observation_start": f"{asof - pd.DateOffset(years=HISTORY_YEARS):%Y-%m-%d}",
            "observation_end": day,
        }
        return self._parse(series, day, self._get(series, day, params))

    def _get(self, series: str, day: str, params: dict[str, str]) -> httpx.Response:
        last = ""
        for attempt in range(1, self.ATTEMPTS + 1):
            self._sleep(self.MIN_INTERVAL * attempt)
            try:
                with httpx.Client(timeout=self.TIMEOUT, transport=self._transport) as client:
                    res = client.get(FRED_OBSERVATIONS, params=params)
            except httpx.HTTPError as exc:
                last = type(exc).__name__  # 예외 글에는 인증키가 든 주소가 있을 수 있다
                continue
            if res.status_code == 200:
                return res
            last = f"HTTP {res.status_code}"
            if res.status_code != 429 and res.status_code < 500:
                break
        raise VintageError(f"{series} {day}: FRED 요청 실패 ({last})")

    @staticmethod
    def _parse(series: str, day: str, res: httpx.Response) -> pd.Series:
        try:
            values = {
                pd.Timestamp(o["date"]): float(o["value"])
                for o in res.json()["observations"]
                if o["value"] != "."
            }
        except (ValueError, KeyError, TypeError) as exc:
            raise VintageError(f"{series} {day}: FRED 응답 형식이 예상과 다릅니다") from exc
        if not values:
            raise VintageError(f"{series} {day}: 받은 값이 없습니다")
        return pd.Series(values, name=series).sort_index()


@dataclass(frozen=True)
class FillResult:
    """저장된 값과 비교한 파일 수와 새로 저장한 날짜."""

    compared: int
    saved_days: tuple[str, ...]


class VintageFiller:
    """모두 받아 비교한 뒤, 전부 같을 때만 빠진 파일을 저장한다."""

    def __init__(self, client: FredVintageClient, store: DatasetStore) -> None:
        self.client, self.store = client, store

    def fill(self, days: pd.DatetimeIndex) -> FillResult:
        compared = 0
        missing: list[tuple[str, pd.Timestamp, pd.Series]] = []
        for day in days:
            for series in INDICATORS:
                fetched = self.client.fetch(series, day)
                try:
                    stored = self.store.vintage(series, day)
                except DatasetMissing:
                    missing.append((series, day, fetched))
                    continue
                if not self._same(stored, fetched):
                    raise VintageError(
                        f"{series} {day:%Y-%m-%d}: 저장된 값과 달라 아무것도 저장하지 않았습니다"
                    )
                compared += 1
        if missing and not compared:
            raise VintageError("비교할 날짜가 없어 저장하지 않았습니다. 기간을 넓혀 주세요.")
        for series, day, values in missing:
            self.store.save_vintage(series, day, values)
        saved = sorted({f"{day:%Y-%m-%d}" for _, day, _ in missing})
        return FillResult(compared, tuple(saved))

    @staticmethod
    def _same(stored: pd.Series, fetched: pd.Series) -> bool:
        if list(stored.index) != list(fetched.index):
            return False
        return bool((abs(stored.to_numpy() - fetched.to_numpy()) < 1e-9).all())


def main() -> int:
    if sys.stdout is not None:
        sys.stdout.reconfigure(encoding="utf-8")
    parser = argparse.ArgumentParser(description="빠진 날짜의 발표 당시 지표 채우기")
    parser.add_argument("--from", dest="start", required=True, type=date.fromisoformat)
    parser.add_argument("--to", dest="end", required=True, type=date.fromisoformat)
    args = parser.parse_args()
    if not args.start <= args.end < date.today():
        print("시작일은 종료일보다 늦을 수 없고, 종료일은 오늘보다 앞이어야 합니다.")
        return 1
    days = pd.date_range(args.start, args.end, freq="D")
    if len(days) > MAX_DAYS:
        print(f"한 번에 {MAX_DAYS}일까지만 받을 수 있습니다.")
        return 1
    client = FredVintageClient(get_settings().fred_api_key)
    try:
        result = VintageFiller(client, DatasetStore()).fill(days)
    except (VintageError, OSError) as exc:
        print(f"채우지 못했습니다: {exc}")
        return 1
    print(f"저장된 파일 {result.compared}개가 공식 API 값과 모두 같습니다.")
    print(f"새로 저장한 날짜: {', '.join(result.saved_days) or '없음'}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
