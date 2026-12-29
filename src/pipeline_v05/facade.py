"""The 0.5 pipeline's face: :class:`PipelineV05`, the only thing a server calls.

Every call takes the request's files in memory — the pack, the job, the
settings (see :mod:`.pack`) — and hands its outputs to a :class:`Sink` as they
are ready. Nothing here knows HTTP, sessions or where a client keeps its files.

Log lines and model-call costs flow through the active
:class:`~common.observability.Run`, which the caller sets up. Every expected
failure leaves as a :class:`PipelineError` with a ``kind``.
"""

from __future__ import annotations

import json
import os
import shutil
from pathlib import Path
from typing import Any, Dict, Mapping

from common.cv_renderer import DEFAULT_LATEX_TIMEOUT, CVRenderer
from common.errors import LatexCompileError, LatexTimeoutError, MissingPartError, provider_errors
from common.files import Files, extra_bodies, jd_text, json_file, text_file
from common.models import ModelSelector, build_selector
from common.pipeline import Pipeline
from common.sink import Output, Sink

from . import pack as packs
from .bundle import default_bundle, resources_dir
from .cv_generator import CVGenerator

#: The model roles of ``resources/v05/models.toml``, tables ``[models.v05_<role>]``.
ROLES = ("cv", "review", "highlight")


def _json(data: Any) -> str:
    return json.dumps(data, indent=2, ensure_ascii=False)


class PipelineV05(Pipeline):
    """The models, the shipped defaults and the LaTeX timeout, built once and
    shared by every request — none of it is personal."""

    def __init__(self, *, llm: ModelSelector, latex_timeout: float = DEFAULT_LATEX_TIMEOUT) -> None:
        self.llm = llm
        self.bundle = default_bundle()
        self.latex_timeout = latex_timeout

    @classmethod
    def build(cls) -> "PipelineV05":
        """``models.toml`` and the environment, once at startup."""
        return cls(
            llm=build_selector(resources_dir() / "models.toml", "v05", ROLES),
            latex_timeout=float(os.getenv("ATS_LATEX_TIMEOUT") or DEFAULT_LATEX_TIMEOUT),
        )

    def info(self) -> Dict[str, Any]:
        """The model per role, and whether a pdflatex binary is available."""
        return {
            "models": {role: spec.model for role, spec in self.llm.specs.items()},
            "pdflatex": shutil.which("pdflatex") is not None,
        }

    def cv(self, pack: Files, job: Files, settings: Mapping, work_dir: Path, sink: Sink) -> str:
        """The CV for this job: ``cv.json`` in the job is rendered, else
        ``cv.tex`` is compiled, else the CV is written from ``job_description.txt``.
        Returns one line about the run."""
        action = packs.job_action(job)
        if action != "generate":
            return self._render(pack, job, work_dir, sink, action)

        bundle = self.bundle.with_overrides(**packs.bundle_overrides(pack))
        jd = jd_text(job)
        generator = CVGenerator(
            llm=self.llm.with_extra_body(extra_bodies(settings, ROLES)),
            bundle=bundle,
            candidate=packs.candidate(pack),
            inputs=packs.prompt_inputs(bundle.sys_prompt_cv, pack, job),
            work_dir=work_dir,
            latex_timeout=self.latex_timeout,
            page_limit=packs.page_limit(settings),
            progress=sink.status,
        )
        try:
            with provider_errors():
                document, tex, pdf, summary = generator.generate(jd)
        except (LatexCompileError, LatexTimeoutError):
            # The model's work is paid for: a CV that does not compile is
            # still delivered as data, to be fixed and rendered again.
            sink.store(Output("CV", "step", packs.DOCUMENT_FILE, _json(generator.document)))
            raise
        sink.store(Output("CV", "step", packs.DOCUMENT_FILE, _json(document)))
        sink.store(Output("CV", "step", packs.TEX_FILE, tex))
        sink.store(Output("CV", "cv", "cv.pdf", pdf))
        return summary

    def render(self, pack: Files, job: Files, work_dir: Path, sink: Sink) -> None:
        """``cv.json`` rendered, or ``cv.tex`` compiled, for nothing."""
        action = packs.job_action(job)
        if action == "generate":
            raise MissingPartError(
                f"send '{packs.DOCUMENT_FILE}' (CV data as JSON) or '{packs.TEX_FILE}' (LaTeX source)"
            )
        self._render(pack, job, work_dir, sink, action)

    def _render(self, pack: Files, job: Files, work_dir: Path, sink: Sink, action: str) -> str:
        bundle = self.bundle.with_overrides(**packs.bundle_overrides(pack))
        renderer = CVRenderer(
            template_source=bundle.template_source,
            assets=bundle.assets,
            work_dir=work_dir,
            latex_timeout=self.latex_timeout,
        )
        if action == "render_document":
            result = renderer.render_document(json_file(job, packs.DOCUMENT_FILE, required=True))
            sink.store(Output("CV", "step", packs.TEX_FILE, result.tex))
        else:
            result = renderer.compile_tex(text_file(job, packs.TEX_FILE, required=True))
        sink.store(Output("CV", "cv", "cv.pdf", result.pdf))
        return f"rendered, {result.pages} page(s)"


__all__ = ["PipelineV05", "ROLES"]
