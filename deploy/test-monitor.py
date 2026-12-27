"""Offline external monitoring checks. Never contact Telegram."""
import runpy
from pathlib import Path

monitor = runpy.run_path(str(Path(__file__).with_name("edge-monitor.py")))
transition = monitor["transition"]
old, text = transition({}, {"site"})
assert not text
old, text = transition(old, set())
assert not text
old, text = transition(old, {"site"})
assert not text
old, text = transition(old, {"site"})
assert "London" in text
old, text = transition(old, {"site"})
assert not text
old, text = transition(old, set())
assert not text
old, text = transition(old, set())
assert "восстановлена" in text
