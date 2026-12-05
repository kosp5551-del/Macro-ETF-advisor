"""발표 전 점검: 이 PC 에서 앱과 라이브 데모를 실행할 수 있는지 확인한다.

실행: uv run python -m app.preflight          (Claude 를 부르지 않는다)
      uv run python -m app.preflight --demo   (실제 Claude 로 예시 하나를 실행한다)
제안 기록은 읽기만 하고, 데모 결과는 저장하지 않는다.
"""

import argparse
import shutil
import socket
import sys
from collections.abc import Callable
from dataclasses import dataclass
from enum import Enum
from pathlib import Path

from sqlalchemy import func, select

from app.core import llm
from app.core.config import ROOT, get_settings
from app.core.db import init_db, session_scope
from app.desktop import LocalServer
from app.news.models import NewsCluster
from app.portfolio.demo_cases import CASES
from app.portfolio.demo_schemas import DemoRequest
from app.portfolio.service import PortfolioService, RecordNotFound
from app.rates.models import Observation

MIN_CALLS_LEFT = 10  # 발표 데모와 리허설에 필요한 최소 호출 수


class Level(Enum):
    OK = "정상"
    WARN = "주의"  # 데모는 되지만 일부 화면이 비거나 확인이 필요하다
    FAIL = "실패"  # 이대로는 데모를 할 수 없다


@dataclass(frozen=True)
class Finding:
    """점검 하나의 결과."""

    name: str
    level: Level
    detail: str


Outcome = tuple[Level, str]


class StoredDataCounter:
    """저장된 뉴스와 금리 자료의 수를 센다. DB 가 없으면 빈 DB 를 만든다."""

    def count(self) -> tuple[int, int]:
        init_db()
        with session_scope() as s:
            news = s.scalar(select(func.count()).select_from(NewsCluster)) or 0
            rates = s.scalar(select(func.count()).select_from(Observation)) or 0
        return news, rates


class AppChecks:
    """파일, 데이터, 포트를 점검한다."""

    def __init__(
        self,
        service: PortfolioService,
        server: LocalServer,
        host: str,
        port: int,
        root: Path = ROOT,
        counter: StoredDataCounter | None = None,
    ) -> None:
        self.counter = counter or StoredDataCounter()
        self.service = service
        self.server = server
        self.host, self.port = host, port
        self.root = root

    def screen(self) -> Outcome:
        if (self.root / "frontend" / "dist" / "index.html").exists():
            return Level.OK, "화면 파일이 있습니다."
        return Level.FAIL, "화면 파일(frontend/dist)이 없습니다. 파일 묶음을 다시 풀어 주세요."

    def calculation(self) -> Outcome:
        view = self.service.backtest()
        return Level.OK, f"백테스트를 계산했습니다 ({view.periods[0].end}까지)."

    def records(self) -> Outcome:
        try:
            view = self.service.proposal()
        except RecordNotFound:
            return Level.WARN, "제안 기록이 없습니다. 데모는 동일비중에서 시작합니다."
        if not view.headline:
            return Level.WARN, f"{view.date} 제안은 있지만 AI 설명이 없습니다."
        return Level.OK, f"가장 최근 제안은 {view.date}입니다. 최신인지 확인하세요."

    def news_data(self) -> Outcome:
        news, rates = self.counter.count()
        text = f"저장된 뉴스 {news:,}건, 금리 {rates:,}개"
        if news and rates:
            return Level.OK, f"{text}가 있습니다."
        return Level.WARN, f"{text}입니다. 0인 탭은 비어 있습니다."

    def port_free(self) -> Outcome:
        if self.server.is_serving():
            return Level.OK, "앱이 이미 켜져 있습니다."
        with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
            try:
                s.bind((self.host, self.port))
            except OSError:
                return Level.FAIL, f"{self.port} 포트를 다른 프로그램이 쓰고 있습니다."
        return Level.OK, f"{self.port} 포트를 쓸 수 있습니다."


class ClaudeChecks:
    """claude 명령, 과금 위험, 구독 로그인, 남은 호출 수를 점검한다."""

    def __init__(
        self,
        guard: llm.BillingGuard,
        cli: llm.ClaudeCLI,
        status: Callable[[], dict] = llm.status,
        which: Callable[[str], str | None] = shutil.which,
    ) -> None:
        self.guard, self.cli = guard, cli
        self._status, self._which = status, which

    def command(self) -> Outcome:
        if self._which("claude"):
            return Level.OK, "claude 명령을 찾았습니다."
        return Level.FAIL, "claude 명령이 없습니다. README.txt 를 보고 Claude Code 를 설치하세요."

    def login(self) -> Outcome:
        self.guard.assert_env_clean()
        self.guard.assert_subscription_login(self.cli)
        return Level.OK, "구독으로 로그인돼 있고, API 과금 설정은 없습니다."

    def budget(self) -> Outcome:
        status = self._status()
        if not status["enabled"]:
            return Level.FAIL, ".env 에서 LLM_ENABLED=true 로 바꾸세요."
        left = status["daily_limit"] - status["calls_today"]
        text = f"앱 기준으로 오늘 {left}번 더 부를 수 있습니다 (구독 한도는 따로 있습니다)."
        if left <= 0:
            return Level.FAIL, "오늘 쓸 수 있는 앱의 Claude 호출 수를 모두 썼습니다."
        return (Level.OK if left >= MIN_CALLS_LEFT else Level.WARN), text


class DemoCheck:
    """실제 Claude 로 예시 하나를 끝까지 실행한다."""

    def __init__(self, service: PortfolioService) -> None:
        self.service = service

    def run(self) -> Outcome:
        case = CASES[0]
        result = self.service.demo(DemoRequest(titles=list(case.titles)))
        passed = sum(c.ok for c in result.checks)
        total = len(result.checks)
        text = f"'{case.name}' 예시를 {result.seconds}초에 실행했고 {passed}/{total} 일치했습니다."
        return (Level.OK if passed == total else Level.WARN), text


class Preflight:
    """점검을 차례로 실행한다. 하나가 실패해도 나머지를 계속 확인한다."""

    def __init__(self, checks: list[tuple[str, Callable[[], Outcome]]]) -> None:
        self.checks = checks

    def run(self, report: Callable[[Finding], None]) -> list[Finding]:
        findings = []
        for name, check in self.checks:
            try:
                level, detail = check()
            except Exception as exc:  # 어떤 오류든 실패로 보여주고 다음 점검으로 넘어간다
                level, detail = Level.FAIL, str(exc) or type(exc).__name__
            finding = Finding(name, level, detail)
            report(finding)
            findings.append(finding)
        return findings


def build(with_demo: bool) -> Preflight:
    settings = get_settings()
    service = PortfolioService()
    server = LocalServer(settings.app_host, settings.app_port)
    app = AppChecks(service, server, settings.app_host, settings.app_port)
    claude = ClaudeChecks(llm.summarizer.guard, llm.summarizer.cli)
    checks = [
        ("화면", app.screen),
        ("뉴스·금리 데이터", app.news_data),
        ("백테스트", app.calculation),
        ("제안 기록", app.records),
        ("포트", app.port_free),
        ("Claude 명령", claude.command),
        ("Claude 로그인", claude.login),
        ("Claude 호출 수", claude.budget),
    ]
    if with_demo:
        checks.append(("라이브 데모", DemoCheck(service).run))
    return Preflight(checks)


def main() -> int:
    if sys.stdout is not None:
        sys.stdout.reconfigure(encoding="utf-8")
    parser = argparse.ArgumentParser(description="발표 전 점검")
    parser.add_argument("--demo", action="store_true", help="실제 Claude 로 예시 하나를 실행")
    with_demo = parser.parse_args().demo

    findings = build(with_demo).run(
        lambda f: print(f"[{f.level.value}] {f.name}: {f.detail}", flush=True)
    )

    failed = sum(f.level is Level.FAIL for f in findings)
    warned = sum(f.level is Level.WARN for f in findings)
    print()
    if failed:
        print(f"아직 데모를 할 수 없습니다. 실패 {failed}개를 먼저 고치세요. (주의 {warned}개)")
        return 1
    if not with_demo:
        print("기본 점검을 통과했습니다. 실제 데모까지 확인하려면 --demo 를 붙이세요.")
    else:
        print(f"이 PC 에서 라이브 데모를 실행했습니다. (주의 {warned}개)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
