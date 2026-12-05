"""FastAPI 앱과 `uv run app` 진입점."""

import threading
import webbrowser
from contextlib import asynccontextmanager

import uvicorn
from fastapi import FastAPI
from fastapi.responses import HTMLResponse
from fastapi.staticfiles import StaticFiles

from app.core import llm, scheduler
from app.core.config import ROOT, get_settings
from app.core.db import init_db
from app.core.logging import get_logger, setup_logging
from app.news.router import router as news_router
from app.portfolio.router import router as portfolio_router
from app.rates.router import router as rates_router

log = get_logger(__name__)

FRONTEND_DIST = ROOT / "frontend" / "dist"

_NO_FRONTEND_HTML = """<!doctype html><meta charset="utf-8"><title>Macro-ETF 워크스테이션</title>
<body style="font-family:sans-serif;max-width:40rem;margin:4rem auto;line-height:1.6">
<h1>화면이 아직 빌드되지 않았습니다</h1>
<p>백엔드는 정상 동작 중입니다 (<a href="/health">/health</a>).</p>
<p>터미널에서 아래 명령을 한 번 실행한 뒤 새로고침하세요.</p>
<pre>cd frontend
npm install
npm run build</pre></body>"""


@asynccontextmanager
async def lifespan(_: FastAPI):
    setup_logging()
    init_db()
    scheduler.add_interval_job(llm.retry_pending, job_id="core.llm.retry_pending", minutes=15)
    scheduler.start()
    yield
    scheduler.shutdown()


def create_app() -> FastAPI:
    app = FastAPI(title="Macro-ETF 워크스테이션", lifespan=lifespan)

    @app.get("/health")
    def health() -> dict:
        return {"status": "ok"}

    @app.get("/api/status")
    def api_status() -> dict:
        return {"llm": llm.status()}

    for router in (rates_router, news_router, portfolio_router):
        app.include_router(router)

    if FRONTEND_DIST.is_dir():
        app.mount("/", StaticFiles(directory=FRONTEND_DIST, html=True), name="frontend")
    else:

        @app.get("/", response_class=HTMLResponse)
        def no_frontend() -> str:
            return _NO_FRONTEND_HTML

    return app


app = create_app()


def run() -> None:
    """`uv run app`: 백엔드와 화면을 띄우고 브라우저를 연다. 내 PC(127.0.0.1)에서만 접근한다."""
    settings = get_settings()
    url = f"http://{settings.app_host}:{settings.app_port}"
    if settings.app_open_browser:
        threading.Timer(1.5, webbrowser.open, args=(url,)).start()
    uvicorn.run(app, host=settings.app_host, port=settings.app_port, log_level="info")
