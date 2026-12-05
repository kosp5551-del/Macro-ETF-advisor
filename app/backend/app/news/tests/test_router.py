import yaml
from fastapi.testclient import TestClient

from app.main import app


def test_status_works_without_keys():
    res = TestClient(app).get("/api/news/status")
    assert res.status_code == 200
    body = res.json()
    assert body["module"] == "news"
    assert body["features"]
    for feature in body["features"].values():
        assert feature["enabled"] is False
        assert feature["missing"]


def test_watchlist_endpoints_are_gone():
    # 관심종목 방식은 없앴다. 뉴스는 거시 / 기업으로 나눠 전체 시장을 보여준다.
    assert TestClient(app).get("/api/news/watchlist").status_code in (404, 405)


def test_bloggers_add_reorder_delete(config_dir):
    client = TestClient(app)
    a = {"name": "가치투자 A", "url": "https://a.tistory.com", "note": "반도체", "tags": ["업황"]}
    b = {"name": "B", "url": "blog.naver.com/b_id"}
    res = client.put("/api/news/bloggers", json={"bloggers": [a, b]})
    assert res.status_code == 200
    assert [c["blogger"]["name"] for c in res.json()] == ["가치투자 A", "B"]
    assert res.json()[1]["blogger"]["url"] == "https://blog.naver.com/b_id"

    res = client.put("/api/news/bloggers", json={"bloggers": [b, a]})  # 순서 바꾸기
    assert [c["blogger"]["name"] for c in client.get("/api/news/bloggers").json()] == [
        "B",
        "가치투자 A",
    ]
    client.put("/api/news/bloggers", json={"bloggers": [a]})  # 삭제
    saved = yaml.safe_load((config_dir / "bloggers.yaml").read_text(encoding="utf-8"))
    assert saved == {"bloggers": [a]}

    bad = {"bloggers": [{"name": "x", "url": "javascript:alert(1)"}]}
    assert client.put("/api/news/bloggers", json=bad).status_code == 422


def test_clusters_endpoint_empty_and_validates_query():
    client = TestClient(app)
    assert client.get("/api/news/clusters?view=macro").json() == []
    assert client.get("/api/news/clusters?view=company&industry=반도체").json() == []
    assert client.get("/api/news/clusters?view=stocks").status_code == 422  # 예전 보기는 없다
    assert client.get("/api/news/clusters?view=macro&date_from=2026-13-40").status_code == 422
    assert client.get("/api/news/briefing").json() is None


def test_trends_endpoint():
    client = TestClient(app)
    body = client.get("/api/news/trends?day=2026-11-26").json()
    assert body == {"day": "2026-11-26", "previous_days": 3, "industries": [], "earnings": []}
    assert client.get("/api/news/trends").status_code == 200  # 비우면 오늘
    assert client.get("/api/news/trends?day=어제").status_code == 422
    industries = client.get("/api/news/industries").json()
    assert industries[0] == "반도체" and "로봇" in industries
