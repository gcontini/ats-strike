"""What a request's files and settings mean: pure functions, hand-made values."""

from __future__ import annotations

import pytest

from common.errors import BadPartError, MissingPartError
from pipeline_v05 import pack


# --- the pack -----------------------------------------------------------------
def test_a_prompt_file_replaces_its_bundle_field():
    overrides = pack.bundle_overrides({"sys_prompt_cv.txt": b"MY PROMPT"})
    assert overrides["sys_prompt_cv"] == "MY PROMPT"
    assert overrides["sys_prompt_highlight"] is None, "absent means keep the default"


def test_the_template_is_resume_tex_jinja():
    assert pack.bundle_overrides({"resume.tex.jinja": b"\\VAR{x}"})["template_source"] == "\\VAR{x}"


def test_only_top_level_images_are_assets():
    overrides = pack.bundle_overrides(
        {
            "logo.png": b"P",
            "photo.jpg": b"J",
            "photo2.jpeg": b"E",
            "cache/old.png": b"C",
            "anim.gif": b"G",
            "notes.txt": b"N",
        }
    )
    assert overrides["images"] == {"logo.png": b"P", "photo.jpg": b"J", "photo2.jpeg": b"E"}


def test_the_cache_and_unknown_files_are_ignored():
    overrides = pack.bundle_overrides(
        {
            "cache/pool.json": b"[]",
            "README.md": b"\xff",
            # A 1.x pack's files mean nothing here.
            "sys_prompt_cv_body.txt": b"1.x",
            "cv_body_schema.json": b"{}",
        }
    )
    assert all(value is None for key, value in overrides.items() if key != "images")
    assert overrides["images"] == {}


# --- the prompt's inputs ------------------------------------------------------
PROMPT = """You write CVs.

Inputs:
CANDIDATE_PROFILE: the profile
PRECOMPILED_CV1: a CV written before: by hand
JOB_DESCRIPTION: the posting

Rules: CANDIDATE_PROFILE: is not an input.
"""
FILES = {
    "candidate_profile.json": b'{"skills": ["Go"]}',
    "precompiled_cv1.md": b"# My CV",
}
POSTING = {"job_description.txt": b"Staff engineer"}


def test_the_inputs_are_the_names_of_the_block_in_order_up_to_the_blank_line():
    assert pack.declared_inputs(PROMPT) == [
        "CANDIDATE_PROFILE",
        "PRECOMPILED_CV1",
        "JOB_DESCRIPTION",
    ]


def test_a_prompt_without_an_inputs_block_is_a_bad_part():
    with pytest.raises(BadPartError, match="Inputs:"):
        pack.declared_inputs("You write CVs.")


def test_each_input_is_its_file_s_text_in_the_declared_order():
    assert pack.prompt_inputs(PROMPT, FILES, POSTING) == (
        "--------------------------------------------\n"
        'CANDIDATE_PROFILE:\n{"skills": ["Go"]}\n'
        "--------------------------------------------\n"
        "PRECOMPILED_CV1:\n# My CV\n"
        "--------------------------------------------\n"
        "JOB_DESCRIPTION:\nStaff engineer\n"
    )


def test_an_input_may_come_from_the_cache():
    """Where a client keeps a server's CACHE items: ``<server folder>/cache``."""
    files = {"cache/precompiled_cv1.txt": b"cached", "candidate_profile.json": b"{}"}
    assert "PRECOMPILED_CV1:\ncached\n" in pack.prompt_inputs(PROMPT, files, POSTING)


@pytest.mark.parametrize(
    "path",
    [
        "cache/old/precompiled_cv1.md",
        "steps/precompiled_cv1.json",
        "v05/precompiled_cv1.md",
    ],
)
def test_a_deeper_file_is_not_an_input(path):
    files = {"candidate_profile.json": b"{}", path: b"too deep"}
    with pytest.raises(MissingPartError, match=r"precompiled_cv1\.\*"):
        pack.prompt_inputs(PROMPT, files, POSTING)


def test_an_input_with_no_file_is_a_missing_part():
    with pytest.raises(MissingPartError, match=r"'job_description\.\*'.*JOB_DESCRIPTION"):
        pack.prompt_inputs(PROMPT, FILES, {})


@pytest.mark.parametrize("other", ["precompiled_cv1.txt", "cache/precompiled_cv1.json"])
def test_two_files_for_one_input_are_a_bad_part(other):
    with pytest.raises(BadPartError, match="several files"):
        pack.prompt_inputs(PROMPT, {**FILES, other: b"another"}, POSTING)


def test_an_input_file_is_checked_like_any_other_text():
    with pytest.raises(BadPartError, match="precompiled_cv1.md"):
        pack.prompt_inputs(PROMPT, {**FILES, "precompiled_cv1.md": b"  "}, POSTING)


def test_the_shipped_prompt_declares_its_inputs(bundle):
    assert pack.declared_inputs(bundle.sys_prompt_cv) == ["CANDIDATE_PROFILE", "JOB_DESCRIPTION"]


# --- the settings -------------------------------------------------------------
def test_pages_defaults_to_two():
    assert pack.page_limit({}) == 2
    assert pack.page_limit({"pages": 1}) == 1


@pytest.mark.parametrize("pages", [0, -1, "2", 1.5])
def test_pages_must_be_a_positive_integer(pages):
    with pytest.raises(BadPartError, match="pages"):
        pack.page_limit({"pages": pages})


# --- the job ------------------------------------------------------------------
@pytest.mark.parametrize(
    "names, action",
    [
        ({"job_description.txt"}, "generate"),
        ({"job_description.txt", "cv.tex"}, "render_tex"),
        ({"job_description.txt", "cv.json"}, "render_document"),
        ({"job_description.txt", "cv.json", "cv.tex"}, "render_document"),
    ],
)
def test_what_a_cv_request_does_is_decided_by_the_job(names, action):
    assert pack.job_action({name: b"" for name in names}) == action
