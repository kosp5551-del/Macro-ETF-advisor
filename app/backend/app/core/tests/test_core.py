from fastapi.testclient import TestClient

from app.core import notify
from app.core.config import load_yaml, module_status
from app.main import app


def test_health_returns_200():
    with TestClient(app) as client:  # lifespan(스케줄러, DB 초기화)까지 실행
        res = client.get("/health")
        assert res.status_code == 200
        assert res.json() == {"status": "ok"}


def test_api_status_reports_llm_only():
    with TestClient(app) as client:
        body = client.get("/api/status").json()
    assert set(body) == {"llm"}  # 주문 기능이 없으므로 매매 상태도 없다
    assert body["llm"]["pending"] == 0


def test_module_status_reports_missing_keys(settings):
    settings.fred_api_key = "abc"
    status = module_status("rates", {"kr": ["ecos_api_key"], "us": ["fred_api_key"]})
    assert status["features"]["kr"] == {"enabled": False, "missing": ["ECOS_API_KEY"]}
    assert status["features"]["us"] == {"enabled": True, "missing": []}


def test_missing_yaml_config_is_empty():
    assert load_yaml("does_not_exist") == {}


def test_notify_calls_registered_notifier_and_survives_failure(tmp_path):
    received = []

    def broken(_text, _file):
        raise RuntimeError("전송 실패")

    notify.register_notifier(broken)
    notify.register_notifier(lambda text, file: received.append((text, file)))
    notify.notify("체결 알림", file=tmp_path / "report.pdf")
    assert received == [("체결 알림", tmp_path / "report.pdf")]
