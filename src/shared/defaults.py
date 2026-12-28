"""This package's shipped files: ``resources/shared``, or ``$ATS_RESOURCES/shared`` (:mod:`common.defaults`)."""

from __future__ import annotations

from common.defaults import Defaults

DEFAULTS = Defaults("shared", "shared")


__all__ = ["DEFAULTS"]
