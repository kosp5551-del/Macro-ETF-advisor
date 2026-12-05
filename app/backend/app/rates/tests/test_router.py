from fastapi.testclient import TestClient

from app.core import scheduler
from app.main import app
from app.rates import router as rates_router
from app.rates.tests.conftest import make_service


def test_status_works_without_keys():
    res = TestClient(app).get("/api/rates/status")
    assert res.status_code == 200
    body = res.json()
    assert body["module"] == "rates"
    assert body["features"]
    for feature in body["features"].values():
        assert feature["enabled"] is False
        assert feature["missing"]
    assert body["sync"]["has_data"] is False


def test_endpoints_without_keys_return_empty_state_not_errors():
    client = TestClient(app)
    overview = client.get("/api/rates/overview")
    assert overview.status_code == 200
    assert all(card["value"] is None for card in overview.json()["cards"])

    series = client.get("/api/rates/series", params={"ids": "KR_GOV_3Y,US_GOV_10Y", "range": "1Y"})
    assert series.status_code == 200
    assert [s["points"] for s in series.json()["series"]] == [[], []]

    refresh = client.post("/api/rates/refresh")
    assert refresh.status_code == 200
    assert refresh.json() == {
        "started": False,
        "reason": "no_keys",
        "message": ".env 에 ECOS_API_KEY 또는 FRED_API_KEY 가 없어 갱신할 수 없습니다.",
    }


def test_series_validates_input():
    client = TestClient(app)
    assert client.get("/api/rates/series", params={"ids": "NOPE"}).status_code == 400
    bad_range = client.get("/api/rates/series", params={"ids": "KR_BASE", "range": "9Y"})
    assert bad_range.status_code == 400
    assert client.get("/api/rates/series").status_code == 422


def test_json_shape_with_data(fake, keys, start, monkeypatch):
    svc = make_service(fake)
    monkeypatch.setattr(rates_router, "service", svc)
    fake.fill(start)
    svc.refresh()
    client = TestClient(app)

    cards = {c["id"]: c for c in client.get("/api/rates/overview").json()["cards"]}
    assert cards["KR_BASE"]["date"] == "2026-11-26"
    assert cards["KR_BASE"]["source"] == "ECOS"
    assert cards["US_GOV_10Y"]["change_unit"] == "bp"

    body = client.get("/api/rates/series", params={"ids": "US_10Y_2Y", "range": "6M"}).json()
    first = body["series"][0]["points"][0]
    assert isinstance(first[0], str) and isinstance(first[1], float)
    assert set(body["inversions"]) == {"US", "KR"}

    status = client.get("/api/rates/status").json()
    assert status["sync"]["sources"]["ECOS"]["series_with_data"] == 9


def test_app_startup_registers_refresh_job_and_stays_quiet_without_keys(fake):
    with TestClient(app) as client:
        assert client.get("/health").status_code == 200
        assert scheduler.scheduler.get_job("rates.refresh") is not None
    assert fake.requests == []
