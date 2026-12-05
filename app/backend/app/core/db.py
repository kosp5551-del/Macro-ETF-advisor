"""SQLite 엔진과 세션. 모든 모듈의 models.py 는 여기의 Base 를 상속한다."""

from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path

from sqlalchemy import Engine, create_engine
from sqlalchemy.orm import DeclarativeBase, Session, sessionmaker

from app.core.config import ROOT, get_settings


class Base(DeclarativeBase):
    pass


_engine: Engine | None = None
_session_factory: sessionmaker[Session] | None = None

_SQLITE_PREFIX = "sqlite:///"


def _resolve_url(url: str) -> str:
    """상대 경로 SQLite 파일은 저장소 루트 기준으로 풀고, 폴더를 만들어 둔다."""
    if url.startswith(_SQLITE_PREFIX) and ":memory:" not in url:
        path = Path(url[len(_SQLITE_PREFIX) :])
        if not path.is_absolute():
            path = ROOT / path
        path.parent.mkdir(parents=True, exist_ok=True)
        return _SQLITE_PREFIX + path.as_posix()
    return url


def configure(url: str | None = None) -> Engine:
    """엔진을 (다시) 만든다. url 이 없으면 설정값을 쓴다."""
    global _engine, _session_factory
    if _engine is not None:
        _engine.dispose()
    resolved = _resolve_url(url or get_settings().database_url)
    connect_args = {"check_same_thread": False} if resolved.startswith("sqlite") else {}
    _engine = create_engine(resolved, connect_args=connect_args)
    _session_factory = sessionmaker(_engine, expire_on_commit=False)
    return _engine


def get_engine() -> Engine:
    return _engine if _engine is not None else configure()


@contextmanager
def session_scope() -> Iterator[Session]:
    """커밋/롤백을 자동으로 처리하는 세션."""
    get_engine()
    assert _session_factory is not None
    session = _session_factory()
    try:
        yield session
        session.commit()
    except Exception:
        session.rollback()
        raise
    finally:
        session.close()


def init_db() -> None:
    """등록된 모든 테이블을 만든다. 모델 모듈이 import 된 뒤에 호출한다."""
    Base.metadata.create_all(get_engine())
