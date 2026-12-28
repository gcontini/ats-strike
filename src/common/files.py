"""A request's files and settings, read: text decoded, JSON parsed, each failure a kind.

A request carries its files in memory, by relative path. Text is UTF-8 with
a BOM stripped. A file a call needs and does not find is a
:class:`MissingPartError`; one that is not UTF-8, not JSON or not a JSON
object is a :class:`BadPartError`. Whoever reads a request says which files
it needs; this module only reads them. Pure functions.
"""

from __future__ import annotations

import json
from typing import Any, Dict, Iterable, Mapping, Optional

from .errors import BadPartError, MissingPartError

Files = Mapping[str, bytes]

#: The posting, in every job.
JD_FILE = "job_description.txt"

#: Strip a UTF-8 BOM: Windows editors add one and JSON parsers choke on it.
_BOM = "﻿"


def text_file(files: Files, name: str, *, required: bool = False) -> Optional[str]:
    """A text file, decoded, its BOM stripped; ``None`` when absent and not required."""
    blob = files.get(name)
    if blob is None:
        if required:
            raise MissingPartError(f"file '{name}' is required")
        return None
    try:
        text = blob.decode("utf-8")
    except UnicodeDecodeError as exc:
        raise BadPartError(f"file '{name}' is not UTF-8 text: {exc}") from exc
    text = text.lstrip(_BOM)
    if required and not text.strip():
        raise BadPartError(f"file '{name}' is empty")
    return text


def json_file(files: Files, name: str, *, required: bool = False) -> Optional[Dict[str, Any]]:
    """A JSON object file, parsed; ``None`` when absent and not required."""
    text = text_file(files, name, required=required)
    if text is None:
        return None
    try:
        data = json.loads(text)
    except json.JSONDecodeError as exc:
        raise BadPartError(f"file '{name}' is not valid JSON: {exc}") from exc
    if not isinstance(data, dict):
        raise BadPartError(f"file '{name}' must be a JSON object, got {type(data).__name__}")
    return data


def jd_text(job: Files) -> str:
    """The posting, decoded; an undecodable byte becomes U+FFFD."""
    blob = job.get(JD_FILE)
    if blob is None:
        raise MissingPartError(f"file '{JD_FILE}' is required")
    return blob.decode("utf-8", errors="replace")


def extra_bodies(settings: Mapping[str, Any], roles: Iterable[str]) -> Dict[str, Dict[str, Any]]:
    """The settings' ``extra_body``, keeping only ``roles``: each a JSON object that replaces
    the role's request settings (see :meth:`common.models.ModelSelector.with_extra_body`)."""
    bodies = settings.get("extra_body")
    if bodies is None:
        return {}
    if not isinstance(bodies, dict):
        raise BadPartError("setting 'extra_body' must be an object of role -> object")
    taken: Dict[str, Dict[str, Any]] = {}
    for role in roles:
        if role not in bodies:
            continue
        if not isinstance(bodies[role], dict):
            raise BadPartError(f"setting 'extra_body.{role}' must be an object")
        taken[role] = bodies[role]
    return taken


__all__ = ["Files", "JD_FILE", "text_file", "json_file", "jd_text", "extra_bodies"]
