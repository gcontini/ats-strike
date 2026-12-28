"""v1's shipped files: ``resources/v1``, or ``$ATS_RESOURCES/v1`` (:mod:`common.defaults`)."""

from __future__ import annotations

from common.defaults import Defaults

TEMPLATE_FILE = "resume.tex.jinja"
#: The blank signature shipped so the stock template compiles with no image.
SIGNATURE_FILE = "candidate_signature.png"

DEFAULTS = Defaults("pipeline_v1", "v1")


__all__ = ["TEMPLATE_FILE", "SIGNATURE_FILE", "DEFAULTS"]
