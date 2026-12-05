"""폴더 규칙과 절대 규칙을 코드로 지킨다."""

import ast
from pathlib import Path

import yaml

APP = Path(__file__).resolve().parents[2]
ROOT = APP.parents[1]
MODULES = ("rates", "news", "portfolio")


def _imports(path: Path) -> set[str]:
    names: set[str] = set()
    for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
        if isinstance(node, ast.Import):
            names.update(alias.name for alias in node.names)
        elif isinstance(node, ast.ImportFrom) and node.module:
            names.add(node.module)
    return names


def _py_files(folder: Path):
    return [p for p in folder.rglob("*.py") if "__pycache__" not in p.parts]


def test_modules_do_not_import_each_other():
    violations = []
    for module in MODULES:
        others = tuple(f"app.{m}" for m in MODULES if m != module)
        for path in _py_files(APP / module):
            for name in _imports(path):
                if any(name == o or name.startswith(o + ".") for o in others):
                    violations.append(f"{path.relative_to(APP)} -> {name}")
    assert not violations, "모듈끼리 직접 import 금지 (core 만 참조):\n" + "\n".join(violations)


def test_core_does_not_import_modules():
    violations = []
    for path in _py_files(APP / "core"):
        if "tests" in path.parts:
            continue
        for name in _imports(path):
            if any(name == f"app.{m}" or name.startswith(f"app.{m}.") for m in MODULES):
                violations.append(f"{path.relative_to(APP)} -> {name}")
    assert not violations, "\n".join(violations)


def test_no_anthropic_sdk_anywhere():
    for path in _py_files(APP):
        assert not any(n.split(".")[0] == "anthropic" for n in _imports(path)), path
    assert "anthropic" not in (ROOT / "pyproject.toml").read_text(encoding="utf-8").lower()


def test_each_module_has_required_files():
    for module in MODULES:
        for name in ("router.py", "service.py", "models.py", "tests"):
            assert (APP / module / name).exists(), f"{module}/{name}"


def test_each_module_exposes_a_service_class():
    """모듈 로직의 창구는 ModuleService 를 상속한 클래스다 (CLAUDE.md 코딩 규칙)."""
    import importlib

    from app.core.module import ModuleService

    for module in MODULES:
        service_module = importlib.import_module(f"app.{module}.service")
        classes = [
            obj
            for obj in vars(service_module).values()
            if isinstance(obj, type) and issubclass(obj, ModuleService) and obj is not ModuleService
        ]
        assert len(classes) == 1, f"{module}/service.py 에 서비스 클래스가 하나 있어야 합니다"
        assert classes[0].name == module


def test_routers_hold_no_logic():
    """router.py 는 서비스에 넘기기만 한다: 외부 호출이나 DB 를 직접 다루지 않는다."""
    banned = ("httpx", "requests", "sqlalchemy", "subprocess", "app.core.db", "app.core.llm")
    for module in MODULES:
        names = _imports(APP / module / "router.py")
        bad = [n for n in names if any(n == b or n.startswith(b + ".") for b in banned)]
        assert not bad, f"{module}/router.py -> {bad}"


def test_example_configs_are_valid_yaml():
    for name in ("bloggers",):
        path = ROOT / "config" / f"{name}.example.yaml"
        assert isinstance(yaml.safe_load(path.read_text(encoding="utf-8")), dict), path


def test_env_example_has_no_order_or_api_billing_keys():
    text = (ROOT / ".env.example").read_text(encoding="utf-8")
    lines = [line.strip() for line in text.splitlines() if not line.strip().startswith("#")]
    assert not any(line.startswith(("KIS_", "TRADING_MODE", "LIVE_")) for line in lines)
    assert not any(line.startswith("ANTHROPIC_API_KEY") for line in lines)
