"""요약용 LLM. 구독 로그인된 Claude Code CLI 를 헤드리스(`claude -p`)로만 호출한다.

앱 전체에서 LLM 을 부르는 곳은 이 파일 하나다. 다른 모듈은 summarize / summarize_batch 를 쓰고,
형식이 정해진 긴 요약(예: 증권사 리포트)만 complete 를 쓴다.

클래스별 역할:
- BillingGuard  : 과금 위험 검사 (환경변수, 로그인 방식). 호출해도 되는지만 판단한다.
- ClaudeCLI     : claude 실행 파일을 띄우고 응답을 돌려준다. 프로세스 실행만 안다.
- SummaryStore  : 캐시 · 대기열 · 호출 횟수를 DB 에 읽고 쓴다.
- SummaryPrompt : 프롬프트를 만들고 응답을 해석한다.
- Summarizer    : 위 넷을 조립해 요약 흐름을 진행한다.

과금 방지 (절대 규칙 3):
- anthropic SDK 나 API 키 방식은 쓰지 않는다.
- ANTHROPIC_API_KEY 등이 환경에 보이면 호출을 거부하고 경고한다. 자식 프로세스 환경에서도 지운다.
- 호출 전에 `claude auth status` 로 로그인 방식이 구독(claude.ai)인지 확인한다.
- 실패하거나 한도에 걸리면 유료 경로로 우회하지 않고 대기열에 넣는다. 화면에는 "요약 대기 중".
- 새 항목만 처리(캐시), 여러 건을 한 번의 호출로 묶기, 하루 호출 횟수 상한.
- LLM 이 멈춰도 예외를 밖으로 던지지 않는다. 다른 기능은 계속 동작한다.
- LLM 은 매매 판단에 관여하지 않는다 (절대 규칙 2). 요약 전용이다.

CLI 옵션 확인 출처: `claude --help` (v2.1.332, 2026-11-26) 와 실제 응답.
- -p --output-format json : 결과가 JSON 한 개로 나온다. 실제 응답에서 확인한 필드:
  {"type":"result","subtype":"success","is_error":false,"result":"<본문>", ...}
- --safe-mode : 플러그인·스킬·MCP·CLAUDE.md 를 끈다. 인증은 그대로 동작한다.
  실측: 같은 한 문장 요약의 입력 토큰이 190,936 -> 698 로 줄었다 (구독 한도 절약).
- --tools "" : 내장 도구를 모두 끈다.  --strict-mcp-config : MCP 서버를 쓰지 않는다.
- --no-session-persistence : 세션을 디스크에 남기지 않는다.
- --bare 는 쓰지 않는다: 도움말에 따르면 인증이 API 키로만 되어 구독 로그인을 못 쓴다.
- 응답의 total_cost_usd 는 정가 기준 환산값이다. 구독 로그인에서는 청구되지 않는다.
"""

import hashlib
import json
import os
import shutil
import subprocess
import sys
import tempfile
import time
from dataclasses import dataclass
from datetime import date, datetime
from typing import Literal

from sqlalchemy import DateTime, Integer, String, Text, func, select
from sqlalchemy.orm import Mapped, mapped_column

from app.core.config import get_settings
from app.core.db import Base, session_scope
from app.core.logging import get_logger

log = get_logger(__name__)

PENDING_TEXT = "요약 대기 중"

# 보이면 호출을 거부하는 변수: CLI 가 구독 대신 API 과금으로 넘어갈 수 있다.
BLOCKING_ENV = ("ANTHROPIC_API_KEY", "ANTHROPIC_AUTH_TOKEN")
# 자식 프로세스 환경에서 항상 지우는 변수: 다른 과금 경로(클라우드 제공자, 게이트웨이)로 돌린다.
STRIPPED_ENV = BLOCKING_ENV + (
    "ANTHROPIC_BASE_URL",
    "CLAUDE_CODE_USE_BEDROCK",
    "CLAUDE_CODE_USE_VERTEX",
    "CLAUDE_CODE_USE_FOUNDRY",
)

SYSTEM_PROMPT = (
    "너는 개인 투자자를 위한 요약기다. 주어진 글에 있는 사실만 한국어로 간결하게 요약한다. "
    "투자 권유, 매수·매도 의견, 글에 없는 추측은 쓰지 않는다. 요청된 출력 형식만 출력한다."
)
PROMPT_VERSION = "v1"
MAX_INPUT_CHARS = 6000
BATCH_SIZE = 10
AUTH_CACHE_SECONDS = 600

Status = Literal["done", "pending", "disabled", "refused"]


@dataclass(frozen=True)
class LLMResult:
    status: Status
    text: str | None = None
    cached: bool = False
    detail: str = ""

    @property
    def display(self) -> str:
        """화면에 그대로 보여줄 문자열."""
        return self.text if self.text else PENDING_TEXT


class LLMCache(Base):
    __tablename__ = "llm_cache"
    key: Mapped[str] = mapped_column(String(64), primary_key=True)
    summary: Mapped[str] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now())


class LLMQueue(Base):
    __tablename__ = "llm_queue"
    key: Mapped[str] = mapped_column(String(64), primary_key=True)
    text: Mapped[str] = mapped_column(Text)
    attempts: Mapped[int] = mapped_column(Integer, default=0)
    last_error: Mapped[str] = mapped_column(Text, default="")
    created_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now())


class LLMCall(Base):
    __tablename__ = "llm_calls"
    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    day: Mapped[str] = mapped_column(String(10), index=True)
    ok: Mapped[int] = mapped_column(Integer)
    created_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now())


class LLMError(Exception):
    """이번 호출이 실패했다. 대기열에 두고 나중에 다시 시도한다."""


class LLMRefused(Exception):
    """과금 위험 때문에 호출 자체를 거부했다."""


class ClaudeCLI:
    """claude 실행 파일을 띄운다. 무엇을 요약하는지, 호출해도 되는지는 모른다."""

    def run(
        self, args: list[str], stdin: str | None, timeout: float, env: dict[str, str]
    ) -> subprocess.CompletedProcess:
        exe = shutil.which("claude")
        if exe is None:
            raise LLMError(
                "claude CLI 를 찾을 수 없습니다. Claude Code 설치와 로그인을 확인하세요."
            )
        try:
            return subprocess.run(
                [exe, *args],
                input=stdin,
                capture_output=True,
                text=True,
                encoding="utf-8",
                errors="replace",
                timeout=timeout,
                env=env,
                cwd=tempfile.gettempdir(),  # 프로젝트 파일·설정이 섞이지 않게 중립 폴더에서 실행
                creationflags=subprocess.CREATE_NO_WINDOW if sys.platform == "win32" else 0,
            )
        except subprocess.TimeoutExpired as e:
            raise LLMError(f"claude CLI 시간 초과 ({timeout}초)") from e
        except OSError as e:
            raise LLMError(f"claude CLI 실행 실패: {e}") from e


class BillingGuard:
    """과금으로 이어질 수 있는 상태를 걸러낸다 (절대 규칙 3)."""

    def __init__(self) -> None:
        self._auth_ok_until = 0.0

    def blocking_env_present(self) -> list[str]:
        return [name for name in BLOCKING_ENV if os.environ.get(name)]

    def child_env(self) -> dict[str, str]:
        """자식 프로세스에 넘길 환경. 과금 경로로 이어질 수 있는 변수를 지운다."""
        return {k: v for k, v in os.environ.items() if k.upper() not in STRIPPED_ENV}

    def assert_env_clean(self) -> None:
        present = self.blocking_env_present()
        if present:
            raise LLMRefused(
                f"환경변수 {', '.join(present)} 가 설정돼 있어 LLM 호출을 거부합니다. "
                "API 과금으로 넘어갈 수 있으니 이 변수를 지우세요."
            )

    def assert_subscription_login(self, cli: ClaudeCLI) -> None:
        """로그인 방식이 구독(claude.ai)인지 확인한다. LLM 호출이 아니라서 한도를 쓰지 않는다.

        실제 `claude auth status` 응답에서 확인한 필드:
        {"loggedIn": true, "authMethod": "claude.ai", "subscriptionType": "max", ...}
        """
        if time.monotonic() < self._auth_ok_until:
            return
        proc = cli.run(["auth", "status"], None, 30, self.child_env())
        try:
            info = json.loads(proc.stdout)
        except (json.JSONDecodeError, TypeError) as e:
            raise LLMError(
                f"claude auth status 응답을 읽을 수 없습니다: {proc.stdout[:200]!r}"
            ) from e
        if not info.get("loggedIn"):
            raise LLMError(
                "claude 에 로그인돼 있지 않습니다. 터미널에서 `claude` 를 실행해 로그인하세요."
            )
        if info.get("authMethod") != "claude.ai":
            raise LLMRefused(
                f"claude 로그인 방식이 구독이 아닙니다 (authMethod={info.get('authMethod')!r}). "
                "API 과금을 막기 위해 호출하지 않습니다."
            )
        self._auth_ok_until = time.monotonic() + AUTH_CACHE_SECONDS

    def reset(self) -> None:
        self._auth_ok_until = 0.0


class SummaryStore:
    """요약 캐시, 대기열, 호출 횟수를 DB 에 읽고 쓴다."""

    @staticmethod
    def key(text: str) -> str:
        return hashlib.sha256(f"{PROMPT_VERSION}\n{text}".encode()).hexdigest()

    def cached(self, texts: list[str]) -> dict[str, str]:
        """texts 중 캐시에 있는 것만 {글: 요약} 으로 돌려준다."""
        found: dict[str, str] = {}
        with session_scope() as s:
            for text in texts:
                hit = s.get(LLMCache, self.key(text))
                if hit is not None:
                    found[text] = hit.summary
        return found

    def save(self, pairs: list[tuple[str, str]]) -> None:
        """요약을 캐시에 넣고, 대기열에 있었다면 뺀다."""
        with session_scope() as s:
            for text, summary in pairs:
                key = self.key(text)
                if s.get(LLMCache, key) is None:
                    s.add(LLMCache(key=key, summary=summary))
                queued = s.get(LLMQueue, key)
                if queued is not None:
                    s.delete(queued)

    def enqueue(self, texts: list[str], error: str) -> None:
        with session_scope() as s:
            for text in texts:
                row = s.get(LLMQueue, self.key(text))
                if row is None:
                    s.add(LLMQueue(key=self.key(text), text=text, attempts=1, last_error=error))
                else:
                    row.attempts += 1
                    row.last_error = error

    def oldest_pending(self, limit: int) -> list[str]:
        with session_scope() as s:
            rows = s.scalars(select(LLMQueue).order_by(LLMQueue.created_at).limit(limit)).all()
            return [r.text for r in rows]

    def pending_count(self) -> int:
        with session_scope() as s:
            return s.scalar(select(func.count()).select_from(LLMQueue))

    def calls_today(self) -> int:
        with session_scope() as s:
            return s.scalar(
                select(func.count())
                .select_from(LLMCall)
                .where(LLMCall.day == date.today().isoformat())
            )

    def record_call(self, ok: bool) -> None:
        with session_scope() as s:
            s.add(LLMCall(day=date.today().isoformat(), ok=int(ok)))


class SummaryPrompt:
    """요약 프롬프트를 만들고 응답을 해석한다. 여러 건을 한 번의 호출로 묶는 형식을 안다."""

    def normalize(self, text: str) -> str:
        return text.strip()[:MAX_INPUT_CHARS]

    def build(self, texts: list[str]) -> str:
        parts = [
            f"아래 글 {len(texts)}건을 각각 2~3문장으로 요약해라.",
            f"출력은 문자열 {len(texts)}개가 입력 순서대로 들어 있는 JSON 배열 하나만 쓴다. "
            "다른 설명이나 코드 블록 표시는 쓰지 않는다.",
        ]
        for i, text in enumerate(texts, 1):
            parts.append(f"\n<글 번호={i}>\n{text}\n</글>")
        return "\n".join(parts)

    def parse(self, raw: str, expected: int) -> list[str]:
        start, end = raw.find("["), raw.rfind("]")
        if start == -1 or end <= start:
            raise LLMError(f"요약 응답이 JSON 배열이 아닙니다: {raw[:200]!r}")
        try:
            items = json.loads(raw[start : end + 1])
        except json.JSONDecodeError as e:
            raise LLMError(f"요약 응답 JSON 파싱 실패: {raw[:200]!r}") from e
        if len(items) != expected or not all(isinstance(i, str) and i.strip() for i in items):
            raise LLMError(f"요약 개수가 맞지 않습니다 (기대 {expected}건): {raw[:200]!r}")
        return [i.strip() for i in items]


class Summarizer:
    """요약 흐름을 진행한다: 캐시 확인 -> 과금 검사 -> 한 번의 호출 -> 저장 또는 대기열.

    예외를 밖으로 던지지 않는다. LLM 이 멈춰도 앱의 다른 기능은 계속 동작해야 한다.
    """

    def __init__(
        self,
        cli: ClaudeCLI | None = None,
        guard: BillingGuard | None = None,
        store: SummaryStore | None = None,
        prompt: SummaryPrompt | None = None,
    ) -> None:
        self.cli = cli or ClaudeCLI()
        self.guard = guard or BillingGuard()
        self.store = store or SummaryStore()
        self.prompt = prompt or SummaryPrompt()

    def summarize(self, text: str) -> LLMResult:
        """글 하나를 2~3문장으로 요약한다."""
        return self.summarize_batch([text])[0]

    def summarize_batch(self, texts: list[str]) -> list[LLMResult]:
        """여러 글을 요약한다. 캐시에 없는 것만 모아 한 번의 호출로 처리한다.

        실패한 항목은 대기열에 들어가고 status="pending" 으로 돌아온다.
        """
        if not get_settings().llm_enabled:
            return [LLMResult("disabled", detail="LLM_ENABLED=false") for _ in texts]

        normalized = [self.prompt.normalize(t) for t in texts]
        unique = list(dict.fromkeys(normalized))
        results: dict[str, LLMResult] = {
            t: LLMResult("done", text="", detail="빈 입력") for t in unique if not t
        }
        for text, summary in self.store.cached([t for t in unique if t]).items():
            results[text] = LLMResult("done", text=summary, cached=True)

        todo = [t for t in unique if t not in results]
        for i in range(0, len(todo), BATCH_SIZE):
            results.update(self._summarize_chunk(todo[i : i + BATCH_SIZE]))
        return [results[t] for t in normalized]

    def retry_pending(self) -> int:
        """대기열의 항목을 한 묶음 다시 시도한다. 스케줄러가 주기적으로 부른다."""
        if not get_settings().llm_enabled:
            return 0
        texts = self.store.oldest_pending(BATCH_SIZE)
        if not texts:
            return 0
        done = sum(1 for r in self.summarize_batch(texts) if r.status == "done")
        log.info("요약 대기열 재시도: %d건 중 %d건 완료", len(texts), done)
        return done

    def status(self) -> dict:
        """화면 표시용 상태."""
        settings = get_settings()
        return {
            "enabled": settings.llm_enabled,
            "model": settings.llm_model,
            "calls_today": self.store.calls_today(),
            "daily_limit": settings.llm_daily_call_limit,
            "pending": self.store.pending_count(),
            "blocked_by_env": self.guard.blocking_env_present(),
        }

    def _summarize_chunk(self, chunk: list[str]) -> dict[str, LLMResult]:
        try:
            summaries = self._call(chunk)
        except LLMRefused as e:
            log.warning("LLM 호출 거부: %s", e)
            return self._park(chunk, "refused", str(e))
        except LLMError as e:
            log.warning("LLM 호출 실패, 대기열에 둡니다: %s", e)
            return self._park(chunk, "pending", str(e))
        except Exception as e:  # LLM 문제로 앱이 멈추면 안 된다
            log.exception("LLM 처리 중 예상하지 못한 오류")
            return self._park(chunk, "pending", repr(e))
        self.store.save(list(zip(chunk, summaries, strict=True)))
        return {t: LLMResult("done", text=s) for t, s in zip(chunk, summaries, strict=True)}

    def _park(self, chunk: list[str], status: Status, detail: str) -> dict[str, LLMResult]:
        self.store.enqueue(chunk, detail)
        return {t: LLMResult(status, detail=detail) for t in chunk}

    def complete(
        self, prompt: str, *, system: str, timeout: float | None = None, cache: bool = True
    ) -> LLMResult:
        """프롬프트 하나를 그대로 보내고 응답 본문을 받는다. 형식이 정해진 긴 요약용.

        과금 검사 · 구독 확인 · 하루 상한 · 캐시는 summarize 와 같다. 입력 길이는 자르지
        않으므로 분량 조절은 호출한 쪽이 한다. 실패하면 core 대기열에 넣지 않고
        status="pending" 만 돌려준다 (core 의 retry_pending 은 2~3문장 요약 전용이라서).
        다시 시도할 시점은 호출한 쪽이 정한다. 예외를 던지지 않는다.
        cache=False 면 캐시를 읽지도 쓰지도 않는다 (결과를 자기 테이블에 두고 '다시 요약'
        으로 새로 만들어야 하는 쪽이 쓴다).
        """
        if not get_settings().llm_enabled:
            return LLMResult("disabled", detail="LLM_ENABLED=false")
        key_text = f"{system}\n<<<prompt>>>\n{prompt}"
        hit = self.store.cached([key_text]) if cache else {}
        if hit:
            return LLMResult("done", text=hit[key_text], cached=True)
        try:
            raw = self._invoke(prompt, system, timeout).strip()
            if not raw:
                raise LLMError("claude 응답 본문이 비어 있습니다.")
        except LLMRefused as e:
            log.warning("LLM 호출 거부: %s", e)
            return LLMResult("refused", detail=str(e))
        except LLMError as e:
            log.warning("LLM 호출 실패: %s", e)
            return LLMResult("pending", detail=str(e))
        except Exception as e:  # LLM 문제로 앱이 멈추면 안 된다
            log.exception("LLM 처리 중 예상하지 못한 오류")
            return LLMResult("pending", detail=repr(e))
        if cache:
            self.store.save([(key_text, raw)])
        return LLMResult("done", text=raw)

    def _call(self, texts: list[str]) -> list[str]:
        """CLI 를 한 번 호출해 texts 전체의 요약을 받는다. 실패하면 LLMError / LLMRefused."""
        raw = self._invoke(self.prompt.build(texts), SYSTEM_PROMPT, None)
        return self.prompt.parse(raw, len(texts))

    def _invoke(self, prompt: str, system: str, timeout: float | None) -> str:
        """과금 검사를 거쳐 CLI 를 한 번 호출하고 응답 본문을 돌려준다."""
        settings = get_settings()
        self.guard.assert_env_clean()
        if self.store.calls_today() >= settings.llm_daily_call_limit:
            raise LLMError(f"오늘 LLM 호출 상한({settings.llm_daily_call_limit}회)에 도달했습니다.")
        self.guard.assert_subscription_login(self.cli)

        args = [
            "-p",
            "--safe-mode",
            "--output-format", "json",
            "--tools", "",
            "--strict-mcp-config",
            "--no-session-persistence",
            "--disable-slash-commands",
            "--model", settings.llm_model,
            "--system-prompt", system,
        ]  # fmt: skip
        ok = False
        try:
            proc = self.cli.run(
                args, prompt, timeout or settings.llm_timeout_seconds, self.guard.child_env()
            )
            try:
                payload = json.loads(proc.stdout)
            except (json.JSONDecodeError, TypeError) as e:
                detail = (proc.stdout or proc.stderr or "")[:300]
                raise LLMError(
                    f"claude 응답을 읽을 수 없습니다 (exit {proc.returncode}): {detail!r}"
                ) from e
            if proc.returncode != 0 or payload.get("is_error") or payload.get("type") != "result":
                # 구독 한도 초과도 여기로 온다. 유료 경로로 우회하지 않고 대기열에 둔다.
                raise LLMError(f"claude 호출 실패: {str(payload.get('result'))[:300]}")
            raw = str(payload.get("result", ""))
            ok = True
            return raw
        finally:
            self.store.record_call(ok)


# ── 다른 모듈이 쓰는 창구 ─────────────────────────────────
# 앱 전체가 Summarizer 하나를 공유한다. 모듈은 아래 함수만 부른다.

summarizer = Summarizer()


def summarize(text: str) -> LLMResult:
    return summarizer.summarize(text)


def summarize_batch(texts: list[str]) -> list[LLMResult]:
    return summarizer.summarize_batch(texts)


def complete(
    prompt: str, *, system: str, timeout: float | None = None, cache: bool = True
) -> LLMResult:
    return summarizer.complete(prompt, system=system, timeout=timeout, cache=cache)


def retry_pending() -> int:
    return summarizer.retry_pending()


def status() -> dict:
    return summarizer.status()


if __name__ == "__main__":
    # 수동 확인용: uv run python -m app.core.llm "요약할 글"
    from app.core.db import init_db

    sys.stdout.reconfigure(encoding="utf-8")
    init_db()
    result = summarize(" ".join(sys.argv[1:]) or sys.stdin.read())
    print(f"status={result.status} cached={result.cached}")
    print(result.display)
    if result.detail:
        print(f"detail: {result.detail}")
