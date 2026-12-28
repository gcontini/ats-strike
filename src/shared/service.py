"""The calls no pipeline owns: is this a job posting, its analysis, its cover letter.

As a pipeline's, every call takes the request's files in memory — the pack,
the job, the settings — and knows nothing of HTTP or of where a client keeps
its files. Log lines and model-call costs flow through the active
:class:`~common.observability.Run`, which the caller sets up, and every
expected failure leaves as a :class:`~common.errors.PipelineError` with a
``kind``.
"""

from __future__ import annotations

from typing import Any, Dict, Mapping

from common.errors import provider_errors
from common.files import Files, extra_bodies, jd_text, json_file, text_file
from common.models import ModelSelector, build_selector

from .defaults import DEFAULTS
from .jd_validator import JDValidator
from .letter_generator import LetterGenerator

#: The model roles of ``resources/shared/models.toml``, tables ``[models.shared_<role>]``.
MODEL_ROLES = ("detect", "analysis", "letter")

PROFILE_FILE = "candidate_profile.json"
DATA_FILE = "candidate_data.json"
PREFERENCES_FILE = "candidate_preferences.md"
#: Each prompt's file: shipped under this name, replaced by the pack's file of the same name.
ANALYSIS_PROMPT_FILE = "sys_prompt_analysis.txt"
LETTER_PROMPT_FILE = "sys_prompt_letter.txt"
#: The posting's analysis, in the job of an analysed posting.
JOB_ANALYSIS_FILE = "analysis.json"


class SharedService:
    """The models and the shipped prompts, built once and shared by every
    request — none of it is personal."""

    def __init__(self, *, llm: ModelSelector) -> None:
        self.llm = llm
        self.letter_prompt = DEFAULTS.text(LETTER_PROMPT_FILE)

    @classmethod
    def build(cls) -> "SharedService":
        """``models.toml`` and the environment, once at startup."""
        return cls(llm=build_selector(DEFAULTS.path("models.toml"), "shared", MODEL_ROLES))

    def models(self) -> Dict[str, str]:
        """The model per role."""
        return {role: spec.model for role, spec in self.llm.specs.items()}

    def detect(self, jd: str) -> bool:
        """Is this text a job posting? The model call only."""
        with provider_errors():
            return JDValidator(self.llm).detect(jd).is_job_description

    def analyze(self, pack: Files, job: Files, settings: Mapping[str, Any]) -> Dict[str, Any]:
        """The posting scored against the profile, its facts extracted."""
        profile = json_file(pack, PROFILE_FILE, required=True)
        preferences = text_file(pack, PREFERENCES_FILE, required=True)
        prompt = text_file(pack, ANALYSIS_PROMPT_FILE)
        jd = jd_text(job)
        llm = self.llm.with_extra_body(extra_bodies(settings, ("analysis",)))
        with provider_errors():
            return JDValidator(llm).analyze(jd, profile, preferences, prompt).model_dump(mode="json")

    def letter(self, pack: Files, job: Files, settings: Mapping[str, Any]) -> str:
        """The cover letter, plain text."""
        profile = json_file(pack, PROFILE_FILE, required=True)
        data = json_file(pack, DATA_FILE, required=True)
        prompt = text_file(pack, LETTER_PROMPT_FILE)
        jd = jd_text(job)
        analysis = json_file(job, JOB_ANALYSIS_FILE)
        llm = self.llm.with_extra_body(extra_bodies(settings, ("letter",)))
        with provider_errors():
            return LetterGenerator(llm, system_prompt=self.letter_prompt if prompt is None else prompt).generate(
                jd, profile=profile, candidate_data=data, analysis=analysis
            )


__all__ = ["SharedService", "MODEL_ROLES"]
