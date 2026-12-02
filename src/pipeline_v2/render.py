"""Render and fit (step 7): the plan's document compiled by :class:`common.cv_renderer.CVRenderer`;
while the PDF runs over the renderer's page limit, one :func:`select.fit` step (an experience's
last bullet removed, so no reference breaks) and render again; the highlight's markers, when
given, laid over each document (:func:`~.highlight.marked`).

The renderer is the caller's, built on its scratch directory with the v2 template; this module
writes nothing else. No model call.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import TYPE_CHECKING, Any, Dict, List, Mapping, Optional, Tuple

from common.cv_renderer import CVRenderer, RenderResult

from .document import document
from .highlight import marked
from .pool_store import Pool
from .select import Context, Plan, draft_of, fit, plan_of

if TYPE_CHECKING:
    from .varnish import Varnish


@dataclass
class Rendered:
    """The last render, the plan and document it came from, and the fit steps that led to it."""

    plan: Plan
    document: Dict[str, Any]
    result: RenderResult
    first_pages: int
    steps: List[str] = field(default_factory=list)


def _step(before: Plan, after: Plan) -> str:
    old, new = draft_of(before)["slots"], draft_of(after)["slots"]
    return "; ".join(f"removed {s}" for s in old if s not in new) or "no change"


def render(
    plan: Plan,
    ctx: Context,
    profile: Mapping[str, Any],
    pool: Pool,
    data: Mapping[str, Any],
    renderer: CVRenderer,
    varnish: Optional["Varnish"] = None,
    marks: Optional[Mapping[str, str]] = None,
) -> Rendered:
    """Render ``plan`` with ``varnish``'s choices and the highlight's ``marks``; while over the page
    limit, fit one step and render again. ``data`` (the candidate's name, contact, languages,
    place) goes over the document, as in v1. The headline falls back to the profile's first title."""
    title = (profile.get("job_title") or [""])[0]

    def build(p: Plan) -> Tuple[Dict[str, Any], RenderResult]:
        doc = {**marked(document(p, profile, pool, title, varnish), marks or {}), **dict(data)}
        return doc, renderer.render_document(doc)

    doc, result = build(plan)
    out = Rendered(plan=plan, document=doc, result=result, first_pages=result.pages)
    while out.result.pages > renderer.page_limit:
        draft = fit(draft_of(out.plan), ctx)
        if draft is None:
            break
        new = plan_of(draft, ctx, out.plan.greedy_objective)
        out.steps.append(f"{out.result.pages} pages, {out.result.overflow_lines} lines over: {_step(out.plan, new)}")
        out.plan = new
        out.document, out.result = build(new)
    return out


__all__ = ["Rendered", "render"]
