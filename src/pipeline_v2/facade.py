"""Pipeline 2.0's face: the only thing a server calls.

As v1's: every call takes the request's files in memory — the **pack** (every file of a client's
server folder), the **job** (the posting and what an earlier run stored) and the **settings** — and
hands its outputs to a :class:`Sink` as they are ready. Nothing here knows HTTP, sessions or where
a client keeps its files. Log lines and model-call costs flow through the active
:class:`~common.observability.Run`, which the caller sets up.

**The store** is the pack's ``cache/``: ``items.json`` (Profile breakdown), ``tree.json`` (Skill
tree) and ``pool.json`` (Bullet writing, then Bullet review). Each file missing is built, in that
order, and stored at once as a ``CACHE`` item; the client keeps it in the server folder's
``cache/`` and sends it back with every request. The Skill tree puts the leaves on the items, so
an ``items.json`` built in a run builds the tree in that run too, and ``items.json`` is stored again.
There is no hashing: after a profile change, the user deletes ``cache/``. Every load puts each
ladder bullet on the rung its text fills; when one moves, ``pool.json`` is stored again.

The store takes about 26 minutes, so the first job of a profile is that much longer.

**The CV:** Job reading, Content choice, Polish, Highlight, Page layout. It stores ``cv.pdf``,
``cv.json`` (the document) and ``cv.tex``, and the job's steps under ``steps/``: the allocation,
the plan and the varnish, each as ``.json``.

**Prompts:** A pack's ``sys_prompt_<name>.txt`` replaces that shipped prompt for the request. The
prompts for cached steps (Profile breakdown: ``items``, Skill tree: ``tree_shape``, ``tree_attach``,
Bullet writing/review: ``pool_experience``, ``pool_ladder``, ``pool_profile``, ``pool_rules``,
``pool_review``) only apply once their cache file is deleted; per-job prompts (``allocate``,
``varnish_compose``, ``varnish_headline``, ``varnish_terms``, ``highlight``) apply on the next CV. A pack's
``resume.tex.jinja`` replaces the shipped template the same way, in a CV and in a render.

Every expected failure leaves as a :class:`PipelineError` with a ``kind``, as v1's do.
"""

from __future__ import annotations

import importlib.resources
import json
import logging
import os
import shutil
import time
from dataclasses import replace
from datetime import date
from pathlib import Path, PurePosixPath
from typing import Any, Dict, List, Mapping, Optional, Type, TypeVar

from pydantic import BaseModel, ValidationError

from common.cv_renderer import DEFAULT_LATEX_TIMEOUT, CVRenderer
from common.errors import BadPartError, MissingPartError, provider_errors
from common.files import Files, json_file, text_file
from common.highlight import Highlighter
from common.models import ModelSelector, Usage, build_selector
from common.observability import stage
from common.outputs import Output, Sink

from .allocate import Allocator
from .document import document
from .highlight import inputs, marks
from .items import ItemCompiler, cost
from .pool import PoolWriter
from .pool_review import PoolReviewer
from .pool_store import Pool, pool_dump, settle_pool
from .render import render
from .select import context, recency, select
from .store import Items
from .tree import TreeBuilder
from .tree_store import Market, Tree, tree_dump, with_profile
from .varnish import Varnisher

#: The model roles of ``resources/v2/models.toml``, tables ``[models.v2_<role>]``.
ROLES = ("compile", "review", "allocate", "varnish", "headline", "highlight")
#: The role of the highlight call.
HIGHLIGHT = "highlight"

PROFILE_FILE = "candidate_profile.json"
DATA_FILE = "candidate_data.json"
CACHE = "cache/"
STORE_FILES = ("items.json", "tree.json", "pool.json")
JD_FILE = "job_description.txt"
DOCUMENT_FILE = "cv.json"
TEX_FILE = "cv.tex"
TEMPLATE_FILE = "resume.tex.jinja"
IMAGE_SUFFIXES = (".png", ".jpg", ".jpeg")

M = TypeVar("M", bound=BaseModel)

logger = logging.getLogger("pipeline_v2.facade")


def resources_dir() -> Path:
    """The ``resources/`` folder inside the installed package.

    ``importlib.resources`` in full: importing the subpackage binds the name ``resources`` here.
    """
    return Path(str(importlib.resources.files("pipeline_v2.resources")))


# --- the request's files --------------------------------------------------------------------
def cached(pack: Files, name: str, shape: Type[M]) -> Optional[M]:
    """``cache/<name>`` of the pack, read as ``shape``; ``None`` when the pack has none."""
    text = text_file(pack, CACHE + name)
    if text is None:
        return None
    try:
        return shape.model_validate_json(text)
    except ValidationError as exc:
        raise BadPartError(f"file '{CACHE}{name}' does not match the store's shape: {exc.errors()[0]['msg']}") from exc


def images(pack: Files) -> Dict[str, bytes]:
    """The pack's top-level images: what the template includes."""
    return {
        name: blob for name, blob in pack.items() if "/" not in name and PurePosixPath(name).suffix in IMAGE_SUFFIXES
    }


def prompts(pack: Files, shipped: Mapping[str, str]) -> Dict[str, str]:
    """The shipped prompts, each replaced by the pack's top-level ``sys_prompt_<name>.txt`` when
    it sends one. A file of no shipped prompt's name is ignored. Text is UTF-8 with a BOM stripped;
    a file that is not UTF-8 raises ``BadPartError``. Absent files keep their shipped prompts."""
    result = dict(shipped)
    for name in shipped:
        override = text_file(pack, f"sys_prompt_{name}.txt")
        if override is not None:
            result[name] = override
    return result


def template(pack: Files, shipped: str) -> str:
    """The pack's top-level ``resume.tex.jinja`` when it sends one, else the shipped template."""
    override = text_file(pack, TEMPLATE_FILE)
    return shipped if override is None else override


def jd_text(job: Files) -> str:
    """The posting, decoded; an undecodable byte becomes U+FFFD."""
    blob = job.get(JD_FILE)
    if blob is None:
        raise MissingPartError(f"file '{JD_FILE}' is required")
    return blob.decode("utf-8", errors="replace")


def job_action(job: Files) -> str:
    """What a CV request does with this job, in the protocol's order: the document wins over the
    tex, and either wins over writing."""
    if DOCUMENT_FILE in job:
        return "render_document"
    if TEX_FILE in job:
        return "render_tex"
    return "generate"


def _dump(model: BaseModel) -> str:
    return model.model_dump_json(indent=1) + "\n"


class _Job:
    """One CV job's reporting: each step's status and each step's cost."""

    def __init__(self, sink: Sink) -> None:
        self.sink = sink
        self.started = time.monotonic()
        self.usage: List[Usage] = []
        self.last = ""
        self._mark = self.started

    def start(self, step: str) -> None:
        """Report ``step``."""
        self.sink.status(step, self.last)
        self._mark = time.monotonic()

    def done(self, step: str, usage: Optional[Usage] = None, what: str = "") -> None:
        """One line about the step that just finished: what it made and what it cost."""
        usage = usage or Usage()
        self.usage.append(usage)
        seconds = time.monotonic() - self._mark
        self.last = f"{step}: {cost(replace(usage, seconds=seconds))}" + (f"; {what}" if what else "")
        logger.info("  %s", self.last)

    def summary(self, pages: int) -> str:
        total = {f: sum(getattr(u, f) for u in self.usage) for f in ("calls", "input_tokens", "thinking_tokens")}
        tokens = total["input_tokens"] + total["thinking_tokens"] + sum(u.output_tokens for u in self.usage)
        return (
            f"done, {total['calls']} model calls, tokens used={tokens}, thinking={total['thinking_tokens']}, "
            f"elapsed={time.monotonic() - self.started:.1f}s, {pages} page(s)"
        )


# --- the pipeline ---------------------------------------------------------------------------
class Pipeline:
    """The models, the shipped prompts, template and market, and the limits: built once and
    shared by every request — none of it is personal."""

    def __init__(
        self,
        *,
        llm: ModelSelector,
        latex_timeout: float = DEFAULT_LATEX_TIMEOUT,
    ) -> None:
        self.llm = llm
        self.latex_timeout = latex_timeout
        folder = resources_dir()
        self.prompts = {p.stem.removeprefix("sys_prompt_"): p.read_text(encoding="utf-8") for p in folder.glob("*.txt")}
        self.template = (folder / TEMPLATE_FILE).read_text(encoding="utf-8")
        self.market = Market.model_validate_json((folder / "market.json").read_text(encoding="utf-8"))
        #: The blank signature, so the template compiles when the pack has no image of that name.
        self.assets = {p.name: p.read_bytes() for p in folder.glob("*.png")}

    @classmethod
    def build(cls) -> "Pipeline":
        """``models.toml`` and the environment, once at startup."""
        return cls(
            llm=build_selector(resources_dir() / "models.toml", "v2", ROLES),
            latex_timeout=float(os.getenv("ATS_LATEX_TIMEOUT") or DEFAULT_LATEX_TIMEOUT),
        )

    def info(self) -> Dict[str, Any]:
        """The model per role, and whether a pdflatex binary is available."""
        return {
            "models": {role: spec.model for role, spec in self.llm.specs.items()},
            "pdflatex": shutil.which("pdflatex") is not None,
        }

    def cv(self, pack: Files, job: Files, settings: Mapping, work_dir: Path, sink: Sink) -> str:
        """The CV for this job: ``cv.json`` in the job is rendered, else ``cv.tex`` is compiled,
        else the store is completed and the CV written from ``job_description.txt``. Returns one
        line about the run. The settings are not read."""
        action = job_action(job)
        if action != "generate":
            return self._render(pack, job, work_dir, sink, action)

        prompt = prompts(pack, self.prompts)
        profile = json_file(pack, PROFILE_FILE, required=True)
        data = json_file(pack, DATA_FILE, required=True)
        jd = jd_text(job)
        today = date.today()
        run = _Job(sink)
        items, tree, pool = (cached(pack, n, s) for n, s in zip(STORE_FILES, (Items, Tree, Pool), strict=True))
        if pool is not None:
            pool, moved = settle_pool(pool)
            if moved:
                sink.store(Output("CACHE", "step", "pool.json", pool_dump(pool)))
                logger.info("  pool.json: %d bullet(s) moved to the rung they fill; stored again", len(moved))

        def keep(name: str, text: str) -> None:
            sink.store(Output("CACHE", "step", name, text))

        def step(name: str, data: str) -> None:
            sink.store(Output("CV", "step", f"steps/{name}", data))

        with provider_errors():
            # --- the store
            items_built = items is None
            if items_built:
                run.start("Profile breakdown")
                with stage("Profile breakdown"):
                    compiler = ItemCompiler(llm=self.llm, system_prompt=prompt["items"])
                    items = compiler.compile(profile, today=today)
                    keep("items.json", _dump(items))
                    run.done("Profile breakdown", compiler.usage, f"{len(items.items)} items; stored items.json")
            if items_built or tree is None:
                run.start("Skill tree")
                with stage("Skill tree"):
                    market = with_profile(self.market, items, profile.get("skills") or [])
                    builder = TreeBuilder(
                        llm=self.llm, shape_prompt=prompt["tree_shape"], attach_prompt=prompt["tree_attach"]
                    )
                    tree, items = builder.build(
                        items,
                        market,
                        skills=profile.get("skills") or [],
                        certifications=[c["name"] for c in profile.get("certifications") or []],
                        languages=data.get("languages") or "",
                    )
                    keep("tree.json", tree_dump(tree))
                    keep("items.json", _dump(items))
                    run.done("Skill tree", builder.usage, f"{len(tree.nodes)} nodes; stored tree.json and items.json")
            if pool is None:
                run.start("Bullet writing")
                with stage("Bullet writing"):
                    writer = PoolWriter(
                        llm=self.llm,
                        experience_prompt=prompt["pool_experience"],
                        ladder_prompt=prompt["pool_ladder"],
                        profile_prompt=prompt["pool_profile"],
                        rules=prompt["pool_rules"],
                    )
                    written = writer.write(items, tree, profile, today=today)
                    run.done("Bullet writing", writer.usage, f"{len(written.experiences)} experience(s) written")
                # The time for the review was asked before the writing: the written pool is not dropped.
                run.start("Bullet review")
                with stage("Bullet review"):
                    reviewer = PoolReviewer(llm=self.llm, prompt=prompt["pool_review"])
                    pool, asked = reviewer.review(written, profile)
                    keep("pool.json", pool_dump(pool))
                    run.done("Bullet review", reviewer.usage, f"{asked} replacement(s) asked; stored pool.json")

            # --- the job
            run.start("Job reading")
            with stage("Job reading"):
                allocator = Allocator(llm=self.llm, prompt=prompt["allocate"])
                allocation = allocator.allocate(jd, tree, items)
                step("allocation.json", _dump(allocation))
                run.done("Job reading", allocator.usage, f"{len(allocation.requirements)} requirements")

            run.start("Content choice")
            with stage("Content choice"):
                weights = recency(profile["experiences"], today)
                ctx = context(items, tree, pool, allocation, profile["job_title"], weights)
                plan = select(ctx)
                step("plan.json", _dump(plan))
                forms = " ".join(f"e{x.experience}:{x.form[0]}{len(x.slots) or ''}" for x in plan.experiences)
                run.done("Content choice", what=f"{forms}, lines {plan.lines}/{plan.budget_lines}")

            run.start("Polish")
            with stage("Polish"):
                varnisher = Varnisher(
                    llm=self.llm,
                    compose_prompt=prompt["varnish_compose"],
                    headline_prompt=prompt["varnish_headline"],
                    terms_prompt=prompt["varnish_terms"],
                )
                composed, varnish = varnisher.varnish(plan, ctx, profile, pool, items, allocation, data)
                run.done(
                    "Polish",
                    varnisher.usage,
                    f"{len(varnish.edits)} edit(s), {len(varnish.applied)} term edit(s) applied",
                )

            run.start("Highlight")
            with stage("Highlight"):
                highlighted = Usage()
                title = profile["job_title"][0]
                sent = inputs(
                    document(composed, profile, pool, title, varnish), composed, varnish.picks, ctx, pool, items
                )
                found = marks(
                    sent[1],
                    Highlighter(self.llm, prompt["highlight"], HIGHLIGHT).highlight(*sent, usage=highlighted),
                )
                run.done("Highlight", highlighted, f"{len(found)} text(s) marked")

            run.start("Page layout")
            with stage("Page layout"):
                renderer = CVRenderer(
                    template_source=template(pack, self.template),
                    assets={**self.assets, **images(pack)},
                    work_dir=work_dir,
                    latex_timeout=self.latex_timeout,
                )
                out = render(composed, ctx, profile, pool, data, renderer, varnish, found)
                for fit in out.steps:
                    logger.info("  fit: %s", fit)
                step("varnish.json", _dump(varnish))
                run.done("Page layout", what=f"{out.result.pages} page(s) after {len(out.steps)} fit step(s)")

        sink.store(Output("CV", "step", DOCUMENT_FILE, json.dumps(out.document, indent=2, ensure_ascii=False)))
        sink.store(Output("CV", "step", TEX_FILE, out.result.tex))
        sink.store(Output("CV", "cv", "cv.pdf", out.result.pdf))
        return run.summary(out.result.pages)

    def render(self, pack: Files, job: Files, work_dir: Path, sink: Sink) -> None:
        """``cv.json`` rendered with v2's template, or ``cv.tex`` compiled, for nothing."""
        action = job_action(job)
        if action == "generate":
            raise MissingPartError(f"send '{DOCUMENT_FILE}' (CV data as JSON) or '{TEX_FILE}' (LaTeX source)")
        self._render(pack, job, work_dir, sink, action)

    def _render(self, pack: Files, job: Files, work_dir: Path, sink: Sink, action: str) -> str:
        renderer = CVRenderer(
            template_source=template(pack, self.template),
            assets={**self.assets, **images(pack)},
            work_dir=work_dir,
            latex_timeout=self.latex_timeout,
        )
        if action == "render_document":
            result = renderer.render_document(json_file(job, DOCUMENT_FILE, required=True))
            sink.store(Output("CV", "step", TEX_FILE, result.tex))
        else:
            result = renderer.compile_tex(text_file(job, TEX_FILE, required=True))
        sink.store(Output("CV", "cv", "cv.pdf", result.pdf))
        return f"rendered, {result.pages} page(s)"


__all__ = [
    "Files",
    "Output",
    "Pipeline",
    "ROLES",
    "Sink",
    "resources_dir",
]
