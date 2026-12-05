"""news 테스트 공통 fixture. 도우미 클래스와 샘플은 support.py 에 있다."""

from pathlib import Path

import pytest

from app.core import config
from app.news.tests.support import FakeWeb


@pytest.fixture
def web() -> FakeWeb:
    return FakeWeb()


@pytest.fixture
def config_dir(tmp_path, monkeypatch) -> Path:
    """config 폴더를 임시 폴더로 바꾼다 (실제 watchlist.yaml 을 건드리지 않게)."""
    folder = tmp_path / "config"
    folder.mkdir()
    monkeypatch.setattr(config, "CONFIG_DIR", folder)
    return folder
