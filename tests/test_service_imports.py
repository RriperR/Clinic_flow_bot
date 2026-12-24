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
