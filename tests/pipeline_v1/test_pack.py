"""What a request's files and settings mean: pure functions, hand-made values."""

from __future__ import annotations

import json

import pytest

from pipeline_v1 import pack
from common.errors import BadPartError, MissingPartError

PROFILE = json.dumps({"skills": ["Go"]}).encode()
DATA = json.dumps({"name": "Jordan Rivera"}).encode()


# --- the pack -----------------------------------------------------------------
def test_a_prompt_file_replaces_its_bundle_field():
    overrides = pack.bundle_overrides({"sys_prompt_cv_body.txt": b"MY PROMPT"})
    assert overrides["sys_prompt_cv_body"] == "MY PROMPT"
    assert overrides["sys_prompt_highlight"] is None, "absent means keep the default"


def test_every_prompt_field_of_the_bundle_has_its_file():
    assert set(pack.PROMPT_FIELDS) == {
        "sys_prompt_jd_evaluation",
        "sys_prompt_profile_scoring",
        "sys_prompt_format_selection",
        "sys_prompt_cv_body",
        "sys_prompt_cv_duties",
        "sys_prompt_validation_body",
        "sys_prompt_validation_duties",
        "sys_prompt_highlight",
    }


def test_a_schema_file_is_json_named_and_kept_as_text():
    overrides = pack.bundle_overrides({"cv_duties_schema.json": b'{"MY": "SCHEMA"}'})
    assert overrides["cv_duties_schema"] == '{"MY": "SCHEMA"}'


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


def test_a_bom_is_stripped():
    assert pack.bundle_overrides({"sys_prompt_cv_body.txt": "﻿HI".encode()})["sys_prompt_cv_body"] == "HI"


def test_a_prompt_that_is_not_utf8_is_a_bad_part():
    with pytest.raises(BadPartError, match="sys_prompt_cv_body.txt"):
        pack.bundle_overrides({"sys_prompt_cv_body.txt": b"\xff\xfe\x00"})


def test_the_cache_and_unknown_files_are_ignored():
    overrides = pack.bundle_overrides({"cache/pool.json": b"[]", "README.md": b"\xff"})
    assert all(value is None for key, value in overrides.items() if key != "images")
    assert overrides["images"] == {}


@pytest.mark.parametrize("missing", ["candidate_profile.json", "candidate_data.json"])
def test_the_profile_and_the_data_are_needed(missing):
    files = {"candidate_profile.json": PROFILE, "candidate_data.json": DATA}
    candidate = pack.candidate(files)
    assert (candidate.profile, candidate.data) == ({"skills": ["Go"]}, {"name": "Jordan Rivera"})
    with pytest.raises(MissingPartError, match=missing):
        pack.candidate({name: blob for name, blob in files.items() if name != missing})


@pytest.mark.parametrize(
    "blob, why",
    [
        (b"{not json", "not valid JSON"),
        (b"[1, 2]", "must be a JSON object"),
        (b"  ", "is empty"),
        (b"\xff", "not UTF-8"),
    ],
)
def test_a_profile_that_is_not_a_json_object_is_a_bad_part(blob, why):
    with pytest.raises(BadPartError, match=why):
        pack.candidate({"candidate_profile.json": blob, "candidate_data.json": DATA})


# --- the settings -------------------------------------------------------------
def test_pages_defaults_to_none():
    assert pack.page_limit({}) is None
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
        ({"job_description.txt", "steps/key_points.json"}, "generate"),
    ],
)
def test_what_a_cv_request_does_is_decided_by_the_job(names, action):
    assert pack.job_action({name: b"" for name in names}) == action


def test_the_highlight_prompt_is_v1s_own_and_a_pack_replaces_it():
    from pipeline_v1.bundle import default_bundle
    from pipeline_v1.defaults import DEFAULTS

    shipped = default_bundle().sys_prompt_highlight
    assert shipped == (DEFAULTS.packaged_dir() / "sys_prompt_highlight.txt").read_text(encoding="utf-8")
    files = {"sys_prompt_highlight.txt": b"bold less"}
    assert default_bundle().with_overrides(**pack.bundle_overrides(files)).sys_prompt_highlight == "bold less"
