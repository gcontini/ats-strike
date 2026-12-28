"""The shared calls' tests use v1's test double: :class:`FakeLLM`, a real
``ModelSelector`` over a fake transport, from ``tests/pipeline_v1/pipeline_helpers.py``."""

from __future__ import annotations

import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "pipeline_v1"))

from pipeline_helpers import FakeLLM  # noqa: E402


@pytest.fixture
def fake_llm() -> FakeLLM:
    """Every role, fake. Set ``fake_llm[role].replies`` per test."""
    return FakeLLM()
