"""설정 로더. 저장소 루트의 .env 를 읽는다.

키가 비어 있으면 그 기능만 꺼지고 앱은 정상적으로 뜬다 (절대 규칙 5).
"""

from pathlib import Path
from typing import Any

import yaml
from pydantic_settings import BaseSettings, SettingsConfigDict

# backend/app/core/config.py -> 저장소 루트
ROOT = Path(__file__).resolve().parents[3]
CONFIG_DIR = ROOT / "config"


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=ROOT / ".env", env_file_encoding="utf-8", extra="ignore"
    )

    # 앱
    app_host: str = "127.0.0.1"
    app_port: int = 8010
    app_open_browser: bool = True
    log_level: str = "INFO"
    database_url: str = "sqlite:///data/app.db"

    # LLM (구독 로그인된 claude -p)
    llm_enabled: bool = True
    llm_model: str = "sonnet"
    llm_daily_call_limit: int = 50
    llm_timeout_seconds: int = 120

    # 일일 제안 기록이 있는 Macro-ETF 폴더 (읽기 전용, 상대 경로는 저장소 루트 기준)
    macro_etf_dir: str = "../Macro-ETF"

    # 금리
    ecos_api_key: str = ""
    fred_api_key: str = ""

    # 뉴스 · 공시
    dart_api_key: str = ""
    naver_client_id: str = ""
    naver_client_secret: str = ""

    def missing(self, *fields: str) -> list[str]:
        """비어 있는 설정의 환경변수 이름 목록."""
        return [f.upper() for f in fields if not str(getattr(self, f)).strip()]


_settings: Settings | None = None


def get_settings() -> Settings:
    global _settings
    if _settings is None:
        _settings = Settings()
    return _settings


def set_settings(settings: Settings | None) -> None:
    """테스트에서 설정을 바꿔 끼울 때 쓴다. None 이면 다음 호출 때 다시 읽는다."""
    global _settings
    _settings = settings


def module_status(module: str, features: dict[str, list[str]]) -> dict[str, Any]:
    """모듈의 기능별 사용 가능 여부. features = {기능 이름: [필요한 설정 필드]}"""
    settings = get_settings()
    result = {}
    for name, fields in features.items():
        missing = settings.missing(*fields)
        result[name] = {"enabled": not missing, "missing": missing}
    return {"module": module, "implemented": False, "features": result}


def load_yaml(name: str) -> dict[str, Any]:
    """config/<name>.yaml 을 읽는다. 없으면 빈 dict (그 기능만 꺼진다).

    실제 파일은 커밋하지 않는다. config/<name>.example.yaml 을 복사해서 만든다.
    """
    path = CONFIG_DIR / f"{name}.yaml"
    if not path.exists():
        return {}
    with path.open(encoding="utf-8") as f:
        return yaml.safe_load(f) or {}
