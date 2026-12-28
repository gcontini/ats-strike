"""The calls that are the same whatever the pipeline: the job posting's check, its analysis, the cover letter.

A library, as the pipelines are: it takes its inputs in memory and returns its
outputs, and knows nothing of HTTP. It is built on :mod:`common` and no
pipeline imports it.

- ``service`` — :class:`SharedService`, the only thing a server calls.
- ``jd_validator`` — whether a text is a job posting, and its analysis, in the
  shapes of ``schemas``.
- ``letter_generator`` — the cover letter; ``parsing`` drops the fence a model
  puts around it.
- ``defaults`` — the shipped prompts and ``models.toml`` (``resources/shared``).

A server imports from here and never from a submodule.
"""

from .service import SharedService

__all__ = ["SharedService"]
