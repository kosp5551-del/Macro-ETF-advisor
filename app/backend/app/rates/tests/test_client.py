from datetime import date

import httpx
import pytest

from app.rates.catalog import SERIES_BY_ID, Point
from app.rates.client import EcosClient, FredClient, SourceError
from app.rates.tests.conftest import make_http

START, END = date(2026, 11, 17), date(2026, 11, 26)
KR_BASE = SERIES_BY_ID["KR_BASE"]
KR_GOV_3Y = SERIES_BY_ID["KR_GOV_3Y"]
US_GOV_10Y = SERIES_BY_ID["US_GOV_10Y"]


def ecos(fake, key="K", **kw) -> EcosClient:
    return EcosClient(make_http("ECOS", fake), api_key=lambda: key, **kw)


def fred(fake, key="K") -> FredClient:
    return FredClient(make_http("FRED", fake), api_key=lambda: key)


def test_enabled_follows_key(fake):
    assert ecos(fake).enabled and not ecos(fake, key="  ").enabled
    assert fred(fake).enabled and not fred(fake, key="").enabled


def test_ecos_parses_rows_like_the_real_response(fake):
    fake.set("KR_BASE", {date(2026, 11, 25): 3.0, date(2026, 11, 26): 3.25})
    points = ecos(fake).fetch(KR_BASE, START, END)
    assert points == [Point(date(2026, 11, 25), 3.0), Point(date(2026, 11, 26), 3.25)]
    path = fake.requests[0].url.path
    assert path == "/api/StatisticSearch/K/json/kr/1/1000/722Y001/D/20261117/20261126/0101000"


def test_ecos_follows_pages_until_total(fake):
    fake.set("KR_GOV_3Y", {date(2026, 11, d): 3.7 + d / 1000 for d in (17, 18, 19, 20, 23)})
    assert len(ecos(fake, page_size=2).fetch(KR_GOV_3Y, START, END)) == 5
    assert fake.count("ECOS") == 3


def test_ecos_no_data_is_empty_not_error(fake):
    assert ecos(fake).fetch(KR_GOV_3Y, START, END) == []


def test_ecos_invalid_key_raises_with_message_but_without_key(fake):
    fake.fail["ECOS"] = {"RESULT": {"CODE": "INFO-100", "MESSAGE": "인증키가 유효하지 않습니다."}}
    with pytest.raises(SourceError) as err:
        ecos(fake, key="ECOS-SECRET").fetch(KR_GOV_3Y, START, END)
    assert "INFO-100" in str(err.value)
    assert "ECOS-SECRET" not in str(err.value)
    assert fake.count("ECOS") == 1  # 키 오류는 재시도하지 않는다


def test_timeout_is_retried_then_reported_without_key(fake):
    fake.fail["ECOS"] = httpx.ConnectTimeout("timed out")
    client = ecos(fake, key="ECOS-SECRET")
    with pytest.raises(SourceError) as err:
        client.fetch(KR_GOV_3Y, START, END)
    assert fake.count("ECOS") == client.http.attempts
    assert "시간 초과" in str(err.value)
    assert "ECOS-SECRET" not in str(err.value)


def test_server_error_is_retried_and_recovers(fake):
    fake.set("US_GOV_10Y", {date(2026, 11, 24): 4.91})
    calls = {"n": 0}
    original = fake.fred

    def flaky(request):
        calls["n"] += 1
        return httpx.Response(503) if calls["n"] == 1 else original(request)

    fake.fred = flaky
    assert fred(fake).fetch(US_GOV_10Y, START, END) == [Point(date(2026, 11, 24), 4.91)]
    assert calls["n"] == 2


def test_fred_skips_missing_values(fake):
    fake.set("US_GOV_10Y", {date(2026, 11, 24): 4.91, date(2026, 11, 26): None})
    assert fred(fake).fetch(US_GOV_10Y, START, END) == [Point(date(2026, 11, 24), 4.91)]
    params = fake.requests[0].url.params
    assert params["series_id"] == "DGS10"
    assert params["file_type"] == "json"
    assert params["observation_start"] == "2026-11-17"


def test_fred_error_message_is_reported_and_not_retried(fake):
    with pytest.raises(SourceError) as err:
        fred(fake, key="").fetch(US_GOV_10Y, START, END)
    assert "api_key is not set" in str(err.value)
    assert fake.count("FRED") == 1


def test_connection_error_does_not_leak_url(fake):
    fake.fail["FRED"] = httpx.ConnectError("https://api.stlouisfed.org/?api_key=FRED-SECRET")
    with pytest.raises(SourceError) as err:
        fred(fake, key="FRED-SECRET").fetch(US_GOV_10Y, START, END)
    assert "FRED-SECRET" not in str(err.value)


def test_throttle_waits_between_calls(fake):
    waits: list[float] = []
    from app.rates.client import RetryingHttp

    http = RetryingHttp(
        "FRED", transport=httpx.MockTransport(fake), sleep=waits.append, min_interval=10
    )
    client = FredClient(http, api_key=lambda: "K")
    client.fetch(US_GOV_10Y, START, END)
    client.fetch(US_GOV_10Y, START, END)
    assert waits and waits[0] > 9  # 두 번째 호출 전에 기다린다
