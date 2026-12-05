"""공용 알림 인터페이스.

모든 모듈은 notify(text, file=None) 만 호출한다. 전송 수단은 register_notifier 로
등록한다. 등록된 것이 없으면 로그에만 남긴다 (지금은 등록된 전송 수단이 없다).
알림 실패가 호출한 쪽의 동작을 멈추게 하지 않는다.
"""

from collections.abc import Callable
from pathlib import Path

from app.core.logging import get_logger

log = get_logger(__name__)

Notifier = Callable[[str, Path | None], None]


class NotificationHub:
    """등록된 전송 수단 모두에게 알림을 전달한다. 어떻게 보내는지는 모른다."""

    def __init__(self) -> None:
        self._notifiers: list[Notifier] = []

    def register(self, notifier: Notifier) -> None:
        if notifier not in self._notifiers:
            self._notifiers.append(notifier)

    def clear(self) -> None:
        self._notifiers.clear()

    def send(self, text: str, file: str | Path | None = None) -> None:
        path = Path(file) if file is not None else None
        log.info("알림: %s%s", text, f" (첨부: {path})" if path else "")
        for notifier in self._notifiers:
            try:
                notifier(text, path)
            except Exception:
                log.exception("알림 전송 실패 (무시하고 계속)")


# ── 다른 모듈이 쓰는 창구 ─────────────────────────────────
hub = NotificationHub()


def register_notifier(notifier: Notifier) -> None:
    hub.register(notifier)


def clear_notifiers() -> None:
    hub.clear()


def notify(text: str, file: str | Path | None = None) -> None:
    hub.send(text, file)
