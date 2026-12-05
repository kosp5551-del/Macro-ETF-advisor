"""테스트 공통 설정: 실제 .env, 실제 DB, 실제 claude CLI 를 건드리지 않는다."""

import pytest

from app.core import config, db, llm, notify
from app.portfolio.dataset import DATASET_DIR, DatasetMissing


@pytest.hookimpl(hookwrapper=True)
def pytest_runtest_makereport(item, call):
    """dataset/ 가 아예 없으면 (공개 저장소에는 가격·지표 자료를 올리지 않는다) 그 자료가 필요한
    테스트를 실패 대신 '건너뜀'으로 보고한다. 폴더가 있는데 파일이 빠졌으면 그대로 실패한다."""
    outcome = yield
    report = outcome.get_result()
    if call.excinfo is not None and not (DATASET_DIR / "prices_krw.csv").exists():
        if call.excinfo.errisinstance(DatasetMissing):
            report.outcome = "skipped"
            reason = "dataset/ 가 없어 건너뜀 (가격·지표 자료는 공개 저장소에 없음)"
            report.longrepr = (str(item.path), item.location[1] or 0, reason)


@pytest.fixture(autouse=True)
def isolated_app(tmp_path, monkeypatch):
    for name in llm.STRIPPED_ENV:
        monkeypatch.delenv(name, raising=False)
    for name in config.Settings.model_fields:
        monkeypatch.delenv(name.upper(), raising=False)

    config.set_settings(
        config.Settings(
            _env_file=None, database_url=f"sqlite:///{(tmp_path / 'test.db').as_posix()}"
        )
    )
    db.configure()
    db.init_db()
    llm.summarizer.guard.reset()
    notify.clear_notifiers()

    class NoRealCLI:
        def run(self, *_args, **_kwargs):
            raise AssertionError("테스트에서 실제 claude CLI 를 호출하면 안 됩니다.")

    monkeypatch.setattr(llm.summarizer, "cli", NoRealCLI())
    yield
    db.get_engine().dispose()
    config.set_settings(None)


@pytest.fixture
def settings():
    return config.get_settings()
