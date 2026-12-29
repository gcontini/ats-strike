"""The shared calls' tests use the common test double: ``tests/common/pipeline_helpers.py``."""

from __future__ import annotations

import pytest
from pipeline_helpers import FakeLLM


@pytest.fixture
def fake_llm() -> FakeLLM:
    """Every role, fake. Set ``fake_llm[role].replies`` per test."""
    return FakeLLM()
