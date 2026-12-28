"""Where a package's impersonal defaults come from.

Two sources, in order: ``$ATS_RESOURCES/<folder>/``, mirroring
``resources/<folder>`` (so a deployment can mount edited prompts or a
different template without a rebuild), then the copy shipped inside the
package. A file present in neither is a packaging bug, so it raises.

Nothing personal is ever read from here — a profile, candidate data,
preferences or an image only ever arrive in a request.
"""

from __future__ import annotations

import os
from importlib import resources
from pathlib import Path
from typing import Optional


class Defaults:
    """One package's shipped files: those of its ``resources`` sub-package,
    each replaced by the file of the same name in ``$ATS_RESOURCES/<folder>``."""

    def __init__(self, package: str, folder: str) -> None:
        self.package = package
        self.folder = folder

    def packaged_dir(self) -> Path:
        """The ``resources/`` folder inside the installed package."""
        return Path(str(resources.files(f"{self.package}.resources")))

    def override_dir(self) -> Optional[Path]:
        """``$ATS_RESOURCES/<folder>``, when it is an existing directory."""
        raw = os.getenv("ATS_RESOURCES")
        if not raw:
            return None
        path = Path(raw).expanduser() / self.folder
        return path if path.is_dir() else None

    def path(self, name: str) -> Path:
        """Locate one default file: the override directory wins over the package."""
        override = self.override_dir()
        if override is not None and (override / name).is_file():
            return override / name
        packaged = self.packaged_dir() / name
        if packaged.is_file():
            return packaged
        raise FileNotFoundError(
            f"{name} is missing from the server resources ({self.packaged_dir()}"
            + (f" and {override}" if override else "")
            + ")"
        )

    def text(self, name: str) -> str:
        return self.path(name).read_text(encoding="utf-8")

    def blob(self, name: str) -> bytes:
        return self.path(name).read_bytes()


__all__ = ["Defaults"]
