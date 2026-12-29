"""What a request's files and settings mean to this pipeline. Pure functions.

A request is three things: the **pack** (every file of a client's server
folder, by relative path), the **job** (the posting as this server sees it:
``job_description.txt``, ``analysis.json``, and what an earlier run stored) and
the **settings** (a JSON object, forwarded untouched by the client). Files are
read by :mod:`common.files`.

The CV prompt names the files its model is shown: its ``Inputs:`` block lists
one ``NAME: description`` per line, and each name is the file ``name.*``,
top-level in the pack or the job or directly under the pack's ``cache/`` (see
:func:`prompt_inputs`). A file neither this module nor that block names is
ignored.
"""

from __future__ import annotations

from pathlib import PurePosixPath
from typing import Any, Dict, List, Mapping

from common.cv_renderer import PAGE_LIMIT
from common.errors import BadPartError, MissingPartError
from common.files import Files, json_file, text_file

from .bundle import TEMPLATE_FILE, CandidateInputs

PROFILE_FILE = "candidate_profile.json"
DATA_FILE = "candidate_data.json"
#: The prompts a pack file replaces: ``<name>.txt``.
PROMPTS = ("sys_prompt_cv", "sys_prompt_review", "sys_prompt_highlight")
IMAGE_SUFFIXES = (".png", ".jpg", ".jpeg")

DOCUMENT_FILE = "cv.json"
TEX_FILE = "cv.tex"


# --- the pack -----------------------------------------------------------------
def bundle_overrides(pack: Files) -> Dict[str, Any]:
    """The pack's replacements for the shipped bundle, as
    :meth:`ResourceBundle.with_overrides` takes them: ``None`` keeps a default."""
    return {
        **{name: text_file(pack, f"{name}.txt") for name in PROMPTS},
        "template_source": text_file(pack, TEMPLATE_FILE),
        "images": {
            name: blob
            for name, blob in pack.items()
            if "/" not in name and PurePosixPath(name).suffix in IMAGE_SUFFIXES
        },
    }


def candidate(pack: Files) -> CandidateInputs:
    """The personal inputs: the profile and the data."""
    return CandidateInputs(
        profile=json_file(pack, PROFILE_FILE, required=True), data=json_file(pack, DATA_FILE, required=True)
    )


# --- the prompt's inputs ------------------------------------------------------
INPUTS_HEADER = "Inputs:"
#: Where an input's file may sit: top-level, or directly under ``cache/``,
#: where a client keeps what a server asked it to cache.
INPUT_FOLDERS = (PurePosixPath("."), PurePosixPath("cache"))
SEPARATOR = "--------------------------------------------"


def declared_inputs(system_prompt: str) -> List[str]:
    """The names the prompt's ``Inputs:`` block declares, in order: the text
    before the first ``:`` of each line, up to the first blank one."""
    lines = [line.strip() for line in system_prompt.splitlines()]
    if INPUTS_HEADER not in lines:
        raise BadPartError(f"the system prompt has no '{INPUTS_HEADER}' section")
    names: List[str] = []
    for line in lines[lines.index(INPUTS_HEADER) + 1 :]:
        if not line:
            break
        names.append(line.split(":", 1)[0].strip())
    return names


def input_text(files: Files, name: str) -> str:
    """The text of the one file ``name.*`` (lowercase, any extension),
    top-level or directly under ``cache/``."""
    stem = name.lower()
    matches = sorted(
        path for path in files if PurePosixPath(path).parent in INPUT_FOLDERS and PurePosixPath(path).stem == stem
    )
    if not matches:
        raise MissingPartError(f"no file '{stem}.*' for the prompt input {name}")
    if len(matches) > 1:
        raise BadPartError(f"the prompt input {name} matches several files: {', '.join(matches)}")
    return text_file(files, matches[0], required=True)


def prompt_inputs(system_prompt: str, pack: Files, job: Files) -> str:
    """The variable part of the user prompt: one block per input the prompt
    declares, in its order, each holding its file's text as sent."""
    files = {**pack, **job}
    return "".join(f"{SEPARATOR}\n{name}:\n{input_text(files, name)}\n" for name in declared_inputs(system_prompt))


# --- the settings -------------------------------------------------------------
def page_limit(settings: Mapping[str, Any]) -> int:
    """``pages``: how many pages the CV must fit, an integer of at least 1."""
    pages = settings.get("pages", PAGE_LIMIT)
    if not isinstance(pages, int) or pages < 1:
        raise BadPartError(f"setting 'pages' must be an integer of at least 1, got {pages!r}")
    return pages


# --- the job ------------------------------------------------------------------
def job_action(job: Files) -> str:
    """What a CV request does with this job: the document wins over the tex,
    and either wins over writing."""
    if DOCUMENT_FILE in job:
        return "render_document"
    if TEX_FILE in job:
        return "render_tex"
    return "generate"


__all__ = [
    "DOCUMENT_FILE",
    "TEX_FILE",
    "bundle_overrides",
    "candidate",
    "declared_inputs",
    "input_text",
    "prompt_inputs",
    "page_limit",
    "job_action",
]
