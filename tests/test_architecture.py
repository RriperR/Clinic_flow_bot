"""Keep framework adapters out of business rules, even inside deferred imports."""

import ast
from importlib.util import resolve_name
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]


def dependencies(path):
    package = ".".join(path.relative_to(ROOT).parent.parts)
    for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
        if isinstance(node, ast.Import):
            yield from (alias.name for alias in node.names)
        elif isinstance(node, ast.ImportFrom):
            module = resolve_name("." * node.level + (node.module or ""), package)
            for alias in node.names:
                yield f"{module}.{alias.name}"


@pytest.mark.parametrize("layer", ["domain", "application"])
def test_core_does_not_depend_on_adapters(layer):
    allowed = {"app.domain", "app.text_utils"}
    if layer == "application":
        allowed.add("app.application")
    violations = []
    for path in (ROOT / "app" / layer).rglob("*.py"):
        for module in dependencies(path):
            if module.split(".")[0] in {
                "aiogram",
                "fastapi",
                "sqlalchemy",
                "asyncpg",
                "gspread",
                "httpx",
                "boto3",
                "webauthn",
                "pydantic",
                "apscheduler",
                "starlette",
                "aiohttp",
            } or (module.startswith("app.") and ".".join(module.split(".")[:2]) not in allowed):
                violations.append((path.relative_to(ROOT), module))
    assert not violations


def test_entry_points_delegate_sql_and_persistence_knows_no_transport():
    app = ROOT / "app"
    presentation = [
        *app.glob("web*.py"),
        app / "staff.py",
        *(app / "presentation").rglob("*.py"),
        *(app / "handlers").rglob("*.py"),
    ]
    for path in presentation:
        for module in dependencies(path):
            assert module.split(".")[0] not in {"sqlalchemy", "asyncpg", "sqlite3"}, (path, module)
    for path in (app / "infrastructure").rglob("*.py"):
        for module in dependencies(path):
            assert module.split(".")[0] not in {"fastapi", "starlette"}, (path, module)
            assert not module.startswith(("app.web", "app.staff", "app.handlers", "app.presentation")), (path, module)
