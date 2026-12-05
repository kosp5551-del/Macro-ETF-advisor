"""데스크톱 앱: 브라우저 대신 앱 창 하나로 띄운다 (`uv run app-desktop`, 바로가기).

창은 pywebview 가 Windows 에 설치된 Edge WebView2 로 그린다. 화면은 `uv run app` 과 똑같다.

클래스별 역할:
- LocalServer    : FastAPI 서버를 보조 스레드로 켜고 끈다. 이미 떠 있는지도 확인한다.
- WindowFinder   : 화면에 떠 있는 앱 창을 찾는다 (제목 + 창 종류 + 프로세스).
- SingleInstance : 앱 창이 두 개 뜨지 않게 한다. 이미 떠 있으면 그 창을 앞으로 가져온다.
- AppWindow      : 앱 창을 연다. 창이 닫힐 때까지 기다린다.
- DesktopApp     : 위 셋을 조립한다. 창을 닫으면 자기가 켠 서버도 끈다.

확인 출처 (설치된 소스, 2026-11-26):
- pywebview 6.2.1 webview/__init__.py: start(private_mode=True 기본, storage_path, icon),
  create_window(background_color, text_select, zoomable, min_size), settings 의
  OPEN_EXTERNAL_LINKS_IN_BROWSER=True 기본 (target=_blank 링크는 평소 브라우저로 열림).
  start() 의 icon 은 문서에는 GTK/QT 전용이라 적혀 있으나 platforms/winforms.py 가 .ico 를 읽는다.
- uvicorn 0.54 server.py: 보조 스레드에서는 신호 처리기를 설치하지 않는다(capture_signals),
  시작이 끝나면 started=True, should_exit=True 로 멈춘다.
"""

import ctypes
import os
import sys
import threading
import time
from collections.abc import Callable
from pathlib import Path

import httpx
import uvicorn

from app.core.config import ROOT, get_settings
from app.core.logging import get_logger, setup_logging

log = get_logger(__name__)

TITLE = "Macro-ETF 워크스테이션"
ICON = ROOT / "assets" / "app.ico"
APP_ID = "MacroEtfWorkstation.Desktop"  # 작업 표시줄에서 Python 과 따로 묶이게 하는 이름
WEBVIEW_STORAGE = ROOT / "data" / "webview"  # 화면 설정(localStorage)을 창을 닫아도 남긴다


class LocalServer:
    """FastAPI 서버를 보조 스레드에서 켜고 끈다."""

    def __init__(self, host: str, port: int, app_factory: Callable[[], object] | None = None):
        self.url = f"http://{host}:{port}"
        self._host, self._port = host, port
        self._app_factory = app_factory or _default_app
        self._server: uvicorn.Server | None = None
        self._thread: threading.Thread | None = None

    def is_serving(self, timeout: float = 1.5) -> bool:
        """이 주소에서 우리 앱이 이미 응답하는지 (`uv run app` 으로 켜 둔 경우 등)."""
        try:
            res = httpx.get(f"{self.url}/health", timeout=timeout, trust_env=False)
            return res.status_code == 200 and res.json().get("status") == "ok"
        except (httpx.HTTPError, ValueError):
            return False

    def start(self) -> None:
        config = uvicorn.Config(
            self._app_factory(), host=self._host, port=self._port, log_config=None
        )
        self._server = uvicorn.Server(config)
        self._thread = threading.Thread(target=self._serve, name="uvicorn", daemon=True)
        self._thread.start()

    def wait_ready(self, timeout: float = 30) -> bool:
        """서버 시작이 끝날 때까지 기다린다. 포트가 막혀 있거나 시작에 실패하면 False."""
        deadline = time.monotonic() + timeout
        while time.monotonic() < deadline:
            if self._server is not None and self._server.started:
                return True
            if self._thread is not None and not self._thread.is_alive():
                return False
            time.sleep(0.1)
        return False

    def stop(self, timeout: float = 10) -> None:
        if self._server is not None:
            self._server.should_exit = True
        if self._thread is not None:
            self._thread.join(timeout)

    def _serve(self) -> None:
        assert self._server is not None
        try:
            self._server.run()
        except SystemExit:  # uvicorn 은 포트를 못 열면 sys.exit 한다. 스레드만 끝낸다.
            log.error(
                "앱 서버 시작 실패 (포트 %s 가 다른 프로그램에 쓰이고 있을 수 있습니다)", self._port
            )


def _default_app() -> object:
    from app.main import app

    return app


class WindowFinder:
    """화면에 떠 있는 앱 창을 찾는다.

    제목만으로 찾으면 안 된다: 같은 제목의 페이지를 브라우저에 열어 두면 작업 표시줄이
    같은 제목의 미리보기 창(Windows.Internal.Shell.TabProxyWindow)을 만든다 (2026-11-26 실측).
    그래서 보이는 창이면서 pywebview 의 WinForms 창 종류인 것만 고른다.
    """

    WINFORMS_CLASS_PREFIX = "WindowsForms10."

    def find(self, title: str, pid: int | None = None) -> int:
        """조건에 맞는 첫 창의 핸들. 없으면 0. pid 를 주면 그 프로세스의 창만 본다."""
        if sys.platform != "win32":
            return 0
        from ctypes import wintypes as wt

        user32 = ctypes.WinDLL("user32")
        found: list[int] = []

        @ctypes.WINFUNCTYPE(wt.BOOL, wt.HWND, wt.LPARAM)
        def visit(hwnd, _):
            if not user32.IsWindowVisible(hwnd):
                return True
            text = ctypes.create_unicode_buffer(256)
            user32.GetWindowTextW(hwnd, text, 256)
            if text.value != title:
                return True
            cls = ctypes.create_unicode_buffer(256)
            user32.GetClassNameW(hwnd, cls, 256)
            owner = wt.DWORD()
            user32.GetWindowThreadProcessId(hwnd, ctypes.byref(owner))
            if cls.value.startswith(self.WINFORMS_CLASS_PREFIX) and pid in (None, owner.value):
                found.append(hwnd)
                return False  # 찾았으니 그만 돈다
            return True

        user32.EnumWindows(visit, 0)
        return found[0] if found else 0


class SingleInstance:
    """앱 창이 하나만 뜨게 한다. Windows 의 이름 있는 뮤텍스를 쓴다."""

    MUTEX_NAME = "Local\\MacroEtfWorkstationDesktop"
    _ERROR_ALREADY_EXISTS = 183
    _SW_RESTORE = 9

    def __init__(self, finder: WindowFinder | None = None) -> None:
        self._handle = None
        self.finder = finder or WindowFinder()

    def acquire(self) -> bool:
        """처음 뜬 창이면 True, 이미 다른 창이 떠 있으면 False."""
        if sys.platform != "win32":
            return True
        kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
        kernel32.CreateMutexW.restype = ctypes.c_void_p
        self._handle = kernel32.CreateMutexW(None, False, self.MUTEX_NAME)
        return ctypes.get_last_error() != self._ERROR_ALREADY_EXISTS

    def focus_existing(self, title: str) -> bool:
        """이미 떠 있는 창을 앞으로 가져온다. 최소화돼 있으면 되살린다."""
        if sys.platform != "win32":
            return False
        hwnd = self.finder.find(title)
        if not hwnd:
            return False
        user32 = ctypes.WinDLL("user32")
        user32.ShowWindow(hwnd, self._SW_RESTORE)
        user32.SetForegroundWindow(hwnd)
        return True


class AppWindow:
    """앱 창 하나. open() 은 창이 닫힐 때까지 돌아오지 않는다."""

    def __init__(
        self,
        title: str = TITLE,
        icon: Path = ICON,
        storage: Path = WEBVIEW_STORAGE,
        finder: WindowFinder | None = None,
    ):
        self.title = title
        self.icon = icon
        self.storage = storage
        self.finder = finder or WindowFinder()

    def open(self, url: str) -> None:
        import webview  # 무거운 의존성이라 창을 열 때만 불러온다

        self._set_taskbar_identity()
        self.storage.mkdir(parents=True, exist_ok=True)
        webview.settings["OPEN_EXTERNAL_LINKS_IN_BROWSER"] = True  # 뉴스·PDF 링크는 평소 브라우저로
        window = webview.create_window(
            self.title,
            url,
            width=1440,
            height=920,
            min_size=(900, 600),
            background_color="#000000",  # 로딩 중 흰 화면이 번쩍이지 않게
            text_select=True,  # 뉴스·리포트 문장을 복사할 수 있게
            zoomable=True,  # Ctrl + 휠로 글자 크기 조절
        )
        if window is not None:
            window.events.shown += self._dark_title_bar
        webview.start(
            private_mode=False,
            storage_path=str(self.storage),
            icon=str(self.icon) if self.icon.exists() else None,
        )

    @staticmethod
    def _set_taskbar_identity() -> None:
        if sys.platform == "win32":
            ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID(APP_ID)

    def _dark_title_bar(self) -> None:
        """제목 표시줄을 어둡게 한다 (Windows 10 2004 이상). 실패해도 창은 그대로 쓴다."""
        if sys.platform != "win32":
            return
        dwm_use_immersive_dark_mode = 20  # DWMWA_USE_IMMERSIVE_DARK_MODE
        swp_refresh_frame = 0x0001 | 0x0002 | 0x0004 | 0x0020  # NOSIZE|NOMOVE|NOZORDER|FRAMECHANGED
        try:
            hwnd = self.finder.find(self.title, pid=os.getpid())  # 이 프로세스의 창만
            if not hwnd:
                log.warning("앱 창을 찾지 못해 제목 표시줄을 바꾸지 않았습니다.")
                return
            user32 = ctypes.WinDLL("user32")
            on = ctypes.c_int(1)
            ctypes.windll.dwmapi.DwmSetWindowAttribute(
                hwnd, dwm_use_immersive_dark_mode, ctypes.byref(on), ctypes.sizeof(on)
            )
            user32.SetWindowPos(hwnd, None, 0, 0, 0, 0, swp_refresh_frame)
        except OSError:
            log.warning("어두운 제목 표시줄 적용 실패 (무시하고 계속)")


def show_error(message: str) -> None:
    """검은 창 없이 실행되므로 오류는 메시지 상자로 알린다."""
    log.error(message)
    if sys.platform == "win32":
        ctypes.windll.user32.MessageBoxW(None, message, TITLE, 0x10)  # MB_ICONERROR
    else:
        print(message, file=sys.stderr)


class DesktopApp:
    """앱 창과 서버를 묶어서 실행한다."""

    def __init__(
        self,
        server: LocalServer,
        instance: SingleInstance | None = None,
        window: AppWindow | None = None,
        alert: Callable[[str], None] = show_error,
    ) -> None:
        self.server = server
        self.instance = instance or SingleInstance()
        self.window = window or AppWindow()
        self.alert = alert

    def run(self) -> int:
        if not self.instance.acquire():
            log.info("이미 앱 창이 떠 있어 그 창을 앞으로 가져옵니다.")
            self.instance.focus_existing(self.window.title)
            return 0

        owns_server = not self.server.is_serving()
        if owns_server:
            self.server.start()
            if not self.server.wait_ready():
                self.server.stop()
                self.alert(
                    "앱 서버를 시작하지 못했습니다.\n"
                    f"{self.server.url} 주소를 다른 프로그램이 쓰고 있을 수 있습니다.\n"
                    "자세한 내용은 logs/app.log 를 확인하세요."
                )
                return 1
        else:
            log.info("이미 켜져 있는 앱 서버(%s)에 창만 연결합니다.", self.server.url)

        try:
            self.window.open(self.server.url)
        finally:
            if owns_server:
                self.server.stop()
        return 0


def _attach_streams_when_windowless() -> None:
    """검은 창 없이(pythonw) 실행되면 stdout/stderr 가 없어 쓰기에서 오류가 난다.

    빈 출력으로 연결한다. 로그는 logging 이 logs/app.log(크기 제한·회전)에 모두 남긴다.
    """
    if sys.stdout is not None and sys.stderr is not None:
        return
    sink = open(os.devnull, "w", encoding="utf-8")  # noqa: SIM115
    sys.stdout = sys.stdout or sink
    sys.stderr = sys.stderr or sink


def run() -> int:
    """`uv run app-desktop` 진입점."""
    _attach_streams_when_windowless()
    setup_logging()
    settings = get_settings()
    try:
        return DesktopApp(LocalServer(settings.app_host, settings.app_port)).run()
    except Exception as e:  # 창 없이 조용히 죽지 않게 이유를 보여준다
        log.exception("데스크톱 앱 실행 실패")
        show_error(f"앱을 실행하지 못했습니다.\n{e}\n자세한 내용은 logs/app.log 를 확인하세요.")
        return 1


if __name__ == "__main__":
    sys.exit(run())
