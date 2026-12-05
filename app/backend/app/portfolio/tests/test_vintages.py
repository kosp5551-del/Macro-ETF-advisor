"""발표 당시 지표 채우기. 실제 FRED 를 부르지 않는다."""

import httpx
import pandas as pd
import pytest

from app.portfolio.dataset import DatasetMissing, DatasetStore
from app.portfolio.regime import INDICATORS
from app.portfolio.vintages import FredVintageClient, VintageError, VintageFiller

KEY = "secret-key-123"
DAY = pd.Timestamp("2026-11-26")
DAYS = pd.DatetimeIndex(["2026-11-25", "2026-11-26"])


def values(*numbers: float) -> pd.Series:
    return pd.Series(numbers, index=pd.date_range("2026-09-01", periods=len(numbers), freq="MS"))


def client(handler) -> FredVintageClient:
    return FredVintageClient(KEY, httpx.MockTransport(handler), sleep=lambda _: None)


def test_request_asks_for_one_past_day_and_skips_missing_values():
    seen = []

    def handler(request):
        seen.append(request.url.params)
        observations = [
            {"date": "2026-10-01", "value": "4.1"},
            {"date": "2026-09-01", "value": "."},
        ]
        return httpx.Response(200, json={"observations": observations})

    result = client(handler).fetch("UNRATE", DAY)
    assert result.to_dict() == {pd.Timestamp("2026-10-01"): 4.1}
    params = seen[0]
    assert params["realtime_start"] == params["realtime_end"] == "2026-11-26"
    assert (params["observation_start"], params["observation_end"]) == ("2021-11-26", "2026-11-26")


@pytest.mark.parametrize(("status", "calls"), [(429, 3), (500, 3), (400, 1)])
def test_errors_retry_only_when_useful_and_never_show_the_key(status, calls):
    seen = []

    def handler(request):
        seen.append(request)
        return httpx.Response(status, text=str(request.url))

    with pytest.raises(VintageError) as error:
        client(handler).fetch("UNRATE", DAY)
    assert len(seen) == calls
    assert KEY not in str(error.value)


def test_connection_error_never_shows_the_key():
    def handler(request):
        raise httpx.ConnectError(str(request.url))

    with pytest.raises(VintageError) as error:
        client(handler).fetch("UNRATE", DAY)
    assert KEY not in str(error.value)


@pytest.mark.parametrize(
    "body",
    [{}, {"observations": []}, {"observations": [{"date": "2026-10-01", "value": "N/A"}]}],
)
def test_unexpected_answer_is_an_error(body):
    with pytest.raises(VintageError):
        client(lambda _: httpx.Response(200, json=body)).fetch("UNRATE", DAY)


def test_missing_key_stops_before_any_request():
    with pytest.raises(VintageError, match="FRED_API_KEY"):
        FredVintageClient(" ").fetch("UNRATE", DAY)


class FakeClient:
    def __init__(self, changed: str = "") -> None:
        self.changed = changed

    def fetch(self, series, _asof):
        return values(1.0, 9.0 if series == self.changed else 2.0)


@pytest.fixture
def store(tmp_path):
    store = DatasetStore(tmp_path)
    for series in INDICATORS:
        store.save_vintage(series, DAYS[0], values(1.0, 2.0))
    return store


def test_missing_day_is_saved_after_known_days_match(store):
    result = VintageFiller(FakeClient(), store).fill(DAYS)
    assert (result.compared, result.saved_days) == (len(INDICATORS), ("2026-11-26",))
    for series in INDICATORS:
        assert store.vintage(series, DAYS[1]).to_list() == [1.0, 2.0]


def test_one_difference_saves_nothing(store):
    with pytest.raises(VintageError, match="아무것도 저장하지"):
        VintageFiller(FakeClient(changed=INDICATORS[-1]), store).fill(DAYS[::-1])
    for series in INDICATORS:
        with pytest.raises(DatasetMissing):
            store.vintage(series, DAYS[1])


def test_nothing_is_saved_without_a_known_day_to_compare(tmp_path):
    store = DatasetStore(tmp_path)
    with pytest.raises(VintageError, match="비교할 날짜"):
        VintageFiller(FakeClient(), store).fill(DAYS)
    assert not (tmp_path / "alfred").exists()


def test_saved_vintage_is_never_overwritten(store):
    with pytest.raises(FileExistsError):
        store.save_vintage(INDICATORS[0], DAYS[0], values(5.0))
    assert store.vintage(INDICATORS[0], DAYS[0]).to_list() == [1.0, 2.0]
