"""요약 대기 중인 묶음을 core/llm.py 로 요약한다 (LLM 은 여기서만 부른다)."""

import math
from collections.abc import Callable
from datetime import date

from app.core import llm
from app.core.logging import get_logger
from app.news.repository import NewsRepository, UsageRepository
from app.news.summary import SummaryFormat

log = get_logger(__name__)


class ClusterSummarizer:
    """그날 고른 묶음만, 여러 묶음을 한 번의 호출로, 하루 호출 상한 안에서 요약한다.

    한도에 걸리거나 실패한 묶음은 "pending" 으로 남는다. 화면은 그동안 원문 제목·링크를
    그대로 보여주고 "요약 대기 중" 이라고 표시한다. 다음 수집 때 다시 시도한다.
    """

    def __init__(
        self,
        repo: NewsRepository | None = None,
        usage: UsageRepository | None = None,
        fmt: SummaryFormat | None = None,
        summarize_batch: Callable[[list[str]], list[llm.LLMResult]] | None = None,
        batch_size: int = llm.BATCH_SIZE,
    ) -> None:
        self.repo = repo or NewsRepository()
        self.usage = usage or UsageRepository()
        self.fmt = fmt or SummaryFormat()
        self.summarize_batch = summarize_batch or llm.summarize_batch
        self.batch_size = batch_size

    def run(self, *, daily_limit: int, max_clusters: int) -> int:
        """요약한 묶음 수를 돌려준다."""
        today = date.today().isoformat()
        remaining = daily_limit - self.usage.calls(today)
        if remaining <= 0:
            log.info("오늘 news 요약 호출 상한(%d회)에 도달해 요약을 미룹니다.", daily_limit)
            return 0
        jobs = self.repo.summary_jobs(min(max_clusters, remaining * self.batch_size))
        if not jobs:
            return 0

        inputs = []
        for job in jobs:
            if not job.llm_input:
                job.llm_input = self.fmt.build_input(job.articles)
                self.repo.set_llm_input(job.cluster_id, job.llm_input)
            inputs.append(job.llm_input)

        results = self.summarize_batch(inputs)

        # 캐시에서 나온 것은 호출이 아니다. 나머지는 batch_size 건마다 한 번 호출된 것으로 센다.
        attempted = sum(1 for r in results if not r.cached and r.status in ("done", "pending"))
        for _ in range(math.ceil(attempted / self.batch_size)):
            self.usage.add_call(today)

        done = 0
        for job, result in zip(jobs, results, strict=True):
            if result.status == "done" and result.text:
                parsed = self.fmt.parse(result.text)
                verified = self.fmt.verify(parsed, job.articles)
                labels = self.fmt.verify_labels(parsed, job.articles)
                self.repo.save_summary(job.cluster_id, verified, labels)
                done += 1
            elif result.status == "disabled":
                self.repo.mark_summary(job.cluster_id, "disabled", result.detail)
            else:  # pending / refused: 대기열에 남는다
                self.repo.mark_summary(job.cluster_id, "pending", result.detail)
        log.info("뉴스 묶음 요약: %d건 중 %d건 완료", len(jobs), done)
        return done
