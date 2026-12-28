"""The 1.x pipeline's face: :class:`PipelineV1`, the only thing a server calls.

Every call takes the request's files in memory — the pack, the job, the
settings (see :mod:`.pack`) — and hands its outputs to a
:class:`Sink` as they are ready. Nothing here knows HTTP, sessions or where a
client keeps its files.

Log lines and model-call costs flow through the active
:class:`~common.observability.Run`, which the caller sets up. Every
expected failure leaves as a :class:`PipelineError` with a ``kind``: a model
endpoint's error becomes ``provider_timeout``, ``provider_unreachable`` or
``provider_error`` — its body never travels, it can carry the endpoint and the
key — and a pack problem ``missing_part`` or ``bad_part``.
"""

from __future__ import annotations

import json
import os
import shutil
from pathlib import Path
from typing import Any, Dict, Mapping

from common.cv_renderer import DEFAULT_LATEX_TIMEOUT, CVRenderer
from common.errors import MissingPartError, provider_errors
from common.files import Files, extra_bodies, jd_text
from common.models import ModelSelector, build_selector
from common.pipeline import Pipeline
from common.sink import Output, Sink

from . import pack as packs
from .bundle import ResourceBundle, default_bundle
from .cv_generator import CVGenerator
from .defaults import DEFAULTS

#: The jobs v1 has a model for, in the order a run uses them: the six steps of
#: a CV; the writing step has two roles, ``cv`` for the body and ``duties`` for
#: the experiences.
MODEL_ROLES = (
    "jd_evaluation",
    "profile_scoring",
    "format_selection",
    "cv",
    "duties",
    "validation",
    "highlight",
)


def _json(data: Any) -> str:
    return json.dumps(data, indent=2, ensure_ascii=False)


class PipelineV1(Pipeline):
    """The models, the shipped defaults and the limits, built once and shared
    by every request — none of it is personal."""

    def __init__(
        self,
        *,
        llm: ModelSelector,
        bundle: ResourceBundle,
        latex_timeout: float = DEFAULT_LATEX_TIMEOUT,
    ) -> None:
        self.llm = llm
        self.bundle = bundle
        self.latex_timeout = latex_timeout

    @classmethod
    def build(cls) -> "PipelineV1":
        """``models.toml`` and the environment, once at startup."""
        return cls(
            llm=build_selector(DEFAULTS.path("models.toml"), "v1", MODEL_ROLES),
            bundle=default_bundle(),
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
        candidate = packs.candidate(pack)
        jd = jd_text(job)
        pages = packs.page_limit(settings)
        llm = self.llm.with_extra_body(extra_bodies(settings, MODEL_ROLES))

        def artifact(name: str, data: Any) -> None:
            sink.store(Output("CV", "step", f"steps/{name}.json", _json(data)))

        with provider_errors():
            document, tex, pdf, summary = CVGenerator(
                llm=llm,
                bundle=bundle,
                candidate=candidate,
                work_dir=work_dir,
                latex_timeout=self.latex_timeout,
                page_limit=pages,
                progress=sink.status,
                artifact=artifact,
            ).generate(jd)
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
            template_name=bundle.template_name,
            assets=bundle.assets,
            work_dir=work_dir,
            latex_timeout=self.latex_timeout,
        )
        if action == "render_document":
            result = renderer.render_document(packs.job_document(job))
            sink.store(Output("CV", "step", packs.TEX_FILE, result.tex))
        else:
            result = renderer.compile_tex(packs.job_tex(job))
        sink.store(Output("CV", "cv", "cv.pdf", result.pdf))
        return f"rendered, {result.pages} page(s)"


__all__ = ["PipelineV1", "MODEL_ROLES"]
