"""ats-strike's 0.5 CV pipeline: one model writes the whole CV, another reviews it, until it is right and fits.

A library: it takes its inputs in memory and returns its outputs; no HTTP, and no configuration read except at
build time. It is built on :mod:`common` (the models, the renderer, the observability, the errors). Served as
``pipeline=v05``.

- ``facade`` — :class:`PipelineV05`, the only thing a server calls.
- ``pack`` — what the request's files and settings mean, as pure functions.
- ``bundle`` — the shipped prompts, template and images, and the per-request split between them and the
  personal inputs.
- ``cv_generator`` — the loop: write, check, write again, highlight, render.
- ``cv_validator`` — what is wrong with one CV: its content, then its length.
- ``cv_schema`` — what the model is asked to write; a schema that is also a prompt.

Its prompts, its template and its own ``models.toml`` are ``resources/v05``, packaged as
``pipeline_v05.resources``.

A server imports from here and never from a submodule.
"""

from .facade import PipelineV05

__all__ = ["PipelineV05"]
