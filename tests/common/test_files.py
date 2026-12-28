"""A request's posting and its ``extra_body`` setting, read."""

from __future__ import annotations

import pytest

from common.errors import BadPartError, MissingPartError
from common.files import extra_bodies, jd_text

CV_ROLES = ("cv", "highlight")


def test_the_posting_is_needed():
    with pytest.raises(MissingPartError, match="job_description.txt"):
        jd_text({})


def test_an_undecodable_byte_in_the_posting_is_replaced():
    assert jd_text({"job_description.txt": b"caf\xe9"}) == "caf�"


def test_each_call_takes_only_its_own_roles():
    settings = {"extra_body": {"cv": {"top_p": 0.9}, "analysis": {"temperature": 0}, "nobody": {"x": 1}}}
    assert extra_bodies(settings, CV_ROLES) == {"cv": {"top_p": 0.9}}
    assert extra_bodies(settings, ("analysis",)) == {"analysis": {"temperature": 0}}
    assert extra_bodies({}, CV_ROLES) == {}


def test_unknown_settings_are_ignored():
    assert extra_bodies({"temperature": 2, "mix": {}}, CV_ROLES) == {}


@pytest.mark.parametrize(
    "settings",
    [
        {"extra_body": [0.9]},
        {"extra_body": {"highlight": "hot"}},
    ],
)
def test_an_extra_body_that_is_not_an_object_is_a_bad_part(settings):
    with pytest.raises(BadPartError, match="extra_body"):
        extra_bodies(settings, CV_ROLES)
