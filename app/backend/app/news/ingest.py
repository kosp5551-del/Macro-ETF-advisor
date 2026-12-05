"""수집한 기사를 분류하고, 같은 사건끼리 묶어 저장한다."""

from dataclasses import dataclass
from datetime import datetime, timedelta

from app.news.classify import Labels, NewsClassifier
from app.news.clustering import StoryClusterer, StoryGroup
from app.news.collectors import RawItem
from app.news.repository import NewsRepository
from app.news.textutil import CLUSTER_WINDOW_HOURS, url_key


@dataclass
class IngestResult:
    kept: int = 0  # 거시·기업 어느 쪽으로든 분류된 항목 수
    new_articles: int = 0
    new_clusters: int = 0


class ClusterIngestor:
    """RawItem 목록 -> 분류 -> 중복 묶기 -> DB 저장.

    거시도 기업도 아닌 기사(사회·스포츠 등이 경제 피드에 섞여 온 것)는 저장하지 않는다.
    """

    def __init__(
        self, repo: NewsRepository | None = None, clusterer: StoryClusterer | None = None
    ) -> None:
        self.repo = repo or NewsRepository()
        self.clusterer = clusterer or StoryClusterer()

    def ingest(
        self, items: list[RawItem], classifier: NewsClassifier, now: datetime
    ) -> IngestResult:
        result = IngestResult()
        fresh: dict[str, tuple[RawItem, Labels]] = {}
        known = self.repo.known_url_keys([url_key(i.url) for i in items])
        for item in sorted(items, key=lambda i: i.published_at):
            key = url_key(item.url)
            if key in known or key in fresh:
                continue
            labels = classifier.label(item)
            if labels.section:
                fresh[key] = (item, labels)
        result.kept = len(fresh)
        if not fresh:
            return result

        groups: list[StoryGroup] = self.repo.recent_groups(
            now - timedelta(hours=CLUSTER_WINDOW_HOURS * 2)
        )
        for item, labels in fresh.values():
            group = self.clusterer.find(item, groups)
            if group is None:
                cluster_id = self.repo.create_cluster(item, labels)
                group = StoryGroup(cluster_id, item.kind)
                if item.kind == "news":
                    groups.append(group)
                result.new_clusters += 1
            if self.repo.add_article(group.cluster_id, item, labels):
                result.new_articles += 1
                self.clusterer.remember(group, item)
        return result
