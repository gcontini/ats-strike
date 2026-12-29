"""The shipped 0.5 template: its golden render, and the parts it leaves out when they are empty."""

from __future__ import annotations

import json
from datetime import date
from pathlib import Path

import pipeline_helpers
import pytest

from common.cv_renderer import CVRenderer

FIXTURE = Path(pipeline_helpers.__file__).parent / "golden" / "cv_fixture.json"
GOLDEN = Path(__file__).parent / "golden" / "cv_golden.tex"


@pytest.fixture
def render(bundle, tmp_path):
    """The template filled with a document, as LaTeX."""
    renderer = CVRenderer(template_source=bundle.template_source, work_dir=tmp_path)
    return lambda document: renderer.render_tex({"generation_date": date.today().strftime("%Y/%m/%d"), **document})


def test_render_matches_the_golden_tex(render):
    """Pinned byte for byte, except the date printed on the CV: it is always the day of the render."""
    raw = json.loads(FIXTURE.read_text())
    expected = GOLDEN.read_text().replace("2026/01/15", date.today().strftime("%Y/%m/%d"))
    assert render({**raw["cv"], **raw["candidate"]}) == expected


def test_empty_certifications_drop_the_whole_section(render, sample_document):
    assert "Professional Certifications" not in render(sample_document)


def test_an_experience_without_duties_has_no_bullet_list(render, sample_document):
    """It shows its role_summary only: an empty itemize is a LaTeX error."""
    first, *others = sample_document["experiences"]
    short = render({**sample_document, "experiences": [{**first, "duties": []}, *others]})
    assert short.count(r"\begin{itemize}") == render(sample_document).count(r"\begin{itemize}") - 1
    assert first["role_summary"].rstrip(".") in short
