"""Claude Code 호출만 담당한다. 무엇을 묻는지(프롬프트)와 답을 어떻게 쓰는지는 모른다."""
import json
import shutil
import subprocess
import tempfile

from pydantic import BaseModel, ValidationError

from .. import config as c


def claude_available() -> bool:
    """Claude Code CLI가 설치되어 있는지. (로그인 여부는 실제 호출에서 드러난다)"""
    return shutil.which("claude") is not None


def _inline_refs(schema: dict) -> dict:
    """pydantic 스키마의 $ref를 풀어 한 덩어리로 만든다."""
    defs = schema.get("$defs", {})

    def walk(node):
        if isinstance(node, dict):
            if "$ref" in node:
                return walk(defs[node["$ref"].split("/")[-1]])
            return {k: walk(v) for k, v in node.items() if k not in ("$defs", "title")}
        return [walk(x) for x in node] if isinstance(node, list) else node

    return walk(schema)


class CliClient:
    """Claude Code를 비대화형(`claude -p`)으로 불러 구조화된 답을 받는다.

    API 키 없이 Claude Code 로그인(구독)을 그대로 쓴다. 도구·MCP·스킬은 모두 끄고,
    프로젝트 설정이 섞이지 않도록 임시 폴더에서 실행한다.
    """

    def __init__(self, model: str = c.NEWS_MODEL, timeout: int = 600, retries: int = 1):
        self.exe = shutil.which("claude") or "claude"
        self.model, self.timeout, self.retries = model, timeout, retries

    def _once(self, system: str, user: str, model_cls, effort: str) -> tuple[BaseModel, dict]:
        cmd = [self.exe, "-p", "--output-format", "json",
               "--json-schema", json.dumps(_inline_refs(model_cls.model_json_schema()), ensure_ascii=False),
               "--system-prompt", system, "--tools", "", "--strict-mcp-config", "--disable-slash-commands",
               "--no-session-persistence", "--model", self.model, "--effort", effort]
        try:
            r = subprocess.run(cmd, input=user.encode("utf-8"), capture_output=True,
                               cwd=tempfile.gettempdir(), timeout=self.timeout)
        except subprocess.TimeoutExpired as e:
            raise RuntimeError(f"Claude Code 응답 시간 초과 ({self.timeout}초)") from e
        try:
            d = json.loads(r.stdout.decode("utf-8"))
        except ValueError as e:
            err = r.stderr.decode("utf-8", "replace").strip()[:200]
            raise RuntimeError(f"Claude Code 출력을 읽지 못했습니다 (종료 코드 {r.returncode}) {err}") from e
        if d.get("is_error") or d.get("subtype") != "success":
            raise RuntimeError(f"Claude Code 오류: {str(d.get('result') or d.get('subtype'))[:200]}")
        if d.get("structured_output") is None:
            raise RuntimeError("구조화된 답이 없습니다")
        try:
            parsed = model_cls.model_validate(d["structured_output"])
        except ValidationError as e:
            raise RuntimeError(f"답이 형식에 맞지 않습니다: {e.error_count()}개 오류") from e
        u = d.get("usage", {})
        return parsed, {"model": next(iter(d.get("modelUsage", {})), self.model),
                        "input_tokens": u.get("input_tokens", 0) + u.get("cache_creation_input_tokens", 0)
                        + u.get("cache_read_input_tokens", 0),
                        "output_tokens": u.get("output_tokens", 0)}

    def parse(self, *, system: str, user: str, model_cls, effort: str) -> tuple[BaseModel, dict]:
        last = None
        for _ in range(self.retries + 1):
            try:
                return self._once(system, user, model_cls, effort)
            except RuntimeError as e:
                last = e
        raise last
