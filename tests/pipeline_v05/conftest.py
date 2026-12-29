"""Fixtures of the 0.5 pipeline's tests, on the common test double: ``tests/common/pipeline_helpers.py``."""

from __future__ import annotations

import json

import pytest
from pipeline_helpers import EXAMPLE_CANDIDATE, FakeLLM
from v05_helpers import sample_cv_data

from pipeline_v05.bundle import CandidateInputs, ResourceBundle, default_bundle
from pipeline_v05.facade import ROLES


@pytest.fixture(scope="session")
def bundle() -> ResourceBundle:
    """The pipeline's own shipped defaults."""
    return default_bundle()


@pytest.fixture(scope="session")
def candidate_data() -> dict:
    """The example candidate's contact details: what the template prints."""
    return json.loads((EXAMPLE_CANDIDATE / "candidate_data.json").read_text())


@pytest.fixture(scope="session")
def candidate(candidate_data) -> CandidateInputs:
    """The fictional example candidate's set, as a client would post it."""
    return CandidateInputs(
        profile=json.loads((EXAMPLE_CANDIDATE / "candidate_profile.json").read_text()), data=candidate_data
    )


@pytest.fixture
def sample_document(candidate_data) -> dict:
    """One flat namespace: what the model wrote, your own data over the top."""
    return {**sample_cv_data().model_dump(), **candidate_data}


@pytest.fixture
def fake_llm() -> FakeLLM:
    """Every role, fake. Set ``fake_llm[role].replies`` per test."""
    return FakeLLM(roles=ROLES)
