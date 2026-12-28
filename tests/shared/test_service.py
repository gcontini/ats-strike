"""The shared calls' face, over a real ModelSelector with a fake transport."""

from __future__ import annotations

import json

import httpx
import pytest

from common.errors import PipelineError
from shared import SharedService

from pipeline_helpers import EXAMPLE_CANDIDATE

LETTER = " ".join(["word"] * 200)
ANALYSIS = {
    "match_percentage": 82,
    "match_rationale": "Strong overlap.",
    "job_title": "Head of IT",
    "work_location": "Milan, Italy",
    "work_mode": "hybrid",
    "jd_language": "eng",
    "experience": "sen",
    "expected_salary": None,
    "max_salary": -1,
    "salary_match": None,
    "hard_skills": ["AWS"],
    "soft_skills": ["Communication"],
    "company_name": "Acme Corp",
    "posting_url": None,
    "gaps": "No SAP.",
    "pers_preferences": "Hybrid is fine.",
    "pers_preference_score": 1.5,
    "should_apply": "YES",
    "should_apply_reason": "Strong match.",
}


@pytest.fixture(scope="module")
def example_pack() -> dict:
    """The example candidate's folder, as a client packs it."""
    return {path.name: path.read_bytes() for path in EXAMPLE_CANDIDATE.iterdir()}


@pytest.fixture
def service(fake_llm) -> SharedService:
    return SharedService(llm=fake_llm)


def test_detect_is_the_model_call(service, fake_llm):
    fake_llm["detect"].replies = ["YES"]
    assert service.detect("too short for the static check, but it is not asked") is True
    assert len(fake_llm["detect"].calls) == 1


def test_an_analysis_comes_back_as_a_plain_object(service, fake_llm, example_pack):
    fake_llm["analysis"].replies = [json.dumps(ANALYSIS)]
    analysis = service.analyze(example_pack, {"job_description.txt": b"SENTINEL"}, {})

    assert analysis == ANALYSIS
    prompt = fake_llm["analysis"].last_prompt
    assert "SENTINEL" in prompt
    assert example_pack["candidate_preferences.md"].decode()[:40] in prompt


def test_an_analysis_takes_its_prompt_and_its_extra_body_from_the_request(service, fake_llm, example_pack):
    fake_llm["analysis"].replies = [json.dumps(ANALYSIS)]
    pack = {**example_pack, "sys_prompt_analysis.txt": b"SCORE IT STRICTLY"}
    settings = {"extra_body": {"analysis": {"top_p": 0.5}, "cv": {"top_p": 0.9}}}
    service.analyze(pack, {"job_description.txt": b"a jd"}, settings)

    sent = fake_llm["analysis"].calls[-1]
    assert sent["messages"][0]["content"].startswith("SCORE IT STRICTLY")
    assert sent["top_p"] == 0.5


def test_an_analysis_needs_the_preferences(service, example_pack):
    pack = {k: v for k, v in example_pack.items() if k != "candidate_preferences.md"}
    with pytest.raises(PipelineError) as failure:
        service.analyze(pack, {"job_description.txt": b"a jd"}, {})
    assert failure.value.kind == "missing_part"


def test_a_letter_draws_on_the_analysis_and_the_pack_prompt(service, fake_llm, example_pack):
    fake_llm["letter"].replies = [LETTER]
    pack = {**example_pack, "sys_prompt_letter.txt": b"WRITE IT SHORT"}
    job = {"job_description.txt": b"a jd", "analysis.json": json.dumps(ANALYSIS).encode()}

    assert service.letter(pack, job, {}) == LETTER
    sent = fake_llm["letter"].calls[0]
    assert sent["messages"][0]["content"] == "WRITE IT SHORT"
    assert "Acme Corp" in fake_llm["letter"].last_prompt


def test_the_shipped_letter_prompt_is_used_when_the_pack_has_none(service, fake_llm, example_pack):
    fake_llm["letter"].replies = [LETTER]
    service.letter(example_pack, {"job_description.txt": b"a jd"}, {})
    assert fake_llm["letter"].calls[0]["messages"][0]["content"] == service.letter_prompt


@pytest.mark.parametrize("missing", ["candidate_profile.json", "candidate_data.json"])
def test_a_letter_needs_the_profile_and_the_data(service, example_pack, missing):
    pack = {k: v for k, v in example_pack.items() if k != missing}
    with pytest.raises(PipelineError, match=missing) as failure:
        service.letter(pack, {"job_description.txt": b"a jd"}, {})
    assert failure.value.kind == "missing_part"


@pytest.mark.parametrize(
    "error, kind",
    [
        (httpx.ConnectError("http://provider.invalid is down"), "provider_unreachable"),
        (httpx.ReadTimeout("http://provider.invalid is slow"), "provider_timeout"),
    ],
)
def test_a_provider_error_leaves_as_a_pipeline_error_without_its_body(service, fake_llm, error, kind):
    """LangChain raises its own subclasses: the message names the type, never the body."""
    fake_llm["detect"].error = error
    with pytest.raises(PipelineError) as failure:
        service.detect("Job posting. " * 120)
    assert failure.value.kind == kind
    assert str(failure.value).startswith("the model endpoint failed: ")
    assert "provider.invalid" not in str(failure.value)


def test_models_names_each_roles_model(service):
    assert service.models()["analysis"] == "fake-analysis"
