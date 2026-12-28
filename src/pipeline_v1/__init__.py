"""ats-strike's 1.x CV pipeline: everything that makes a CV, and nothing about HTTP.

Takes its inputs in memory and returns its outputs; reads no configuration
but what :meth:`PipelineV1.build` reads once at startup, and writes nothing
outside the scratch directory it is handed.

- ``facade`` — :class:`PipelineV1`, the only thing a server calls.
- ``pack`` — what the request's files and settings mean, as pure functions.
- ``cv_generator`` — the work itself.
- ``cv_review`` — a document validated as text replacements the model calls.
- ``bundle`` / ``defaults`` — the shipped defaults, and the per-request split
  between them and the personal inputs.

It is built on :mod:`common`: the :class:`~common.pipeline.Pipeline` interface,
the models (one long-lived chat model per role, from
``resources/v1/models.toml``), the run's observability, the errors, the
highlighter and the renderer.

A server imports from here and never from a submodule.
"""

from .facade import PipelineV1

__all__ = ["PipelineV1"]
