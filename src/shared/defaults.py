"""This package's shipped files: ``resources/shared``, each replaced by the file of the same name in
``$ATS_RESOURCES/shared``, so a deployment can mount edited prompts without a rebuild.

Nothing personal is ever read from here — a profile, candidate data, preferences or an image only ever
arrive in a request.
"""

from __future__ import annotations

import os
from importlib import resources
from pathlib import Path


def path(name: str) -> Path:
    """One shipped file: the deployment's copy when it has one, else the package's."""
    root = os.getenv("ATS_RESOURCES")
    if root:
        override = Path(root).expanduser() / "shared" / name
        if override.is_file():
            return override
    return Path(str(resources.files("shared.resources"))) / name


def text(name: str) -> str:
    return path(name).read_text(encoding="utf-8")


__all__ = ["path", "text"]
