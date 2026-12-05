"""news 모듈의 HTTP 엔드포인트. 요청을 받아 NewsService 에 넘기기만 한다."""

from typing import Annotated

from fastapi import APIRouter, Query

from app.news.blogger_store import Bloggers
from app.news.schemas import (
    BloggerView,
    BriefingView,
    ClusterQuery,
    ClusterView,
    CollectResult,
    ReadRequest,
    SeenRequest,
    SourceStateView,
    SummaryBudget,
    TrendQuery,
    TrendView,
)
from app.news.service import NewsService

service = NewsService()
router = APIRouter(prefix="/api/news", tags=["news"], lifespan=service.lifespan)


@router.get("/status")
def get_status() -> dict:
    return service.status()


@router.get("/clusters")
def get_clusters(query: Annotated[ClusterQuery, Query()]) -> list[ClusterView]:
    return service.clusters(query)


@router.post("/clusters/read")
def post_read(body: ReadRequest) -> dict:
    return {"updated": service.mark_read(body.ids, body.read)}


@router.get("/trends")
def get_trends(query: Annotated[TrendQuery, Query()]) -> TrendView:
    return service.trends(query.day)


@router.get("/industries")
def get_industries() -> list[str]:
    return service.industry_names()


@router.post("/collect")
def post_collect() -> CollectResult:
    return service.collect_in_background()


@router.get("/sources")
def get_sources() -> list[SourceStateView]:
    return service.sources()


@router.get("/budget")
def get_budget() -> SummaryBudget:
    return service.budget()


@router.get("/bloggers")
def get_bloggers() -> list[BloggerView]:
    return service.bloggers()


@router.put("/bloggers")
def put_bloggers(body: Bloggers) -> list[BloggerView]:
    return service.save_bloggers(body)


@router.post("/bloggers/refresh")
def post_bloggers_refresh() -> dict:
    service.refresh_blogs_in_background()
    return {"started": True}


@router.post("/bloggers/seen")
def post_blogger_seen(body: SeenRequest) -> dict:
    service.mark_blog_seen(body.url)
    return {"ok": True}


@router.get("/briefing")
def get_briefing() -> BriefingView | None:
    return service.latest_briefing()


@router.post("/briefing")
def post_briefing() -> BriefingView:
    return service.make_briefing(send=False)
