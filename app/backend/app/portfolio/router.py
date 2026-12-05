"""portfolio 모듈의 HTTP 엔드포인트. 요청을 받아 PortfolioService 에 넘기기만 한다."""

from datetime import date

from fastapi import APIRouter, HTTPException

from app.portfolio.dataset import DatasetMissing
from app.portfolio.demo_schemas import DemoRequest, DemoResult, DemoSetup
from app.portfolio.schemas import BacktestView, DayRange, ProposalView, RegimeView
from app.portfolio.scoring import ScoringFailed
from app.portfolio.service import DemoBusy, PortfolioService, RecordNotFound

service = PortfolioService()
router = APIRouter(prefix="/api/portfolio", tags=["portfolio"])


@router.get("/status")
def get_status() -> dict:
    return service.status()


@router.get("/backtest")
def get_backtest() -> BacktestView:
    try:
        return service.backtest()
    except DatasetMissing as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc


@router.get("/days")
def get_days() -> DayRange:
    try:
        return service.days()
    except RecordNotFound as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc


@router.get("/regime")
def get_regime(day: date | None = None) -> RegimeView:
    try:
        return service.regime(day)
    except RecordNotFound as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except DatasetMissing as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc


@router.get("/proposal")
def get_proposal(day: date | None = None) -> ProposalView:
    try:
        return service.proposal(day)
    except RecordNotFound as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc


@router.get("/demo")
def get_demo() -> DemoSetup:
    return service.demo_setup()


@router.post("/demo")
def post_demo(body: DemoRequest) -> DemoResult:
    try:
        return service.demo(body)
    except RecordNotFound as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except DemoBusy as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    except (ScoringFailed, DatasetMissing) as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc
