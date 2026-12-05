"""발표 전 점검. 실제 Claude 와 실제 기록 대신 가짜 객체를 쓴다."""

import socket
from types import SimpleNamespace

import pytest

from app.core.llm import LLMRefused
from app.portfolio.service import RecordNotFound
from app.preflight import AppChecks, ClaudeChecks, DemoCheck, Level, Preflight


class FakeServer:
    def __init__(self, serving: bool = False) -> None:
        self.serving = serving

    def is_serving(self) -> bool:
        return self.serving


class FakeService:
    def __init__(self, proposal=None, checks=(True, True)) -> None:
        self._proposal, self._checks = proposal, checks

    def proposal(self):
        if self._proposal is None:
            raise RecordNotFound("없음")
        return self._proposal

    def demo(self, request):
        assert len(request.titles) >= 10
        return SimpleNamespace(seconds=5.0, checks=[SimpleNamespace(ok=ok) for ok in self._checks])


class FakeGuard:
    def __init__(self, error: Exception | None = None) -> None:
        self.error = error

    def assert_env_clean(self) -> None:
        if self.error:
            raise self.error

    def assert_subscription_login(self, _cli) -> None:
        pass


def app_checks(tmp_path, port=0, serving=False, service=None, stored=None) -> AppChecks:
    return AppChecks(
        service or FakeService(),
        FakeServer(serving),
        "127.0.0.1",
        port,
        root=tmp_path,
        counter=SimpleNamespace(count=lambda: stored) if stored else None,
    )


def claude_checks(guard=None, found=True, enabled=True, used=0) -> ClaudeChecks:
    status = {"enabled": enabled, "daily_limit": 50, "calls_today": used}
    return ClaudeChecks(
        guard or FakeGuard(), None, lambda: status, lambda _: "claude" if found else None
    )


def test_stored_data_is_counted_not_just_the_file(tmp_path):
    checks = app_checks(tmp_path)  # 테스트용 빈 DB 를 실제로 센다
    assert checks.news_data()[0] is Level.WARN
    assert checks.news_data()[0] is Level.WARN  # 빈 DB 가 생긴 뒤에도 주의로 남는다
    assert app_checks(tmp_path, stored=(5, 0)).news_data()[0] is Level.WARN
    assert app_checks(tmp_path, stored=(5, 7)).news_data()[0] is Level.OK


def test_missing_screen_fails(tmp_path):
    checks = app_checks(tmp_path)
    assert checks.screen()[0] is Level.FAIL
    (tmp_path / "frontend/dist").mkdir(parents=True)
    (tmp_path / "frontend/dist/index.html").touch()
    assert checks.screen()[0] is Level.OK


def test_records_are_optional_for_the_demo(tmp_path):
    assert app_checks(tmp_path).records()[0] is Level.WARN
    no_text = FakeService(SimpleNamespace(date="2026-12-01", headline=""))
    assert app_checks(tmp_path, service=no_text).records()[0] is Level.WARN
    full = FakeService(SimpleNamespace(date="2026-12-01", headline="요약"))
    level, detail = app_checks(tmp_path, service=full).records()
    assert level is Level.OK and "2026-12-01" in detail


def test_port_used_by_another_program_fails_but_our_app_is_fine(tmp_path):
    with socket.socket() as blocker:
        blocker.bind(("127.0.0.1", 0))
        blocker.listen()
        port = blocker.getsockname()[1]
        assert app_checks(tmp_path, port).port_free()[0] is Level.FAIL
        assert app_checks(tmp_path, port, serving=True).port_free()[0] is Level.OK
    assert app_checks(tmp_path).port_free()[0] is Level.OK


def test_claude_command_and_login(tmp_path):
    assert claude_checks(found=False).command()[0] is Level.FAIL
    assert claude_checks().command()[0] is Level.OK
    assert claude_checks().login()[0] is Level.OK


@pytest.mark.parametrize(
    ("enabled", "used", "level"),
    [
        (True, 0, Level.OK),
        (True, 45, Level.WARN),
        (True, 50, Level.FAIL),
        (False, 0, Level.FAIL),
    ],
)
def test_call_budget(enabled, used, level):
    assert claude_checks(enabled=enabled, used=used).budget()[0] is level


@pytest.mark.parametrize(
    ("checks", "level"), [((True, True), Level.OK), ((True, False), Level.WARN)]
)
def test_demo_reports_mismatch_instead_of_hiding_it(checks, level):
    assert DemoCheck(FakeService(checks=checks)).run()[0] is level


def test_one_failure_does_not_stop_the_other_checks():
    billing = claude_checks(guard=FakeGuard(LLMRefused("ANTHROPIC_API_KEY 가 있습니다")))
    seen = []
    findings = Preflight([("로그인", billing.login), ("호출 수", claude_checks().budget)]).run(
        seen.append
    )
    assert [f.level for f in findings] == [Level.FAIL, Level.OK]
    assert "ANTHROPIC_API_KEY" in findings[0].detail
    assert seen == findings
