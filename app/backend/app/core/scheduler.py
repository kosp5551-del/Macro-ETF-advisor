"""앱 전체가 공유하는 APScheduler. 모듈은 add_interval_job 으로 작업을 등록한다."""

from collections.abc import Callable
from typing import Any

from apscheduler.schedulers.background import BackgroundScheduler

from app.core.logging import get_logger

log = get_logger(__name__)

scheduler = BackgroundScheduler(
    timezone="Asia/Seoul",
    job_defaults={"coalesce": True, "max_instances": 1, "misfire_grace_time": 300},
)


def add_interval_job(func: Callable[..., Any], *, job_id: str, minutes: float) -> None:
    """같은 job_id 가 있으면 교체한다."""
    scheduler.add_job(func, "interval", minutes=minutes, id=job_id, replace_existing=True)


def start() -> None:
    if not scheduler.running:
        scheduler.start()
        log.info("스케줄러 시작")


def shutdown() -> None:
    if scheduler.running:
        scheduler.shutdown(wait=False)
        log.info("스케줄러 종료")
