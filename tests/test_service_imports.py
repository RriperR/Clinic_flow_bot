"""Check each entry point in a fresh interpreter, independent of pytest collection."""

import subprocess  # noqa: S404 - import checks require a fresh interpreter
import sys

import pytest


@pytest.mark.parametrize(
    ("entrypoint", "unneeded"),
    [
        ("app.application.shifts.booking", {"sqlalchemy", "fastapi", "aiogram", "app.infrastructure"}),
        ("app.scheduler", {"aiogram", "fastapi", "uvicorn"}),
        ("app.web", {"aiogram", "apscheduler", "gspread"}),
        ("app.bot", {"fastapi", "uvicorn", "apscheduler"}),
        ("app.operations", {"aiogram", "fastapi", "gspread", "apscheduler"}),
    ],
)
def test_service_imports(entrypoint, unneeded):
    script = """
import importlib, sys
importlib.import_module(sys.argv[1])
print(*sorted(set(sys.argv[2:]).intersection(sys.modules)))
"""
    result = subprocess.run(  # noqa: S603 - fixed entry points and local Python interpreter
        [sys.executable, "-c", script, entrypoint, *sorted(unneeded)],
        capture_output=True,
        text=True,
        timeout=30,
        check=True,
    )
    assert not result.stdout.strip(), f"{entrypoint} loaded {result.stdout.strip()}"


def test_business_modules_load_without_adapters():
    script = """
import importlib, sys
from pathlib import Path
import app

root = Path(app.__file__).parent
for layer in ("domain", "application"):
    for path in (root / layer).rglob("*.py"):
        module = ".".join(path.relative_to(root.parent).with_suffix("").parts)
        importlib.import_module(module.removesuffix(".__init__"))
forbidden = {"sqlalchemy", "fastapi", "aiogram", "app.infrastructure", "app.logger", "app.config",
             "gspread", "webauthn", "boto3", "apscheduler", "httpx", "pydantic"}
print(*sorted(forbidden.intersection(sys.modules)))
"""
    result = subprocess.run(  # noqa: S603 - fixed imports in a clean Python interpreter
        [sys.executable, "-c", script],
        capture_output=True,
        text=True,
        timeout=30,
        check=True,
    )
    assert not result.stdout.strip(), result.stdout
