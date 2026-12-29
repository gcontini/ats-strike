"""The two halves of a request's inputs, kept apart on purpose.

:class:`ResourceBundle` is impersonal — prompts, the LaTeX template, the
images the template includes. The pipeline ships a default one and a request
may override any part of it.

:class:`CandidateInputs` is personal — the profile the CV review checks
against and the candidate data the template prints. It only ever comes from
the request, is never cached and is never written to disk. What the CV model
is shown is the files its prompt declares (:func:`.pack.prompt_inputs`), not
this class.
"""

from __future__ import annotations

import importlib.resources
from dataclasses import dataclass, replace
from pathlib import Path
from typing import Any, Mapping, Optional

TEMPLATE_FILE = "resume.tex.jinja"


def resources_dir() -> Path:
    """The ``resources/`` folder inside the installed package.

    ``importlib.resources`` in full: importing the subpackage binds the name ``resources`` here.
    """
    return Path(str(importlib.resources.files("pipeline_v05.resources")))


@dataclass(frozen=True)
class ResourceBundle:
    """Prompts, template and images for one request."""

    sys_prompt_cv: str
    sys_prompt_review: str
    sys_prompt_highlight: str
    template_source: str
    assets: Mapping[str, bytes]

    def with_overrides(self, *, images: Mapping[str, bytes], **texts: Optional[str]) -> "ResourceBundle":
        """A copy with the given texts replaced; ``None`` keeps the default. Images are merged over the
        defaults by name, so sending one does not take the others away."""
        changes = {name: text for name, text in texts.items() if text is not None}
        return replace(self, assets={**self.assets, **images}, **changes)


@dataclass(frozen=True)
class CandidateInputs:
    """Everything personal in one request. Never cached, never persisted."""

    #: Everything you have done: what the CV review checks the CV against.
    profile: Mapping[str, Any]
    #: candidate_data.json — printed by the template, read by no model.
    data: Mapping[str, Any]


def default_bundle() -> ResourceBundle:
    """The shipped defaults."""
    folder = resources_dir()
    prompts = {path.stem: path.read_text(encoding="utf-8") for path in folder.glob("sys_prompt_*.txt")}
    return ResourceBundle(
        **prompts,
        template_source=(folder / TEMPLATE_FILE).read_text(encoding="utf-8"),
        assets={path.name: path.read_bytes() for path in folder.glob("*.png")},
    )


__all__ = ["TEMPLATE_FILE", "ResourceBundle", "CandidateInputs", "default_bundle", "resources_dir"]
