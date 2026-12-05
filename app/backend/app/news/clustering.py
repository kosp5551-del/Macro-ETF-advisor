"""같은 사건 묶기. 외부 호출도 DB 도 모르는 순수 로직이다."""

from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import timedelta

from app.news.collectors import RawItem
from app.news.textutil import CLUSTER_WINDOW_HOURS, is_same_story, title_norm


@dataclass
class StoryGroup:
    """비교 대상이 되는 묶음 하나: 묶음 번호와 그 안 기사 제목들(정규화)."""

    cluster_id: int
    kind: str
    title_norms: list[str] = field(default_factory=list)
    latest: object = None  # 가장 최근 기사 시각 (datetime)


class StoryClusterer:
    """새 기사가 기존 묶음 중 같은 사건인지 판단한다. 공시는 묶지 않는다 (한 건이 한 묶음)."""

    def __init__(
        self,
        same_story: Callable[[str, str], bool] = is_same_story,
        window: timedelta = timedelta(hours=CLUSTER_WINDOW_HOURS),
    ) -> None:
        self.same_story = same_story
        self.window = window

    def find(self, item: RawItem, groups: list[StoryGroup]) -> StoryGroup | None:
        if item.kind != "news":
            return None
        norm = title_norm(item.title)
        for group in groups:
            if group.kind != "news":
                continue
            if group.latest is not None and abs(item.published_at - group.latest) > self.window:
                continue
            if any(self.same_story(norm, other) for other in group.title_norms):
                return group
        return None

    @staticmethod
    def remember(group: StoryGroup, item: RawItem) -> None:
        """같은 수집 회차 안에서 뒤에 오는 기사도 이 묶음과 비교되게 한다."""
        group.title_norms.append(title_norm(item.title))
        if group.latest is None or item.published_at > group.latest:
            group.latest = item.published_at
