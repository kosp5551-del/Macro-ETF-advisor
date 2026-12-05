"""데스크톱 앱의 실행 흐름. 실제 창과 실제 서버 대신 가짜 객체를 넣어 검증한다."""

import socket

import pytest

from app import desktop
from app.desktop import DesktopApp, LocalServer


class FakeServer:
    url = "http://127.0.0.1:8010"

    def __init__(self, serving=False, ready=True):
        self.serving = serving
        self.ready = ready
        self.calls: list[str] = []

    def is_serving(self):
        self.calls.append("is_serving")
        return self.serving

    def start(self):
        self.calls.append("start")

    def wait_ready(self):
        self.calls.append("wait_ready")
        return self.ready

    def stop(self):
        self.calls.append("stop")


class FakeInstance:
    def __init__(self, first=True):
        self.first = first
        self.focused: list[str] = []

    def acquire(self):
        return self.first

    def focus_existing(self, title):
        self.focused.append(title)
        return True


class FakeWindow:
    title = "Macro-ETF 워크스테이션"

    def __init__(self, fail=False):
        self.opened: list[str] = []
        self.fail = fail

    def open(self, url):
        self.opened.append(url)
        if self.fail:
            raise RuntimeError("창 오류")


def make(server=None, instance=None, window=None):
    alerts: list[str] = []
    app = DesktopApp(
        server or FakeServer(),
        instance or FakeInstance(),
        window or FakeWindow(),
        alert=alerts.append,
    )
    return app, alerts


def test_starts_server_opens_window_and_stops_server_when_closed():
    app, alerts = make()
    assert app.run() == 0
    assert app.server.calls == ["is_serving", "start", "wait_ready", "stop"]
    assert app.window.opened == ["http://127.0.0.1:8010"]
    assert alerts == []


def test_second_launch_only_focuses_existing_window():
    app, _ = make(instance=FakeInstance(first=False))
    assert app.run() == 0
    assert app.instance.focused == ["Macro-ETF 워크스테이션"]
    assert app.server.calls == []
    assert app.window.opened == []


def test_attaches_to_already_running_server_and_leaves_it_running():
    app, _ = make(server=FakeServer(serving=True))
    assert app.run() == 0
    assert app.server.calls == ["is_serving"]  # start 도 stop 도 하지 않는다
    assert app.window.opened == ["http://127.0.0.1:8010"]


def test_server_start_failure_shows_error_and_opens_no_window():
    app, alerts = make(server=FakeServer(ready=False))
    assert app.run() == 1
    assert "stop" in app.server.calls
    assert app.window.opened == []
    assert alerts and "서버를 시작하지 못했습니다" in alerts[0]


def test_server_is_stopped_even_if_window_crashes():
    app, _ = make(window=FakeWindow(fail=True))
    with pytest.raises(RuntimeError):
        app.run()
    assert app.server.calls[-1] == "stop"


def _free_port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


def test_local_server_really_starts_answers_health_and_stops():
    """실제 uvicorn 을 보조 스레드로 띄워 /health 를 받고 멈춘다 (창은 열지 않는다)."""
    from fastapi import FastAPI

    api = FastAPI()

    @api.get("/health")
    def health():
        return {"status": "ok"}

    server = LocalServer("127.0.0.1", _free_port(), app_factory=lambda: api)
    assert server.is_serving() is False
    server.start()
    try:
        assert server.wait_ready(timeout=15)
        assert server.is_serving() is True
    finally:
        server.stop()
    assert server.is_serving() is False


def test_local_server_reports_failure_when_port_is_taken():
    from fastapi import FastAPI

    with socket.socket() as blocker:
        blocker.bind(("127.0.0.1", 0))
        blocker.listen()
        port = blocker.getsockname()[1]
        server = LocalServer("127.0.0.1", port, app_factory=lambda: FastAPI())
        server.start()
        assert server.wait_ready(timeout=15) is False
        server.stop()


def test_icon_file_exists():
    assert desktop.ICON.exists()


@pytest.mark.skipif(not desktop.sys.platform.startswith("win"), reason="Windows 전용")
def test_window_finder_ignores_windows_that_are_not_the_app():
    """없는 제목, 다른 프로세스 조건이면 0. 같은 제목의 다른 종류 창도 고르지 않는다."""
    finder = desktop.WindowFinder()
    assert finder.find("이런 제목의 창은 없다 9f3c") == 0
    assert finder.find(desktop.TITLE, pid=-1) == 0
