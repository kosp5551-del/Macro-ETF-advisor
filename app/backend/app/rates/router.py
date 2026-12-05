"""rates 모듈의 HTTP 엔드포인트. 요청을 받아 RatesService 에 넘기기만 한다."""

from contextlib import asynccontextmanager

from fastapi import APIRouter, HTTPException, Query

from app.rates.service import RatesService
from app.rates.views import OverviewView, RefreshStart, SeriesView

service = RatesService()


@asynccontextmanager
async def lifespan(_):
    # FastAPI 는 include_router 때 라우터의 lifespan 을 앱 lifespan 안쪽에 합친다
    # (fastapi.routing._merge_lifespan_context, 0.165 에서 확인). DB 초기화 뒤에 실행된다.
    service.start_background()
    yield


router = APIRouter(prefix="/api/rates", tags=["rates"], lifespan=lifespan)


@router.get("/status")
def get_status() -> dict:
    return service.status()


@router.get("/overview")
def get_overview() -> OverviewView:
    return service.overview()


@router.get("/series")
def get_series(
    ids: str = Query(description="쉼표로 구분한 지표 ID"),
    range_key: str = Query("1Y", alias="range"),
) -> SeriesView:
    try:
        return service.series([i for i in ids.split(",") if i], range_key)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@router.post("/refresh")
def post_refresh() -> RefreshStart:
    return service.start_refresh()
