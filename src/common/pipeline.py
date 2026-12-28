"""What a server asks of a CV pipeline: write a CV, render one.

A pipeline is one way to write a CV. Everything else a server does — whether
a text is a job posting, its analysis, the cover letter — is the same whatever
the pipeline, and lives in :mod:`shared`.
"""

from __future__ import annotations

from abc import ABC, abstractmethod
from pathlib import Path
from typing import Any, Dict, Mapping

from .files import Files
from .sink import Sink


class Pipeline(ABC):
    """One way to write a CV: built once at startup and shared by every request, so nothing in it is personal.

    Every call takes the request's files in memory: the ``pack`` (every file of
    a client's server folder) and the ``job`` (the posting and what an earlier
    run stored). Every expected failure leaves as a
    :class:`~common.errors.PipelineError`.
    """

    @classmethod
    @abstractmethod
    def build(cls) -> "Pipeline":
        """Its ``models.toml`` and the environment, read once at startup."""

    @abstractmethod
    def info(self) -> Dict[str, Any]:
        """``models``, the model per role, and ``pdflatex``, whether the binary is available."""

    @abstractmethod
    def cv(self, pack: Files, job: Files, settings: Mapping[str, Any], work_dir: Path, sink: Sink) -> str:
        """The CV for this job: ``cv.json`` in the job is rendered, else ``cv.tex`` is compiled, else
        the CV is written from ``job_description.txt``. Its outputs go to ``sink`` as they are ready;
        nothing is written outside ``work_dir``. Returns one line about the run."""

    @abstractmethod
    def render(self, pack: Files, job: Files, work_dir: Path, sink: Sink) -> None:
        """The job's ``cv.json`` rendered with this pipeline's template, or its ``cv.tex`` compiled:
        no model call."""


__all__ = ["Pipeline"]
