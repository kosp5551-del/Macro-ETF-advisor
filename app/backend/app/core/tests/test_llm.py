import json
import subprocess

import pytest

from app.core import llm


class FakeCLI:
    """claude CLI 대역. 호출 기록을 남기고 정해 둔 응답을 돌려준다."""

    def __init__(self, auth_method="claude.ai", fail=False):
        self.auth_method = auth_method
        self.fail = fail
        self.prompts: list[str] = []
        self.arg_lists: list[list[str]] = []
        self.envs: list[dict] = []

    def run(self, args, stdin, timeout, env):
        self.envs.append(env)
        if args[:2] == ["auth", "status"]:
            out = json.dumps({"loggedIn": True, "authMethod": self.auth_method})
            return subprocess.CompletedProcess(args, 0, out, "")
        self.prompts.append(stdin)
        self.arg_lists.append(args)
        if self.fail:
            out = json.dumps({"type": "result", "is_error": True, "result": "usage limit reached"})
            return subprocess.CompletedProcess(args, 1, out, "")
        count = stdin.count("<글 번호=")
        result = json.dumps([f"요약{i}" for i in range(1, count + 1)], ensure_ascii=False)
        out = json.dumps({"type": "result", "is_error": False, "result": result})
        return subprocess.CompletedProcess(args, 0, out, "")


@pytest.fixture
def cli(monkeypatch):
    fake = FakeCLI()
    monkeypatch.setattr(llm.summarizer, "cli", fake)
    return fake


def test_summarize_returns_text_and_uses_safe_options(cli):
    result = llm.summarize("한국은행이 기준금리를 동결했다.")
    assert result.status == "done"
    assert result.text == "요약1"
    args = cli.arg_lists[0]
    assert "-p" in args and "--safe-mode" in args
    assert args[args.index("--tools") + 1] == ""  # 도구 없음
    assert "--bare" not in args  # --bare 는 API 키 인증만 쓴다


def test_refuses_when_api_key_present(cli, monkeypatch):
    monkeypatch.setenv("ANTHROPIC_API_KEY", "sk-ant-test")
    result = llm.summarize("글")
    assert result.status == "refused"
    assert "ANTHROPIC_API_KEY" in result.detail
    assert result.display == llm.PENDING_TEXT
    assert cli.prompts == []  # CLI 를 아예 부르지 않는다
    assert llm.summarizer.store.pending_count() == 1


def test_child_env_strips_billing_variables(monkeypatch):
    monkeypatch.setenv("ANTHROPIC_API_KEY", "sk-ant-test")
    monkeypatch.setenv("CLAUDE_CODE_USE_BEDROCK", "1")
    monkeypatch.setenv("KEEP_ME", "1")
    env = llm.BillingGuard().child_env()
    assert "ANTHROPIC_API_KEY" not in env
    assert "CLAUDE_CODE_USE_BEDROCK" not in env
    assert env["KEEP_ME"] == "1"


def test_refuses_when_login_is_not_subscription(monkeypatch):
    fake = FakeCLI(auth_method="apiKey")
    monkeypatch.setattr(llm.summarizer, "cli", fake)
    result = llm.summarize("글")
    assert result.status == "refused"
    assert fake.prompts == []


def test_cache_prevents_second_call(cli):
    llm.summarize("같은 글")
    again = llm.summarize("같은 글")
    assert again.status == "done" and again.cached
    assert len(cli.prompts) == 1


def test_batch_uses_one_call_and_only_new_items(cli):
    llm.summarize("글 A")
    results = llm.summarize_batch(["글 A", "글 B", "글 C"])
    assert [r.status for r in results] == ["done"] * 3
    assert results[0].cached and not results[1].cached
    assert len(cli.prompts) == 2  # 첫 호출 1번 + 새 항목 2건을 묶은 1번
    assert "글 A" not in cli.prompts[1]


def test_failure_goes_to_queue_and_retry_recovers(monkeypatch):
    fake = FakeCLI(fail=True)
    monkeypatch.setattr(llm.summarizer, "cli", fake)
    result = llm.summarize("한도에 걸린 글")
    assert result.status == "pending"
    assert result.display == "요약 대기 중"
    assert llm.summarizer.store.pending_count() == 1

    fake.fail = False
    assert llm.retry_pending() == 1
    assert llm.summarizer.store.pending_count() == 0
    assert llm.summarize("한도에 걸린 글").cached


def test_daily_limit_blocks_calls(cli, settings):
    settings.llm_daily_call_limit = 1
    assert llm.summarize("첫 글").status == "done"
    second = llm.summarize("둘째 글")
    assert second.status == "pending"
    assert "상한" in second.detail
    assert len(cli.prompts) == 1


def test_disabled_does_nothing(cli, settings):
    settings.llm_enabled = False
    assert llm.summarize("글").status == "disabled"
    assert cli.prompts == []


def test_never_raises_on_unexpected_error(monkeypatch):
    class Boom:
        def run(self, *_a, **_k):
            raise RuntimeError("boom")

    monkeypatch.setattr(llm.summarizer, "cli", Boom())
    assert llm.summarize("글").status == "pending"


def test_cli_receives_env_without_billing_variables(cli, monkeypatch):
    monkeypatch.setenv("CLAUDE_CODE_USE_VERTEX", "1")
    llm.summarize("글")
    assert cli.envs and all("CLAUDE_CODE_USE_VERTEX" not in env for env in cli.envs)


def test_summarizer_accepts_injected_parts():
    fake = FakeCLI()
    own = llm.Summarizer(cli=fake)
    assert own.summarize("주입 확인").text == "요약1"
    assert own.cli is fake and own.store is not llm.summarizer.store


# ── complete: 형식이 정해진 긴 요약 ─────────────────────────


def test_complete_sends_prompt_as_is_with_given_system(cli):
    result = llm.complete("긴 리포트 본문 " * 2000, system="리포트 요약기")
    assert result.status == "done"
    assert len(cli.prompts) == 1
    assert cli.prompts[0] == "긴 리포트 본문 " * 2000  # 자르지 않는다
    args = cli.arg_lists[0]
    assert args[args.index("--system-prompt") + 1] == "리포트 요약기"
    assert "--safe-mode" in args


def test_complete_is_cached_and_not_queued_on_failure(monkeypatch):
    fake = FakeCLI(fail=True)
    monkeypatch.setattr(llm.summarizer, "cli", fake)
    failed = llm.complete("본문", system="S")
    assert failed.status == "pending"
    assert llm.summarizer.store.pending_count() == 0  # 재시도는 호출한 쪽이 한다

    fake.fail = False
    first = llm.complete("본문", system="S")
    again = llm.complete("본문", system="S")
    assert first.status == "done" and not first.cached
    assert again.cached
    assert len(fake.prompts) == 2  # 실패 1번 + 성공 1번. 캐시 적중은 호출하지 않는다


def test_complete_respects_daily_limit_and_api_key_block(cli, settings, monkeypatch):
    settings.llm_daily_call_limit = 0
    assert llm.complete("본문", system="S").status == "pending"
    settings.llm_daily_call_limit = 5
    monkeypatch.setenv("ANTHROPIC_API_KEY", "sk-ant-test")
    assert llm.complete("본문", system="S").status == "refused"
    assert cli.prompts == []


def test_complete_without_cache_calls_every_time(cli):
    llm.complete("본문", system="S", cache=False)
    again = llm.complete("본문", system="S", cache=False)
    assert again.status == "done" and not again.cached
    assert len(cli.prompts) == 2
